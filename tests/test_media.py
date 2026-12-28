import base64
import html
import re
from pathlib import Path
from urllib.parse import unquote

import pytest
from anki.collection import Collection
from starlette.testclient import TestClient

from anki_sync_hub.automation import AutomationClient
from anki_sync_hub.config import Settings
from anki_sync_hub.db import Database
from anki_sync_hub.mcp_server import MAX_MCP_MEDIA_BYTES, MAX_UPLOAD_BODY_BYTES, create_mcp_app
from anki_sync_hub.media import MAX_MEDIA_BYTES, field_text, prepare_media
from anki_sync_hub.security import hash_token

PNG = b"\x89PNG\r\n\x1a\n" + b"data"
JPEG = b"\xff\xd8\xff\xe0" + b"data"


def _ftyp(major: bytes, *compatible: bytes) -> bytes:
    body = b"ftyp" + major + b"\x00\x00\x00\x00" + b"".join(compatible)
    return (len(body) + 4).to_bytes(4) + body


@pytest.mark.parametrize(
    ("data", "extension", "mime_type"),
    [
        (PNG, ".png", "image/png"),
        (JPEG, ".jpg", "image/jpeg"),
        (b"GIF89a....", ".gif", "image/gif"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", ".webp", "image/webp"),
        (_ftyp(b"avif", b"mif1"), ".avif", "image/avif"),
        (_ftyp(b"mif1", b"miaf", b"avif"), ".avif", "image/avif"),
        (b"\x00\x00\x01\x00\x01\x00", ".ico", "image/x-icon"),
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", ".svg", "image/svg+xml"),
        (b"\xef\xbb\xbf<?xml version='1.0'?>\n<!-- x --><svg/>", ".svg", "image/svg+xml"),
        (b"ID3\x04", ".mp3", "audio/mpeg"),
        (b"\xff\xfb\x90\x64", ".mp3", "audio/mpeg"),
        (b"\xff\xf1\x50\x80", ".aac", "audio/aac"),
        (_ftyp(b"M4A ", b"isom"), ".m4a", "audio/mp4"),
        (b"OggS" + b"\x00" * 24 + b"\x01vorbis", ".ogg", "audio/ogg"),
        (b"OggS" + b"\x00" * 24 + b"OpusHead", ".opus", "audio/ogg"),
        (b"fLaC\x00", ".flac", "audio/flac"),
        (b"RIFF\x00\x00\x00\x00WAVEfmt ", ".wav", "audio/wav"),
        (_ftyp(b"isom", b"mp42"), ".mp4", "video/mp4"),
        (_ftyp(b"qt  "), ".mov", "video/quicktime"),
        (_ftyp(b"3gp4"), ".3gp", "video/3gpp"),
        (b"\x1a\x45\xdf\xa3\x01\x42\x82\x84webm", ".webm", "video/webm"),
        (b"\x1a\x45\xdf\xa3\x01\x42\x82\x88matroska", ".mkv", "video/x-matroska"),
        (b"RIFF\x00\x00\x00\x00AVI LIST", ".avi", "video/x-msvideo"),
        (b"OggS" + b"\x00" * 24 + b"\x80theora", ".ogv", "video/ogg"),
        (b"\x00\x00\x01\xba\x44", ".mpg", "video/mpeg"),
        (b"FLV\x01\x05", ".flv", "video/x-flv"),
    ],
)
def test_type_and_extension_come_from_content(data: bytes, extension: str, mime_type: str) -> None:
    assert prepare_media("file", data) == (f"file{extension}", mime_type)
    assert prepare_media("file.bmp", data) == (f"file{extension}", mime_type)


@pytest.mark.parametrize(
    ("filename", "data", "mime_type"),
    [
        ("photo.jpeg", JPEG, "image/jpeg"),
        ("word.oga", b"OggS" + b"\x00" * 24 + b"\x01vorbis", "audio/ogg"),
        ("word.m4a", _ftyp(b"isom"), "audio/mp4"),
        ("clip.mpeg", b"\x00\x00\x01\xba", "video/mpeg"),
    ],
)
def test_suitable_extensions_are_kept(filename: str, data: bytes, mime_type: str) -> None:
    assert prepare_media(filename, data) == (filename, mime_type)


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("photo.PNG", "photo.PNG"),
        ("v1.2 diagram", "v1.2 diagram.png"),
        ("../../etc/passwd", "passwd.png"),
        ("C:\\Users\\me\\cat.png", "cat.png"),
        ("line\nbreak.png", "linebreak.png"),
        ("猫.png", "猫.png"),
        (".png", "media.png"),
        ("..", "media.png"),
        ("", "media.png"),
    ],
)
def test_filenames_are_made_safe(filename: str, expected: str) -> None:
    assert prepare_media(filename, PNG)[0] == expected


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "empty"),
        (b"plain text", "Unsupported"),
        (b"\xff\xfeU\x00T\x00F\x00", "Unsupported"),
        (b"<!doctype html><svg/>", "Unsupported"),
        (b"<!-- unclosed <svg/>", "Unsupported"),
        (_ftyp(b"heic", b"mif1"), "Convert the image to JPEG"),
        (PNG + b"0" * MAX_MEDIA_BYTES, "50 MB"),
    ],
)
def test_invalid_files_are_rejected(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        prepare_media("photo.png", data)


def test_field_text_resolves_in_anki(tmp_path: Path) -> None:
    collection = Collection(str(tmp_path / "collection.anki2"))
    try:
        for desired in ('o\'brien & "co" <1>.png', "50% a#b;c é.png"):
            name = collection.media.write_data(desired, PNG)
            encoded = collection.media.escape_media_filenames(field_text(name, "image/png"))
            url = re.search('src="(.*?)"', encoded)[1]
            assert unquote(html.unescape(url)) == name

        name = collection.media.write_data("o'brien & [co].mp3", b"ID3")
        tag = field_text(name, "audio/mpeg")
        assert tag.startswith("[sound:")
        parsed = collection._backend.extract_av_tags(text=tag, question_side=True)
        assert [av_tag.sound_or_video for av_tag in parsed.av_tags] == [name]
    finally:
        collection.close()


@pytest.fixture
def client(tmp_path: Path, monkeypatch):
    settings = Settings(
        data_dir=tmp_path,
        listen_host="127.0.0.1",
        listen_port=8080,
        sync_internal_url="http://127.0.0.1:9",
        session_ttl_seconds=3600,
        cookie_secure=False,
    )
    database = Database(settings.database_path)
    database.migrate()
    user = database.create_sync_user("alice", "hash", "host-key")
    for token, scopes in (("ash_reader", {"read"}), ("ash_writer", {"read", "write"})):
        database.create_mcp_token(user.id, token, token[:12], hash_token(token), scopes)

    def fake_upload(self, principal, filename, data):
        name, mime_type = prepare_media(filename, data)
        return {"filename": name, "mimeType": mime_type, "size": len(data)}

    monkeypatch.setattr(AutomationClient, "upload_media", fake_upload)
    with TestClient(create_mcp_app(settings)) as test_client:
        yield test_client


def test_rest_upload(client: TestClient) -> None:
    def upload(token: str, data: bytes):
        return client.post(
            "/api/v1/media",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("cat.png", data)},
        )

    created = upload("ash_writer", PNG)
    assert created.status_code == 201
    assert created.json() == {"filename": "cat.png", "mimeType": "image/png", "size": len(PNG)}
    largest = PNG + b"0" * (MAX_MEDIA_BYTES - len(PNG))
    assert upload("ash_writer", largest).status_code == 201
    assert upload("ash_writer", b"not media").status_code == 422
    assert upload("ash_writer", b"0" * (MAX_MEDIA_BYTES + 1024 * 1024)).status_code == 413
    assert upload("ash_reader", PNG).status_code == 403
    assert upload("ash_unknown", PNG).status_code == 401


def _call_upload_tool(client: TestClient, token: str, data: str) -> dict:
    response = client.post(
        "/mcp",
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            "MCP-Protocol-Version": "2026-07-28",
            "Mcp-Method": "tools/call",
            "Mcp-Name": "upload_media",
        },
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "upload_media",
                "arguments": {"filename": "cat.png", "data_base64": data},
                "_meta": {
                    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                    "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "0"},
                    "io.modelcontextprotocol/clientCapabilities": {},
                },
            },
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["result"]


def test_mcp_upload(client: TestClient) -> None:
    encoded = base64.b64encode(PNG).decode()
    for value in (encoded, f"data:image/png;base64,{encoded}"):
        result = _call_upload_tool(client, "ash_writer", value)
        assert not result.get("isError")
        assert result["structuredContent"]["size"] == len(PNG)

    largest = base64.b64encode(PNG + b"0" * (MAX_MCP_MEDIA_BYTES - len(PNG))).decode()
    too_large = base64.b64encode(PNG + b"0" * MAX_MCP_MEDIA_BYTES).decode()
    assert not _call_upload_tool(client, "ash_writer", largest).get("isError")
    for token, value, message in (
        ("ash_writer", "not base64!", "valid base64"),
        ("ash_writer", base64.b64encode(b"text").decode(), "Unsupported media"),
        ("ash_writer", too_large, "/api/v1/media"),
        ("ash_reader", encoded, "'write' scope"),
    ):
        result = _call_upload_tool(client, token, value)
        assert result["isError"]
        assert message in result["content"][0]["text"]


def test_upload_limit_does_not_apply_to_notes(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(AutomationClient, "create_note", lambda self, *args: {"noteId": 1})
    note = b'{"deck": "Large", "fields": {"Front": "Hello"}}'
    created = client.post(
        "/api/v1/notes",
        headers={"Authorization": "Bearer ash_writer", "Content-Type": "application/json"},
        content=b" " * MAX_UPLOAD_BODY_BYTES + note,
    )
    assert created.status_code == 201
