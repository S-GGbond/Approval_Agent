"""审批历史的 SQLite 存储。

每次进入审批流程的请求（人工批准/拒绝、超时、yolo/allow 自动放行）都会落一行，
按项目目录与 Agent 分类查询。
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[3] / "data" / "macc.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    agent TEXT NOT NULL,
    project_path TEXT,
    project_name TEXT,
    session_id TEXT,
    event TEXT,
    tool_name TEXT,
    summary TEXT,
    tool_input TEXT,
    decision TEXT,
    source TEXT,
    reason TEXT,
    created_at REAL,
    decided_at REAL,
    duration_ms INTEGER
);
CREATE INDEX IF NOT EXISTS idx_approvals_created ON approvals(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_approvals_project ON approvals(project_path, agent);
"""


def _extract(payload: dict) -> dict:
    payload = payload if isinstance(payload, dict) else {}
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        tool_input = {}
    cwd = (
        payload.get("cwd")
        or payload.get("workdir")
        or tool_input.get("cwd")
        or tool_input.get("workdir")
        or payload.get("project_path")
        or ""
    )
    cwd = str(cwd) if cwd else ""
    project_name = Path(cwd).name if cwd else ""
    session = payload.get("session_id") or payload.get("sessionId") or ""
    tool = payload.get("tool_name") or payload.get("tool") or payload.get("event") or ""
    summary = (
        tool_input.get("command")
        or tool_input.get("file_path")
        or tool_input.get("path")
        or tool_input.get("url")
        or ""
    )
    return {
        "project_path": cwd,
        "project_name": project_name,
        "session_id": str(session) if session else "",
        "tool_name": str(tool) if tool else "",
        "summary": str(summary)[:500],
        "tool_input": json.dumps(tool_input, ensure_ascii=False)[:20000],
    }


class HistoryStore:
    def __init__(self, path: str | Path | None = None) -> None:
        env_path = os.environ.get("MACC_DB_PATH")
        self.path = Path(path or env_path or DEFAULT_DB)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def record(self, *, request_id: str, agent: str, event: str, payload: dict,
               decision: str, source: str, reason: str = "",
               created_at: float | None = None, decided_at: float | None = None,
               duration_ms: int | None = None) -> None:
        info = _extract(payload)
        decided = decided_at if decided_at is not None else (created_at or 0)
        try:
            with self._lock, self._connect() as conn:
                conn.execute(
                    """INSERT OR IGNORE INTO approvals
                    (id, agent, project_path, project_name, session_id, event, tool_name,
                     summary, tool_input, decision, source, reason, created_at, decided_at, duration_ms)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        request_id, agent, info["project_path"], info["project_name"],
                        info["session_id"], event, info["tool_name"], info["summary"],
                        info["tool_input"], decision, source, str(reason or "")[:2000],
                        created_at, decided, duration_ms,
                    ),
                )
        except sqlite3.Error:
            # 历史记录失败不应影响审批链路
            pass

    def groups(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT project_path, project_name, agent, COUNT(*) AS count,
                          MAX(created_at) AS last_at
                   FROM approvals
                   GROUP BY project_path, agent
                   ORDER BY last_at DESC"""
            ).fetchall()
        return [dict(row) for row in rows]

    def _where(self, project: str | None, agent: str | None, query: str | None):
        clauses = []
        args: list = []
        if project:
            clauses.append("project_path = ?")
            args.append(project)
        if agent:
            clauses.append("agent = ?")
            args.append(agent)
        if query:
            like = f"%{query}%"
            clauses.append("(project_name LIKE ? OR project_path LIKE ? OR agent LIKE ? OR tool_name LIKE ? OR summary LIKE ?)")
            args.extend([like, like, like, like, like])
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", args

    def list(self, project: str | None = None, agent: str | None = None,
             query: str | None = None, limit: int = 50, offset: int = 0) -> dict:
        limit = max(1, min(int(limit or 50), 200))
        offset = max(0, int(offset or 0))
        where, args = self._where(project, agent, query)
        with self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM approvals" + where, args).fetchone()[0]
            rows = conn.execute(
                """SELECT id, agent, project_path, project_name, session_id, event,
                          tool_name, summary, decision, source, reason, created_at,
                          decided_at, duration_ms
                   FROM approvals""" + where + " ORDER BY created_at DESC LIMIT ? OFFSET ?",
                args + [limit, offset],
            ).fetchall()
        return {"items": [dict(row) for row in rows], "total": total,
                "limit": limit, "offset": offset}

    def get(self, request_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM approvals WHERE id = ?", (request_id,)).fetchone()
        if row is None:
            return None
        data = dict(row)
        try:
            data["tool_input"] = json.loads(data.get("tool_input") or "{}")
        except ValueError:
            data["tool_input"] = {}
        return data