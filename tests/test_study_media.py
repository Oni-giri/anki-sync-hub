"""Images and sounds of cards, from a real sync server to the browser."""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

import pytest
from anki.collection import Collection
from fastapi.testclient import TestClient
from study_hub import ALICE, Hub

from anki_sync_hub.study import StudyService
from anki_sync_hub.study_api import create_study_api

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_NETWORK_TESTS") != "1",
    reason="set RUN_NETWORK_TESTS=1 to permit local loopback servers",
)
PNG = b"\x89PNG\r\n\x1a\n"


def _wait(collection: Collection) -> None:
    deadline = time.monotonic() + 20
    while collection.media_sync_status().active:
        assert time.monotonic() < deadline
        time.sleep(0.02)


def _phone(hub: Hub, **files: bytes) -> Collection:
    phone = hub.phone(notes=1)
    for name, data in files.items():
        phone.media.write_data(name.replace("__", "."), data)
    phone.sync_media(hub.auth(phone))
    _wait(phone)
    return phone


def _get(hub: Hub, service: StudyService, path: str, **headers: str):
    client = TestClient(create_study_api(hub.database, service))
    return client.get(f"/internal/study/accounts/{path}", headers=headers)


def test_files_come_in_the_background_and_are_served(hub: Hub) -> None:
    _phone(hub, a__png=PNG + b"one", b__mp3=b"ID3" + bytes(range(100)), c__js=b"alert(1)")
    service = hub.service()
    state = _get(hub, service, "1/next").json()
    assert "gettingMedia" in state or (hub.path / "study/1/collection.media/a.png").exists()
    with service.open(ALICE) as session:
        _wait(session.collection)
    assert "gettingMedia" not in _get(hub, service, "1/next").json()

    image = _get(hub, service, "1/media/a.png")
    assert (image.status_code, image.content) == (200, PNG + b"one")
    assert image.headers["content-type"] == "image/png"
    assert image.headers["cache-control"] == "private, max-age=86400"
    assert image.headers["x-content-type-options"] == "nosniff"
    assert image.headers["content-security-policy"].endswith("; sandbox")
    assert "content-disposition" not in image.headers

    # Safari only plays a sound if it can ask for a part of it.
    sound = _get(hub, service, "1/media/b.mp3", range="bytes=3-6")
    assert (sound.status_code, sound.content) == (206, bytes(range(4)))
    assert sound.headers["content-range"] == "bytes 3-6/103"

    script = _get(hub, service, "1/media/c.js")
    assert script.headers["content-type"] == "application/octet-stream"
    assert script.headers["content-disposition"].startswith("attachment")
    assert _get(hub, service, "1/media/missing.png").status_code == 404


def test_files_outside_the_folder_are_refused(hub: Hub) -> None:
    _phone(hub, a__png=PNG)
    service = hub.service()
    with service.open(ALICE) as session:
        _wait(session.collection)
        folder = session.media_dir
    (folder / "link.png").symlink_to(hub.path / "control" / "control.db")
    (folder / "inside").mkdir()
    (folder / "inside" / "b.png").write_bytes(PNG)
    for name in (
        "..%2fcollection.anki2",
        "..%5ccollection.anki2",
        "%2e%2e%2fcollection.anki2",
        "..%252fcollection.anki2",
        "%2fetc%2fpasswd",
        "%252fetc%252fpasswd",
        str(Path("/etc/passwd")),
        "link.png",
        "inside%2fb.png",
        "inside",
        "a.png%00",
        "..",
        "%2e%2e",
        ".",
        "",
    ):
        assert _get(hub, service, f"1/media/{name}").status_code == 404, name
    assert _get(hub, service, "1/media/a.png").status_code == 200
    # Another account, or one that is switched off, has no files.
    assert _get(hub, service, "2/media/a.png").status_code == 404
    hub.database.set_sync_user_enabled(ALICE, False)
    assert _get(hub, service, "1/media/a.png").status_code == 404


def test_names_with_percent_signs_are_found_either_way(hub: Hub) -> None:
    _phone(hub, **{"a b__png": PNG + b"1", "100%__png": PNG + b"2"})
    service = hub.service()
    with service.open(ALICE) as session:
        _wait(session.collection)
    for address, content in (
        ("a%20b.png", b"1"),
        # A card that says "a%20b.png".
        ("a%2520b.png", b"1"),
        ("100%25.png", b"2"),
    ):
        response = _get(hub, service, f"1/media/{address}")
        assert response.content == PNG + content, address


def test_a_deleted_media_folder_is_filled_again(hub: Hub) -> None:
    phone = _phone(hub, a__png=PNG + b"one")
    service = hub.service()
    with service.open(ALICE) as session:
        _wait(session.collection)
        folder = session.media_dir
    service.stop()
    # Someone needs the space.
    shutil.rmtree(folder)
    service = hub.service()
    with service.open(ALICE) as session:
        _wait(session.collection)
    assert (folder / "a.png").exists()
    phone.sync_media(hub.auth(phone))
    _wait(phone)
    assert phone.media.have("a.png")


def test_later_pulls_get_new_files(hub: Hub) -> None:
    phone = _phone(hub, a__png=PNG + b"one")
    service = hub.service()
    with service.open(ALICE) as session:
        _wait(session.collection)
    phone.media.write_data("new.png", PNG + b"new")
    phone.sync_media(hub.auth(phone))
    _wait(phone)
    hub.time += 60
    with service.open(ALICE, fresh=True) as session:
        _wait(session.collection)
        assert (session.media_dir / "new.png").exists()


def test_files_go_on_after_the_collection_was_closed(hub: Hub) -> None:
    _phone(hub, a__png=PNG + b"one")
    service = hub.service()
    with service.open(ALICE) as session:
        pass
    # The first visit sets the time zone, which closes the collection in the middle of it.
    service.set_timezone("Europe/Riga")
    (session.media_dir / "a.png").unlink(missing_ok=True)
    session.path.with_suffix(".media.db2").unlink(missing_ok=True)
    with service.open(ALICE) as session:
        _wait(session.collection)
    assert (session.media_dir / "a.png").exists()


def test_a_collection_stays_open_while_files_come(hub: Hub, monkeypatch) -> None:
    hub.phone(notes=1)
    service = hub.service()
    with service.open(ALICE) as session:
        _wait(session.collection)
    hub.time += 600
    with monkeypatch.context() as patch:
        patch.setattr(type(session), "media_progress", lambda _self: 12)
        service.tick()
        assert session.collection is not None
    service.tick()
    assert session.collection is None


def test_a_broken_media_sync_does_not_stop_the_review(hub: Hub, monkeypatch) -> None:
    _phone(hub, a__png=PNG)
    service = hub.service()
    sync_media = Collection.sync_media

    def nowhere(self, auth):
        auth.endpoint = "http://127.0.0.1:9/"
        sync_media(self, auth)

    with monkeypatch.context() as patch:
        patch.setattr(Collection, "sync_media", nowhere)
        assert _get(hub, service, "1/next").json()["state"] == "card"
        deadline = time.monotonic() + 20
        while "gettingMedia" in _get(hub, service, "1/next").json():
            assert time.monotonic() < deadline
            time.sleep(0.02)
    hub.time += 60
    with service.open(ALICE, fresh=True) as session:
        _wait(session.collection)
        assert (session.media_dir / "a.png").exists()


def test_a_download_that_was_cut_off_goes_on(hub: Hub, monkeypatch) -> None:
    phone = _phone(hub, a__png=PNG + b"1")
    service = hub.service()
    sync_media = Collection.sync_media

    def no_server(self, auth):
        auth.endpoint = "http://127.0.0.1:9/"
        sync_media(self, auth)

    with monkeypatch.context() as patch:
        patch.setattr(Collection, "sync_media", no_server)
        with service.open(ALICE) as session:
            until = time.monotonic() + 20
            while session.media_progress() is not None:
                assert time.monotonic() < until
                time.sleep(0.02)
    # None of this waits a minute.
    with service.open(ALICE) as session:
        service._sync(session, hub.host_key)
        _wait(session.collection)
        assert (session.media_dir / "a.png").exists()

    phone.media.write_data("b.png", PNG + b"2")
    phone.sync_media(hub.auth(phone))
    _wait(phone)
    service.set_timezone("Europe/Riga")
    with service.open(ALICE) as session:
        _wait(session.collection)
        assert (session.media_dir / "b.png").exists()
