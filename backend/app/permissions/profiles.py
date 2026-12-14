"""各 AI CLI 的原生权限模式管理。

不是"抓取到审批请求后由 MACC 自动放行"，而是直接改写该 CLI 自身的权限配置，
让它在源头就处于 desired 的权限档位（例如 Codex 的 yolo / Claude 的 bypassPermissions）。

所有写入都做一次性备份（*.macc.bak），只改动权限相关键，不动其它配置。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import tomllib
from pathlib import Path
from typing import Any

from ..platforms import agent_config_path

BACKUP_SUFFIX = ".macc.bak"


def _paths() -> dict[str, Path]:
    result = {}
    for agent in AGENTS:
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
            "auto": "auto",
            "dontAsk": "dontAsk",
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
            "auto": "auto",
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
    "grok": {
        "label": "Grok",
        "supported": True,
        "channel": "config.toml",
        "options": [],
        "config": {},
    },
}


def _option(value: str, label: str, desc: str, danger: bool = False) -> dict:
    return {"id": value, "label": label, "desc": desc, "danger": danger}


def _control(key: str, label: str, group: str, options: list[dict], hint: str = "") -> dict:
    return {"id": key, "label": label, "group": group, "options": options, "hint": hint}


PERMISSION_MODES = [
    _option("default", "Default", "按 CLI 的默认权限规则处理工具。"),
    _option("auto", "Auto", "由 CLI 自动审查工具请求。"),
    _option("acceptEdits", "Accept Edits", "自动接受受支持的文件编辑，其他工具仍按权限规则处理。"),
    _option("plan", "Plan", "进入规划模式。"),
    _option("dontAsk", "Don't Ask", "不弹出权限确认，按 CLI 的规则处理未预先允许的工具。"),
    _option("bypassPermissions", "Bypass Permissions", "跳过 CLI 的常规权限提示。", True),
]
NATIVE_CONTROLS = {
    "codex": [
        _control("sandbox_mode", "沙箱", "work", [
            _option("read-only", "Read-only", "以只读沙箱运行命令。"),
            _option("workspace-write", "Workspace Write", "允许在工作区和可写目录中写入。"),
            _option("danger-full-access", "Full Access", "命令不受文件系统沙箱限制。", True),
        ], "Codex 的 Plan 模式在会话内切换。"),
        _control("approval_policy", "原生审批策略", "approval", [
            _option("on-request", "On Request", "由 Codex 决定何时请求批准。"),
            _option("never", "Never", "Codex 不发起原生审批。", True),
        ]),
    ],
    "claude": [_control("defaultMode", "会话默认模式", "work", PERMISSION_MODES,
                        "Claude Code 也使用此模式决定原生权限提示。")],
    "codebuddy": [_control("defaultMode", "会话默认模式", "work", PERMISSION_MODES,
                           "CodeBuddy 也使用此模式决定原生权限提示，高风险操作仍受其规则约束。")],
    "opencode": [
        _control("default_agent", "默认 Agent", "work", [
            _option("build", "Build", "以构建 Agent 启动。"),
            _option("plan", "Plan", "以规划 Agent 启动。"),
        ]),
        _control("permission", "原生审批策略", "approval", [
            _option("ask", "Ask", "edit、bash、webfetch 默认询问。"),
            _option("allow", "Allow", "edit、bash、webfetch 默认允许。", True),
        ], "保留其他工具和已定义的细分规则。"),
    ],
    "grok": [_control("permission_mode", "默认交互模式", "work", [
        _option("ask", "Ask", "按 Grok 的原生规则询问。"),
        _option("auto", "Auto", "使用 Grok 的自动审查。"),
        _option("always-approve", "Always Approve", "跳过常规交互确认，仍执行原生限制和 hook。", True),
    ], "Grok 的 Plan 模式在会话内切换。")],
}
OPEN_CODE_JSONC_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|//[^\r\n]*|/\*[\s\S]*?\*/|,')
OPEN_CODE_TOOLS = ("edit", "bash", "webfetch")


def _json_text(text: str, jsonc: bool) -> str:
    if not jsonc:
        return text

    def replace(token: re.Match) -> str:
        value = token[0]
        if value.startswith("/"):
            return re.sub(r"[^\r\n]", " ", value)
        return value

    cleaned = OPEN_CODE_JSONC_TOKEN.sub(replace, text)
    return OPEN_CODE_JSONC_TOKEN.sub(
        lambda token: " " if token[0] == "," and cleaned[token.end():].lstrip()[:1] in ("}", "]") else token[0],
        cleaned,
    )


def _read_native(path: Path) -> tuple[str, dict]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return "", {}
    if path.suffix == ".toml":
        return text, tomllib.loads(text)
    data = json.loads(_json_text(text, path.suffix == ".jsonc"))
    if not isinstance(data, dict):
        raise ValueError("CLI config must contain an object")
    return text, data


def _set_opencode_key(text: str, data: dict, setting: str, value: str | dict, jsonc: bool) -> str:
    if not text:
        return json.dumps({setting: value}, indent=2) + "\n"
    clean = _json_text(text, jsonc)
    decoder = json.JSONDecoder()
    position = len(clean) - len(clean.lstrip()) + 1
    while clean[position:].lstrip()[0] != "}":
        position += len(clean[position:]) - len(clean[position:].lstrip())
        key, key_end = decoder.raw_decode(clean, position)
        position = clean.index(":", key_end) + 1
        position += len(clean[position:]) - len(clean[position:].lstrip())
        _, end = decoder.raw_decode(clean, position)
        if key == setting:
            result = text[:position] + json.dumps(value, ensure_ascii=False) + text[end:]
            break
        position = end + len(clean[end:]) - len(clean[end:].lstrip())
        if clean[position] == ",":
            position += 1
    else:
        opening = clean.index("{") + 1
        entry = f"\n  {json.dumps(setting)}: {json.dumps(value, ensure_ascii=False)}"
        result = text[:opening] + entry + ("," if data else "") + text[opening:]
    if json.loads(_json_text(result, jsonc)) != {**data, setting: value}:
        raise ValueError(f"could not update OpenCode {setting} safely")
    return result


def _set_native_toml(text: str, data: dict, key: str, value: str, section: str = "") -> str:
    expected = {**data}
    if section:
        current = data.get(section, {})
        if not isinstance(current, dict):
            raise ValueError(f"invalid TOML section: {section}")
        expected[section] = {**current, key: value}
    else:
        expected[key] = value

    header = re.compile(r"^[ \t]*\[\[?[^\r\n]*\][ \t]*(?:#.*)?$", re.MULTILINE)
    assignment = re.compile(rf"(?m)^([ \t]*{re.escape(key)}[ \t]*=[ \t]*)[^\r\n]*")
    headers = list(header.finditer(text))
    start = 0
    end = headers[0].start() if headers else len(text)
    if section:
        for index, match in enumerate(headers):
            if re.fullmatch(rf"\[\s*{re.escape(section)}\s*\]", match[0].split("#", 1)[0].strip()):
                start = text.index("\n", match.start()) + 1 if "\n" in text[match.end():] else len(text)
                end = headers[index + 1].start() if index + 1 < len(headers) else len(text)
                break
        else:
            result = f'{text.rstrip()}\n\n[{section}]\n{key} = {json.dumps(value)}\n'.lstrip("\n")
            if tomllib.loads(result) != expected:
                raise ValueError(f"could not update TOML key safely: {section}.{key}")
            return result
    segment = text[start:end]
    match = assignment.search(segment)
    if match:
        old = match[0][len(match[1]):]
        comment = re.fullmatch(r'''(?:"[^"\r\n]*"|'[^'\r\n]*')([ \t]*#.*)?[ \t]*''', old)
        suffix = comment[1] if comment and comment[1] else ""
        updated = segment[:match.start()] + match[1] + json.dumps(value) + suffix + segment[match.end():]
    else:
        prefix = "\n" if text[:end] and not text[:end].endswith("\n") else ""
        updated = segment + f"{prefix}{key} = {json.dumps(value)}\n"
    result = text[:start] + updated + text[end:]
    if tomllib.loads(result) != expected:
        raise ValueError(f"could not update TOML key safely: {key}")
    return result


def _native_values(agent: str, path: Path) -> dict:
    _, data = _read_native(path)
    if agent in ("claude", "codebuddy"):
        return data.get("permissions") if isinstance(data.get("permissions"), dict) else {}
    if agent == "grok":
        ui = data.get("ui")
        if not isinstance(ui, dict):
            return {}
        mode = ui.get("permission_mode", ui.get("approval_mode"))
        aliases = {"default": "ask", "bypassPermissions": "always-approve"}
        return {"permission_mode": aliases.get(mode, mode)} if isinstance(mode, str) else {}
    if agent == "opencode":
        permissions = data.get("permission")
        if isinstance(permissions, dict):
            values = [permissions.get(tool) for tool in OPEN_CODE_TOOLS]
            defaults = [value.get("*") if isinstance(value, dict) else value for value in values]
            if defaults[0] in ("ask", "allow") and all(value == defaults[0] for value in defaults):
                permissions = defaults[0]
            else:
                permissions = "自定义规则"
        return {"default_agent": data.get("default_agent"), "permission": permissions}
    return data


def apply_native_control(agent: str, control: str, value: str) -> None:
    spec = next((item for item in NATIVE_CONTROLS.get(agent, []) if item["id"] == control), None)
    if spec is None or value not in {option["id"] for option in spec["options"]}:
        raise ValueError(f"unsupported native setting for {agent}: {control}={value}")
    path = _paths()[agent]
    text, data = _read_native(path)
    if agent in ("codex", "grok"):
        updated = _set_native_toml(text, data, control, value, "ui" if agent == "grok" else "")
    elif agent == "opencode":
        native_value: str | dict = value
        if control == "permission":
            existing = data.get("permission", {})
            if isinstance(existing, str):
                existing = {"*": existing}
            if not isinstance(existing, dict):
                raise ValueError("invalid OpenCode permission rules")
            native_value = dict(existing)
            for tool in OPEN_CODE_TOOLS:
                rule = existing.get(tool)
                if isinstance(rule, dict):
                    native_value[tool] = {"*": value, **{key: action for key, action in rule.items() if key != "*"}}
                else:
                    native_value[tool] = value
        updated = _set_opencode_key(text, data, control, native_value, path.suffix == ".jsonc")
    else:
        permissions = data.setdefault("permissions", {})
        if not isinstance(permissions, dict):
            raise ValueError("permissions must contain an object")
        permissions[control] = value
        updated = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if updated != text:
        _backup_once(path)
        _atomic_write(path, updated)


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
        try:
            values = _native_values(agent, path) if path is not None else {}
            config_error = False
        except (OSError, ValueError):
            values = {}
            config_error = True
        agents.append({
            "id": agent,
            "label": spec["label"],
            "supported": spec["supported"],
            "channel": spec["channel"],
            "config_path": str(path) if path is not None else "",
            "options": spec["options"],
            "current": current_profile(agent) if spec["supported"] else None,
            "controls": [
                {**control, "current": values.get(control["id"])} for control in NATIVE_CONTROLS[agent]
            ],
            "config_error": config_error,
        })
    return {"agents": agents}
