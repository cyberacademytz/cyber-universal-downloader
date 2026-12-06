#!/usr/bin/env bash
# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

# Builds cud_installer.deb  ->  install with:  sudo apt install ./cud_installer.deb
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
APP=io.github.cud.CyberUniversalDownloader
VERSION=$(python3 -c "import re;print(re.search(r'__version__ = \"(.+?)\"',open('src/cud/__init__.py').read()).group(1))")
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
PKG="$STAGE/pkg"

install -d "$PKG/DEBIAN" "$PKG/usr/bin" "$PKG/usr/lib/python3/dist-packages" \
  "$PKG/usr/share/applications" "$PKG/usr/share/metainfo" "$PKG/usr/share/doc/cud"

# python package (without caches)
cp -r src/cud "$PKG/usr/lib/python3/dist-packages/cud"
find "$PKG" -name __pycache__ -type d -prune -exec rm -rf {} +
rm -rf "$PKG/usr/lib/python3/dist-packages/cud/gui/assets/icons"   # icons go to the system theme

# launcher
cat > "$PKG/usr/bin/cud" <<'LAUNCH'
#!/usr/bin/python3
import sys
from cud.cli import main
raise SystemExit(main())
LAUNCH
chmod 755 "$PKG/usr/bin/cud"

# icons (hicolor theme), desktop entry, metadata, docs
for size in 48 64 128 256 512; do
  install -Dm644 "src/cud/gui/assets/icons/hicolor/${size}x${size}/apps/$APP.png" \
    "$PKG/usr/share/icons/hicolor/${size}x${size}/apps/$APP.png"
done
install -m644 "data/$APP.desktop" "$PKG/usr/share/applications/"
install -m644 "data/$APP.metainfo.xml" "$PKG/usr/share/metainfo/"
install -m644 LICENSE "$PKG/usr/share/doc/cud/copyright"
install -m644 README.md "$PKG/usr/share/doc/cud/README.md"

SIZE=$(du -sk "$PKG" | cut -f1)
cat > "$PKG/DEBIAN/control" <<CONTROL
Package: cud
Version: $VERSION
Section: net
Priority: optional
Architecture: all
Installed-Size: $SIZE
Depends: python3 (>= 3.11), python3-gi, gir1.2-gtk-4.0, aria2
Recommends: yt-dlp, httrack, python3-keyring, xdg-utils
Suggests: gallery-dl
Maintainer: www.tca.ac.tz <info@tca.ac.tz>
Homepage: https://www.tca.ac.tz
Description: Cyber Universal Downloader - universal download manager
 Download files, videos, torrents and whole websites with a modern GTK 4
 interface, a queue, history and a "cud" command line. Uses yt-dlp, aria2,
 HTTrack and a built-in adaptive website crawler.
CONTROL

cat > "$PKG/DEBIAN/postinst" <<'POST'
#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
  command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
  command -v py3compile >/dev/null 2>&1 && py3compile -p cud /usr/lib/python3/dist-packages/cud || true
fi
exit 0
POST
cat > "$PKG/DEBIAN/prerm" <<'PRERM'
#!/bin/sh
set -e
command -v py3clean >/dev/null 2>&1 && py3clean -p cud || true
exit 0
PRERM
cat > "$PKG/DEBIAN/postrm" <<'POSTRM'
#!/bin/sh
set -e
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
exit 0
POSTRM
chmod 755 "$PKG"/DEBIAN/postinst "$PKG"/DEBIAN/prerm "$PKG"/DEBIAN/postrm

(cd "$PKG" && find . -type f ! -path './DEBIAN/*' -exec md5sum {} + | sed 's|\./||' > DEBIAN/md5sums)
OUT="${1:-$ROOT/dist/cud_installer.deb}"
mkdir -p "$(dirname "$OUT")"
dpkg-deb --root-owner-group --build "$PKG" "$OUT" >/dev/null
echo "Built $OUT"
