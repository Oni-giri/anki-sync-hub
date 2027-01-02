from __future__ import annotations

import base64
import binascii
import contextvars
from collections.abc import Callable
from contextlib import asynccontextmanager, contextmanager
from typing import Annotated, Any

import anyio
from fastapi import Depends, FastAPI, HTTPException, Path, Query, UploadFile, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import __version__
from .automation import (
    AutomationClient,
    AutomationConflict,
    AutomationNotFound,
    AutomationUnavailable,
)
from .config import Settings
from .db import Database, MCPPrincipal
from .media import MAX_MEDIA_BYTES
from .schemas import (
    MAX_BATCH_SIZE,
    MAX_ID,
    CardsUpdate,
    DeckCreate,
    DeckUpdate,
    NoteCreate,
    NoteUpdate,
    ObjectId,
)
from .security import hash_token
from .study import StudyService
from .study_api import StudyKeyMiddleware, create_study_api

CURRENT_PRINCIPAL: contextvars.ContextVar[MCPPrincipal | None] = contextvars.ContextVar(
    "mcp_principal", default=None
)
BEARER_SCHEME = HTTPBearer(auto_error=False)
# Leave room for multipart framing around the largest accepted file.
MAX_UPLOAD_BODY_BYTES = MAX_MEDIA_BYTES + 64 * 1024
# MCP requests are held in memory several times over, so larger files must use REST.
MAX_MCP_MEDIA_BYTES = 10 * 1024 * 1024
# Base64 adds a third; the rest covers the JSON-RPC envelope.
MAX_MCP_BODY_BYTES = MAX_MCP_MEDIA_BYTES * 4 // 3 + 1024 * 1024


class BearerTokenMiddleware:
    def __init__(self, app: ASGIApp, database: Database):
        self.app = app
        self.database = database

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope.get("path") == "/health" and scope.get("method") in {"GET", "HEAD"}:
            await self.app(scope, receive, send)
            return
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        authorization = headers.get(b"authorization", b"").decode("latin-1")
        scheme, _, raw_token = authorization.partition(" ")
        principal = None
        if scheme.lower() == "bearer" and raw_token:
            principal = await anyio.to_thread.run_sync(
                self.database.authenticate_mcp_token, hash_token(raw_token)
            )
        if principal is None:
            response = JSONResponse(
                {"error": "A valid access-token bearer token is required."},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        token = CURRENT_PRINCIPAL.set(principal)
        try:
            await self.app(scope, receive, send)
        finally:
            CURRENT_PRINCIPAL.reset(token)


class UploadLimitMiddleware:
    """Stop reading a media upload once it exceeds the limit."""

    def __init__(self, app: ASGIApp, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].endswith("/media"):
            await self.app(scope, receive, send)
            return
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail="The request body is too large.",
                    )
            return message

        await self.app(scope, limited_receive, send)


def _decode_base64_media(value: str) -> bytes:
    if value.startswith("data:"):
        value = value.partition(",")[2]
    try:
        data = base64.b64decode("".join(value.split()), validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError("Media data must be valid base64.") from error
    if len(data) > MAX_MCP_MEDIA_BYTES:
        raise ValueError(
            f"MCP uploads are limited to {MAX_MCP_MEDIA_BYTES // (1024 * 1024)} MB. "
            "POST larger files to /api/v1/media."
        )
    return data


@contextmanager
def _reported_tool_errors():
    """Show expected failures to the MCP client, which otherwise gets a generic message."""
    try:
        yield
    except (
        AutomationConflict,
        AutomationNotFound,
        AutomationUnavailable,
        PermissionError,
        ValueError,
    ) as error:
        raise ToolError(str(error)) from error


def _principal(scope: str) -> MCPPrincipal:
    principal = CURRENT_PRINCIPAL.get()
    if principal is None:
        raise PermissionError("MCP authentication context is missing.")
    if scope not in principal.scopes:
        message = f"This token does not have the {scope!r} scope."
        if scope == "destructive":
            message += " Create a token with 'Allow deletions' to delete decks, notes, or cards."
        raise PermissionError(message)
    return principal


async def _run_tool[T](scope: str, operation: Callable[..., T], *args: object) -> T:
    with _reported_tool_errors():
        return await anyio.to_thread.run_sync(operation, _principal(scope), *args)


def _rest_principal(scope: str) -> MCPPrincipal:
    try:
        return _principal(scope)
    except PermissionError as error:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(error)) from error


def _require_read(
    _credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(BEARER_SCHEME)],
) -> MCPPrincipal:
    return _rest_principal("read")


def _require_write(
    _credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(BEARER_SCHEME)],
) -> MCPPrincipal:
    return _rest_principal("write")


def _require_destructive(
    _credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(BEARER_SCHEME)],
) -> MCPPrincipal:
    return _rest_principal("destructive")


ReadPrincipal = Annotated[MCPPrincipal, Depends(_require_read)]
WritePrincipal = Annotated[MCPPrincipal, Depends(_require_write)]
DestructivePrincipal = Annotated[MCPPrincipal, Depends(_require_destructive)]
PathId = Annotated[int, Path(ge=1, le=MAX_ID)]
QueryIds = Annotated[
    list[ObjectId],
    Query(
        alias="id",
        min_length=1,
        max_length=MAX_BATCH_SIZE,
        description="Repeat for several: `?id=1&id=2`. If any is missing, nothing is deleted.",
    ),
]
SearchQuery = Annotated[str, Query(min_length=1)]
SearchLimit = Annotated[int, Query(ge=1, le=MAX_BATCH_SIZE)]
SearchOffset = Annotated[int, Query(ge=0)]


async def _run_automation[T](operation: Callable[..., T], *args: object) -> T:
    try:
        return await anyio.to_thread.run_sync(operation, *args)
    except AutomationConflict as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    except AutomationNotFound as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except AutomationUnavailable as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)
        ) from error


def _create_rest_api(automation: AutomationClient) -> FastAPI:
    api = FastAPI(
        title="Anki Sync Hub REST API",
        description="Manage Anki decks, notes, and cards through the normal sync protocol.",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url="/openapi.json",
    )
    api.add_middleware(UploadLimitMiddleware, max_bytes=MAX_UPLOAD_BODY_BYTES)

    @api.get("/")
    async def api_index(principal: ReadPrincipal) -> dict[str, object]:
        return {
            "name": "Anki Sync Hub REST API",
            "version": __version__,
            "syncUser": principal.username,
            "openapi": "/api/v1/openapi.json",
            "endpoints": [
                "GET /decks",
                "POST /decks",
                "PATCH /decks/{deck_id}",
                "DELETE /decks/{deck_id}",
                "GET /notes",
                "POST /notes",
                "PATCH /notes/{note_id}",
                "DELETE /notes",
                "GET /cards",
                "PATCH /cards",
                "DELETE /cards",
                "POST /media",
            ],
        }

    @api.get("/decks")
    async def list_decks(
        principal: ReadPrincipal,
    ) -> list[dict[str, str | int]]:
        return await _run_automation(automation.list_decks, principal)

    @api.post("/decks", status_code=status.HTTP_201_CREATED)
    async def create_deck(
        payload: DeckCreate,
        principal: WritePrincipal,
    ) -> dict[str, str | int]:
        return await _run_automation(automation.create_deck, principal, payload.name)

    @api.patch("/decks/{deck_id}")
    async def rename_deck(
        deck_id: PathId, payload: DeckUpdate, principal: WritePrincipal
    ) -> dict[str, str | int]:
        """Rename a deck, or move it under another one with a `Parent::Child` name."""
        return await _run_automation(automation.rename_deck, principal, deck_id, payload.name)

    @api.delete("/decks/{deck_id}")
    async def delete_deck(
        deck_id: PathId,
        principal: DestructivePrincipal,
        expected_cards: Annotated[
            int,
            Query(ge=0, description="The deck's `cardCount`. Nothing is deleted if it differs."),
        ] = 0,
    ) -> dict[str, Any]:
        """Delete a deck with its subdecks, their cards, and notes left without cards."""
        return await _run_automation(automation.delete_deck, principal, deck_id, expected_cards)

    @api.get("/notes")
    async def search_notes(
        query: SearchQuery,
        principal: ReadPrincipal,
        limit: SearchLimit = 50,
        offset: SearchOffset = 0,
    ) -> list[dict[str, Any]]:
        return await _run_automation(automation.search_notes, principal, query, limit, offset)

    @api.post("/notes", status_code=status.HTTP_201_CREATED)
    async def create_note(
        payload: NoteCreate,
        principal: WritePrincipal,
    ) -> dict[str, Any]:
        return await _run_automation(
            automation.create_note,
            principal,
            payload.deck,
            payload.fields,
            payload.note_type,
            payload.tags,
        )

    @api.patch("/notes/{note_id}")
    async def update_note(
        note_id: PathId, payload: NoteUpdate, principal: WritePrincipal
    ) -> dict[str, Any]:
        """Change the given fields and leave the others as they are."""
        return await _run_automation(
            automation.update_note, principal, note_id, payload.fields, payload.tags
        )

    @api.delete("/notes")
    async def delete_notes(note_ids: QueryIds, principal: DestructivePrincipal) -> dict[str, Any]:
        """Delete notes and all of their cards."""
        return await _run_automation(automation.delete_notes, principal, note_ids)

    @api.get("/cards")
    async def search_cards(
        query: SearchQuery,
        principal: ReadPrincipal,
        limit: SearchLimit = 50,
        offset: SearchOffset = 0,
    ) -> list[dict[str, Any]]:
        return await _run_automation(automation.search_cards, principal, query, limit, offset)

    @api.patch("/cards")
    async def update_cards(payload: CardsUpdate, principal: WritePrincipal) -> list[dict[str, Any]]:
        """Move, suspend, unsuspend, or flag cards."""
        return await _run_automation(
            automation.update_cards,
            principal,
            payload.card_ids,
            payload.deck,
            payload.suspended,
            payload.flag,
        )

    @api.delete("/cards")
    async def delete_cards(card_ids: QueryIds, principal: DestructivePrincipal) -> dict[str, Any]:
        """Delete single cards, and notes left without cards.

        Editing the note later can create the card again. To remove a card for good, delete
        its note or suspend the card.
        """
        return await _run_automation(automation.delete_cards, principal, card_ids)

    @api.post("/media", status_code=status.HTTP_201_CREATED)
    async def upload_media(file: UploadFile, principal: WritePrincipal) -> dict[str, Any]:
        """Store an image, audio, or video file and return the text that adds it to a note."""
        data = await file.read()
        return await _run_automation(
            automation.upload_media, principal, file.filename or "media", data
        )

    return api


async def _health(_request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def create_mcp_app(settings: Settings | None = None) -> ASGIApp:
    settings = settings or Settings.from_env()
    settings.ensure_directories()
    database = Database(settings.database_path)
    database.migrate()
    automation = AutomationClient(settings.automation_dir, settings.sync_internal_url, database)
    server = MCPServer(
        name="anki-sync-hub",
        title="Anki Sync Hub",
        description="Safely manage a self-hosted Anki collection.",
        instructions=(
            "Read before changing data. Keep batches small. Never delete decks, notes, or cards "
            "unless the user explicitly asked for deletion: it reaches every device and can't be "
            "undone here. Before changing or deleting existing cards, ask the user to sync their "
            "devices, or reviews that were not synced yet can be lost. If a change fails, check "
            "the current data before retrying. Changes are synchronized through the Anki protocol."
        ),
        version=__version__,
    )

    @server.tool(
        annotations=ToolAnnotations(
            title="List Anki decks",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        )
    )
    async def list_decks() -> list[dict[str, str | int]]:
        """List normal decks after pulling the latest collection state."""
        return await _run_tool("read", automation.list_decks)

    @server.tool(
        annotations=ToolAnnotations(
            title="Create Anki deck",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        )
    )
    async def create_deck(name: str) -> dict[str, str | int]:
        """Create a deck, or return the existing deck with the same name."""
        return await _run_tool("write", automation.create_deck, name)

    @server.tool(
        annotations=ToolAnnotations(
            title="Search Anki notes",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        )
    )
    async def search_notes(query: str, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        """Search notes using Anki's search syntax, returning at most 100 notes.

        Raise offset by limit to read the next page.
        """
        return await _run_tool("read", automation.search_notes, query, limit, offset)

    @server.tool(
        annotations=ToolAnnotations(
            title="Create Anki note",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        )
    )
    async def create_note(
        deck: str,
        fields: dict[str, str],
        note_type: str = "Basic",
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create one note, generate its cards, and synchronize the change."""
        return await _run_tool("write", automation.create_note, deck, fields, note_type, tags)

    @server.tool(
        annotations=ToolAnnotations(
            title="Rename Anki deck",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        )
    )
    async def rename_deck(deck_id: int, name: str) -> dict[str, str | int]:
        """Rename a deck and its subdecks, or move it under another deck with "Parent::Child"."""
        return await _run_tool("write", automation.rename_deck, deck_id, name)

    @server.tool(
        annotations=ToolAnnotations(
            title="Update Anki note",
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=True,
            openWorldHint=False,
        )
    )
    async def update_note(
        note_id: int, fields: dict[str, str] | None = None, tags: list[str] | None = None
    ) -> dict[str, Any]:
        """Replace the given fields of a note and leave the others as they are.

        If tags is given, it replaces all of the note's tags.
        """
        return await _run_tool("write", automation.update_note, note_id, fields, tags)

    @server.tool(
        annotations=ToolAnnotations(
            title="Search Anki cards",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        )
    )
    async def search_cards(query: str, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        """Search cards using Anki's search syntax, returning at most 100 cards.

        Each card has its deck, state, flag, and noteId; search_notes with "nid:<noteId>" returns
        its text. Raise offset by limit to read the next page.
        """
        return await _run_tool("read", automation.search_cards, query, limit, offset)

    @server.tool(
        annotations=ToolAnnotations(
            title="Update Anki cards",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        )
    )
    async def update_cards(
        card_ids: list[int],
        deck: str | None = None,
        suspended: bool | None = None,
        flag: int | None = None,
    ) -> list[dict[str, Any]]:
        """Move, suspend, unsuspend, or flag up to 100 cards. Omitted settings stay unchanged.

        The deck is created if it does not exist. Flags are 1 red, 2 orange, 3 green, 4 blue,
        5 pink, 6 turquoise, 7 purple; 0 removes the flag.
        """
        return await _run_tool("write", automation.update_cards, card_ids, deck, suspended, flag)

    @server.tool(
        annotations=ToolAnnotations(
            title="Delete Anki deck",
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=False,
            openWorldHint=False,
        )
    )
    async def delete_deck(deck_id: int, expected_cards: int = 0) -> dict[str, Any]:
        """Permanently delete a deck, its subdecks, their cards, and notes left without cards.

        Set expected_cards to the cardCount from list_decks, after the user has agreed to lose
        that many cards. Nothing is deleted if the number is different.
        """
        return await _run_tool("destructive", automation.delete_deck, deck_id, expected_cards)

    @server.tool(
        annotations=ToolAnnotations(
            title="Delete Anki notes",
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=False,
            openWorldHint=False,
        )
    )
    async def delete_notes(note_ids: list[int]) -> dict[str, Any]:
        """Permanently delete up to 100 notes and all of their cards."""
        return await _run_tool("destructive", automation.delete_notes, note_ids)

    @server.tool(
        annotations=ToolAnnotations(
            title="Delete Anki cards",
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=False,
            openWorldHint=False,
        )
    )
    async def delete_cards(card_ids: list[int]) -> dict[str, Any]:
        """Permanently delete up to 100 cards, and notes left without cards.

        Editing the note later can create a deleted card again. To remove one side of a note for
        good, suspend the card instead; to remove the whole note, use delete_notes.
        """
        return await _run_tool("destructive", automation.delete_cards, card_ids)

    @server.tool(
        annotations=ToolAnnotations(
            title="Upload Anki media",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        )
    )
    async def upload_media(filename: str, data_base64: str) -> dict[str, Any]:
        """Store a base64-encoded image, audio, or video file of at most 10 MB.

        Put the returned fieldText in a create_note field to show or play the file on a card.
        The stored filename can differ from the requested one, so always use the returned value.
        If you can make HTTP requests, POST the file to /api/v1/media with the same token
        instead of encoding it here; that also allows files of up to 50 MB.
        """
        with _reported_tool_errors():
            principal = _principal("write")
            return await anyio.to_thread.run_sync(
                automation.upload_media, principal, filename, _decode_base64_media(data_base64)
            )

    mcp_app = server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        host="0.0.0.0",
        max_request_body_size=MAX_MCP_BODY_BYTES,
    )

    study = StudyService(settings.study_dir, settings.sync_internal_url, database)
    study_api = create_study_api(database, study)

    @asynccontextmanager
    async def lifespan(_app: Starlette):
        async with (
            mcp_app.router.lifespan_context(mcp_app),
            study_api.router.lifespan_context(study_api),
        ):
            yield

    app = Starlette(
        routes=[
            Route("/health", _health, methods=["GET", "HEAD"]),
            Mount("/api/v1", app=_create_rest_api(automation)),
            Mount("/", app=mcp_app),
        ],
        lifespan=lifespan,
    )
    return StudyKeyMiddleware(BearerTokenMiddleware(app, database), study_api, database.study_key())
