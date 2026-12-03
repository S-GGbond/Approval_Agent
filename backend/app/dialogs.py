"""系统目录选择与“最近工作区”缓存。

浏览器无法拿到本地目录的绝对路径，因此由后端调用系统原生目录选择框（zenity / kdialog），
并把用户选过的目录持久化为最近工作区列表。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

MAX_WORKSPACES = 12


def _config_dir() -> Path:
    return Path(os.environ.get("MACC_CONFIG_DIR") or (Path.home() / ".config" / "macc"))


def _workspaces_file() -> Path:
    return _config_dir() / "workspaces.json"


def list_workspaces() -> list[dict]:
    try:
        data = json.loads(_workspaces_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    items = data.get("workspaces") if isinstance(data, dict) else None
    result = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        path = item.get("path")
        if isinstance(path, str) and os.path.isdir(path):
            result.append({"path": path, "used_at": item.get("used_at", 0)})
    result.sort(key=lambda entry: entry.get("used_at", 0), reverse=True)
    return result[:MAX_WORKSPACES]


def remember_workspace(path: str) -> list[dict]:
    target = Path(str(path)).expanduser()
    if not target.is_dir():
        raise ValueError("not a directory")
    resolved = str(target.resolve())
    entries = [item for item in list_workspaces() if item["path"] != resolved]
    entries.insert(0, {"path": resolved, "used_at": time.time()})
    _config_dir().mkdir(parents=True, exist_ok=True)
    file = _workspaces_file()
    file.write_text(
        json.dumps({"workspaces": entries[:MAX_WORKSPACES]}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    try:
        file.chmod(0o600)
    except OSError:
        pass
    return list_workspaces()


def pick_directory(initial: str | None = None) -> str | None:
    """调用系统原生目录选择框，返回绝对路径；用户取消或环境不支持时返回 None。"""
    env = os.environ.copy()
    if shutil.which("zenity"):
        command = ["zenity", "--file-selection", "--directory", "--title=选择工作目录"]
        if initial and os.path.isdir(str(initial)):
            command.append("--filename=" + str(initial).rstrip("/") + "/")
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=180, env=env)
            if result.returncode == 0:
                chosen = result.stdout.strip()
                return chosen or None
            return None
        except (OSError, subprocess.TimeoutExpired):
            pass
    if shutil.which("kdialog"):
        try:
            result = subprocess.run(
                ["kdialog", "--getexistingdirectory", str(initial or os.path.expanduser("~"))],
                capture_output=True, text=True, timeout=180, env=env,
            )
            if result.returncode == 0:
                return result.stdout.strip() or None
        except (OSError, subprocess.TimeoutExpired):
            pass
    return None