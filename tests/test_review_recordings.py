"""tools/review_recordings.py: picking recordings and saving notes."""
import importlib.util
import json
import os
import threading
import urllib.error
import urllib.request
import wave
from http.server import ThreadingHTTPServer

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "review_recordings", os.path.join(HERE, "..", "tools", "review_recordings.py"))
rr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rr)


def wav(path, seconds):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rr.AUDIO_RATE)
        w.writeframes(b"\0\0" * int(seconds * rr.AUDIO_RATE))


@pytest.fixture
def state(tmp_path):
    rec = tmp_path / "audio_recordings"
    rec.mkdir()
    heard = [
        # Noise, stamped one second before its file: still joins.
        dict(f=436225000, utc="2026-12-21T19:38:20Z", time="14:38:20", seconds=30, peak=12.0,
             classes=[["White noise", 0.6], ["Noise", 0.4], ["Static", 0.1]], voice=0.01),
        dict(f=436225000, utc="2026-12-21T19:50:00Z", time="14:50:00", seconds=30, peak=12.0,
             classes=[["Noise", 0.7]], voice=0.0),
        dict(f=446100000, utc="2026-12-21T19:44:26Z", time="14:44:26", seconds=30, peak=29.0,
             classes=[["Speech", 0.9]], voice=0.94, tone=69.3),
        # A digital stop with almost no audio: too short to list.
        dict(f=441000000, utc="2026-12-21T19:41:22Z", time="14:41:22", seconds=3.5,
             digital=dict(protocol="DMR"), classes=None),
    ]
    (tmp_path / "scanner_heard.json").write_text(json.dumps(heard))
    wav(str(rec / "20261221T193821Z_436.2250MHz_NFM.wav"), 29.6)
    wav(str(rec / "20261221T195000Z_436.2250MHz_NFM.wav"), 10)
    wav(str(rec / "20261221T194426Z_446.1000MHz_NFM.wav"), 30)
    wav(str(rec / "20261221T194122Z_441.0000MHz_NFM.wav"), 0.1)
    wav(str(rec / "20261221T120000Z_446.5000MHz_NFM.wav"), 30)     # not in Heard
    return tmp_path


def test_pick_joins_heard_within_a_second_and_keeps_the_longest(state):
    sel = rr.pick(str(state))
    assert [r["file"] for r in sel] == ["20261221T194426Z_446.1000MHz_NFM.wav",
                                        "20261221T193821Z_436.2250MHz_NFM.wav"]
    assert [r["kind"] for r in sel] == ["speech", "noise"]          # grouped in GROUPS order
    assert sel[0]["tone"] == 69.3 and sel[1]["audio_s"] == 29.6 and [r["n"] for r in sel] == [1, 2]
    assert len(rr.pick(str(state), per_freq=2)) == 3
    assert [r["hz"] for r in rr.pick(str(state), freqs=[436225000])] == [436225000]


def test_page_serves_selected_files_only_and_saves_notes(state):
    folder = state / "reviews" / "t"
    rr.main(["--state-dir", str(state), "--data-dir", str(state), "--review", str(folder), "--pick-only"])
    review = rr.Review(str(folder))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), rr.handler(review, str(state / "audio_recordings")))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        body = urllib.request.urlopen(base + "/").read().decode()
        assert body.count("data-file=") == 2 and "446.1000 MHz" in body
        name = review.sel[0]["file"]
        assert urllib.request.urlopen(f"{base}/wav/{name}").read()[:4] == b"RIFF"
        for bad in ("/wav/20261221T120000Z_446.5000MHz_NFM.wav", "/wav/..%2Fscanner_heard.json"):
            with pytest.raises(urllib.error.HTTPError):
                urllib.request.urlopen(base + bad)
        req = urllib.request.Request(base + "/notes", headers={"Content-Type": "application/json"},
                                     data=json.dumps({"file": name, "kind": "voice",
                                                      "note": "clear"}).encode())
        assert urllib.request.urlopen(req).read() == b"ok"
        assert json.load(open(folder / "notes.json")) == {name: {"kind": "voice", "note": "clear"}}
        assert 'notes[f]' in urllib.request.urlopen(base + "/").read().decode()
    finally:
        srv.shutdown()


def test_decoded_calls_join_their_digital_stop(state):
    dig = state / "audio_recordings" / "digital"
    dig.mkdir()
    wav(str(dig / "call one.wav"), 4)                    # a space, as a talkgroup name may give
    t = 1797882082                                       # 19:41:22Z, the DMR stop's start
    (dig / "calls.jsonl").write_text(
        json.dumps(dict(type="publish", file="calls/call one.wav", start=t + 5, duration_ms=4000,
                        system="DMR", target="99", source="77")) + "\n"
        + json.dumps(dict(type="publish", file="calls/missing.wav", start=t)) + "\n")
    rows = rr.decoded_calls(str(state))
    assert len(rows) == 1 and rows[0]["file"] == "digital/call one.wav"
    assert rows[0]["hz"] == 441000000 and rows[0]["kind"] == "decoded"
    assert "talkgroup 99" in rows[0]["why"] and rows[0]["audio_s"] == 4.0


def test_recordings_folder_comes_from_the_scanner_settings(state, tmp_path):
    # Nothing set: the default data folder's audio_recordings/.
    assert rr.recordings_dir(str(state)) == os.path.join(rr.paths.DATA_DIR, "audio_recordings")
    (state / "scanner_settings.json").write_text(json.dumps({"data_dir": "/x/data"}))
    assert rr.recordings_dir(str(state)) == "/x/data/audio_recordings"
    (state / "scanner_settings.json").write_text(json.dumps({"recordings_dir": "/x/clips"}))
    assert rr.recordings_dir(str(state)) == "/x/clips"
