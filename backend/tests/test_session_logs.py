import json

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.sessions.logs import read_session_log


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MACC_AGENTS_HOME", str(tmp_path))
    return tmp_path


def write_claude(home, session_id, rows):
    folder = home / ".claude" / "projects" / "-home-chen-Project-Demo"
    folder.mkdir(parents=True)
    path = folder / f"{session_id}.jsonl"
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")
    return path


def write_codex(home, session_id, rows):
    folder = home / ".codex" / "sessions" / "2026" / "12" / "03"
    folder.mkdir(parents=True)
    path = folder / f"rollout-2026-12-03T10-00-00-{session_id}.jsonl"
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")
    return path


def test_claude_log_extracts_text_and_tool(home):
    write_claude(home, "sess-abc", [
        {"type": "user", "sessionId": "sess-abc", "timestamp": "t1",
         "message": {"role": "user", "content": "帮我构建"}},
        {"type": "assistant", "sessionId": "sess-abc", "timestamp": "t2",
         "message": {"role": "assistant", "content": [
             {"type": "text", "text": "开始执行"},
             {"type": "tool_use", "name": "Bash", "input": {"command": "npm run build"}},
         ]}},
    ])
    result = read_session_log("claude", "sess-abc")
    assert result["available"] is True
    assert [item["role"] for item in result["items"]] == ["user", "assistant", "assistant"]
    assert result["items"][1]["text"] == "开始执行"
    assert "npm run build" in result["items"][2]["text"]


def test_codex_log_extracts_messages_and_output(home):
    write_codex(home, "sess-cx", [
        {"type": "response_item", "timestamp": "t1",
         "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "运行测试"}]}},
        {"type": "response_item", "timestamp": "t2",
         "payload": {"type": "function_call", "name": "shell", "arguments": '{"command":"pytest"}'}},
        {"type": "response_item", "timestamp": "t3",
         "payload": {"type": "function_call_output", "output": "3 passed"}},
    ])
    result = read_session_log("codex", "sess-cx")
    assert result["available"] is True
    texts = [item["text"] for item in result["items"]]
    assert "运行测试" in texts
    assert any("pytest" in text for text in texts)
    assert "3 passed" in texts


def test_missing_session_not_available(home):
    result = read_session_log("claude", "nope")
    assert result["available"] is False
    assert result["items"] == []


def test_unsupported_agent_and_bad_id(home):
    assert read_session_log("opencode", "sess-x")["available"] is False
    assert read_session_log("claude", "../../etc/passwd")["available"] is False


def test_session_log_api(home, monkeypatch):
    write_codebuddy = home / ".codebuddy" / "projects" / "home-chen"
    write_codebuddy.mkdir(parents=True)
    (write_codebuddy / "sess-cb.jsonl").write_text(
        json.dumps({"type": "message", "role": "user", "sessionId": "sess-cb",
                    "content": "hello"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    app, bridge = create_app()
    bridge.token = "t"
    client = TestClient(app)
    headers = {"x-hook-token": "t"}
    assert client.get("/api/sessions/claude/sess-cb/log").status_code == 401
    response = client.get("/api/sessions/codebuddy/sess-cb/log", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["available"] is True
    assert data["items"][0]["text"] == "hello"