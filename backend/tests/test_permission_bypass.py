import json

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


def test_approval_routing_overrides_native_mode_without_activating_saved_auto_rules(bridge, tmp_path, monkeypatch):
    cli_config = tmp_path / ".codebuddy" / "settings.json"
    cli_config.parent.mkdir()
    monkeypatch.setenv("MACC_AGENTS_HOME", str(tmp_path))
    original_config = '{"permissions":{"defaultMode":"bypassPermissions"}}'
    cli_config.write_text(original_config)
    payload = {"tool_name": "Bash", "permission_mode": "bypassPermissions"}
    with TestClient(bridge.create_app()) as client:
        response = client.put("/api/hooks/auto-rules", headers=AUTH, json={
            "rules": {"codebuddy": {"mode": "all"}}, "routing": {"codebuddy": "manual"},
        })
        assert response.status_code == 200
        response = client.post("/api/hooks/codebuddy/PreToolUse", headers=AUTH, json=payload)
        decision = response.json()["hookSpecificOutput"]
        assert decision["permissionDecision"] == "deny"
        assert "timeout" in decision["permissionDecisionReason"]
        response = client.put("/api/hooks/auto-rules", headers=AUTH, json={"routing": {"codebuddy": "native"}})
        assert response.json()["rules"] == {"codebuddy": {"mode": "all"}}
        for event in ("PreToolUse", "PermissionRequest"):
            response = client.post(f"/api/hooks/codebuddy/{event}", headers=AUTH, json=payload)
            assert response.json() == {"ok": True}
    assert cli_config.read_text() == original_config
    reloaded = HookBridge(token=TOKEN, rules_path=bridge.rules_path, history_db=":memory:")
    with TestClient(reloaded.create_app()) as client:
        assert client.get("/api/hooks/auto-rules", headers=AUTH).json()["routing"] == {"codebuddy": "native"}
        response = client.put("/api/hooks/auto-rules", headers=AUTH, json={"routing": {"codebuddy": "legacy"}})
        assert response.json()["routing"] == {}
        assert "codebuddy" not in json.loads(bridge.rules_path.read_text())["routing"]


def test_grok_always_approve_still_uses_explicit_macc_approval(bridge):
    payload = {"tool_name": "Bash", "permissionMode": "bypassPermissions"}
    with TestClient(bridge.create_app()) as client:
        response = client.put("/api/hooks/auto-rules", headers=AUTH, json={"routing": {"grok": "manual"}})
        assert response.status_code == 200
        response = client.post("/api/hooks/grok/PreToolUse", headers=AUTH, json=payload)
        assert response.json()["hookSpecificOutput"]["permissionDecisionReason"] == "hook bridge decision timeout"
        response = client.put("/api/hooks/auto-rules", headers=AUTH, json={"routing": {"grok": "native"}})
        assert response.status_code == 200
        response = client.post("/api/hooks/grok/PreToolUse", headers=AUTH, json=payload)
        assert response.json() == {"ok": True}
