"""Credential primitives and session operations. Callers own the transaction."""
import hashlib
import re
import secrets
from datetime import timedelta
from uuid import UUID

import sqlalchemy as sa
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import SecretStr
from sqlalchemy.orm import Session

from .config import TokenSettings
from .models import AuthToken, User

_hasher = PasswordHasher(type=Type.ID, memory_cost=65536, time_cost=3, parallelism=4,
                         salt_len=16, hash_len=32)
# Only accept our stored profile. Never let malformed hashes select arbitrary costs.
_encoded = re.compile(r"\$argon2id\$v=19\$m=65536,t=3,p=4\$[A-Za-z0-9+/]{22}\$[A-Za-z0-9+/]{43}")


def _valid_password(password: str) -> bool:
    if not isinstance(password, str) or not 1 <= len(password) <= 1024:
        return False
    try:
        return len(password.encode("utf-8")) <= 1024
    except UnicodeEncodeError:
        return False


def hash_password(password: str) -> str:
    if not _valid_password(password):
        raise ValueError("Invalid password input")
    return _hasher.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    if not _valid_password(password) or not isinstance(stored_hash, str) or not _encoded.fullmatch(stored_hash):
        return False
    try:
        return _hasher.verify(stored_hash, password)
    except (InvalidHashError, VerificationError):
        return False


def _digest(token: str) -> bytes | None:
    if not isinstance(token, str) or not re.fullmatch("[0-9a-f]{64}", token):
        return None
    return hashlib.sha256(token.encode("ascii")).digest()


def _clock():
    # Unlike now(), this advances between statements in a long transaction.
    return sa.func.statement_timestamp(type_=sa.DateTime(timezone=True))


class AuthService:
    def __init__(self, settings: TokenSettings | None = None):
        self.settings = settings or TokenSettings()

    def issue(self, session: Session, user_id: UUID) -> SecretStr:
        """Issue for a trusted internal owner. Only reveal the secret after commit."""
        account, created = session.execute(
            sa.select(User.account_type, _clock()).where(User.id == user_id)
        ).one()
        seconds = {
            "regular": self.settings.regular_token_ttl_seconds,
            "eval": self.settings.eval_token_ttl_seconds,
        }[account]
        token = secrets.token_hex(32)
        session.add(AuthToken(user_id=user_id, token_hash=_digest(token), created_at=created,
                              expires_at=created + timedelta(seconds=seconds)))
        session.flush()
        return SecretStr(token)

    def authenticate(self, session: Session, token: str) -> UUID | None:
        digest = _digest(token)
        if digest is None:
            return None
        return session.scalar(sa.select(AuthToken.user_id).where(
            AuthToken.token_hash == digest,
            AuthToken.revoked_at.is_(None),
            AuthToken.created_at <= _clock(),
            AuthToken.expires_at > _clock(),
        ))

    def revoke(self, session: Session, user_id: UUID, token: str) -> bool:
        """Only the authenticated owner can revoke this session."""
        digest = _digest(token)
        if digest is None:
            return False
        revoked = session.scalar(sa.update(AuthToken).where(
            AuthToken.token_hash == digest,
            AuthToken.user_id == user_id,
            AuthToken.revoked_at.is_(None),
            AuthToken.created_at <= _clock(),
            AuthToken.expires_at > _clock(),
        ).values(revoked_at=_clock()).returning(AuthToken.id))
        return revoked is not None
