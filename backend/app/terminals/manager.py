"""PTY 终端会话：由 MACC 启动 CLI，并原样转发终端字节流。

用于在网页里看到与本地终端一致的输出（含 TUI、颜色、光标控制）。
"""
from __future__ import annotations

import asyncio
import fcntl
import os
import pty
import signal
import struct
import subprocess
import termios
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

AGENT_COMMANDS: dict[str, list[str]] = {
    "codex": ["codex", "--no-alt-screen"],
    "claude": ["claude"],
    "codebuddy": ["codebuddy-code"],
    "opencode": ["opencode"],
}
MAX_BUFFER = 2 * 1024 * 1024
MAX_REPLAY_BYTES = 512 * 1024


def _set_winsize(fd: int, rows: int, cols: int) -> None:
    rows = max(6, min(int(rows or 40), 200))
    cols = max(20, min(int(cols or 120), 500))
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


@dataclass
class TerminalSession:
    id: str
    agent: str
    cwd: str
    command: list[str]
    pid: int
    master_fd: int
    loop: asyncio.AbstractEventLoop
    cols: int = 120
    rows: int = 40
    buffer: bytearray = field(default_factory=bytearray)
    clients: set = field(default_factory=set)
    queue: asyncio.Queue = field(default_factory=asyncio.Queue)
    writer_task: asyncio.Task | None = None
    alive: bool = True
    created_at: float = field(default_factory=time.time)

    def info(self) -> dict:
        return {
            "id": self.id,
            "agent": self.agent,
            "cwd": self.cwd,
            "pid": self.pid,
            "alive": self.alive,
            "cols": self.cols,
            "rows": self.rows,
            "created_at": self.created_at,
        }


class TerminalManager:
    def __init__(self) -> None:
        self.sessions: dict[str, TerminalSession] = {}

    def get(self, terminal_id: str) -> TerminalSession | None:
        return self.sessions.get(terminal_id)

    def list(self) -> list[dict]:
        return [session.info() for session in sorted(
            self.sessions.values(), key=lambda item: item.created_at
        )]

    def start(self, agent: str, cwd: str, cols: int = 120, rows: int = 40,
              command_override: list[str] | None = None) -> TerminalSession:
        command = command_override or AGENT_COMMANDS.get(agent)
        if not command:
            raise ValueError(f"unsupported agent: {agent}")
        cwd_path = Path(cwd or "~").expanduser()
        if not cwd_path.is_dir():
            raise ValueError(f"cwd not found: {cwd}")
        master_fd, slave_fd = pty.openpty()
        env = os.environ.copy()
        env.setdefault("TERM", "xterm-256color")
        env.setdefault("COLORTERM", "truecolor")
        try:
            process = subprocess.Popen(
                command,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                cwd=str(cwd_path),
                env=env,
                close_fds=True,
                start_new_session=True,
            )
        except OSError:
            os.close(master_fd)
            os.close(slave_fd)
            raise
        os.close(slave_fd)
        os.set_blocking(master_fd, False)
        _set_winsize(master_fd, rows, cols)
        loop = asyncio.get_running_loop()
        session = TerminalSession(
            id=uuid.uuid4().hex,
            agent=agent,
            cwd=str(cwd_path),
            command=command,
            pid=process.pid,
            master_fd=master_fd,
            loop=loop,
            cols=max(20, min(int(cols or 120), 500)),
            rows=max(6, min(int(rows or 40), 200)),
        )
        session.writer_task = loop.create_task(self._writer(session))
        loop.add_reader(master_fd, self._on_readable, session)
        self.sessions[session.id] = session
        return session

    def _on_readable(self, session: TerminalSession) -> None:
        if not session.alive:
            return
        try:
            data = os.read(session.master_fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            self.close(session)
            return
        if not data:
            self.close(session)
            return
        session.buffer.extend(data)
        if len(session.buffer) > MAX_BUFFER:
            del session.buffer[: len(session.buffer) - MAX_BUFFER]
        if session.clients:
            session.queue.put_nowait(data)

    async def _writer(self, session: TerminalSession) -> None:
        while True:
            data = await session.queue.get()
            if data is None:
                break
            chunks = [data]
            stopping = False
            while True:
                try:
                    nxt = session.queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
                if nxt is None:
                    stopping = True
                    break
                chunks.append(nxt)
            payload = b"".join(chunks) if len(chunks) > 1 else chunks[0]
            for client in list(session.clients):
                try:
                    await client.send_bytes(payload)
                except Exception:
                    session.clients.discard(client)
            if stopping:
                break
        for client in list(session.clients):
            try:
                await client.send_text('{"type":"exit"}')
            except Exception:
                pass

    async def attach(self, session: TerminalSession, websocket) -> None:
        # 只回放已有输出，不在连接时发送 Ctrl+L / SIGWINCH：
        # 避免打断正在运行的 CLI，也保留可滚动查看的历史输出。
        if session.buffer:
            payload = bytes(session.buffer[-MAX_REPLAY_BYTES:])
            start = payload.find(b"\x1b[")
            if 0 < start < 4096:
                payload = payload[start:]
            try:
                await websocket.send_bytes(payload)
            except Exception:
                return
        session.clients.add(websocket)

    def detach(self, session: TerminalSession, websocket) -> None:
        session.clients.discard(websocket)

    def write(self, session: TerminalSession, data: bytes | str) -> None:
        if not session.alive:
            return
        payload = data.encode("utf-8", errors="ignore") if isinstance(data, str) else data
        try:
            os.write(session.master_fd, payload)
        except OSError:
            self.close(session)

    def resize(self, session: TerminalSession, cols: int, rows: int) -> None:
        if not session.alive:
            return
        session.cols = max(20, min(int(cols or 120), 500))
        session.rows = max(6, min(int(rows or 40), 200))
        try:
            _set_winsize(session.master_fd, session.rows, session.cols)
        except OSError:
            pass

    def close(self, session: TerminalSession) -> None:
        if not session.alive:
            return
        session.alive = False
        try:
            session.loop.remove_reader(session.master_fd)
        except Exception:
            pass
        try:
            os.killpg(os.getpgid(session.pid), signal.SIGTERM)
        except Exception:
            try:
                os.kill(session.pid, signal.SIGTERM)
            except Exception:
                pass
        try:
            os.close(session.master_fd)
        except OSError:
            pass
        session.queue.put_nowait(None)
        self.sessions.pop(session.id, None)