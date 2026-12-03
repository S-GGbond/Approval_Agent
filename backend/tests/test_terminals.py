import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.terminals.manager import TerminalManager


@pytest.mark.asyncio
async def test_terminal_manager_streams_output(monkeypatch):
    manager = TerminalManager()
    session = manager.start(
        "test", "/tmp", cols=100, rows=30,
        command_override=["/bin/sh", "-c", "echo macc-pty-hello; sleep 0.2"],
    )
    try:
        deadline = time.time() + 3
        while time.time() < deadline and b"macc-pty-hello" not in session.buffer:
            await asyncio.sleep(0.05)
        assert b"macc-pty-hello" in session.buffer
        assert session.alive
    finally:
        manager.close(session)


@pytest.mark.asyncio
async def test_terminal_manager_rejects_unknown_agent():
    manager = TerminalManager()
    with pytest.raises(ValueError):
        manager.start("ghost", "/tmp")


@pytest.mark.asyncio
async def test_terminal_manager_rejects_bad_cwd(monkeypatch):
    manager = TerminalManager()
    monkeypatch.setitem(__import__("backend.app.terminals.manager", fromlist=["AGENT_COMMANDS"]).AGENT_COMMANDS,
                        "test", ["/bin/true"])
    with pytest.raises(ValueError):
        manager.start("test", "/definitely/not/here")


@pytest.fixture()
def client(monkeypatch):
    app, bridge = create_app()
    bridge.token = "t"
    return TestClient(app)


HEADERS = {"x-hook-token": "t"}


def test_terminals_require_token(client):
    assert client.get("/api/terminals").status_code == 401


def test_create_terminal_rejects_unknown_agent(client):
    response = client.post("/api/terminals", headers=HEADERS,
                           json={"agent": "ghost", "cwd": "/tmp"})
    assert response.status_code == 400


def test_create_terminal_rejects_missing_cwd(client):
    response = client.post("/api/terminals", headers=HEADERS,
                           json={"agent": "codex", "cwd": "/definitely/not/here"})
    assert response.status_code == 400


def test_delete_missing_terminal(client):
    assert client.delete("/api/terminals/nope", headers=HEADERS).status_code == 404