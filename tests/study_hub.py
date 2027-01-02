"""A sync server, a second Anki client and the study service, for tests with real clients."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from anki.collection import Collection
from test_sync_integration import _available_port, _resolve_initial_sync, _wait_for_health

from anki_sync_hub.db import Database
from anki_sync_hub.security import derive_sync_host_key, hash_sync_password
from anki_sync_hub.study import StudyService

PASSWORD = "a long sync password"
ALICE = 1


class Hub:
    """A sync server that can be stopped, a phone, and the study service with its own clock."""

    def __init__(self, tmp_path: Path):
        self.path = tmp_path
        self.port = _available_port()
        (tmp_path / "port").write_text(str(self.port))
        self.endpoint = f"http://127.0.0.1:{self.port}/"
        self.password_hash = hash_sync_password(PASSWORD)
        self.host_key = derive_sync_host_key("alice", self.password_hash)
        self.database = Database(tmp_path / "control" / "control.db")
        self.database.migrate()
        self.database.create_sync_user("alice", self.password_hash, self.host_key)
        self.server: subprocess.Popen | None = None
        self.phones: list[Collection] = []
        self.services: list[StudyService] = []
        self.time = 1000.0
        self.start_server()

    def start_server(self) -> None:
        env = os.environ | {
            "SYNC_HOST": "127.0.0.1",
            "SYNC_PORT": str(self.port),
            "SYNC_BASE": str(self.path / "server"),
            "SYNC_USER1": f"alice:{self.password_hash}",
            "PASSWORDS_HASHED": "1",
        }
        self.server = subprocess.Popen(
            [sys.executable, "-m", "anki.syncserver"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _wait_for_health(self.port)

    def stop_server(self) -> None:
        if self.server is not None:
            self.server.terminate()
            self.server.wait(timeout=10)
            self.server = None

    def service(self) -> StudyService:
        """A service without its timer thread. Tests call tick() themselves."""
        service = StudyService(
            self.path / "study", self.endpoint, self.database, clock=lambda: self.time
        )
        self.services.append(service)
        return service

    def phone(
        self, notes: int = 0, prepare: Callable[[Collection], object] | None = None
    ) -> Collection:
        """A second client. `prepare` changes it before its first sync."""
        phone = Collection(str(self.path / f"phone-{len(self.phones)}.anki2"))
        self.phones.append(phone)
        for number in range(notes):
            note = phone.new_note(phone.models.by_name("Basic"))
            note["Front"] = f"card {number}"
            phone.add_note(note, 1)
        if prepare is not None:
            prepare(phone)
        _resolve_initial_sync(phone, self.auth(phone))
        phone.close()
        phone.reopen()
        return phone

    def auth(self, phone: Collection):
        return phone.sync_login("alice", PASSWORD, self.endpoint)

    def sync(self, phone: Collection) -> None:
        output = phone.sync_collection(self.auth(phone), sync_media=False)
        assert output.required == output.NO_CHANGES

    def close(self) -> None:
        for service in self.services:
            service.stop()
        for phone in self.phones:
            phone.close()
        self.stop_server()


def answer(collection: Collection, rating: int = 3, taken: int = 4200) -> int:
    queued = collection.sched.get_queued_cards(fetch_limit=1).cards[0]
    card = collection.get_card(queued.card.id)
    card.start_timer()
    answer = collection.sched.build_answer(card=card, states=queued.states, rating=rating - 1)
    answer.milliseconds_taken = taken
    collection.sched.answer_card(answer)
    return card.id


def study(service: StudyService, *ratings: int) -> list[int]:
    cards = []
    for rating in ratings:
        with service.open(ALICE) as session:
            cards.append(answer(session.collection, rating))
    return cards


def reviews(collection: Collection) -> list[list[int]]:
    return collection.db.all("SELECT cid, ease, time FROM revlog ORDER BY id")
