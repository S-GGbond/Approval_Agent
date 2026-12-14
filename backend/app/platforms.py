"""跨平台适配：配置目录、CLI 配置路径、系统目录选择、系统剪贴板。

Linux 保持原有行为；macOS 使用 osascript / pbpaste；Windows 使用 PowerShell / tkinter。
"""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path


def is_windows() -> bool:
    return os.name == "nt"


def is_macos() -> bool:
    return sys.platform == "darwin"


def config_dir() -> Path:
    """MACC 自己的配置目录（token / bridge.json / workspaces.json）。"""
    override = os.environ.get("MACC_CONFIG_DIR")
    if override:
        return Path(override)
    home = Path.home()
    legacy = home / ".config" / "macc"
    if is_windows():
        base = Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming")) / "macc"
    elif is_macos():
        base = home / "Library" / "Application Support" / "macc"
    else:
        base = legacy
    if not base.exists() and legacy.exists():
        return legacy
    return base


def _is_private_lan(ip: str) -> bool:
    if ip.startswith("127.") or ip.startswith("169.254."):
        return False
    if ip.startswith("198.18.") or ip.startswith("198.19."):
        return False
    if ip.startswith("192.168.") or ip.startswith("10."):
        return True
    parts = ip.split(".")
    return len(parts) == 4 and parts[0] == "172" and 16 <= int(parts[1]) <= 31


def _score_ip(ip: str) -> int:
    if not _is_private_lan(ip):
        return -1
    if ip.startswith("192.168."):
        return 4
    if ip.startswith("10."):
        return 3
    return 2


def local_ipv4_addresses() -> list[str]:
    addresses: list[str] = []
    if is_windows():
        result = _run(["ipconfig"], timeout=5, check_output=True)
        if result is not None and result.returncode == 0:
            for match in re.finditer(r"(\d{1,3}(?:\.\d{1,3}){3})", result.stdout):
                addresses.append(match.group(1))
    elif is_macos():
        result = _run(["ifconfig"], timeout=5, check_output=True)
        if result is not None and result.returncode == 0:
            for line in result.stdout.splitlines():
                match = re.search(r"\binet (\d{1,3}(?:\.\d{1,3}){3})", line)
                if match:
                    addresses.append(match.group(1))
    else:
        result = _run(["ip", "-4", "-o", "addr", "show", "scope", "global"], timeout=5, check_output=True)
        if result is not None and result.returncode == 0:
            for line in result.stdout.splitlines():
                match = re.match(r"\d+:\s+(\S+)\s+inet\s+(\d{1,3}(?:\.\d{1,3}){3})", line)
                if not match:
                    continue
                name, ip = match.groups()
                if name.startswith(("docker", "veth", "br-", "virbr", "tun", "wg", "utun", "vmnet", "vboxnet", "zt", "tailscale", "cni", "lxc")):
                    continue
                addresses.append(ip)
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addresses.append(info[4][0])
    except OSError:
        pass
    seen: list[str] = []
    for ip in addresses:
        if ip not in seen:
            seen.append(ip)
    return seen


def detect_bridge_host() -> str:
    override = os.environ.get("MACC_BRIDGE_HOST")
    if override:
        return override
    candidates = [ip for ip in local_ipv4_addresses() if _is_private_lan(ip)]
    if candidates:
        return max(candidates, key=_score_ip)
    fallback = [ip for ip in local_ipv4_addresses() if not ip.startswith("127.")]
    return fallback[0] if fallback else "127.0.0.1"


def agent_config_candidates(agent: str) -> list[Path]:
    home = Path.home()
    agents_home = os.environ.get("MACC_AGENTS_HOME")
    if agents_home:
        root = Path(agents_home)
        fixed = {
            "codex": root / ".codex" / "config.toml",
            "claude": root / ".claude" / "settings.json",
            "codebuddy": root / ".codebuddy" / "settings.json",
            "opencode": root / ".config" / "opencode" / "opencode.json",
            "grok": root / ".grok" / "config.toml",
        }
        if agent == "opencode":
            return [fixed[agent], fixed[agent].with_suffix(".jsonc")]
        return [fixed[agent]] if agent in fixed else []

    if agent == "codex":
        return [home / ".codex" / "config.toml"]
    if agent == "claude":
        return [home / ".claude" / "settings.json"]
    if agent == "codebuddy":
        return [home / ".codebuddy" / "settings.json"]
    if agent == "grok":
        return [Path(os.environ.get("GROK_HOME") or home / ".grok").expanduser() / "config.toml"]
    if agent == "opencode":
        candidates = [home / ".config" / "opencode" / "opencode.json",
                      home / ".config" / "opencode" / "opencode.jsonc"]
        if is_windows():
            appdata = Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming"))
            candidates.append(appdata / "opencode" / "opencode.json")
        elif is_macos():
            candidates.append(home / "Library" / "Application Support" / "opencode" / "opencode.json")
        return candidates
    return []


def agent_config_path(agent: str) -> Path | None:
    """优先返回已存在的配置文件；都不存在时返回首个候选（供创建）。"""
    candidates = agent_config_candidates(agent)
    if not candidates:
        return None
    for path in candidates:
        if path.exists():
            return path
    return candidates[0]


def _run(cmd: list[str], timeout: int = 180, check_output: bool = True) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=check_output, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _pick_tk(initial: str | None) -> str | None:
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        path = filedialog.askdirectory(initialdir=initial or str(Path.home()))
        root.destroy()
        return path or None
    except Exception:
        return None


def pick_directory(initial: str | None = None) -> str | None:
    initial = initial or str(Path.home())
    if is_windows():
        return _pick_tk(initial)
    if is_macos():
        script = f'POSIX path of (choose folder with prompt "选择工作目录" default location POSIX file "{initial}")'
        result = _run(["osascript", "-e", script], timeout=180, check_output=True)
        if result is not None and result.returncode == 0:
            return result.stdout.strip() or None
        return None
    if shutil.which("zenity"):
        command = ["zenity", "--file-selection", "--directory", "--title=选择工作目录"]
        if os.path.isdir(initial):
            command.append("--filename=" + initial.rstrip("/") + "/")
        result = _run(command, timeout=180, check_output=True)
        if result is not None and result.returncode == 0:
            return result.stdout.strip() or None
        return None
    if shutil.which("kdialog"):
        result = _run(["kdialog", "--getexistingdirectory", initial], timeout=180, check_output=True)
        if result is not None and result.returncode == 0:
            return result.stdout.strip() or None
        return None
    return _pick_tk(initial)


def _xclip_text(target: str) -> str:
    result = _run(["xclip", "-selection", "clipboard", "-t", target, "-o"], timeout=5, check_output=True)
    if result is None or result.returncode != 0:
        return ""
    return result.stdout


def _xclip_bytes(target: str) -> bytes:
    result = _run(["xclip", "-selection", "clipboard", "-t", target, "-o"], timeout=5, check_output=False)
    if result is None or result.returncode != 0:
        return b""
    return result.stdout


def _powershell(script: str, timeout: int = 15) -> str:
    executable = shutil.which("powershell") or shutil.which("pwsh")
    if not executable:
        return ""
    result = _run([executable, "-NoProfile", "-NonInteractive", "-STA", "-Command", script],
                  timeout=timeout, check_output=True)
    if result is None or result.returncode != 0:
        return ""
    return result.stdout.strip()


def clipboard_text() -> str:
    if is_windows():
        return _powershell("Get-Clipboard -Raw")
    if is_macos():
        result = _run(["pbpaste"], timeout=5, check_output=True)
        return result.stdout if result is not None and result.returncode == 0 else ""
    for target in ("text/plain", "UTF8_STRING", "STRING"):
        text = _xclip_text(target)
        if text:
            return text
    return ""


def clipboard_paths_text() -> str:
    """返回剪贴板里的本地路径文本（每行一个），格式因平台而异。"""
    if is_windows():
        return _powershell(
            "Get-Clipboard -Format FileDropList | ForEach-Object { $_.FullName }"
        )
    if is_macos():
        script = (
            'try\n'
            'set theFiles to the clipboard as «class furl»\n'
            'get POSIX path of theFiles\n'
            'end try'
        )
        result = _run(["osascript", "-e", script], timeout=8, check_output=True)
        return result.stdout.strip() if result is not None and result.returncode == 0 else ""
    for target in ("text/uri-list", "x-special/gnome-copied-files"):
        raw = _xclip_text(target)
        if raw:
            return raw
    return ""


def clipboard_image_bytes() -> bytes:
    if is_windows():
        temp = Path(tempfile.gettempdir()) / "macc-clipboard.png"
        script = (
            "Add-Type -AssemblyName System.Windows.Forms;"
            "Add-Type -AssemblyName System.Drawing;"
            f"$img=[System.Windows.Forms.Clipboard]::GetImage();"
            f"if($img){{$img.Save('{temp}',[System.Drawing.Imaging.ImageFormat]::Png);'OK'}}else{{'NONE'}}"
        )
        if _powershell(script, timeout=20) != "OK":
            return b""
        try:
            data = temp.read_bytes()
        finally:
            temp.unlink(missing_ok=True)
        return data
    if is_macos():
        temp = Path(tempfile.gettempdir()) / "macc-clipboard.png"
        script = (
            'try\n'
            'set pngData to the clipboard as «class PNGf»\n'
            'on error\n'
            'return "NONE"\n'
            'end try\n'
            f'set f to open for access POSIX file "{temp}" with write permission\n'
            'set eof f to 0\n'
            'write pngData to f\n'
            'close access f\n'
            'return "OK"'
        )
        result = _run(["osascript", "-e", script], timeout=20, check_output=True)
        if result is None or result.returncode != 0 or result.stdout.strip() != "OK":
            return b""
        try:
            return temp.read_bytes()
        finally:
            temp.unlink(missing_ok=True)
    return _xclip_bytes("image/png")
