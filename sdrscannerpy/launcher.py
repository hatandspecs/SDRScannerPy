#!/usr/bin/env python3
"""SDRScannerPy as a desktop app: the scanner page in a window of its own.

    python sdrscannerpy/launcher.py                          # the radio
    python sdrscannerpy/launcher.py --source sim             # simulated stations, no radio

Starts scanner_server.py, opens the page as a Chrome or Chromium app
window (no tabs or address bar, its own taskbar entry), and stops the
server when that window closes, which closes the radio. Closing the
window is the way to quit; Ctrl-C here does the same.

The window has its own browser profile, so it runs as its own browser
process: that is what lets the launcher wait for it to close. The profile
also keeps the window's size and position between runs.

- A scanner already serving the port, with its window open: the launcher
  asks that window to come forward and exits, so a second start never
  makes a second window. With no window open on it, the launcher opens
  one and leaves that server alone.
- No Chrome or Chromium: the page opens in the default browser, and the
  server runs until Ctrl-C here (its radio turns off 10 s after the last
  page closes).
- Without a terminal (started from the desktop icon), the server's output
  goes to a log file, printed below with --help.

SDRSCANNERPY_BROWSER names a browser command to use instead of the search
below (the tests point it at a stand-in).
"""
import argparse
import fcntl
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request

import paths

HERE = os.path.dirname(os.path.abspath(__file__))
APP = "SDRScannerPy"
STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                     "sdrscannerpy")
BROWSERS = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
            "microsoft-edge", "brave-browser")
PAGE_MARK = b"<title>sdrscannerpy"     # scanner.html, compared lowercased


def find_browser():
    env = os.environ.get("SDRSCANNERPY_BROWSER")
    if env:
        return env
    return next((p for p in map(shutil.which, BROWSERS) if p), None)


def port_open(port):
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def is_scanner(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as r:
            return PAGE_MARK in r.read(4096).lower()
    except OSError:
        return False


def raise_window(port):
    """Ask a running scanner's open pages to come forward. The number of
    pages open, or 0 when none is (or the scanner is too old to say)."""
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/raise", data=b"", method="POST")
        with urllib.request.urlopen(req, timeout=2) as r:
            return int(json.load(r).get("pages", 0))
    except (OSError, ValueError):
        return 0


def tell_already_open(port):
    """Bring the running scanner's window forward, and say so where a
    double-click can see it: a desktop notification when notify-send is
    there (a desktop may flag the window rather than raise it)."""
    msg = f"{APP} is already open; switch to its window"
    print(f"{APP}: already running on port {port}, in its window; brought that window forward")
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "-a", APP, "-i", "sdrscannerpy", APP, msg],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def hold_lock(state=STATE):
    """One launcher at a time per user: an open file under an exclusive
    lock, held until this process exits (the kernel drops it then, even on
    a crash). None when another launcher holds it."""
    fh = open(os.path.join(state, "launcher.lock"), "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        return None
    return fh


def data_folder(server_args, state=STATE):
    """The scanner's data folder: --data-dir passed on to the server, else
    the one chosen on the page, else ~/sdrscannerpy."""
    for i, a in enumerate(server_args):
        if a == "--data-dir" and i + 1 < len(server_args):
            return os.path.abspath(os.path.expanduser(server_args[i + 1]))
        if a.startswith("--data-dir="):
            return os.path.abspath(os.path.expanduser(a.split("=", 1)[1]))
    return paths.data_dir(state)


def set_dialog_folder(profile, folder):
    """Open the window's file dialogs in the data folder: Load (the open
    dialog), Export (a download, asked where to save) and any other save.
    The browser reads its preferences only at start and remembers the last
    folder used, so this is written before each launch and the window
    starts in the data folder every time. Skipped while a browser holds the
    profile, which would write its own copy over this one on exit."""
    if not os.path.isdir(folder) or os.path.lexists(os.path.join(profile, "SingletonLock")):
        return False
    path = os.path.join(profile, "Default", "Preferences")
    try:
        with open(path) as fh:
            prefs = json.load(fh)
        if not isinstance(prefs, dict):
            prefs = {}
    except (OSError, ValueError):
        prefs = {}
    prefs.setdefault("download", {}).update(default_directory=folder, prompt_for_download=True,
                                            directory_upgrade=True)
    prefs.setdefault("savefile", {})["default_directory"] = folder
    prefs.setdefault("selectfile", {})["last_directory"] = folder
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(prefs, fh)
    os.replace(tmp, path)
    return True


def stop(p, sig=signal.SIGTERM, timeout=10):
    """Stop a child: sig first (the server closes the radio on SIGTERM),
    then kill if it does not go."""
    if p is None or p.poll() is not None:
        return
    p.send_signal(sig)
    try:
        p.wait(timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Open the scanner in its own window; closing the window stops it.",
        epilog=f"Server log when started without a terminal: {STATE}/server.log")
    ap.add_argument("--source", choices=["soapy", "sim"], default="soapy")
    ap.add_argument("--port", type=int, default=8074)
    ap.add_argument("--radio", choices=["rspduo", "rtlsdr"], default=None,
                    help="choose this kind of radio at start; without it, the radio "
                         "is chosen on the page")
    # Every check is on the page's Signal chain now; the flags are kept so
    # older commands and menu entries still start.
    ap.add_argument("--experimental", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--experimental-classify", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--server-arg", action="append", default=[], metavar="ARG",
                    help="passed on to scanner_server.py (repeatable)")
    opt = ap.parse_args(argv)
    url = f"http://127.0.0.1:{opt.port}/"
    os.makedirs(STATE, exist_ok=True)

    # Another launcher already owns the window, or is still opening it
    # (two double-clicks in a row): bring it forward and stop here.
    lock = hold_lock()
    if lock is None:
        end = time.monotonic() + 30
        while not raise_window(opt.port) and time.monotonic() < end:
            time.sleep(0.5)
        tell_already_open(opt.port)
        return 0

    server = None
    if port_open(opt.port):
        if not is_scanner(opt.port):
            sys.exit(f"port {opt.port} is in use by something other than the scanner; "
                     f"try --port")
        if raise_window(opt.port):
            tell_already_open(opt.port)
            return 0
        print(f"{APP}: a scanner is already running on port {opt.port}; opening a window on it")
    else:
        # A terminal sees the server's output; a desktop launch logs it.
        if not sys.stdout.isatty():
            paths.rotate(os.path.join(STATE, "server.log"), 10 << 20)
        out = None if sys.stdout.isatty() else open(os.path.join(STATE, "server.log"), "a")
        server = subprocess.Popen(
            [sys.executable, os.path.join(HERE, "scanner_server.py"), "--source", opt.source,
             "--port", str(opt.port), *(["--radio", opt.radio] if opt.radio else []),
             *(["--experimental"] if opt.experimental else []),
             *(["--experimental-classify"] if opt.experimental_classify else []),
             *opt.server_arg],
            # The state folder, not this one: run from the AppImage, this
            # folder is read-only, and dsd-neo starts in the server's folder.
            cwd=STATE, stdout=out, stderr=subprocess.STDOUT,
            env=dict(os.environ, PYTHONUNBUFFERED="1"))

    browser = None

    def quit_(signum, frame):
        # Only unwind: this can interrupt browser.wait(), and waiting on the
        # same process from here deadlocks on its wait lock. The finally
        # below stops the window and the server.
        raise SystemExit(0)

    for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(s, quit_)

    try:
        end = time.monotonic() + 60            # the radio can take a while to open
        while not port_open(opt.port):
            if server is not None and server.poll() is not None:
                sys.exit(f"{APP}: the server stopped before it was ready "
                         f"(exit {server.returncode}); see its output above or "
                         f"{STATE}/server.log")
            if time.monotonic() > end:
                sys.exit(f"{APP}: the server did not start listening in 60 s")
            time.sleep(0.2)

        exe = find_browser()
        if exe is None:
            print(f"{APP}: no Chrome or Chromium found; opening the default browser. "
                  f"Ctrl-C here stops the scanner.")
            subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            if server is not None:
                server.wait()
            return 0

        profile = os.path.join(STATE, "browser-profile")
        set_dialog_folder(profile, data_folder(opt.server_arg))
        browser = subprocess.Popen(
            [exe, f"--app={url}", f"--user-data-dir={profile}", f"--class={APP}",
             "--no-first-run", "--no-default-browser-check"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        t0 = time.monotonic()
        browser.wait()
        if time.monotonic() - t0 < 2 and server is not None:
            # A window on this profile was already open: the browser handed
            # the page to it and returned. That window's launcher owns the
            # server; this one keeps its own until Ctrl-C.
            print(f"{APP}: the page opened in a window that was already running; "
                  f"Ctrl-C here stops this server")
            server.wait()
    finally:
        stop(browser)
        stop(server)
    return 0


if __name__ == "__main__":
    sys.exit(main())
