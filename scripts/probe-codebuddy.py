#!/usr/bin/env python3
"""M0-5 验证：Claude Code Hooks 事件捕获 + 审批批准/拒绝闭环。

在临时目录安装项目级 .codebuddy/settings.json hooks，启动 Hook Bridge，
用 `claude -p` 非交互模式触发 Bash 工具审批，分别验证批准与拒绝路径。
"""
import asyncio
import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.runtime.hook_bridge import HookBridge
import importlib

import uvicorn

MARKER = "m0-codebuddy-hook-test"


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


def run_claude(prompt: str, cwd: str, timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["codebuddy-code", "-p", prompt, "--permission-mode", "default"],
        capture_output=True, text=True, cwd=cwd, timeout=timeout,
    )


async def auto_decide(base: str, token: str, behavior: str, stop: asyncio.Event,
                      decided: list, delay: float = 0.0) -> None:
    while not stop.is_set():
        try:
            pending = await asyncio.to_thread(api, base, token, "/api/hooks/pending")
            if pending:
                print(f"[debug] pending={len(pending)}", flush=True)
            for p in pending:
                if delay:
                    await asyncio.sleep(delay)
                await asyncio.to_thread(api, base, token, f"/api/hooks/decisions/{p['id']}",
                                        {"behavior": behavior, "reason": f"m0 auto {behavior}"})
                decided.append(p)
                print(f"[debug] decided {p['event']} -> {behavior}", flush=True)
        except Exception as e:
            print(f"[debug] auto_decide error: {e}", flush=True)
        await asyncio.sleep(0.3)


async def one_round(name: str, behavior: str, tmpdir: Path, base: str, token: str,
                    install_hooks) -> dict:
    result = {"name": name, "behavior": behavior}
    stop = asyncio.Event()
    decided: list = []
    task = asyncio.create_task(auto_decide(base, token, behavior, stop, decided))
    before = len(await asyncio.to_thread(api, base, token, "/api/hooks/events"))
    try:
        proc = await asyncio.to_thread(
            run_claude, f"Run the shell command `echo {MARKER}` exactly once using the Bash tool, then reply DONE.", str(tmpdir))
    finally:
        stop.set()
        await task
    events = (await asyncio.to_thread(api, base, token, "/api/hooks/events"))[before:]
    kinds = [e["event"] for e in events]
    result["events"] = kinds
    result["decisions"] = len(decided)
    result["claude_output_tail"] = (proc.stdout or proc.stderr)[-200:]
    result["pretool_fired"] = "PreToolUse" in kinds
    post_outputs = json.dumps([e["payload"] for e in events if e["event"] == "PostToolUse"])
    result["command_executed"] = MARKER in post_outputs
    result["ok"] = result["pretool_fired"] and result["decisions"] > 0 and (
        result["command_executed"] if behavior == "allow" else not result["command_executed"]
    )
    return result


async def main() -> int:
    bridge = HookBridge()
    app = bridge.create_app()
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    task = asyncio.create_task(server.serve())
    await asyncio.sleep(1)

    install_mod = importlib.import_module("install-hooks")

    results = []
    with tempfile.TemporaryDirectory() as td:
        tmpdir = Path(td)
        settings = tmpdir / ".codebuddy" / "settings.json"
        install_mod.install(settings, base, bridge.token, "codebuddy", install_mod.CODEBUDDY_EVENTS)
        for name, behavior in [("approve-path", "allow"), ("deny-path", "deny")]:
            results.append(await one_round(name, behavior, tmpdir, base, bridge.token, install_mod))

    server.should_exit = True
    await task

    print("\n=== M0-5 结果 ===")
    ok = True
    for r in results:
        ok &= r["ok"]
        print(f"{'PASS' if r['ok'] else 'FAIL'}  {r['name']}: events={sorted(set(r['events']))} "
              f"decisions={r['decisions']} cmd_executed={r['command_executed']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))