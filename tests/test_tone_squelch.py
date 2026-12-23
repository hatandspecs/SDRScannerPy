"""CTCSS in the scanner, against the simulator: the tone is shown and
logged on every stop; a running program's pick with a tone stops only on
it, and one frequency may be picked once per tone. Discovery has no tone
filter (removed 2026-12-22): it stops on any tone and records it."""

import json

import numpy as np

from scanner import Scanner, SimRadio, lock_events

F = 146_940_000


def scanner(mode, picks=(), tmp_path=None, **kw):
    """A scanner on one always-on transmitter; `picks` are (tone, name)
    picks on F, run as a program when given."""
    audio = []
    paths = {}
    if tmp_path is not None:
        paths = dict(heard_path=str(tmp_path / "heard.json"), settings_path=str(tmp_path / "settings.json"))
    s = Scanner(SimRadio(tx=[(F, mode, 1.0, 0.0, 0.0, 0.05)]), on_audio=audio.append,
                enabled={"2m"}, **paths, **kw)
    for tone, name in picks:
        s.command("program", op="add", kind="pick", hz=F, tone=tone)
        if name:
            s.command("program", op="update", kind="pick", hz=F, at_tone=tone, fields=dict(name=name))
    if picks:
        s.command("program", op="run", on=True)
    return s, audio


def test_tone_is_read_and_shown():
    s, _ = scanner("NFM/T100.0")
    status = []
    s.on_status = status.append
    lock_events(s, 3)
    assert s.locked and s.locked["f"] == F and s.locked["tone"] == 100.0
    assert status[-1]["tone"] == 100.0 and status[-1]["want_tone"] is None


def test_no_tone_reads_none():
    s, _ = scanner("NFM")
    lock_events(s, 3)
    assert s.locked and s.locked["f"] == F and s.locked["tone"] is None


def test_discovery_stops_on_any_tone():
    s, audio = scanner("NFM/T123.0")
    lock_events(s, 4)
    assert s.locked and s.locked["admitted"] and s.locked["want_tone"] is None
    assert any(np.any(a) for a in audio)


def test_a_pick_with_a_matching_tone_plays(tmp_path):
    s, audio = scanner("NFM/T100.0", picks=[(100.0, None)], tmp_path=tmp_path)
    lock_events(s, 4)
    assert s.locked and s.locked["admitted"] and s.locked["want_tone"] == [100.0]
    assert any(np.any(a) for a in audio)


def test_a_pick_passes_over_another_tone_unheard(tmp_path):
    s, audio = scanner("NFM/T123.0", picks=[(100.0, None)], tmp_path=tmp_path)
    logs = [m for m in lock_events(s, 6) if m.get("type") == "log"]
    assert [l["why"] for l in logs] == ["not in the program: analog, 123.0 Hz"]   # then skipped
    assert logs[0]["rejected"] and logs[0]["tone"] == 123.0
    assert not any(np.any(a) for a in audio)


def test_a_pick_passes_over_no_tone(tmp_path):
    s, audio = scanner("NFM", picks=[(100.0, None)], tmp_path=tmp_path)
    logs = [m for m in lock_events(s, 6) if m.get("type") == "log"]
    assert [l["why"] for l in logs] == ["not in the program: analog, no tone"]
    assert not any(np.any(a) for a in audio)


def test_two_picks_on_one_frequency_each_stop_for_their_tone(tmp_path):
    # Two users share 146.940: the club on 100.0 Hz, a distant repeater on
    # 123.0 Hz. Either tone stops it, and Heard credits the pick it matched.
    picks = [(100.0, "Club"), (123.0, "Distant")]
    s, _ = scanner("NFM/T123.0", picks=picks, tmp_path=tmp_path)
    lock_events(s, 4)
    assert s.locked and s.locked["admitted"] and s.locked["want_tone"] == [100.0, 123.0]
    assert s.locked["band"]["group"] == "Distant"
    s.command("skip")
    logs = [m for m in lock_events(s, 4.5) if m.get("type") == "log"]
    assert logs[0]["group"] == "Distant" and logs[0]["tone"] == 123.0
    s, _ = scanner("NFM/T151.4", picks=picks, tmp_path=tmp_path)
    logs = [m for m in lock_events(s, 6) if m.get("type") == "log"]
    assert [l["why"] for l in logs] == ["not in the program: analog, 151.4 Hz"]


def test_a_pick_with_no_tone_beside_a_toned_one_takes_any(tmp_path):
    s, _ = scanner("NFM/T151.4", picks=[(100.0, "Club"), (None, None)], tmp_path=tmp_path)
    lock_events(s, 4)
    assert s.locked and s.locked["admitted"] and s.locked["want_tone"] is None


def test_typed_frequency_ignores_a_picks_tone(tmp_path):
    s, audio = scanner("NFM/T123.0", picks=[(100.0, None)], tmp_path=tmp_path)
    s.command("pause", on=True)
    s.command("tune", mhz=F / 1e6)
    lock_events(s, 4)
    assert s.locked and s.locked["manual"] and s.locked["admitted"]
    assert s.locked["tone"] == 123.0


def test_the_old_tone_filter_setting_and_command_are_ignored(tmp_path):
    path = tmp_path / "settings.json"
    json.dump(dict(tones={str(F): 100.0}), open(path, "w"))
    s = Scanner(SimRadio(tx=[(F, "NFM/T123.0", 1.0, 0.0, 0.0, 0.05)]), enabled={"2m"},
                settings_path=str(path))
    s.command("tone", f=F, hz=100.0)                # no such command now: ignored
    lock_events(s, 4)
    assert s.locked and s.locked["admitted"] and s.locked["want_tone"] is None
    assert "tones" not in s.state()


def test_heard_entry_carries_the_tone():
    s, _ = scanner("NFM/T100.0")
    lock_events(s, 3)
    s.command("skip")
    logs = lock_events(s, 3.5)
    assert logs[0]["why"] == "skipped" and logs[0]["tone"] == 100.0
    assert s._import_heard([dict(logs[0], id="x")]) == 1
    assert next(h for h in s.heard if h["id"] == "x")["tone"] == 100.0


def test_shown_tone_is_the_one_read_most_often():
    s, _ = scanner("NFM/T100.0")
    lock_events(s, 3)
    det = s.locked["tone_det"]
    reads = iter([(123.0, 20.0)] * 2)               # two odd readings among many
    real = det.tone
    det.tone = lambda: next(reads, None) or real()
    lock_events(s, 5)
    assert s.locked and s.locked["tone"] == 100.0
    assert s.locked["tone_n"][123.0] == 2
