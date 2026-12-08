"""MACC 桌面/打包入口：启动本地服务并按需打开浏览器。

开发：`python scripts/macc_app.py`
打包后：双击可执行（PyInstaller onedir）即可启动。
"""
from __future__ import annotations

import os
import threading
import webbrowser

import uvicorn

from backend.app.main import create_app, _detect_local_ip, _resolve_token, _write_bridge_info


def main() -> None:
    host = os.environ.get("MACC_HOST", "0.0.0.0")
    port = int(os.environ.get("MACC_PORT", "8700"))
    app, bridge = create_app(host, port)
    bridge.token = _resolve_token()
    _write_bridge_info(port, bridge.token)
    url = f"http://{_detect_local_ip()}:{port}/?token={bridge.token}"
    print(f"[macc] token: {bridge.token}", flush=True)
    print(f"[macc] open: {url}", flush=True)
    if os.environ.get("MACC_NO_BROWSER") != "1":
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()