# Windows 构建脚本（在 Windows 上执行）
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "../..")

uv sync
uv run --with pyinstaller pyinstaller --noconfirm --clean MACC.spec

Write-Host "[built] dist\MACC\MACC.exe"
Write-Host "安装包：可再用 Inno Setup / NSIS 对 dist\MACC 打包。"