#!/usr/bin/env bash
# fetch_dsd_neo.sh -- download dsd-neo, the trunked-radio decoder the
# scanner's trunking mode drives (sdrscannerpy/trunk.py).
#
# dsd-neo (https://github.com/arancormonk/dsd-neo, GPL-3.0) is a portable
# AppImage: nothing to build. The version and each architecture's SHA-256
# are pinned here, from the GitHub release's published asset digests; a
# download that does not match is deleted and the script fails. Goes to
# sdrscannerpy/bin/dsd-neo (gitignored). To update, change VERSION and both
# digests together.
set -euo pipefail
VERSION=v2.14.1
case "$(uname -m)" in
    x86_64)  ARCH=x86_64;  SHA=62d6eaf0e6ba36f85c9128d74201ff5659b76a6fa1652d8ceeed6983c6375168 ;;
    aarch64) ARCH=aarch64; SHA=e6e043f932db085a914382f512b02a443f72c5d9c58aac748810acb6244a9943 ;;
    *) echo "no dsd-neo AppImage for $(uname -m)" >&2; exit 1 ;;
esac
NAME="dsd-neo-linux-$ARCH-portable-$VERSION.AppImage"
cd "$(dirname "$0")/../sdrscannerpy"
mkdir -p bin
if ! echo "$SHA  bin/dsd-neo" | sha256sum -c --status 2>/dev/null; then
    curl -fsSL --retry 3 -o bin/dsd-neo.part \
        "https://github.com/arancormonk/dsd-neo/releases/download/$VERSION/$NAME"
    if ! echo "$SHA  bin/dsd-neo.part" | sha256sum -c --status; then
        rm -f bin/dsd-neo.part
        echo "checksum mismatch for $NAME; nothing installed" >&2
        exit 1
    fi
    mv bin/dsd-neo.part bin/dsd-neo
    chmod +x bin/dsd-neo
fi
echo "dsd-neo $VERSION ($ARCH), SHA-256 verified: $(pwd)/bin/dsd-neo"
