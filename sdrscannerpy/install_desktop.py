#!/usr/bin/env python3
"""Put SDRScannerPy in the desktop's application menu, with its icon, and on
the PATH as the command `sdrscannerpy`. Per user: nothing needs root.

    ~/.conda/envs/sdrplay_rspduo/bin/python sdrscannerpy/install_desktop.py           # install
    ~/.conda/envs/sdrplay_rspduo/bin/python sdrscannerpy/install_desktop.py --uninstall  # remove

Run it with the Python the scanner runs in: the command and the menu entry
start the launcher with that interpreter. Re-run it after moving the
repository or changing environments. Run from the AppImage
(`SDRScannerPy-x86_64.AppImage --install-desktop`), they start the
AppImage file instead; run it again after moving or renaming that file. The menu entry follows the
freedesktop.org standards, so GNOME, KDE, Xfce and others pick it up.

Writes (XDG_DATA_HOME defaults to ~/.local/share):
  ~/.local/bin/sdrscannerpy
  $XDG_DATA_HOME/applications/sdrscannerpy.desktop
  $XDG_DATA_HOME/icons/hicolor/scalable/apps/sdrscannerpy.svg

From the AppImage it also downloads dsd-neo from dsd-neo's own GitHub
release into $XDG_DATA_HOME/sdrscannerpy/dsd-neo/ (dsd_neo.py), since
SDRScannerPy does not distribute it. A failed download leaves the rest
installed; `--install-dsd-neo` tries again. A checkout gets dsd-neo with
tools/fetch_dsd_neo.sh instead.
"""
import argparse
import os
import shutil
import subprocess
import sys

import dsd_neo

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
BIN = os.environ.get("SDRSCANNERPY_BIN_DIR") or os.path.expanduser("~/.local/bin")
FILES = dict(
    command=os.path.join(BIN, "sdrscannerpy"),
    desktop=os.path.join(DATA, "applications", "sdrscannerpy.desktop"),
    icon=os.path.join(DATA, "icons", "hicolor", "scalable", "apps", "sdrscannerpy.svg"),
)


def desktop_entry(command):
    return f"""[Desktop Entry]
Type=Application
Name=SDRScannerPy
GenericName=Radio scanner
Comment=Band scanner for software-defined radios; closing the window stops it
Exec={command}
Icon=sdrscannerpy
Terminal=false
Categories=AudioVideo;Audio;HamRadio;
Keywords=SDR;scanner;radio;RSPduo;
StartupWMClass=SDRScannerPy
"""


def refresh():
    """Let the menu and icon caches notice; harmless when the tools are absent."""
    for cmd in (["update-desktop-database", os.path.dirname(FILES["desktop"])],
                ["gtk-update-icon-cache", "-q", "-t", os.path.join(DATA, "icons", "hicolor")]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def command_script(appimage=None):
    """The `sdrscannerpy` command. From the AppImage it starts the AppImage
    file (its mount point changes every run); otherwise this interpreter
    and this checkout's launcher."""
    if appimage:
        return (f'#!/bin/sh\n# Written by SDRScannerPy --install-desktop\n'
                f'exec "{appimage}" "$@"\n')
    return (f'#!/bin/sh\n# Written by {os.path.join(HERE, "install_desktop.py")}\n'
            f'exec "{sys.executable}" "{os.path.join(HERE, "launcher.py")}" "$@"\n')


def install():
    for p in FILES.values():
        os.makedirs(os.path.dirname(p), exist_ok=True)
    appimage = os.environ.get("APPIMAGE")
    with open(FILES["command"], "w") as fh:
        fh.write(command_script(appimage))
    os.chmod(FILES["command"], 0o755)
    with open(FILES["desktop"], "w") as fh:
        fh.write(desktop_entry(FILES["command"]))
    shutil.copyfile(os.path.join(HERE, "icons", "sdrscannerpy.svg"), FILES["icon"])
    refresh()
    for p in FILES.values():
        print(f"wrote {p}")
    print(f"AppImage: {appimage}" if appimage else f"Python: {sys.executable}")
    if BIN not in os.environ.get("PATH", "").split(os.pathsep):
        print(f"note: {BIN} is not on PATH; the menu entry works regardless")
    if appimage:
        try:
            dsd_neo.install()
            print(dsd_neo.LICENSE_NOTE)
        except RuntimeError as e:
            print(f"dsd-neo: {e}")
            print("The scanner runs without it, with digital decoding off. To try again: "
                  f"{appimage} --install-dsd-neo")
    elif not os.path.isfile(dsd_neo.binary()):
        print("dsd-neo, for digital decoding: run tools/fetch_dsd_neo.sh")


def uninstall():
    for p in FILES.values():
        if os.path.exists(p):
            os.remove(p)
            print(f"removed {p}")
    dsd_neo.uninstall()
    refresh()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Add or remove SDRScannerPy's menu entry and command")
    ap.add_argument("--uninstall", action="store_true")
    opt = ap.parse_args(argv)
    uninstall() if opt.uninstall else install()


if __name__ == "__main__":
    main()
