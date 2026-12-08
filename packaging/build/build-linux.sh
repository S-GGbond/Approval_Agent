#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

uv sync
uv run --with pyinstaller pyinstaller --noconfirm --clean MACC.spec
bash packaging/linux/build-deb.sh
echo "[built] dist/MACC"