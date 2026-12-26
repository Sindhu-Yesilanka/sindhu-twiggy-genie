"""Opt-in production-build browser check against a disposable isolated user."""
import os
from pathlib import Path
import subprocess
import unittest

from fastapi.staticfiles import StaticFiles
import sqlalchemy as sa
from sqlalchemy.orm import Session

from backend.app.config import ROOT
from backend.app.main import create_app
from backend.app.models import User
from backend.tests.test_database import DatabaseCase
from backend.tests.server import live_server


class BrowserCart(DatabaseCase):
    def test_mixed_cart(self):
        self.exercise("browser-cart.cjs")

    def test_delivery_constraints(self):
        self.exercise("browser-delivery.cjs")

    def test_manual_discovery(self):
        self.exercise("browser-discovery.cjs")

    def test_mobile_recovery(self):
        self.exercise("browser-cart.cjs", mobile=True)

    def exercise(self, script, mobile=False):
        app = create_app(engine=self.engine)
        build = Path(os.environ.get("TWIGGY_BROWSER_BUILD", ROOT / "frontend/dist"))
        app.mount("/", StaticFiles(directory=build, html=True))

        def remember(session, context):
            if session.get_bind() is self.engine:
                self.ids.extend(row.id for row in session.new if isinstance(row, User))

        sa.event.listen(Session, "after_flush", remember)
        self.addCleanup(sa.event.remove, Session, "after_flush", remember)
        with live_server(app) as url:
            app.state.genie_settings.genie_mcp_url = url + "/mcp"
            app.state.genie_model = lambda *_: self.fail("Expected deterministic routing")
            args = ["node", "frontend/tests/" + script, url]
            if mobile:
                class Outage:
                    async def step(self, metrics, say):
                        raise TimeoutError("Simulated provider outage")

                app.state.genie_model = lambda *_: Outage()
                args.append("mobile")
            subprocess.run(args,
                           cwd=ROOT, check=True, timeout=720)
