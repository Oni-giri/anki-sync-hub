"""The whole hub with a real sync server, and a browser that is signed in to it."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable

import pytest
import uvicorn
from study_hub import Hub

from anki_sync_hub.config import Settings
from anki_sync_hub.main import SESSION_COOKIE, create_app
from anki_sync_hub.mcp_server import create_mcp_app
from anki_sync_hub.security import hash_owner_password, new_session_token

if os.environ.get("RUN_BROWSER_TESTS") != "1":
    collect_ignore_glob = ["*"]

SIZES = {"desktop": (1280, 832), "phone": (390, 844), "small": (320, 568)}


class Service:
    """One of the hub's services, which a test can stop and start again."""

    def __init__(self, create: Callable[[], object], port: int):
        self.create, self.port = create, port
        self.start()

    def start(self) -> None:
        config = uvicorn.Config(
            self.create(),
            host="127.0.0.1",
            port=self.port,
            log_level="warning",
            lifespan="on",
            timeout_graceful_shutdown=1,
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        deadline = time.monotonic() + 15
        while not self.server.started:
            assert time.monotonic() < deadline, "The service did not start."
            time.sleep(0.02)

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=20)


class Site:
    def __init__(self, hub: Hub, browser):
        from test_sync_integration import _available_port

        self.hub, self.browser = hub, browser
        hub.database.create_owner("owner", hash_owner_password("correct horse battery staple"))
        web_port, mcp_port = _available_port(), _available_port()
        self.address = f"http://127.0.0.1:{web_port}"
        self.settings = Settings(
            data_dir=hub.path,
            listen_host="127.0.0.1",
            listen_port=web_port,
            sync_internal_url=hub.endpoint.rstrip("/"),
            session_ttl_seconds=3600,
            cookie_secure=False,
            mcp_internal_url=f"http://127.0.0.1:{mcp_port}",
        )
        self.mcp = Service(lambda: create_mcp_app(self.settings), mcp_port)
        self.web = Service(lambda: create_app(self.settings), web_port)
        self.errors: list[str] = []
        self.contexts = []

    def page(self, size: str = "desktop", theme: str = "light", **options):
        width, height = SIZES[size]
        context = self.browser.new_context(
            viewport={"width": width, "height": height},
            color_scheme=theme,
            has_touch=size != "desktop",
            timezone_id="Europe/Riga",
            locale="en-GB",
            **options,
        )
        self.contexts.append(context)
        token, token_hash = new_session_token()
        self.hub.database.create_session(token_hash, 3600)
        context.add_cookies([{"name": SESSION_COOKIE, "value": token, "url": self.address}])
        page = context.new_page()
        page.set_default_timeout(8000)
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        page.on("console", self._listen)
        return page

    def _listen(self, message) -> None:
        # WebKit says this whenever a card's frame keeps a script from running, as it should.
        sandboxed = message.text.startswith("Blocked script execution in 'about:srcdoc'")
        if message.type == "error" and not sandboxed:
            self.errors.append(message.text)

    def close(self) -> None:
        for context in self.contexts:
            context.close()
        self.web.stop()
        self.mcp.stop()


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = getattr(playwright, os.environ.get("BROWSER", "chromium")).launch()
        yield browser
        browser.close()


@pytest.fixture
def site(hub: Hub, browser):
    site = Site(hub, browser)
    yield site
    site.close()
