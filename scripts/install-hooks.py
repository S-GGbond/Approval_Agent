#!/usr/bin/env python3
"""Hook 安装/卸载工具（规划书 §16.11/§16.12：备份原文件，卸载只移除本项目创建的配置）。"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

MARKER = "macc-hook-forward"

CLAUDE_EVENTS = [
    "SessionStart", "SessionEnd", "UserPromptSubmit", "PreToolUse", "PostToolUse",
    "PostToolUseFailure", "PermissionRequest", "Notification", "Stop",
    "SubagentStart", "SubagentStop", "PreCompact", "PostCompact",
]

CODEBUDDY_EVENTS = CLAUDE_EVENTS + ["TaskCreated", "TaskCompleted"]
GROK_EVENTS = [
    "SessionStart", "SessionEnd", "UserPromptSubmit", "PreToolUse", "PostToolUse",
    "PostToolUseFailure", "Notification", "Stop", "SubagentStart", "SubagentStop",
    "PreCompact", "PostCompact",
]
AGENT_EVENTS = {"claude": CLAUDE_EVENTS, "codebuddy": CODEBUDDY_EVENTS, "grok": GROK_EVENTS}


def hook_entry(bridge: str, token: str, agent: str, event: str) -> dict:
    script = Path(__file__).resolve().parent / f"{MARKER}.py"
    cmd = (f'"{sys.executable}" "{script}" '
           f"--agent {agent} --event {event}")
    matcher = {} if event not in ("PreToolUse", "PostToolUse", "PostToolUseFailure",
                                  "PermissionRequest") else {"matcher": ""}
    return {**matcher, "hooks": [{"type": "command", "command": cmd, "timeout": 580}]}


def install(settings_path: Path, bridge: str, token: str, agent: str, events: list[str]) -> None:
    settings = {}
    if settings_path.exists():
        backup = settings_path.with_suffix(settings_path.suffix + ".macc.bak")
        shutil.copy2(settings_path, backup)
        settings = json.loads(settings_path.read_text())
        print(f"[backup] {backup}")

    hooks = settings.setdefault("hooks", {})
    for event in events:
        entries = hooks.setdefault(event, [])
        entries[:] = [e for e in entries if MARKER not in json.dumps(e)]
        entry = hook_entry(bridge, token, agent, event)

        entries.append(entry)

    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(json.dumps(settings, indent=2))
    print(f"[installed] {agent} hooks -> {settings_path}")


def uninstall(settings_path: Path) -> None:
    if not settings_path.exists():
        return
    settings = json.loads(settings_path.read_text())
    hooks = settings.get("hooks", {})
    for event in list(hooks):
        entries = [e for e in hooks[event] if MARKER not in json.dumps(e)]
        if entries:
            hooks[event] = entries
        else:
            del hooks[event]
    settings_path.write_text(json.dumps(settings, indent=2))
    print(f"[uninstalled] {settings_path}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["install", "uninstall"])
    ap.add_argument("--agent", required=True, choices=AGENT_EVENTS)
    ap.add_argument("--bridge", help="bridge base url, e.g. http://127.0.0.1:8700")
    ap.add_argument("--token", help="hook token")
    ap.add_argument("--settings", type=Path, help="Hook JSON 路径（默认各 Agent 全局配置）")
    args = ap.parse_args()

    defaults = {
        "claude": Path.home() / ".claude" / "settings.json",
        "codebuddy": Path.home() / ".codebuddy" / "settings.json",
        "grok": Path(os.environ.get("GROK_HOME") or Path.home() / ".grok").expanduser()
        / "hooks" / "macc.json",
    }
    settings_path = args.settings or defaults[args.agent]

    if args.action == "uninstall":
        uninstall(settings_path)
        return 0

    install(settings_path, args.bridge, args.token, args.agent, AGENT_EVENTS[args.agent])
    return 0


if __name__ == "__main__":
    sys.exit(main())
