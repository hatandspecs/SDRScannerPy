#!/usr/bin/env python3
"""dsd-neo, the digital voice decoder the scanner drives (trunk.py), comes
from its own project's GitHub release: https://github.com/arancormonk/dsd-neo.

SDRScannerPy does not distribute it. Installing the AppImage
(`--install-desktop`, or `--install-dsd-neo` alone) downloads the pinned
version below from dsd-neo's release, checks it against the SHA-256
pinned here, and unpacks it into $XDG_DATA_HOME/sdrscannerpy/dsd-neo/,
with a small wrapper that runs it. A git checkout gets it with
tools/fetch_dsd_neo.sh, into sdrscannerpy/bin/ (gitignored). The version
is pinned because the scanner reads dsd-neo's log, whose format changes
between versions. To update, change VERSION and both digests together.

dsd-neo is GPL-3.0-or-later; LICENSE_NOTE below says where its license is.

    python3 dsd_neo.py install      # download, check, unpack; prints where
    python3 dsd_neo.py uninstall
    python3 dsd_neo.py where        # the dsd-neo the scanner would run
"""
import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request

VERSION = "v2.14.1"
SHA256 = {
    "x86_64": "62d6eaf0e6ba36f85c9128d74201ff5659b76a6fa1652d8ceeed6983c6375168",
    "aarch64": "e6e043f932db085a914382f512b02a443f72c5d9c58aac748810acb6244a9943",
}
PROJECT = "https://github.com/arancormonk/dsd-neo"
LICENSE_NOTE = (f"dsd-neo {VERSION} is downloaded from {PROJECT}/releases/tag/{VERSION} and is not "
                f"part of SDRScannerPy. Its license: {PROJECT}/blob/{VERSION}/LICENSE")

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
INSTALL_DIR = os.path.join(DATA, "sdrscannerpy", "dsd-neo")
CHECKOUT_BINARY = os.path.join(HERE, "bin", "dsd-neo")      # tools/fetch_dsd_neo.sh's

# The wrapper beside the unpacked AppDir. An AppImage cannot be mounted
# from inside another without FUSE, so dsd-neo is unpacked. It carries its
# own libraries; the C++ library SDRScannerPy's AppRun may preload for the
# system's SoapySDR modules is not for it.
WRAPPER = """#!/bin/sh
# Written by SDRScannerPy: runs dsd-neo {version}, downloaded from
# {project} and unpacked beside this file.
d="$(dirname "$(readlink -f "$0")")/dsd-neo.AppDir"
if [ -n "${{SDRSCANNERPY_LD_PRELOAD+x}}" ]; then
    if [ -n "${{SDRSCANNERPY_SAVED_LD_PRELOAD:-}}" ]; then
        export LD_PRELOAD="$SDRSCANNERPY_SAVED_LD_PRELOAD"
    else
        unset LD_PRELOAD
    fi
fi
APPDIR="$d" exec "$d/AppRun" "$@"
"""


def arch():
    return platform.machine()


def asset(a=None):
    return f"dsd-neo-linux-{a or arch()}-portable-{VERSION}.AppImage"


def url(a=None):
    return f"{PROJECT}/releases/download/{VERSION}/{asset(a)}"


def installed_binary(folder=INSTALL_DIR):
    return os.path.join(folder, "dsd-neo")


def binary():
    """The dsd-neo the scanner runs: $SDRSCANNERPY_DSD_NEO when set, else a
    checkout's tools/fetch_dsd_neo.sh copy, else the installed one. The
    path is returned whether or not the file exists."""
    if os.environ.get("SDRSCANNERPY_DSD_NEO"):
        return os.environ["SDRSCANNERPY_DSD_NEO"]
    if os.path.isfile(CHECKOUT_BINARY):
        return CHECKOUT_BINARY
    return installed_binary()


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def download(src, dest):
    req = urllib.request.Request(src, headers={"User-Agent": "SDRScannerPy-installer"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as fh:
        shutil.copyfileobj(r, fh)


def install(folder=INSTALL_DIR, fetch=download, a=None, out=print):
    """Download dsd-neo's AppImage from its release, check its SHA-256,
    unpack it into `folder` and write the wrapper. Returns the wrapper's
    path. Raises RuntimeError, leaving any earlier install in place, when
    the architecture has no pinned build, the download fails or the
    checksum does not match."""
    a = a or arch()
    if a not in SHA256:
        raise RuntimeError(f"dsd-neo {VERSION} has no Linux build pinned here for {a}")
    want = installed_binary(folder)
    stamp = os.path.join(folder, "VERSION")
    if os.path.isfile(want) and os.path.isfile(stamp) and open(stamp).read().split() == [VERSION, SHA256[a]]:
        out(f"dsd-neo {VERSION} is already installed: {want}")
        return want
    parent = os.path.dirname(os.path.abspath(folder))
    os.makedirs(parent, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".dsd-neo-", dir=parent) as tmp:
        img = os.path.join(tmp, asset(a))
        out(f"downloading dsd-neo {VERSION} from {url(a)}")
        try:
            fetch(url(a), img)
        except Exception as e:  # noqa: BLE001  (any failure: say what and keep the old install)
            raise RuntimeError(f"could not download {url(a)}: {e}") from e
        got = sha256(img)
        if got != SHA256[a]:
            raise RuntimeError(f"checksum mismatch for {asset(a)}: expected {SHA256[a]}, got {got}; "
                               "nothing installed")
        out(f"SHA-256 verified: {got}")
        os.chmod(img, 0o755)
        r = subprocess.run([img, "--appimage-extract"], cwd=tmp, capture_output=True, text=True,
                           env=dict(os.environ, APPIMAGE_EXTRACT_AND_RUN="1"))
        root = os.path.join(tmp, "squashfs-root")
        if r.returncode != 0 or not os.path.isfile(os.path.join(root, "AppRun")):
            raise RuntimeError(f"could not unpack {asset(a)}: {(r.stdout + r.stderr)[-300:]}")
        new = os.path.join(tmp, "dsd-neo")
        os.makedirs(new)
        os.rename(root, os.path.join(new, "dsd-neo.AppDir"))
        with open(os.path.join(new, "dsd-neo"), "w") as fh:
            fh.write(WRAPPER.format(version=VERSION, project=PROJECT))
        os.chmod(os.path.join(new, "dsd-neo"), 0o755)
        with open(os.path.join(new, "VERSION"), "w") as fh:
            fh.write(f"{VERSION} {SHA256[a]}\n")
        with open(os.path.join(new, "SOURCE.txt"), "w") as fh:
            fh.write(LICENSE_NOTE + "\n")
        # dsd-neo unpacks with 0700 folders.
        for d, dirs, files in os.walk(new):
            for n in dirs:
                p = os.path.join(d, n)
                os.chmod(p, os.stat(p).st_mode | 0o755)
        if os.path.exists(folder):
            shutil.rmtree(folder)
        os.rename(new, folder)
    out(f"installed dsd-neo {VERSION}: {want}")
    return want


def uninstall(folder=INSTALL_DIR, out=print):
    if os.path.isdir(folder):
        shutil.rmtree(folder)
        out(f"removed {folder}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Get dsd-neo from its own release, or remove it")
    ap.add_argument("action", choices=["install", "uninstall", "where"])
    opt = ap.parse_args(argv)
    if opt.action == "where":
        b = binary()
        print(b if os.path.isfile(b) else f"not installed (would be {b})")
        return 0
    if opt.action == "uninstall":
        uninstall()
        return 0
    try:
        install()
    except RuntimeError as e:
        print(f"dsd-neo: {e}", file=sys.stderr)
        print("The scanner runs without it, with digital decoding off.", file=sys.stderr)
        return 1
    print(LICENSE_NOTE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
