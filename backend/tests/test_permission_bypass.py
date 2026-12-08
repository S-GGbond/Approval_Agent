import pytest
from fastapi.testclient import TestClient

from backend.app.runtime.hook_bridge import HookBridge

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture()
def bridge(tmp_path):
    return HookBridge(token=TOKEN, rules_path=tmp_path / "rules.json", decision_timeout=0.01)


def test_yolo_agent_is_not_queued(monkeypatch, bridge):
    monkeypatch.setattr("backend.app.runtime.hook_bridge.current_profile", lambda agent: "yolo")
    with TestClient(bridge.create_app()) as client:
        response = client.post("/api/hooks/codebuddy/PreToolUse",
                               json={"tool_name": "Bash", "tool_input": {"command": "ls"}},
                               headers=AUTH)
    assert response.json()["hookSpecificOutput"]["permissionDecision"] == "allow"
    assert bridge.pending == {}


def test_allow_agent_is_not_queued(monkeypatch, bridge):
    monkeypatch.setattr("backend.app.runtime.hook_bridge.current_profile", lambda agent: "allow")
    with TestClient(bridge.create_app()) as client:
        response = client.post("/api/hooks/opencode/PreToolUse",
                               json={"tool_name": "bash", "tool_input": {"command": "ls"}},
                               headers=AUTH)
    assert response.json()["hookSpecificOutput"]["permissionDecision"] == "allow"
    assert bridge.pending == {}


def test_manual_agent_still_goes_manual(monkeypatch, bridge):
    monkeypatch.setattr("backend.app.runtime.hook_bridge.current_profile", lambda agent: "manual")
    with TestClient(bridge.create_app()) as client:
        response = client.post("/api/hooks/codebuddy/PreToolUse",
                               json={"tool_name": "Bash", "tool_input": {"command": "ls"}},
                               headers=AUTH)
    assert response.json()["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "timeout" in response.json()["hookSpecificOutput"]["permissionDecisionReason"]
    assert bridge.pending == {}


def test_payload_mode_overrides_stale_config(monkeypatch, bridge):
    # 配置仍是 yolo，但终端里已切成 default → 必须走人工
    monkeypatch.setattr("backend.app.runtime.hook_bridge.current_profile", lambda agent: "yolo")
    with TestClient(bridge.create_app()) as client:
        response = client.post("/api/hooks/codebuddy/PreToolUse",
                               json={"tool_name": "Bash", "tool_input": {"command": "ls"},
                                     "permission_mode": "default"},
                               headers=AUTH)
    assert response.json()["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "timeout" in response.json()["hookSpecificOutput"]["permissionDecisionReason"]


def test_payload_bypass_allows_even_if_config_manual(monkeypatch, bridge):
    monkeypatch.setattr("backend.app.runtime.hook_bridge.current_profile", lambda agent: "manual")
    with TestClient(bridge.create_app()) as client:
        response = client.post("/api/hooks/codebuddy/PreToolUse",
                               json={"tool_name": "Bash", "tool_input": {"command": "ls"},
                                     "permissionMode": "bypassPermissions"},
                               headers=AUTH)
    assert response.json()["hookSpecificOutput"]["permissionDecision"] == "allow"
    assert bridge.pending == {}
