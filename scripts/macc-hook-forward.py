#!/usr/bin/env python3
"""通用 Hook 转发器：被各 Agent 的 command hook 调用。

用法：hook-forward.py --agent claude --event PreToolUse
bridge 地址与令牌默认读取 ~/.config/macc/bridge.json（MACC 启动时写入）；
也可用 --bridge / --token 显式覆盖。
从 stdin 读事件 JSON，POST 到 bridge，把 bridge 返回原样写到 stdout。
非审批事件 bridge 返回 {"ok": true}，此时不输出任何内容（exit 0）。
"""
import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

BRIDGE_INFO = Path.home() / ".config" / "macc" / "bridge.json"


def load_bridge() -> tuple[str, str]:
    try:
        data = json.loads(BRIDGE_INFO.read_text(encoding="utf-8"))
        return str(data.get("base", "")), str(data.get("token", ""))
    except (OSError, ValueError):
        return "", ""



def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bridge")
    ap.add_argument("--token")
    ap.add_argument("--agent", required=True)
    ap.add_argument("--event", required=True)
    args = ap.parse_args()
    file_bridge, file_token = load_bridge()
    # bridge.json 由 MACC 每次启动写入，令牌变更时也能自动跟随；
    # 显式 --bridge/--token 仅作为文件缺失时的回退。
    bridge = file_bridge or args.bridge or os.environ.get("MACC_BRIDGE")
    token = file_token or args.token or os.environ.get("MACC_TOKEN")
    if not bridge or not token:
        return 0

    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        payload = {"_unparsed": raw[:2000]}

    req = urllib.request.Request(
        f"{bridge}/api/hooks/{args.agent}/{args.event}",
        data=json.dumps(payload).encode(),
        headers={"content-type": "application/json", "x-hook-token": token},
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