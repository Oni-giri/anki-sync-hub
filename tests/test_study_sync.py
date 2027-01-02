"""The study app's sync rules, against the official sync server and a second real client."""

from __future__ import annotations

import errno
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from anki import errors as anki_errors
from anki import sync_pb2
from anki.collection import Collection
from study_hub import ALICE, Hub, answer, reviews, study
from test_sync_integration import _replace_server_collection

from anki_sync_hub.automation import AutomationClient
from anki_sync_hub.db import MCPPrincipal
from anki_sync_hub.study import (
    StudyConflict,
    StudyNotFound,
    StudyService,
    StudyUnavailable,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_NETWORK_TESTS") != "1",
    reason="set RUN_NETWORK_TESTS=1 to permit local loopback servers",
)


def test_first_pull_downloads_and_answers_reach_another_client(hub: Hub) -> None:
    phone = hub.phone(notes=3)
    service = hub.service()
    with service.open(ALICE) as session:
        assert session.collection.card_count() == 3
        assert not session.server_is_empty
        assert session.synced_at is not None

    cards = study(service, 1, 3, 4)
    service.push(ALICE)

    hub.sync(phone)
    assert reviews(phone) == [[cards[0], 1, 4200], [cards[1], 3, 4200], [cards[2], 4, 4200]]


def test_answers_wait_and_keep_undo_until_the_user_leaves(hub: Hub) -> None:
    phone = hub.phone(notes=3)
    service = hub.service()
    study(service, 3, 3)
    with service.open(ALICE) as session:
        assert session.unsent == 2
        assert session.collection.undo_status().undo == "Answer Card"
    hub.sync(phone)
    assert reviews(phone) == []

    service.push(ALICE)
    with service.open(ALICE) as session:
        assert session.unsent == 0
    hub.sync(phone)
    assert len(reviews(phone)) == 2


def test_first_pull_without_a_server_fails_and_can_be_repeated(hub: Hub) -> None:
    hub.phone(notes=1)
    hub.stop_server()
    service = hub.service()
    for _ in range(2):
        # An empty copy must not look like an account without cards.
        with pytest.raises(StudyUnavailable), service.open(ALICE):
            pass
    hub.start_server()
    with service.open(ALICE) as session:
        assert session.collection.card_count() == 1


def test_unused_account_is_empty_until_anki_uploads(hub: Hub) -> None:
    service = hub.service()
    with service.open(ALICE) as session:
        assert session.server_is_empty
    with pytest.raises(StudyConflict, match="Sync from Anki first"):
        service.change(ALICE, lambda collection: collection.decks.id("New"))

    hub.phone(notes=2)
    hub.time += 60
    with service.open(ALICE, fresh=True) as session:
        assert not session.server_is_empty
        assert session.collection.card_count() == 2


def test_failed_first_download_after_the_account_was_empty(hub: Hub, monkeypatch) -> None:
    services = [hub.service(), StudyService(hub.path / "study-2", hub.endpoint, hub.database)]
    hub.services.append(services[1])
    for service in services:
        with service.open(ALICE) as session:
            assert session.server_is_empty
    hub.phone(notes=2)
    hub.stop_server()
    full_sync = Collection.full_upload_or_download

    def cut_off(self, **kwargs):
        hub.stop_server()
        return full_sync(self, **kwargs)

    def pull() -> None:
        hub.time += 60
        with services[0].open(ALICE, fresh=True):
            pass

    def change() -> None:
        services[1].change(ALICE, lambda collection: collection.decks.id("New"))

    # The open but empty copy must not look like an account without cards.
    for service, request in zip(services, (pull, change), strict=True):
        hub.start_server()
        with monkeypatch.context() as patch:
            patch.setattr(Collection, "full_upload_or_download", cut_off)
            with pytest.raises(StudyUnavailable):
                request()
        with pytest.raises(StudyUnavailable), service.open(ALICE):
            pass
    hub.start_server()
    for service in services:
        with service.open(ALICE) as session:
            assert session.collection.card_count() == 2


def test_a_server_that_lost_its_collection_gets_nothing(hub: Hub) -> None:
    hub.phone(notes=2)
    service = hub.service()
    study(service, 3)
    hub.stop_server()
    shutil.rmtree(hub.path / "server")
    hub.start_server()

    service.push(ALICE)
    with service.open(ALICE) as session:
        assert session.server_is_empty
        assert session.unsent == 1
        assert session.collection.card_count() == 2
    assert hub.phone().card_count() == 0


def test_unsent_answer_survives_a_dead_server_and_a_restart(hub: Hub) -> None:
    phone = hub.phone(notes=2)
    service = hub.service()
    with service.open(ALICE):
        pass
    hub.stop_server()
    [card] = study(service, 2)
    service.push(ALICE)
    with service.open(ALICE) as session:
        assert (session.unsent, session.failed) == (1, True)
    service.stop()

    # The service starts again before the sync service does.
    restarted = hub.service()
    restarted.start()
    restarted.tick()
    with restarted.open(ALICE) as session:
        assert session.unsent == 1
        assert session.synced_at is None
        assert session.collection.sched.get_queued_cards(fetch_limit=2).new_count == 1

    # Nobody opens the app, and the answer arrives anyway.
    hub.start_server()
    hub.time += 59
    restarted.tick()
    hub.sync(phone)
    assert reviews(phone) == []
    hub.time += 1
    restarted.tick()
    hub.sync(phone)
    assert reviews(phone) == [[card, 2, 4200]]


def test_answer_survives_a_killed_process(hub: Hub) -> None:
    phone = hub.phone(notes=1)
    script = (
        "import os, signal, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from pathlib import Path\n"
        "from study_hub import ALICE, StudyService, Database, study\n"
        "root = Path(sys.argv[2])\n"
        "database = Database(root / 'control' / 'control.db')\n"
        "study(StudyService(root / 'study', sys.argv[3], database), 4)\n"
        "os.kill(os.getpid(), signal.SIGKILL)\n"
    )
    process = subprocess.run(
        [sys.executable, "-c", script, str(Path(__file__).parent), str(hub.path), hub.endpoint],
        capture_output=True,
        text=True,
    )
    assert process.returncode == -signal.SIGKILL, process.stderr
    hub.sync(phone)
    assert reviews(phone) == []

    service = hub.service()
    service.start()
    service.tick()
    hub.sync(phone)
    assert [ease for _card, ease, _time in reviews(phone)] == [4]


def test_idle_collection_is_sent_after_two_minutes_and_closed_after_ten(hub: Hub) -> None:
    phone = hub.phone(notes=2)
    service = hub.service()
    study(service, 3)
    [session] = service._all_sessions()

    hub.time += 119
    service.tick()
    assert session.unsent == 1
    hub.time += 1
    service.tick()
    assert session.unsent == 0
    hub.sync(phone)
    assert len(reviews(phone)) == 1

    hub.time += 479
    service.tick()
    assert session.collection is not None
    hub.time += 1
    service.tick()
    assert session.collection is None
    study(service, 3)


def test_unsent_answers_are_retried_every_minute_and_keep_the_collection_open(hub: Hub) -> None:
    hub.phone(notes=1)
    service = hub.service()
    study(service, 3)
    hub.stop_server()
    service.push(ALICE)
    [session] = service._all_sessions()
    for _ in range(12):
        hub.time += 60
        service.tick()
        assert session.attempted == hub.time
        hub.time += 1
        service.tick()
        assert session.attempted == hub.time - 1
    assert session.collection is not None
    assert session.unsent == 1

    # Any request tries again at once.
    hub.start_server()
    with service.open(ALICE) as session:
        assert (session.unsent, session.failed) == (0, False)


def test_stopping_the_service_sends_answers(hub: Hub) -> None:
    phone = hub.phone(notes=1)
    service = hub.service()
    study(service, 3)
    service.stop()
    hub.sync(phone)
    assert len(reviews(phone)) == 1


def test_stopping_the_service_sends_answers_of_closed_collections(hub: Hub) -> None:
    phone = hub.phone(notes=2)
    service = hub.service()
    study(service, 3)
    service.set_timezone("Europe/Riga")
    service.stop()
    hub.sync(phone)
    assert len(reviews(phone)) == 1

    # Left by an earlier run, and stopped again before the first tick.
    hub.stop_server()
    service = hub.service()
    study(service, 3)
    service.stop()
    hub.start_server()
    restarted = hub.service()
    restarted.start()
    restarted.stop()
    hub.sync(phone)
    assert len(reviews(phone)) == 2


def test_a_request_during_the_stop_does_not_open_the_collection_again(hub: Hub) -> None:
    hub.phone(notes=1)
    service = hub.service()
    refused = []

    def request() -> None:
        try:
            with service.open(ALICE):
                pass
        except StudyUnavailable as error:
            refused.append(str(error))

    stop = threading.Thread(target=service.stop)
    late = threading.Thread(target=request)
    with service.open(ALICE) as session:
        stop.start()
        assert service._stopping.wait(5)
        late.start()
    stop.join()
    late.join()
    assert refused == ["The study service is stopping."]
    assert session.collection is None

    service.start()
    with service.open(ALICE) as session:
        assert session.collection.card_count() == 1


def test_today_pulls_after_a_minute_but_not_while_answers_wait(hub: Hub) -> None:
    phone = hub.phone(notes=3)
    service = hub.service()
    with service.open(ALICE):
        pass
    answer(phone)
    hub.sync(phone)

    hub.time += 59
    with service.open(ALICE, fresh=True) as session:
        assert reviews(session.collection) == []
    hub.time += 1
    with service.open(ALICE) as session:
        assert reviews(session.collection) == []
    with service.open(ALICE, fresh=True) as session:
        assert len(reviews(session.collection)) == 1

    study(service, 3)
    hub.time += 60
    with service.open(ALICE, fresh=True) as session:
        assert session.unsent == 1
        assert session.collection.undo_status().undo == "Answer Card"


def test_other_changes_are_sent_at_once(hub: Hub) -> None:
    phone = hub.phone(notes=1)
    service = hub.service()
    study(service, 3)
    assert service.change(ALICE, lambda collection: collection.decks.id("From study")) > 1
    hub.sync(phone)
    assert phone.decks.id_for_name("From study")
    assert len(reviews(phone)) == 1


def test_changes_go_to_the_collection_the_server_has_now(hub: Hub) -> None:
    service = hub.service()
    with service.open(ALICE) as session:
        assert session.server_is_empty

    # Anki uploads the first cards, then replaces the collection, and Today is never asked for.
    phone = hub.phone(notes=2)
    service.change(ALICE, lambda collection: collection.decks.id("First"))
    hub.sync(phone)
    assert phone.decks.id_for_name("First")
    _replace_server_collection(phone, hub.path, keep_notes=True)
    service.change(ALICE, lambda collection: collection.decks.id("Second"))
    with service.open(ALICE) as session:
        assert (session.pending, session.failed) == (False, False)
        assert session.collection.decks.id_for_name("Second")
        assert "Extra" in session.collection.models.field_names(
            session.collection.models.by_name("Basic")
        )

    # The server loses everything. Nothing may be changed then, and an answer still waits.
    study(service, 3)
    hub.stop_server()
    shutil.rmtree(hub.path / "server")
    hub.start_server()
    with pytest.raises(StudyConflict, match="Sync from Anki first"):
        service.change(ALICE, lambda collection: collection.decks.id("Third"))
    with service.open(ALICE) as session:
        assert session.collection.decks.id_for_name("Third") is None
        assert session.unsent == 1


def test_a_change_that_was_not_sent_is_kept_and_sent_later(hub: Hub) -> None:
    phone = hub.phone(notes=2)
    service = hub.service()
    with service.open(ALICE):
        pass
    hub.stop_server()
    service.change(ALICE, lambda collection: collection.decks.id("Offline"))
    service.stop()

    hub.start_server()
    restarted = hub.service()
    restarted.start()
    restarted.tick()
    hub.sync(phone)
    assert phone.decks.id_for_name("Offline")


def test_a_change_lost_in_a_full_sync_is_reported(hub: Hub) -> None:
    phone = hub.phone(notes=2)
    service = hub.service()

    def change_while_replaced(collection: Collection) -> None:
        collection.decks.id("Lost")
        _replace_server_collection(phone, hub.path, keep_notes=True)

    service.change(ALICE, change_while_replaced)
    for current in (service, hub.service()):
        with current.open(ALICE) as session:
            assert (session.saved.changes, session.saved.lost_changes) == (0, 1)
            assert session.collection.decks.id_for_name("Lost") is None
        current.stop()


def test_a_change_is_not_lost_as_long_as_its_copy_is_there(hub: Hub, monkeypatch) -> None:
    phone = hub.phone(notes=2)
    service = hub.service()
    with service.open(ALICE):
        pass
    hub.stop_server()
    service.change(ALICE, lambda collection: collection.decks.id("Offline"))
    hub.start_server()
    _replace_server_collection(phone, hub.path, keep_notes=True)

    def broken(_self, **_kwargs):
        raise anki_errors.NetworkError("", None, None, None)

    with monkeypatch.context() as patch:
        patch.setattr(Collection, "full_upload_or_download", broken)
        for _ in range(2):
            with service.open(ALICE) as session:
                assert (session.saved.changes, session.saved.lost_changes) == (1, 0)
    with service.open(ALICE) as session:
        assert (session.saved.changes, session.saved.lost_changes) == (0, 1)


def test_nothing_is_changed_while_a_full_sync_waits(hub: Hub, monkeypatch) -> None:
    phone = hub.phone(notes=2)
    service = hub.service()
    study(service, 3)
    hub.stop_server()
    shutil.copytree(hub.path / "server", hub.path / "backup")
    hub.start_server()
    _replace_server_collection(phone, hub.path, keep_notes=True)

    def broken(_self, **_kwargs):
        raise anki_errors.NetworkError("", None, None, None)

    # The second time, the server can't be asked, but the copy is still known to be old.
    with monkeypatch.context() as patch:
        patch.setattr(Collection, "full_upload_or_download", broken)
        for _ in range(2):
            with pytest.raises(StudyConflict, match="Nothing was changed"):
                service.change(ALICE, lambda collection: collection.decks.id("Never sent"))
            with service.open(ALICE) as session:
                assert session.collection.decks.id_for_name("Never sent") is None
                assert (session.unsent, session.saved.changes) == (1, 0)
            hub.stop_server()

    # The owner restores a backup of the server, and everything can be sent again.
    shutil.rmtree(hub.path / "server")
    (hub.path / "backup").rename(hub.path / "server")
    hub.start_server()
    service.change(ALICE, lambda collection: collection.decks.id("Sent"))
    [session] = service._all_sessions()
    assert (session.unsent, session.saved.changes, session.failed) == (0, 0, False)
    assert session.saved.skipped_answers == 0


def test_a_restart_knows_answers_from_other_changes(hub: Hub) -> None:
    phone = hub.phone(notes=2)
    service = hub.service()
    study(service, 3)
    hub.stop_server()
    for changed in (False, True):
        if changed:
            service.change(ALICE, lambda collection: collection.decks.id("Offline"))
        service.stop()
        service = hub.service()
        service.start()
        service.tick()
        [session] = service._all_sessions()
        assert (session.unsent, session.saved.changes, session.failed) == (1, changed, True)

    hub.start_server()
    hub.time += 60
    service.tick()
    assert (session.unsent, session.saved.changes, session.failed) == (0, 0, False)
    hub.sync(phone)
    assert phone.decks.id_for_name("Offline")
    assert len(reviews(phone)) == 1


def test_a_rejected_change_does_not_keep_today_from_pulling(hub: Hub) -> None:
    phone = hub.phone(notes=2)
    service = hub.service()

    def reject(_collection: Collection) -> None:
        raise ValueError("rejected")

    with pytest.raises(ValueError, match="rejected"):
        service.change(ALICE, reject)
    answer(phone)
    hub.sync(phone)
    hub.time += 60
    with service.open(ALICE, fresh=True) as session:
        assert len(reviews(session.collection)) == 1


def test_answer_in_the_same_millisecond_as_a_sync_is_sent(hub: Hub, monkeypatch) -> None:
    phone = hub.phone(notes=2)
    service = hub.service()
    # Both sides have the same modification time after a normal sync, but not after a download.
    study(service, 3)
    service.push(ALICE)
    with service.open(ALICE) as session:
        synced = session.collection.mod
        answer(session.collection)
        session.collection.db.execute("UPDATE col SET mod = ?", synced)
    with monkeypatch.context() as patch:
        # It is still the same millisecond when the service finds out.
        patch.setattr(time, "time_ns", lambda: synced * 1_000_000)
        service.push(ALICE)
    # Opening it again would try again.
    assert (session.unsent, session.failed) == (0, False)
    hub.sync(phone)
    assert len(reviews(phone)) == 2


def test_replaced_collection_is_downloaded_and_the_old_copy_kept(hub: Hub) -> None:
    phone = hub.phone(notes=2)
    service = hub.service()
    study(service, 3)
    service.push(ALICE)
    hub.sync(phone)
    phone.remove_notes(phone.find_notes("front:*1"))
    _replace_server_collection(phone, hub.path, keep_notes=True)

    hub.time += 60
    with service.open(ALICE, fresh=True) as session:
        assert session.collection.card_count() == 1
        assert "Extra" in session.collection.models.field_names(
            session.collection.models.by_name("Basic")
        )
    previous = Collection(str(hub.path / "study" / "1" / "previous.anki2"))
    try:
        assert previous.card_count() == 2
        assert len(reviews(previous)) == 1
    finally:
        previous.close()


def test_account_emptied_by_another_client_is_empty_until_it_has_cards(hub: Hub) -> None:
    phone = hub.phone(notes=2)
    service = hub.service()
    with service.open(ALICE):
        pass
    _replace_server_collection(phone, hub.path, keep_notes=False)
    hub.time += 60
    with service.open(ALICE, fresh=True) as session:
        assert session.server_is_empty

    phone.close()
    phone.reopen()
    note = phone.new_note(phone.models.by_name("Basic"))
    note["Front"] = "new"
    phone.add_note(note, 1)
    hub.sync(phone)
    hub.time += 60
    with service.open(ALICE, fresh=True) as session:
        assert not session.server_is_empty
        assert session.collection.card_count() == 1


def test_failed_download_leaves_the_copy_usable(hub: Hub, monkeypatch) -> None:
    phone = hub.phone(notes=2)
    service = hub.service()
    study(service, 3)
    service.push(ALICE)
    hub.sync(phone)
    _replace_server_collection(phone, hub.path, keep_notes=True)

    full_sync = Collection.full_upload_or_download

    def cut_off(self, **kwargs):
        hub.stop_server()
        return full_sync(self, **kwargs)

    hub.time += 60
    with monkeypatch.context() as patch:
        patch.setattr(Collection, "full_upload_or_download", cut_off)
        with service.open(ALICE, fresh=True) as session:
            assert session.failed
            assert session.collection.card_count() == 2
            assert len(reviews(session.collection)) == 1
            answer(session.collection)
    hub.start_server()
    with service.open(ALICE) as session:
        assert (session.unsent, session.saved.skipped_answers) == (0, 0)
        assert len(reviews(session.collection)) == 2


def test_full_disk_keeps_the_copy_and_leaves_no_partial_file(hub: Hub, monkeypatch) -> None:
    phone = hub.phone(notes=2)
    service = hub.service()
    with service.open(ALICE):
        pass
    _replace_server_collection(phone, hub.path, keep_notes=True)

    def no_space(_source: Path, target: Path) -> None:
        target.write_bytes(b"partial")
        raise OSError(errno.ENOSPC, "No space left on device")

    hub.time += 60
    with monkeypatch.context() as patch:
        patch.setattr(shutil, "copyfile", no_space)
        with service.open(ALICE, fresh=True) as session:
            assert session.failed
            assert session.collection.card_count() == 2
    assert not list(session.path.parent.glob("previous*"))

    blocked = hub.path / "blocked"
    blocked.write_bytes(b"not a directory")
    service = StudyService(blocked, hub.endpoint, hub.database)
    with pytest.raises(StudyUnavailable), service.open(ALICE):
        pass


def test_a_copy_without_changes_does_not_stay_busy_after_a_restart(hub: Hub) -> None:
    hub.phone(notes=2)
    service = hub.service()
    with service.open(ALICE):
        pass
    service.stop()
    hub.stop_server()
    shutil.rmtree(hub.path / "server")

    # First the server is down, then it has lost its collection.
    for server_is_empty in (False, True):
        if server_is_empty:
            hub.start_server()
        restarted = hub.service()
        restarted.start()
        restarted.tick()
        [session] = restarted._all_sessions()
        assert session.server_is_empty == server_is_empty
        assert session.failed != server_is_empty
        assert not session.pending
        hub.time += 600
        restarted.tick()
        assert session.collection is None
        restarted.stop()


def test_switched_off_account_keeps_its_answers(hub: Hub) -> None:
    phone = hub.phone(notes=1)
    service = hub.service()
    [card] = study(service, 3)
    hub.database.set_sync_user_enabled(ALICE, False)
    for account in (ALICE, 99):
        with pytest.raises(StudyNotFound), service.open(account):
            pass
    hub.time += 120
    service.tick()
    [session] = service._all_sessions()
    assert session.collection is None

    hub.database.set_sync_user_enabled(ALICE, True)
    hub.time += 60
    service.tick()
    hub.sync(phone)
    assert reviews(phone) == [[card, 3, 4200]]


def test_api_changes_during_a_review_keep_working(hub: Hub) -> None:
    phone = hub.phone(notes=2)
    service = hub.service()
    automation = AutomationClient(hub.path / "automation", hub.endpoint, hub.database)
    principal = MCPPrincipal(1, ALICE, "alice", hub.host_key, frozenset({"read"}))
    study(service, 3)
    automation.create_note(principal, "Default", {"Front": "from MCP", "Back": ""})
    study(service, 3)
    service.push(ALICE)
    with service.open(ALICE) as session:
        assert session.collection.card_count() == 3
    hub.sync(phone)
    assert (phone.card_count(), len(reviews(phone))) == (3, 2)


def test_simultaneous_requests_share_one_collection(hub: Hub) -> None:
    hub.phone(notes=8)
    service = hub.service()
    errors = []

    def work() -> None:
        try:
            study(service, 3, 3)
            service.push(ALICE)
        except Exception as error:
            errors.append(error)

    threads = [threading.Thread(target=work) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    with service.open(ALICE) as session:
        assert len(reviews(session.collection)) == 8
        assert session.unsent == 0


def _day_start(collection: Collection, zone: str) -> datetime:
    # Anki uses the offset of this moment, also if the clock changes before the day starts.
    offset = datetime.now(ZoneInfo(zone)).utcoffset()
    return datetime.fromtimestamp(collection.sched.day_cutoff, timezone(offset))


def test_day_starts_at_four_in_the_chosen_time_zone(hub: Hub) -> None:
    hub.phone(notes=2)
    service = hub.service()
    study(service, 3)
    # Riga or Sydney has summer time now, whatever the date is.
    for zone in ("Europe/Riga", "Australia/Sydney", "UTC", "Europe/Riga"):
        service.set_timezone(zone)
        with service.open(ALICE) as session:
            start = _day_start(session.collection, zone)
            assert len(reviews(session.collection)) == 1
        assert (start.hour, start.minute) == (4, 0), zone
        assert timedelta() < start - datetime.now(ZoneInfo(zone)) <= timedelta(hours=25)
    service.stop()

    # The choice survives a restart.
    os.environ["TZ"] = "UTC"
    time.tzset()
    # Long enough for the engine to forget the zone it used last.
    time.sleep(1.1)
    restarted = hub.service()
    restarted.start()
    with restarted.open(ALICE) as session:
        assert _day_start(session.collection, "Europe/Riga").hour == 4


def test_unknown_time_zones_are_refused(hub: Hub) -> None:
    service = hub.service()
    for name in ("", "Riga", "../etc/passwd", "/etc/localtime", "UTC0", ":UTC", "europe/riga"):
        with pytest.raises(ValueError, match="Unknown time zone"):
            service.set_timezone(name)
    assert hub.database.runtime_state("timezone") is None


def test_a_server_that_always_wants_a_download_is_left_alone(hub: Hub, monkeypatch) -> None:
    hub.phone(notes=2)
    service = hub.service()
    study(service, 3)
    downloads = []

    def full_sync(self, _auth, **_options):
        return sync_pb2.SyncCollectionResponse(required=sync_pb2.SyncCollectionResponse.FULL_SYNC)

    def replaced(self, **_options):
        downloads.append(1)
        self.db.execute("UPDATE col SET scm = scm + 1")

    monkeypatch.setattr(Collection, "sync_collection", full_sync)
    monkeypatch.setattr(Collection, "full_upload_or_download", replaced)
    service.push(ALICE)
    [session] = service._all_sessions()
    assert (len(downloads), session.failed, session.unsent) == (3, True, 1)
    monkeypatch.undo()
    hub.time += 60
    service.tick()
    assert (session.failed, session.unsent) == (False, 0)
