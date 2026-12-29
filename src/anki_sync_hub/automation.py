from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar

from anki import errors as anki_errors
from anki import sync_pb2
from anki.collection import Collection
from anki.consts import QUEUE_TYPE_SUSPENDED
from anki.decks import DEFAULT_DECK_ID
from anki.sync import SyncAuth
from anki.utils import ids2str

from .db import Database, MCPPrincipal
from .media import field_text, prepare_media
from .schemas import MAX_BATCH_SIZE, MAX_ID

if TYPE_CHECKING:
    # Importing these before anki.collection fails on a circular import.
    from anki.cards import Card
    from anki.notes import Note

T = TypeVar("T")
LOGGER = logging.getLogger(__name__)

MEDIA_SYNC_TIMEOUT_SECONDS = 300
MEDIA_SYNC_POLL_SECONDS = 0.05
NORMAL_SYNC_STATES = {
    sync_pb2.SyncCollectionResponse.NO_CHANGES,
    sync_pb2.SyncCollectionResponse.NORMAL_SYNC,
}
SYNCED_TABLES = (
    "notes",
    "cards",
    "revlog",
    "graves",
    "decks",
    "deck_config",
    "notetypes",
    "tags",
    "config",
)
CARD_STATES = ("new", "learning", "review", "relearning")
# A card in a filtered deck still belongs to the deck it was taken from.
HOME_DECK_SQL = "CASE WHEN odid = 0 THEN did ELSE odid END"


class AutomationConflict(RuntimeError):
    pass


class AutomationUnavailable(RuntimeError):
    pass


class AutomationNotFound(RuntimeError):
    pass


def _clean_name(value: str, label: str) -> str:
    value = value.strip()
    if not value or len(value) > 250:
        raise ValueError(f"{label} must contain 1-250 characters.")
    return value


def _clean_tags(tags: Sequence[str]) -> list[str]:
    cleaned: list[str] = []
    for tag in tags:
        stripped = tag.strip()
        if not stripped:
            continue
        if any(char.isspace() for char in stripped):
            raise ValueError("Tags must not contain whitespace.")
        if len(stripped) > 100:
            raise ValueError("Tags must contain at most 100 characters.")
        cleaned.append(stripped)
    return cleaned


def _check_fields(fields: dict[str, str]) -> None:
    if len(fields) > 100 or any(len(value) > 100_000 for value in fields.values()):
        raise ValueError("The note exceeds the supported field limits.")


def _check_search(query: str, limit: int, offset: int) -> str:
    query = query.strip()
    if not query:
        raise ValueError("Search query must not be blank.")
    if len(query) > 2000:
        raise ValueError("Search query is too long.")
    if not 1 <= limit <= MAX_BATCH_SIZE:
        raise ValueError(f"Limit must be between 1 and {MAX_BATCH_SIZE}.")
    if offset < 0:
        raise ValueError("Offset must not be negative.")
    return query


def _check_ids(ids: Sequence[int]) -> list[int]:
    unique = list(dict.fromkeys(ids))
    if not 1 <= len(unique) <= MAX_BATCH_SIZE:
        raise ValueError(f"Provide between 1 and {MAX_BATCH_SIZE} IDs.")
    if any(not 1 <= value <= MAX_ID for value in unique):
        raise ValueError("IDs must be positive 64-bit integers.")
    return unique


def _require_existing(collection: Collection, kind: str, ids: list[int]) -> None:
    """Reject the whole batch if any note or card is missing."""
    found = set(collection.db.list(f"SELECT id FROM {kind}s WHERE id IN {ids2str(ids)}"))
    missing = [str(value) for value in ids if value not in found]
    if missing:
        raise AutomationNotFound(f"No such {kind}: {', '.join(missing)}. Nothing was changed.")


def _has_unsent_changes(collection: Collection) -> bool:
    """Tell whether Anki skipped a change.

    It does so if the server was last modified in the same millisecond as the local collection.
    """
    pending = " UNION ALL ".join(f"SELECT 1 FROM {table} WHERE usn = -1" for table in SYNCED_TABLES)
    return bool(collection.db.scalar(f"SELECT EXISTS ({pending})"))


def _set_fields(note: Note, note_type: str, fields: dict[str, str]) -> None:
    unknown = set(fields) - set(note.keys())
    if unknown:
        raise ValueError(f"Unknown fields for {note_type}: {', '.join(sorted(unknown))}")
    for field_name, value in fields.items():
        note[field_name] = value


def _describe_note(note: Note) -> dict[str, Any]:
    return {
        "id": note.id,
        "noteType": note.note_type()["name"],
        "fields": dict(note.items()),
        "tags": list(note.tags),
        "cardIds": list(note.card_ids()),
    }


def _describe_card(collection: Collection, card: Card) -> dict[str, Any]:
    deck_id = card.odid or card.did
    try:
        template = card.template()["name"]
    except anki_errors.NotFoundError:
        # Merging edits from two clients can leave a card without its note.
        template = None
    return {
        "id": card.id,
        "noteId": card.nid,
        "deckId": deck_id,
        "deck": collection.decks.name(deck_id),
        "template": template,
        "state": CARD_STATES[card.type],
        "suspended": card.queue == QUEUE_TYPE_SUSPENDED,
        "flag": card.user_flag(),
        "intervalDays": max(card.ivl, 0),
        "reviews": card.reps,
        "lapses": card.lapses,
    }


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
            cards_in_deck = dict(
                collection.db.all(f"SELECT {HOME_DECK_SQL}, count() FROM cards GROUP BY 1")
            )
            # Include subdecks, as Anki does when it studies or deletes a deck.
            totals: Counter[str] = Counter()
            decks = collection.decks.all_names_and_ids(include_filtered=False)
            for deck in decks:
                path = deck.name.split("::")
                for depth in range(1, len(path) + 1):
                    totals["::".join(path[:depth])] += cards_in_deck.get(deck.id, 0)
            return [
                {"id": deck.id, "name": deck.name, "cardCount": totals[deck.name]} for deck in decks
            ]

        return self._run(principal, "list_decks", operation, mutate=False)

    def create_deck(self, principal: MCPPrincipal, name: str) -> dict[str, str | int]:
        name = _clean_name(name, "Deck name")

        def operation(collection: Collection) -> dict[str, str | int]:
            deck_id = collection.decks.id(name, create=True)
            if deck_id is None:
                raise RuntimeError("Anki did not create the deck.")
            return {"id": deck_id, "name": collection.decks.name(deck_id)}

        return self._run(principal, "create_deck", operation, mutate=True, kept=self._deck_kept)

    def rename_deck(self, principal: MCPPrincipal, deck_id: int, name: str) -> dict[str, str | int]:
        [deck_id] = _check_ids([deck_id])
        name = _clean_name(name, "Deck name")

        def operation(collection: Collection) -> dict[str, str | int]:
            self._require_deck(collection, deck_id)
            # Anki would otherwise pick a different name by appending "+".
            if collection.decks.id_for_name(name) not in {None, deck_id}:
                raise AutomationConflict(f"A deck named {name!r} already exists.")
            collection.decks.rename(deck_id, name)
            return {"id": deck_id, "name": collection.decks.name(deck_id)}

        return self._run(principal, "rename_deck", operation, mutate=True, kept=self._deck_kept)

    def delete_deck(
        self, principal: MCPPrincipal, deck_id: int, expected_cards: int = 0
    ) -> dict[str, Any]:
        [deck_id] = _check_ids([deck_id])

        def operation(collection: Collection) -> dict[str, Any]:
            name = self._require_deck(collection, deck_id)
            deck_ids = collection.decks.deck_and_child_ids(deck_id)
            if DEFAULT_DECK_ID in deck_ids:
                # Anki would delete its cards but keep the deck.
                default_name = collection.decks.name(DEFAULT_DECK_ID)
                raise ValueError(
                    f"Anki's default deck, {default_name!r}, can't be deleted. "
                    "Move it out of this deck, or delete or move its cards."
                )
            cards = collection.db.scalar(
                f"SELECT count() FROM cards WHERE {HOME_DECK_SQL} IN "
                # Deleting a filtered deck only returns its cards.
                f"{ids2str([i for i in deck_ids if not collection.decks.is_filtered(i)])}"
            )
            if cards != expected_cards:
                raise AutomationConflict(
                    f"Deck {name!r} contains {cards} cards including its subdecks, "
                    f"not {expected_cards}. Nothing was deleted. "
                    f"To delete them all, repeat with expected_cards={cards}."
                )
            notes_before = collection.note_count()
            collection.decks.remove([deck_id])
            return {
                "id": deck_id,
                "name": name,
                "deletedDecks": len(deck_ids),
                "deletedCards": cards,
                "deletedNotes": notes_before - collection.note_count(),
            }

        return self._run(principal, "delete_deck", operation, mutate=True)

    def search_notes(
        self, principal: MCPPrincipal, query: str, limit: int = 50, offset: int = 0
    ) -> list[dict[str, Any]]:
        query = _check_search(query, limit, offset)

        def operation(collection: Collection) -> list[dict[str, Any]]:
            try:
                note_ids = sorted(collection.find_notes(query))
            except (anki_errors.SearchError, anki_errors.InvalidInput) as error:
                raise ValueError(f"Invalid search query: {error}") from error
            return [
                _describe_note(collection.get_note(note_id))
                for note_id in note_ids[offset : offset + limit]
            ]

        return self._run(principal, "search_notes", operation, mutate=False)

    def create_note(
        self,
        principal: MCPPrincipal,
        deck: str,
        fields: dict[str, str],
        note_type: str = "Basic",
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        deck = _clean_name(deck, "Deck name")
        note_type = _clean_name(note_type, "Note type")
        if not fields:
            raise ValueError("At least one note field is required.")
        _check_fields(fields)
        cleaned_tags = _clean_tags(tags or [])

        def operation(collection: Collection) -> dict[str, Any]:
            model = collection.models.by_name(note_type)
            if model is None:
                raise ValueError(f"Unknown note type: {note_type}")
            note = collection.new_note(model)
            _set_fields(note, note_type, fields)
            note.tags = cleaned_tags
            existing_deck = collection.decks.by_name(deck)
            if existing_deck and existing_deck["dyn"]:
                # Anki would put the cards in the default deck instead.
                raise ValueError(f"Notes can't be added to the filtered deck {deck!r}.")
            deck_id = collection.decks.id(deck, create=True)
            if deck_id is None:
                raise RuntimeError("Anki did not create or resolve the deck.")
            changes = collection.add_note(note, deck_id)
            guids.append(note.guid)
            return {
                "noteId": note.id,
                "cardCount": changes.count,
                "deck": collection.decks.name(deck_id),
            }

        def kept(collection: Collection, result: dict[str, Any]) -> bool:
            # IDs are timestamps, so another client's new note can have the same one.
            guid = collection.db.scalar("SELECT guid FROM notes WHERE id = ?", result["noteId"])
            return guid == guids[0]

        guids: list[str] = []
        return self._run(principal, "create_note", operation, mutate=True, kept=kept)

    def update_note(
        self,
        principal: MCPPrincipal,
        note_id: int,
        fields: dict[str, str] | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        """Change the given fields; a list of tags replaces all of the note's tags."""
        [note_id] = _check_ids([note_id])
        if not fields and tags is None:
            raise ValueError("Provide the fields or tags to change.")
        _check_fields(fields or {})
        cleaned_tags = None if tags is None else _clean_tags(tags)

        def operation(collection: Collection) -> dict[str, Any]:
            _require_existing(collection, "note", [note_id])
            note = collection.get_note(note_id)
            _set_fields(note, note.note_type()["name"], fields or {})
            if cleaned_tags is not None:
                note.tags = cleaned_tags
            collection.update_note(note)
            return _describe_note(collection.get_note(note_id))

        def kept(collection: Collection, result: dict[str, Any]) -> bool:
            current = _describe_note(collection.get_note(note_id))
            return all(
                current["fields"].get(name) == result["fields"][name] for name in fields or {}
            ) and (tags is None or current["tags"] == result["tags"])

        # The log is kept forever, so it must not collect the text of notes.
        audit_detail = {"noteId": note_id, "fields": sorted(fields or {}), "tags": cleaned_tags}
        return self._run(
            principal,
            "update_note",
            operation,
            mutate=True,
            audit_detail=audit_detail,
            kept=kept,
        )

    def delete_notes(self, principal: MCPPrincipal, note_ids: Sequence[int]) -> dict[str, Any]:
        note_ids = _check_ids(note_ids)

        def operation(collection: Collection) -> dict[str, Any]:
            _require_existing(collection, "note", note_ids)
            cards_before = collection.card_count()
            collection.remove_notes(note_ids)
            return {
                "deletedNotes": len(note_ids),
                "deletedCards": cards_before - collection.card_count(),
                "noteIds": note_ids,
            }

        return self._run(principal, "delete_notes", operation, mutate=True)

    def search_cards(
        self, principal: MCPPrincipal, query: str, limit: int = 50, offset: int = 0
    ) -> list[dict[str, Any]]:
        query = _check_search(query, limit, offset)

        def operation(collection: Collection) -> list[dict[str, Any]]:
            try:
                card_ids = sorted(collection.find_cards(query))
            except (anki_errors.SearchError, anki_errors.InvalidInput) as error:
                raise ValueError(f"Invalid search query: {error}") from error
            return [
                _describe_card(collection, collection.get_card(card_id))
                for card_id in card_ids[offset : offset + limit]
            ]

        return self._run(principal, "search_cards", operation, mutate=False)

    def update_cards(
        self,
        principal: MCPPrincipal,
        card_ids: Sequence[int],
        deck: str | None = None,
        suspended: bool | None = None,
        flag: int | None = None,
    ) -> list[dict[str, Any]]:
        card_ids = _check_ids(card_ids)
        if deck is None and suspended is None and flag is None:
            raise ValueError("Provide the deck, suspended state, or flag to change.")
        if deck is not None:
            deck = _clean_name(deck, "Deck name")
        if flag is not None and not 0 <= flag <= 7:
            raise ValueError("Flag must be between 0 (none) and 7.")

        def operation(collection: Collection) -> list[dict[str, Any]]:
            _require_existing(collection, "card", card_ids)
            if deck is not None:
                deck_id = collection.decks.id(deck, create=True)
                if deck_id is None:
                    raise RuntimeError("Anki did not create or resolve the deck.")
                collection.set_deck(card_ids, deck_id)
            if suspended:
                collection.sched.suspend_cards(card_ids)
            elif suspended is False:
                # Anki's call also restores buried cards, which nobody asked for here.
                collection.sched.unsuspend_cards(
                    collection.db.list(
                        f"SELECT id FROM cards WHERE queue = {QUEUE_TYPE_SUSPENDED} "
                        f"AND id IN {ids2str(card_ids)}"
                    )
                )
            if flag is not None:
                collection.set_user_flag_for_cards(flag, card_ids)
            return describe(collection)

        def describe(collection: Collection) -> list[dict[str, Any]]:
            return [
                _describe_card(collection, collection.get_card(card_id)) for card_id in card_ids
            ]

        def kept(collection: Collection, result: list[dict[str, Any]]) -> bool:
            requested = {"deckId": deck, "suspended": suspended, "flag": flag}
            keys = [key for key, value in requested.items() if value is not None]
            return all(
                current[key] == card[key]
                for current, card in zip(describe(collection), result, strict=True)
                for key in keys
            )

        audit_detail = {"cardIds": card_ids, "deck": deck, "suspended": suspended, "flag": flag}
        return self._run(
            principal,
            "update_cards",
            operation,
            mutate=True,
            audit_detail=audit_detail,
            kept=kept,
        )

    def delete_cards(self, principal: MCPPrincipal, card_ids: Sequence[int]) -> dict[str, Any]:
        """Delete cards, and any note left without cards."""
        card_ids = _check_ids(card_ids)

        def operation(collection: Collection) -> dict[str, Any]:
            _require_existing(collection, "card", card_ids)
            notes_before = collection.note_count()
            collection.remove_cards_and_orphaned_notes(card_ids)
            return {
                "deletedCards": len(card_ids),
                "deletedNotes": notes_before - collection.note_count(),
                "cardIds": card_ids,
            }

        return self._run(principal, "delete_cards", operation, mutate=True)

    @staticmethod
    def _deck_kept(collection: Collection, result: dict[str, str | int]) -> bool:
        return collection.decks.name_if_exists(result["id"]) == result["name"]

    @staticmethod
    def _require_deck(collection: Collection, deck_id: int) -> str:
        name = collection.decks.name_if_exists(deck_id)
        if name is None:
            raise AutomationNotFound(f"No such deck: {deck_id}.")
        return name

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
        audit_detail: dict[str, Any] | None = None,
        kept: Callable[[Collection, T], bool] | None = None,
    ) -> T:
        """Pull, run the operation, and push its changes.

        If another client syncs at the same time, Anki may keep its version instead of ours.
        kept tells from the server's current data whether the requested change is still there.
        Deletions need no such check, because they always win.
        """
        if not principal.host_key:
            raise AutomationUnavailable(
                "Sync credentials are not initialized for this account. Reset the sync password."
            )
        lock = self._lock_for(principal.sync_user_id)
        with lock:
            user_dir = self.data_dir / str(principal.sync_user_id)
            user_dir.mkdir(parents=True, exist_ok=True)
            collection_path = user_dir / "collection.anki2"
            # Present while the server has everything the replica holds. Without it, the replica
            # may contain a change that was reported as failed, and a later request would publish
            # it, so the replica is thrown away and downloaded again. A file also covers a killed
            # process and replicas from versions before 0.1.13, which did not clean up.
            clean = user_dir / "clean"
            if not clean.exists():
                self._discard_replica(collection_path)
            collection = Collection(str(collection_path))
            auth = SyncAuth(hkey=principal.host_key, endpoint=self.sync_endpoint)
            try:
                collection, pull_state = self._pull(collection, collection_path, auth)
                clean.touch()
                first_upload = (
                    pull_state == sync_pb2.SyncCollectionResponse.NO_CHANGES
                    and self._collection_never_synced(collection)
                )
                if mutate:
                    self._wait_for_new_timestamp(collection)
                    clean.unlink()
                try:
                    result = operation(collection)
                except BaseException as error:
                    if not collection.undo_status().undo:
                        # Rejected before anything was changed.
                        clean.touch()
                    if isinstance(error, (anki_errors.FilteredDeckError, anki_errors.InvalidInput)):
                        raise ValueError(str(error)) from error
                    raise
                overtaken = False
                if mutate:
                    sync_number = self._sync_number(collection)
                    self._push(collection, auth, first_upload=first_upload)
                    overtaken = not first_upload and self._sync_number(collection) > sync_number + 1
                    if not overtaken:
                        clean.touch()
                if mutate or audit:
                    self._audit(
                        principal,
                        action,
                        {"result": result} if audit_detail is None else audit_detail,
                    )
                if overtaken and kept is not None:
                    # The replica can differ from the server now, so check a new download.
                    collection.close()
                    self._discard_replica(collection_path)
                    collection = Collection(str(collection_path))
                    try:
                        collection, _ = self._pull(collection, collection_path, auth)
                    except AutomationUnavailable as error:
                        raise AutomationConflict(
                            "The change was sent while another client was syncing, and the result "
                            "could not be checked. Check the current data before retrying."
                        ) from error
                    clean.touch()
                    self._require_kept(collection, kept, result)
                return result
            finally:
                collection.close()
                if not clean.exists():
                    self._discard_replica(collection_path)

    def _audit(self, principal: MCPPrincipal, action: str, detail: dict[str, Any]) -> None:
        try:
            self.database.add_audit_log(
                principal.sync_user_id,
                f"access-token:{principal.token_id}",
                action,
                json.dumps(detail, separators=(",", ":"), default=str),
            )
        except sqlite3.Error:
            # The change is already on the server. Reporting a failure would invite a retry, and
            # with it a duplicate note.
            LOGGER.exception("Could not write the audit log entry for %s", action)

    @staticmethod
    def _sync_number(collection: Collection) -> int:
        """Anki's update sequence number, which each sync that changes the server raises by one."""
        return int(collection.db.scalar("SELECT usn FROM col"))

    @staticmethod
    def _require_kept(
        collection: Collection, kept: Callable[[Collection, T], bool], result: T
    ) -> None:
        try:
            if kept(collection, result):
                return
        except anki_errors.NotFoundError:
            pass
        raise AutomationConflict(
            "Another client changed the same data at the same time, and at least part of this "
            "change was not kept. Check the current data before retrying."
        )

    @staticmethod
    def _wait_for_new_timestamp(collection: Collection) -> None:
        """Make sure the next change gets a later modification time than the last sync.

        Anki compares these times to decide whether there is anything to sync. A change made in
        the same millisecond as the pull before it would be reported as synced but never sent.
        """
        while time.time_ns() // 1_000_000 == collection.mod:
            time.sleep(0.001)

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
    def _discard_replica(collection_path: Path) -> None:
        """Remove the local collection, but keep the media, which is synced separately."""
        for suffix in ("", "-wal", "-shm", "-journal"):
            collection_path.with_name(collection_path.name + suffix).unlink(missing_ok=True)

    @staticmethod
    def _pull(
        collection: Collection, collection_path: Path, auth: SyncAuth
    ) -> tuple[Collection, int]:
        """Bring the replica up to date, letting the server win if a normal sync is impossible.

        The replica holds no changes of its own at this point. It must never be uploaded: another
        client may have emptied or replaced the server's collection on purpose.
        """
        try:
            output = collection.sync_collection(auth, sync_media=False)
            if output.required not in NORMAL_SYNC_STATES:
                collection.full_upload_or_download(
                    auth=auth, server_usn=output.server_media_usn, upload=False
                )
                collection.close()
                collection = Collection(str(collection_path))
        except (anki_errors.NetworkError, anki_errors.SyncError) as error:
            raise AutomationUnavailable(f"Sync service error: {error}") from error
        return collection, output.required

    @staticmethod
    def _push(collection: Collection, auth: SyncAuth, *, first_upload: bool) -> None:
        """Send a change to the server, or raise if the server did not accept it."""
        has_cards = not collection.is_empty()
        try:
            output = collection.sync_collection(auth, sync_media=False)
            if output.required in NORMAL_SYNC_STATES:
                if _has_unsent_changes(collection):
                    raise AutomationConflict(
                        "Another client synced at the same moment, so the change was not sent. "
                        "Nothing was changed. Retry the request."
                    )
                return
            # Anki asks for FULL_SYNC if both sides have cards or neither has. The server must
            # still be empty, or the upload would replace what another client just stored.
            server_is_empty = output.required == sync_pb2.SyncCollectionResponse.FULL_UPLOAD or (
                output.required == sync_pb2.SyncCollectionResponse.FULL_SYNC and not has_cards
            )
            if first_upload and server_is_empty:
                collection.full_upload_or_download(
                    auth=auth, server_usn=output.server_media_usn, upload=True
                )
                return
        except (anki_errors.NetworkError, anki_errors.SyncError) as error:
            reason = str(error).rstrip(".")
            raise AutomationUnavailable(
                f"Sync service error: {reason}. The change may or may not have been saved. "
                "Check the current data before retrying."
            ) from error
        raise AutomationConflict(
            "Another client replaced the collection during this request. Nothing was changed. "
            "Check the current data and retry."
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
