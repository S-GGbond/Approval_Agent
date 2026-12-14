"""PTY 终端会话：由 MACC 启动 CLI，并原样转发终端字节流。

- Linux / macOS：标准 `pty` + `fcntl` / `termios`。
- Windows：优先 `pywinpty`（ConPTY，真实 TUI）；未安装时回退管道模式（仅文本）。
"""
from __future__ import annotations

import asyncio
import os
import shutil
import signal
import struct
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

IS_WINDOWS = os.name == "nt"
if not IS_WINDOWS:
    import fcntl
    import pty
    import termios

AGENT_COMMANDS: dict[str, list[str]] = {
    "codex": ["codex", "--no-alt-screen"],
    "claude": ["claude"],
    "codebuddy": ["codebuddy-code"],
    "opencode": ["opencode"],
    "grok": ["grok"],
}
MAX_BUFFER = 2 * 1024 * 1024
MAX_REPLAY_BYTES = 512 * 1024


def _set_winsize(fd: int, rows: int, cols: int) -> None:
    if IS_WINDOWS:
        return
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
    reader_task: asyncio.Task | None = None
    backend: str = "unix"
    process: object | None = None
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
            "backend": self.backend,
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
        command = list(command_override or AGENT_COMMANDS.get(agent) or [])
        if not command:
            raise ValueError(f"unsupported agent: {agent}")
        cwd_path = Path(cwd or "~").expanduser()
        if not cwd_path.is_dir():
            raise ValueError(f"cwd not found: {cwd}")
        cols = max(20, min(int(cols or 120), 500))
        rows = max(6, min(int(rows or 40), 200))
        env = os.environ.copy()
        if agent == "grok":
            grok_home = Path(os.environ.get("GROK_HOME") or Path.home() / ".grok").expanduser()
            grok_bin = str(grok_home / "bin")
            env["PATH"] = os.pathsep.join(
                [grok_bin, env.get("PATH", "")] if env.get("PATH") else [grok_bin]
            )
        env.setdefault("TERM", "xterm-256color")
        env.setdefault("COLORTERM", "truecolor")
        if IS_WINDOWS:
            return self._start_windows(agent, cwd_path, command, env, cols, rows)
        return self._start_unix(agent, cwd_path, command, env, cols, rows)

    def _start_unix(self, agent: str, cwd_path: Path, command: list[str],
                    env: dict, cols: int, rows: int) -> TerminalSession:
        master_fd, slave_fd = pty.openpty()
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
            id=uuid.uuid4().hex, agent=agent, cwd=str(cwd_path), command=command,
            pid=process.pid, master_fd=master_fd, loop=loop,
            cols=cols, rows=rows, backend="unix",
        )
        session.writer_task = loop.create_task(self._writer(session))
        loop.add_reader(master_fd, self._on_readable, session)
        self.sessions[session.id] = session
        return session

    def _start_windows(self, agent: str, cwd_path: Path, command: list[str],
                       env: dict, cols: int, rows: int) -> TerminalSession:
        loop = asyncio.get_running_loop()
        prepared = list(command)
        executable = shutil.which(prepared[0])
        if executable:
            prepared[0] = executable
        if prepared[0].lower().endswith((".cmd", ".bat")):
            prepared = ["cmd.exe", "/c"] + prepared
        PtyProcess = None
        try:
            from winpty import PtyProcess as _WinPtyProcess  # type: ignore
            PtyProcess = _WinPtyProcess
        except ImportError:
            try:
                from pywinpty import PtyProcess as _PyWinPtyProcess  # type: ignore
                PtyProcess = _PyWinPtyProcess
            except ImportError:
                PtyProcess = None
        if PtyProcess is not None:
            try:
                command_line = subprocess.list2cmdline(prepared)
                try:
                    process = PtyProcess.spawn(
                        command_line, cwd=str(cwd_path), env=env, dimensions=(rows, cols),
                    )
                except TypeError:
                    # 不同 pywinpty 版本支持的参数不同，退回最小参数
                    process = PtyProcess.spawn(command_line)
                session = TerminalSession(
                    id=uuid.uuid4().hex, agent=agent, cwd=str(cwd_path), command=prepared,
                    pid=int(getattr(process, "pid", 0) or 0), master_fd=-1, loop=loop,
                    cols=cols, rows=rows, backend="winpty", process=process,
                )
                session.writer_task = loop.create_task(self._writer(session))
                session.reader_task = loop.create_task(self._winpty_reader(session))
                self.sessions[session.id] = session
                return session
            except Exception:
                pass
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        process = subprocess.Popen(
            prepared,
            cwd=str(cwd_path),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
            creationflags=creationflags,
        )
        session = TerminalSession(
            id=uuid.uuid4().hex, agent=agent, cwd=str(cwd_path), command=prepared,
            pid=process.pid, master_fd=-1, loop=loop,
            cols=cols, rows=rows, backend="pipe", process=process,
        )
        session.writer_task = loop.create_task(self._writer(session))
        session.reader_task = loop.create_task(self._pipe_reader(session))
        self.sessions[session.id] = session
        return session

    def _feed(self, session: TerminalSession, data: bytes) -> None:
        if not session.alive or not data:
            return
        session.buffer.extend(data)
        if len(session.buffer) > MAX_BUFFER:
            del session.buffer[: len(session.buffer) - MAX_BUFFER]
        if session.clients:
            session.queue.put_nowait(data)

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
        self._feed(session, data)

    async def _winpty_reader(self, session: TerminalSession) -> None:
        while session.alive and session.process is not None:
            try:
                data = await asyncio.to_thread(session.process.read, 65536)
            except (EOFError, OSError, ValueError):
                break
            except Exception:
                break
            if not data:
                try:
                    alive = session.process.isalive()
                except Exception:
                    alive = False
                if not alive:
                    break
                await asyncio.sleep(0.05)
                continue
            if isinstance(data, str):
                data = data.encode("utf-8", errors="ignore")
            self._feed(session, data)
        self.close(session)

    async def _pipe_reader(self, session: TerminalSession) -> None:
        while session.alive and session.process is not None:
            stdout = getattr(session.process, "stdout", None)
            if stdout is None:
                break
            try:
                data = await asyncio.to_thread(stdout.read, 65536)
            except Exception:
                break
            if not data:
                break
            self._feed(session, data)
        self.close(session)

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
            if session.backend == "winpty":
                try:
                    session.process.write(payload.decode("utf-8", errors="ignore"))
                except TypeError:
                    session.process.write(payload)
            elif session.backend == "pipe":
                session.process.stdin.write(payload)
                session.process.stdin.flush()
            else:
                os.write(session.master_fd, payload)
        except Exception:
            self.close(session)

    def resize(self, session: TerminalSession, cols: int, rows: int) -> None:
        if not session.alive:
            return
        session.cols = max(20, min(int(cols or 120), 500))
        session.rows = max(6, min(int(rows or 40), 200))
        try:
            if session.backend == "winpty":
                for method in ("setwinsize", "set_winsize", "resize"):
                    fn = getattr(session.process, method, None)
                    if fn is not None:
                        try:
                            fn(session.rows, session.cols)
                        except TypeError:
                            fn(cols=session.cols, rows=session.rows)
                        break
            elif session.backend == "pipe":
                return
            else:
                _set_winsize(session.master_fd, session.rows, session.cols)
        except Exception:
            pass

    def close(self, session: TerminalSession) -> None:
        if not session.alive:
            return
        session.alive = False
        if session.backend == "unix":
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
        elif session.backend == "winpty":
            for attempt in (
                lambda: session.process.terminate(force=True),
                lambda: session.process.terminate(),
                lambda: session.process.kill(),
                lambda: session.process.close(),
            ):
                try:
                    attempt()
                    break
                except Exception:
                    continue
        else:
            try:
                session.process.terminate()
                session.process.wait(timeout=2)
            except Exception:
                try:
                    session.process.kill()
                except Exception:
                    pass
        if session.reader_task is not None:
            session.reader_task.cancel()
        session.queue.put_nowait(None)
        self.sessions.pop(session.id, None)