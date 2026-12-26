"""Run manually with python -m backend.tests.inspect_mcp and a local Inspector 2.20.0 launcher."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import httpx
import sqlalchemy as sa
from sqlalchemy.orm import Session

from backend.app.config import DatabaseSettings
from backend.app.database import isolated_test_engine, transaction
from backend.app.main import create_app
from backend.app.models import User
from backend.tests.server import live_server

# The launcher receives the secret only in memory, never in OS command arguments.
BOOT = """
const {readFileSync} = require('node:fs');
const {pathToFileURL} = require('node:url');
const {entry, args, token} = JSON.parse(readFileSync(0, 'utf8'));
process.argv = [process.execPath, entry, '--cli', ...args, '--header', 'Authorization: Bearer ' + token];
import(pathToFileURL(entry).href);
"""


def inspect(url, token, entry, directory):
    def run(method, name=None, **fields):
        args = [url + "/mcp", "--transport", "http", "--method", method]
        if name:
            args += ["--tool-name", name]
        for key, value in fields.items():
            args += ["--tool-arg", f"{key}={value}"]
        proc = subprocess.run(["node", "-e", BOOT], text=True, capture_output=True, timeout=60,
                              input=json.dumps(dict(entry=entry, args=args, token=token)),
                              env={**os.environ, "MCP_CATALOG_PATH": str(Path(directory) / "catalog.json")})
        if proc.returncode:
            raise RuntimeError(f"Inspector failed for {name or method}, exit {proc.returncode}")
        data = json.loads(proc.stdout)
        if name:
            if data.get("isError") or "structuredContent" not in data:
                raise RuntimeError(f"Inspector tool failed: {name}")
            print(name, "OK", flush=True)
            return data["structuredContent"]
        return data

    tools = run("tools/list")["tools"]
    assert len(tools) == 8
    print("Inspector tools/list", sorted(tool["name"] for tool in tools), flush=True)

    def call(name, **args):
        return run("tools/call", name, **args)

    assert call("search_restaurants", limit=2)["count"] == 2
    assert call("get_menu", restaurant_id="R001")["count"] > 0
    assert call("add_to_cart", dish_id="D0001")["total"] == 343
    assert call("view_cart")["total"] == 343
    approval = call("preview_order")
    order = call("place_order", confirmation_id=approval["confirmation_id"])
    assert call("track_order", order_id=order["order_id"])["status"] in {"PLACED", "ACCEPTED"}
    assert call("cancel_order", order_id=order["order_id"])["status"] == "CANCELLED"


def main():
    launcher = Path(os.environ["MCP_INSPECTOR_LAUNCHER"]).resolve(strict=True)
    engine = isolated_test_engine(DatabaseSettings())
    ids = []

    @sa.event.listens_for(Session, "after_flush")
    def remember(session, context):
        if session.get_bind() is engine:
            ids.extend(row.id for row in session.new if isinstance(row, User))

    try:
        with live_server(create_app(engine=engine)) as url, TemporaryDirectory() as directory:
            with httpx.Client(base_url=url, trust_env=False, timeout=30) as client:
                response = client.post("/api/eval/token", json={
                    "city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], "budget": 500})
                response.raise_for_status()
                inspect(url, response.json()["token"], str(launcher), directory)
    finally:
        sa.event.remove(Session, "after_flush", remember)
        with transaction(engine) as session:
            session.execute(sa.delete(User).where(User.id.in_(ids)))
        engine.dispose()


if __name__ == "__main__":
    main()
