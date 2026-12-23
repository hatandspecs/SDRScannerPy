"""The desktop launcher and the menu entry, on the simulator. A stand-in
browser (a script that records its arguments and sleeps) replaces Chrome,
so no window opens. No hardware.

    cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python -m pytest -q tests/test_launcher.py
"""
import os
import shutil
import signal
import socket
import subprocess
import sys
import time

import pytest

HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sdrscannerpy")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def listening(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


@pytest.fixture
def env(tmp_path):
    """A stand-in browser and private state, data and bin folders."""
    stub = tmp_path / "browser"
    stub.write_text('#!/bin/sh\necho "$@" >> "$STUB_ARGS"\nexec sleep "${STUB_SLEEP:-3}"\n')
    stub.chmod(0o755)
    # A stand-in notify-send first on the PATH, so a test that starts a
    # second instance never puts a notification on the real desktop.
    bindir = tmp_path / "stubbin"
    bindir.mkdir()
    (bindir / "notify-send").write_text('#!/bin/sh\necho "$@" >> "$STUB_NOTES"\n')
    (bindir / "notify-send").chmod(0o755)
    e = dict(os.environ, PATH=f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}",
             STUB_NOTES=str(tmp_path / "notes"),
             SDRSCANNERPY_BROWSER=str(stub), STUB_ARGS=str(tmp_path / "args"),
             XDG_STATE_HOME=str(tmp_path / "state"), XDG_DATA_HOME=str(tmp_path / "data"),
             SDRSCANNERPY_BIN_DIR=str(tmp_path / "bin"), PYTHONUNBUFFERED="1")
    return e, tmp_path


def launch(e, port, *extra):
    return subprocess.Popen([sys.executable, "launcher.py", "--source", "sim", "--port", str(port),
                             *extra], cwd=HERE, env=e, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)


def wait_for(path, timeout=60):
    end = time.monotonic() + timeout
    while not path.exists():
        assert time.monotonic() < end, f"{path} never appeared"
        time.sleep(0.2)


def server_log(tmp):
    p = tmp / "state" / "sdrscannerpy" / "server.log"
    return p.read_text() if p.exists() else ""


def test_closing_the_window_stops_the_server_and_closes_the_radio(env):
    e, tmp = env
    port = free_port()
    p = launch(e, port)
    try:
        out, _ = p.communicate(timeout=90)
    finally:
        if p.poll() is None:
            p.kill()
    args = (tmp / "args").read_text()
    assert p.returncode == 0, out
    assert f"--app=http://127.0.0.1:{port}/" in args
    assert f"--user-data-dir={tmp}/state/sdrscannerpy/browser-profile" in args
    assert "--class=SDRScannerPy" in args
    assert "radio: closed" in server_log(tmp), server_log(tmp)
    assert not listening(port)


def test_stopping_the_launcher_stops_the_window_and_the_server(env):
    e, tmp = env
    e["STUB_SLEEP"] = "120"
    port = free_port()
    p = launch(e, port)
    try:
        wait_for(tmp / "args")                    # the window is open
        t = time.monotonic()
        p.send_signal(signal.SIGTERM)
        p.wait(20)
        took = time.monotonic() - t
    finally:
        if p.poll() is None:
            p.kill()
    assert p.returncode == 0
    assert took < 10
    assert "radio: closed" in server_log(tmp), server_log(tmp)
    assert not listening(port)
    stray = subprocess.run(["pgrep", "-f", f"[s]leep 120"], capture_output=True, text=True)
    assert stray.stdout == "", "the stand-in browser was left running"


def test_a_running_scanner_gets_a_window_and_is_left_alone(env):
    e, tmp = env
    port = free_port()
    srv = subprocess.Popen([sys.executable, "scanner_server.py", "--source", "sim", "--port",
                            str(port)], cwd=HERE, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
    try:
        end = time.monotonic() + 60
        while not listening(port):
            assert time.monotonic() < end, "server never listened"
            time.sleep(0.2)
        p = launch(e, port)
        out, _ = p.communicate(timeout=60)
        assert p.returncode == 0, out
        assert "already running" in out
        assert srv.poll() is None and listening(port), "the existing server was stopped"
    finally:
        srv.send_signal(signal.SIGINT)
        srv.wait(20)


def test_a_second_start_opens_no_second_window(env):
    """Two starts in a row (a double double-click): the second finds the
    first launcher holding the lock, and exits without a window."""
    e, tmp = env
    e["STUB_SLEEP"] = "120"
    port = free_port()
    first = launch(e, port)
    try:
        wait_for(tmp / "args")
        second = launch(e, port)
        out, _ = second.communicate(timeout=60)
        assert second.returncode == 0, out
        assert "already running" in out
        assert len((tmp / "args").read_text().splitlines()) == 1, "a second window was opened"
        assert "already open" in (tmp / "notes").read_text(), "no notification was shown"
        assert first.poll() is None, "the first launcher stopped"
    finally:
        first.send_signal(signal.SIGTERM)
        first.wait(20)


def test_a_scanner_with_a_page_open_is_raised_not_given_another_window(env):
    import asyncio
    import threading

    import aiohttp
    e, tmp = env
    port = free_port()
    srv = subprocess.Popen([sys.executable, "scanner_server.py", "--source", "sim", "--port",
                            str(port)], cwd=HERE, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
    got, ready, done = [], threading.Event(), threading.Event()

    async def page():
        async with aiohttp.ClientSession() as s, s.ws_connect(f"http://127.0.0.1:{port}/ws") as ws:
            ready.set()
            while not done.is_set():
                try:
                    m = await ws.receive(timeout=0.5)
                except asyncio.TimeoutError:
                    continue
                if m.type == aiohttp.WSMsgType.TEXT and '"raise"' in m.data:
                    got.append(m.data)
                elif m.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                    return

    t = threading.Thread(target=lambda: asyncio.run(page()), daemon=True)
    try:
        end = time.monotonic() + 60
        while not listening(port):
            assert time.monotonic() < end, "server never listened"
            time.sleep(0.2)
        t.start()
        assert ready.wait(20), "the stand-in page never connected"
        p = launch(e, port)
        out, _ = p.communicate(timeout=60)
        assert p.returncode == 0, out
        assert "brought that window forward" in out
        assert not (tmp / "args").exists(), "a window was opened"
        end = time.monotonic() + 10
        while not got and time.monotonic() < end:
            time.sleep(0.1)
        assert got, "the open page was not asked to come forward"
    finally:
        done.set()
        srv.send_signal(signal.SIGINT)
        srv.wait(20)


def test_a_port_held_by_something_else_is_refused(env):
    e, tmp = env
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        p = launch(e, port)
        out, _ = p.communicate(timeout=30)
    assert p.returncode != 0
    assert "something other than the scanner" in out
    assert not (tmp / "args").exists(), "a window opened anyway"


def test_menu_entry_installs_validates_and_uninstalls(env):
    e, tmp = env
    r = subprocess.run([sys.executable, "install_desktop.py"], cwd=HERE, env=e,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    desktop = tmp / "data" / "applications" / "sdrscannerpy.desktop"
    command = tmp / "bin" / "sdrscannerpy"
    icon = tmp / "data" / "icons" / "hicolor" / "scalable" / "apps" / "sdrscannerpy.svg"
    assert desktop.exists() and command.exists() and icon.exists()
    assert f"Exec={command}" in desktop.read_text()
    assert sys.executable in command.read_text()
    assert os.access(command, os.X_OK)
    if shutil.which("desktop-file-validate"):
        v = subprocess.run(["desktop-file-validate", str(desktop)], capture_output=True, text=True)
        assert v.returncode == 0 and not v.stdout.strip(), v.stdout + v.stderr
    r = subprocess.run([sys.executable, "install_desktop.py", "--uninstall"], cwd=HERE, env=e,
                       capture_output=True, text=True)
    assert r.returncode == 0
    assert not desktop.exists() and not command.exists() and not icon.exists()


def test_experimental_flag_reaches_the_server(env):
    e, tmp = env
    port = free_port()
    p = launch(e, port, "--experimental-classify")
    try:
        out, _ = p.communicate(timeout=90)
    finally:
        if p.poll() is None:
            p.kill()
    # With the model downloaded the server turns detection on; without it,
    # it stops and says so. Either way it was asked for.
    log = server_log(tmp)
    assert "speech/music detection available" in log or "needs the model" in log, log


def test_experimental_reaches_the_server_with_every_feature(env):
    e, tmp = env
    port = free_port()
    p = launch(e, port, "--experimental")
    try:
        p.communicate(timeout=90)
    finally:
        if p.poll() is None:
            p.kill()
    # Each feature reports itself available, or unavailable with the
    # command that fetches what it needs; neither stops the server.
    log = server_log(tmp)
    assert "speech/music detection" in log, log
    assert "digital decoding" in log, log


def _launcher():
    sys.path.insert(0, HERE)
    import launcher
    return launcher


def test_data_folder_from_server_arg_or_settings(tmp_path):
    L = _launcher()
    assert L.data_folder(["--data-dir", str(tmp_path / "d")]) == str(tmp_path / "d")
    assert L.data_folder([f"--data-dir={tmp_path}/e"]) == f"{tmp_path}/e"
    state = tmp_path / "state"
    state.mkdir()
    (state / "scanner_settings.json").write_text('{"data_dir": "/chosen/on/page"}')
    assert L.data_folder([], state=str(state)) == "/chosen/on/page"


def test_dialogs_open_in_the_data_folder(tmp_path):
    """Load, Export and other saves start in the data folder; other
    preferences the browser keeps are left alone."""
    import json
    L = _launcher()
    profile, data = tmp_path / "profile", tmp_path / "data"
    data.mkdir()
    assert L.set_dialog_folder(str(profile), str(data))
    prefs = profile / "Default" / "Preferences"
    p = json.loads(prefs.read_text())
    assert p["selectfile"]["last_directory"] == str(data)
    assert p["savefile"]["default_directory"] == str(data)
    assert p["download"]["default_directory"] == str(data) and p["download"]["prompt_for_download"]
    # The user went elsewhere last run; the next launch starts back in the
    # data folder and keeps everything else.
    p["selectfile"]["last_directory"] = "/elsewhere"
    p["browser"] = {"window_placement": {"left": 10}}
    prefs.write_text(json.dumps(p))
    L.set_dialog_folder(str(profile), str(data))
    p = json.loads(prefs.read_text())
    assert p["selectfile"]["last_directory"] == str(data)
    assert p["browser"]["window_placement"]["left"] == 10
    # Not while a browser holds the profile, nor for a folder not there.
    os.symlink("host-1", profile / "SingletonLock")
    assert not L.set_dialog_folder(str(profile), str(data))
    os.remove(profile / "SingletonLock")
    assert not L.set_dialog_folder(str(profile), str(tmp_path / "missing"))


def test_launch_sets_the_dialog_folder(env):
    """A launch with --data-dir writes that folder into the window's profile."""
    import json
    e, tmp = env
    data = tmp / "mydata"
    data.mkdir()
    port = free_port()
    p = launch(e, port, "--server-arg=--data-dir", f"--server-arg={data}")
    try:
        wait_for(tmp / "args")
        prefs = tmp / "state" / "sdrscannerpy" / "browser-profile" / "Default" / "Preferences"
        assert json.loads(prefs.read_text())["selectfile"]["last_directory"] == str(data)
    finally:
        p.send_signal(signal.SIGTERM)
        p.wait(30)
