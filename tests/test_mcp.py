from pathlib import Path

from starlette.testclient import TestClient

from anki_sync_hub.automation import AutomationClient
from anki_sync_hub.config import Settings
from anki_sync_hub.db import Database
from anki_sync_hub.mcp_server import create_mcp_app
from anki_sync_hub.security import hash_token


def test_mcp_requires_token_and_lists_tools(tmp_path: Path) -> None:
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
    raw_token = "ash_test_token"
    database.create_mcp_token(
        user.id, "test", raw_token[:12], hash_token(raw_token), {"read", "write"}
    )
    app = create_mcp_app(settings)
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/list",
        "params": {
            "_meta": {
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "0"},
                "io.modelcontextprotocol/clientCapabilities": {},
            }
        },
    }
    headers = {
        "Accept": "application/json",
        "MCP-Protocol-Version": "2026-07-28",
        "Mcp-Method": "tools/list",
    }
    with TestClient(app) as client:
        assert client.post("/mcp", headers=headers, json=body).status_code == 401
        response = client.post(
            "/mcp",
            headers={**headers, "Authorization": f"Bearer {raw_token}"},
            json=body,
        )

    assert response.status_code == 200
    names = {tool["name"] for tool in response.json()["result"]["tools"]}
    assert names == {
        "list_decks",
        "create_deck",
        "search_notes",
        "create_note",
        "upload_media",
        "rename_deck",
        "delete_deck",
        "update_note",
        "delete_notes",
        "search_cards",
        "update_cards",
        "delete_cards",
    }


def test_rest_api_uses_access_token_scopes(tmp_path: Path, monkeypatch) -> None:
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
    read_token = "ash_read_token"
    write_token = "ash_write_token"
    database.create_mcp_token(user.id, "reader", read_token[:12], hash_token(read_token), {"read"})
    database.create_mcp_token(
        user.id,
        "writer",
        write_token[:12],
        hash_token(write_token),
        {"read", "write"},
    )

    monkeypatch.setattr(
        AutomationClient,
        "list_decks",
        lambda self, principal: [{"id": 1, "name": f"Deck for {principal.username}"}],
    )
    monkeypatch.setattr(
        AutomationClient,
        "create_deck",
        lambda self, principal, name: {"id": 2, "name": name},
    )
    monkeypatch.setattr(
        AutomationClient,
        "search_notes",
        lambda self, principal, query, limit, offset: [
            {"id": 3, "fields": {"Front": query}, "tags": [str(limit)]}
        ],
    )
    monkeypatch.setattr(
        AutomationClient,
        "create_note",
        lambda self, principal, deck, fields, note_type, tags: {
            "noteId": 4,
            "cardCount": 1,
            "deck": deck,
        },
    )

    app = create_mcp_app(settings)
    read_headers = {"Authorization": f"Bearer {read_token}"}
    write_headers = {"Authorization": f"Bearer {write_token}"}
    with TestClient(app) as client:
        assert client.get("/api/v1/decks").status_code == 401
        decks = client.get("/api/v1/decks", headers=read_headers)
        forbidden = client.post("/api/v1/decks", headers=read_headers, json={"name": "Languages"})
        created_deck = client.post(
            "/api/v1/decks", headers=write_headers, json={"name": "Languages"}
        )
        notes = client.get(
            "/api/v1/notes",
            headers=read_headers,
            params={"query": "deck:Languages", "limit": 10},
        )
        created_note = client.post(
            "/api/v1/notes",
            headers=write_headers,
            json={
                "deck": "Languages",
                "fields": {"Front": "Hello", "Back": "Bonjour"},
                "tags": ["api"],
            },
        )
        openapi = client.get("/api/v1/openapi.json", headers=read_headers)

    assert decks.status_code == 200
    assert decks.json() == [{"id": 1, "name": "Deck for alice"}]
    assert forbidden.status_code == 403
    assert created_deck.status_code == 201
    assert created_deck.json() == {"id": 2, "name": "Languages"}
    assert notes.status_code == 200
    assert notes.json()[0]["fields"]["Front"] == "deck:Languages"
    assert created_note.status_code == 201
    assert created_note.json() == {"noteId": 4, "cardCount": 1, "deck": "Languages"}
    assert openapi.status_code == 200
    assert set(openapi.json()["paths"]) == {
        "/",
        "/decks",
        "/decks/{deck_id}",
        "/notes",
        "/notes/{note_id}",
        "/cards",
        "/media",
    }


def test_mcp_health_and_error_mapping(tmp_path: Path, monkeypatch) -> None:
    from anki_sync_hub.automation import AutomationUnavailable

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
    write_token = "ash_write_token"
    database.create_mcp_token(
        user.id, "writer", write_token[:12], hash_token(write_token), {"read", "write"}
    )

    def _fail_unavailable(self, principal):
        raise AutomationUnavailable("Sync service error: offline")

    monkeypatch.setattr(AutomationClient, "list_decks", _fail_unavailable)
    app = create_mcp_app(settings)
    headers = {"Authorization": f"Bearer {write_token}"}
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/api/v1/decks", headers=headers).status_code == 503
        assert (
            client.post("/api/v1/decks", headers=headers, json={"name": "   "}).status_code == 422
        )
        bad_tags = client.post(
            "/api/v1/notes",
            headers=headers,
            json={
                "deck": "Languages",
                "fields": {"Front": "Hello", "Back": "Hi"},
                "tags": ["bad tag"],
            },
        )
        assert bad_tags.status_code == 422


def _app_with_tokens(tmp_path: Path, **scopes: set[str]):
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
    for name, granted in scopes.items():
        database.create_mcp_token(user.id, name, name, hash_token(name), granted)
    return create_mcp_app(settings)


def test_management_endpoints_pass_arguments_and_require_scopes(
    tmp_path: Path, monkeypatch
) -> None:
    calls = []
    for method in (
        "rename_deck",
        "delete_deck",
        "update_note",
        "delete_notes",
        "search_cards",
        "update_cards",
        "delete_cards",
    ):

        def record(self, principal, *args, _method=method):
            calls.append((_method, *args))
            return [] if _method in {"search_cards", "update_cards"} else {}

        monkeypatch.setattr(AutomationClient, method, record)

    app = _app_with_tokens(
        tmp_path, reader={"read"}, writer={"read", "write"}, deleter={"destructive"}
    )
    requests = [
        ("deleter", "DELETE", "/decks/5?expected_cards=3", None, ("delete_deck", 5, 3)),
        ("deleter", "DELETE", "/decks/5", None, ("delete_deck", 5, 0)),
        ("deleter", "DELETE", "/notes?id=1&id=2", None, ("delete_notes", [1, 2])),
        ("deleter", "DELETE", "/cards?id=7", None, ("delete_cards", [7])),
        ("writer", "PATCH", "/decks/5", {"name": "A::B"}, ("rename_deck", 5, "A::B")),
        ("writer", "PATCH", "/notes/6", {"tags": []}, ("update_note", 6, None, [])),
        (
            "writer",
            "PATCH",
            "/cards",
            {"card_ids": [7], "suspended": False, "flag": 0},
            ("update_cards", [7], None, False, 0),
        ),
        ("reader", "GET", "/cards?query=tag:x&offset=50", None, ("search_cards", "tag:x", 50, 50)),
    ]
    with TestClient(app) as client:

        def send(token, method, path, json=None):
            return client.request(
                method, f"/api/v1{path}", headers={"Authorization": f"Bearer {token}"}, json=json
            )

        for token, method, path, body, expected in requests:
            calls.clear()
            assert send(token, method, path, body).status_code == 200, path
            assert calls == [expected]
            calls.clear()
            wrong_token = "reader" if token == "writer" else "writer"
            if token != "reader":
                assert send(wrong_token, method, path, body).status_code == 403, path
                assert calls == []

        for method, path, body in (
            ("DELETE", "/notes", None),
            ("DELETE", "/cards?id=0", None),
            ("DELETE", "/cards?" + "&".join(f"id={i}" for i in range(1, 102)), None),
            ("DELETE", "/decks/0", None),
        ):
            assert send("deleter", method, path, body).status_code == 422, path
        for path, body in (
            ("/cards", {"card_ids": [], "flag": 1}),
            ("/cards", {"card_ids": [1], "flag": 8}),
            ("/cards", {"card_ids": [1], "deck": "A", "suspend": True}),
            ("/notes/1", {"tags": [], "field": {}}),
        ):
            assert send("writer", "PATCH", path, body).status_code == 422, body
        assert calls == []


def _call_tool(client: TestClient, token: str, name: str, arguments: dict) -> dict:
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": name,
            "arguments": arguments,
            "_meta": {
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "0"},
                "io.modelcontextprotocol/clientCapabilities": {},
            },
        },
    }
    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {token}",
        "MCP-Protocol-Version": "2026-07-28",
        "Mcp-Method": "tools/call",
        "Mcp-Name": name,
    }
    return client.post("/mcp", headers=headers, json=body).json()["result"]


def test_mcp_management_tools_pass_arguments_and_require_scopes(
    tmp_path: Path, monkeypatch
) -> None:
    app = _app_with_tokens(
        tmp_path, reader={"read"}, writer={"read", "write"}, deleter={"destructive"}
    )
    cases = [
        ("reader", "search_notes", {"query": "x", "offset": 5}, ("x", 50, 5)),
        ("reader", "search_cards", {"query": "x", "limit": 9, "offset": 5}, ("x", 9, 5)),
        ("writer", "rename_deck", {"deck_id": 5, "name": "A"}, (5, "A")),
        (
            "writer",
            "update_note",
            {"note_id": 6, "fields": {"Back": "b"}},
            (6, {"Back": "b"}, None),
        ),
        (
            "writer",
            "update_cards",
            {"card_ids": [7], "deck": "D", "suspended": False, "flag": 2},
            ([7], "D", False, 2),
        ),
        ("deleter", "delete_deck", {"deck_id": 5, "expected_cards": 3}, (5, 3)),
        ("deleter", "delete_notes", {"note_ids": [1, 2]}, ([1, 2],)),
        ("deleter", "delete_cards", {"card_ids": [7]}, ([7],)),
    ]
    calls = []
    with TestClient(app) as client:
        for token, name, arguments, expected in cases:

            def record(self, principal, *args, _name=name):
                calls.append(args)
                return [] if _name.startswith("search") or _name == "update_cards" else {}

            monkeypatch.setattr(AutomationClient, name, record)
            calls.clear()
            assert not _call_tool(client, token, name, arguments).get("isError"), name
            assert calls == [expected]
            other = "deleter" if token == "reader" else "reader"
            assert _call_tool(client, other, name, arguments)["isError"] is True
            assert calls == [expected]
        refused = _call_tool(client, "writer", "delete_notes", {"note_ids": [1]})
    assert "Allow deletions" in refused["content"][0]["text"]
