#!/usr/bin/env bash
# build_appimage.sh -- build dist/SDRScannerPy-<arch>.AppImage from this
# checkout. The release workflow (.github/workflows/appimage.yml) runs it
# on each tag; it runs the same way on a Linux machine.
#
# What goes in:
#   usr/                    a conda-forge environment (appimage/environment.yaml):
#                           Python, numpy, scipy, aiohttp, SoapySDR's core and
#                           bindings, ai-edge-litert. No SoapySDR driver modules.
#   usr/share/sdrscannerpy/ the scanner (sdrscannerpy/), the YAMNet model, and
#                           dsd-neo unpacked (tools/fetch_*.sh, both checksummed)
#   AppRun                  appimage/AppRun: points SoapySDR at the computer's
#                           own driver modules, then starts the launcher
#
# Needs micromamba or conda, curl, and network access. appimagetool is
# downloaded unless APPIMAGETOOL names one. VERSION defaults to
# `git describe`.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ARCH="$(uname -m)"
VERSION="${VERSION:-$(git -C "$ROOT" describe --tags --always --dirty 2>/dev/null || echo dev)}"
BUILD="$ROOT/build/appimage"
APPDIR="$BUILD/SDRScannerPy.AppDir"
OUT="$ROOT/dist/SDRScannerPy-$ARCH.AppImage"
SHARE="$APPDIR/usr/share/sdrscannerpy"
rm -rf "$APPDIR"
mkdir -p "$BUILD" "$ROOT/dist"

echo "== Python environment"
if command -v micromamba >/dev/null; then
    micromamba create -y -q -p "$APPDIR/usr" -f "$ROOT/appimage/environment.yaml"
elif command -v conda >/dev/null; then
    conda env create -q -p "$APPDIR/usr" -f "$ROOT/appimage/environment.yaml"
else
    echo "needs micromamba or conda" >&2
    exit 1
fi
if compgen -G "$APPDIR/usr/lib/SoapySDR/modules*/*" >/dev/null; then
    echo "the environment brought SoapySDR driver modules; the AppImage ships none:" >&2
    ls "$APPDIR"/usr/lib/SoapySDR/modules*/ >&2
    exit 1
fi
# What only building against the environment needs.
rm -rf "$APPDIR"/usr/{include,man,conda-meta/history} "$APPDIR"/usr/share/{doc,man,info,gtk-doc} \
       "$APPDIR"/usr/lib/{pkgconfig,cmake} "$APPDIR"/usr/lib/python3.*/test
find "$APPDIR/usr/lib" -name '*.a' -delete
find "$APPDIR/usr/lib" -type d -path '*site-packages/*' \( -name tests -o -name testing \) \
     -not -path '*numpy/testing' -prune -exec rm -rf {} +

echo "== the scanner"
mkdir -p "$SHARE"
tar -C "$ROOT" --exclude=__pycache__ --exclude='sdrscannerpy/bin' --exclude='sdrscannerpy/models' \
    --exclude='sdrscannerpy/recordings' -cf - sdrscannerpy | tar -C "$SHARE" -xf -
cp "$ROOT/appimage/self_test.py" "$SHARE/"
echo "$VERSION" > "$SHARE/VERSION"

echo "== the YAMNet model and dsd-neo"
"$ROOT/tools/fetch_yamnet.sh" >/dev/null
"$ROOT/tools/fetch_dsd_neo.sh"
mkdir -p "$SHARE/sdrscannerpy/models" "$SHARE/sdrscannerpy/bin"
cp "$ROOT"/sdrscannerpy/models/{yamnet.tflite,yamnet_class_map.csv,SHA256SUMS} "$SHARE/sdrscannerpy/models/"
(cd "$BUILD" && rm -rf squashfs-root && "$ROOT/sdrscannerpy/bin/dsd-neo" --appimage-extract >/dev/null)
mv "$BUILD/squashfs-root" "$SHARE/sdrscannerpy/bin/dsd-neo.AppDir"
install -m 755 "$ROOT/appimage/dsd-neo" "$SHARE/sdrscannerpy/bin/dsd-neo"

echo "== licenses"
mkdir -p "$APPDIR/usr/share/licenses/sdrscannerpy"
cp "$ROOT/LICENSE" "$APPDIR/usr/share/licenses/sdrscannerpy/"
DSD="$(sed -n 's/^VERSION=//p' "$ROOT/tools/fetch_dsd_neo.sh")"
cat > "$APPDIR/usr/share/licenses/sdrscannerpy/THIRD-PARTY.txt" <<EOF
SDRScannerPy is GPL-3.0 (LICENSE). The AppImage also carries:

- dsd-neo $DSD, GPL-3.0, https://github.com/arancormonk/dsd-neo
  (usr/share/sdrscannerpy/sdrscannerpy/bin/dsd-neo.AppDir). Its source
  for this version is attached to the same GitHub release as this
  AppImage, and is at https://github.com/arancormonk/dsd-neo/tree/$DSD
- YAMNet, Apache-2.0, from MediaPipe and the TensorFlow models repository
  (usr/share/sdrscannerpy/sdrscannerpy/models)
- Python and the conda-forge packages in usr/, each under its own license;
  usr/conda-meta lists them, and each package's license files are under
  usr/ as conda-forge installs them
EOF

echo "== precompile"
"$APPDIR/usr/bin/python3" -m compileall -q "$SHARE/sdrscannerpy" "$SHARE/self_test.py" >/dev/null

echo "== AppDir top"
install -m 755 "$ROOT/appimage/AppRun" "$APPDIR/AppRun"
cp "$ROOT/appimage/sdrscannerpy.desktop" "$APPDIR/"
cp "$ROOT/sdrscannerpy/icons/sdrscannerpy.svg" "$APPDIR/"
# .DirIcon must be a PNG (appimagetool warns it will refuse anything
# else): appimage/sdrscannerpy.png, the SVG rendered at 256 px.
cp "$ROOT/appimage/sdrscannerpy.png" "$APPDIR/"
ln -sf sdrscannerpy.png "$APPDIR/.DirIcon"

# dsd-neo unpacks with 0700 folders; whoever runs the AppImage must read them.
chmod -R a+rX "$APPDIR"

echo "== appimagetool"
TOOL="${APPIMAGETOOL:-$BUILD/appimagetool-$ARCH.AppImage}"
if [ ! -x "$TOOL" ]; then
    curl -fsSL --retry 3 -o "$TOOL" \
        "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$ARCH.AppImage"
    chmod +x "$TOOL"
fi
rm -f "$OUT" "$OUT.zsync"
(cd "$ROOT/dist" && ARCH="$ARCH" VERSION="$VERSION" APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" -n \
    -u "gh-releases-zsync|hatandspecs|SDRScannerPy|latest|SDRScannerPy-$ARCH.AppImage.zsync" \
    "$APPDIR" "$OUT")
ls -l "$OUT"
