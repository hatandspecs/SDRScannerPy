"""The server as a separate process, on the simulator: how it shuts down,
and what happens to the radio when the last page closes. No hardware.

    cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python -m pytest -q tests/test_server.py
"""
import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
import time

import aiohttp
import pytest

HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sdrscannerpy")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    """scanner_server.py --source sim, stopped by PID whatever happens."""

    def __init__(self, *extra):
        self.port = free_port()
        self.p = subprocess.Popen(
            # A radio chosen at start: without one, Play waits for the page's picker.
            [sys.executable, "scanner_server.py", "--source", "sim", "--port", str(self.port),
             "--radio", "rspduo", *extra],
            cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            env=dict(os.environ, PYTHONUNBUFFERED="1"))
        self.out = ""

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/ws"

    def stop(self, sig, timeout=10):
        """Send sig; return the exit code and the output."""
        t = time.monotonic()
        self.p.send_signal(sig)
        try:
            code = self.p.wait(timeout)
        except subprocess.TimeoutExpired:
            self.p.kill()
            code = None
        self.out += self.p.stdout.read()
        return code, time.monotonic() - t

    def close(self):
        if self.p.poll() is None:
            self.p.kill()
            self.p.wait()


@pytest.fixture
def server(request):
    srv = Server(*getattr(request, "param", ()))
    yield srv
    srv.close()


async def connect(url, timeout=30):
    """A page: connect once the server listens; return (session, ws, hello)."""
    s = aiohttp.ClientSession()
    end = time.monotonic() + timeout
    while True:
        try:
            ws = await s.ws_connect(url)
            break
        except aiohttp.ClientError:
            if time.monotonic() > end:
                await s.close()
                raise
            await asyncio.sleep(0.2)
    while True:
        m = await ws.receive(timeout=10)
        if m.type == aiohttp.WSMsgType.TEXT and json.loads(m.data).get("type") == "hello":
            return s, ws, json.loads(m.data)


async def until_status(ws, pred, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        m = await ws.receive(timeout=end - time.monotonic())
        if m.type == aiohttp.WSMsgType.TEXT:
            d = json.loads(m.data)
            if d.get("type") == "status" and pred(d):
                return d
    return None


async def scanning_page(url):
    """A page that has pressed Play and is scanning."""
    s, ws, hello = await connect(url)
    await ws.send_str(json.dumps(dict(cmd="power", on=True)))
    await ws.send_str(json.dumps(dict(cmd="scan", dir=1, cont=True)))
    assert await until_status(ws, lambda d: d.get("powered")), "Play never took"
    return s, ws


@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP],
                         ids=["ctrl-c", "sigterm", "terminal-closed"])
def test_every_way_of_stopping_closes_the_radio(server, sig):
    async def go():
        s, ws = await scanning_page(server.url)
        code, took = server.stop(sig)
        await ws.close()
        await s.close()
        return code, took
    code, took = asyncio.run(go())
    # 0 is the graceful path, which closes the radio; a signal's default
    # action would give -sig and skip it.
    assert code == 0, f"exit {code}:\n{server.out}"
    assert took < 5, f"took {took:.1f} s to stop"
    if sig != signal.SIGHUP:            # after a hangup output goes to /dev/null
        assert "radio: closed" in server.out, server.out
        assert "Traceback" not in server.out, server.out


@pytest.mark.parametrize("server", [("--idle-off", "1")], indirect=True)
def test_radio_turns_off_after_the_last_page_closes(server):
    async def go():
        s, ws = await scanning_page(server.url)
        await ws.close()
        await s.close()
        await asyncio.sleep(3)
        s, ws, hello = await connect(server.url)
        await ws.close()
        await s.close()
        return hello
    hello = asyncio.run(go())
    server.stop(signal.SIGINT)
    assert hello["powered"] is False
    assert "no page open" in server.out, server.out


@pytest.mark.parametrize("server", [("--idle-off", "4")], indirect=True)
def test_a_reload_keeps_the_radio_on(server):
    async def go():
        s, ws = await scanning_page(server.url)
        await ws.close()
        await s.close()
        s, ws, _ = await connect(server.url)          # back within 4 s
        await asyncio.sleep(5)                         # past the 4 s
        d = await until_status(ws, lambda d: True)
        await ws.close()
        await s.close()
        return d
    d = asyncio.run(go())
    server.stop(signal.SIGINT)
    assert d and d["powered"] is True
    assert "no page open" not in server.out


def test_page_is_never_served_stale(server):
    async def go():
        s, ws, _ = await connect(server.url)
        async with s.get(server.url[:-len("ws")]) as r:
            body, cc = await r.text(), r.headers.get("Cache-Control")
        await ws.close()
        await s.close()
        return body, cc
    body, cc = asyncio.run(go())
    server.stop(signal.SIGINT)
    assert cc == "no-cache" and 'id="tonetext"' in body
