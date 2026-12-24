#!/usr/bin/env python3
"""Web page for the band scanner: http://127.0.0.1:8074/

    python sdrscannerpy/scanner_server.py                 # choose the radio on the page
    python sdrscannerpy/scanner_server.py --radio rtlsdr  # choose an RTL-SDR at start
    python sdrscannerpy/scanner_server.py --source sim    # simulated stations, no radio

One thread runs the scanner against the radio. The page gets JSON status
over a WebSocket, plus the audio as 16-bit samples at 25 kHz in binary
messages, and sends back the band checkboxes and button presses.

It listens on localhost only. The page controls the radio and has no
login, so --host 0.0.0.0 exposes that to the network.

Close any other program using the radio first: only one can hold it.
"""

import argparse
import asyncio
import json
import os
import signal
import subprocess
import threading
import urllib.parse

import numpy as np
from aiohttp import WSCloseCode, WSMsgType, web
from aiohttp.web_runner import GracefulExit

from bands import BANDS, CATEGORIES
from demod import AUDIO_RATE
import devices
import paths
import scanner as scanner_mod
from scanner import Scanner, SimRadio, SoapyRadio, plan_windows

HERE = os.path.dirname(os.path.abspath(__file__))
# Per user, outside the code (paths.py): settings and logs in the state
# folder; Heard, the skip list, the program and recordings in the data folder.
STATE_DIR = paths.STATE_DIR
IDLE_OFF_S = 10       # radio off this long after the last page closes


def hangup():
    """SIGHUP: the terminal closed. Shut down as Ctrl-C does, so the radio
    is closed; by default the signal kills the process outright. Output
    goes to /dev/null first: the terminal is gone, and a print raising
    there in the radio thread would end it before it closes the radio."""
    null = os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 1)
    os.dup2(null, 2)
    raise GracefulExit()


def step_hz(b):
    """The band's channel spacing, for the page's Auto tuning step. Bands
    given as a channel list use their closest spacing."""
    if b.get("step_khz"):
        return round(b["step_khz"] * 1000)
    ch = sorted(b["channels"])
    d = [round((y - x) * 1e6) for x, y in zip(ch, ch[1:]) if y > x]
    return min(d) if d else 12_500


def band_table():
    """The bands as the page shows them, with windows per band for the
    "Positions" column."""
    from bands import category, inner_groups, overlays_on, own_channels
    rows = []
    for b in BANDS:
        n = len(plan_windows({f: b for f in own_channels(b)}, 0))
        rows.append(dict(id=b["id"], group=b["group"], cat=category(b),
                         range=f"{b['lo']:g} to {b['hi']:g}", who=b["who"],
                         notes=b["notes"], mode=b["mode"], default=b["default"],
                         step=(f"{b['step_khz']:g} kHz" if b.get("step_khz")
                               else f"{len(b['channels'])} channels"),
                         tuner=("Tuner 1" if b["antenna"].startswith("Tuner 1") else
                                "Tuner 2" if b["antenna"].startswith("Tuner 2") else b["antenna"]),
                         lo=b["lo"], hi=b["hi"], step_hz=step_hz(b), grid=bool(b.get("step_khz")),
                         # Whether this radio tunes the group (an RTL-SDR has no HF).
                         reach=scanner_mod.in_range(b["lo"] * 1e6) or scanner_mod.in_range(b["hi"] * 1e6),
                         windows=n, excludes=[i["group"] for i in inner_groups(b)],
                         overlays=[o["group"] for o in overlays_on(b)],
                         overlay_of=[o["group"] for o in BANDS
                                     if b["overlay"] and o is not b and not o["overlay"]
                                     and o["lo"] <= b["lo"] and b["hi"] <= o["hi"]]))
    return rows


class Hub:
    def __init__(self):
        self.clients = set()
        self.loop = None

    def send(self, msg):
        if self.loop:
            self.loop.call_soon_threadsafe(self._broadcast, msg)

    def _broadcast(self, msg):
        data = msg if isinstance(msg, bytes) else json.dumps(msg)
        for ws in list(self.clients):
            if ws.closed:
                self.clients.discard(ws)
            else:
                asyncio.ensure_future(self._send(ws, data))

    async def _send(self, ws, data):
        try:
            if isinstance(data, bytes):
                await ws.send_bytes(data)
            else:
                await ws.send_str(data)
        except (ConnectionError, RuntimeError):
            self.clients.discard(ws)          # the page closed mid-send


async def raise_window(request):
    """The launcher, started again while a page is open: ask the open
    pages to come forward, instead of a second window. Answers how many
    pages are open; with none, the launcher opens a window."""
    hub = request.app["hub"]
    n = sum(1 for ws in hub.clients if not ws.closed)
    if n:
        hub.send(dict(type="raise"))
    return web.json_response(dict(pages=n))


async def recording(request):
    """A Heard entry's recording, for the page's play buttons: only files a
    Heard entry names (Scanner.recording_file), never a path."""
    try:
        n = int(request.match_info["n"])
    except ValueError:
        raise web.HTTPNotFound()
    path = request.app["scanner"].recording_file(request.match_info["id"], n)
    if not path:
        raise web.HTTPNotFound()
    return web.FileResponse(path, headers={"Content-Type": "audio/wav", "Cache-Control": "no-cache"})


# Inside the AppImage these point at its own libraries and Python; the
# desktop's tools (dbus-send, xdg-open) must start with the system's.
APPIMAGE_ENV = ("LD_LIBRARY_PATH", "LD_PRELOAD", "PYTHONHOME", "PYTHONPATH")


def host_env():
    env = dict(os.environ)
    if "APPDIR" in env:
        for k in APPIMAGE_ENV:
            env.pop(k, None)
    return env


def show_in_folder(path):
    """Open the file manager on a file's folder with the file selected
    (the freedesktop FileManager1 interface: Files, Dolphin, Nemo, Caja,
    Thunar), else open the folder itself. "selected", "folder" or None."""
    env, uri = host_env(), "file://" + urllib.parse.quote(os.path.abspath(path))
    try:
        r = subprocess.run(["dbus-send", "--session", "--print-reply",
                            "--dest=org.freedesktop.FileManager1", "--type=method_call",
                            "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1.ShowItems",
                            f"array:string:{uri}", "string:"],
                           env=env, timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if r.returncode == 0:
            return "selected"
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        subprocess.Popen(["xdg-open", os.path.dirname(os.path.abspath(path))], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return "folder"
    except OSError:
        return None


def _rec_path(request):
    """The file a Heard entry names for its recording n, or 404: never a
    path from the request."""
    # Said in the body, so the page can tell a missing file from a server
    # started before these routes existed (a plain 404).
    gone = web.HTTPNotFound(text='{"error": "no such recording"}', content_type="application/json")
    try:
        n = int(request.match_info["n"])
    except ValueError:
        raise gone
    path = request.app["scanner"].recording_file(request.match_info["id"], n)
    if not path:
        raise gone
    return os.path.abspath(path)


async def recording_path(request):
    """Where a Heard entry's recording is, for the page's Copy file path."""
    return web.json_response(dict(path=_rec_path(request)))


async def reveal(request):
    """Show a Heard entry's recording in the file manager. Only from this
    server's own page: another site's page could post here too."""
    origin = request.headers.get("Origin")
    if origin and origin != f"http://{request.host}":
        raise web.HTTPForbidden()
    path = _rec_path(request)
    shown = await asyncio.get_running_loop().run_in_executor(None, show_in_folder, path)
    return web.json_response(dict(path=path, shown=shown))


async def program_export(request):
    """The scanner program as a file to keep or share (program.py)."""
    import copy
    import re
    import program as prog
    doc = copy.deepcopy(request.app["scanner"].program)
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", doc.get("name", "program")).strip("-.") or "program"
    return web.Response(text=prog.dumps(doc), content_type="application/json", headers={
        "Content-Disposition": f'attachment; filename="{name}.sdrprogram.json"',
        "Cache-Control": "no-cache"})


async def index(request):
    # no-cache: the browser asks every time (the ETag makes that cheap).
    # Without it Chrome guesses a lifetime from Last-Modified and can show
    # the page from before an update for many minutes.
    return web.FileResponse(os.path.join(HERE, "scanner.html"),
                            headers={"Cache-Control": "no-cache"})


async def ws_handler(request):
    app = request.app
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    hub, scanner = app["hub"], app["scanner"]
    hello = scanner.state()
    hello.update(type="hello", bands=band_table(), audio_rate=AUDIO_RATE,
                 cats=[dict(id=c, name=n) for c, n, _ in CATEGORIES],
                 heard=list(scanner.heard))
    await ws.send_str(json.dumps(hello))
    hub.clients.add(ws)
    st = app["idle"]
    if st["timer"]:                           # a page came back in time
        st["timer"].cancel()
        st["timer"] = None
    async for msg in ws:
        if msg.type == WSMsgType.TEXT:
            try:
                cmd = json.loads(msg.data)
                scanner.command(cmd.pop("cmd"), **cmd)
            except (ValueError, KeyError, TypeError) as e:
                await ws.send_str(json.dumps(dict(type="error", text=str(e))))
    hub.clients.discard(ws)
    if not hub.clients and st["after"] > 0:
        # The last page closed: turn the radio off unless one reconnects
        # (a reload) in time. The server stays up; Play turns it back on.
        st["timer"] = asyncio.get_running_loop().call_later(st["after"], idle_off, app)
    return ws


def idle_off(app):
    st, scanner = app["idle"], app["scanner"]
    st["timer"] = None
    if not app["hub"].clients and scanner.powered:
        scanner.command("power", on=False)
        print(f"radio: off, no page open for {st['after']:g} s; Play turns it back on",
              flush=True)


SIM_RADIOS = [dict(id=f"sim-{p.id}", profile=p.id, label=f"Simulator, {p.name.split(' (')[0].replace('SDRplay ', '')} numbers",
                   args="") for p in (devices.RSPDUO, devices.RTLSDR)]


def find_radios(source):
    """What can be chosen: the radios plugged in that have a profile
    (devices.available), or the simulator as either radio."""
    return list(SIM_RADIOS) if source == "sim" else devices.available()


def main():
    ap = argparse.ArgumentParser(description="SDR discovery scanner with a web page")
    ap.add_argument("--source", choices=["soapy", "sim"], default="soapy")
    ap.add_argument("--radio", choices=sorted(devices.PROFILES), default=None,
                    help="choose this kind of radio at start (the first one plugged in); "
                         "without it, the radio is chosen on the page")
    ap.add_argument("--args", default=None,
                    help="SoapySDR device string (default: the radio's own)")
    ap.add_argument("--rfgr", type=int, default=None,
                    help="RSPduo LNA state, 0 = most gain (default 4)")
    ap.add_argument("--gain", type=float, default=None,
                    help="RTL-SDR tuner gain in dB (default from its profile)")
    # The signal checks are on the page's Signal chain panel now; the flags
    # stay so older commands still start.
    ap.add_argument("--experimental", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--experimental-classify", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8074)
    ap.add_argument("--idle-off", type=float, default=IDLE_OFF_S, metavar="S",
                    help=f"turn the radio off S seconds after the last page closes "
                         f"(default {IDLE_OFF_S:g}; 0 never)")
    ap.add_argument("--state-dir", default=STATE_DIR, metavar="DIR",
                    help=f"where settings and logs are kept (default {STATE_DIR})")
    ap.add_argument("--data-dir", default=None, metavar="DIR",
                    help=f"the default data folder, for Heard, the skip list, the program and "
                         f"recordings, used until another is chosen on the page "
                         f"(default {paths.DATA_DIR})")
    opt = ap.parse_args()
    data_dir = None
    if opt.source != "sim":
        os.makedirs(opt.state_dir, exist_ok=True)
        data_dir = os.path.abspath(os.path.expanduser(opt.data_dir or paths.DATA_DIR))
        # The folder the page chose wins; the migration copies into it.
        moved = paths.migrate(opt.state_dir, paths.settings(opt.state_dir).get("data_dir") or data_dir)
        if moved:
            print(f"data: copied {', '.join(moved)} from {opt.state_dir} to the data folder; "
                  f"the originals are left in place", flush=True)

    radios = find_radios(opt.source)
    chosen = None
    if opt.radio:
        chosen = next((x["id"] for x in radios if x["profile"] == opt.radio), None)
        if chosen is None:
            raise SystemExit(f"--radio {opt.radio}: none plugged in")
    radio_note = ""
    if opt.source != "sim":
        import drivers
        mods = drivers.modules()
        radio_note = drivers.radio_list_note(mods)
        if radio_note:
            print(drivers.report(mods, __import__("SoapySDR").listSearchPaths()), flush=True)
    print("radios: " + ("; ".join(x["label"] for x in radios) or (
        "none: no radio driver loaded" if radio_note
        else "none found; plug one in and press Look again on the page")), flush=True)

    def open_radio(rid):
        e = next(x for x in scanner.radios if x["id"] == rid)
        profile = devices.PROFILES[e["profile"]]
        if opt.source == "sim":
            return SimRadio(realtime=True)
        return SoapyRadio(opt.args or e["args"], opt.rfgr, profile=profile, gain=opt.gain)
    hub = Hub()

    def audio(a):
        pcm = (np.clip(a * 0.5, -1, 1) * 32767).astype("<i2")
        hub.send(pcm.tobytes())

    # Speech/music detection and digital decoding load whenever their parts
    # are present; each is switched on or off in the page's Signal chain.
    tap = digital = None
    if os.path.exists(os.path.join(HERE, "models", "yamnet.tflite")):
        import classify
        tap = classify.Experiment(rec_dir=paths.recordings_dir(opt.state_dir))
        print("signal chain: speech/music detection available")
    else:
        print("signal chain: speech/music detection unavailable: run tools/fetch_yamnet.sh")
    import trunk
    if trunk.Digital.available():
        log = (None if opt.source == "sim"
               else os.path.join(opt.state_dir, "dsd-neo.log"))
        digital = trunk.Digital(on_voice=audio, log_path=log, rec_dir=(
            None if opt.source == "sim"
            else os.path.join(paths.recordings_dir(opt.state_dir), "digital")))
        print("signal chain: digital decoding available (dsd-neo, started on first use)")
    else:
        print(f"signal chain: digital decoding unavailable: {scanner_mod.DSD_NEO_HOW}")

    # The radio starts off: Play on the page turns it on.
    scanner = Scanner(None, radios=radios, open_radio=open_radio, radio_id=chosen,
                      on_status=hub.send, on_audio=audio, on_log=hub.send, powered=False,
                      experimental=True,
                      # The simulator keeps everything in memory, so trying
                      # the page never edits the radio's saved lists.
                      data_dir=data_dir,
                      settings_path=(None if opt.source == "sim"
                                     else os.path.join(opt.state_dir, paths.SETTINGS_FILE)),
                      tap=tap, digital=digital)
    scanner.radio_note = radio_note
    if scanner.data_dir:
        print(f"data:{scanner.data_dir}; recordings: {scanner.rec_dir}", flush=True)
    scanner.find_radios = lambda: find_radios(opt.source)
    stop = threading.Event()

    async def start(app):
        hub.loop = asyncio.get_running_loop()
        hub.loop.add_signal_handler(signal.SIGHUP, hangup)
        app["thread"] = threading.Thread(target=scanner.run, args=(stop,), daemon=True)
        app["thread"].start()

    async def shutdown(app):
        # Close the pages' sockets first; aiohttp otherwise cancels their
        # handlers mid-read on Ctrl-C and prints a page of tracebacks.
        for ws in list(hub.clients):
            await ws.close(code=WSCloseCode.GOING_AWAY, message=b"server stopping")

    async def cleanup(app):
        if app["idle"]["timer"]:
            app["idle"]["timer"].cancel()
        stop.set()
        app["thread"].join(timeout=3)
        if digital:
            digital.close()
        if app["thread"].is_alive():
            print("radio thread did not stop in 3 s; the radio may not be closed",
                  flush=True)

    app = web.Application()
    app["hub"], app["scanner"] = hub, scanner
    app["idle"] = dict(after=opt.idle_off, timer=None)    # mutable: the app freezes at start
    app.router.add_get("/", index)
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/rec/{id}/{n}", recording)
    app.router.add_get("/recpath/{id}/{n}", recording_path)
    app.router.add_post("/reveal/{id}/{n}", reveal)
    app.router.add_get("/program.json", program_export)
    app.router.add_post("/raise", raise_window)
    app.on_startup.append(start)
    app.on_shutdown.append(shutdown)
    app.on_cleanup.append(cleanup)
    e = scanner._radio_entry(scanner.radio_id)
    print(f"radio: {e['label'] + ' chosen' if e else 'choose one on the page'}; "
          f"open http://{opt.host}:{opt.port}/", flush=True)
    web.run_app(app, host=opt.host, port=opt.port, print=None)


if __name__ == "__main__":
    main()
