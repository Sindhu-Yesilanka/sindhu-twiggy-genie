"""Synchronous account routes run in FastAPI's worker pool."""
from threading import BoundedSemaphore

import sqlalchemy as sa
from argon2.exceptions import HashingError
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from .account_schemas import Credentials, Preferences, ProfilePatch, ProfileView, Signup, TokenResponse
from .auth import hash_password, verify_password
from .database import DatabaseUnavailable, transaction
from .models import User, UserProfile


class AccountRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def guarded(request: Request):
            try:
                response = await handle(request)
            except RequestValidationError:
                # FastAPI's standard validation detail may echo passwords or the body.
                response = JSONResponse({"detail": "Invalid request"}, status_code=422)
            except (sa.exc.SQLAlchemyError, DatabaseUnavailable, HashingError):
                response = JSONResponse({"detail": "Service unavailable"}, status_code=503)
            response.headers["Cache-Control"] = "no-store"
            return response

        return guarded


router = APIRouter(prefix="/api", route_class=AccountRoute)
_password_slots = BoundedSemaphore(2)


def services(request):
    state = request.app.state
    if state.engine is None:
        raise HTTPException(503, "Service unavailable")
    return state.engine, state.auth


def profile_fields(request, body):
    fields = body.model_dump(include=set(Preferences.model_fields) | {"address"}, exclude_unset=True)
    if "city" in fields:
        try:
            fields["city"] = request.app.state.catalog.city(fields["city"])
        except ValueError:
            raise HTTPException(422, "Unsupported city") from None
    return fields


def create_identity(request, fields, **account):
    engine, auth = services(request)
    user = User(**account, profile=UserProfile(**fields))
    with transaction(engine) as session:
        session.add(user)
        try:
            session.flush()
        except sa.exc.IntegrityError as exc:
            if exc.orig.sqlstate == "23505" and exc.orig.diag.constraint_name == "users_email_key":
                raise HTTPException(409, "Account already exists") from None
            raise
        secret = auth.issue(session, user.id)
    return TokenResponse(token=secret.get_secret_value())


@router.post("/auth/signup", status_code=201)
def signup(request: Request, body: Signup) -> TokenResponse:
    fields = profile_fields(request, body)
    check_address(request, fields["city"], fields["address"])
    with _password_slots:
        encoded = hash_password(body.password.get_secret_value())
    return create_identity(request, fields, account_type="regular", email=body.email,
                           password_hash=encoded)


@router.post("/auth/login")
def login(request: Request, body: Credentials) -> TokenResponse:
    engine, auth = services(request)
    with transaction(engine) as session:
        row = session.execute(sa.select(User.id, User.password_hash).where(
            User.email == body.email, User.account_type == "regular"
        )).one_or_none()

    # Release the connection during Argon2. Do equivalent work for unknown accounts.
    password = body.password.get_secret_value()
    with _password_slots:
        if row is None:
            hash_password(password)
            valid = False
        else:
            valid = verify_password(password, row.password_hash)
    if not valid:
        raise HTTPException(401, "Invalid credentials")
    with transaction(engine) as session:
        secret = auth.issue(session, row.id)
    return TokenResponse(token=secret.get_secret_value())


def unauthorized():
    return HTTPException(401, "Invalid session", headers={"WWW-Authenticate": "Bearer"})


def identity(request, session):
    headers = request.headers.getlist("authorization")
    if len(headers) != 1:
        raise unauthorized()
    scheme, _, token = headers[0].partition(" ")
    if scheme.lower() != "bearer":
        raise unauthorized()
    uid = request.app.state.auth.authenticate(session, token)
    if uid is None:
        raise unauthorized()
    return uid, token


@router.post("/auth/logout", status_code=204)
def logout(request: Request) -> Response:
    engine, auth = services(request)
    with transaction(engine) as session:
        uid, token = identity(request, session)
        if not auth.revoke(session, uid, token):
            raise unauthorized()
    return Response(status_code=204)


def check_address(request, city, address):
    try:
        request.app.state.catalog.check_address(city, address)
    except ValueError:
        raise HTTPException(422, "Check both delivery coordinates and the selected city") from None


def current_profile(request, changes=None):
    engine, _ = services(request)
    with transaction(engine) as session:
        uid, _ = identity(request, session)
        profile = session.get(UserProfile, uid, with_for_update=changes is not None)
        if profile is None:
            raise HTTPException(404, "Profile unavailable")
        if changes is not None:
            for field, value in profile_fields(request, changes).items():
                setattr(profile, field, value)
            check_address(request, profile.city, profile.address)
        result = ProfileView.model_validate(profile, from_attributes=True)
    return result


@router.get("/profile")
def get_profile(request: Request) -> ProfileView:
    return current_profile(request)


@router.patch("/profile")
def patch_profile(request: Request, body: ProfilePatch) -> ProfileView:
    return current_profile(request, body)


@router.post("/eval/token")
def evaluation_token(request: Request, body: Preferences) -> TokenResponse:
    return create_identity(request, profile_fields(request, body), account_type="eval")

