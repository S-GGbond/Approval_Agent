#!/usr/bin/env python3
"""通用 Hook 转发器：被各 Agent 的 command hook 调用。

用法：hook-forward.py --bridge http://127.0.0.1:PORT --token TOKEN --agent claude --event PreToolUse
从 stdin 读事件 JSON，POST 到 bridge，把 bridge 返回原样写到 stdout。
非审批事件 bridge 返回 {"ok": true}，此时不输出任何内容（exit 0）。
"""
import argparse
import json
import sys
import urllib.request


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bridge", required=True)
    ap.add_argument("--token", required=True)
    ap.add_argument("--agent", required=True)
    ap.add_argument("--event", required=True)
    args = ap.parse_args()

    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        payload = {"_unparsed": raw[:2000]}

    req = urllib.request.Request(
        f"{args.bridge}/api/hooks/{args.agent}/{args.event}",
        data=json.dumps(payload).encode(),
        headers={"content-type": "application/json", "x-hook-token": args.token},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=580) as resp:
            body = json.loads(resp.read())
    except Exception as e:
        # bridge 不可达时不输出任何决定，让 CLI 回退到自己的终端审批流程，
        # 避免服务关闭期间把所有工具调用误拒
        return 0

    if body != {"ok": True}:
        print(json.dumps(body))
    return 0


if __name__ == "__main__":
    sys.exit(main())