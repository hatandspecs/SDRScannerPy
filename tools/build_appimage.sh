#!/usr/bin/env bash
# build_appimage.sh -- build dist/SDRScannerPy-<arch>.AppImage from this
# checkout. The release workflow (.github/workflows/appimage.yml) runs it
# on each tag; it runs the same way on a Linux machine.
#
# What goes in:
#   usr/                    a conda-forge environment (appimage/environment.yaml):
#                           Python, numpy, scipy, aiohttp, SoapySDR's core and
#                           bindings, ai-edge-litert. No SoapySDR driver modules.
#   usr/share/sdrscannerpy/ the scanner (sdrscannerpy/) and the YAMNet model
#                           (tools/fetch_yamnet.sh, checksummed)
#   AppRun                  appimage/AppRun: points SoapySDR at the computer's
#                           own driver modules, then starts the launcher
#
# What stays out: dsd-neo. --install-desktop (or --install-dsd-neo)
# downloads it from dsd-neo's own release at install time, checksummed
# against the pin in sdrscannerpy/dsd_neo.py. And readline,
# which only Python's interactive prompt uses.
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
# readline: its own files as conda-meta lists them, Python's module that
# links it, and its conda-meta record, so the license index below does not
# list a package the AppImage does not carry.
for meta in "$APPDIR"/usr/conda-meta/readline-*.json; do
    [ -e "$meta" ] || continue
    "$APPDIR/usr/bin/python3" -c 'import json,sys; print("\n".join(json.load(open(sys.argv[1]))["files"]))' "$meta" |
        while IFS= read -r f; do rm -f "$APPDIR/usr/$f"; done
    rm -f "$meta"
done
rm -f "$APPDIR"/usr/lib/python3.*/lib-dynload/readline.*.so
if find "$APPDIR/usr" -type f -name '*.so*' -exec grep -l 'libreadline\.so' {} + 2>/dev/null | grep -q .; then
    echo "something in the environment still links readline:" >&2
    find "$APPDIR/usr" -type f -name '*.so*' -exec grep -l 'libreadline\.so' {} + >&2
    exit 1
fi
find "$APPDIR/usr/lib" -type d -path '*site-packages/*' \( -name tests -o -name testing \) \
     -not -path '*numpy/testing' -prune -exec rm -rf {} +

echo "== the scanner"
mkdir -p "$SHARE"
tar -C "$ROOT" --exclude=__pycache__ --exclude='sdrscannerpy/bin' --exclude='sdrscannerpy/models' \
    --exclude='sdrscannerpy/recordings' -cf - sdrscannerpy | tar -C "$SHARE" -xf -
cp "$ROOT/appimage/self_test.py" "$SHARE/"
echo "$VERSION" > "$SHARE/VERSION"

echo "== the YAMNet model"
"$ROOT/tools/fetch_yamnet.sh" >/dev/null
mkdir -p "$SHARE/sdrscannerpy/models"
cp "$ROOT"/sdrscannerpy/models/{yamnet.tflite,yamnet_class_map.csv,SHA256SUMS} "$SHARE/sdrscannerpy/models/"

echo "== licenses"
mkdir -p "$APPDIR/usr/share/licenses/sdrscannerpy"
cp "$ROOT/LICENSE" "$APPDIR/usr/share/licenses/sdrscannerpy/"
"$APPDIR/usr/bin/python3" "$ROOT/tools/collect_conda_licenses.py" "$APPDIR/usr" "$APPDIR/usr/share/licenses/conda"
DSD="$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' "$ROOT/sdrscannerpy/dsd_neo.py")"
cat > "$APPDIR/usr/share/licenses/sdrscannerpy/THIRD-PARTY.txt" <<EOF
SDRScannerPy is GPL-3.0 (LICENSE). The AppImage also carries:

- YAMNet, Apache-2.0, from MediaPipe and the TensorFlow models repository
  (usr/share/sdrscannerpy/sdrscannerpy/models)
- Python and the conda-forge packages in usr/, each under its own license.
  usr/share/licenses/conda/INDEX.txt lists them with their versions and
  licenses, and each package's license files are in the folder of its name
  beside it.
- ai-edge-litert and what pip installed with it, each with its license in
  its own *.dist-info folder under usr/lib/python3.*/site-packages

The AppImage does not carry dsd-neo, the digital voice decoder. Installing
(--install-desktop or --install-dsd-neo) downloads dsd-neo $DSD from
https://github.com/arancormonk/dsd-neo/releases/tag/$DSD and unpacks it
into the user's own data folder. Its license is dsd-neo's:
https://github.com/arancormonk/dsd-neo/blob/$DSD/LICENSE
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

# Whoever runs the AppImage must read every file in it.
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
