"""The pieces dsd-neo talks to (trunk.py), without dsd-neo: the rigctl
subset, the PCM stream, the discriminator tap and the voice return.

    cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python -m pytest -q tests/test_trunk.py
"""
import json
import os
import socket
import threading
import time

import numpy as np
import pytest

from demod import AUDIO_RATE
from trunk import (PCM_RATE, ApiClient, DiscriminatorTap, PcmServer, RigctlServer,
                   VoiceReceiver)


def ask(port, *lines):
    """Send rigctl lines on one connection; return the text received
    ("m" answers with two lines, everything else with one)."""
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        out, want = b"", 0
        for line in lines:
            s.sendall(line.encode() + b"\n")
            want += 2 if line == "m" else 1
            while out.count(b"\n") < want:
                out += s.recv(4096)
        return out.decode()


def test_rigctl_speaks_what_dsd_neo_sends():
    tuned = []
    srv = RigctlServer(lambda hz: tuned.append(hz) or hz < 1_300_000_000,
                       lambda: tuned[-1] if tuned else 154_000_000, port=0)
    try:
        assert ask(srv.port, "f") == "154000000\n"
        assert ask(srv.port, "F 851375000") == "RPRT 0\n"
        assert tuned == [851_375_000]
        assert ask(srv.port, "f") == "851375000\n"
        assert ask(srv.port, "F 2000000000") == "RPRT -9\n"         # refused
        assert ask(srv.port, "M NFM 12500", "m") == "RPRT 0\nNFM\n12500\n"
        assert ask(srv.port, "M AM 8000") == "RPRT -11\n"            # narrow FM only
        assert ask(srv.port, "M FM 0", "m") == "RPRT 0\nFM\n12500\n"
        assert ask(srv.port, "\\dump_state") == "RPRT -11\n"
    finally:
        srv.close()


def test_rigctl_reply_split_across_reads():
    tuned = []
    srv = RigctlServer(lambda hz: tuned.append(hz) or True, lambda: 0, port=0)
    try:
        with socket.create_connection(("127.0.0.1", srv.port), timeout=5) as s:
            s.sendall(b"F 4625")
            time.sleep(0.1)
            s.sendall(b"62500\nf\n")
            got = b""
            while got.count(b"\n") < 2:
                got += s.recv(100)
        assert tuned == [462_562_500] and got == b"RPRT 0\n0\n"
    finally:
        srv.close()


def test_pcm_server_streams_s16le_and_drops_a_backlog():
    srv = PcmServer(port=0, max_backlog_s=0.1)
    try:
        c = socket.create_connection(("127.0.0.1", srv.port), timeout=5)
        end = time.monotonic() + 5
        while not srv.connected and time.monotonic() < end:
            time.sleep(0.02)
        x = np.linspace(-1, 1, 480)
        srv.push(x)
        got = b""
        while len(got) < 960:
            got += c.recv(4096)
        y = np.frombuffer(got[:960], "<i2")
        assert y[0] == -32767 and y[-1] == 32767 and len(y) == 480
        # A client that stops reading costs at most max_backlog, never the pusher.
        for _ in range(200):
            srv.push(np.zeros(4800))                  # 20 s of audio, unread
        assert all(len(k["buf"]) <= srv.max_backlog for k in srv.clients)
        c.close()
    finally:
        srv.close()


def test_pcm_server_keeps_audio_from_before_dsd_neo_connects():
    # dsd-neo takes a second or more to connect; the stop's start must not
    # be lost meanwhile. reset() is a new stop: none of the old one's audio.
    srv = PcmServer(port=0, max_pending_s=0.5)
    try:
        srv.push(np.full(48_000, 0.5))                # 1 s, more than kept
        srv.reset()
        srv.push(np.full(4800, -0.5))                 # this stop's first 100 ms
        srv.push(np.full(48_000, 0.25))               # and 1 s more
        assert len(srv.pending) == srv.max_pending    # the newest half second
        c = socket.create_connection(("127.0.0.1", srv.port), timeout=5)
        got = b""
        while len(got) < srv.max_pending:
            got += c.recv(65536)
        y = np.frombuffer(got[:srv.max_pending], "<i2")
        assert len(y) == 24_000 and np.all(y == int(0.25 * 32767))
        assert not srv.pending
        # reset() lets go of the old client: later audio is pending again.
        srv.reset()
        assert srv.connected == 0
        srv.push(np.full(480, 0.1))
        assert len(srv.pending) == 960
        c.close()
    finally:
        srv.close()


def test_discriminator_tap_recovers_fm_at_48k():
    fs, dev, tone = AUDIO_RATE, 1_800.0, 1_200.0      # C4FM's outer deviation
    t = np.arange(fs) / fs
    bb = np.exp(1j * (dev / tone) * np.sin(2 * np.pi * tone * t))
    tap = DiscriminatorTap(fs)
    y = np.concatenate([tap.process(bb[i:i + 1250]) for i in range(0, fs, 1250)])
    assert abs(len(y) - PCM_RATE) < 200
    y = y[200:]
    spec = np.abs(np.fft.rfft(y * np.hanning(len(y))))
    peak = np.fft.rfftfreq(len(y), 1 / PCM_RATE)[np.argmax(spec)]
    assert abs(peak - tone) < 5
    assert abs(np.max(np.abs(y)) - dev / 6_250) < 0.03            # 1.0 = 6.25 kHz
    # Below 300 Hz survives too: the voice band-pass is not in this path.
    bb = np.exp(1j * (600.0 / 100.0) * np.sin(2 * np.pi * 100.0 * t))
    tap = DiscriminatorTap(fs)
    y = tap.process(bb)[200:]
    assert np.max(np.abs(y)) > 0.08


def test_voice_receiver_takes_8k_stereo_to_scanner_rate():
    got = []
    rx = VoiceReceiver(got.append, port=0)
    try:
        t = np.arange(8000) / 8000
        mono = (0.5 * np.sin(2 * np.pi * 400 * t) * 32767).astype("<i2")
        stereo = np.repeat(mono, 2)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            for i in range(0, len(stereo), 320):
                s.sendto(stereo[i:i + 320].tobytes(), ("127.0.0.1", rx.port))
        # Wait for all of it: the receiver thread may still be on the last
        # packets when most have arrived (a busy CI runner showed 48 of 50).
        end = time.monotonic() + 10
        while sum(map(len, got)) < AUDIO_RATE - 400 and time.monotonic() < end:
            time.sleep(0.05)
        y = np.concatenate(got)
        assert abs(len(y) - AUDIO_RATE) < 400
        y = y[400:]
        peak = np.fft.rfftfreq(len(y), 1 / AUDIO_RATE)[np.argmax(np.abs(np.fft.rfft(y)))]
        assert abs(peak - 400) < 5
    finally:
        rx.close()


def test_api_client_reads_calls_and_system():
    """A stand-in for dsd-neo's API: welcome, then telemetry lines. The
    client subscribes, keeps only active slots, and reconnects after the
    server drops it."""
    lsock = socket.socket()
    lsock.bind(("127.0.0.1", 0))
    lsock.listen()
    port = lsock.getsockname()[1]
    subscribed = []

    def serve():
        for _ in range(2):
            conn, _ = lsock.accept()
            f = conn.makefile("rwb", buffering=0)
            f.write(b'{"type":"welcome","protocol":1,"auth_required":false}\n')
            subscribed.append(json.loads(f.readline()))
            f.write(json.dumps({"type": "call", "seq": 1, "slots": [
                {"slot": 0, "state": 2, "name": "Dispatch", "tg_id": 101,
                 "tg_label": "Dispatch", "src_id": 7, "src_label": "Unit 7",
                 "protocol_label": "P25p1", "frequency_hz": 851375000, "enc": False},
                {"slot": 1, "state": 3, "tg_id": 202}]}).encode() + b"\n")
            f.write(b'{"type":"system","seq":2,"protocol":"P25p1","cc_freq_hz":851037500}\n')
            f.write(b'{"id":1,"ok":true,"topics":["call","system"]}\n')
            time.sleep(0.1)
            f.close()
            conn.close()

    threading.Thread(target=serve, daemon=True).start()
    calls, systems = [], []
    api = ApiClient(calls.append, systems.append, port=port, retry_s=0.05)
    try:
        end = time.monotonic() + 5
        while len(calls) < 2 and time.monotonic() < end:
            time.sleep(0.02)
        assert len(subscribed) == 2, "did not reconnect"
        assert subscribed[0]["cmd"] == "subscribe"
        assert set(subscribed[0]["topics"]) == {"call", "system"}
        assert calls[0] == [{"slot": 0, "talkgroup": 101, "name": "Dispatch", "source": 7,
                             "source_label": "Unit 7", "protocol": "P25p1", "mhz": 851.375,
                             "encrypted": False, "emergency": False, "access": None}]
        assert systems[0]["cc_freq_hz"] == 851037500
    finally:
        api.close()
        lsock.close()


def test_api_client_reads_access_codes_from_calls_and_events():
    """The access code (NAC, color code, RAN) per call slot and on the
    event topic, which is subscribed to on its own. Made-up values."""
    from trunk import access, access_text, EVENT_KINDS, RECEIVE_KINDS
    lsock = socket.socket()
    lsock.bind(("127.0.0.1", 0))
    lsock.listen()
    port = lsock.getsockname()[1]
    subscribed = []

    def serve():
        conn, _ = lsock.accept()
        f = conn.makefile("rwb", buffering=0)
        f.write(b'{"type":"welcome","protocol":1,"auth_required":false}\n')
        subscribed.append(json.loads(f.readline()))
        subscribed.append(json.loads(f.readline()))
        f.write(json.dumps({"type": "call", "seq": 1, "slots": [
            {"slot": 0, "state": 2, "tg_id": 101, "protocol_label": "P25p1",
             "receive_kind": 3, "receive_value": 0x123},
            {"slot": 1, "state": 2, "tg_id": 102, "receive_kind": 6, "receive_value": 0}]}).encode() + b"\n")
        f.write(json.dumps({"type": "event", "seq": 2, "access_code_kind": 1, "access_code": 7}).encode() + b"\n")
        f.write(json.dumps({"type": "event", "seq": 3, "event": {"access_code_kind": 9, "access_code": 4}}).encode() + b"\n")
        f.write(json.dumps({"type": "event", "seq": 4, "text": "no code here"}).encode() + b"\n")
        time.sleep(0.3)
        f.close()
        conn.close()

    threading.Thread(target=serve, daemon=True).start()
    calls, codes = [], []
    api = ApiClient(calls.append, port=port, retry_s=5, on_access=codes.append)
    try:
        end = time.monotonic() + 5
        while len(codes) < 2 and time.monotonic() < end:
            time.sleep(0.02)
        assert subscribed[1] == {"id": 2, "cmd": "subscribe", "topics": ["event"]}
        assert calls[0][0]["access"] == {"kind": "NAC", "value": 0x123, "raw_kind": 3}
        assert calls[0][1]["access"] is None                       # kind 6: no code
        assert codes == [{"kind": "CC", "value": 7, "raw_kind": 1},
                         {"kind": "kind 9", "value": 4, "raw_kind": 9}]   # unknown: kept as its number
    finally:
        api.close()
        lsock.close()
    assert access_text(access(3, 0x123, RECEIVE_KINDS)) == "NAC 123"
    assert access_text(access(3, 0x5, RECEIVE_KINDS)) == "NAC 005"
    assert access_text(access(2, 12, RECEIVE_KINDS)) == "RAN 12"
    assert access(0, 1, RECEIVE_KINDS) is None and access(1, None, EVENT_KINDS) is None


LOG = (b"\x1b[0m10:00:01 Sync: +P25p1 WACN: ABCDE; SYS: 123; NAC/CC: 1A2; RFSS: 001; Site: 001;  TSBK\n"
       b"10:00:01 Sync: +P25p1  [tolerant sync, 2 sign errors, dropped: NAC 1A3, 1 corrections, parity agreed]\n"
       b"10:00:02 Sync: +DMR  [slot1]  slot2  | Color Code=07 | CSBK \n"
       b"10:00:02 Sync: +DMR  [slot1]  slot2  | Color Code=XX | VC1\n"
       b"10:00:03 NXDN - RAN: 12; \n"
       b"10:00:03 NXDN - RAN: --; \n"
       b"  LRA [01] WACN [ABCDE] SYSID [123] NAC [456]\n")


def test_access_codes_are_read_from_dsd_neos_log():
    """Made-up values in the formats of the bundled binary: NAC in hex on
    a sync line, color code and RAN in decimal. A dropped NAC, an unread
    code and a neighbor site's NAC are not this channel's."""
    from trunk import log_codes
    assert [(a["kind"], a["value"]) for a in log_codes(LOG)] == [("NAC", 0x1A2), ("CC", 7), ("RAN", 12)]


def test_digital_counts_the_logged_codes_of_this_stop_only(tmp_path):
    from trunk import Digital
    log = tmp_path / "dsd-neo.log"
    log.write_bytes(LOG)                                           # an earlier stop's lines
    d = Digital(lambda a: None, command=["sleep", "60"], log_path=str(log))
    try:
        d.begin(441_000_000)
        with open(log, "ab") as fh:
            fh.write(LOG[:100] + b"\n" + LOG[100:150])            # then half a line
        d.read_codes()
        assert d.access == {("NAC", 0x1A2, None, "log"): 1}
        with open(log, "ab") as fh:
            fh.write(b"\n10:00:09 Sync: +DMR  slot1 [slot2] | Color Code=03 | IDLE \n")
        d.end()                                                    # reads the rest first
        assert d.access[("CC", 3, None, "log")] == 1 and sum(d.access.values()) == 2
    finally:
        d.close()


def test_a_log_that_cannot_be_read_turns_log_codes_off_not_the_stop(tmp_path, capsys):
    """Three failures in a row switch log reading off for the session; the
    API's codes are still counted and nothing raises."""
    from trunk import Digital
    d = Digital(lambda a: None, command=["sleep", "60"], log_path=str(tmp_path / "dsd-neo.log"))
    try:
        d.begin(441_000_000)
        d.log_path = str(tmp_path)                                 # a folder: every read fails
        for _ in range(3):
            d.read_codes()
        assert not d.log_codes_on
        assert "the API's codes are still read" in capsys.readouterr().out
        d._access({"kind": "NAC", "value": 0x123, "raw_kind": 3})
        d.end()
        assert d.access == {("NAC", 0x123, 3, "api"): 1}
    finally:
        d.close()


def test_digital_counts_this_stops_access_codes():
    from trunk import Digital
    d = Digital(lambda a: None, command=["sleep", "60"])
    try:
        d._access({"kind": "CC", "value": 1, "raw_kind": 1})       # no stop yet: ignored
        d.begin(146_000_000)
        d._calls([{"access": {"kind": "NAC", "value": 0x123, "raw_kind": 3}}, {"access": None}])
        d._access({"kind": "NAC", "value": 0x123, "raw_kind": 2})
        assert d.access == {("NAC", 0x123, 3, "api"): 1, ("NAC", 0x123, 2, "api"): 1}
        d.end()
        d.begin(146_100_000)
        assert not d.access                                        # the last stop's codes are not this one's
    finally:
        d.end()
        d.close()


def test_digital_runs_dsd_neo_and_gates_retunes_to_a_hold():
    from trunk import Digital
    tuned, voice = [], []
    d = Digital(voice.append, command=["sleep", "60"])
    d.on_tune = tuned.append
    try:
        args = d.args()
        assert f"tcp:127.0.0.1:{d.pcm.port}" in args and str(d.rig.port) in args
        assert f"udp:127.0.0.1:{d.voice.port}" in args and "-T" in args
        assert ask(d.rig.port, "F 851012500") == "RPRT -9\n"   # no hold: refused
        d.begin(154_000_000)
        assert d.running()
        assert ask(d.rig.port, "f") == "154000000\n"
        assert ask(d.rig.port, "F 851012500") == "RPRT 0\n"
        assert tuned == [851_012_500] and d.f == 851_012_500
        # Voice counts only during a hold.
        stereo = np.zeros(640, "<i2").tobytes()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(stereo, ("127.0.0.1", d.voice.port))
            end = time.monotonic() + 3
            while d.voice_n == 0 and time.monotonic() < end:
                time.sleep(0.02)
            assert d.voice_n == 1
            d.end()
            s.sendto(stereo, ("127.0.0.1", d.voice.port))
            time.sleep(0.3)
            assert d.voice_n == 1
        pid = d.proc.pid
    finally:
        d.close()
    assert not d.running()
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_each_digital_stop_starts_a_fresh_dsd_neo():
    """A dsd-neo locked onto one trunked system keeps following it; the next
    stop must not inherit that, so every begin starts a new process."""
    from trunk import Digital
    d = Digital(lambda a: None, command=["sleep", "60"])
    try:
        d.begin(154_000_000)
        first = d.proc
        d.end()
        d.begin(464_750_000)
        assert d.running() and d.proc is not first
        assert first.poll() is not None          # the old one is gone
        assert d.f == 464_750_000 and d.system is None and d.calls == []
    finally:
        d.close()
    assert not d.running()


def test_recording_asks_dsd_neo_for_per_call_files_and_reads_its_journal(tmp_path):
    from trunk import Digital
    rec = str(tmp_path / "digital")
    d = Digital(lambda a: None, command=["sleep", "60"], rec_dir=rec)
    try:
        assert "-P" not in d.args()                       # off until the scanner says
        d.recording = True
        a = d.args()
        assert a[a.index("-7") + 1] == rec and "-P" in a
        journal = os.path.join(rec, "calls.jsonl")
        assert a[a.index("--wav-journal") + 1] == journal
        os.makedirs(rec)
        with open(journal, "w") as fh:                    # a call from an earlier stop
            fh.write(json.dumps(dict(type="publish", file="calls/old.wav", duration_ms=900)) + "\n")
        d.begin(154_000_000)
        assert d.recorded() == []                         # only this stop's calls
        with open(journal, "a") as fh:                    # the format dsd-neo writes
            fh.write(json.dumps({"v": 1, "type": "publish", "t": 1797904622, "id": "x-2",
                                 "file": "calls/20261221_205702_62741_P25_TG_101.wav",
                                 "start": 1797904621, "duration_ms": 4680, "failed": False,
                                 "system": "P25", "target": "101", "source": "2001"}) + "\n")
            fh.write(json.dumps({"v": 1, "type": "link", "id": "x-2", "row": 3}) + "\n")
            fh.write("not json\n")
        assert d.recorded() == [dict(file="20261221_205702_62741_P25_TG_101.wav", seconds=4.7,
                                     system="P25", talkgroup="101", source="2001")]
    finally:
        d.close()


def test_end_stops_dsd_neo_in_the_background_and_keeps_a_call_saved_while_closing(tmp_path):
    """end() returns at once; dsd-neo's shutdown (TERM, then a call file
    closed and published) happens off the radio loop, the call lands in
    `late` tagged with its stop, and the next begin() does not wait."""
    import sys
    import time
    from trunk import Digital
    rec = str(tmp_path / "digital")
    os.makedirs(rec)
    journal = os.path.join(rec, "calls.jsonl")
    script = tmp_path / "fake_dsd.py"
    script.write_text(
        "import json, signal, sys, time\n"
        "def bye(*_):\n"
        "    time.sleep(0.4)                     # closing a call file\n"
        f"    open({journal!r}, 'a').write(json.dumps(dict(type='publish',"
        " file='late.wav', duration_ms=2000, system='DMR', target='700')) + '\\n')\n"
        "    sys.exit(0)\n"
        "signal.signal(signal.SIGTERM, bye)\n"
        "while True: time.sleep(0.05)\n")
    d = Digital(lambda a: None, command=[sys.executable, str(script)], rec_dir=rec)
    d.recording = True
    try:
        d.begin(453_000_000)
        time.sleep(0.5)                                   # let it install its handler
        t = time.monotonic()
        d.end()
        assert time.monotonic() - t < 0.1                 # no waiting in the radio loop
        assert d.recorded() == []                         # nothing published before end()
        time.sleep(1.0)                                   # the sweep to the next stop
        t = time.monotonic()
        d.begin(454_000_000)
        assert time.monotonic() - t < 0.2                 # the old one is already gone
        assert d.late == [(1, [dict(file="late.wav", seconds=2.0, system="DMR",
                                    talkgroup="700", source="")])]
    finally:
        d.close()


def test_late_calls_join_their_stops_heard_entry():
    from scanner import Scanner, SimRadio

    class D:
        rec_dir, late, seq = "/rec", [], 0

    s = Scanner(SimRadio(tx=[]), enabled={"2m"})
    s.digital = D()
    s.heard = [dict(type="log", id="a", f=453_000_000, digital=dict(voice=True))]
    s._dig_stops = {4: "a"}
    s.digital.late.append((4, [dict(file="late.wav", seconds=2.0)]))
    s.step()
    assert s.heard[0]["calls"] == [dict(file="late.wav", seconds=2.0, path="/rec/late.wav")]
    assert s.heard[0]["voice_type"] == "digital" and s.digital.late == []


def test_a_program_stop_hands_dsd_neo_its_filters_and_talkgroups():
    # Made-up code and talkgroups.
    from trunk import Digital
    d = Digital(lambda a: None, command=["sleep", "60"])
    try:
        assert "-G" not in d.args() and "--nac-allow" not in d.args()
        d.policy = dict(args=["--nac-allow", "123"], groups=[(10, "A"), (20, "B")], allow_only=True)
        a = d.args()
        assert a[a.index("--nac-allow") + 1] == "123" and "-W" in a
        path = a[a.index("-G") + 1]
        with open(path) as fh:
            assert fh.read() == "id,mode,name\n10,A,\n20,B,\n*,B,\n"
        # Blocks alone: no catch-all row, no -W.
        d.policy = dict(args=[], groups=[(20, "B")], allow_only=False)
        a = d.args()
        with open(a[a.index("-G") + 1]) as fh:
            assert fh.read() == "id,mode,name\n20,B,\n"
        assert "-W" not in a
        # Voice the scanner has muted is dropped, and not counted.
        d.active, d.mute = True, True
        n = d.voice_n
        d._voice(b"\0\0" * 160)
        assert d.voice_n == n
    finally:
        d.close()
    assert not os.path.exists(path)


def test_a_call_too_short_or_silent_to_hold_speech_is_not_kept(tmp_path):
    # The decoder marked a weak DMR stop "voice decoded" on a 0.18 s clip
    # peaking at 57 (2026-12-23). Such clips are deleted, and a stop whose
    # only calls were those is not counted as voice.
    import wave
    import numpy as np
    from scanner import Scanner, SimRadio, audible_call

    def clip(name, seconds, peak):
        a = (peak * np.sin(np.arange(int(8000 * seconds)) * 0.3)).astype(np.int16)
        with wave.open(str(tmp_path / name), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
            w.writeframes(a.tobytes())
        return dict(file=name, seconds=round(seconds, 1))

    short, quiet, good = clip("short.wav", 0.18, 15000), clip("quiet.wav", 2.0, 57), clip("good.wav", 2.0, 9000)
    assert not audible_call(str(tmp_path / "short.wav"))
    assert not audible_call(str(tmp_path / "quiet.wav"))
    assert audible_call(str(tmp_path / "good.wav"))
    assert audible_call(str(tmp_path / "missing.wav"))     # unreadable: kept, not guessed at

    class D:
        rec_dir, late, seq = str(tmp_path), [], 0

    s = Scanner(SimRadio(tx=[]), enabled={"2m"})
    s.digital = D()
    assert s._audible_calls([short, quiet, good]) == [good]
    assert not (tmp_path / "short.wav").exists() and not (tmp_path / "quiet.wav").exists()

    # A late call that is real makes a "no voice" stop a voice one.
    s.heard = [dict(type="log", id="a", f=453_000_000, why="time up; DMR, no voice decoded",
                    digital=dict(voice=False))]
    s._dig_stops = {1: "a"}
    s.digital.late.append((1, [dict(good)]))
    s.step()
    assert s.heard[0]["digital"]["voice"] and s.heard[0]["why"] == "time up; DMR, voice decoded"
