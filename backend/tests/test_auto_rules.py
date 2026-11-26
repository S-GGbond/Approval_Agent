import json
import stat
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.runtime.hook_bridge import HookBridge

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def bridge(tmp_path):
    return HookBridge(
        token=TOKEN,
        rules_path=tmp_path / "auto-rules.json",
        decision_timeout=0.01,
    )


@pytest.fixture
def client(bridge):
    with TestClient(bridge.create_app()) as test_client:
        yield test_client


def set_rules(client, rules):
    response = client.put("/api/hooks/auto-rules", json={"rules": rules}, headers=AUTH)
    assert response.status_code == 200
    return response.json()


def post_tool(client, agent, tool_name, tool_input=None, event="PreToolUse"):
    return client.post(
        f"/api/hooks/{agent}/{event}",
        json={"tool_name": tool_name, "tool_input": tool_input or {}},
        headers=AUTH,
    )


def pre_tool_decision(response):
    return response.json()["hookSpecificOutput"]["permissionDecision"]


def test_default_mode_requires_manual_decision(client, bridge):
    assert client.get("/api/hooks/auto-rules", headers=AUTH).json() == {
        "rules": {},
        "recent_auto": [],
    }

    response = post_tool(client, "claude", "Read", {"file_path": "/tmp/a"})

    assert response.status_code == 200
    assert pre_tool_decision(response) == "deny"
    assert "timeout" in response.json()["hookSpecificOutput"]["permissionDecisionReason"]
    assert bridge.recent_auto == []
    assert bridge.pending == {}


def test_read_only_auto_allows_read_case_insensitively(client, bridge):
    set_rules(client, {"claude": {"mode": "read_only"}})

    response = post_tool(client, "claude", "rEaD", {"file_path": "/tmp/example.py"})

    assert pre_tool_decision(response) == "allow"
    output = response.json()["hookSpecificOutput"]
    assert "read_only" in output["permissionDecisionReason"]
    assert bridge.pending == {}
    assert bridge.recent_auto[0]["command"] == "/tmp/example.py"


@pytest.mark.parametrize("tool_name", ["Bash", "Edit", "Write"])
def test_read_only_never_auto_allows_write_tools(client, bridge, tool_name):
    set_rules(client, {"claude": {"mode": "read_only"}})

    response = post_tool(client, "claude", tool_name, {"command": "echo unsafe"})

    assert pre_tool_decision(response) == "deny"
    assert bridge.recent_auto == []


def test_all_auto_allows_bash(client, bridge):
    set_rules(client, {"claude": {"mode": "all"}})

    response = post_tool(client, "claude", "Bash", {"command": "pytest -q"})

    assert pre_tool_decision(response) == "allow"
    assert bridge.pending == {}
    assert bridge.recent_auto == [
        {
            "agent": "claude",
            "event": "PreToolUse",
            "tool_name": "Bash",
            "command": "pytest -q",
            "reason": bridge.recent_auto[0]["reason"],
            "decided_at": bridge.recent_auto[0]["decided_at"],
        }
    ]
    assert "all" in bridge.recent_auto[0]["reason"]


def test_agent_rules_are_isolated(client, bridge):
    state = set_rules(client, {
        "agent-a": {"mode": "all"},
        "agent-b": {"mode": "read_only"},
    })

    allowed = post_tool(client, "agent-a", "Bash", {"command": "echo a"})
    manual = post_tool(client, "agent-b", "Bash", {"command": "echo b"})

    assert pre_tool_decision(allowed) == "allow"
    assert pre_tool_decision(manual) == "deny"
    assert [item["agent"] for item in bridge.recent_auto] == ["agent-a"]
    assert client.get("/api/hooks/auto-rules", headers=AUTH).json()["rules"] == state["rules"]


def test_rules_persist_and_reload_with_partial_updates(tmp_path):
    rules_path = tmp_path / "nested" / "auto-rules.json"
    bridge = HookBridge(token=TOKEN, rules_path=rules_path)
    with TestClient(bridge.create_app()) as client:
        set_rules(client, {"agent-a": {"mode": "read_only"}})
        state = set_rules(client, {"agent-b": {"mode": "manual"}})

    assert state["rules"] == {
        "agent-a": {"mode": "read_only"},
        "agent-b": {"mode": "manual"},
    }
    assert json.loads(rules_path.read_text(encoding="utf-8")) == {"rules": state["rules"]}
    assert stat.S_IMODE(rules_path.stat().st_mode) == 0o600

    reloaded = HookBridge(token=TOKEN, rules_path=rules_path)
    with TestClient(reloaded.create_app()) as client:
        response = client.get("/api/hooks/auto-rules", headers=AUTH)
        assert response.json()["rules"] == state["rules"]


def test_invalid_mode_returns_400_without_changing_rules(client, bridge):
    original = set_rules(client, {"claude": {"mode": "read_only"}})

    response = client.put(
        "/api/hooks/auto-rules",
        json={"rules": {"claude": {"mode": "automatic"}}},
        headers=AUTH,
    )

    assert response.status_code == 400
    assert bridge.auto_rules == original["rules"]
    assert client.get("/api/hooks/auto-rules", headers=AUTH).json()["rules"] == original["rules"]


def test_auto_rules_routes_require_authentication(client):
    get_response = client.get("/api/hooks/auto-rules")
    put_response = client.put(
        "/api/hooks/auto-rules",
        json={"rules": {"claude": {"mode": "all"}}},
    )

    assert get_response.status_code == 401
    assert put_response.status_code == 401


def test_recent_auto_records_details_truncates_and_caps(client):
    set_rules(client, {"claude": {"mode": "all"}})
    long_command = "x" * 600

    response = post_tool(client, "claude", "Bash", {"command": long_command})
    assert pre_tool_decision(response) == "allow"
    first = client.get("/api/hooks/auto-rules", headers=AUTH).json()["recent_auto"][0]
    assert first["agent"] == "claude"
    assert first["event"] == "PreToolUse"
    assert first["tool_name"] == "Bash"
    assert first["command"] == "x" * 500
    assert "all" in first["reason"]
    assert isinstance(first["decided_at"], float)

    for index in range(1, 101):
        response = post_tool(client, "claude", "Read", {"command": f"cmd-{index}"})
        assert pre_tool_decision(response) == "allow"

    recent = client.get("/api/hooks/auto-rules", headers=AUTH).json()["recent_auto"]
    assert len(recent) == 100
    assert recent[0]["command"] == "cmd-1"
    assert recent[-1]["command"] == "cmd-100"


def test_invalid_agent_and_rule_limit_return_400(client):
    invalid_agent = client.put(
        "/api/hooks/auto-rules",
        json={"rules": {"bad agent": {"mode": "all"}}},
        headers=AUTH,
    )
    too_many = client.put(
        "/api/hooks/auto-rules",
        json={"rules": {f"agent-{index}": {"mode": "manual"} for index in range(33)}},
        headers=AUTH,
    )

    assert invalid_agent.status_code == 400
    assert too_many.status_code == 400