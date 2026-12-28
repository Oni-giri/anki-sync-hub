from __future__ import annotations

import json
import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from anki import errors as anki_errors
from anki import sync_pb2
from anki.collection import Collection
from anki.sync import SyncAuth

from .db import Database, MCPPrincipal
from .media import field_text, prepare_media

T = TypeVar("T")

MEDIA_SYNC_TIMEOUT_SECONDS = 300
MEDIA_SYNC_POLL_SECONDS = 0.05


class AutomationConflict(RuntimeError):
    pass


class AutomationUnavailable(RuntimeError):
    pass


class AutomationClient:
    """Operate on isolated client collections and synchronize via Anki's protocol."""

    def __init__(self, data_dir: Path, sync_endpoint: str, database: Database):
        self.data_dir = data_dir
        self.sync_endpoint = f"{sync_endpoint.rstrip('/')}/"
        self.database = database
        self._locks: dict[int, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    def list_decks(self, principal: MCPPrincipal) -> list[dict[str, str | int]]:
        def operation(collection: Collection) -> list[dict[str, str | int]]:
            return [
                {"id": deck.id, "name": deck.name}
                for deck in collection.decks.all_names_and_ids(include_filtered=False)
            ]

        return self._run(principal, "list_decks", operation, mutate=False)

    def create_deck(self, principal: MCPPrincipal, name: str) -> dict[str, str | int]:
        name = name.strip()
        if not name or len(name) > 250:
            raise ValueError("Deck name must contain 1-250 characters.")

        def operation(collection: Collection) -> dict[str, str | int]:
            deck_id = collection.decks.id(name, create=True)
            if deck_id is None:
                raise RuntimeError("Anki did not create the deck.")
            return {"id": deck_id, "name": collection.decks.name(deck_id)}

        return self._run(principal, "create_deck", operation, mutate=True)

    def search_notes(
        self, principal: MCPPrincipal, query: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        query = query.strip()
        if not query:
            raise ValueError("Search query must not be blank.")
        if len(query) > 2000:
            raise ValueError("Search query is too long.")
        if not 1 <= limit <= 100:
            raise ValueError("Limit must be between 1 and 100.")

        def operation(collection: Collection) -> list[dict[str, Any]]:
            try:
                note_ids = collection.find_notes(query)[:limit]
            except (anki_errors.SearchError, anki_errors.InvalidInput) as error:
                raise ValueError(f"Invalid search query: {error}") from error
            notes = []
            for note_id in note_ids:
                note = collection.get_note(note_id)
                notes.append(
                    {
                        "id": note.id,
                        "fields": dict(note.items()),
                        "tags": list(note.tags),
                    }
                )
            return notes

        return self._run(principal, "search_notes", operation, mutate=False)

    def create_note(
        self,
        principal: MCPPrincipal,
        deck: str,
        fields: dict[str, str],
        note_type: str = "Basic",
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        deck = deck.strip()
        if not deck or len(deck) > 250:
            raise ValueError("Deck name must contain 1-250 characters.")
        note_type = note_type.strip()
        if not note_type or len(note_type) > 250:
            raise ValueError("Note type must contain 1-250 characters.")
        if not fields:
            raise ValueError("At least one note field is required.")
        if len(fields) > 100 or any(len(value) > 100_000 for value in fields.values()):
            raise ValueError("The note exceeds the supported field limits.")
        cleaned_tags: list[str] = []
        for tag in tags or []:
            stripped = tag.strip()
            if not stripped:
                continue
            if any(char.isspace() for char in stripped):
                raise ValueError("Tags must not contain whitespace.")
            if len(stripped) > 100:
                raise ValueError("Tags must contain at most 100 characters.")
            cleaned_tags.append(stripped)

        def operation(collection: Collection) -> dict[str, Any]:
            model = collection.models.by_name(note_type)
            if model is None:
                raise ValueError(f"Unknown note type: {note_type}")
            deck_id = collection.decks.id(deck, create=True)
            if deck_id is None:
                raise RuntimeError("Anki did not create or resolve the deck.")
            note = collection.new_note(model)
            unknown = set(fields) - set(note.keys())
            if unknown:
                raise ValueError(f"Unknown fields for {note_type}: {', '.join(sorted(unknown))}")
            for field_name, value in fields.items():
                note[field_name] = value
            note.tags = cleaned_tags
            try:
                changes = collection.add_note(note, deck_id)
            except anki_errors.InvalidInput as error:
                raise ValueError(str(error)) from error
            return {
                "noteId": note.id,
                "cardCount": changes.count,
                "deck": collection.decks.name(deck_id),
            }

        return self._run(principal, "create_note", operation, mutate=True)

    def upload_media(self, principal: MCPPrincipal, filename: str, data: bytes) -> dict[str, Any]:
        desired_name, mime_type = prepare_media(filename, data)

        def operation(collection: Collection) -> dict[str, Any]:
            auth = SyncAuth(hkey=principal.host_key, endpoint=self.sync_endpoint)
            # Pull first so name collisions are detected locally instead of overwriting a
            # file another client already uploaded.
            self._synchronize_media(collection, auth)
            media_dir = Path(collection.media.dir())
            existing = {path.name for path in media_dir.iterdir()}
            # Anki renames the file if the name is taken by different content.
            stored_name = collection.media.write_data(desired_name, data)
            try:
                self._synchronize_media(collection, auth)
            except BaseException:
                # Otherwise a later upload would publish the file this request reports as failed.
                if stored_name not in existing:
                    (media_dir / stored_name).unlink(missing_ok=True)
                raise
            return {
                "filename": stored_name,
                "fieldText": field_text(stored_name, mime_type),
                "mimeType": mime_type,
                "size": len(data),
            }

        # The collection itself is unchanged, so only the media needs a second sync.
        return self._run(principal, "upload_media", operation, mutate=False, audit=True)

    def _run(
        self,
        principal: MCPPrincipal,
        action: str,
        operation: Callable[[Collection], T],
        *,
        mutate: bool,
        audit: bool = False,
    ) -> T:
        if not principal.host_key:
            raise AutomationUnavailable(
                "Sync credentials are not initialized for this account. Reset the sync password."
            )
        lock = self._lock_for(principal.sync_user_id)
        with lock:
            user_dir = self.data_dir / str(principal.sync_user_id)
            user_dir.mkdir(parents=True, exist_ok=True)
            collection_path = user_dir / "collection.anki2"
            initial_replica = not collection_path.exists()
            initial_sync_completed = False
            collection = Collection(str(collection_path))
            auth = SyncAuth(hkey=principal.host_key, endpoint=self.sync_endpoint)
            try:
                collection, pre_sync_state = self._synchronize(
                    collection,
                    collection_path,
                    auth,
                    allow_initial_download=initial_replica,
                )
                initial_sync_completed = True
                empty_server_bootstrap = (
                    pre_sync_state == sync_pb2.SyncCollectionResponse.NO_CHANGES
                    and self._collection_never_synced(collection)
                )
                result = operation(collection)
                if mutate:
                    collection, _ = self._synchronize(
                        collection,
                        collection_path,
                        auth,
                        allow_mutation_upload=empty_server_bootstrap,
                    )
                if mutate or audit:
                    self.database.add_audit_log(
                        principal.sync_user_id,
                        f"access-token:{principal.token_id}",
                        action,
                        json.dumps({"result": result}, separators=(",", ":"), default=str),
                    )
                return result
            finally:
                collection.close()
                if initial_replica and not initial_sync_completed:
                    self._cleanup_replica(user_dir)

    @staticmethod
    def _collection_never_synced(collection: Collection) -> bool:
        try:
            row = collection.db.first("SELECT ls, usn FROM col")
        except Exception:
            return False
        if row is None:
            return True
        return int(row[0] or 0) == 0 and int(row[1] or 0) <= 0

    @staticmethod
    def _cleanup_replica(user_dir: Path) -> None:
        shutil.rmtree(user_dir, ignore_errors=True)

    @staticmethod
    def _synchronize(
        collection: Collection,
        collection_path: Path,
        auth: SyncAuth,
        *,
        allow_initial_download: bool = False,
        allow_mutation_upload: bool = False,
    ) -> tuple[Collection, int]:
        try:
            output = collection.sync_collection(auth, sync_media=False)
            if output.required in {
                sync_pb2.SyncCollectionResponse.NO_CHANGES,
                sync_pb2.SyncCollectionResponse.NORMAL_SYNC,
            }:
                return collection, output.required
            if output.required == sync_pb2.SyncCollectionResponse.FULL_DOWNLOAD:
                collection.full_upload_or_download(
                    auth=auth, server_usn=output.server_media_usn, upload=False
                )
                collection.close()
                return Collection(str(collection_path)), output.required
            if output.required == sync_pb2.SyncCollectionResponse.FULL_UPLOAD:
                collection.full_upload_or_download(
                    auth=auth, server_usn=output.server_media_usn, upload=True
                )
                return collection, output.required
            if (
                output.required == sync_pb2.SyncCollectionResponse.FULL_SYNC
                and allow_initial_download
            ):
                collection.full_upload_or_download(
                    auth=auth, server_usn=output.server_media_usn, upload=False
                )
                collection.close()
                return Collection(str(collection_path)), output.required
            if (
                output.required == sync_pb2.SyncCollectionResponse.FULL_SYNC
                and allow_mutation_upload
            ):
                collection.full_upload_or_download(
                    auth=auth, server_usn=output.server_media_usn, upload=True
                )
                return collection, output.required
        except (anki_errors.NetworkError, anki_errors.SyncError) as error:
            raise AutomationUnavailable(f"Sync service error: {error}") from error
        raise AutomationConflict(
            "Anki requires a full-sync choice. Resolve it in the browser before retrying."
        )

    @staticmethod
    def _synchronize_media(collection: Collection, auth: SyncAuth) -> None:
        """Run Anki's background media sync to completion."""
        deadline = time.monotonic() + MEDIA_SYNC_TIMEOUT_SECONDS
        try:
            collection.sync_media(auth)
            # media_sync_status() raises if the background sync failed.
            while collection.media_sync_status().active:
                if time.monotonic() >= deadline:
                    collection.abort_media_sync()
                    raise AutomationUnavailable(
                        "Media sync is taking too long. Retry the request; downloads resume."
                    )
                time.sleep(MEDIA_SYNC_POLL_SECONDS)
        except (anki_errors.NetworkError, anki_errors.SyncError) as error:
            raise AutomationUnavailable(f"Media sync error: {error}") from error

    def _lock_for(self, sync_user_id: int) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault(sync_user_id, threading.Lock())
