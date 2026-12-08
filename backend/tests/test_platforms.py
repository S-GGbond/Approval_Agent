import asyncio
import time
from types import SimpleNamespace

import pytest

from backend.app import platforms


def test_config_dir_linux(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("MACC_CONFIG_DIR", raising=False)
    monkeypatch.setattr(platforms, "is_windows", lambda: False)
    monkeypatch.setattr(platforms, "is_macos", lambda: False)
    assert platforms.config_dir() == tmp_path / "home" / ".config" / "macc"


def test_config_dir_windows(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))
    monkeypatch.delenv("MACC_CONFIG_DIR", raising=False)
    monkeypatch.setattr(platforms, "is_windows", lambda: True)
    monkeypatch.setattr(platforms, "is_macos", lambda: False)
    assert platforms.config_dir() == tmp_path / "AppData" / "macc"


def test_config_dir_macos(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("MACC_CONFIG_DIR", raising=False)
    monkeypatch.setattr(platforms, "is_windows", lambda: False)
    monkeypatch.setattr(platforms, "is_macos", lambda: True)
    assert platforms.config_dir() == tmp_path / "home" / "Library" / "Application Support" / "macc"


def test_opencode_prefers_config_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("MACC_AGENTS_HOME", raising=False)
    monkeypatch.setattr(platforms, "is_windows", lambda: True)
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))
    candidates = platforms.agent_config_candidates("opencode")
    assert candidates[0] == tmp_path / "home" / ".config" / "opencode" / "opencode.json"


def test_pick_windows_uses_tk(monkeypatch):
    monkeypatch.setattr(platforms, "is_windows", lambda: True)
    monkeypatch.setattr(platforms, "_pick_tk", lambda initial: "/picked")
    assert platforms.pick_directory("/tmp") == "/picked"


def test_pick_macos_uses_osascript(monkeypatch):
    monkeypatch.setattr(platforms, "is_windows", lambda: False)
    monkeypatch.setattr(platforms, "is_macos", lambda: True)
    monkeypatch.setattr(
        platforms, "_run",
        lambda cmd, timeout=180, check_output=True: SimpleNamespace(returncode=0, stdout="/mac/path\n"),
    )
    assert platforms.pick_directory("/tmp") == "/mac/path"


@pytest.mark.asyncio
async def test_windows_pipe_fallback(monkeypatch):
    from backend.app.terminals import manager as mgr

    monkeypatch.setattr(mgr, "IS_WINDOWS", True)
    manager = mgr.TerminalManager()
    session = manager.start(
        "test", "/tmp", cols=100, rows=30,
        command_override=["/bin/sh", "-c", "echo win-pipe; sleep 0.2"],
    )
    try:
        deadline = time.time() + 3
        while time.time() < deadline and b"win-pipe" not in session.buffer:
            await asyncio.sleep(0.05)
        assert session.backend == "pipe"
        assert b"win-pipe" in session.buffer
    finally:
        manager.close(session)