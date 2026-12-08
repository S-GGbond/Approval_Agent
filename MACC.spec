# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置（onedir）。在目标系统上执行：

    pyinstaller --noconfirm --clean MACC.spec

产物：dist/MACC/MACC（Windows 为 dist/MACC/MACC.exe）
"""
from PyInstaller.utils.hooks import collect_submodules

datas = [
    ("backend/app/static", "backend/app/static"),
    ("scripts", "scripts"),
    ("integrations", "integrations"),
]

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
]
hiddenimports += collect_submodules("backend.app")
hiddenimports += collect_submodules("uvicorn")
hiddenimports += collect_submodules("websockets")

a = Analysis(
    ["scripts/macc_app.py"],
    pathex=["."],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MACC",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="MACC",
)