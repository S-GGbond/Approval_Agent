#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

uv sync
uv run --with pyinstaller pyinstaller --noconfirm --clean --windowed --name MACC MACC.spec 2>/dev/null \
  || uv run --with pyinstaller pyinstaller --noconfirm --clean MACC.spec

echo "[built] dist/MACC.app 或 dist/MACC"
echo "安装包：可用 hdiutil 生成 .dmg："
echo "  hdiutil create -volname MACC -srcfolder dist/MACC.app -ov -format UDZO dist/MACC.dmg"