"""The study app's routes in the mcp service. Only the web service can call them."""

from __future__ import annotations

import hmac

from fastapi import APIRouter, FastAPI
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from . import __version__
from .db import Database

STUDY_PREFIX = "/internal/study"


class StudyKeyMiddleware:
    """Send /internal/study to the study routes, and everything else to the existing app.

    The port is open to other containers, so the study routes ask for a key that only this
    hub's services can read. They sit beside the access-token check and not behind it: a token
    never opens them, and the key never opens anything else.
    """

    def __init__(self, app: ASGIApp, study_api: ASGIApp, key: str):
        self.app = app
        self.study_api = study_api
        self.key = key.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if scope["type"] != "http" or not (
            path == STUDY_PREFIX or path.startswith(f"{STUDY_PREFIX}/")
        ):
            await self.app(scope, receive, send)
            return
        given = [value for name, value in scope["headers"] if name.lower() == b"x-study-key"]
        if len(given) != 1 or not hmac.compare_digest(given[0], self.key):
            response = JSONResponse({"detail": "The study key is wrong."}, status_code=401)
            await response(scope, receive, send)
            return
        await self.study_api(scope, receive, send)


def create_study_api(database: Database) -> FastAPI:
    api = FastAPI(
        title="Anki Sync Hub study API",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        # A redirect would send the browser to an internal address.
        redirect_slashes=False,
    )
    router = APIRouter(prefix=STUDY_PREFIX)

    @router.get("/accounts")
    def accounts() -> dict[str, object]:
        timezone = database.runtime_state("timezone")
        return {
            "accounts": [
                {"id": user.id, "username": user.username}
                for user in database.list_sync_users()
                if user.enabled
            ],
            "timezone": timezone[0] if timezone else None,
        }

    api.include_router(router)
    return api
