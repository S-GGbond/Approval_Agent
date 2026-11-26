"""Codex App Server stdio JSON-RPC 客户端（M0 验证版，后续 Adapter 复用）。

协议：行分隔 JSON（JSONL）。客户端请求带 id；服务端请求（如审批）也带 id，
必须以原 id 回复结果；通知无 id。
"""
from __future__ import annotations

import asyncio
import json
import itertools
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable


@dataclass
class PendingApproval:
    request_id: Any
    method: str
    params: dict


@dataclass
class AppServerClient:
    process: asyncio.subprocess.Process
    _ids: itertools.count = field(default_factory=lambda: itertools.count(1))
    _pending: dict = field(default_factory=dict)
    events: list[dict] = field(default_factory=list)
    approvals: list[PendingApproval] = field(default_factory=list)
    on_approval: Callable[[PendingApproval], Awaitable[dict]] | None = None
    _reader_task: asyncio.Task | None = None

    @classmethod
    async def spawn(cls, argv: list[str] | None = None, cwd: str | None = None) -> "AppServerClient":
        argv = argv or ["codex", "app-server"]
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd,
        )
        client = cls(process=proc)
        client._reader_task = asyncio.create_task(client._read_loop())
        await client.request("initialize", {
            "clientInfo": {"name": "macc-m0-probe", "version": "0.1.0"},
            "capabilities": {"experimentalApi": False},
        })
        client.notify("initialized", {})
        return client

    async def request(self, method: str, params: dict) -> Any:
        req_id = next(self._ids)
        fut = asyncio.get_event_loop().create_future()
        self._pending[req_id] = fut
        self._send({"id": req_id, "method": method, "params": params})
        return await fut

    def notify(self, method: str, params: dict) -> None:
        self._send({"method": method, "params": params})

    def respond(self, request_id: Any, result: dict) -> None:
        self._send({"id": request_id, "result": result})

    def _send(self, msg: dict) -> None:
        self.process.stdin.write(json.dumps(msg).encode() + b"\n")

    async def _read_loop(self) -> None:
        while True:
            line = await self.process.stdout.readline()
            if not line:
                break
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                self.events.append({"type": "unparsed", "raw": line.decode(errors="replace")[:500]})
                continue
            if "method" in msg and "id" in msg:
                await self._handle_server_request(msg)
            elif "id" in msg:
                fut = self._pending.pop(msg["id"], None)
                if fut and not fut.done():
                    if "error" in msg:
                        fut.set_exception(RuntimeError(msg["error"]))
                    else:
                        fut.set_result(msg.get("result"))
            else:
                self.events.append(msg)

    async def _handle_server_request(self, msg: dict) -> None:
        approval = PendingApproval(request_id=msg["id"], method=msg["method"], params=msg.get("params", {}))
        self.approvals.append(approval)
        if self.on_approval:
            result = await self.on_approval(approval)
        else:
            result = {"decision": "decline"}
        self.respond(msg["id"], result)

    async def close(self) -> None:
        if self._reader_task:
            self._reader_task.cancel()
        self.process.terminate()
        try:
            await asyncio.wait_for(self.process.wait(), timeout=5)
        except asyncio.TimeoutError:
            self.process.kill()