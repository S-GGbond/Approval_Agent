"""MACC 本地服务入口：Hook Bridge + 审批网页。

用法：uv run python -m backend.app.main（或 scripts 下的启动脚本）
默认监听 0.0.0.0:8700（手机同网段可访问），所有接口需令牌。
"""
from __future__ import annotations

import os
from pathlib import Path

import uvicorn
from fastapi.responses import FileResponse

from .runtime.hook_bridge import HookBridge

INDEX_FILE = Path(__file__).resolve().parent / "static" / "index.html"


def create_app(host: str = "0.0.0.0", port: int = 8700) -> tuple:
    bridge = HookBridge()
    app = bridge.create_app()

    @app.get("/", include_in_schema=False)
    async def index():
        return FileResponse(INDEX_FILE)

    return app, bridge


def main() -> None:
    host = os.environ.get("MACC_HOST", "0.0.0.0")
    port = int(os.environ.get("MACC_PORT", "8700"))
    app, bridge = create_app(host, port)
    if os.environ.get("MACC_TOKEN"):
        bridge.token = os.environ["MACC_TOKEN"]
    print(f"[macc] token: {bridge.token}")
    print(f"[macc] open: http://<host-ip>:{port}/?token={bridge.token}")
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()