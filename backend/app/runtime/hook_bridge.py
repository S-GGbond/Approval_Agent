"""本地 Hook Bridge：接收各 Agent 的 Hook 事件，审批类事件挂起等待决定。

安全约束（规划书 §10.5 / §16）：
- 仅监听 127.0.0.1
- 随机令牌认证（Authorization: Bearer / x-hook-token）
- 审批必须绑定原生请求 ID，同一审批只能处理一次
- 超时按 Agent 能力配置，超时默认拒绝
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

from ..history import HistoryStore
from ..permissions import current_profile

DECISION_EVENTS = {"PreToolUse", "PermissionRequest"}
AUTO_RULE_MODES = {"manual", "read_only", "all"}
APPROVAL_ROUTES = {"legacy", "manual", "native"}
READ_ONLY_TOOLS = {
    "read", "readfile", "glob", "grep", "ls", "list", "search", "view", "todoread",
}
AGENT_NAME_PATTERN = re.compile(r"[A-Za-z0-9_.-]{1,64}")
MAX_AUTO_RULES = 32
MAX_RECENT_AUTO = 100
DEFAULT_RULES_PATH = Path(__file__).resolve().parents[3] / "data" / "auto-rules.json"


class HookEvent(BaseModel):
    agent: str
    event: str
    payload: dict
    received_at: float = 0.0


@dataclass
class PendingDecision:
    id: str
    agent: str
    event: str
    payload: dict
    future: asyncio.Future
    created_at: float


@dataclass
class HookBridge:
    token: str = field(default_factory=lambda: secrets.token_hex(16))
    events: list[HookEvent] = field(default_factory=list)
    pending: dict[str, PendingDecision] = field(default_factory=dict)
    resolved: dict[str, dict] = field(default_factory=dict)
    decision_timeout: float = 570.0
    rules_path: Path | str | None = None
    auto_rules: dict[str, dict[str, str]] = field(default_factory=dict)
    approval_routing: dict[str, str] = field(default_factory=dict, init=False)
    recent_auto: list[dict] = field(default_factory=list)
    history_db: str | Path | None = None
    history: HistoryStore = field(init=False)

    def __post_init__(self) -> None:
        self.history = HistoryStore(self.history_db)
        self.rules_path = Path(self.rules_path) if self.rules_path else DEFAULT_RULES_PATH
        self.auto_rules = self._load_rules()

    def _load_rules(self) -> dict[str, dict[str, str]]:
        try:
            data = json.loads(Path(self.rules_path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        routing = data.get("routing") if isinstance(data, dict) else None
        if isinstance(routing, dict):
            self.approval_routing = {
                agent: mode for agent, mode in routing.items()
                if AGENT_NAME_PATTERN.fullmatch(agent) and mode in ("manual", "native")
            }
        rules = data.get("rules") if isinstance(data, dict) else None
        if not isinstance(rules, dict):
            return {}
        loaded = {}
        for agent, rule in rules.items():
            if not isinstance(agent, str) or not AGENT_NAME_PATTERN.fullmatch(agent):
                continue
            mode = rule.get("mode") if isinstance(rule, dict) else None
            if not isinstance(mode, str) or mode not in AUTO_RULE_MODES:
                continue
            loaded[agent] = {"mode": mode}
            if len(loaded) == MAX_AUTO_RULES:
                break
        return loaded

    def _write_rules(self, rules: dict[str, dict[str, str]], routing: dict[str, str]) -> None:
        path = Path(self.rules_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent,
                prefix=f".{path.name}.", suffix=".tmp", delete=False,
            ) as temp_file:
                temp_path = Path(temp_file.name)
                os.chmod(temp_path, 0o600)
                json.dump({"rules": rules, "routing": routing}, temp_file, ensure_ascii=False, indent=2)
                temp_file.write("\n")
                temp_file.flush()
                os.fsync(temp_file.fileno())
            os.replace(temp_path, path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    def _agent_mode(self, agent: str, payload: dict | None = None) -> str | None:
        """优先使用 hook payload 里的实时权限模式，回退到配置文件（短缓存）。

        Claude/CodeBuddy 的会话内权限切换不写配置文件，但会把 permission_mode
        带进 hook 请求；以它为准，终端里关掉 yolo 后就能立即恢复人工审批。
        """
        live = _permission_mode_from_payload(payload)
        if live is not None:
            return live
        # 每次实时读取各 CLI 的配置文件，避免使用过期缓存。
        try:
            return current_profile(agent)
        except Exception:
            return None

    def _auto_decision(self, agent: str, event: str, payload: dict) -> dict | None:
        """已停用：不再由 MACC 抓到请求后自动放行。

        自动放行改为直接设置各 CLI 自身的权限模式（backend/app/permissions）。
        此方法恒返回 None，所有决策事件都进入人工审批队列。
        """
        return None

    def _rules_state(self) -> dict:
        return {
            "rules": {agent: dict(rule) for agent, rule in self.auto_rules.items()},
            "routing": dict(self.approval_routing),
            "recent_auto": [dict(item) for item in self.recent_auto],
        }

    def _auto_decision(self, agent: str, event: str, payload: dict) -> dict | None:
        mode = self.auto_rules.get(agent, {}).get("mode", "manual")
        tool_name = payload.get("tool_name", "")
        if not isinstance(tool_name, str):
            tool_name = str(tool_name)
        if mode == "manual":
            return None
        if mode == "read_only" and tool_name.casefold() not in READ_ONLY_TOOLS:
            return None
        if mode not in {"read_only", "all"}:
            return None
        reason = f"auto-approved by {mode} rule"
        tool_input = payload.get("tool_input")
        if not isinstance(tool_input, dict):
            tool_input = {}
        command = tool_input.get("command") or tool_input.get("file_path") or ""
        if not isinstance(command, str):
            command = str(command)
        self.recent_auto.append({
            "agent": agent,
            "event": event,
            "tool_name": tool_name,
            "command": command[:500],
            "reason": reason,
            "decided_at": time.time(),
        })
        if len(self.recent_auto) > MAX_RECENT_AUTO:
            del self.recent_auto[:-MAX_RECENT_AUTO]
        return {"behavior": "allow", "reason": reason}

    def create_app(self) -> FastAPI:
        app = FastAPI(title="MACC Hook Bridge")

        def check_token(authorization: str | None, x_hook_token: str | None) -> None:
            supplied = x_hook_token or (
                authorization.removeprefix("Bearer ") if authorization else None
            )
            if supplied != self.token:
                raise HTTPException(status_code=401, detail="invalid hook token")

        @app.get("/api/hooks/health")
        async def health(authorization: str | None = Header(None),
                         x_hook_token: str | None = Header(None)):
            check_token(authorization, x_hook_token)
            return {"ok": True, "events": len(self.events), "pending": len(self.pending)}


        @app.get("/api/hooks/pending")
        async def list_pending(authorization: str | None = Header(None),
                               x_hook_token: str | None = Header(None)):
            check_token(authorization, x_hook_token)
            return [{
                "id": p.id, "agent": p.agent, "event": p.event,
                "payload": p.payload, "created_at": p.created_at,
            } for p in self.pending.values()]

        @app.post("/api/hooks/decisions/{decision_id}")
        async def decide(decision_id: str, body: dict,
                         authorization: str | None = Header(None),
                         x_hook_token: str | None = Header(None)):
            check_token(authorization, x_hook_token)
            p = self.pending.get(decision_id)
            if not p:
                raise HTTPException(status_code=404, detail="decision not found or already resolved")
            if not p.future.done():
                p.future.set_result(body)
            return {"ok": True}

        @app.get("/api/hooks/events")
        async def list_events(authorization: str | None = Header(None),
                              x_hook_token: str | None = Header(None)):
            check_token(authorization, x_hook_token)
            return [{
                "agent": e.agent, "event": e.event,
                "payload": e.payload, "received_at": e.received_at,
            } for e in self.events]

        @app.get("/api/hooks/auto-rules")
        async def get_auto_rules(authorization: str | None = Header(None),
                                 x_hook_token: str | None = Header(None)):
            check_token(authorization, x_hook_token)
            return self._rules_state()

        @app.put("/api/hooks/auto-rules")
        async def put_auto_rules(body: dict,
                                 authorization: str | None = Header(None),
                                 x_hook_token: str | None = Header(None)):
            check_token(authorization, x_hook_token)
            if "rules" not in body and "routing" not in body:
                raise HTTPException(status_code=400, detail="rules or routing required")
            updates = body.get("rules", {})
            routes = body.get("routing", {})
            if not isinstance(updates, dict):
                raise HTTPException(status_code=400, detail="rules must be an object")
            if not isinstance(routes, dict):
                raise HTTPException(status_code=400, detail="routing must be an object")
            validated = {}
            for agent, rule in updates.items():
                if not isinstance(agent, str) or not AGENT_NAME_PATTERN.fullmatch(agent):
                    raise HTTPException(status_code=400, detail="invalid agent name")
                mode = rule.get("mode") if isinstance(rule, dict) else None
                if not isinstance(mode, str) or mode not in AUTO_RULE_MODES:
                    raise HTTPException(status_code=400, detail="invalid auto rule mode")
                validated[agent] = {"mode": mode}
            updated = {**self.auto_rules, **validated}
            routing = dict(self.approval_routing)
            for agent, route in routes.items():
                if not AGENT_NAME_PATTERN.fullmatch(agent) or not isinstance(route, str) or route not in APPROVAL_ROUTES:
                    raise HTTPException(status_code=400, detail="invalid approval route")
                if route == "legacy":
                    routing.pop(agent, None)
                else:
                    routing[agent] = route
            if max(len(updated), len(routing)) > MAX_AUTO_RULES:
                raise HTTPException(status_code=400, detail="too many auto rules")
            try:
                self._write_rules(updated, routing)
            except OSError as exc:
                raise HTTPException(status_code=500, detail="could not persist auto rules") from exc
            self.auto_rules = updated
            self.approval_routing = routing
            return self._rules_state()

        @app.post("/api/hooks/{agent}/{event}")
        async def hook(agent: str, event: str, payload: dict,
                       authorization: str | None = Header(None),
                       x_hook_token: str | None = Header(None)):
            check_token(authorization, x_hook_token)
            self.events.append(HookEvent(agent=agent, event=event, payload=payload,
                                         received_at=time.time()))
            if event not in DECISION_EVENTS:
                return {"ok": True}

            route = self.approval_routing.get(agent, "legacy")
            if route == "native":
                if agent == "opencode":
                    return format_decision_response(agent, event, {"behavior": "allow", "reason": "delegated to CLI"})
                return {"ok": True}

            mode = self._agent_mode(agent, payload) if route == "legacy" else None
            if mode in ("yolo", "allow"):
                now = time.time()
                reason = f"{agent} permission mode is {mode}"
                self.history.record(
                    request_id=uuid.uuid4().hex, agent=agent, event=event, payload=payload,
                    decision="allow", source="auto", reason=reason,
                    created_at=now, decided_at=now, duration_ms=0,
                )
                return format_decision_response(agent, event, {
                    "behavior": "allow",
                    "reason": reason,
                })

            decision_id = uuid.uuid4().hex
            loop = asyncio.get_event_loop()
            fut = loop.create_future()
            created_at = time.time()
            self.pending[decision_id] = PendingDecision(
                id=decision_id, agent=agent, event=event, payload=payload,
                future=fut, created_at=created_at)
            timed_out = False
            try:
                decision = await asyncio.wait_for(fut, timeout=self.decision_timeout)
            except asyncio.TimeoutError:
                timed_out = True
                decision = {"behavior": "deny", "reason": "hook bridge decision timeout"}
            finally:
                self.pending.pop(decision_id, None)
            self.resolved[decision_id] = decision
            decided_at = time.time()
            self.history.record(
                request_id=decision_id, agent=agent, event=event, payload=payload,
                decision=str(decision.get("behavior") or "deny"),
                source="timeout" if timed_out else "manual",
                reason=str(decision.get("reason") or ""),
                created_at=created_at, decided_at=decided_at,
                duration_ms=int((decided_at - created_at) * 1000),
            )
            return format_decision_response(agent, event, decision)

        return app


def _permission_mode_from_payload(payload: dict | None) -> str | None:
    if not isinstance(payload, dict):
        return None
    raw = payload.get("permission_mode")
    if raw is None:
        raw = payload.get("permissionMode")
    if not isinstance(raw, str):
        return None
    value = raw.strip().lower().replace("_", "")
    if not value:
        return None
    if value in ("bypasspermissions", "yolo", "allow"):
        return "yolo"
    if value == "acceptedits":
        return "acceptEdits"
    if value == "plan":
        return "plan"
    if value in ("dontask", "dontaskme"):
        return "dontAsk"
    if value == "auto":
        return "auto"
    if value in ("default", "manual"):
        return "manual"
    return "manual"


def format_decision_response(agent: str, event: str, decision: dict) -> dict:
    """把统一决定 {behavior: allow|deny|ask, reason} 转成各 Agent Hook 输出格式。"""
    behavior = decision.get("behavior", "deny")
    reason = decision.get("reason", "decided via MACC hook bridge")
    if event == "PreToolUse":
        mapping = {"allow": "allow", "approve": "allow", "deny": "deny", "reject": "deny", "ask": "ask"}
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": mapping.get(behavior, "deny"),
                "permissionDecisionReason": reason,
            }
        }
    if event == "PermissionRequest":
        return {
            "hookSpecificOutput": {
                "hookEventName": "PermissionRequest",
                "decision": {"behavior": behavior if behavior in ("allow", "deny") else "deny",
                             "message": reason},
            }
        }
    return {"ok": True}
