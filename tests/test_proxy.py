from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from anki_sync_hub.config import Settings
from anki_sync_hub.main import create_app
from anki_sync_hub.proxy import MAX_BUFFERED_BODY_BYTES


def test_sync_gateway_streams_and_records_metrics(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path,
        listen_host="127.0.0.1",
        listen_port=8080,
        sync_internal_url="http://sync.internal:8081",
        session_ttl_seconds=3600,
        cookie_secure=False,
    )
    app = create_app(settings)

    class UpstreamStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"upstream:payload"

    async def upstream(request: httpx.Request) -> httpx.Response:
        body = await request.aread()
        assert request.url == "http://sync.internal:8081/sync/hostKey?test=1"
        assert body == b"payload"
        return httpx.Response(201, stream=UpstreamStream())

    with TestClient(app) as client:
        original_client = app.state.http
        app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
        response = client.post("/sync/hostKey?test=1", content=b"payload")
        client.portal.call(original_client.aclose)

    assert response.status_code == 201
    assert response.content == b"upstream:payload"
    metrics = app.state.database.metrics()
    assert metrics[0]["route"] == "/sync"
    assert metrics[0]["requests"] == 1
    assert metrics[0]["request_bytes"] == 7
    assert metrics[0]["response_bytes"] == 16


def test_gateway_sends_short_bodies_whole_and_streams_long_ones(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path,
        listen_host="127.0.0.1",
        listen_port=8080,
        sync_internal_url="http://sync.internal:8081",
        session_ttl_seconds=3600,
        cookie_secure=False,
    )
    app = create_app(settings)
    seen = []

    class UpstreamStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"ok"

    async def upstream(request: httpx.Request) -> httpx.Response:
        framing = {"content-length", "transfer-encoding"} & set(request.headers)
        seen.append((framing, await request.aread()))
        return httpx.Response(200, stream=UpstreamStream())

    # Anki clients send chunked requests, which is what an iterator produces here.
    short = [b"file", b"names"]
    long = [b"a" * MAX_BUFFERED_BODY_BYTES, b"b", b"c" * 10]
    with TestClient(app) as client:
        original_client = app.state.http
        app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
        for chunks in (short, [], long):
            assert client.post("/msync/downloadFiles", content=iter(chunks)).status_code == 200
        client.portal.call(original_client.aclose)

    assert seen == [
        ({"content-length"}, b"filenames"),
        ({"content-length"}, b""),
        ({"transfer-encoding"}, b"".join(long)),
    ]
    assert app.state.database.metrics()[0]["request_bytes"] == 9 + len(b"".join(long))


def test_rest_api_gateway_allows_bearer_writes_without_browser_origin(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path,
        listen_host="127.0.0.1",
        listen_port=8080,
        sync_internal_url="http://sync.internal:8081",
        session_ttl_seconds=3600,
        cookie_secure=False,
        mcp_internal_url="http://automation.internal:8082",
    )
    app = create_app(settings)

    class UpstreamStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'{"id":2,"name":"Languages"}'

    async def upstream(request: httpx.Request) -> httpx.Response:
        assert request.url == "http://automation.internal:8082/api/v1/decks"
        assert request.headers["authorization"] == "Bearer ash_test"
        assert await request.aread() == b'{"name":"Languages"}'
        return httpx.Response(
            201,
            headers={"Content-Type": "application/json"},
            stream=UpstreamStream(),
        )

    with TestClient(app) as client:
        original_client = app.state.http
        app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
        response = client.post(
            "/api/v1/decks",
            headers={"Authorization": "Bearer ash_test"},
            content=b'{"name":"Languages"}',
        )
        client.portal.call(original_client.aclose)

    assert response.status_code == 201
    assert response.json() == {"id": 2, "name": "Languages"}
    metrics = app.state.database.metrics()
    assert metrics[0]["route"] == "/api/v1"


def test_rest_api_root_forwards_trailing_slash_without_internal_redirect(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path,
        listen_host="127.0.0.1",
        listen_port=8080,
        sync_internal_url="http://sync.internal:8081",
        session_ttl_seconds=3600,
        cookie_secure=False,
        mcp_internal_url="http://automation.internal:8082",
    )
    app = create_app(settings)

    class JsonStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'{"name":"Anki Sync Hub REST API"}'

    async def upstream(request: httpx.Request) -> httpx.Response:
        assert request.url == "http://automation.internal:8082/api/v1/"
        assert "transfer-encoding" not in request.headers
        return httpx.Response(
            200,
            headers={"Content-Type": "application/json"},
            stream=JsonStream(),
        )

    with TestClient(app) as client:
        original_client = app.state.http
        app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
        for path in ("/api/v1", "/api/v1/"):
            response = client.get(path, headers={"Authorization": "Bearer ash_test"})
            assert response.status_code == 200
            assert response.json() == {"name": "Anki Sync Hub REST API"}
        client.portal.call(original_client.aclose)


def test_proxy_rewrites_internal_location_and_reports_service_name_on_502(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path,
        listen_host="127.0.0.1",
        listen_port=8080,
        sync_internal_url="http://sync.internal:8081",
        session_ttl_seconds=3600,
        cookie_secure=False,
        mcp_internal_url="http://automation.internal:8082",
    )
    app = create_app(settings)

    class EmptyStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            if False:
                yield b""

    async def upstream(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/redirect":
            return httpx.Response(
                307,
                headers={"Location": "http://automation.internal:8082/api/v1/target"},
                stream=EmptyStream(),
            )
        raise httpx.ConnectError("connection refused")

    with TestClient(app) as client:
        original_client = app.state.http
        app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
        redirected = client.get(
            "/api/v1/redirect",
            headers={"Authorization": "Bearer ash_test"},
            follow_redirects=False,
        )
        failed = client.get("/api/v1/decks", headers={"Authorization": "Bearer ash_test"})
        client.portal.call(original_client.aclose)

    assert redirected.status_code == 307
    assert redirected.headers["location"] == "/api/v1/target"
    assert failed.status_code == 502
    assert "REST API" in failed.json()["detail"]
