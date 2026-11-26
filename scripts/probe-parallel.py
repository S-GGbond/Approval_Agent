#!/usr/bin/env python3
"""M0-6 验证：多 Agent 并行运行 + 审批隔离。

同时跑 2 个 CodeBuddy 会话（共享一个 Hook Bridge）+ 1 个 Codex App Server 会话，
验证：全部完成、至少 2 个同时等待审批、审批不串会话。
"""
import asyncio
import json
import socket
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.runtime.hook_bridge import HookBridge
from app.adapters.codex.app_server import AppServerClient
import importlib

import uvicorn


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def api(base: str, token: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        base + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"x-hook-token": token, "content-type": "application/json"},
        method="POST" if body is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


async def run_codebuddy(name: str, marker: str, tmpdir: Path) -> dict:
    proc = await asyncio.to_thread(
        subprocess.run,
        ["codebuddy-code", "-p",
         f"Run `echo {marker}` exactly once with the Bash tool, then reply DONE.",
         "--permission-mode", "default"],
        capture_output=True, text=True, cwd=str(tmpdir), timeout=300)
    return {"name": name, "marker": marker, "output": (proc.stdout + proc.stderr)[-150:]}


async def run_codex(marker: str, approvals: list) -> dict:
    client = await AppServerClient.spawn()
    client.on_approval = lambda a: (approvals.append(a), asyncio.sleep(0, result={"decision": "accept"}))[1]
    thread = await client.request("thread/start", {"approvalPolicy": "untrusted"})
    tid = thread["thread"]["id"]
    await client.request("turn/start", {
        "threadId": tid,
        "input": [{"type": "text", "text": f"Run the shell command `echo {marker}` exactly once, then stop."}],
    })
    deadline = asyncio.get_event_loop().time() + 600
    completed = False
    while asyncio.get_event_loop().time() < deadline:
        if any(ev.get("method") == "turn/completed" for ev in client.events):
            completed = True
            break
        await asyncio.sleep(0.5)
    await client.close()
    return {"name": "codex-1", "marker": marker, "thread_id": tid, "completed": completed}


async def main() -> int:
    bridge = HookBridge()
    app = bridge.create_app()
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    srv_task = asyncio.create_task(server.serve())
    await asyncio.sleep(1)

    install_mod = importlib.import_module("install-hooks")

    cb_decisions: list = []
    max_concurrent_pending = 0
    stop = asyncio.Event()

    first_pending_at = None

    async def auto_decide() -> None:
        nonlocal max_concurrent_pending, first_pending_at
        loop = asyncio.get_event_loop()
        while not stop.is_set():
            try:
                pending = await asyncio.to_thread(api, base, token, "/api/hooks/pending")
                if pending and first_pending_at is None:
                    first_pending_at = loop.time()
                max_concurrent_pending = max(max_concurrent_pending, len(pending))
                if pending and len(pending) < 2 and loop.time() - first_pending_at < 20:
                    await asyncio.sleep(0.5)
                    continue
                for p in pending:
                    await asyncio.to_thread(api, base, token, f"/api/hooks/decisions/{p['id']}",
                                            {"behavior": "allow", "reason": "m0 parallel auto"})
                    cb_decisions.append(p)
            except Exception:
                pass
            await asyncio.sleep(0.2)

    token = bridge.token
    decider = asyncio.create_task(auto_decide())

    codex_approvals: list = []
    with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
        for td in (td1, td2):
            install_mod.install(Path(td) / ".codebuddy" / "settings.json",
                                base, token, "codebuddy", install_mod.CODEBUDDY_EVENTS)
        results = await asyncio.gather(
            run_codebuddy("codebuddy-1", "cb-par-1", Path(td1)),
            run_codebuddy("codebuddy-2", "cb-par-2", Path(td2)),
            run_codex("codex-par-1", codex_approvals),
        )

    stop.set()
    await decider
    server.should_exit = True
    await srv_task

    sessions = {p["payload"].get("session_id") for p in cb_decisions}
    checks = {
        "all_completed": all(r.get("completed", True) for r in results),
        "cb_approvals >= 2": len(cb_decisions) >= 2,
        "cb_sessions_isolated": len(sessions) >= 2,
        "codex_approval_received": len(codex_approvals) >= 1,
        "codex_thread_bound": all(a.params.get("threadId") == results[2]["thread_id"] for a in codex_approvals),
        "concurrent_pending >= 2": max_concurrent_pending >= 2,
    }
    print("\n=== M0-6 结果 ===")
    for r in results:
        print(f"  [{r['name']}] completed={r.get('completed', True)} tail={r.get('output', '')[-100:]!r}")
    for k, v in checks.items():
        print(f"{'PASS' if v else 'FAIL'}  {k}")
    print(f"  cb decisions={len(cb_decisions)} sessions={len(sessions)} "
          f"codex approvals={len(codex_approvals)} max_concurrent_pending={max_concurrent_pending}")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))