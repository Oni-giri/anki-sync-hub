import logging
import re
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from anki_sync_hub import cli, mcp_server, study
from anki_sync_hub.config import Settings
from anki_sync_hub.db import Database
from anki_sync_hub.main import SESSION_COOKIE, create_app
from anki_sync_hub.mcp_server import create_mcp_app
from anki_sync_hub.security import hash_token

ORIGIN = {"Origin": "http://testserver"}
OWNER = {"username": "owner", "password": "correct horse battery staple"}


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path,
        listen_host="127.0.0.1",
        listen_port=8080,
        sync_internal_url="http://127.0.0.1:9",
        session_ttl_seconds=3600,
        cookie_secure=False,
        mcp_internal_url="http://mcp.internal:8082",
    )


@pytest.fixture
def hub(tmp_path: Path):
    """The web service, signed in, with its requests answered by the real mcp service."""
    settings = _settings(tmp_path)
    app = create_app(settings)
    mcp_app = create_mcp_app(settings)
    sent: list[httpx.Request] = []

    async def record(request: httpx.Request) -> None:
        sent.append(request)

    with TestClient(app) as client:
        original_client = app.state.http
        app.state.http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=mcp_app), event_hooks={"request": [record]}
        )
        assert client.post("/api/setup", headers=ORIGIN, json=OWNER).status_code == 201
        client.sent = sent
        client.database = app.state.database
        yield client
        client.portal.call(original_client.aclose)


def test_migration_4_adds_the_study_key_and_keeps_existing_data(tmp_path: Path) -> None:
    database = Database(tmp_path / "control.db")
    with database.connect() as db:
        db.execute(
            "CREATE TABLE schema_migrations "
            "(version INTEGER PRIMARY KEY, applied_at INTEGER NOT NULL)"
        )
        for version in (1, 2, 3):
            getattr(database, f"_migration_{version}")(db)
            database._record_migration(db, version)
    database.create_sync_user("alice", "hash", "host-key")

    database.migrate()
    key = database.study_key()
    database.migrate()

    assert database.study_key() == key
    assert len(key) == 43  # 32 bytes in base64
    assert [user.username for user in database.list_sync_users()] == ["alice"]
    with database.connect() as db:
        db.execute("INSERT INTO study_left_alone VALUES (1, 1700000000001, 5)")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO study_left_alone VALUES (1, 1700000000001, 6)")

    other = Database(tmp_path / "other" / "control.db")
    other.migrate()
    assert other.study_key() != key


def test_missing_study_key_stops_the_service(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    database = Database(settings.database_path)
    database.migrate()
    database.set_runtime_state("study_key", "")

    with pytest.raises(RuntimeError, match="study key"):
        create_mcp_app(settings)


def test_internal_study_routes_open_only_with_the_key(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    app = create_mcp_app(settings)
    database = Database(settings.database_path)
    user = database.create_sync_user("alice", "hash", "host-key")
    database.create_mcp_token(
        user.id, "agent", "ash_", hash_token("ash_token"), {"read", "write", "destructive"}
    )
    key = {"X-Study-Key": database.study_key()}
    token = {"Authorization": "Bearer ash_token"}

    with TestClient(app) as client:
        for path in ("/internal/study/accounts", "/internal/study/", "/internal/study"):
            for headers in ({}, {"X-Study-Key": ""}, {"X-Study-Key": "wrong"}, token):
                response = client.get(path, headers=headers)
                assert response.status_code == 401, (path, headers)
                assert "alice" not in response.text
        assert client.get("/internal/study/accounts", headers=key).status_code == 200
        for first, second in (("wrong", key["X-Study-Key"]), (key["X-Study-Key"], "wrong")):
            twice = [("X-Study-Key", first), ("X-Study-Key", second)]
            assert client.get("/internal/study/accounts", headers=twice).status_code == 401
        assert client.get("/internal/study/unknown", headers=key).status_code == 404
        # A redirect would show the browser an internal address.
        assert (
            client.get("/internal/study/accounts/", headers=key, follow_redirects=False).status_code
            == 404
        )

        # The key opens nothing else, and a token still opens what it did before.
        assert client.get("/api/v1/", headers=key).status_code == 401
        assert client.post("/mcp", headers=key, json={}).status_code == 401
        assert client.get("/api/v1/", headers=token).status_code == 200
        assert client.get("/health").json() == {"status": "ok"}


def test_accounts_need_the_session_and_list_only_enabled_ones(hub: TestClient) -> None:
    hub.database.create_sync_user("alice", "hash")
    bob = hub.database.create_sync_user("bob", "hash")
    hub.database.set_sync_user_enabled(bob.id, False)

    response = hub.get("/api/study/accounts")
    assert response.status_code == 200
    assert response.json() == {"accounts": [{"id": 1, "username": "alice"}], "timezone": None}

    hub.database.set_runtime_state("timezone", "Europe/Riga")
    assert hub.get("/api/study/accounts").json()["timezone"] == "Europe/Riga"

    hub.sent.clear()
    assert (
        hub.post("/api/study/accounts", headers={"Origin": "http://x.invalid"}).status_code == 403
    )
    hub.cookies.clear()
    for cookies in ({}, {SESSION_COOKIE: "wrong"}):
        hub.cookies.update(cookies)
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            response = hub.request(method, "/api/study/accounts", headers=ORIGIN)
            assert response.status_code == 401
            assert "alice" not in response.text
    assert hub.sent == []


def test_forwarding_replaces_what_the_browser_says_about_itself(hub: TestClient) -> None:
    response = hub.get(
        "/api/study/accounts",
        headers={"X-Study-Key": "guess", "Authorization": "Bearer ash_x", "Accept": "text/x"},
    )

    assert response.status_code == 200
    (request,) = hub.sent
    assert request.headers.get_list("x-study-key") == [hub.database.study_key()]
    assert "cookie" not in request.headers
    assert "authorization" not in request.headers
    assert request.headers["accept"] == "text/x"


def test_forwarding_keeps_the_path_as_it_was_and_inside_the_study_routes(hub: TestClient) -> None:
    hub.get("/api/study/accounts/1/media/what%3F%20%23%C3%A9%2050%25.mp3?a=%23b&c=d")
    assert [request.url.raw_path for request in hub.sent] == [
        b"/internal/study/accounts/1/media/what%3F%20%23%C3%A9%2050%25.mp3?a=%23b&c=d"
    ]

    hub.sent.clear()
    for path in (
        "..%2f..%2fapi/v1/decks",
        "%2e%2e/%2e%2e/mcp",
        "accounts/%2e/1",
        "accounts/1/media/..%2f..%2f..%2f..%2fhealth",
    ):
        assert hub.get(f"/api/study/{path}").status_code == 404
    assert hub.sent == []


def test_public_routes_do_not_lead_into_the_study_routes(hub: TestClient) -> None:
    """Umbrel lets these prefixes through without a login, so the key must not be all there is."""
    hub.database.create_sync_user("alice", "hash")
    hub.cookies.clear()
    key = {"X-Study-Key": hub.database.study_key()}
    for prefix in ("/api/v1", "/mcp", "/sync", "/msync"):
        for up in ("..%2f..%2f", "..%2f", "%2e%2e/%2e%2e/", "a/..%2f..%2f..%2f"):
            for target in ("internal/study/accounts", "health"):
                for method in ("GET", "POST"):
                    response = hub.request(method, f"{prefix}/{up}{target}", headers=key)
                    assert response.status_code == 404, (method, prefix, up, target)
    assert hub.sent == []

    # The key is the hub's own, so no public route passes one on.
    hub.get("/api/v1/decks", headers=key)
    assert [request.url.path for request in hub.sent] == ["/api/v1/decks"]
    assert "x-study-key" not in hub.sent[0].headers


def test_answers_from_the_study_service_reach_the_browser_safely(hub: TestClient) -> None:
    media_policy = "default-src 'none'; style-src 'unsafe-inline'; sandbox"

    class Empty(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b""

    async def upstream(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[1]
        headers = {"Set-Cookie": f"{SESSION_COOKIE}=stolen; Path=/"}
        if name == "card.svg":
            headers["Content-Security-Policy"] = media_policy
        if name == "absolute":
            headers["Location"] = "http://mcp.internal:8082/internal/study/accounts?a=1"
        if name == "relative":
            headers["Location"] = "/internal/study/accounts"
        if name == "outside":
            headers["Location"] = "https://example.com/internal/study/accounts"
        return httpx.Response(
            307 if "Location" in headers else 200, headers=headers, stream=Empty()
        )

    hub.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
    answers = {
        name: hub.get(f"/api/study/{name}", follow_redirects=False)
        for name in ("card.svg", "plain", "absolute", "relative", "outside")
    }

    # An SVG opened by itself must keep the policy that stops its scripts.
    assert answers["card.svg"].headers.get_list("content-security-policy") == [media_policy]
    assert answers["card.svg"].headers["x-content-type-options"] == "nosniff"
    assert "script-src 'self'" in answers["plain"].headers["content-security-policy"]
    assert answers["absolute"].headers["location"] == "/api/study/accounts?a=1"
    assert answers["relative"].headers["location"] == "/api/study/accounts"
    assert answers["outside"].headers["location"] == "https://example.com/internal/study/accounts"
    assert all("set-cookie" not in answer.headers for answer in answers.values())
    assert {row["route"] for row in hub.database.metrics()} == {"/api/study"}


def test_study_routes_start_and_stop_with_the_service(tmp_path: Path, monkeypatch) -> None:
    events = []

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        events.append("start")
        yield
        events.append("stop")

    monkeypatch.setattr(mcp_server, "create_study_api", lambda *_args: FastAPI(lifespan=lifespan))
    with TestClient(create_mcp_app(_settings(tmp_path))) as client:
        assert client.get("/health").status_code == 200
        assert events == ["start"]
    assert events == ["start", "stop"]


def test_time_zone_is_checked_and_stored(hub: TestClient, monkeypatch) -> None:
    applied = []
    monkeypatch.setattr(study, "_apply_timezone", applied.append)
    for body in ({"timezone": "Mars/Base"}, {"timezone": "../UTC"}, {"timezone": ""}, {}):
        response = hub.put("/api/study/timezone", headers=ORIGIN, json=body)
        assert response.status_code == 422, body
    assert hub.get("/api/study/accounts").json()["timezone"] is None

    for _ in range(2):
        response = hub.put("/api/study/timezone", headers=ORIGIN, json={"timezone": "Europe/Riga"})
        assert response.json() == {"timezone": "Europe/Riga"}
    assert hub.get("/api/study/accounts").json()["timezone"] == "Europe/Riga"
    assert applied == ["Europe/Riga"]


def test_no_study_code_can_upload_a_collection() -> None:
    files = list(Path(study.__file__).parent.glob("study*.py"))
    assert len(files) >= 2
    for file in files:
        code = re.sub(r"\s", "", file.read_text())
        assert "upload=True" not in code, file
        # Any other way to ask for a full sync must say that it is a download.
        assert code.count("full_upload_or_download(") == code.count("upload=False"), file


def test_study_page_needs_the_session_and_has_its_own_policy(hub: TestClient) -> None:
    for path in ("/study", "/study/", "/study/review", "/study/decks/12"):
        page = hub.get(path, follow_redirects=False)
        assert page.status_code == 200
        assert "<title>Study</title>" in page.text
        policy = page.headers["content-security-policy"]
        assert "style-src 'self' 'unsafe-inline';" in policy
        assert "script-src 'self';" in policy
        assert not re.search(r"<script(?![^>]*\bsrc=)|\son\w+=", page.text)
        for asset in re.findall(r'(?:src|href)="(/assets/[^"]+)"', page.text):
            assert hub.get(asset).status_code == 200, asset

    # Nothing else gets the looser policy.
    for path in ("/", "/studying", "/assets/study/index.html", "/api/study/accounts"):
        response = hub.get(path)
        assert "unsafe-inline" not in response.headers["content-security-policy"], path
    assert "<title>Anki Sync Hub</title>" in hub.get("/studying").text
    assert 'href="/study"' in hub.get("/").text

    hub.cookies.clear()
    for path, back in {
        "/study": "/?next=%2Fstudy",
        "/study/decks/12": "/?next=%2Fstudy%2Fdecks%2F12",
        "/study/add?front=a%26b": "/?next=%2Fstudy%2Fadd%3Ffront%3Da%2526b",
        "/study/a%3Fb%26next%3Dc": "/?next=%2Fstudy%2Fa%253Fb%2526next%253Dc",
    }.items():
        response = hub.get(path, follow_redirects=False)
        assert (response.status_code, response.headers["location"]) == (303, back)


def test_status_counts_the_study_copy(hub: TestClient, tmp_path: Path) -> None:
    (tmp_path / "study" / "1").mkdir()
    (tmp_path / "study" / "1" / "collection.anki2").write_bytes(b"x" * 100)

    assert hub.get("/api/status").json()["storage"] == {
        "syncBytes": 0,
        "automationBytes": 0,
        "studyBytes": 100,
    }


def test_study_content_stays_out_of_the_log(capsys) -> None:
    access, client = logging.getLogger("uvicorn.access"), logging.getLogger("httpx")
    previous = access.handlers[:], access.filters[:], client.filters[:], access.propagate
    try:
        cli.configure_logging()
        # uvicorn sets up its loggers when it starts, which must not undo the filter.
        uvicorn.Config(app=lambda: None)
        for address in (
            "/api/study/accounts/1/duplicate?front=secret",
            "/internal/study/accounts/1/media/secret.png",
            "/api/study/accounts/1/decks/5/cards?search=secret",
            "/api/study/secret",
            "/%61pi/stud%79/accounts/1/media/secret%0a.png",
            "/api/study/accounts%2F1%2Fduplicate?front=secret",
            "/api/study/accounts/1/today",
            "/api/v1/decks?limit=5",
        ):
            access.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:1", "GET", address, "1.1", 200)
        log = capsys.readouterr().out

        record = logging.LogRecord(
            "httpx", logging.INFO, "", 0, 'HTTP Request: %s %s "%s %d %s"', None, None
        )
        record.args = (
            "GET",
            httpx.URL("http://mcp:8082/internal/study/accounts/1/media/secret.png"),
            "HTTP/1.1",
            200,
            "OK",
        )
        assert client.filter(record)
    finally:
        access.handlers[:], access.filters[:], client.filters[:], access.propagate = previous

    assert "secret" not in log
    assert "GET /api/study/accounts/1/duplicate… HTTP/1.1" in log
    assert "GET /api/study/accounts/1/today HTTP/1.1" in log
    assert "GET /api/v1/decks?limit=5 HTTP/1.1" in log
    assert record.getMessage() == (
        'HTTP Request: GET http://mcp:8082/internal/study/accounts/1/media… "HTTP/1.1 200 OK"'
    )
