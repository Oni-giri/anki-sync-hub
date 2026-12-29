from __future__ import annotations

import os
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

import pytest
from anki import sync_pb2
from anki.collection import Collection
from anki.errors import SyncError

from anki_sync_hub.automation import (
    AutomationClient,
    AutomationConflict,
    AutomationNotFound,
    AutomationUnavailable,
)
from anki_sync_hub.db import Database, MCPPrincipal
from anki_sync_hub.security import derive_sync_host_key, hash_sync_password

PNG = b"\x89PNG\r\n\x1a\n"

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_NETWORK_TESTS") != "1",
    reason="set RUN_NETWORK_TESTS=1 to permit local loopback servers",
)


def _available_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_health(port: int) -> None:
    health_url = f"http://127.0.0.1:{port}/health"
    for _ in range(100):
        try:
            if urllib.request.urlopen(health_url, timeout=0.2).status == 200:
                return
        except OSError:
            time.sleep(0.05)
    raise AssertionError("Official sync server did not become healthy")


@contextmanager
def _sync_server(tmp_path: Path):
    port = _available_port()
    password = "a long sync password"
    password_hash = hash_sync_password(password)
    env = os.environ.copy()
    env.update(
        {
            "SYNC_HOST": "127.0.0.1",
            "SYNC_PORT": str(port),
            "SYNC_BASE": str(tmp_path / "server"),
            "SYNC_USER1": f"alice:{password_hash}",
            "PASSWORDS_HASHED": "1",
        }
    )
    process = subprocess.Popen(
        [sys.executable, "-m", "anki.syncserver"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_for_health(port)
        yield port, password, password_hash
    finally:
        process.terminate()
        process.wait(timeout=10)


def _resolve_initial_sync(collection: Collection, auth) -> None:
    output = collection.sync_collection(auth, sync_media=False)
    if output.required == sync_pb2.SyncCollectionResponse.FULL_DOWNLOAD:
        collection.full_upload_or_download(
            auth=auth, server_usn=output.server_media_usn, upload=False
        )
    elif output.required == sync_pb2.SyncCollectionResponse.FULL_UPLOAD:
        collection.full_upload_or_download(
            auth=auth, server_usn=output.server_media_usn, upload=True
        )
    else:
        assert output.required in {
            sync_pb2.SyncCollectionResponse.NO_CHANGES,
            sync_pb2.SyncCollectionResponse.NORMAL_SYNC,
        }


def test_generated_phc_hash_authenticates_with_official_server(tmp_path: Path) -> None:
    with _sync_server(tmp_path) as (port, password, _password_hash):
        collection = Collection(str(tmp_path / "client.anki2"))
        try:
            auth = collection.sync_login("alice", password, f"http://127.0.0.1:{port}/")
            assert auth.hkey
        finally:
            collection.close()


def test_automation_client_mutates_through_sync_protocol(tmp_path: Path) -> None:
    with _sync_server(tmp_path) as (port, password, password_hash):
        endpoint = f"http://127.0.0.1:{port}/"
        seed = Collection(str(tmp_path / "seed.anki2"))
        auth = seed.sync_login("alice", password, endpoint)
        model = seed.models.by_name("Basic")
        assert model is not None
        note = seed.new_note(model)
        note["Front"] = "Seed question"
        note["Back"] = "Seed answer"
        deck_id = seed.decks.id("Seed", create=True)
        assert deck_id is not None
        seed.add_note(note, deck_id)
        seed.save()
        _resolve_initial_sync(seed, auth)
        seed.close()

        database = Database(tmp_path / "control" / "control.db")
        database.migrate()
        host_key = derive_sync_host_key("alice", password_hash)
        user = database.create_sync_user("alice", password_hash, host_key)
        principal = MCPPrincipal(1, user.id, user.username, host_key, frozenset({"read", "write"}))
        automation = AutomationClient(tmp_path / "automation", endpoint, database)

        assert "Seed" in {deck["name"] for deck in automation.list_decks(principal)}
        created = automation.create_note(
            principal,
            "Seed",
            {"Front": "Automation question", "Back": "Automation answer"},
            tags=["mcp"],
        )
        assert created["cardCount"] == 1

        verifier = Collection(str(tmp_path / "verifier.anki2"))
        try:
            verifier_auth = verifier.sync_login("alice", password, endpoint)
            _resolve_initial_sync(verifier, verifier_auth)
            note_ids = verifier.find_notes('"Automation question"')
            assert len(note_ids) == 1
            assert verifier.get_note(note_ids[0])["Back"] == "Automation answer"
        finally:
            verifier.close()


def test_automation_client_bootstraps_from_empty_server(tmp_path: Path) -> None:
    with _sync_server(tmp_path) as (port, _password, password_hash):
        endpoint = f"http://127.0.0.1:{port}/"
        database = Database(tmp_path / "control" / "control.db")
        database.migrate()
        host_key = derive_sync_host_key("alice", password_hash)
        user = database.create_sync_user("alice", password_hash, host_key)
        principal = MCPPrincipal(1, user.id, user.username, host_key, frozenset({"read", "write"}))
        automation = AutomationClient(tmp_path / "automation", endpoint, database)

        assert "Default" in {deck["name"] for deck in automation.list_decks(principal)}
        assert automation.create_deck(principal, "Created through API")["name"] == (
            "Created through API"
        )
        with pytest.raises(ValueError, match="Invalid search query"):
            automation.search_notes(principal, "deck:(")


def _sync_media(collection: Collection, auth) -> None:
    collection.sync_media(auth)
    while collection.media_sync_status().active:
        time.sleep(0.02)


def test_uploaded_media_reaches_other_clients_without_overwriting(tmp_path: Path) -> None:
    with _sync_server(tmp_path) as (port, password, password_hash):
        endpoint = f"http://127.0.0.1:{port}/"
        database = Database(tmp_path / "control" / "control.db")
        database.migrate()
        host_key = derive_sync_host_key("alice", password_hash)
        user = database.create_sync_user("alice", password_hash, host_key)
        principal = MCPPrincipal(1, user.id, user.username, host_key, frozenset({"read", "write"}))
        automation = AutomationClient(tmp_path / "automation", endpoint, database)

        phone = Collection(str(tmp_path / "phone.anki2"))
        try:
            auth = phone.sync_login("alice", password, endpoint)
            existing = PNG + b"from the phone"
            assert phone.media.write_data("cat & dog.png", existing) == "cat & dog.png"
            _sync_media(phone, auth)

            uploaded = PNG + b"from the api"
            image = automation.upload_media(principal, "cat & dog.png", uploaded)
            assert image["filename"] != "cat & dog.png"
            assert automation.upload_media(principal, "cat & dog.png", uploaded) == image
            sound = automation.upload_media(principal, "meow", b"ID3 meow")
            assert sound["fieldText"] == "[sound:meow.mp3]"
            automation.create_note(
                principal, "Pets", {"Front": image["fieldText"], "Back": sound["fieldText"]}
            )

            _resolve_initial_sync(phone, auth)
            phone.close()
            phone = Collection(str(tmp_path / "phone.anki2"))
            _sync_media(phone, auth)
            media = Path(phone.media.dir())
            assert (media / "cat & dog.png").read_bytes() == existing
            assert (media / image["filename"]).read_bytes() == uploaded
            assert (media / "meow.mp3").read_bytes() == b"ID3 meow"
            # Anki resolves the note's references to the stored files.
            check = phone.media.check()
            assert list(check.missing) == []
            assert list(check.unused) == ["cat & dog.png"]
        finally:
            phone.close()


def test_failed_upload_is_not_published_later(tmp_path: Path, monkeypatch) -> None:
    with _sync_server(tmp_path) as (port, password, password_hash):
        endpoint = f"http://127.0.0.1:{port}/"
        database = Database(tmp_path / "control" / "control.db")
        database.migrate()
        host_key = derive_sync_host_key("alice", password_hash)
        user = database.create_sync_user("alice", password_hash, host_key)
        principal = MCPPrincipal(1, user.id, user.username, host_key, frozenset({"read", "write"}))
        automation = AutomationClient(tmp_path / "automation", endpoint, database)
        automation.upload_media(principal, "kept.png", PNG)

        synchronize = AutomationClient._synchronize_media
        calls = []

        def fail_on_push(collection, auth):
            calls.append(None)
            if len(calls) % 2 == 0:
                raise AutomationUnavailable("offline")
            synchronize(collection, auth)

        with monkeypatch.context() as patch:
            patch.setattr(AutomationClient, "_synchronize_media", staticmethod(fail_on_push))
            for name, data in (("failed.png", PNG + b"failed"), ("kept.png", PNG)):
                with pytest.raises(AutomationUnavailable):
                    automation.upload_media(principal, name, data)
        automation.upload_media(principal, "later.png", PNG + b"later")

        phone = Collection(str(tmp_path / "phone.anki2"))
        try:
            _sync_media(phone, phone.sync_login("alice", password, endpoint))
            stored = {path.name for path in Path(phone.media.dir()).iterdir()}
            assert stored == {"kept.png", "later.png"}
        finally:
            phone.close()


def test_media_sync_failures_are_reported(tmp_path: Path, monkeypatch) -> None:
    from anki.sync import SyncAuth

    from anki_sync_hub import automation as automation_module

    with _sync_server(tmp_path) as (port, password, _password_hash):
        endpoint = f"http://127.0.0.1:{port}/"
        collection = Collection(str(tmp_path / "client.anki2"))
        try:
            auth = collection.sync_login("alice", password, endpoint)
            with pytest.raises(automation_module.AutomationUnavailable, match="Media sync error"):
                AutomationClient._synchronize_media(
                    collection, SyncAuth(hkey="wrong", endpoint=endpoint)
                )
            monkeypatch.setattr(automation_module, "MEDIA_SYNC_TIMEOUT_SECONDS", -1)
            with pytest.raises(automation_module.AutomationUnavailable, match="too long"):
                AutomationClient._synchronize_media(collection, auth)
        finally:
            collection.close()


def test_failed_initial_replica_sync_cleans_up_for_retry(tmp_path: Path) -> None:
    with _sync_server(tmp_path) as (port, password, password_hash):
        endpoint = f"http://127.0.0.1:{port}/"
        seed = Collection(str(tmp_path / "seed.anki2"))
        auth = seed.sync_login("alice", password, endpoint)
        model = seed.models.by_name("Basic")
        assert model is not None
        note = seed.new_note(model)
        note["Front"] = "Recovered question"
        note["Back"] = "Recovered answer"
        deck_id = seed.decks.id("Recovered", create=True)
        assert deck_id is not None
        seed.add_note(note, deck_id)
        _resolve_initial_sync(seed, auth)
        seed.close()

        database = Database(tmp_path / "control" / "control.db")
        database.migrate()
        host_key = derive_sync_host_key("alice", password_hash)
        user = database.create_sync_user("alice", password_hash, host_key)
        principal = MCPPrincipal(1, user.id, user.username, host_key, frozenset({"read", "write"}))

        offline = AutomationClient(tmp_path / "automation", "http://127.0.0.1:9/", database)
        with pytest.raises(AutomationUnavailable):
            offline.list_decks(principal)
        assert not (tmp_path / "automation" / str(user.id) / "collection.anki2").exists()

        online = AutomationClient(tmp_path / "automation", endpoint, database)
        assert "Recovered" in {deck["name"] for deck in online.list_decks(principal)}


def test_supervisor_reloads_password_without_container_restart(tmp_path: Path) -> None:
    port = _available_port()
    data_dir = tmp_path / "hub"
    database = Database(data_dir / "control" / "control.db")
    database.migrate()
    old_password = "the first long password"
    old_hash = hash_sync_password(old_password)
    user = database.create_sync_user("alice", old_hash, derive_sync_host_key("alice", old_hash))
    env = os.environ.copy()
    env.update(
        {
            "ANKI_HUB_DATA_DIR": str(data_dir),
            "ANKI_HUB_SYNC_PORT": str(port),
        }
    )
    supervisor = subprocess.Popen(
        [sys.executable, "-m", "anki_sync_hub.cli", "sync-supervisor"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_for_health(port)
        first_client = Collection(str(tmp_path / "first-client.anki2"))
        try:
            assert first_client.sync_login("alice", old_password, f"http://127.0.0.1:{port}/").hkey
        finally:
            first_client.close()

        new_password = "the replacement long password"
        new_hash = hash_sync_password(new_password)
        assert database.update_sync_password(
            user.id, new_hash, derive_sync_host_key("alice", new_hash)
        )

        for attempt in range(50):
            candidate = Collection(str(tmp_path / f"reload-client-{attempt}.anki2"))
            try:
                candidate.sync_login("alice", new_password, f"http://127.0.0.1:{port}/")
                break
            except Exception:
                time.sleep(0.1)
            finally:
                candidate.close()
        else:
            raise AssertionError("Supervisor did not reload the new password")

        rejected = Collection(str(tmp_path / "rejected-client.anki2"))
        try:
            with pytest.raises(SyncError):
                rejected.sync_login("alice", old_password, f"http://127.0.0.1:{port}/")
        finally:
            rejected.close()
    finally:
        supervisor.terminate()
        supervisor.wait(timeout=15)


@contextmanager
def _hub(tmp_path: Path):
    """Yield an automation client, its principal, and a function returning a fresh Anki client."""
    with _sync_server(tmp_path) as (port, password, password_hash):
        (tmp_path / "port").write_text(str(port))
        endpoint = f"http://127.0.0.1:{port}/"
        database = Database(tmp_path / "control" / "control.db")
        database.migrate()
        host_key = derive_sync_host_key("alice", password_hash)
        user = database.create_sync_user("alice", password_hash, host_key)
        principal = MCPPrincipal(1, user.id, user.username, host_key, frozenset({"read"}))
        phones = []

        def open_phone() -> Collection:
            path = str(tmp_path / f"phone-{len(phones)}.anki2")
            phone = Collection(path)
            _resolve_initial_sync(phone, phone.sync_login("alice", password, endpoint))
            phone.close()
            phone = Collection(path)
            phones.append(phone)
            return phone

        try:
            yield (
                AutomationClient(tmp_path / "automation", endpoint, database),
                principal,
                open_phone,
            )
        finally:
            for phone in phones:
                phone.close()


def _add(automation, principal, deck: str, front: str, note_type: str = "Basic") -> int:
    fields = {"Front": front, "Back": f"{front} back"}
    return automation.create_note(principal, deck, fields, note_type)["noteId"]


def _deck_ids(automation, principal) -> dict[str, int]:
    return {deck["name"]: deck["id"] for deck in automation.list_decks(principal)}


def test_deck_rename_and_delete_reach_other_clients(tmp_path: Path) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        _add(automation, principal, "Old", "parent")
        _add(automation, principal, "Old::Child", "child")
        _add(automation, principal, "Kept", "kept")
        decks = {deck["name"]: deck for deck in automation.list_decks(principal)}
        assert {name: deck["cardCount"] for name, deck in decks.items()} == {
            "Default": 0,
            "Kept": 1,
            "Old": 2,
            "Old::Child": 1,
        }
        old = decks["Old"]["id"]

        with pytest.raises(AutomationConflict, match="already exists"):
            automation.rename_deck(principal, old, "kept")
        assert automation.rename_deck(principal, old, "Top::New") == {"id": old, "name": "Top::New"}
        assert automation.rename_deck(principal, old, "Top::new")["name"] == "Top::new"
        phone = open_phone()
        names = {deck.name for deck in phone.decks.all_names_and_ids()}
        assert names == {"Default", "Kept", "Top", "Top::new", "Top::new::Child"}

        for expected in (0, 1, 3):
            with pytest.raises(AutomationConflict, match="expected_cards=2"):
                automation.delete_deck(principal, old, expected)
        with pytest.raises(ValueError, match="default deck"):
            automation.delete_deck(principal, 1)
        with pytest.raises(AutomationNotFound):
            automation.delete_deck(principal, 12345)
        with pytest.raises(AutomationNotFound):
            automation.rename_deck(principal, 12345, "Name")
        automation.rename_deck(principal, 1, "Top::new::Default")
        with pytest.raises(ValueError, match="'Top::new::Default', can't be deleted"):
            automation.delete_deck(principal, old, 2)
        automation.rename_deck(principal, 1, "Default")
        assert open_phone().card_count() == 3

        assert automation.delete_deck(principal, old, 2) == {
            "id": old,
            "name": "Top::new",
            "deletedDecks": 2,
            "deletedCards": 2,
            "deletedNotes": 2,
        }
        phone = open_phone()
        assert {deck.name for deck in phone.decks.all_names_and_ids()} == {"Default", "Kept", "Top"}
        assert phone.note_count() == phone.card_count() == 1
        automation.delete_deck(principal, _deck_ids(automation, principal)["Top"])
        assert set(_deck_ids(automation, principal)) == {"Default", "Kept"}


def test_filtered_decks_do_not_hide_cards_from_the_deletion_check(tmp_path: Path) -> None:
    with _hub(tmp_path) as (automation, principal, _open_phone):
        _add(automation, principal, "Home", "borrowed")

        def borrow(collection: Collection) -> int:
            deck = collection.sched.get_or_create_filtered_deck(0)
            deck.name = "Filtered"
            deck.config.search_terms[0].search = "deck:Home"
            return collection.sched.add_or_update_filtered_deck(deck).id

        filtered = automation._run(principal, "test", borrow, mutate=True)
        [card] = automation.search_cards(principal, "deck:Filtered")
        assert card["deck"] == "Home"
        with pytest.raises(ValueError, match="filtered deck"):
            automation.update_cards(principal, [card["id"]], deck="Filtered")
        with pytest.raises(ValueError, match="filtered deck"):
            _add(automation, principal, "Filtered", "misplaced")
        home = _deck_ids(automation, principal)["Home"]
        with pytest.raises(AutomationConflict, match="expected_cards=1"):
            automation.delete_deck(principal, home)
        # Deleting the filtered deck returns the card instead of deleting it.
        assert automation.delete_deck(principal, filtered)["deletedCards"] == 0
        assert len(automation.search_cards(principal, "deck:Home")) == 1


def test_note_update_changes_only_what_was_given(tmp_path: Path) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        note_id = _add(automation, principal, "Deck", "question")
        automation.update_note(principal, note_id, tags=["one", "two"])
        updated = automation.update_note(principal, note_id, fields={"Back": "<b>new</b>"})
        [found] = automation.search_notes(principal, f"nid:{note_id}")
        assert updated == found
        assert found["fields"] == {"Front": "question", "Back": "<b>new</b>"}
        assert found["tags"] == ["one", "two"]
        assert found["noteType"] == "Basic"
        assert len(found["cardIds"]) == 1
        assert automation.update_note(principal, note_id, tags=[])["tags"] == []

        with pytest.raises(ValueError, match="Unknown fields for Basic: Nope"):
            automation.update_note(principal, note_id, fields={"Front": "x", "Nope": "y"})
        with pytest.raises(ValueError, match="Provide the fields or tags"):
            automation.update_note(principal, note_id, fields={})
        with pytest.raises(AutomationNotFound):
            automation.update_note(principal, 12345, tags=[])
        phone_note = open_phone().get_note(note_id)
        assert phone_note.fields == ["question", "<b>new</b>"]
        assert phone_note.tags == []


def test_cards_can_be_moved_suspended_and_flagged(tmp_path: Path) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        for front in ("a", "b", "c"):
            _add(automation, principal, "Deck", front)
        ids = [card["id"] for card in automation.search_cards(principal, "deck:Deck")]
        assert ids == sorted(ids)
        page = automation.search_cards(principal, "deck:Deck", limit=2, offset=2)
        assert [card["id"] for card in page] == ids[2:]

        changed = automation.update_cards(
            principal, [ids[1], ids[0], ids[1]], deck="Other::Sub", suspended=True, flag=3
        )
        assert [card["id"] for card in changed] == [ids[1], ids[0]]
        for card in changed:
            assert (card["deck"], card["suspended"], card["flag"]) == ("Other::Sub", True, 3)
            assert (card["state"], card["template"]) == ("new", "Card 1")
        phone = open_phone()
        assert set(phone.find_cards("deck:Other::Sub is:suspended flag:3")) == set(ids[:2])

        # Unsuspending leaves other settings and buried cards alone.
        automation._run(
            principal, "test", lambda col: col.sched.bury_cards([ids[2]]).count, mutate=True
        )
        automation.update_cards(principal, ids, suspended=False)
        phone = open_phone()
        assert list(phone.find_cards("is:suspended")) == []
        assert list(phone.find_cards("is:buried")) == [ids[2]]
        assert set(phone.find_cards("deck:Other::Sub flag:3")) == set(ids[:2])
        assert automation.update_cards(principal, [ids[0]], flag=0)[0]["flag"] == 0

        with pytest.raises(AutomationNotFound, match="12345"):
            automation.update_cards(principal, [ids[0], 12345], deck="Never")
        assert "Never" not in _deck_ids(automation, principal)
        with pytest.raises(ValueError, match="Provide the deck"):
            automation.update_cards(principal, ids)
        with pytest.raises(ValueError, match="between 1 and 100"):
            automation.update_cards(principal, range(1, 102), flag=1)
        with pytest.raises(ValueError, match="Invalid search"):
            automation.search_cards(principal, "deck:(")


def test_notes_and_cards_are_deleted_everywhere(tmp_path: Path) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        reversible = "Basic (and reversed card)"
        both = _add(automation, principal, "Deck", "both", reversible)
        single = _add(automation, principal, "Deck", "single")
        whole = _add(automation, principal, "Deck", "whole", reversible)
        kept = _add(automation, principal, "Deck", "kept")
        cards = {
            note["id"]: note["cardIds"] for note in automation.search_notes(principal, "deck:Deck")
        }

        with pytest.raises(AutomationNotFound, match="Nothing was changed"):
            automation.delete_notes(principal, [kept, 12345])
        with pytest.raises(AutomationNotFound, match="Nothing was changed"):
            automation.delete_cards(principal, [cards[kept][0], 12345])
        assert open_phone().card_count() == 6

        deleted = automation.delete_cards(principal, [cards[both][1], cards[single][0]])
        assert (deleted["deletedCards"], deleted["deletedNotes"]) == (2, 1)
        deleted = automation.delete_notes(principal, [whole])
        assert (deleted["deletedCards"], deleted["deletedNotes"]) == (2, 1)

        phone = open_phone()
        assert set(phone.find_notes("")) == {both, kept}
        assert set(phone.find_cards("")) == {cards[both][0], cards[kept][0]}


@pytest.mark.parametrize("after_push", [False, True])
def test_failed_change_is_not_published_later(tmp_path: Path, monkeypatch, after_push) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        note_id = _add(automation, principal, "Deck", "precious")
        # A phone can't tell which side to keep when the server has no cards at all.
        _add(automation, principal, "Kept", "kept")
        automation.upload_media(principal, "kept.png", PNG)
        push = AutomationClient._push

        def fail(*args, **kwargs):
            if after_push:
                push(*args, **kwargs)
            raise AutomationUnavailable("offline")

        with monkeypatch.context() as patch:
            patch.setattr(AutomationClient, "_push", staticmethod(fail))
            with pytest.raises(AutomationUnavailable):
                automation.delete_notes(principal, [note_id])
        # The next request sees what the server really has, and does not repeat the deletion.
        remaining = 0 if after_push else 1
        assert len(automation.search_notes(principal, "deck:Deck")) == remaining
        assert open_phone().note_count() == remaining + 1
        assert len(list((tmp_path / "automation").rglob("kept.png"))) == 1


def test_change_right_after_a_pull_is_pushed(tmp_path: Path, monkeypatch) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        _add(automation, principal, "Deck", "seed")
        pull = AutomationClient._pull

        def finish_in_this_millisecond(*args, **kwargs):
            collection, state = pull(*args, **kwargs)
            # Leave both sides with the time at which the change is about to be made.
            now = time.time_ns() // 1_000_000 + 20
            collection.db.execute("UPDATE col SET mod = ?, ls = ?", now, now)
            pulled.append(now)
            while time.time_ns() // 1_000_000 < now:
                pass
            return collection, state

        pulled = []
        with monkeypatch.context() as patch:
            patch.setattr(AutomationClient, "_pull", staticmethod(finish_in_this_millisecond))
            modified = []

            def change(collection: Collection) -> None:
                collection.decks.id("Added", create=True)
                modified.append(collection.mod)

            automation._run(principal, "test", change, mutate=True)
        assert modified[0] > pulled[0]
        assert open_phone().decks.id_for_name("Added")


def test_partly_applied_change_is_not_published_later(tmp_path: Path, monkeypatch) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        _add(automation, principal, "Deck", "front")
        [card] = automation.search_cards(principal, "deck:Deck")

        def fail(*_args):
            raise RuntimeError("flagging failed")

        with monkeypatch.context() as patch:
            patch.setattr(Collection, "set_user_flag_for_cards", fail)
            with pytest.raises(RuntimeError, match="flagging failed"):
                automation.update_cards(principal, [card["id"]], deck="Half", flag=1)
        assert "Half" not in _deck_ids(automation, principal)
        assert open_phone().decks.id_for_name("Half") is None


def test_rejected_request_keeps_the_local_copy(tmp_path: Path, monkeypatch) -> None:
    with _hub(tmp_path) as (automation, principal, _open_phone):
        _add(automation, principal, "Deck", "front")

        def unexpected(*_args):
            raise AssertionError("a full download would follow")

        monkeypatch.setattr(AutomationClient, "_discard_replica", staticmethod(unexpected))
        with pytest.raises(AutomationNotFound):
            automation.delete_notes(principal, [12345])
        with pytest.raises(ValueError, match="Unknown fields"):
            automation.create_note(principal, "Typo", {"Nope": "x"})
        assert "Typo" not in _deck_ids(automation, principal)


def _replace_server_collection(phone: Collection, tmp_path: Path, *, keep_notes: bool) -> None:
    """Change the schema on another client and choose "Upload to server"."""
    if not keep_notes:
        phone.remove_notes(phone.find_notes(""))
    model = phone.models.by_name("Basic")
    phone.models.add_field(model, phone.models.new_field("Extra"))
    phone.models.update_dict(model)
    port = next(tmp_path.glob("port")).read_text()
    auth = phone.sync_login("alice", "a long sync password", f"http://127.0.0.1:{port}/")
    phone.full_upload_or_download(auth=auth, server_usn=None, upload=True)


def test_change_interrupted_by_a_crash_is_not_published_later(tmp_path: Path, monkeypatch) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        note_id = _add(automation, principal, "Deck", "precious")

        def crash(*_args, **_kwargs):
            raise KeyboardInterrupt

        with monkeypatch.context() as patch:
            patch.setattr(AutomationClient, "_push", staticmethod(crash))
            # A killed process never gets to clean up.
            patch.setattr(AutomationClient, "_discard_replica", staticmethod(lambda *_args: None))
            with pytest.raises(KeyboardInterrupt):
                automation.delete_notes(principal, [note_id])
        assert len(automation.search_notes(principal, "deck:Deck")) == 1
        assert open_phone().note_count() == 1


@pytest.mark.parametrize("keep_notes", [False, True])
def test_collection_replaced_by_another_client_wins(tmp_path: Path, keep_notes) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        _add(automation, principal, "Deck", "old")
        _replace_server_collection(open_phone(), tmp_path, keep_notes=keep_notes)
        # Even a read must neither fail nor bring the deleted note back.
        found = automation.search_notes(principal, "deck:Deck")
        assert [note["fields"] for note in found] == (
            [{"Front": "old", "Back": "old back", "Extra": ""}] if keep_notes else []
        )
        _add(automation, principal, "Deck", "new")
        assert open_phone().note_count() == (2 if keep_notes else 1)


def test_change_overtaken_by_another_client_is_reported(tmp_path: Path, monkeypatch) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        note_id = _add(automation, principal, "Deck", "only")
        phone = open_phone()
        push = AutomationClient._push

        def overtaken(*args, **kwargs):
            _replace_server_collection(phone, tmp_path, keep_notes=True)
            return push(*args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(AutomationClient, "_push", staticmethod(overtaken))
            with pytest.raises(AutomationConflict, match="Nothing was changed"):
                automation.delete_notes(principal, [note_id])
        assert len(automation.search_notes(principal, "deck:Deck")) == 1
        automation.delete_notes(principal, [note_id])
        assert automation.search_notes(principal, "deck:Deck") == []


def test_first_change_does_not_overwrite_a_client_that_was_faster(
    tmp_path: Path, monkeypatch
) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        push = AutomationClient._push

        def overtaken(*args, **kwargs):
            phone = Collection(str(tmp_path / "fast.anki2"))
            note = phone.new_note(phone.models.by_name("Basic"))
            note["Front"] = "from the phone"
            phone.add_note(note, 1)
            _replace_server_collection(phone, tmp_path, keep_notes=True)
            phone.close()
            return push(*args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(AutomationClient, "_push", staticmethod(overtaken))
            with pytest.raises(AutomationConflict):
                _add(automation, principal, "Deck", "from the api")
        phone = open_phone()
        assert [phone.get_note(i)["Front"] for i in phone.find_notes("")] == ["from the phone"]


def test_audit_log_does_not_store_note_text(tmp_path: Path) -> None:
    with _hub(tmp_path) as (automation, principal, _open_phone):
        note_id = _add(automation, principal, "Deck", "secret")
        automation.update_note(principal, note_id, {"Back": "secret back"}, ["t"])
        [card] = automation.search_cards(principal, "deck:Deck")
        automation.update_cards(principal, [card["id"]], flag=1)
        with sqlite3.connect(tmp_path / "control" / "control.db") as control:
            rows = dict(control.execute("SELECT action, detail FROM audit_log"))
        assert "secret" not in "".join(rows.values())
        assert str(note_id) in rows["update_note"]
        assert "Back" in rows["update_note"]
        assert str(card["id"]) in rows["update_cards"]


@pytest.mark.parametrize("phone_action", ["edit", "delete", "unrelated"])
def test_simultaneous_edit_is_not_reported_as_success(
    tmp_path: Path, monkeypatch, phone_action
) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        note_id = _add(automation, principal, "Deck", "front")
        _add(automation, principal, "Deck", "other")
        phone = open_phone()
        port = (tmp_path / "port").read_text()
        auth = phone.sync_login("alice", "a long sync password", f"http://127.0.0.1:{port}/")
        push = AutomationClient._push

        def overtaken(*args, **kwargs):
            # Anki compares edits by the second, and the later one wins.
            time.sleep(1.1)
            if phone_action == "edit":
                note = phone.get_note(note_id)
                note["Front"] = "from the phone"
                phone.update_note(note)
            elif phone_action == "delete":
                phone.remove_notes([note_id])
            else:
                phone.decks.id("Unrelated", create=True)
            phone.sync_collection(auth, sync_media=False)
            return push(*args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(AutomationClient, "_push", staticmethod(overtaken))
            if phone_action == "unrelated":
                updated = automation.update_note(principal, note_id, {"Back": "api"})
                assert updated["fields"] == {"Front": "front", "Back": "api"}
            else:
                with pytest.raises(AutomationConflict, match="not kept"):
                    automation.update_note(principal, note_id, {"Back": "api"})
        # The hub and the server agree afterwards.
        fresh = open_phone()
        on_server = {i: dict(fresh.get_note(i).items()) for i in fresh.find_notes("")}
        in_hub = {n["id"]: n["fields"] for n in automation.search_notes(principal, "deck:*")}
        assert in_hub == on_server


def _record_full_syncs(monkeypatch, path_part: str) -> list[str]:
    """Record every full upload or download made by collections below the given path."""
    full_sync = Collection.full_upload_or_download
    paths = []

    def record(self, **kwargs):
        if path_part in self.path:
            paths.append(self.path)
        return full_sync(self, **kwargs)

    monkeypatch.setattr(Collection, "full_upload_or_download", record)
    return paths


def test_undisturbed_changes_do_not_download_the_collection_again(
    tmp_path: Path, monkeypatch
) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        note_id = _add(automation, principal, "Deck", "front")

        downloads = _record_full_syncs(monkeypatch, "/automation/")
        automation.update_note(principal, note_id, {"Back": "one"})
        # A full download by another client changes the server's counters as well.
        open_phone()
        automation.update_note(principal, note_id, {"Back": "two"})
        automation.update_note(principal, note_id, {"Back": "two"})
        automation.create_deck(principal, "Deck")
        automation.delete_notes(principal, [note_id])
        assert downloads == []


def _phone_auth(phone: Collection, tmp_path: Path):
    port = (tmp_path / "port").read_text()
    return phone.sync_login("alice", "a long sync password", f"http://127.0.0.1:{port}/")


def _before_push(monkeypatch, action) -> None:
    """Run action once, between the change and its push."""
    push = AutomationClient._push
    pending = [action]

    def overtaken(collection, *args, **kwargs):
        if pending:
            pending.pop()(collection)
        return push(collection, *args, **kwargs)

    monkeypatch.setattr(AutomationClient, "_push", staticmethod(overtaken))


def test_change_in_the_same_millisecond_as_another_sync_is_reported(
    tmp_path: Path, monkeypatch
) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        note_id = _add(automation, principal, "Deck", "front")
        _add(automation, principal, "Deck", "other")
        phone = open_phone()
        auth = _phone_auth(phone, tmp_path)

        def sync_in_the_same_millisecond(collection: Collection) -> None:
            phone.decks.id("Unrelated", create=True)
            phone.sync_collection(auth, sync_media=False)
            collection.db.execute("UPDATE col SET mod = ?", phone.mod)

        _before_push(monkeypatch, sync_in_the_same_millisecond)
        with pytest.raises(AutomationConflict, match="was not sent"):
            automation.delete_notes(principal, [note_id])
        assert len(automation.search_notes(principal, "deck:Deck")) == 2
        assert open_phone().note_count() == 2


def test_other_changes_to_the_same_cards_are_not_a_conflict(tmp_path: Path, monkeypatch) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        _add(automation, principal, "Deck", "front")
        [card] = automation.search_cards(principal, "deck:Deck")
        phone = open_phone()
        auth = _phone_auth(phone, tmp_path)

        def rename(_collection: Collection) -> None:
            phone.decks.rename(card["deckId"], "Renamed")
            phone.sync_collection(auth, sync_media=False)

        _before_push(monkeypatch, rename)
        automation.update_cards(principal, [card["id"]], flag=2)
        [card] = automation.search_cards(principal, "flag:2")
        assert card["deck"] == "Renamed"


def test_new_note_replaced_by_another_client_is_reported(tmp_path: Path, monkeypatch) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        _add(automation, principal, "Deck", "seed")
        phone = open_phone()
        auth = _phone_auth(phone, tmp_path)

        def create_with_the_same_id(collection: Collection) -> None:
            time.sleep(1.1)
            [theirs] = phone.find_notes("")
            [ours] = [i for i in collection.find_notes("") if i != theirs]
            note = phone.new_note(phone.models.by_name("Basic"))
            note["Front"] = "from the phone"
            phone.add_note(note, 1)
            phone.db.execute("UPDATE notes SET id = ? WHERE id = ?", ours, note.id)
            phone.db.execute("UPDATE cards SET nid = ? WHERE nid = ?", ours, note.id)
            phone.sync_collection(auth, sync_media=False)

        _before_push(monkeypatch, create_with_the_same_id)
        with pytest.raises(AutomationConflict, match="not kept"):
            _add(automation, principal, "Deck", "from the api")


def test_saved_note_is_not_reported_as_failed(tmp_path: Path, monkeypatch) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        _add(automation, principal, "Deck", "seed")

        def fail(*_args):
            raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr(automation.database, "add_audit_log", fail)
        assert _add(automation, principal, "Deck", "saved")
        assert open_phone().note_count() == 2


def test_replica_from_an_older_version_is_replaced(tmp_path: Path) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        _add(automation, principal, "Deck", "seed")
        [replica] = (tmp_path / "automation").rglob("collection.anki2")
        collection = Collection(str(replica))
        collection.decks.id("Never pushed", create=True)
        collection.close()
        (replica.parent / "clean").unlink()
        assert "Never pushed" not in _deck_ids(automation, principal)
        assert open_phone().decks.id_for_name("Never pushed") is None


def test_card_without_its_note_can_be_listed_and_deleted(tmp_path: Path) -> None:
    with _hub(tmp_path) as (automation, principal, open_phone):
        _add(automation, principal, "Deck", "kept")
        note_id = automation.create_note(principal, "Deck", {"Text": "{{c1::a}}"}, "Cloze")[
            "noteId"
        ]
        phone = open_phone()
        note = phone.get_note(note_id)
        note["Text"] = "{{c1::a}} {{c2::b}}"
        phone.update_note(note)
        # Anki merges the phone's new card with the deletion of its note.
        automation.delete_notes(principal, [note_id])
        phone.sync_collection(_phone_auth(phone, tmp_path), sync_media=False)

        [orphan] = [
            card
            for card in automation.search_cards(principal, "deck:Deck")
            if card["noteId"] == note_id
        ]
        assert orphan["template"] is None
        automation.delete_cards(principal, [orphan["id"]])
        assert len(automation.search_cards(principal, "deck:Deck")) == 1
        assert open_phone().card_count() == 1
