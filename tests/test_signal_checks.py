"""The experimental static and steady-digital checks (audiofeat.py), the
control-channel grace, and reopening the radio after errors. No radio.

    cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python -m pytest -q tests/test_signal_checks.py
"""

import sys
import types

import numpy as np
import pytest

import audiofeat
from scanner import (BUZZ_SKIP_S, CHECK_STRIKES, DIGITAL_CC_GRACE_S, REOPEN_AFTER,
                     STATIC_SKIP_S, Scanner, SimRadio, lock_events)
from test_scanner import FakeDigital

NOISE_TX = [(146_520_000, "NOISE", 1.0, 0.0, 0.0, 0.05)]
TONE_TX = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05)]


def checked(tx, static=False, buzz=False, noise_squelch=False, **kw):
    """A scanner with the checks set; the noise squelch off by default, so
    static reaches the static check instead of being released first."""
    audio = []
    s = Scanner(SimRadio(tx=tx), on_audio=audio.append, enabled=kw.pop("enabled", {"2m"}),
                experimental=True, **kw)
    s.command("noise_squelch", on=noise_squelch)
    s.command("static_check", on=static)
    s.command("digital_check", on=buzz)
    return s, audio


# -- the rule, against what was measured on the air (2026-12-21) ---------------

@pytest.mark.parametrize("m, noise_db, want", [
    (dict(flatness=0.83, spread=1.0, rms_db=-27), 52, "static"),     # static, hiss
    (dict(flatness=0.65, spread=0.2, rms_db=-42), 50, "static"),     # weak static
    (dict(flatness=0.96, spread=1.9, rms_db=-24), 55, None),         # rain-on-a-tent pops: may play
    (dict(flatness=0.72, spread=1.95, rms_db=-35), 45.8, None),      # voice under static (a UHF channel)
    (dict(flatness=0.68, spread=1.2, rms_db=-39), 50, "static"),
    (dict(flatness=0.42, spread=0.1, rms_db=-18), 45, "digital"),    # NXDN-like buzz
    (dict(flatness=0.61, spread=1.0, rms_db=-18), 45, "digital"),
    (dict(flatness=0.68, spread=10.5, rms_db=-23), 38, None),        # speech
    (dict(flatness=0.15, spread=4.0, rms_db=-29), 38, None),
    (dict(flatness=0.0, spread=0.0, rms_db=-13), 30, None),          # a steady test tone
    (dict(flatness=0.75, spread=0.4, rms_db=-50), 36, None),         # a quiet carrier: quieted
    (dict(flatness=0.50, spread=0.4, rms_db=-35), 50, None),         # steady, not flat, too quiet
])
def test_the_rule_on_measured_values(m, noise_db, want):
    assert audiofeat.verdict(m, noise_db) == want


def test_measures_white_noise_and_a_tone():
    r = np.random.default_rng(0)
    m = audiofeat.measure(0.1 * r.standard_normal(50_000))
    assert m["flatness"] > 0.9 and m["spread"] < 1.0
    t = np.arange(50_000) / 25_000
    m = audiofeat.measure(0.3 * np.sin(2 * np.pi * 1000 * t))
    assert m["flatness"] < 0.05 and m["spread"] < 0.1


def test_features_keep_the_last_two_seconds():
    F = audiofeat.Features()
    for _ in range(100):                                  # 5 s in 50 ms blocks
        F.push(np.ones(1250))
    assert F.seconds() == 5.0
    assert 2 * 25_000 <= F.n < 2 * 25_000 + 1250 and len(F.window()) == 50_000


# -- in the scanner --------------------------------------------------------------

def test_checks_exist_only_with_experimental():
    s = Scanner(SimRadio(tx=NOISE_TX), enabled={"2m"})
    s.command("static_check", on=True)
    lock_events(s, 0.1)
    assert not s.static_check
    assert "signal_checks" not in s.state()


def test_static_is_released_before_it_is_heard_and_left_half_an_hour():
    s, audio = checked(NOISE_TX, static=True)
    logs = lock_events(s, 6)
    assert len(logs) == 1 and logs[0]["why"].startswith("static (flatness")
    assert logs[0]["rejected"] and logs[0]["flatness"] > 0.63
    assert not any(np.any(a) for a in audio)              # not one block of static played
    assert s.skips[146_520_000] - s.clock > STATIC_SKIP_S - 60
    # Off: it plays like any signal (the noise squelch is off here too).
    s, audio = checked(NOISE_TX)
    lock_events(s, 4)
    assert s.locked and any(np.any(a) for a in audio)


def test_a_tone_still_plays_with_both_checks_on_after_two_seconds():
    s, audio = checked(TONE_TX, static=True, buzz=True)
    lock_events(s, 1.5)
    assert s.locked and not s.locked["admitted"] and not audio   # held back
    s.command("hold", mode="timed", s=4)
    logs = lock_events(s, 6)
    assert logs and logs[0]["why"] == "time up" and not logs[0]["rejected"]
    played = np.concatenate(audio)
    assert len(played) > 3 * 25_000                       # the held-back 2 s too
    assert logs[0]["flatness"] < 0.1                      # measured and logged


def test_every_stop_logs_its_audio_measures_even_with_the_checks_off():
    s = Scanner(SimRadio(tx=TONE_TX), enabled={"2m"})
    s.command("hold", mode="timed", s=2)
    logs = lock_events(s, 3)
    assert {"flatness", "spread", "rms_db"} <= set(logs[0])


def test_non_p25_digital_is_not_played(monkeypatch):
    # The simulator has no convincing NXDN audio (see audiofeat.py), so the
    # verdict is forced: this checks what the scanner does with it.
    monkeypatch.setattr(audiofeat, "verdict", lambda m, nd=None: "digital")
    s, audio = checked(TONE_TX, buzz=True)
    logs = lock_events(s, 4)
    assert logs[0]["why"].startswith("steady digital sound, not P25")
    assert not any(np.any(a) for a in audio)
    assert s.skips[146_940_000] - s.clock > BUZZ_SKIP_S - 60
    # The static check alone ignores a digital verdict.
    s, audio = checked(TONE_TX, static=True)
    lock_events(s, 4)
    assert s.locked and any(np.any(a) for a in audio)


def test_non_p25_digital_goes_to_dsd_neo_when_decoding(monkeypatch):
    monkeypatch.setattr(audiofeat, "verdict", lambda m, nd=None: "digital")
    d = FakeDigital()
    s, audio = checked([(154_000_000, "NFM", 1.0, 0.0, 0.0, 0.05)], buzz=True,
                       enabled={"vhf_high"}, digital=d)
    s.command("digital", on=True)
    s.command("hold", mode="until_quiet")
    logs = lock_events(s, 10)
    assert d.began == [154_000_000]
    assert logs[0]["found_by"] == "steady digital sound"
    assert not any(np.any(a) for a in audio)              # the buzz itself never plays


def test_skip_list_action_waits_for_three_verdicts_in_a_row():
    s, _ = checked(NOISE_TX, static=True)
    s.command("check_action", action="list")
    lock_events(s, 4)
    f = 146_520_000
    assert s.strikes[(f, "static")] == 1
    assert not any(abs(lo["mhz"] * 1e6 - f) < 1 for lo in s.lockouts)
    assert 0 < s.skips[f] - s.clock <= 60                  # back for another look soon
    s.strikes[(f, "static")] = CHECK_STRIKES - 1
    s.skips.clear()
    lock_events(s, s.clock + 4)
    assert any(abs(lo["mhz"] * 1e6 - f) < 1 for lo in s.lockouts)


def test_check_settings_are_saved_and_restored(tmp_path):
    p = str(tmp_path / "settings.json")
    s = Scanner(SimRadio(tx=[]), enabled={"2m"}, settings_path=p, experimental=True)
    s.command("static_check", on=True)
    s.command("digital_check", on=True)
    lock_events(s, 0.1)
    s = Scanner(SimRadio(tx=[]), enabled={"2m"}, settings_path=p, experimental=True)
    assert s.static_check and s.buzz_check
    assert s.state()["signal_checks"] == dict(static=True, digital=True)
    # Saved, but not applied without the flag.
    assert not Scanner(SimRadio(tx=[]), enabled={"2m"}, settings_path=p).static_check


# -- the control-channel grace ----------------------------------------------------

def test_a_control_channel_is_held_long_enough_for_a_call():
    d = FakeDigital(talk=(0, 0), system=dict(protocol="P25p1", cc_freq_hz=154_000_000))
    s = Scanner(SimRadio(tx=[(154_000_000, "P25", 1.0, 0.0, 0.0, 0.05)]),
                enabled={"vhf_high"}, digital=d)
    s.command("digital", on=True)
    s.command("check", name="trunk", action="play")       # follow, not the trunk check's pass
    s.command("hold", mode="until_quiet")
    lock_events(s, 20)
    assert s.locked and s.locked.get("digital")           # 3 s grace would be long gone
    logs = lock_events(s, DIGITAL_CC_GRACE_S + 8)
    assert logs and "trunked" in logs[0]["why"]


# -- reopening the radio -------------------------------------------------------------

class FlakyRadio(SimRadio):
    """Fails every read while `down`, as the SDRplay service did."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.down, self.reopened, self.recovered = False, 0, 0

    def read(self, n):
        if self.down:
            raise RuntimeError("readStream returned -1 for 2 s")
        return super().read(n)

    def recover(self):
        self.recovered += 1

    def reopen(self):
        self.reopened += 1
        self.down = False                                  # the service is back


class Stop:
    """A stop event whose waits return at once, and which stops the loop
    after `steps` calls to is_set."""

    def __init__(self, steps):
        self.left = steps

    def is_set(self):
        self.left -= 1
        return self.left < 0

    def wait(self, s):
        return False


def test_radio_reopens_after_errors_and_logs_the_stop_in_progress():
    radio = FlakyRadio(tx=TONE_TX)
    logs = []
    s = Scanner(radio, enabled={"2m"}, on_log=logs.append)
    s.command("hold", mode="park")
    lock_events(s, 2)
    assert s.locked
    s.on_log = logs.append                                # lock_events kept its own
    radio.down = True
    s.run(Stop(40))
    assert radio.recovered == REOPEN_AFTER - 1 and radio.reopened == 1
    stop = [l for l in logs if l.get("type") == "log"]
    assert stop and stop[0]["why"].startswith("radio error")
    assert any(l.get("text") == "Radio reopened after errors" for l in logs)


def test_soapy_radio_reopen_restores_its_settings(monkeypatch):
    made = []

    class Dev:
        def __init__(self, args):
            self.calls = []
            made.append(self)

        def __getattr__(self, name):
            def call(*a, **k):
                self.calls.append((name, a))
                return {"getSettingInfo": [], "listGains": [], "hasDCOffsetMode": False,
                        "getHardwareKey": "fake", "setupStream": "stream"}.get(name)
            return call

    soapy = types.SimpleNamespace(Device=Dev, SOAPY_SDR_CF32="CF32", SOAPY_SDR_RX=0)
    monkeypatch.setitem(sys.modules, "SoapySDR", soapy)
    monkeypatch.setitem(sys.modules, "soapy_env", types.SimpleNamespace(overflows=lambda: 0))
    from scanner import SoapyRadio
    monkeypatch.setattr("time.sleep", lambda s: None)
    r = SoapyRadio("driver=fake")
    r.configure(8_000_000, 8_000_000, "Tuner 1 50 ohm")
    r.tune(146_000_000)
    r.reopen()
    assert len(made) == 2 and r.reopens == 1
    names = [c[0] for c in made[1].calls]
    assert ("setFrequency", (0, 0, 146_000_000)) in made[1].calls
    assert "setSampleRate" in names and "setAntenna" in names and "setupStream" in names
    assert ("closeStream", ("stream",)) in made[0].calls


# -- voice in Heard -------------------------------------------------------------------

@pytest.mark.parametrize("h, want", [
    (dict(digital=dict(voice=True, encrypted=True)), "digital"),
    (dict(digital=dict(voice=False, encrypted=True)), "encrypted"),
    (dict(digital=dict(voice=False, encrypted=False)), None),
    (dict(voice=0.94, spread=0.3), "analog"),                  # the classifier wins
    (dict(voice=0.08, spread=12.6), None),
    (dict(spread=8.0), "possible"),                            # no classifier: spread says only possible
    (dict(spread=1.1), None),
    (dict(spread=8.0, rejected=True), None),                   # never heard
])
def test_voice_type(h, want):
    from scanner import voice_type
    assert voice_type(h) == want


def test_heard_marks_a_played_voice_like_stop():
    # The simulator's tone is steady (spread 0): no voice.
    s = Scanner(SimRadio(tx=TONE_TX), enabled={"2m"})
    s.command("hold", mode="timed", s=2)
    logs = lock_events(s, 3)
    assert "voice_type" not in logs[0]
    # A digital stop with decoded voice.
    d = FakeDigital(talk=(0.5, 3.0))
    s = Scanner(SimRadio(tx=[(154_000_000, "P25", 1.0, 0.0, 0.0, 0.05)]),
                enabled={"vhf_high"}, digital=d)
    s.command("digital", on=True)
    s.command("hold", mode="until_quiet")
    logs = lock_events(s, 10)
    assert logs[0]["voice_type"] == "digital"
    assert logs[0]["digital"]["voice_protocol"] == "P25p1"   # shown as "voice P25"
    assert logs[0]["stayed"] >= logs[0]["seconds"]


def test_static_after_a_signal_ends_the_stop_like_quiet(monkeypatch):
    # A voice that played, then a squelch tail of hiss: not a static channel.
    verdicts = iter([None] + ["static"] * 100)
    monkeypatch.setattr(audiofeat, "verdict", lambda m, nd=None: next(verdicts))
    s, audio = checked(TONE_TX, static=True)
    s.command("hold", mode="until_quiet")
    logs = lock_events(s, 6)
    assert logs[0]["why"].startswith("quiet: static after the signal")
    assert not logs[0]["rejected"] and any(np.any(a) for a in audio)
    assert s.skips[146_940_000] - s.clock < 60            # not half an hour
    assert (146_940_000, "static") not in s.strikes


def test_dmr_control_channel_gets_the_short_grace():
    d = FakeDigital(talk=(0, 0), system=dict(protocol="DMR", cc_freq_hz=154_000_000))
    s = Scanner(SimRadio(tx=[(154_000_000, "P25", 1.0, 0.0, 0.0, 0.05)]),
                enabled={"vhf_high"}, digital=d)
    s.command("digital", on=True)
    s.command("hold", mode="until_quiet")
    logs = lock_events(s, 12)
    assert logs and "DMR" in logs[0]["why"] and logs[0]["stayed"] < 10


def test_repeated_noise_is_passed_over_longer_each_time():
    s = Scanner(SimRadio(tx=NOISE_TX), enabled={"2m"})
    lock_events(s, 3)
    f = 146_520_000
    assert s.strikes[(f, "noise")] == 1 and s.skips[f] - s.clock <= 60
    s.strikes[(f, "noise")] = 3
    s.skips.clear()
    lock_events(s, s.clock + 3)
    assert s.strikes[(f, "noise")] == 4 and s.skips[f] - s.clock > 400   # 60 * 2**3


def test_recordings_folder_is_set_saved_and_checked(tmp_path):
    class Tap:
        rec_dir = None
    d = FakeDigital()
    d.rec_dir = None
    p = str(tmp_path / "settings.json")
    notices = []
    s = Scanner(SimRadio(tx=[]), enabled={"2m"}, settings_path=p, experimental=True, digital=d,
                recordings_dir=str(tmp_path / "default"), on_log=notices.append)
    s.tap = None
    assert s.rec_dir == str(tmp_path / "default") and d.rec_dir == str(tmp_path / "default" / "digital")
    s.command("recordings_dir", path=str(tmp_path / "clips"))
    lock_events(s, 0.1)
    assert s.rec_dir == str(tmp_path / "clips") and (tmp_path / "clips").is_dir()
    assert d.rec_dir == str(tmp_path / "clips" / "digital")
    (tmp_path / "afile").write_text("x")                  # not a folder: refused
    s.on_log = notices.append
    s._apply("recordings_dir", dict(path=str(tmp_path / "afile" / "sub")))
    assert s.rec_dir == str(tmp_path / "clips")
    assert any("cannot write" in n.get("text", "") for n in notices)
    s2 = Scanner(SimRadio(tx=[]), enabled={"2m"}, settings_path=p, experimental=True,
                 recordings_dir=str(tmp_path / "default"))
    assert s2.rec_dir == str(tmp_path / "clips")          # restored
    assert s2.state()["recordings_dir"] == str(tmp_path / "clips")


# -- playing recordings from Heard ---------------------------------------------------

def test_heard_plays_only_files_its_entries_name(tmp_path):
    (tmp_path / "stop.wav").write_bytes(b"RIFF")
    (tmp_path / "digital").mkdir()
    (tmp_path / "digital" / "call.wav").write_bytes(b"RIFF")
    (tmp_path / "secret.txt").write_text("no")
    s = Scanner(SimRadio(tx=[]), enabled={"2m"})
    s.rec_dir = str(tmp_path)
    s.heard = [dict(id="a", recording="stop.wav", recording_dir=str(tmp_path),
                    calls=[dict(file="call.wav")], calls_dir=str(tmp_path / "digital")),
               dict(id="b", recording="../secret.txt", recording_dir=str(tmp_path / "digital"))]
    assert s.recording_file("a", 0) == str(tmp_path / "stop.wav")
    assert s.recording_file("a", 1) == str(tmp_path / "digital" / "call.wav")
    assert s.recording_file("a", 2) is None                 # no such call
    assert s.recording_file("b", 0) is None                 # a path, not a file name
    assert s.recording_file("zzz", 0) is None               # no such entry


def _noise_scanner(level, digital):
    s = Scanner(SimRadio(tx=[(146_520_000, "NOISE", 1.0, 0.0, 0.0, level)]),
                enabled={"2m"}, digital=digital)
    s.command("digital", on=True)
    return s


def test_strong_noise_squelch_reject_goes_to_dsd_neo_first():
    """With Digital on, a stop the noise squelch would reject that stands
    DIGITAL_PROBE_DB above the floor is handed to dsd-neo; with no sync it is
    released and left as noise, its strikes doubling as before."""
    from scanner import DIGITAL_PROBE_DB
    d = FakeDigital()
    s = _noise_scanner(0.05, d)
    logs = lock_events(s, 8)
    f = 146_520_000
    mine = [h for h in logs if h["f"] == f]
    assert mine and mine[0]["peak"] >= DIGITAL_PROBE_DB
    assert d.began and d.began[0] == f
    assert mine[0]["found_by"] == "strong signal past the noise squelch"
    assert mine[0]["why"].startswith("no FM quieting, no digital sync")
    assert mine[0]["stayed"] < 5                       # the grace, not the hold
    assert s.strikes[(f, "noise")] >= 1 and s.skips[f] - s.clock > 0


def test_weak_noise_is_still_rejected_without_dsd_neo():
    from scanner import DIGITAL_PROBE_DB
    d = FakeDigital()
    s = _noise_scanner(0.0002, d)
    logs = lock_events(s, 4)
    mine = [h for h in logs if h["f"] == 146_520_000]
    assert mine and all(h["peak"] < DIGITAL_PROBE_DB for h in mine)
    assert d.began == []
    assert mine[0]["why"].startswith("no FM quieting")


def test_a_noise_handoff_the_decoder_names_non_p25_takes_the_non_p25_action():
    # The noise check hands a strong noise-like stop to dsd-neo, which names
    # NXDN. With Non-P25 digital on and set to Pass over, that stop is passed
    # over for the check's time; with it set to Try the decoder, it stays.
    for act, released in (("pass", True), ("decode", False)):
        d = FakeDigital(system={"protocol": "NXDN, dPMR"})
        s = Scanner(SimRadio(tx=NOISE_TX), enabled={"2m"}, digital=d, experimental=True)
        s.command("digital", on=True)
        s.command("digital_check", on=True)
        s.command("check", name="digital", action=act)
        s.command("hold", mode="timed", s=15)
        logs = [h for h in lock_events(s, 5) if h["f"] == 146_520_000]
        if released:
            assert logs and "by the Non-P25 check" in logs[0]["why"], logs
            assert logs[0]["stayed"] < 4
            assert s.skips[146_520_000] - s.clock > BUZZ_SKIP_S - 60
        else:
            assert not logs and s.locked and s.locked.get("digital"), logs


def test_a_noise_handoff_with_p25_is_left_to_the_decoder():
    d = FakeDigital(system={"protocol": "P25p1"})
    s = Scanner(SimRadio(tx=NOISE_TX), enabled={"2m"}, digital=d, experimental=True)
    s.command("digital", on=True)
    s.command("digital_check", on=True)
    s.command("check", name="digital", action="pass")
    s.command("hold", mode="timed", s=15)
    assert not [h for h in lock_events(s, 5) if h["f"] == 146_520_000]
    assert s.locked and s.locked.get("digital")
