#!/usr/bin/env python3
"""M0-2 验证：Codex App Server JSONL 双向通信 + 命令审批闭环。

流程：spawn app-server -> initialize -> thread/start -> turn/start(要求执行命令)
-> 等待 item/commandExecution/requestApproval -> 回复 accept -> 等待 turn/completed。
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from app.adapters.codex.app_server import AppServerClient, PendingApproval


async def main() -> int:
    checks = {
        "spawn_and_initialize": False,
        "thread_start": False,
        "turn_start": False,
        "approval_requested": False,
        "approval_accepted_and_resumed": False,
        "turn_completed": False,
    }

    client = await AppServerClient.spawn()
    checks["spawn_and_initialize"] = True
    print("[ok] app-server 启动并完成 initialize")

    async def auto_approve(approval: PendingApproval) -> dict:
        print(f"[approval] method={approval.method}")
        print(f"[approval] params={json.dumps(approval.params, ensure_ascii=False)[:400]}")
        return {"decision": "accept"}

    client.on_approval = auto_approve

    thread = await client.request("thread/start", {"approvalPolicy": "untrusted"})
    thread_id = thread["thread"]["id"]
    checks["thread_start"] = True
    print(f"[ok] thread started: {thread_id}")

    await client.request("turn/start", {
        "threadId": thread_id,
        "input": [{
            "type": "text",
            "text": "Run the shell command `echo m0-codex-approval-test` exactly once, then stop. Do not modify any files.",
        }],
    })
    checks["turn_start"] = True
    print("[ok] turn started")

    deadline = asyncio.get_event_loop().time() + 420
    seen = set()
    while asyncio.get_event_loop().time() < deadline:
        if client.approvals:
            checks["approval_requested"] = True
            checks["approval_accepted_and_resumed"] = True
        for ev in client.events:
            m = ev.get("method", "")
            if "error" in m.lower() or m in ("warning",):
                print(f"[warn] {json.dumps(ev.get('params', {}), ensure_ascii=False)[:300]}")
            elif m not in seen and m.startswith(("turn/", "item/", "thread/status")):
                seen.add(m)
                print(f"[event] {m}")
            if m == "turn/completed":
                checks["turn_completed"] = True
        if int(deadline - asyncio.get_event_loop().time()) % 30 == 0:
            print(f"[wait] events={len(client.events)} approvals={len(client.approvals)}")
        if checks["turn_completed"] and checks["approval_requested"]:
            break
        await asyncio.sleep(0.2)

    await client.close()

    print("\n=== M0-2 结果 ===")
    for k, v in checks.items():
        print(f"{'PASS' if v else 'FAIL'}  {k}")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))