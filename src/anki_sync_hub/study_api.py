"""The study app's routes in the mcp service. Only the web service can call them."""

from __future__ import annotations

import hmac
from contextlib import asynccontextmanager
from typing import Annotated

import anyio
from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from starlette.responses import FileResponse, JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from . import (
    __version__,
    study_adding,
    study_decks,
    study_notes,
    study_review,
    study_slipping,
    study_stats,
)
from .db import Database
from .media import served_type
from .schemas import (
    StudyAdd,
    StudyAnswer,
    StudyNewNote,
    StudyNewPerDay,
    StudyNoteEdit,
    StudySeen,
    StudySlipping,
    StudyTimezone,
    StudyUndo,
)
from .study import StudyConflict, StudyInvalid, StudyNotFound, StudyService, StudyUnavailable

STUDY_PREFIX = "/internal/study"
# For a file that someone opens by itself. An SVG could run scripts otherwise.
MEDIA_HEADERS = {
    "Cache-Control": "private, max-age=86400",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
    "X-Content-Type-Options": "nosniff",
}
# A deck and its subdecks. Without it, all decks.
DeckQuery = Annotated[int | None, Query(alias="deck", ge=1)]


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


def create_study_api(database: Database, study: StudyService) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_api: FastAPI):
        await anyio.to_thread.run_sync(study.start)
        try:
            yield
        finally:
            await anyio.to_thread.run_sync(study.stop)

    api = FastAPI(
        title="Anki Sync Hub study API",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        # A redirect would send the browser to an internal address.
        redirect_slashes=False,
        lifespan=lifespan,
    )
    router = APIRouter(prefix=STUDY_PREFIX)

    def failed(status_code: int):
        async def respond(_request: Request, error: Exception) -> JSONResponse:
            return JSONResponse({"detail": str(error)}, status_code=status_code)

        return respond

    api.add_exception_handler(StudyNotFound, failed(404))
    api.add_exception_handler(StudyConflict, failed(409))
    api.add_exception_handler(StudyInvalid, failed(422))
    api.add_exception_handler(StudyUnavailable, failed(503))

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

    @router.put("/timezone")
    def set_timezone(payload: StudyTimezone) -> dict[str, str]:
        try:
            study.set_timezone(payload.timezone)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return {"timezone": payload.timezone}

    # Each route blocks on its account's lock and on the sync server, so none of them is async.

    @router.get("/accounts/{account_id}/today")
    def today(account_id: int) -> dict[str, object]:
        with study.open(account_id, fresh=True) as session:
            return study_stats.today(session) | study_slipping.count(session, database)

    @router.get("/accounts/{account_id}/next")
    def next_card(account_id: int, deck: DeckQuery = None) -> dict[str, object]:
        with study.open(account_id) as session:
            return study_review.next_card(session, deck)

    @router.post("/accounts/{account_id}/answers")
    def answer(account_id: int, payload: StudyAnswer, deck: DeckQuery = None):
        with study.open(account_id) as session:
            try:
                return study_review.answer(
                    session,
                    deck,
                    answer_id=payload.answer_id,
                    card_id=payload.card_id,
                    reps=payload.reps,
                    rating=payload.rating,
                    taken=payload.taken_ms,
                )
            except StudyConflict as error:
                current = study_review.current_card(session, deck)
                return JSONResponse({"detail": str(error)} | current, status_code=409)

    @router.post("/accounts/{account_id}/undo")
    def undo(
        account_id: int, payload: StudyUndo | None = None, deck: DeckQuery = None
    ) -> dict[str, object]:
        with study.open(account_id) as session:
            return study_review.undo(session, deck, payload.answer_id if payload else None)

    @router.get("/accounts/{account_id}/session")
    def session_since(
        account_id: int, since: Annotated[int, Query(ge=0)], deck: DeckQuery = None
    ) -> dict[str, object]:
        with study.open(account_id) as session:
            done = study_stats.session_since(session, since, deck)
            return done | study_slipping.count(session, database)

    @router.get("/accounts/{account_id}/sync")
    def sync_state(account_id: int) -> dict[str, object]:
        with study.open(account_id) as session:
            return study_review.sync_state(session)

    @router.post("/accounts/{account_id}/sync")
    def push(account_id: int) -> dict[str, object]:
        with study.open(account_id) as session:
            study.send(session)
            return study_review.sync_state(session)

    @router.post("/accounts/{account_id}/seen")
    def seen(account_id: int, payload: StudySeen) -> dict[str, object]:
        with study.open(account_id) as session:
            saved = session.saved
            saved.save(
                skipped_answers=max(0, saved.skipped_answers - payload.skipped_answers),
                lost_changes=max(0, saved.lost_changes - payload.lost_changes),
            )
            return study_review.sync_state(session)

    @router.get("/accounts/{account_id}/decks/{deck_id}")
    def deck(account_id: int, deck_id: int) -> dict[str, object]:
        with study.open(account_id) as session:
            return study_decks.deck(session, deck_id)

    @router.get("/accounts/{account_id}/decks/{deck_id}/cards")
    def cards(
        account_id: int,
        deck_id: int,
        search: Annotated[str, Query(max_length=200)] = "",
        limit: Annotated[int, Query(ge=1, le=50)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, object]:
        with study.open(account_id) as session:
            return study_decks.cards(session, deck_id, search, limit, offset)

    @router.put("/accounts/{account_id}/decks/{deck_id}/new-per-day")
    def set_new_per_day(
        account_id: int, deck_id: int, payload: StudyNewPerDay
    ) -> dict[str, object]:
        with study.open(account_id) as session:
            study.change(session, study_decks.set_new_per_day(deck_id, payload.value))
            return study_decks.deck(session, deck_id)

    @router.get("/accounts/{account_id}/adding")
    def adding(account_id: int) -> dict[str, object]:
        with study.open(account_id) as session:
            return study_adding.options(session) | study_slipping.count(session, database)

    @router.get("/accounts/{account_id}/duplicate")
    def duplicate(
        account_id: int, front: Annotated[str, Query(max_length=2000)]
    ) -> dict[str, object]:
        with study.open(account_id) as session:
            found = study_adding.duplicate(session.collection, front)
            return {"deck": found} | study_review.sync_state(session)

    @router.post("/accounts/{account_id}/preview")
    def preview(account_id: int, payload: StudyNewNote) -> dict[str, object]:
        with study.open(account_id) as session:
            cards = study_adding.preview(session, **payload.model_dump())
            return cards | study_review.sync_state(session)

    @router.post("/accounts/{account_id}/notes")
    def add_note(account_id: int, payload: StudyAdd) -> dict[str, object]:
        with study.open(account_id) as session:
            added = study.change(session, study_adding.add(session, **payload.model_dump()))
            return added | study_review.sync_state(session)

    @router.delete("/accounts/{account_id}/notes/{note_id}")
    def take_back(account_id: int, note_id: int) -> dict[str, object]:
        with study.open(account_id) as session:
            left = study.change(session, study_adding.take_back(session, note_id))
            return left | study_review.sync_state(session)

    @router.get("/accounts/{account_id}/notes/{note_id}")
    def note(account_id: int, note_id: int) -> dict[str, object]:
        with study.open(account_id) as session:
            found = study_notes.read_note(session.collection, note_id)
            return {"note": found} | study_review.sync_state(session)

    @router.patch("/accounts/{account_id}/notes/{note_id}", response_model=None)
    def edit_note(
        account_id: int, note_id: int, payload: StudyNoteEdit
    ) -> dict[str, object] | JSONResponse:
        with study.open(account_id) as session:
            try:
                edited = study.change(
                    session, study_notes.edit_note(note_id, payload.mod, payload.fields)
                )
            except study_notes.NoteChanged as error:
                body = {"detail": str(error), "note": error.note}
                return JSONResponse(body | study_review.sync_state(session), status_code=409)
            return {"note": edited} | study_review.sync_state(session)

    @router.get("/accounts/{account_id}/slipping")
    def slipping(account_id: int) -> dict[str, object]:
        with study.open(account_id, fresh=True) as session:
            return study_slipping.cards(session, database)

    @router.post("/accounts/{account_id}/slipping/{card_id}")
    def sort_out(account_id: int, card_id: int, payload: StudySlipping) -> dict[str, object]:
        with study.open(account_id) as session:
            return study_slipping.act(study, session, database, card_id, payload.action)

    @router.get("/accounts/{account_id}/progress")
    def progress(account_id: int) -> dict[str, object]:
        with study.open(account_id, fresh=True) as session:
            found = study_stats.progress(session)
            return found | study_slipping.count(session, database)

    @router.get("/accounts/{account_id}/media/{name:path}")
    def media(account_id: int, name: str) -> FileResponse:
        path = study.media_file(account_id, name)
        if path is None:
            # It can still be on its way.
            raise HTTPException(status_code=404, detail="No such file yet.")
        media_type = served_type(path.name)
        return FileResponse(
            path,
            media_type=media_type or "application/octet-stream",
            filename=None if media_type else path.name,
            headers=MEDIA_HEADERS,
        )

    api.include_router(router)
    return api
