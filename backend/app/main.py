"""MACC 本地服务入口：Hook Bridge + 审批网页 + 托管终端。

用法：uv run python -m backend.app.main（或 scripts 下的启动脚本）
默认监听 0.0.0.0:8700（手机同网段可访问），所有接口需令牌。
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import socket
from pathlib import Path

import uvicorn
from fastapi import Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .clipboard import read_clipboard
from .dialogs import list_workspaces, pick_directory, remember_workspace
from .permissions import apply_profile, describe
from .permissions.profiles import apply_native_control
from .platforms import config_dir, detect_bridge_host
from .runtime.hook_bridge import HookBridge
from .sessions import read_session_log
from .terminals import TerminalManager

INDEX_FILE = Path(__file__).resolve().parent / "static" / "index.html"
STATIC_DIR = INDEX_FILE.parent
def _config_dir() -> Path:
    return config_dir()


def _resolve_token() -> str:
    env_token = os.environ.get("MACC_TOKEN")
    if env_token:
        return env_token
    token_file = _config_dir() / "token"
    try:
        existing = token_file.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    except OSError:
        pass
    token = secrets.token_hex(16)
    _config_dir().mkdir(parents=True, exist_ok=True)
    token_file.write_text(token + "\n", encoding="utf-8")
    try:
        token_file.chmod(0o600)
    except OSError:
        pass
    return token


def _detect_local_ip() -> str:
    return detect_bridge_host()


def _write_bridge_info(port: int, token: str) -> None:
    """把 bridge 地址与令牌写到固定文件，供各 Agent 的插件/转发器读取。"""
    _config_dir().mkdir(parents=True, exist_ok=True)
    info_file = _config_dir() / "bridge.json"
    host = _detect_local_ip()
    payload = {"base": f"http://{host}:{port}", "host": host, "port": port, "token": token}
    info_file.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        info_file.chmod(0o600)
    except OSError:
        pass


def create_app(host: str = "0.0.0.0", port: int = 8700) -> tuple:
    bridge = HookBridge()
    app = bridge.create_app()
    terminals = TerminalManager()

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    def check_token(authorization: str | None, x_hook_token: str | None) -> None:
        supplied = x_hook_token or (
            authorization.removeprefix("Bearer ") if authorization else None
        )
        if supplied != bridge.token:
            raise HTTPException(status_code=401, detail="invalid hook token")

    @app.get("/", include_in_schema=False)
    async def index():
        return FileResponse(INDEX_FILE)

    @app.get("/api/permissions")
    async def get_permissions(authorization: str | None = Header(None),
                              x_hook_token: str | None = Header(None)):
        check_token(authorization, x_hook_token)
        return describe()

    @app.put("/api/permissions")
    async def put_permissions(body: dict,
                              authorization: str | None = Header(None),
                              x_hook_token: str | None = Header(None)):
        check_token(authorization, x_hook_token)
        updates = body.get("updates")
        if not isinstance(updates, list) or not updates:
            raise HTTPException(status_code=400, detail="updates must be a non-empty list")
        applied = []
        for item in updates:
            if not isinstance(item, dict):
                raise HTTPException(status_code=400, detail="invalid update item")
            agent = item.get("agent")
            profile = item.get("profile")
            control = item.get("control")
            if not isinstance(agent, str) or not isinstance(profile, str) or (control is not None and not isinstance(control, str)):
                raise HTTPException(status_code=400, detail="agent/profile required")
            try:
                if control is None:
                    apply_profile(agent, profile)
                else:
                    apply_native_control(agent, control, profile)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            except OSError as exc:
                raise HTTPException(status_code=500, detail="could not write agent config") from exc
            applied.append({name: item[name] for name in ("agent", "profile", "control") if name in item})
        return {"ok": True, "applied": applied, "state": describe()}

    @app.get("/api/host")
    async def get_host(authorization: str | None = Header(None),
                       x_hook_token: str | None = Header(None)):
        check_token(authorization, x_hook_token)
        host = _detect_local_ip()
        return {"host": host, "port": port, "base": f"http://{host}:{port}"}

    @app.get("/api/history/groups")
    async def history_groups(authorization: str | None = Header(None),
                             x_hook_token: str | None = Header(None)):
        check_token(authorization, x_hook_token)
        return {"groups": bridge.history.groups()}

    @app.get("/api/history")
    async def history_list(project: str | None = None, agent: str | None = None,
                           q: str | None = None, limit: int = 50, offset: int = 0,
                           authorization: str | None = Header(None),
                           x_hook_token: str | None = Header(None)):
        check_token(authorization, x_hook_token)
        return bridge.history.list(project, agent, q, limit, offset)

    @app.get("/api/history/{record_id}")
    async def history_detail(record_id: str,
                             authorization: str | None = Header(None),
                             x_hook_token: str | None = Header(None)):
        check_token(authorization, x_hook_token)
        item = bridge.history.get(record_id)
        if item is None:
            raise HTTPException(status_code=404, detail="history record not found")
        return item

    @app.get("/api/sessions/{agent}/{session_id}/log")
    async def get_session_log(agent: str, session_id: str, limit: int = 120,
                              authorization: str | None = Header(None),
                              x_hook_token: str | None = Header(None)):
        check_token(authorization, x_hook_token)
        return read_session_log(agent, session_id, limit)

    @app.post("/api/dialogs/pick-directory")
    async def pick_directory_api(body: dict,
                                 authorization: str | None = Header(None),
                                 x_hook_token: str | None = Header(None)):
        check_token(authorization, x_hook_token)
        initial = body.get("initial") if isinstance(body, dict) else None
        if not isinstance(initial, str):
            initial = None
        path = await asyncio.to_thread(pick_directory, initial)
        return {"path": path}

    @app.post("/api/clipboard/paste")
    async def paste_clipboard(body: dict,
                              authorization: str | None = Header(None),
                              x_hook_token: str | None = Header(None)):
        check_token(authorization, x_hook_token)
        return await asyncio.to_thread(read_clipboard)

    @app.get("/api/workspaces")
    async def get_workspaces(authorization: str | None = Header(None),
                             x_hook_token: str | None = Header(None)):
        check_token(authorization, x_hook_token)
        return {"workspaces": list_workspaces()}

    @app.post("/api/workspaces")
    async def post_workspace(body: dict,
                             authorization: str | None = Header(None),
                             x_hook_token: str | None = Header(None)):
        check_token(authorization, x_hook_token)
        path = body.get("path") if isinstance(body, dict) else None
        if not isinstance(path, str):
            raise HTTPException(status_code=400, detail="path required")
        try:
            items = remember_workspace(path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="could not save workspace") from exc
        return {"workspaces": items}

    @app.get("/api/terminals")
    async def list_terminals(authorization: str | None = Header(None),
                             x_hook_token: str | None = Header(None)):
        check_token(authorization, x_hook_token)
        return terminals.list()

    @app.post("/api/terminals")
    async def create_terminal(body: dict,
                              authorization: str | None = Header(None),
                              x_hook_token: str | None = Header(None)):
        check_token(authorization, x_hook_token)
        agent = body.get("agent")
        cwd = body.get("cwd") or "~"
        if not isinstance(agent, str) or not isinstance(cwd, str):
            raise HTTPException(status_code=400, detail="agent and cwd required")
        try:
            session = terminals.start(
                agent, cwd,
                int(body.get("cols") or 120),
                int(body.get("rows") or 40),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="failed to start terminal") from exc
        return session.info()

    @app.delete("/api/terminals/{terminal_id}")
    async def delete_terminal(terminal_id: str,
                              authorization: str | None = Header(None),
                              x_hook_token: str | None = Header(None)):
        check_token(authorization, x_hook_token)
        session = terminals.get(terminal_id)
        if session is None:
            raise HTTPException(status_code=404, detail="terminal not found")
        terminals.close(session)
        return {"ok": True}

    @app.websocket("/ws/terminals/{terminal_id}")
    async def terminal_ws(websocket: WebSocket, terminal_id: str, token: str = Query("")):
        if token != bridge.token:
            await websocket.close(code=4401)
            return
        session = terminals.get(terminal_id)
        if session is None or not session.alive:
            await websocket.close(code=4404)
            return
        await websocket.accept()
        await terminals.attach(session, websocket)
        try:
            while True:
                message = await websocket.receive()
                if message.get("type") == "websocket.disconnect":
                    break
                text = message.get("text")
                data = message.get("bytes")
                if text:
                    try:
                        payload = json.loads(text)
                    except ValueError:
                        terminals.write(session, text)
                        continue
                    if payload.get("type") == "input":
                        terminals.write(session, str(payload.get("data") or ""))
                    elif payload.get("type") == "resize":
                        terminals.resize(
                            session,
                            int(payload.get("cols") or 120),
                            int(payload.get("rows") or 40),
                        )
                elif data:
                    terminals.write(session, data)
        except WebSocketDisconnect:
            pass
        finally:
            terminals.detach(session, websocket)

    return app, bridge


def main() -> None:
    host = os.environ.get("MACC_HOST", "0.0.0.0")
    port = int(os.environ.get("MACC_PORT", "8700"))
    app, bridge = create_app(host, port)
    bridge.token = _resolve_token()
    _write_bridge_info(port, bridge.token)
    print(f"[macc] token: {bridge.token}")
    print(f"[macc] open: http://{_detect_local_ip()}:{port}/?token={bridge.token}")
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
