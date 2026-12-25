"""Tests for the experimental voice/music detection (classify.py) and for
loading its runtime only when it is used.
No radio needed. The YAMNet test is skipped if tools/fetch_yamnet.sh has not run.
"""
import json
import os
import subprocess
import sys
import time
import wave

import numpy as np
import pytest

from scanner import Scanner, SimRadio, lock_events

HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sdrscannerpy")
HAVE_MODEL = os.path.exists(os.path.join(HERE, "models", "yamnet.tflite"))


class FakeModel:
    """Stands in for YAMNet: returns the scores it is told to."""
    def __init__(self, voice, music, top):
        self.r = (voice, music, top)

    def scores(self, x16):
        assert len(x16) == 15_600
        return self.r


def scanner_with(model, tmp_path, fire=(), saved=None):
    """A scanner on one always-on channel, with the sound checks in `fire`
    switched on (each with its default action, Pass over)."""
    import classify
    exp = classify.Experiment(model=model, rec_dir=str(tmp_path), sync=True)
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05)]           # always on
    s = Scanner(SimRadio(tx=tx), enabled={"2m"}, tap=exp)
    for k in fire:
        s._set_check(k, True)
    return s, exp


def test_music_check_passes_over_music(tmp_path):
    s, _ = scanner_with(FakeModel(0.05, 0.9, "Music"), tmp_path, fire=["music"])
    logs = lock_events(s, 4)
    assert logs and logs[0]["why"].startswith("music check: music"), logs
    assert logs[0]["seconds"] < 2.0                              # one window, then gone
    assert lock_events(s, 20) == []                              # skipped, not retried


def test_speech_plays_when_only_music_and_other_fire(tmp_path):
    s, _ = scanner_with(FakeModel(0.8, 0.0, "Speech"), tmp_path, fire=["music", "other"])
    assert lock_events(s, 8) == [] and s.locked is not None


def test_other_sound_is_neither_speech_nor_music(tmp_path):
    # Tones, sirens, hiss: the old "speech only" is Other sound and Music.
    s, _ = scanner_with(FakeModel(0.1, 0.1, "Sine wave"), tmp_path, fire=["other"])
    logs = lock_events(s, 4)
    assert logs and logs[0]["why"].startswith("other check: neither speech nor music"), logs


class Scripted:
    """Stands in for YAMNet: one scripted result per window, the last repeated."""
    def __init__(self, results):
        self.results, self.i = list(results), 0

    def scores(self, x16):
        r = self.results[min(self.i, len(self.results) - 1)]
        self.i += 1
        return r


def test_other_sound_never_releases_a_stop_that_scored_speech(tmp_path):
    # A voice stop's pauses and hiss score neither speech nor music; once a
    # window has scored speech, those windows do not release it.
    voice_then_hiss = [(0.8, 0.0, "Speech")] * 2 + [(0.1, 0.0, "White noise")] * 40
    s, _ = scanner_with(Scripted(voice_then_hiss), tmp_path, fire=["other"])
    logs = lock_events(s, 20)
    assert logs and all(not m["why"].startswith("other check") for m in logs), logs
    assert logs[0]["why"] == "time up"                          # held to the timed hold
    # Hiss alone from the start still goes.
    s, _ = scanner_with(Scripted([(0.1, 0.0, "White noise")]), tmp_path, fire=["other"])
    logs = lock_events(s, 4)
    assert logs and logs[0]["why"].startswith("other check:"), logs


def test_sound_checks_wait_for_the_checks_before_them(tmp_path):
    # The classifier hears the stop from the start, but Other sound acts only
    # once the stop is admitted: a program pick that wants a tone the
    # channel does not carry is the tone check's to release, not Other sound's.
    s, _ = scanner_with(FakeModel(0.1, 0.1, "Sine wave"), tmp_path, fire=["other"])
    s.command("program", op="add", kind="pick", hz=146_940_000, tone=100.0)
    s.command("program", op="run", on=True)
    logs = [m for m in lock_events(s, 4) if m.get("type") == "log"]
    assert logs and logs[0]["why"] == "not in the program: analog, no tone", logs
    # With no filter, the same stop is Other sound's as soon as it plays.
    s, _ = scanner_with(FakeModel(0.1, 0.1, "Sine wave"), tmp_path, fire=["other"])
    logs = lock_events(s, 4)
    assert logs and logs[0]["why"].startswith("other check:"), logs


def test_sound_of_takes_the_stronger_class():
    import classify
    assert classify.sound_of(0.8, 0.4) == "speech"
    assert classify.sound_of(0.4, 0.8) == "music"
    assert classify.sound_of(0.29, 0.1) == "other"


def test_play_and_classify_keeps_playing_and_notes_it(tmp_path):
    s, _ = scanner_with(FakeModel(0.05, 0.9, "Music"), tmp_path, fire=["music"])
    s._set_check("music", action="play")
    s.command("hold", mode="timed", s=3)
    logs = lock_events(s, 4)
    assert logs and logs[0]["why"] == "time up", logs
    assert logs[0]["checks"] == ["music check: music (Music)"]
    assert logs[0]["sound"] == "music"


def test_temporary_skip_takes_the_sliders_time(tmp_path):
    s, _ = scanner_with(FakeModel(0.05, 0.9, "Music"), tmp_path, fire=["music"])
    s._set_check("music", action="temp")
    s.command("skip_min", min=7)
    logs = lock_events(s, 4)
    assert logs and logs[0]["why"].startswith("music check")
    left = s.skips[146_940_000] - s.clock
    assert 6.9 * 60 < left <= 7 * 60
    assert "temporary skip" in s.skip_info[146_940_000][0]


def test_old_speech_only_setting_becomes_music_and_other(tmp_path):
    import classify
    st = tmp_path / "state.json"
    st.write_text(json.dumps({"experimental": {"want": ["voice"]}}))
    exp = classify.Experiment(model=FakeModel(0, 0, "x"), rec_dir=str(tmp_path), sync=True)
    s = Scanner(SimRadio(tx=[]), enabled={"2m"}, tap=exp, settings_path=str(st))
    assert s.sound_on == dict(speech=False, music=True, other=True)
    assert exp.fire == {"music", "other"}


def test_switched_off_it_stops_on_anything_and_scores_nothing(tmp_path):
    # Speech, Music and Other sound off, no recording: the model is never asked.
    s, exp = scanner_with(FakeModel(0.0, 0.0, "Static"), tmp_path)
    lock_events(s, 4)
    assert s.locked is not None
    assert "top" not in exp.status(s.locked)


def test_the_model_is_not_built_until_used(tmp_path, monkeypatch):
    import classify
    built = []
    monkeypatch.setattr(classify, "Yamnet", lambda d: built.append(d) or FakeModel(0.8, 0.0, "Speech"))
    exp = classify.Experiment(rec_dir=str(tmp_path), sync=True)
    assert built == []
    exp.fire = {"music"}
    exp.model.scores(np.zeros(15_600))
    assert len(built) == 1


def test_hand_tuned_is_never_filtered(tmp_path):
    s, _ = scanner_with(FakeModel(0.0, 0.0, "Static"), tmp_path, fire=["other"])
    s.command("tune", mhz=146.94)
    lock_events(s, 6)
    assert s.locked and s.locked["manual"]


def test_recording_writes_wav_and_index(tmp_path):
    s, exp = scanner_with(FakeModel(0.8, 0.1, "Speech"), tmp_path)
    exp.command("record", dict(on=True))
    s.command("hold", mode="timed", s=2)
    logs = lock_events(s, 3)
    assert logs and logs[0]["why"] == "time up"
    wavs = [f for f in os.listdir(tmp_path) if f.endswith(".wav")]
    assert len(wavs) == 1 and "146.9400MHz_NFM" in wavs[0]
    with wave.open(str(tmp_path / wavs[0])) as w:
        assert w.getframerate() == 25_000 and w.getnframes() > 25_000
    rows = (tmp_path / "index.csv").read_text().splitlines()
    assert rows[0].startswith("file,mhz,group") and "Speech" in rows[1]
    # Heard names its recording, and the index names its Heard entry.
    assert logs[0]["recording"] == wavs[0]
    assert logs[0]["recording_path"] == str(tmp_path / wavs[0])
    assert rows[0].endswith(",heard_id,flatness,spread,rms_db") and logs[0]["id"] in rows[1]


def test_a_recording_with_nothing_to_hear_is_not_kept(tmp_path):
    # A stop that ends before any audio is written (a header-only file), or
    # with only silence: no file, no Heard recording, no index row. Audio
    # the checks held back is still recorded (test above), so a released
    # stop with something in it can be reviewed.
    import classify
    exp = classify.Experiment(model=FakeModel(0.1, 0.1, "Static"), rec_dir=str(tmp_path), sync=True)
    exp.command("record", dict(on=True))
    band = dict(group="2 m amateur", mode="NFM")
    for hold, audio in ((1, None), (2, np.zeros(2_500, np.float32))):
        L = dict(hold=hold, f=146_520_000, band=band)
        exp.start(L)
        if audio is not None:
            exp.audio(L, audio)
        log = dict(id=f"h{hold}", why="no FM quieting (noise or digital)")
        exp.end(L, log)
        assert "recording" not in log, log
    assert [f for f in os.listdir(tmp_path) if f.endswith(".wav")] == []
    assert not (tmp_path / "index.csv").exists()


def test_an_older_index_keeps_its_own_columns(tmp_path):
    (tmp_path / "index.csv").write_text("file,mhz,group,mode,seconds,peak_db,voice,music,top,ended,label\n")
    s, exp = scanner_with(FakeModel(0.8, 0.1, "Speech"), tmp_path)
    exp.command("record", dict(on=True))
    s.command("hold", mode="timed", s=2)
    lock_events(s, 3)
    import csv
    rows = list(csv.reader(open(tmp_path / "index.csv")))
    assert len(rows) == 2 and len(rows[1]) == len(rows[0]) == 11


@pytest.mark.skipif(not HAVE_MODEL, reason="run tools/fetch_yamnet.sh")
def test_yamnet_calls_a_tone_neither_voice_nor_music():
    import classify
    m = classify.Yamnet(os.path.join(HERE, "models"))
    t = np.arange(15_600) / 16_000
    v, mu, top, top3 = m.scores(0.3 * np.sin(2 * np.pi * 1000 * t))
    assert v < classify.THRESHOLD and mu < classify.THRESHOLD, (v, mu, top)
    assert len(top3) == 3 and top3[0][0] == top and top3[0][1] >= top3[1][1] >= top3[2][1]
    v, mu, top, _ = m.scores(np.zeros(15_600))
    assert v < classify.THRESHOLD and mu < classify.THRESHOLD, (v, mu, top)


def _server(port, *flags):
    p = subprocess.Popen([sys.executable, "scanner_server.py", "--source", "sim",
                          "--port", str(port), *flags], cwd=HERE,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    import asyncio
    import aiohttp

    async def hello():
        for _ in range(50):
            try:
                async with aiohttp.ClientSession() as s:
                    async with s.ws_connect(f"http://127.0.0.1:{port}/ws") as ws:
                        return json.loads((await ws.receive()).data)
            except aiohttp.ClientError:
                await asyncio.sleep(0.2)
    h = asyncio.run(hello())
    with open(f"/proc/{p.pid}/maps") as fh:
        maps = fh.read()
    p.terminate()
    out = p.communicate(timeout=10)[0]
    return h, maps, out


def test_the_model_loads_only_when_used():
    # Offered whenever the model is downloaded, with no flag; its runtime
    # stays unloaded until Speech, Music or recording is switched on.
    h, maps, out = _server(8091)
    assert "litert" not in maps.lower() and "tensorflow" not in maps.lower()
    if HAVE_MODEL:
        assert h["classifier"] is True
        assert h["experimental"]["fire"] == [] and h["experimental"]["recording"] is False
    else:
        assert h["classifier"] is False and "experimental" not in h
        assert "fetch_yamnet.sh" in out


@pytest.mark.skipif(not HAVE_MODEL, reason="run tools/fetch_yamnet.sh")
def test_the_old_flag_still_starts():
    h, maps, out = _server(8092, "--experimental-classify")
    assert h["classifier"] is True


def test_top_classes_average_over_the_stop():
    import classify
    frames = [(0.9, 0.0, "Speech", [("Speech", 0.9), ("Radio", 0.3), ("Static", 0.1)]),
              (0.7, 0.0, "Speech", [("Speech", 0.7), ("Static", 0.5), ("Hum", 0.2)])]
    assert classify.top_classes(frames) == [["Speech", 0.8], ["Static", 0.3], ["Radio", 0.15]]
    # A model that gives only its top class (the tests' fake) still works.
    assert classify.top_classes([(0.1, 0.0, "Tone")]) == []
