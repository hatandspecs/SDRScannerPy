#!/usr/bin/env bash
# fetch_dsd_neo.sh -- download dsd-neo, the digital voice decoder the
# scanner drives (sdrscannerpy/trunk.py), into a git checkout.
#
# dsd-neo (https://github.com/arancormonk/dsd-neo, GPL-3.0-or-later) is a
# portable AppImage: nothing to build. SDRScannerPy does not distribute
# it; this downloads it from dsd-neo's own release. The version and each
# architecture's SHA-256 are pinned in sdrscannerpy/dsd_neo.py (the
# AppImage's installer uses the same pins); a download that does not
# match is deleted and the script fails. Goes to sdrscannerpy/bin/dsd-neo
# (gitignored).
set -euo pipefail
cd "$(dirname "$0")/../sdrscannerpy"
PINS=dsd_neo.py
VERSION="$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' "$PINS")"
case "$(uname -m)" in
    x86_64|aarch64) ARCH="$(uname -m)" ;;
    *) echo "no dsd-neo AppImage for $(uname -m)" >&2; exit 1 ;;
esac
SHA="$(sed -n "s/^    \"$ARCH\": \"\([0-9a-f]\{64\}\)\",$/\1/p" "$PINS")"
if [ -z "$VERSION" ] || [ -z "$SHA" ]; then
    echo "could not read the pinned version and checksum from $PINS" >&2
    exit 1
fi
NAME="dsd-neo-linux-$ARCH-portable-$VERSION.AppImage"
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
