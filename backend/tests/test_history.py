import json

import pytest
from fastapi.testclient import TestClient

from backend.app.history import HistoryStore
from backend.app.main import create_app
from backend.app.runtime.hook_bridge import HookBridge

PAYLOAD = {
    "session_id": "sess-1",
    "tool_name": "Bash",
    "tool_input": {"command": "npm run build"},
    "cwd": "/home/chen/Project/Demo",
}


@pytest.fixture()
def store(tmp_path):
    return HistoryStore(tmp_path / "history.sqlite3")


def test_record_groups_and_list(store):
    store.record(request_id="a", agent="codebuddy", event="PreToolUse", payload=PAYLOAD,
                 decision="allow", source="manual", reason="ok", created_at=100, decided_at=101)
    store.record(request_id="b", agent="codebuddy", event="PreToolUse", payload=PAYLOAD,
                 decision="deny", source="timeout", reason="timeout", created_at=200, decided_at=201)
    store.record(request_id="c", agent="codex", event="PreToolUse",
                 payload={**PAYLOAD, "cwd": "/home/chen/Project/Other"},
                 decision="allow", source="auto", reason="yolo", created_at=300, decided_at=300)

    groups = store.groups()
    assert len(groups) == 2
    assert {group["agent"] for group in groups} == {"codebuddy", "codex"}

    result = store.list(project="/home/chen/Project/Demo", agent="codebuddy")
    assert result["total"] == 2
    assert [item["id"] for item in result["items"]] == ["b", "a"]

    search = store.list(query="npm run")
    assert search["total"] == 3

    detail = store.get("a")
    assert detail["decision"] == "allow"
    assert detail["tool_input"]["command"] == "npm run build"
    assert detail["project_name"] == "Demo"


def test_history_api(tmp_path, monkeypatch):
    monkeypatch.setenv("MACC_DB_PATH", str(tmp_path / "api.sqlite3"))
    app, bridge = create_app()
    bridge.token = "t"
    bridge.history.record(request_id="x", agent="claude", event="PreToolUse",
                          payload=PAYLOAD, decision="deny", source="manual",
                          reason="no", created_at=1, decided_at=2)
    client = TestClient(app)
    headers = {"x-hook-token": "t"}
    assert client.get("/api/history/groups").status_code == 401
    groups = client.get("/api/history/groups", headers=headers).json()["groups"]
    assert groups[0]["agent"] == "claude"
    items = client.get("/api/history", headers=headers).json()
    assert items["total"] == 1
    detail = client.get("/api/history/x", headers=headers).json()
    assert detail["reason"] == "no"
    assert client.get("/api/history/nope", headers=headers).status_code == 404


def test_bridge_records_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.runtime.hook_bridge.current_profile", lambda agent: "manual")
    bridge = HookBridge(token="t", history_db=tmp_path / "bridge.sqlite3", decision_timeout=0.01)
    with TestClient(bridge.create_app()) as client:
        response = client.post("/api/hooks/codebuddy/PreToolUse", json=PAYLOAD,
                               headers={"Authorization": "Bearer t"})
    assert response.json()["hookSpecificOutput"]["permissionDecision"] == "deny"
    rows = bridge.history.list()
    assert rows["total"] == 1
    assert rows["items"][0]["source"] == "timeout"


def test_bridge_records_auto_allow(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.runtime.hook_bridge.current_profile", lambda agent: "yolo")
    bridge = HookBridge(token="t", history_db=tmp_path / "auto.sqlite3", decision_timeout=0.01)
    with TestClient(bridge.create_app()) as client:
        response = client.post("/api/hooks/codex/PreToolUse", json=PAYLOAD,
                               headers={"Authorization": "Bearer t"})
    assert response.json()["hookSpecificOutput"]["permissionDecision"] == "allow"
    rows = bridge.history.list()
    assert rows["total"] == 1
    assert rows["items"][0]["source"] == "auto"
