"""读取各 AI CLI 落盘的会话日志（JSONL），供页面展示“每个会话的日志”。

只读取文件尾部有限字节，避免大文件整体加载；解析失败的行直接跳过。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,128}")
MAX_READ_BYTES = 512 * 1024
DEFAULT_LIMIT = 120
MAX_LIMIT = 400
SUPPORTED_AGENTS = {"claude", "codebuddy", "codex"}


def _home() -> Path:
    return Path(os.environ.get("MACC_AGENTS_HOME") or Path.home())


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(value)


def _content_items(content) -> list[dict]:
    if isinstance(content, str):
        return [{"kind": "text", "text": content}]
    if not isinstance(content, list):
        return []
    items = []
    for block in content:
        if isinstance(block, str):
            items.append({"kind": "text", "text": block})
            continue
        if not isinstance(block, dict):
            continue
        kind = block.get("type") or "text"
        if kind == "text":
            items.append({"kind": "text", "text": _text(block.get("text"))})
        elif kind in ("tool_use", "function_call", "custom_tool_call"):
            name = block.get("name") or block.get("tool_name") or "tool"
            args = block.get("input", block.get("arguments"))
            items.append({"kind": "tool_use", "text": f"{name} {_text(args)}"})
        elif kind == "tool_result":
            items.append({"kind": "tool_result", "text": _text(block.get("content"))})
        elif kind in ("input_text", "output_text", "reasoning_text"):
            items.append({"kind": "text", "text": _text(block.get("text"))})
    return items


def _normalize(agent: str, row: dict) -> list[dict]:
    if not isinstance(row, dict):
        return []
    ts = row.get("timestamp")
    if agent in ("claude", "codebuddy"):
        message = row.get("message") if isinstance(row.get("message"), dict) else row
        role = message.get("role") or row.get("role") or row.get("type")
        items = _content_items(message.get("content", row.get("content")))
        return [{"role": role or "log", "ts": ts, **item} for item in items if item.get("text")]
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    kind = payload.get("type")
    if kind == "message":
        items = _content_items(payload.get("content"))
        role = payload.get("role") or "message"
        return [{"role": role, "ts": ts, **item} for item in items if item.get("text")]
    if kind in ("function_call", "custom_tool_call"):
        name = payload.get("name") or "tool"
        args = payload.get("arguments") or payload.get("input")
        return [{"role": "tool", "kind": "tool_use", "text": f"{name} {_text(args)}", "ts": ts}]
    if kind in ("function_call_output", "custom_tool_call_output"):
        return [{"role": "tool", "kind": "tool_result", "text": _text(payload.get("output")), "ts": ts}]
    if kind in ("agent_message", "user_message"):
        return [{"role": "assistant" if kind == "agent_message" else "user", "kind": "text",
                 "text": _text(payload.get("message")), "ts": ts}]
    return []


def _candidate_paths(agent: str, session_id: str) -> list[Path]:
    home = _home()
    if agent == "claude":
        root = home / ".claude" / "projects"
    elif agent == "codebuddy":
        root = home / ".codebuddy" / "projects"
    elif agent == "codex":
        root = home / ".codex" / "sessions"
    else:
        return []
    if not root.exists():
        return []
    pattern = f"**/*{session_id}*.jsonl" if agent == "codex" else f"*/*{session_id}*.jsonl"
    return sorted(root.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)


def resolve_log(agent: str, session_id: str) -> Path | None:
    if agent not in SUPPORTED_AGENTS:
        return None
    if not SESSION_ID_PATTERN.fullmatch(session_id or ""):
        return None
    for path in _candidate_paths(agent, session_id):
        if path.is_file():
            return path
    return None


def _read_tail(path: Path) -> str:
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        handle.seek(max(0, size - MAX_READ_BYTES))
        return handle.read().decode("utf-8", errors="ignore")


def read_session_log(agent: str, session_id: str, limit: int = DEFAULT_LIMIT) -> dict:
    limit = max(1, min(int(limit or DEFAULT_LIMIT), MAX_LIMIT))
    path = resolve_log(agent, session_id)
    if path is None:
        return {
            "agent": agent,
            "session_id": session_id,
            "available": False,
            "items": [],
            "note": "未找到该会话的本地日志，或该 Agent 暂不支持读取日志。",
        }
    raw = _read_tail(path)
    parsed = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        parsed.extend(_normalize(agent, row))
    items = [
        {"role": str(item.get("role") or "log"), "kind": str(item.get("kind") or "text"),
         "text": str(item.get("text") or "")[:4000], "ts": item.get("ts")}
        for item in parsed if str(item.get("text") or "").strip()
    ][-limit:]
    return {
        "agent": agent,
        "session_id": session_id,
        "available": True,
        "path": str(path),
        "items": items,
        "note": "",
    }