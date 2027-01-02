"""The study app's own copy of each collection, and when it is synced.

The app is one more Anki client. Answers are written to its copy at once and sent to the sync
server later, so the copy is the only place that has them for a while. It is never thrown away
because a sync failed, and nothing here can send a whole collection to the server.
"""

from __future__ import annotations

import logging
import os
import shutil
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from zoneinfo import available_timezones

from anki import errors as anki_errors
from anki import sync_pb2
from anki.collection import Collection
from anki.sync import SyncAuth

from .db import Database
from .replica import NORMAL_SYNC_STATES, has_unsent_changes, wait_for_new_timestamp

LOGGER = logging.getLogger(__name__)

PULL_AFTER_SECONDS = 60
PUSH_AFTER_SECONDS = 120
RETRY_AFTER_SECONDS = 60
CLOSE_AFTER_SECONDS = 600
TICK_SECONDS = 5
# Anki's engine looks up the time zone at most once a second in each thread. A collection that is
# opened sooner after a change would still use the old one.
TIMEZONE_CACHE_SECONDS = 1.1


class StudyNotFound(RuntimeError):
    pass


class StudyConflict(RuntimeError):
    pass


class StudyUnavailable(RuntimeError):
    pass


class StudySession:
    """One account's collection. Hold `lock` for everything, the sync itself included."""

    def __init__(self, account_id: int, path: Path):
        self.account_id = account_id
        self.path = path
        self.lock = threading.Lock()
        self.collection: Collection | None = None
        # Answers the server does not have yet.
        self.unsent = 0
        # This file exists while any other change waits to be sent. The collection can't tell after
        # a restart, because an answer changes cards and decks too.
        self.change_marker = path.with_name("unsent-change")
        # Left by an earlier run. Its unsent answers are not counted until it is opened.
        self.recover = False
        self.failed = False
        self.server_is_empty = False
        # The server has another collection now, so nothing from this copy can be sent.
        self.needs_download = False
        self.synced_at: int | None = None
        self.used = self.attempted = self.synced = float("-inf")

    @property
    def changed(self) -> bool:
        return self.change_marker.exists()

    @property
    def pending(self) -> bool:
        return self.unsent > 0 or self.changed

    def count_unsent(self) -> None:
        if self.collection is not None:
            self.unsent = self.collection.db.scalar(
                "SELECT count() FROM revlog WHERE usn = -1 AND ease BETWEEN 1 AND 4"
            )

    def never_synced(self) -> bool:
        return not self.collection.db.scalar("SELECT ls FROM col")

    def open(self) -> None:
        self.collection = Collection(str(self.path))

    def close(self) -> None:
        collection, self.collection = self.collection, None
        if collection is not None:
            collection.close()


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
        if idle >= CLOSE_AFTER_SECONDS and not session.pending:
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
            stale = self._clock() - session.synced >= PULL_AFTER_SECONDS
            if (
                session.collection is None
                or session.failed
                or (fresh and stale and not session.pending)
            ):
                self._open_or_sync(session, host_key)
            session.used = self._clock()
            try:
                yield session
            finally:
                session.used = self._clock()
                session.count_unsent()

    def push(self, account_id: int) -> None:
        """Send the answers now, for example because the user leaves the review."""
        with self.open(account_id) as session:
            # After a failure, opening has just tried again.
            if session.pending and not session.failed:
                self._sync(session, self._host_key(account_id))

    def change[T](self, account_id: int, operation: Callable[[Collection], T]) -> T:
        """Make any change other than an answer, and send it at once.

        If it can't be sent, it is kept and tried again, like an answer.
        """
        with self.open(account_id) as session:
            host_key = self._host_key(account_id)
            # Another client may have added, emptied or replaced the collection since the last sync.
            # After a failure, opening has just tried.
            if not session.failed:
                self._open_or_sync(session, host_key)
            if session.server_is_empty:
                # Only a full upload could send it.
                raise StudyConflict("This account has no cards yet. Sync from Anki first.")
            if session.needs_download:
                raise StudyConflict("Another client replaced the collection. Nothing was changed.")
            result = operation(session.collection)
            session.change_marker.touch()
            if not session.failed:
                self._sync(session, host_key)
            return result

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
        failure changes nothing in the copy.
        """
        session.attempted = self._clock()
        auth = SyncAuth(hkey=host_key, endpoint=self.sync_endpoint)
        try:
            result = self._exchange(session, auth)
            if result != "failed":
                session.change_marker.unlink(missing_ok=True)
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
        if not session.failed:
            session.synced_at = int(time.time())
            session.synced = self._clock()
            wait_for_new_timestamp(session.collection)
        session.count_unsent()
        return result

    def _exchange(self, session: StudySession, auth: SyncAuth) -> str:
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
            # A download would drop it. It stays here until it can be replayed.
            LOGGER.warning(
                "Account %d needs a full download but has unsent changes, %d answers among them",
                session.account_id,
                session.unsent,
            )
            return "failed"
        self._download(session, auth)
        session.needs_download = False
        return "replaced"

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


def _apply_timezone(name: str) -> None:
    if os.environ.get("TZ") == name:
        return
    os.environ["TZ"] = name
    time.tzset()
    time.sleep(TIMEZONE_CACHE_SECONDS)
