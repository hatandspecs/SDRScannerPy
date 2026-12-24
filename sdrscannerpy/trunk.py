"""Trunked-radio following through dsd-neo, with the scanner keeping the radio.

dsd-neo (https://github.com/arancormonk/dsd-neo, GPL-3.0) decodes P25,
DMR, NXDN and more, and follows a trunked system by retuning a receiver.
It talks to the receiver through two plain network interfaces that SDR
receiver programs commonly offer; this module offers the same two, so the
scanner is the receiver dsd-neo drives:

- `PcmServer`, TCP (dsd-neo `-i tcp`, port 7355): the held channel's FM
  discriminator as raw mono s16le PCM at 48 kHz (dsd-neo's default `-s`).
- `RigctlServer`, TCP (dsd-neo `-U 4532`): the four Hamlib rigctl
  commands dsd-neo sends: `F <hz>` (tune), `f` (frequency), `M <mode>
  <bw>` (it asks for NFM, then FM) and `m` (mode and passband).

`DiscriminatorTap` makes the PCM from `ChannelDemod.bb`, the complex
channel at 25 kHz, before the voice band-pass: four-level FSK needs the
discriminator's low end, which the 300 Hz high-pass of the NFM audio
removes. `VoiceReceiver` takes dsd-neo's decoded voice back (`-o udp`,
8 kHz s16le, stereo by default) for the page. `ApiClient` reads its calls
and site identity from its NDJSON API (`--api <port>`): one JSON object
per line, a `welcome` first, then the subscribed telemetry.

Everything listens on 127.0.0.1 only. The servers run on threads of their
own; the scanner thread only calls `push` and reads what rigctl asked for.
"""
import collections
import json
import os
import re
import signal
import socket
import subprocess
import tempfile
import threading
import time

import numpy as np

import dsd_neo
import paths
from demod import AUDIO_RATE
from resample import Resampler

PCM_RATE = 48_000
PCM_PORT = 7355
RIGCTL_PORT = 4532
VOICE_PORT = 23456
API_PORT = 9911
FULL_SCALE_HZ = 6_250       # discriminator output 1.0 = 6.25 kHz deviation
PASSBAND_HZ = 12_500


class DiscriminatorTap:
    """Complex baseband at `fs` in, FM discriminator at 48 kHz out (-1..1)."""

    def __init__(self, fs=AUDIO_RATE):
        self.fs = fs
        self.prev = 0j
        self.rs = Resampler(fs, PCM_RATE)

    def process(self, bb):
        if not len(bb):
            return np.zeros(0, np.float32)
        x = np.concatenate(([self.prev], bb))
        self.prev = bb[-1]
        d = np.angle(x[1:] * np.conj(x[:-1])) * self.fs / (2 * np.pi * FULL_SCALE_HZ)
        return np.clip(self.rs.process(d), -1, 1).astype(np.float32)


class _Server:
    """A TCP listener on 127.0.0.1 that hands each client to `serve`."""

    def __init__(self, port, name):
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", port))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self.closed = False
        threading.Thread(target=self._accept, daemon=True, name=name).start()

    def _accept(self):
        while not self.closed:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self.serve, args=(conn,), daemon=True).start()

    def close(self):
        self.closed = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


class PcmServer(_Server):
    """Streams pushed audio to every connected client as s16le mono.

    A client that falls more than `max_backlog_s` behind loses the oldest
    audio rather than stalling the scanner.

    Audio pushed while no client is connected is kept, up to `max_pending_s`
    (the newest), and goes to the next client first: dsd-neo takes a second
    or more to start and connect, and without it a digital stop lost that
    much of every call's start (2026-12-22). `reset()` drops the pending
    audio and disconnects every client, for a new stop's dsd-neo."""

    def __init__(self, port=PCM_PORT, max_backlog_s=1.0, max_pending_s=4.0):
        self.clients = []
        self.lock = threading.Lock()
        self.max_backlog = int(max_backlog_s * PCM_RATE * 2)
        self.max_pending = int(max_pending_s * PCM_RATE * 2)
        self.pending = bytearray()
        super().__init__(port, "pcm-server")

    def serve(self, conn):
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        c = dict(conn=conn, buf=bytearray(), cv=threading.Condition(), dead=False)
        with self.lock:
            # What came before it connected, and room to send it.
            c["buf"], self.pending = self.pending, bytearray()
            c["max"] = max(self.max_backlog, len(c["buf"]))
            self.clients.append(c)
        try:
            while not self.closed and not c["dead"]:
                with c["cv"]:
                    while not c["buf"] and not self.closed and not c["dead"]:
                        c["cv"].wait(0.5)
                    data, c["buf"] = bytes(c["buf"]), bytearray()
                if data and not c["dead"]:
                    conn.sendall(data)
        except OSError:
            pass
        finally:
            with self.lock:
                if c in self.clients:
                    self.clients.remove(c)
            conn.close()

    def reset(self):
        """Forget pending audio and let go of every client (the last
        stop's dsd-neo), so a new one starts from this stop's audio."""
        with self.lock:
            clients, self.clients = self.clients, []
            self.pending = bytearray()
        for c in clients:
            with c["cv"]:
                c["dead"] = True
                c["buf"] = bytearray()
                c["cv"].notify()

    def push(self, audio):
        """audio: float, -1..1, at 48 kHz."""
        if not len(audio):
            return
        b = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
        with self.lock:
            clients = list(self.clients)
            if not clients:
                self.pending += b
                if len(self.pending) > self.max_pending:
                    del self.pending[:len(self.pending) - self.max_pending]
                return
        for c in clients:
            with c["cv"]:
                c["buf"] += b
                if len(c["buf"]) > c["max"]:
                    del c["buf"][:len(c["buf"]) - c["max"]]
                c["cv"].notify()
                # Back to the usual limit once the pending audio is sent.
                c["max"] = max(self.max_backlog, min(c["max"], len(c["buf"])))

    @property
    def connected(self):
        with self.lock:
            return len(self.clients)


class RigctlServer(_Server):
    """The rigctl subset dsd-neo uses. `tune(hz)` is called on this server's
    thread and returns True if the scanner accepts the frequency; it should
    only queue the change (the scanner thread does the retune)."""

    def __init__(self, tune, get_freq, port=RIGCTL_PORT):
        self.tune = tune
        self.get_freq = get_freq
        self.mode = "FM"
        self.passband = PASSBAND_HZ
        super().__init__(port, "rigctl-server")

    def reply(self, line):
        parts = line.split()
        if not parts:
            return ""
        cmd = parts[0]
        if cmd == "F" and len(parts) == 2:
            try:
                hz = int(float(parts[1]))
            except ValueError:
                return "RPRT -1\n"
            return "RPRT 0\n" if self.tune(hz) else "RPRT -9\n"
        if cmd == "f":
            return f"{int(self.get_freq() or 0)}\n"
        if cmd == "M" and len(parts) >= 2:
            if parts[1] not in ("FM", "NFM"):
                return "RPRT -11\n"                   # narrow FM only
            self.mode = parts[1]
            if len(parts) == 3 and parts[2].lstrip("-").isdigit() and int(parts[2]) > 0:
                self.passband = int(parts[2])
            return "RPRT 0\n"
        if cmd == "m":
            return f"{self.mode}\n{self.passband}\n"
        return "RPRT -11\n"                           # not offered

    def serve(self, conn):
        buf = b""
        try:
            while not self.closed:
                data = conn.recv(4096)
                if not data:
                    return
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    text = line.decode("ascii", "replace").strip()
                    if text == "q":
                        return
                    out = self.reply(text)
                    if out:
                        conn.sendall(out.encode())
        except OSError:
            pass
        finally:
            conn.close()


class VoiceReceiver:
    """dsd-neo's decoded voice (`-o udp`): s16le at 8 kHz, stereo by
    default, to `on_audio` as mono float at the scanner's 25 kHz."""

    def __init__(self, on_audio, port=VOICE_PORT, channels=2):
        self.on_audio = on_audio
        self.channels = channels
        self.rs = Resampler(8_000, AUDIO_RATE)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", port))
        self.port = self.sock.getsockname()[1]
        self.closed = False
        threading.Thread(target=self._run, daemon=True, name="voice-receiver").start()

    def _run(self):
        while not self.closed:
            try:
                data = self.sock.recv(65536)
            except OSError:
                return
            n = len(data) // (2 * self.channels) * self.channels
            if not n:
                continue
            x = np.frombuffer(data[:n * 2], "<i2").astype(np.float32) / 32768
            x = x.reshape(-1, self.channels).mean(1)
            y = self.rs.process(x)
            if len(y):
                self.on_audio(y)

    def close(self):
        self.closed = True
        self.sock.close()


# The access code a digital channel carries: what a CTCSS tone is to an
# analog one. dsd-neo reports it two ways (API docs, confirmed present in
# the bundled v2.14.1 by name; the numbers are from the docs and are to be
# checked on the air): per call slot as `receive_kind`/`receive_value`, and
# on the `event` topic as `access_code_kind`/`access_code`. A kind not in
# these tables is kept as its number, never guessed.
RECEIVE_KINDS = {1: "CC", 2: "RAN", 3: "NAC", 4: "CTCSS", 5: "DCS"}   # 0 slot, 6 none: no code
EVENT_KINDS = {1: "CC", 2: "NAC", 3: "RAN", 4: "CAN"}


def access(kind, value, table):
    """dsd-neo's (kind, value) as {"kind", "value", "raw_kind"}, or None.
    Kinds 0 and 6 of a call slot, and a missing value, are no code."""
    try:
        k, v = int(kind), int(value)
    except (TypeError, ValueError):
        return None
    if table is RECEIVE_KINDS and k in (0, 6):
        return None
    return {"kind": table.get(k, f"kind {k}"), "value": v, "raw_kind": k}


def access_text(a):
    """An access code as a listener reads it: NAC in hex, the rest in decimal."""
    if not a:
        return ""
    return f"NAC {a['value']:03X}" if a["kind"] == "NAC" else f"{a['kind']} {a['value']}"


# dsd-neo's log, which reports the code on every frame it syncs, calls or
# not: the API reports it only on a call in progress (the `call` record
# is bare between calls, and v2.14.1 sent no `event` in three minutes of
# P25 and DMR, 2026-12-23). Formats from the binary: "NAC/CC: %03llX; "
# on a P25 sync line (hex), "| Color Code=%02d |" on a DMR one, and
# "RAN: %02u; " for NXDN ("--" when not read). A tolerant sync that
# dropped the NAC prints no "NAC/CC:", so it is not counted.
ANSI = re.compile(rb"\x1b\[[0-9;]*m")
LOG_CODES = (("NAC", re.compile(rb"Sync: .*?NAC/CC: ([0-9A-F]{1,3});"), 16),
             ("CC", re.compile(rb"Sync: .*?DMR .*?\| Color Code=(\d{1,2}) \|"), 10),
             ("RAN", re.compile(rb"RAN: (\d{1,2});"), 10))


def log_codes(data):
    """The access codes in a piece of dsd-neo's log, one per line that
    carries one: [{"kind", "value", "raw_kind": None}]."""
    out = []
    for line in ANSI.sub(b"", data).splitlines():
        for kind, rx, base in LOG_CODES:
            m = rx.search(line)
            if m:
                out.append({"kind": kind, "value": int(m.group(1), base), "raw_kind": None,
                            "source": "log"})
                break
    return out


P25_FRAME = re.compile(rb"Sync: \+P25p1.*?\b(HDU|LDU1|LDU2|TDULC|TDU|TSBK|MPDU|PDU)\b")
P25_VOICE = (b"HDU", b"LDU1", b"LDU2")


def p25_joins(data, in_voice=False):
    """P25 transmissions starting in a piece of dsd-neo's log, by how they
    were joined: at the header (HDU first) or late (an LDU first, the
    header missed). `in_voice` carries a transmission across reads.
    Returns (header, late, in_voice)."""
    header = late = 0
    for line in ANSI.sub(b"", data).splitlines():
        m = P25_FRAME.search(line)
        if not m:
            continue
        voice = m.group(1) in P25_VOICE
        if voice and not in_voice:
            if m.group(1) == b"HDU":
                header += 1
            else:
                late += 1
        in_voice = voice
    return header, late, in_voice


def call_summary(slot):
    """One active slot of a dsd-neo `call` record, as the page shows it."""
    tg = slot.get("tg_label") or slot.get("tg_text") or ""
    return {
        "slot": slot.get("slot", 0),
        "talkgroup": slot.get("tg_id") or None,
        "name": slot.get("name") or tg or slot.get("protocol_label") or "",
        "source": slot.get("src_id") or None,
        "source_label": slot.get("src_label") or "",
        "protocol": slot.get("protocol_label") or "",
        "mhz": round(slot["frequency_hz"] / 1e6, 5) if slot.get("frequency_hz") else None,
        "encrypted": bool(slot.get("enc")),
        "emergency": bool(slot.get("emergency")),
        "access": access(slot.get("receive_kind"), slot.get("receive_value"), RECEIVE_KINDS),
    }


class ApiClient:
    """dsd-neo's control and telemetry API, read only.

    Connects to 127.0.0.1:`port`, retrying until `close` (dsd-neo takes a
    moment to open it), subscribes to `call` and `system`, and hands
    `on_calls` the list of active slots (`call_summary`, empty when every
    slot is idle or ended) and `on_system` the `system` record as sent.
    """

    def __init__(self, on_calls, on_system=None, port=API_PORT, retry_s=0.5, on_access=None):
        self.on_calls = on_calls
        self.on_system = on_system
        self.on_access = on_access
        self.port = port
        self.retry_s = retry_s
        self.closed = False
        self.sock = None
        self.welcome = None
        threading.Thread(target=self._run, daemon=True, name="dsd-neo-api").start()

    def _run(self):
        while not self.closed:
            f = None
            try:
                self.sock = socket.create_connection(("127.0.0.1", self.port), timeout=2)
                self.sock.settimeout(None)
                f = self.sock.makefile("rwb", buffering=0)
                self.welcome = json.loads(f.readline())
                if self.welcome.get("type") != "welcome":
                    raise OSError(f"no welcome: {self.welcome}")
                f.write(json.dumps({"id": 1, "cmd": "subscribe",
                                    "topics": ["call", "system"]}).encode() + b"\n")
                if self.on_access:
                    # Its own request: a dsd-neo without the topic refuses
                    # this one, not the call and system feeds.
                    f.write(json.dumps({"id": 2, "cmd": "subscribe",
                                        "topics": ["event"]}).encode() + b"\n")
                for line in f:
                    if line.strip():
                        self._handle(json.loads(line))
            except (OSError, ValueError):
                pass
            finally:
                if f:
                    f.close()           # a makefile holds the socket open
                if self.sock:
                    self.sock.close()
                    self.sock = None
            if not self.closed:
                time.sleep(self.retry_s)

    def _handle(self, msg):
        kind = msg.get("type")
        if kind == "call":
            active = [call_summary(s) for s in msg.get("slots", []) if s.get("state") == 2]
            self.on_calls(active)
        elif kind == "system" and self.on_system:
            self.on_system(msg)
        elif kind == "event" and self.on_access:
            # The fields at the top, or in a nested record.
            for rec in (msg, msg.get("event"), msg.get("data")):
                if isinstance(rec, dict) and "access_code_kind" in rec:
                    a = access(rec.get("access_code_kind"), rec.get("access_code"), EVENT_KINDS)
                    if a:
                        self.on_access(a)
                    break

    def close(self):
        self.closed = True
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


HERE = os.path.dirname(os.path.abspath(__file__))
# dsd-neo comes from its own release, never with SDRScannerPy (dsd_neo.py):
# a checkout's tools/fetch_dsd_neo.sh copy, or the installed one.
BINARY = dsd_neo.binary()


def free_port():
    """A TCP port on 127.0.0.1 free at the moment of asking."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# A known digital mode, from a scanner program's pick, narrows dsd-neo to
# that mode (program.DIGITAL). P25 keeps -ft, which takes both phases and
# DMR, so a P25 Phase 2 voice channel a control channel sends it to still
# decodes. NXDN of unknown width stays on auto.
MODE_FLAGS = {"P25": "-ft", "DMR": "-fs", "YSF": "-fy", "DSTAR": "-fd", "NXDN48": "-fi",
              "NXDN96": "-fn", "NXDN": "-fa", "dPMR": "-fm", "M17": "-fz"}


class Digital:
    """dsd-neo behind the scanner: digital voice decoding and trunk following.

    The scanner calls `begin(f)` when it holds a digital channel, `push(bb)`
    with each block of that channel's complex baseband, and `end()` when it
    lets the channel go. A fresh dsd-neo is started on each `begin`, so one
    system's trunk state never carries into the next stop. While a hold lasts, its retunes (rigctl `F`) go to `on_tune`,
    which the scanner sets; outside a hold they are refused. Decoded voice
    goes to `on_voice` (mono float at 25 kHz) during a hold only, and
    `voice_n` counts its packets, so the scanner can time calls on its own
    clock. `calls` is the
    active calls from dsd-neo's API (`call_summary` dicts); `system` its
    latest site record.

    Every port is on 127.0.0.1 and chosen free at start, so another program
    using those ports, or a second scanner, does not collide.

    Recording. With `rec_dir` given and `recording` set (the scanner sets it
    from Record held audio), dsd-neo saves each decoded call as its own WAV
    in `rec_dir` (-P, 8 kHz mono, named by time, system and talkgroup) and
    appends a JSON line per call to `rec_dir/calls.jsonl` (--wav-journal:
    "publish" lines carry file, start, duration_ms, system, target = the
    talkgroup, source = the radio). `recorded()` returns the calls
    published since the stop began, for its Heard entry.

    Stopping. `end()` stops that stop's dsd-neo at once, in a background
    thread (TERM, so a call being saved is closed; KILL after a second),
    so the radio loop never waits on it: waiting in `begin()` cost up to
    a second of audio at the start of every digital stop (2026-12-22). A
    call dsd-neo publishes while closing is put in `late` as (seq, calls),
    `seq` being the stop's number, for the scanner to add to that stop's
    Heard entry.
    """

    JOURNAL = "calls.jsonl"

    def __init__(self, on_voice, binary=BINARY, log_path=None, command=None, rec_dir=None):
        self.binary = binary
        self.log_path = log_path
        self.rec_dir = rec_dir
        self.recording = False
        self._journal_at = 0
        self._journal_read = 0
        self._ended_calls = None
        self.seq = 0                    # stops begun; tags late calls
        self.late = []                  # [(seq, calls)] published while closing
        self._reaper = None
        self.command = command          # tests: a stand-in for dsd-neo
        self.on_voice = on_voice
        self.on_tune = None
        self.active = False
        self.f = 0
        self.voice_n = 0
        self.calls = []
        self.system = None
        self.access = collections.Counter()   # this stop's codes: (kind, value, raw_kind) -> reports
        self._log_at = 0                # where this stop's part of the log starts
        self.sync_n = 0                 # this stop's synced frames in the log, calls or not
        # Reading codes from the log is a convenience on top of the API:
        # three failures in a row switch it off for the session, and the
        # API's codes carry on. Nothing here may stop a digital stop.
        self.log_codes_on = True
        self._log_fails = 0
        self.proc = None
        self.tap = DiscriminatorTap()
        self.pcm = PcmServer(port=0)
        self.rig = RigctlServer(self._tune, lambda: self.f, port=0)
        self.voice = VoiceReceiver(self._voice, port=0)
        self.api_port = free_port()
        self.api = None
        self.mode = None                # this stop's known mode (MODE_FLAGS), or auto
        self.policy = None              # a program stop's filters (program.dsd_policy)
        self._groups_dir = None
        self.mute = False               # the scanner's per-call verdict: drop this voice

    @staticmethod
    def available(binary=BINARY):
        return os.path.isfile(binary) and os.access(binary, os.X_OK)

    def args(self):
        a = [self.binary, MODE_FLAGS.get(self.mode, "-fa"), "-T", "-i", f"tcp:127.0.0.1:{self.pcm.port}",
             "-s", str(PCM_RATE), "-U", str(self.rig.port),
             "-o", f"udp:127.0.0.1:{self.voice.port}",
             "--api", str(self.api_port), "--frontend", "none"]
        if self.rec_dir and self.recording:
            a += ["-P", "-7", self.rec_dir,
                  "--wav-journal", os.path.join(self.rec_dir, self.JOURNAL)]
        return a + self._policy_args()

    def _policy_args(self):
        """A program stop's policy (program.dsd_policy) as dsd-neo options:
        the receive filters as given, and the talkgroups as a group list
        written for this stop, with -W when only its A rows are followed.
        A list that cannot be written is left out: the scanner still mutes
        calls it rejects."""
        pol = self.policy
        if not pol:
            return []
        a = [str(x) for x in pol.get("args", [])]
        rows = pol.get("groups") or []
        if rows or pol.get("allow_only"):
            try:
                if self._groups_dir is None:
                    self._groups_dir = tempfile.mkdtemp(prefix="sdrscannerpy-dsd-")
                path = os.path.join(self._groups_dir, "groups.csv")
                with open(path, "w") as fh:
                    fh.write("id,mode,name\n")
                    for tg, mode in rows:
                        fh.write(f"{int(tg)},{'B' if mode == 'B' else 'A'},\n")
                    if pol.get("allow_only"):
                        fh.write("*,B,\n")          # every other talkgroup
                a += ["-G", path] + (["-W"] if pol.get("allow_only") else [])
            except OSError:
                pass
        return a

    def _journal(self):
        return os.path.join(self.rec_dir, self.JOURNAL) if self.rec_dir else None

    def recorded(self):
        """Calls dsd-neo has saved since this stop began: a list of dicts
        (file, seconds, system, talkgroup, source), files relative to
        `rec_dir`. After `end()`, the calls published up to that moment."""
        if self._ended_calls is not None:
            return list(self._ended_calls)
        return self._read_journal(self._journal_at)[0]

    def _read_journal(self, start):
        """Published calls from byte `start` on, and the offset read to."""
        path = self._journal()
        if not path or not os.path.exists(path):
            return [], start
        out = []
        with open(path, "rb") as fh:
            fh.seek(start)
            while True:
                line = fh.readline()
                if not line.endswith(b"\n"):       # not yet complete: read later
                    break
                try:
                    j = json.loads(line)
                except ValueError:
                    continue
                if j.get("type") != "publish" or j.get("failed") or not j.get("file"):
                    continue
                out.append(dict(file=os.path.basename(j["file"]),
                                seconds=round((j.get("duration_ms") or 0) / 1000, 1),
                                system=j.get("system", ""), talkgroup=j.get("target", ""),
                                source=j.get("source", "")))
            start = fh.tell() - len(line) if line and not line.endswith(b"\n") else fh.tell()
        return out, start

    def start(self):
        if self.proc and self.proc.poll() is None:
            return
        if getattr(self, "_log", None):
            self._log.close()
        self._log = log = open(self.log_path, "ab") if self.log_path else subprocess.DEVNULL
        if not self.log_path:
            self._log = None
        # Its own session, so close() can end the AppImage and what it runs.
        self.proc = subprocess.Popen(self.command or self.args(), stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=log, start_new_session=True)
        if self.api is None:
            self.api = ApiClient(self._calls, self._system, port=self.api_port,
                                 on_access=self._access)

    def running(self):
        return bool(self.proc and self.proc.poll() is None)

    def _kill(self, grace_s, proc=None):
        """End dsd-neo and what the AppImage runs: TERM, then KILL after
        `grace_s` (0 kills at once)."""
        proc = proc or self.proc
        if not (proc and proc.poll() is None):
            return
        sigs = [signal.SIGTERM, signal.SIGKILL] if grace_s else [signal.SIGKILL]
        for sig in sigs:
            try:
                os.killpg(proc.pid, sig)
                proc.wait(timeout=grace_s or 2)
                return
            except ProcessLookupError:
                return
            except subprocess.TimeoutExpired:
                continue

    def begin(self, f, mode=None, policy=None):
        """Hold f: a fresh dsd-neo, for `mode` alone when it is known, and
        with a program stop's `policy` (program.dsd_policy) when given."""
        self.active = False             # refuse the old process's last retunes
        self.mode = mode if mode in MODE_FLAGS else None
        self.policy = policy
        # The last stop's dsd-neo was stopped by end(), in the background,
        # during the sweep that led here; this normally returns at once.
        if self._reaper:
            self._reaper.join(timeout=3)
            self._reaper = None
        self._kill(0)                   # one end() never stopped, or stuck
        self.pcm.reset()                # the new dsd-neo gets this stop's audio only
        self.seq += 1
        self._ended_calls = None
        path = self._journal()
        if path:
            os.makedirs(self.rec_dir, exist_ok=True)
            self._journal_at = os.path.getsize(path) if os.path.exists(path) else 0
        # dsd-neo starts afresh for every stop and the old one has ended,
        # so this is where its log can be cut down to size: before the new
        # one opens it, and before this stop's starting offset is taken.
        if self.log_path:
            paths.rotate(self.log_path)
        self._log_at = (os.path.getsize(self.log_path)
                        if self.log_path and os.path.exists(self.log_path) else 0)
        self.access = collections.Counter()
        self.p25_header = self.p25_late = 0   # this stop's P25 joins (p25_joins)
        self._p25_in = False
        self.start()
        self.f = f
        self.calls = []
        self.system = None              # the last stop's site is not this one's
        self.tap = DiscriminatorTap()
        self.active = True

    def push(self, bb):
        if self.active:
            self.pcm.push(self.tap.process(bb))

    def read_codes(self):
        """Count the access codes dsd-neo has logged since the stop began
        (whole lines only; the rest waits for the next read)."""
        if not (self.active and self.log_path and self.log_codes_on):
            return
        try:
            if not os.path.exists(self.log_path):
                return
            with open(self.log_path, "rb") as fh:
                fh.seek(self._log_at)
                data = fh.read(4 << 20)
            end = data.rfind(b"\n") + 1
            if not end:
                return
            self._log_at += end
            # Every synced frame, a DMR repeater's idle ones too: the
            # scanner's sign that the channel is still digital between calls.
            self.sync_n += ANSI.sub(b"", data[:end]).count(b"Sync:")
            h, l, self._p25_in = p25_joins(data[:end], self._p25_in)
            self.p25_header += h
            self.p25_late += l
            found = log_codes(data[:end])
            if found:
                self._count(found)
            self._log_fails = 0
        except Exception as e:          # any failure: the API's codes carry on
            self._log_fails += 1
            if self._log_fails >= 3:
                self.log_codes_on = False
                print(f"digital: reading access codes from dsd-neo's log is off for this session "
                      f"after three failures ({type(e).__name__}: {e}); the API's codes are still read",
                      flush=True)

    def end(self):
        self.read_codes()               # before active goes off: this stop's last lines
        self.active = False
        if self._ended_calls is not None:
            return                      # already ended
        self._ended_calls, self._journal_read = self._read_journal(self._journal_at)
        proc = self.proc
        if proc and proc.poll() is None:
            self._reaper = threading.Thread(target=self._reap, daemon=True,
                                            args=(proc, 1 if self.recording else 0,
                                                  self.seq, self._journal_read))
            self._reaper.start()

    def _reap(self, proc, grace_s, seq, read_to):
        """Stop one stop's dsd-neo; keep any call it published while
        closing, for that stop's Heard entry."""
        self._kill(grace_s, proc)
        calls, _ = self._read_journal(read_to)
        if calls:
            self.late.append((seq, calls))

    def _tune(self, hz):
        if not self.active or self.on_tune is None:
            return False
        self.f = hz
        self.on_tune(hz)
        return True

    def _voice(self, a):
        # Muted: a call the program does not play. Neither heard nor
        # counted, so it does not hold the stop open either.
        if self.active and not self.mute:
            self.voice_n += 1
            self.on_voice(a)

    def _calls(self, calls):
        self.calls = calls if self.active else []
        for c in self.calls:
            self._access(c.get("access"))

    def _access(self, a):
        if self.active and a:
            self._count([dict(a, source="api")])

    def _count(self, found):
        # Swapped, not changed in place: the radio thread reads it.
        c = self.access.copy()
        for a in found:
            c[(a["kind"], a["value"], a["raw_kind"], a["source"])] += 1
        self.access = c

    def _system(self, msg):
        self.system = msg

    def close(self):
        self.active = False
        if self._groups_dir:
            import shutil
            shutil.rmtree(self._groups_dir, ignore_errors=True)
        if self.api:
            self.api.close()
        self._kill(3)
        for srv in (self.pcm, self.rig):
            srv.close()
        self.voice.close()
