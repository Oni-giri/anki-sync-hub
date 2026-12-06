from pathlib import Path


def test_umbrel_proxy_bypasses_app_auth_only_for_machine_routes() -> None:
    compose = (
        Path(__file__).parents[1] / "packaging/umbrel/anki-sync-hub/docker-compose.yml"
    ).read_text()
    whitelist_line = next(line for line in compose.splitlines() if "PROXY_AUTH_WHITELIST:" in line)
    routes = set(whitelist_line.split('"', 2)[1].split(","))

    assert routes == {
        "/api/v1",
        "/api/v1/*",
        "/sync",
        "/sync/*",
        "/msync",
        "/msync/*",
        "/mcp",
        "/mcp/*",
    }
    assert "/api/*" not in routes


def test_umbrel_compose_uses_full_container_names_and_healthchecks() -> None:
    compose = (
        Path(__file__).parents[1] / "packaging/umbrel/anki-sync-hub/docker-compose.yml"
    ).read_text()

    assert "http://sync:" not in compose
    assert "http://mcp:" not in compose
    assert "http://anki-sync-hub_sync_1:8081" in compose
    assert "http://anki-sync-hub_mcp_1:8082" in compose
    assert "condition: service_healthy" in compose
