"""The study app's own copy of each collection, and when it is synced.

The app is one more Anki client. Answers are written to its copy at once and sent to the sync
server later, so the copy is the only place that has them for a while. It is never thrown away
because a sync failed, and nothing here can send a whole collection to the server.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import unquote
from zoneinfo import available_timezones

from anki import errors as anki_errors
from anki import sync_pb2
from anki.cards import Card
from anki.collection import Collection
from anki.consts import (
    QUEUE_TYPE_MANUALLY_BURIED,
    QUEUE_TYPE_SIBLING_BURIED,
    QUEUE_TYPE_SUSPENDED,
)
from anki.scheduler.v3 import CardAnswer, SchedulingStates
from anki.stats_pb2 import GraphsResponse
from anki.sync import SyncAuth

from .db import Database
from .replica import NORMAL_SYNC_STATES, has_unsent_changes, wait_for_new_timestamp

LOGGER = logging.getLogger(__name__)

PULL_AFTER_SECONDS = 60
PUSH_AFTER_SECONDS = 120
RETRY_AFTER_SECONDS = 60
CLOSE_AFTER_SECONDS = 600
# A sync server that refuses is asked again at every request. One that hangs is not.
SLOW_SYNC_SECONDS = 2
TICK_SECONDS = 5
# Anki's engine looks up the time zone at most once a second in each thread. A collection that is
# opened sooner after a change would still use the old one.
TIMEZONE_CACHE_SECONDS = 1.1
# The engine's own limit.
UNDO_STEPS = 30


class StudyNotFound(RuntimeError):
    pass


class StudyConflict(RuntimeError):
    pass


class StudyUnavailable(RuntimeError):
    pass


@dataclass
class SavedState:
    """What a collection can't tell about itself, in a file beside it."""

    path: Path
    # Changes other than answers that wait to be sent. Their cards can't tell them from answers.
    changes: int = 0
    # While the copy is replaced: the schema time it had, and its unsent answers. Each has the time
    # in milliseconds, the card, the rating, the milliseconds taken, and whether the card was only
    # looked at in a filtered deck that doesn't reschedule.
    replaced_schema: int | None = None
    answers: list[list[int]] = field(default_factory=list)
    # What a replaced copy has cost, until the app has shown it.
    skipped_answers: int = 0
    lost_changes: int = 0

    @classmethod
    def load(cls, path: Path) -> SavedState:
        try:
            return cls(path, **json.loads(path.read_text()))
        except (FileNotFoundError, NotADirectoryError):
            pass
        except (TypeError, ValueError):
            LOGGER.exception("Could not read what was saved about a study copy")
        return cls(path)

    def save(self, **values: object) -> None:
        for name, value in values.items():
            setattr(self, name, value)
        content = {name: value for name, value in asdict(self).items() if name != "path"}
        unfinished = self.path.with_suffix(".tmp")
        with unfinished.open("w") as file:
            json.dump(content, file)
            file.flush()
            os.fsync(file.fileno())
        unfinished.replace(self.path)


@dataclass
class HandedCard:
    """The card the user is looking at, with the button times that were shown for it."""

    card_id: int
    reps: int
    modified: int
    states: SchedulingStates


@dataclass
class UndoStep:
    """One step in the engine's undo history. Without a card it only chose a deck."""

    answer_id: str = ""
    card_id: int = 0
    rating: int = 0


class StudySession:
    """One account's collection. Hold `lock` for everything, the sync itself included."""

    def __init__(self, account_id: int, path: Path):
        self.account_id = account_id
        self.path = path
        self.lock = threading.Lock()
        self.collection: Collection | None = None
        # Answers the server does not have yet.
        self.unsent = 0
        self.saved = SavedState.load(path.with_name("state.json"))
        # Left by an earlier run. Its unsent answers are not counted until it is opened.
        self.recover = False
        self.failed = False
        self.server_is_empty = False
        # The server has another collection now, so nothing from this copy can be sent.
        self.needs_download = False
        self.slow = False
        self.media_started = float("-inf")
        self.synced_at: int | None = None
        self.used = self.attempted = self.synced = float("-inf")
        # The day the engine has made its queue for.
        self.day: int | None = None
        # The review itself.
        self.handed: HandedCard | None = None
        self.steps: deque[UndoStep] = deque(maxlen=UNDO_STEPS)
        self.responses: OrderedDict[str, dict[str, object]] = OrderedDict()
        self.undone: UndoStep | None = None

    @property
    def pending(self) -> bool:
        saved = self.saved
        return self.unsent > 0 or saved.changes > 0 or saved.replaced_schema is not None

    def count_unsent(self) -> None:
        if self.collection is not None:
            self.unsent = self.collection.db.scalar(
                "SELECT count() FROM revlog WHERE usn = -1 AND ease BETWEEN 1 AND 4"
            )

    def never_synced(self) -> bool:
        return not self.collection.db.scalar("SELECT ls FROM col")

    @property
    def media_dir(self) -> Path:
        return self.path.with_suffix(".media")

    def open(self) -> None:
        if not self.media_dir.exists():
            # Anki would take missing files for deleted ones, and delete them on the server too.
            self.path.with_suffix(".media.db2").unlink(missing_ok=True)
        self.collection = Collection(str(self.path))

    def media_progress(self) -> int | None:
        """How many files came so far, or nothing if none are on their way."""
        try:
            status = self.collection.media_sync_status()
        except anki_errors.AnkiException as error:
            # It says so only once. The next sync goes on from there.
            self.media_started = float("-inf")
            LOGGER.warning(
                "Media sync failed for account %d: %s", self.account_id, type(error).__name__
            )
            return None
        if not status.active:
            return None
        # For example "Added: 120↑ 4↓".
        match = re.search(r"(\d+)\D*↓", status.progress.added)
        return int(match[1]) if match else 0

    def close(self) -> None:
        collection, self.collection = self.collection, None
        self.day = self.handed = self.undone = None
        self.steps.clear()
        # Closing stops the files that are on their way. They go on when it is opened again.
        self.media_started = float("-inf")
        if collection is not None:
            collection.close()

    def refresh(self) -> None:
        """Follow what ended the engine's undo history: a sync, or a new day."""
        today = self.collection.sched.today
        if today != self.day:
            # The engine sees a new day when it makes its queue. If that happened while it undoes
            # an answer, it would panic, and the collection could not even be closed.
            self.collection.sched.get_queued_cards(fetch_limit=0)
            self.day = today
        if not self.collection.undo_status().undo:
            self.steps.clear()


class StudyService:
    def __init__(
        self,
        data_dir: Path,
        sync_endpoint: str,
        database: Database,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.data_dir = data_dir
        self.sync_endpoint = f"{sync_endpoint.rstrip('/')}/"
        self.database = database
        self._clock = clock
        self._sessions: dict[int, StudySession] = {}
        self._sessions_guard = threading.Lock()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    # Life of the service

    def start(self) -> None:
        timezone = self.database.runtime_state("timezone")
        if timezone is not None:
            _apply_timezone(timezone[0])
        self._stopping.clear()
        # A copy can hold answers from before a restart. The first tick opens and syncs each one.
        for path in self.data_dir.glob("*/collection.anki2"):
            if path.parent.name.isdecimal():
                session = self._session(int(path.parent.name))
                session.recover = True
                session.used = self._clock()
        self._thread = threading.Thread(target=self._run, name="study-sync", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        if self._thread is not None:
            self._thread.join()
            self._thread = None
        for session in self._all_sessions():
            with session.lock:
                try:
                    # A change of time zone closes a collection without sending its answers.
                    if session.pending or session.recover:
                        self._open_or_sync(session, self._host_key(session.account_id))
                except (StudyNotFound, StudyUnavailable):
                    pass
                except Exception:
                    LOGGER.exception("Could not send the study copy %d", session.account_id)
                finally:
                    session.close()

    def _run(self) -> None:
        while not self._stopping.wait(TICK_SECONDS):
            self.tick()

    def tick(self) -> None:
        """Send what has waited long enough, and close what nobody uses."""
        for session in self._all_sessions():
            if self._stopping.is_set():
                return
            # A busy collection is in use, so there is nothing to do for it.
            if session.lock.acquire(blocking=False):
                try:
                    self._maintain(session)
                except StudyUnavailable:
                    pass
                except Exception:
                    LOGGER.exception("Could not maintain the study copy %d", session.account_id)
                finally:
                    session.lock.release()

    def _maintain(self, session: StudySession) -> None:
        now = self._clock()
        try:
            host_key = self._host_key(session.account_id)
        except StudyNotFound:
            # Switched off. Its answers stay on disk until it is switched on again.
            session.close()
            return
        idle = now - session.used
        due = session.recover or (
            session.pending and (session.failed or idle >= PUSH_AFTER_SECONDS)
        )
        if due and now - session.attempted >= RETRY_AFTER_SECONDS:
            self._open_or_sync(session, host_key)
        if idle < CLOSE_AFTER_SECONDS or session.pending or session.collection is None:
            return
        # Closing would stop the files that are on their way.
        if session.media_progress() is None:
            session.close()

    # Using a collection

    @contextmanager
    def open(self, account_id: int, *, fresh: bool = False) -> Iterator[StudySession]:
        """Lock an account's collection for one request.

        `fresh` is for Today: it gets what other devices synced, unless answers wait to be sent.
        """
        host_key = self._host_key(account_id)
        session = self._session(account_id)
        with session.lock:
            # After this, stop() would not close the collection again.
            if self._stopping.is_set():
                raise StudyUnavailable("The study service is stopping.")
            now = self._clock()
            stale = now - session.synced >= PULL_AFTER_SECONDS
            wait = session.slow and now - session.attempted < RETRY_AFTER_SECONDS
            if (
                session.collection is None
                or (session.failed and not wait)
                or (fresh and stale and not session.pending)
            ):
                self._open_or_sync(session, host_key)
            session.refresh()
            session.used = self._clock()
            try:
                yield session
            finally:
                session.used = self._clock()
                session.count_unsent()

    def push(self, account_id: int) -> None:
        """Send the answers now, for example because the user leaves the review."""
        with self.open(account_id) as session:
            self.send(session)

    def send(self, session: StudySession) -> None:
        """Send the answers of a session that is open."""
        # After a failure, opening has just tried again.
        if session.pending and not session.failed:
            self._sync(session, self._host_key(session.account_id))

    def change[T](self, account_id: int, operation: Callable[[Collection], T]) -> T:
        """Make any change other than an answer, and send it at once.

        If it can't be sent, it is kept and tried again, like an answer.
        """
        with self.open(account_id) as session:
            host_key = self._host_key(account_id)
            # Another client may have added, emptied or replaced the collection since the last sync.
            # After a failure, opening has just tried, or a server that hangs is left alone.
            if not session.failed:
                self._open_or_sync(session, host_key)
            if session.server_is_empty:
                # Only a full upload could send it.
                raise StudyConflict("This account has no cards yet. Sync from Anki first.")
            if session.needs_download:
                raise StudyConflict("Another client replaced the collection. Nothing was changed.")
            result = operation(session.collection)
            session.steps.clear()
            session.saved.save(changes=session.saved.changes + 1)
            if not session.failed:
                self._sync(session, host_key)
            return result

    def media_file(self, account_id: int, name: str) -> Path | None:
        """Find a file of a card. This needs no lock, so a sync doesn't hold images up."""
        self._host_key(account_id)
        folder = self._session(account_id).media_dir.resolve()
        # In a card, a name can be written with or without percent signs.
        for candidate in (name, unquote(name)):
            if candidate in {"", ".", ".."} or any(char in candidate for char in "/\\\0"):
                continue
            path = (folder / candidate).resolve()
            if path.parent == folder and path.is_file():
                return path
        return None

    def set_timezone(self, name: str) -> None:
        """Choose where the day starts at 4:00, for all accounts."""
        if name not in available_timezones():
            raise ValueError("Unknown time zone.")
        with self._sessions_guard:
            current = self.database.runtime_state("timezone")
            if current is not None and current[0] == name:
                return
            locked = list(self._sessions.values())
            for session in locked:
                session.lock.acquire()
            try:
                self.database.set_runtime_state("timezone", name)
                # An open collection keeps the zone it was opened with.
                for session in locked:
                    session.close()
                _apply_timezone(name)
            finally:
                for session in locked:
                    session.lock.release()

    def _host_key(self, account_id: int) -> str:
        host_key = self.database.study_host_key(account_id)
        if host_key is None:
            raise StudyNotFound("No such sync account.")
        if not host_key:
            raise StudyUnavailable("Reset the sync password of this account first.")
        return host_key

    def _session(self, account_id: int) -> StudySession:
        with self._sessions_guard:
            if account_id not in self._sessions:
                path = self.data_dir / str(account_id) / "collection.anki2"
                self._sessions[account_id] = StudySession(account_id, path)
            return self._sessions[account_id]

    def _all_sessions(self) -> list[StudySession]:
        with self._sessions_guard:
            return list(self._sessions.values())

    # Syncing. Every method below needs the session's lock.

    def _open_or_sync(self, session: StudySession, host_key: str) -> None:
        if session.collection is None:
            try:
                session.path.parent.mkdir(parents=True, exist_ok=True)
                session.open()
            except (anki_errors.AnkiException, OSError) as error:
                session.attempted = self._clock()
                session.failed = True
                raise StudyUnavailable(
                    "The study copy of this collection can't be opened."
                ) from error
            session.recover = False
        if self._sync(session, host_key) == "failed" and session.never_synced():
            # Without a first download there is nothing to study, and the empty copy would look
            # like an account without cards.
            session.close()
            raise StudyUnavailable("The cards can't be fetched, because syncing failed.")

    def _sync(self, session: StudySession, host_key: str) -> str:
        """Exchange changes with the server, and return what happened.

        "synced" or "replaced" if the server and the copy are equal now, and "failed" if not. A
        failure loses nothing that the copy had.
        """
        session.attempted = self._clock()
        started = time.monotonic()
        auth = SyncAuth(hkey=host_key, endpoint=self.sync_endpoint)
        try:
            result = self._exchange(session, auth)
            if result != "failed" and session.saved.changes:
                session.saved.save(changes=0)
        except (anki_errors.AnkiException, OSError) as error:
            LOGGER.warning(
                "Study sync failed for account %d: %s", session.account_id, type(error).__name__
            )
            result = "failed"
            if session.collection is None:
                with suppress(anki_errors.AnkiException):
                    session.open()
        if session.collection is None:
            session.failed = True
            raise StudyUnavailable("The study copy of this collection can't be opened.")
        session.failed = result == "failed"
        session.slow = session.failed and time.monotonic() - started > SLOW_SYNC_SECONDS
        if not session.failed:
            session.synced_at = int(time.time())
            session.synced = self._clock()
            wait_for_new_timestamp(session.collection)
            self._sync_media(session, auth)
        session.count_unsent()
        return result

    def _sync_media(self, session: StudySession, auth: SyncAuth) -> None:
        """Get new images and sounds in the background. Anki's engine has its own thread for it."""
        now = self._clock()
        if session.server_is_empty or now - session.media_started < PULL_AFTER_SECONDS:
            return
        if session.media_progress() is None:
            session.media_started = now
            session.collection.sync_media(auth)

    def _exchange(self, session: StudySession, auth: SyncAuth, *, again: int = 2) -> str:
        # A restart can have interrupted this.
        self._replay(session)
        collection = session.collection
        required = collection.sync_collection(auth, sync_media=False).required
        session.needs_download = False
        # An account that was never used has nothing in it, and gets nothing from here.
        session.server_is_empty = required in NORMAL_SYNC_STATES and session.never_synced()
        if session.server_is_empty:
            return "synced"
        if required in NORMAL_SYNC_STATES and has_unsent_changes(collection):
            # Anki saw the same modification time on both sides and sent nothing.
            # It can still be that millisecond.
            later = max(collection.mod + 1, time.time_ns() // 1_000_000)
            collection.db.execute("UPDATE col SET mod = ?", later)
            required = collection.sync_collection(auth, sync_media=False).required
        if required in NORMAL_SYNC_STATES:
            return "failed" if has_unsent_changes(collection) else "synced"

        session.count_unsent()
        if required == sync_pb2.SyncCollectionResponse.FULL_UPLOAD:
            # The server has no collection. Only Anki itself may give it one.
            session.server_is_empty = True
            return "failed" if session.pending else "synced"
        session.needs_download = True
        if session.pending:
            # The download replaces the only copy of these answers.
            session.saved.save(
                replaced_schema=collection.db.scalar("SELECT scm FROM col"),
                answers=collection.db.all(
                    "SELECT id, cid, ease, time, type = 3 AND factor = 0 FROM revlog "
                    "WHERE usn = -1 AND ease BETWEEN 1 AND 4 ORDER BY id"
                ),
            )
        self._download(session, auth)
        session.needs_download = False
        self._replay(session)
        session.count_unsent()
        if not session.unsent:
            return "replaced"
        # Another client can replace the collection again, but not without end.
        return self._exchange(session, auth, again=again - 1) if again else "failed"

    def _replay(self, session: StudySession) -> None:
        """Give the unsent answers of a replaced copy to the new one.

        Everything here can be repeated, because a restart can interrupt it at any point.
        """
        saved, collection = session.saved, session.collection
        if saved.replaced_schema is None:
            return
        if collection.db.scalar("SELECT scm FROM col") == saved.replaced_schema:
            # The download failed, so the answers are still in their cards.
            saved.save(replaced_schema=None, answers=[])
            return
        kept = sum(_replay_answer(collection, *answer) for answer in saved.answers)
        skipped = len(saved.answers) - kept
        LOGGER.warning(
            "The collection of account %d was replaced. Answers kept: %d, skipped: %d. "
            "Other changes lost: %d",
            session.account_id,
            kept,
            skipped,
            saved.changes,
        )
        saved.save(
            replaced_schema=None,
            answers=[],
            skipped_answers=saved.skipped_answers + skipped,
            lost_changes=saved.lost_changes + saved.changes,
            changes=0,
        )

    def _download(self, session: StudySession, auth: SyncAuth) -> None:
        """Replace the copy with the server's collection, and keep the old one beside it."""
        if not session.never_synced():
            session.close()
            # Copied and not moved, so that the copy is still in place if the download fails.
            backup = session.path.with_name("previous.anki2")
            unfinished = backup.with_suffix(".tmp")
            try:
                shutil.copyfile(session.path, unfinished)
                unfinished.replace(backup)
            finally:
                unfinished.unlink(missing_ok=True)
            session.open()
            LOGGER.warning(
                "Another client replaced the collection of account %d. The old copy is kept in %s",
                session.account_id,
                backup.name,
            )
        try:
            session.collection.full_upload_or_download(auth=auth, server_usn=None, upload=False)
        finally:
            session.close()
            session.open()


# The engine's private methods. Every use of `_backend` in the study app is here, with a test.


def scheduling_states(collection: Collection, card_id: int) -> SchedulingStates:
    """What each answer would do to a card, wherever it is in the queue."""
    return collection._backend.get_scheduling_states(card_id)


def graphs(collection: Collection, search: str, days: int) -> GraphsResponse:
    """What Anki's own statistics show for some cards and a number of days."""
    return collection._backend.graphs(search=search, days=days)


def stock_style(collection: Collection, stock_kind: int) -> str:
    """The style that Anki gives one of its own note types. The kinds count from 1."""
    return json.loads(collection._backend.get_stock_notetype_legacy(stock_kind - 1))["css"]


def _replay_answer(
    collection: Collection, answered_at: int, card_id: int, rating: int, taken: int, preview: int
) -> bool:
    """Answer a card again as it was answered then. Tell whether the collection has the answer."""
    if collection.db.scalar("SELECT 1 FROM revlog WHERE id = ? AND cid = ?", answered_at, card_id):
        return True
    # Answers, and "Forget" or "Set due date". A change of the FSRS settings (5) decides nothing.
    newer = "SELECT 1 FROM revlog WHERE cid = ? AND id > ? AND type != 5"
    if collection.db.scalar(newer, card_id, answered_at):
        return False
    try:
        card = collection.get_card(card_id)
    except anki_errors.NotFoundError:
        return False
    states = scheduling_states(collection, card_id)
    if states.current.filtered.HasField("preview"):
        if not preview:
            # Another client put it in a deck that doesn't reschedule, where this would not count.
            collection.set_deck([card_id], card.odid)
            card.load()
            states = scheduling_states(collection, card_id)
    elif preview:
        # The card has left that deck, so this would schedule it.
        return False
    queue = card.queue
    answer = build_answer(collection, card, states, rating, taken)
    answer.answered_at_millis = answered_at
    collection.sched.answer_card(answer)
    # Another client may have set it aside, and an answer ends that.
    if queue == QUEUE_TYPE_SUSPENDED:
        collection.sched.suspend_cards([card_id])
    elif queue in (QUEUE_TYPE_MANUALLY_BURIED, QUEUE_TYPE_SIBLING_BURIED):
        collection.sched.bury_cards([card_id], manual=queue == QUEUE_TYPE_MANUALLY_BURIED)
    return True


def build_answer(
    collection: Collection, card: Card, states: SchedulingStates, rating: int, taken: int
) -> CardAnswer:
    """`rating` is 1 to 4, as in the review history. The engine counts from 0."""
    card.start_timer()
    answer = collection.sched.build_answer(card=card, states=states, rating=rating - 1)
    # The engine limits this to the longest time of the deck.
    answer.milliseconds_taken = taken
    return answer


def _apply_timezone(name: str) -> None:
    if os.environ.get("TZ") == name:
        return
    os.environ["TZ"] = name
    time.tzset()
    time.sleep(TIMEZONE_CACHE_SECONDS)
