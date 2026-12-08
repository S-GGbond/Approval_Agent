"""各 AI CLI 的原生权限模式管理。

不是"抓取到审批请求后由 MACC 自动放行"，而是直接改写该 CLI 自身的权限配置，
让它在源头就处于 desired 的权限档位（例如 Codex 的 yolo / Claude 的 bypassPermissions）。

所有写入都做一次性备份（*.macc.bak），只改动权限相关键，不动其它配置。
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from ..platforms import agent_config_path

BACKUP_SUFFIX = ".macc.bak"


def _paths() -> dict[str, Path]:
    result = {}
    for agent in ("codex", "claude", "codebuddy", "opencode"):
        path = agent_config_path(agent)
        if path is not None:
            result[agent] = path
    return result


AGENTS: dict[str, dict[str, Any]] = {
    "codex": {
        "label": "Codex",
        "supported": True,
        "channel": "config.toml",
        "options": [
            {"id": "manual", "label": "逐条审批",
             "desc": "approval_policy=on-request，workspace-write 沙箱，每次命令先询问"},
            {"id": "read_only", "label": "只读",
             "desc": "approval_policy=on-request，read-only 沙箱，禁止写盘"},
            {"id": "yolo", "label": "YOLO 全放行",
             "desc": "approval_policy=never，danger-full-access，不再询问"},
        ],
        "config": {
            "manual": {"approval_policy": "on-request", "sandbox_mode": "workspace-write"},
            "read_only": {"approval_policy": "on-request", "sandbox_mode": "read-only"},
            "yolo": {"approval_policy": "never", "sandbox_mode": "danger-full-access"},
        },
    },
    "claude": {
        "label": "Claude Code",
        "supported": True,
        "channel": "settings.json",
        "options": [
            {"id": "manual", "label": "逐条审批", "desc": "permissions.defaultMode=default"},
            {"id": "acceptEdits", "label": "自动批准编辑", "desc": "编辑类自动，命令仍询问"},
            {"id": "plan", "label": "计划模式", "desc": "只读规划，不执行"},
            {"id": "yolo", "label": "YOLO 全放行", "desc": "permissions.defaultMode=bypassPermissions"},
        ],
        "config": {
            "manual": "default",
            "acceptEdits": "acceptEdits",
            "plan": "plan",
            "yolo": "bypassPermissions",
        },
    },
    "codebuddy": {
        "label": "CodeBuddy",
        "supported": True,
        "channel": "settings.json",
        "options": [
            {"id": "manual", "label": "逐条审批", "desc": "permissions.defaultMode=default"},
            {"id": "acceptEdits", "label": "自动批准编辑", "desc": "编辑类自动，命令仍询问"},
            {"id": "plan", "label": "计划模式", "desc": "只读规划，不执行"},
            {"id": "dontAsk", "label": "不询问", "desc": "默认不弹出询问（较宽松）"},
            {"id": "yolo", "label": "YOLO 全放行", "desc": "permissions.defaultMode=bypassPermissions"},
        ],
        "config": {
            "manual": "default",
            "acceptEdits": "acceptEdits",
            "plan": "plan",
            "dontAsk": "dontAsk",
            "yolo": "bypassPermissions",
        },
    },
    "opencode": {
        "label": "OpenCode",
        "supported": True,
        "channel": "opencode.json",
        "options": [
            {"id": "ask", "label": "逐条询问", "desc": "edit/bash/webfetch 均询问"},
            {"id": "allow", "label": "全部放行", "desc": "edit/bash/webfetch 均放行"},
        ],
        "config": {
            "ask": {"edit": "ask", "bash": "ask", "webfetch": "ask"},
            "allow": {"edit": "allow", "bash": "allow", "webfetch": "allow"},
        },
    },
}


def _backup_once(path: Path) -> None:
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    if path.exists() and not backup.exists():
        shutil.copy2(path, backup)


def _atomic_write(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as tmp:
            tmp_path = Path(tmp.name)
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _top_level_toml_get(text: str, key: str) -> str | None:
    """读取 TOML 顶层 key（第一个 [section] 之前）的值。"""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            break
        if stripped.startswith(key) and "=" in stripped:
            value = stripped.split("=", 1)[1].strip()
            return value.strip().strip('"').strip("'")
    return None


def _top_level_toml_set(text: str, updates: dict[str, str]) -> str:
    lines = text.splitlines()
    section_at = len(lines)
    for index, line in enumerate(lines):
        if line.strip().startswith("["):
            section_at = index
            break
    pending = dict(updates)
    for index in range(section_at):
        stripped = lines[index].strip()
        for key in list(pending):
            if stripped.startswith(key) and "=" in stripped and not stripped.startswith("#"):
                lines[index] = f'{key} = "{pending.pop(key)}"'
    if pending:
        insert_at = section_at
        block = [f'{key} = "{value}"' for key, value in pending.items()]
        if insert_at > 0 and lines[insert_at - 1].strip():
            block = [""] + block
        lines[insert_at:insert_at] = block
    return "\n".join(lines) + ("\n" if not text.endswith("\n") else "")


def _match_codex_mode(approval: str | None, sandbox: str | None) -> str | None:
    if approval == "never" and sandbox == "danger-full-access":
        return "yolo"
    if sandbox == "read-only":
        return "read_only"
    if approval or sandbox:
        return "manual"
    return None


def _codex_profiles(text: str) -> list[dict[str, str]]:
    sections: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    in_profile = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_profile = stripped[1:-1].startswith("profiles.")
            current = {} if in_profile else None
            if current is not None:
                sections.append(current)
            continue
        if in_profile and current is not None and "=" in stripped and not stripped.startswith("#"):
            key, value = stripped.split("=", 1)
            current[key.strip()] = value.strip().strip('"').strip("'")
    return sections


def _detect_codex(text: str) -> str | None:
    top = _match_codex_mode(
        _top_level_toml_get(text, "approval_policy"),
        _top_level_toml_get(text, "sandbox_mode"),
    )
    if top:
        return top
    for profile in _codex_profiles(text):
        matched = _match_codex_mode(profile.get("approval_policy"), profile.get("sandbox_mode"))
        if matched:
            return matched
    return None


def _detect_json_mode(path: Path, agent: str) -> str | None:
    data = _read_json(path)
    permissions = data.get("permissions")
    mode = permissions.get("defaultMode") if isinstance(permissions, dict) else None
    if not isinstance(mode, str):
        return None
    config = AGENTS[agent]["config"]
    for option, value in config.items():
        if value == mode:
            return option
    return "manual"


def _detect_opencode(path: Path) -> str | None:
    data = _read_json(path)
    permission = data.get("permission")
    if not isinstance(permission, dict):
        return None
    values = [permission.get("edit"), permission.get("bash"), permission.get("webfetch")]
    flattened = []
    for value in values:
        if isinstance(value, dict):
            flattened.extend(value.values())
        else:
            flattened.append(value)
    if flattened and all(value == "allow" for value in flattened):
        return "allow"
    return "ask"


def current_profile(agent: str) -> str | None:
    path = _paths().get(agent)
    if path is None:
        return None
    if agent == "codex":
        try:
            return _detect_codex(path.read_text(encoding="utf-8"))
        except OSError:
            return None
    if agent == "opencode":
        return _detect_opencode(path)
    if agent in ("claude", "codebuddy"):
        return _detect_json_mode(path, agent)
    return None


def apply_profile(agent: str, profile: str) -> None:
    spec = AGENTS.get(agent)
    if not spec or not spec["supported"]:
        raise ValueError(f"unsupported agent: {agent}")
    config = spec["config"]
    if profile not in config:
        raise ValueError(f"unsupported profile for {agent}: {profile}")
    path = _paths()[agent]
    _backup_once(path)
    if agent == "codex":
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        updated = _top_level_toml_set(text, config[profile])
        _atomic_write(path, updated)
        return
    if agent == "opencode":
        data = _read_json(path)
        data["permission"] = config[profile]
        _atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        return
    data = _read_json(path)
    permissions = data.get("permissions")
    if not isinstance(permissions, dict):
        permissions = {}
    permissions["defaultMode"] = config[profile]
    data["permissions"] = permissions
    _atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def describe() -> dict:
    agents = []
    paths = _paths()
    for agent, spec in AGENTS.items():
        path = paths.get(agent)
        agents.append({
            "id": agent,
            "label": spec["label"],
            "supported": spec["supported"],
            "channel": spec["channel"],
            "config_path": str(path) if path is not None else "",
            "options": spec["options"],
            "current": current_profile(agent) if spec["supported"] else None,
        })
    return {"agents": agents}