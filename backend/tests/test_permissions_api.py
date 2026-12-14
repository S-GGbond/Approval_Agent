import json

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MACC_AGENTS_HOME", str(tmp_path))
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".codebuddy").mkdir()
    (tmp_path / ".config" / "opencode").mkdir(parents=True)
    (tmp_path / ".codex" / "config.toml").write_text(
        'approval_policy = "on-request"\nsandbox_mode = "workspace-write"\n', encoding="utf-8"
    )
    (tmp_path / ".claude" / "settings.json").write_text(json.dumps({"model": "m"}), encoding="utf-8")
    (tmp_path / ".codebuddy" / "settings.json").write_text(json.dumps({"model": "m"}), encoding="utf-8")
    (tmp_path / ".config" / "opencode" / "opencode.json").write_text(json.dumps({"model": "m"}), encoding="utf-8")
    app, bridge = create_app()
    bridge.token = "test-token"
    return TestClient(app)


HEADERS = {"x-hook-token": "test-token"}


def test_permissions_requires_token(client):
    assert client.get("/api/permissions").status_code == 401


def test_list_permissions(client):
    response = client.get("/api/permissions", headers=HEADERS)
    assert response.status_code == 200
    agents = {item["id"]: item for item in response.json()["agents"]}
    assert set(agents) == {"codex", "claude", "codebuddy", "opencode", "grok"}
    assert agents["codex"]["current"] == "manual"


def test_native_codex_controls_write_only_the_selected_key(client, tmp_path):
    path = tmp_path / ".codex" / "config.toml"
    response = client.put("/api/permissions", headers=HEADERS, json={"updates": [
        {"agent": "codex", "control": "sandbox_mode", "profile": "read-only"},
    ]})
    assert response.status_code == 200
    assert 'approval_policy = "on-request"' in path.read_text()
    response = client.put("/api/permissions", headers=HEADERS, json={"updates": [
        {"agent": "codex", "control": "approval_policy", "profile": "never"},
    ]})
    assert response.status_code == 200
    assert 'sandbox_mode = "read-only"' in path.read_text()


def test_update_codex_yolo(client, tmp_path):
    response = client.put(
        "/api/permissions",
        headers=HEADERS,
        json={"updates": [{"agent": "codex", "profile": "yolo"}]},
    )
    assert response.status_code == 200
    state = {item["id"]: item for item in response.json()["state"]["agents"]}
    assert state["codex"]["current"] == "yolo"
    text = (tmp_path / ".codex" / "config.toml").read_text(encoding="utf-8")
    assert 'approval_policy = "never"' in text


def test_update_rejects_unsupported_agent(client):
    response = client.put(
        "/api/permissions",
        headers=HEADERS,
        json={"updates": [{"agent": "ghost", "profile": "yolo"}]},
    )
    assert response.status_code == 400


def test_update_rejects_bad_profile(client):
    response = client.put(
        "/api/permissions",
        headers=HEADERS,
        json={"updates": [{"agent": "codex", "profile": "nope"}]},
    )
    assert response.status_code == 400
