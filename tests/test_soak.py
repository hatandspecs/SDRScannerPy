"""Soak: the simulator server scanning for an hour with a page connected,
watched for memory, thread and file growth. Skipped unless SCANNER_SOAK=1.

    cd ~/git_repos/SDRScannerPy && SCANNER_SOAK=1 ~/.conda/envs/sdrplay_rspduo/bin/python -m pytest -q -s tests/test_soak.py

SCANNER_SOAK_MIN sets the length (default 60). The page plays each stop
for 3 s ("Play s seconds"), so the scanner locks, demodulates, streams
audio and releases a few hundred times an hour, and the page reads every
message as a browser would. The simulator stands in for the radio, so the
radio's own reader thread and queue are not covered; they are bounded in
code (0.5 s queue) and run in the live tests.
"""
import asyncio
import json
import os
import signal
import time

import aiohttp
import pytest

from test_server import Server, connect

SOAK = os.environ.get("SCANNER_SOAK") == "1"
MINUTES = float(os.environ.get("SCANNER_SOAK_MIN", "60"))
pytestmark = pytest.mark.skipif(not SOAK, reason="set SCANNER_SOAK=1 for the one-hour soak")

WARMUP_MIN = min(10.0, MINUTES / 6)   # caches, the Heard list and numpy settle first
GROWTH_MB = 25                        # allowed after warm-up


def sample(pid):
    # Resident plus swapped: on a machine short of memory the kernel swaps
    # part of the server out, and resident alone then shrinks, hiding any
    # growth (seen 2026-12-20: 141 MB resident fell to 91 with 53 MB in swap).
    st = open(f"/proc/{pid}/status").read()
    rss = sum(int(st.split(k)[1].split()[0]) for k in ("VmRSS:", "VmSwap:")) / 1024
    return dict(rss=rss, threads=len(os.listdir(f"/proc/{pid}/task")),
                fds=len(os.listdir(f"/proc/{pid}/fd")))


def test_an_hour_of_scanning_does_not_grow():
    srv = Server()
    try:
        async def go():
            s, ws, _ = await connect(srv.url)
            for cmd in (dict(cmd="power", on=True), dict(cmd="hold", mode="timed", s=3),
                        dict(cmd="scan", dir=1, cont=True)):
                await ws.send_str(json.dumps(cmd))
            t0 = time.monotonic()
            end = t0 + MINUTES * 60
            every = max(30.0, MINUTES * 60 / 12)
            nxt, rows, stops = t0, [], 0
            while time.monotonic() < end:
                m = await ws.receive(timeout=30)
                if m.type == aiohttp.WSMsgType.TEXT:
                    if json.loads(m.data).get("type") == "log":
                        stops += 1
                elif m.type != aiohttp.WSMsgType.BINARY:
                    raise AssertionError(f"page connection ended: {m.type}")
                if time.monotonic() >= nxt:
                    r = sample(srv.p.pid)
                    r.update(min=(time.monotonic() - t0) / 60, stops=stops)
                    rows.append(r)
                    print(f"  {r['min']:5.1f} min  RSS+swap {r['rss']:6.1f} MB  threads {r['threads']}"
                          f"  fds {r['fds']}  stops {stops}", flush=True)
                    nxt += every
            await ws.close()
            await s.close()
            return rows
        rows = asyncio.run(go())
    finally:
        code, _ = srv.stop(signal.SIGINT)
        srv.close()
    assert code == 0, srv.out
    # About 5 a minute here, fewer on a busy machine; the point is that the
    # scanner locked and released many times, not the rate.
    assert rows[-1]["stops"] > MINUTES * 2, "too few stops: the scan was not exercised"
    after = [r for r in rows if r["min"] >= WARMUP_MIN]
    grow = after[-1]["rss"] - after[0]["rss"]
    print(f"  RSS+swap {after[0]['rss']:.1f} MB at {after[0]['min']:.0f} min, "
          f"{after[-1]['rss']:.1f} MB at {after[-1]['min']:.0f} min: {grow:+.1f} MB")
    assert grow < GROWTH_MB, f"RSS+swap grew {grow:.1f} MB after warm-up"
    assert after[-1]["threads"] <= after[0]["threads"] + 1, "threads keep being added"
    assert after[-1]["fds"] <= after[0]["fds"] + 2, "files or sockets are leaking"
