#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

VERSION=0.1.0
ROOT="$(pwd)"
DEB="dist/macc_${VERSION}_amd64"
rm -rf "$DEB"
mkdir -p "$DEB/DEBIAN" "$DEB/opt/macc" "$DEB/usr/bin" "$DEB/usr/share/applications"

cp -a dist/MACC/. "$DEB/opt/macc/"
cat > "$DEB/opt/macc/launch.sh" <<'SH'
#!/usr/bin/env bash
exec "$(dirname "$0")/MACC" "$@"
SH
chmod +x "$DEB/opt/macc/launch.sh"

cat > "$DEB/usr/bin/macc" <<'SH'
#!/usr/bin/env bash
exec /opt/macc/launch.sh "$@"
SH
chmod 755 "$DEB/usr/bin/macc"

cat > "$DEB/usr/share/applications/macc.desktop" <<'DSK'
[Desktop Entry]
Type=Application
Name=MACC
Comment=Multi-Agent Approval Center
Exec=macc
Terminal=true
Categories=Development;Utility;
DSK

cat > "$DEB/DEBIAN/control" <<CTL
Package: macc
Version: $VERSION
Section: utils
Priority: optional
Architecture: amd64
Maintainer: S-GGbond
Description: MACC Multi-Agent Approval Center
 Aggregates approvals from Codex, CodeBuddy, Claude Code and OpenCode.
CTL

dpkg-deb --build --root-owner-group "$DEB"
tar -C dist/MACC -czf "dist/macc-linux-amd64-${VERSION}.tar.gz" .
echo "[deb] $DEB.deb"
echo "[tar] dist/macc-linux-amd64-${VERSION}.tar.gz"