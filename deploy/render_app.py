"""Single-origin Render entrypoint. No migrations or public dataset route."""
import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile

from fastapi import HTTPException
from fastapi.staticfiles import StaticFiles

from backend.app.config import ROOT, DatabaseSettings
from backend.app.database import application_engine
from backend.migrations.targets import expected_identity, verify_connection

ARCHIVE_HASH = "c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f"


def check_database(engine, identity):
    with engine.connect() as conn:
        verify_connection(conn, identity)
        if conn.exec_driver_sql("SELECT version_num FROM public.alembic_version").scalars().all() != ["0004"]:
            raise RuntimeError("Expected schema 0004")


def create():
    host = os.environ["RENDER_EXTERNAL_HOSTNAME"]
    loopback = f"127.0.0.1:{int(os.environ['PORT'])}"
    os.environ["GENIE_MCP_URL"] = f"http://{loopback}/mcp"
    os.environ["MCP_ALLOWED_HOSTS"] = json.dumps([host, loopback])
    os.environ["MCP_ALLOWED_ORIGINS"] = json.dumps([f"https://{host}"])
    if not all(os.environ.get(key) for key in ("GEMINI_MODEL", "GEMINI_API_KEY", "DATABASE_URL")):
        raise RuntimeError("Missing production configuration")
    if os.environ.get("TEST_DATABASE_URL"):
        raise RuntimeError("Remove test credentials from the service")

    secret = Path(os.environ.get("CATALOG_B64_FILE", "/etc/secrets/catalog.b64"))
    archive = base64.b64decode(b"".join(secret.read_bytes().split()), validate=True)
    if hashlib.sha256(archive).hexdigest() != ARCHIVE_HASH:
        raise RuntimeError("Incorrect catalogue archive")

    settings = DatabaseSettings()
    identity = expected_identity(settings, "app")
    engine = application_engine(settings)
    try:
        check_database(engine, identity)
    except Exception:
        raise RuntimeError("Check production identity, database connectivity and revision 0004") from None
    finally:
        engine.dispose()

    # Import after resolving Render's dynamic host and loopback port.
    from backend.app.main import create_app

    private = tempfile.TemporaryDirectory()
    dataset = Path(private.name) / "catalog.zip"
    dataset.write_bytes(archive)
    app = create_app(dataset=dataset)
    app.state.private_catalog = private

    @app.get("/ready", include_in_schema=False)
    def ready():
        try:
            check_database(app.state.engine, identity)
        except Exception:
            raise HTTPException(503, "Database not ready") from None
        return {"ready": True}

    app.mount("/", StaticFiles(directory=ROOT / "frontend" / "dist", html=True))
    return app
