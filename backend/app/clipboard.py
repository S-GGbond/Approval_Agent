"""读取系统剪贴板里的文件路径，供网页终端“粘贴文件”时注入真实路径。

浏览器无法拿到本地文件绝对路径；但 MACC 与文件在同一台机器上，
可由后端读取剪贴板中的 text/uri-list / GNOME copied-files。
若剪贴板是图片（例如从网页复制图片），则保存为本地临时文件并返回其路径。
"""
from __future__ import annotations

import hashlib
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlparse

MAX_FILES = 20


def _xclip_text(target: str) -> str:
    try:
        result = subprocess.run(
            ["xclip", "-selection", "clipboard", "-t", target, "-o"],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout if result.returncode == 0 else ""


def _xclip_bytes(target: str) -> bytes:
    try:
        result = subprocess.run(
            ["xclip", "-selection", "clipboard", "-t", target, "-o"],
            capture_output=True, timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return b""
    return result.stdout if result.returncode == 0 else b""


def _paths_from_uri_list(raw: str) -> list[str]:
    paths = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or line in ("copy", "cut"):
            continue
        if not line.startswith("file://"):
            continue
        path = unquote(urlparse(line).path)
        if path and Path(path).exists():
            paths.append(path)
        if len(paths) >= MAX_FILES:
            break
    return paths


def read_clipboard() -> dict:
    for target in ("text/uri-list", "x-special/gnome-copied-files"):
        raw = _xclip_text(target)
        if not raw:
            continue
        paths = _paths_from_uri_list(raw)
        if paths:
            return {"paths": paths, "text": "", "kind": "files"}

    text = ""
    for target in ("text/plain", "UTF8_STRING", "STRING"):
        text = _xclip_text(target)
        if text:
            break
    if text:
        return {"paths": [], "text": text[:100000], "kind": "text"}

    image = _xclip_bytes("image/png")
    if image:
        folder = Path(tempfile.gettempdir()) / "macc-paste"
        folder.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha1(image).hexdigest()[:16]
        target = folder / f"{digest}.png"
        if not target.exists():
            target.write_bytes(image)
        return {"paths": [str(target)], "text": "", "kind": "image"}

    return {"paths": [], "text": "", "kind": "none"}


read_clipboard_paths = read_clipboard