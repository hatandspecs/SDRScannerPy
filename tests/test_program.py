"""Scanner programs (program.py): the format, and scanning one. No radio.

    cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python -m pytest -q tests/test_program.py
"""
import json
import os

import pytest

import program as prog
from scanner import Scanner, SimRadio, lock_events

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def doc(**kw):
    d = prog.new("Test")
    d.update(kw)
    return d


# -- the format ---------------------------------------------------------------

def test_a_new_program_validates_and_round_trips():
    d = prog.new("Home")
    assert d["format"] == prog.FORMAT and d["version"] == prog.VERSION
    assert prog.loads(prog.dumps(d)) == d


def test_unknown_fields_survive_a_load_and_an_export():
    d = doc(picks=[dict(hz=146_520_000, mode="NFM", color="blue")], future={"x": 1})
    out = prog.loads(prog.dumps(prog.validate(d)))
    assert out["future"] == {"x": 1} and out["picks"][0]["color"] == "blue"
    assert out["picks"][0]["source"] == "set"          # the default is filled in


@pytest.mark.parametrize("bad, says", [
    ({"format": "something-else"}, "format"),
    ({"version": 3}, "newer"),
    ({"version": "1"}, "whole number"),
    ({"picks": [dict(hz=146_520_000, mode="FM")]}, "mode"),
    ({"picks": [dict(hz="146.52", mode="NFM")]}, "hz"),
    ({"picks": [dict(hz=146_520_000, mode="NFM"), dict(hz=146_520_000, mode="AM")]}, "twice"),
    ({"picks": [dict(hz=146_520_000, mode="NFM", tone=1000)]}, "tone"),
    ({"groups": "2m"}, "groups"),
    ({"skips": [dict(why="no hz")]}, "hz"),
])
def test_what_is_refused_says_why(bad, says):
    with pytest.raises(prog.ProgramError, match=says):
        prog.validate(doc(**bad))


def test_not_json_is_refused():
    with pytest.raises(prog.ProgramError, match="not JSON"):
        prog.loads("{picks: [")


def test_picks_come_out_sorted():
    d = prog.validate(doc(picks=[dict(hz=446_000_000, mode="NFM"), dict(hz=146_520_000, mode="NFM")]))
    assert [p["hz"] for p in d["picks"]] == [146_520_000, 446_000_000]


def test_the_schema_file_parses_and_names_the_format():
    with open(os.path.join(HERE, "docs", "program.schema.json")) as fh:
        s = json.load(fh)
    assert s["properties"]["format"]["const"] == prog.FORMAT
    assert set(s["required"]) >= {"format", "version"}


def test_a_pick_from_heard_carries_its_evidence():
    heard = [dict(f=146_940_000, demod="NFM", band="2m", seconds=4.0, peak=-30.0,
                  utc="2026-12-22T01:00:00Z", tone=100.0, voice_type="analog"),
             dict(f=146_940_000, demod="NFM", band="2m", seconds=2.5, peak=-25.0,
                  utc="2026-12-22T02:00:00Z", tone=100.0),
             dict(f=146_940_000, demod="NFM", band="2m", seconds=0.3, peak=-40.0,
                  utc="2026-12-22T03:00:00Z", rejected=True),
             dict(f=147_000_000, demod="NFM", band="2m", seconds=9, peak=-10, utc="x")]
    p = prog.pick_from_heard(heard, 146_940_000)
    assert p["mode"] == "NFM" and p["group"] == "2m" and p["tone"] == 100.0
    assert p["source"] == "observed"
    ev = p["evidence"]
    assert ev["stops"] == 2 and ev["heard_s"] == 6.5 and ev["peak_db"] == -25.0
    assert ev["first"] == "2026-12-22T01:00:00Z" and ev["last"] == "2026-12-22T02:00:00Z"
    assert ev["voice_type"] == "analog"
    prog.validate(doc(picks=[p]))


# -- the scanner ----------------------------------------------------------------

def scanner(tmp_path, tx=None, **kw):
    return Scanner(SimRadio(tx=tx or []), enabled={"2m"}, heard_path=str(tmp_path / "heard.json"),
                   settings_path=str(tmp_path / "settings.json"), **kw)


def run(s, *cmds):
    for c in cmds:
        s.command("program", **c)
    logs = []
    s.on_log = logs.append
    while not s.cmds.empty():
        s._apply(*s.cmds.get())
    return logs


def said(logs):
    """The notices' text, in order."""
    return " | ".join(m["text"] for m in logs if "text" in m)


def test_edits_are_kept_beside_heard(tmp_path):
    s = scanner(tmp_path)
    run(s, dict(op="meta", name="Club nets"),
        dict(op="add", kind="pick", hz=146_940_000, mode="NFM"),
        dict(op="update", kind="pick", hz=146_940_000, fields=dict(name="Club repeater", tone=100.0)),
        dict(op="add", kind="skip", hz=145_000_000, why="birdie"))
    on_disk = prog.load(str(tmp_path / "program.json"))
    assert on_disk["name"] == "Club nets"
    assert on_disk["picks"][0]["name"] == "Club repeater" and on_disk["picks"][0]["tone"] == 100.0
    assert on_disk["skips"] == [dict(hz=145_000_000, why="birdie")]
    again = scanner(tmp_path)
    assert again.program == on_disk


def test_a_frequency_may_be_picked_once_per_tone():
    two = doc(picks=[dict(hz=146_850_000, mode="NFM", tone=146.2),
                     dict(hz=146_850_000, mode="NFM", tone=100.0),
                     dict(hz=146_850_000, mode="NFM")])
    assert [p.get("tone") for p in prog.validate(two)["picks"]] == [None, 100.0, 146.2]
    with pytest.raises(prog.ProgramError, match="twice with tone 100.0"):
        prog.validate(doc(picks=[dict(hz=146_850_000, mode="NFM", tone=100.0)] * 2))
    with pytest.raises(prog.ProgramError, match="twice"):
        prog.validate(doc(picks=[dict(hz=146_850_000, mode="NFM")] * 2))


def test_channels_from_heard_become_one_pick_per_tone(tmp_path):
    s = scanner(tmp_path)
    base = dict(type="log", f=146_850_000, band="2m", demod="NFM", seconds=4.0, peak=20.0)
    s.heard = [dict(base, id="a", utc="2026-12-22T01:00:00Z", tone=146.2),
               dict(base, id="b", utc="2026-12-22T02:00:00Z", tone=146.2),
               dict(base, id="c", utc="2026-12-22T03:00:00Z", tone=100.0)]
    run(s, dict(op="add", kind="pick", hz=146_850_000, tone=146.2),
        dict(op="add", kind="pick", hz=146_850_000, tone=100.0))
    picks = s.program["picks"]
    assert [(p["hz"], p.get("tone")) for p in picks] == [(146_850_000, 100.0), (146_850_000, 146.2)]
    assert picks[0]["evidence"]["stops"] == 1 and picks[1]["evidence"]["stops"] == 2
    # The same channel again: its evidence, not a second pick.
    logs = run(s, dict(op="add", kind="pick", hz=146_850_000, tone=146.2))
    assert len(s.program["picks"]) == 2 and "146.2 Hz is already" in said(logs)
    # Any tone: a third pick, with no tone, and evidence from every stop.
    run(s, dict(op="add", kind="pick", hz=146_850_000, tone=None))
    anyp = next(p for p in s.program["picks"] if p.get("tone") is None)
    assert anyp["evidence"]["stops"] == 3
    # Editing a row names it by its tone; a tone another pick has is refused.
    logs = run(s, dict(op="update", kind="pick", hz=146_850_000, at_tone=100.0, fields=dict(tone=146.2)))
    assert "already has a pick with 146.2 Hz" in said(logs)
    run(s, dict(op="update", kind="pick", hz=146_850_000, at_tone=100.0, fields=dict(name="Distant")))
    assert next(p for p in s.program["picks"] if p.get("tone") == 100.0)["name"] == "Distant"
    run(s, dict(op="remove", kind="pick", hz=146_850_000, at_tone=146.2))
    assert sorted((p.get("tone") or 0) for p in s.program["picks"]) == [0, 100.0]
    assert "101.0 Hz is not a CTCSS tone" in said(run(s, dict(op="add", kind="pick", hz=146_850_000, tone=101.0)))


def test_a_frequency_is_a_pick_or_a_skip_not_both(tmp_path):
    s = scanner(tmp_path)
    run(s, dict(op="add", kind="pick", hz=146_940_000))
    run(s, dict(op="add", kind="skip", hz=146_940_500))
    assert s.program["picks"] == [] and len(s.program["skips"]) == 1


def test_changing_the_mode_marks_it_set_by_hand(tmp_path):
    s = scanner(tmp_path)
    run(s, dict(op="add", kind="pick", hz=146_940_000))
    assert s.program["picks"][0]["source"] == "observed"
    run(s, dict(op="update", kind="pick", hz=146_940_000, fields=dict(mode="AM")))
    assert s.program["picks"][0] == dict(hz=146_940_000, mode="AM", source="set", group="2m")


def test_a_bad_file_is_refused_and_the_program_kept(tmp_path):
    s = scanner(tmp_path)
    run(s, dict(op="add", kind="pick", hz=146_940_000))
    logs = run(s, dict(op="load", text='{"format": "nope"}'))
    assert any(m.get("type") == "notice" and m["text"].startswith("Not loaded") for m in logs)
    assert len(s.program["picks"]) == 1


def test_running_scans_only_the_program(tmp_path):
    s = scanner(tmp_path)
    plan = set(s.chan)
    run(s, dict(op="add", kind="pick", hz=162_550_000, mode="NFM"),
        dict(op="add", kind="pick", hz=146_940_000, mode="AM"),
        dict(op="run", on=True))
    assert s.program_run and set(s.chan) == {162_550_000, 146_940_000}
    assert s.chan[146_940_000]["mode"] == "AM" and s.chan[146_940_000]["id"] == "program"
    run(s, dict(op="groups", ids=["2m", "nonsense"]))
    assert s.program["groups"] == ["2m"] and plan <= set(s.chan)
    run(s, dict(op="run", on=False))
    assert set(s.chan) == plan


def test_an_empty_program_cannot_run(tmp_path):
    s = scanner(tmp_path)
    logs = run(s, dict(op="run", on=True))
    assert not s.program_run and any(m.get("type") == "notice" for m in logs)


def test_removing_the_last_pick_stops_the_run(tmp_path):
    s = scanner(tmp_path)
    run(s, dict(op="add", kind="pick", hz=146_940_000), dict(op="run", on=True))
    run(s, dict(op="remove", kind="pick", hz=146_940_000))
    assert not s.program_run


def test_the_run_is_remembered(tmp_path):
    s = scanner(tmp_path)
    run(s, dict(op="add", kind="pick", hz=146_940_000), dict(op="run", on=True))
    again = scanner(tmp_path)
    assert again.program_run and set(again.chan) == {146_940_000}


def test_a_running_program_stops_on_its_pick_and_passes_its_skips(tmp_path):
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05), (146_520_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    s = scanner(tmp_path, tx=tx)
    s.command("noise_squelch", on=False)
    s.command("hold", mode="timed", s=1)
    run(s, dict(op="add", kind="pick", hz=146_940_000), dict(op="add", kind="skip", hz=146_520_000),
        dict(op="groups", ids=["2m"]), dict(op="run", on=True))
    logs = [m for m in lock_events(s, 12) if m.get("type") == "log"]
    assert logs and {m["f"] for m in logs} == {146_940_000}


# -- digital modes ----------------------------------------------------------------

def test_digital_fields_are_checked():
    prog.validate(doc(picks=[dict(hz=446_500_000, mode="NFM", digital="YSF", analog=True)]))
    for bad, says in ((dict(digital="TETRA"), "digital"), (dict(digital="DMR", mode="AM"), "NFM"),
                      (dict(digital="DMR", analog="yes"), "analog")):
        p = dict(hz=446_500_000, mode="NFM")
        p.update(bad)
        with pytest.raises(prog.ProgramError, match=says):
            prog.validate(doc(picks=[p]))


def test_a_pick_from_heard_knows_its_digital_mode():
    dmr = dict(f=147_105_000, demod="NFM", band="2m", seconds=5, peak=-20, utc="a",
               digital=dict(protocol="DMR", voice_protocol="DMR"))
    assert prog.pick_from_heard([dmr], 147_105_000)["digital"] == "DMR"
    assert "analog" not in prog.pick_from_heard([dmr], 147_105_000)
    # One sync alone is too often a false one; two are taken.
    once = dict(dmr, digital=dict(protocol="dPMR"))
    assert "digital" not in prog.pick_from_heard([once], 147_105_000)
    assert prog.pick_from_heard([once, once], 147_105_000)["digital"] == "dPMR"
    # A Fusion repeater: YSF decoded, and analog voice on another stop.
    ysf = dict(dmr, digital=dict(protocol="YSF", voice_protocol="YSF"))
    analog = dict(f=147_105_000, demod="NFM", band="2m", seconds=8, peak=-20, utc="b",
                  voice_type="analog")
    p = prog.pick_from_heard([ysf, analog], 147_105_000)
    assert p["digital"] == "YSF" and p["analog"] is True


def test_by_hand_and_whole_groups(tmp_path):
    s = scanner(tmp_path)
    run(s, dict(op="add", kind="pick", hz=446_500_000, from_="x"))   # unknown fields ignored
    run(s, dict(op="add", kind="pick", **{"from": "hand"}, hz=446_500_000, mode="NFM",
                digital="YSF", analog=True, name="Fusion"),
        dict(op="add", kind="pick", **{"from": "hand"}, hz=121_500_000, mode=None, name="Guard"),
        dict(op="groups", add="noaa"), dict(op="groups", add="noaa"), dict(op="groups", add="murs"))
    picks = {p["hz"]: p for p in s.program["picks"]}
    assert picks[446_500_000] == dict(hz=446_500_000, mode="NFM", source="set", group="70cm",
                                      name="Fusion", digital="YSF", analog=True)
    assert picks[121_500_000]["mode"] == "AM"                 # the band plan's, for Auto
    assert s.program["groups"] == ["murs", "noaa"]
    run(s, dict(op="update", kind="pick", hz=446_500_000, fields=dict(analog=False)))
    assert picks[446_500_000]["analog"] is False
    run(s, dict(op="update", kind="pick", hz=446_500_000, fields=dict(mode="AM")))
    assert "digital" not in s.program["picks"][1]


def hinted(tmp_path, tx, pick, d=None):
    from test_scanner import FakeDigital
    d = d or FakeDigital(talk=(0.0, 0.0))
    s = Scanner(SimRadio(tx=tx), enabled={"vhf_high"}, digital=d,
                heard_path=str(tmp_path / "heard.json"), settings_path=str(tmp_path / "s.json"))
    s.command("hold", mode="until_quiet", s=10)
    run(s, dict(op="add", kind="pick", **{"from": "hand"}, **pick), dict(op="run", on=True))
    return s, d


def test_a_digital_pick_goes_straight_to_dsd_neo_in_its_mode(tmp_path):
    s, d = hinted(tmp_path, [(154_000_000, "P25", 1.0, 0.0, 0.0, 0.05)],
                  dict(hz=154_000_000, mode="NFM", digital="P25"))
    while not s.locked and s.clock < 5:
        s.step()
    t_lock = s.clock
    s.step()
    assert s.locked and s.locked.get("digital") and d.modes == ["P25"]
    assert s.clock - t_lock < 0.2                       # no check's wait
    assert s.locked["via"] == "program: P25"


def test_without_a_hint_the_chain_decides_and_dsd_neo_tries_every_mode(tmp_path):
    from test_scanner import FakeDigital
    d = FakeDigital(talk=(0.0, 0.0))
    s = Scanner(SimRadio(tx=[(154_000_000, "P25", 1.0, 0.0, 0.0, 0.05)]), enabled={"vhf_high"},
                digital=d)
    s.command("digital", on=True)
    while not (s.locked and s.locked.get("digital")) and s.clock < 5:
        s.step()
    assert d.modes == [None]


def test_a_mixed_pick_plays_analog_and_decodes_digital(tmp_path):
    # A Fusion repeater in automatic mode: C4FM (the simulator's four-level
    # FSK) for 3 s, then analog voice (a tone) from 3 s on.
    tx = [(154_000_000, "P25", 3.0, 1000.0, 0.0, 0.05), (154_000_000, "NFM", 1000.0, 1.0, 3.0, 0.05)]
    s, d = hinted(tmp_path, tx, dict(hz=154_000_000, mode="NFM", digital="YSF", analog=True))
    logs = []
    s.on_log = logs.append
    seen_digital = False
    while s.clock < 8:
        s.step()
        seen_digital |= bool(s.locked and s.locked.get("digital"))
    assert seen_digital and d.modes and d.modes[0] == "YSF"
    assert s.locked and not s.locked.get("digital") and s.locked["admitted"]
    assert s.locked["via"] == "analog after digital"
    ended = [m for m in logs if m.get("type") == "log"]
    assert any(m["why"].startswith("analog voice after digital") for m in ended)


def syncing(until):
    """dsd-neo syncing on frames (a DMR repeater's idle ones) for `until`
    seconds of the stop's audio, with no voice."""
    from test_scanner import FakeDigital

    class Syncing(FakeDigital):
        sync_n = 0

        def read_codes(self):
            if self.t < until:
                self.sync_n += 1
    return Syncing(talk=(0.0, 0.0))


# Four-level FSK for 3 s takes the stop to dsd-neo; then a quieted FM
# carrier, as a DMR repeater's idle frames read to the FM checks.
DMR_HANG_TX = [(154_000_000, "P25", 3.0, 1000.0, 0.0, 0.05),
               (154_000_000, "NFM", 1000.0, 1.0, 3.0, 0.05)]
DMR_MIXED = dict(hz=154_000_000, mode="NFM", digital="DMR", analog=True)


def back_to_analog_at(s, end=14):
    """The radio time the mixed check turned a held stop back to analog
    (unheld, a stop with no voice ends as quiet first)."""
    while not (s.locked and s.locked.get("digital")) and s.clock < 5:
        s.step()
    s.command("pause", on=True)
    was = True
    while s.clock < end:
        s.step()
        dig = bool(s.locked and s.locked.get("digital"))
        if was and not dig and s.locked and s.locked.get("via") == "analog after digital":
            return s.clock
        was = dig
    return None


def test_a_mixed_pick_stays_digital_while_dsd_neo_still_syncs(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    s, d = hinted(tmp_path / "a", DMR_HANG_TX, DMR_MIXED, syncing(0.0))
    quick = back_to_analog_at(s)
    s, d = hinted(tmp_path / "b", DMR_HANG_TX, DMR_MIXED, syncing(6.0))
    late = back_to_analog_at(s)
    assert quick is not None and late is not None
    # Idle frames for 6 s of the digital stop: analog only once they end.
    assert late - quick > 4.0


def test_a_stop_begun_with_hold_on_is_held(tmp_path):
    s, d = hinted(tmp_path, DMR_HANG_TX, DMR_MIXED, syncing(0.0))
    assert back_to_analog_at(s) is not None
    assert s.locked.get("held") and s.paused


def test_a_held_analog_stop_on_a_dmr_pick_still_goes_to_dsd_neo(tmp_path):
    # Analog voice for 3 s, held; then what DMR reads as: no FM quieting.
    tx = [(154_000_000, "NFM", 3.0, 1000.0, 0.0, 0.05),
          (154_000_000, "NOISE", 1000.0, 1.0, 3.0, 0.05)]
    s, d = hinted(tmp_path, tx, DMR_MIXED)
    s.command("noise_squelch", on=False)
    while not (s.locked and s.locked["admitted"]) and s.clock < 3:
        s.step()
    assert s.locked and not s.locked.get("digital")
    s.command("pause", on=True)
    while s.clock < 6:
        s.step()
    assert s.locked and s.locked.get("digital") and d.modes == ["DMR"]
    assert s.locked["via"] == "program: DMR"


def test_a_mixed_pick_heard_as_analog_first_stays_analog(tmp_path):
    s, d = hinted(tmp_path, [(154_000_000, "NFM", 1000.0, 1.0, 0.0, 0.05)],
                  dict(hz=154_000_000, mode="NFM", digital="YSF", analog=True))
    s.command("noise_squelch", on=False)
    s.command("p25_skip", on=False)
    while s.clock < 4:
        s.step()
    assert s.locked and not s.locked.get("digital") and d.began == []


def test_a_pick_stops_whatever_groups_are_checked(tmp_path):
    # The pick is in the marine band; only 2 m is checked on Bands to scan.
    s = Scanner(SimRadio(tx=[(156_800_000, "NFM", 1.0, 0.0, 0.0, 0.05)]), enabled={"2m"},
                heard_path=str(tmp_path / "heard.json"))
    s.command("noise_squelch", on=False)
    run(s, dict(op="add", kind="pick", **{"from": "hand"}, hz=156_800_000, mode="NFM", name="Ch 16"),
        dict(op="run", on=True))
    while not s.locked and s.clock < 5:
        s.step()
    assert s.locked and s.locked["f"] == 156_800_000 and s.locked["band"]["id"] == "program"
    assert s.locked["band"]["group"] == "Ch 16"


def test_a_tone_is_taken_only_when_read_again_and_again():
    base = dict(f=456_000_000, demod="NFM", band="uhf", seconds=10, peak=-20, utc="a")
    once = [dict(base, tone=250.3), dict(base), dict(base)]
    assert "tone" not in prog.pick_from_heard(once, 456_000_000)
    twice = [dict(base, tone=118.8), dict(base, tone=118.8), dict(base, tone=179.9)]
    assert prog.pick_from_heard(twice, 456_000_000)["tone"] == 118.8
    split = [dict(base, tone=118.8), dict(base, tone=118.8), dict(base, tone=179.9),
             dict(base, tone=179.9)]
    assert "tone" not in prog.pick_from_heard(split, 456_000_000)


def test_the_sample_program_loads_and_scans():
    """programs/sample-vhf-uhf.sdrprogram.json, shipped with the repository:
    valid, its groups in the band plan, every pick a frequency the scanner
    can lock in the mode given, and valid against the JSON schema too."""
    import json
    import scanner
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "programs", "sample-vhf-uhf.sdrprogram.json")
    doc = prog.load(path)
    assert doc["picks"] and all(g in scanner.BY_ID for g in doc["groups"])
    for p in doc["picks"]:
        assert scanner.in_range(p["hz"]) and p["mode"] in scanner.LOCK, p
    try:
        import jsonschema
    except ImportError:
        return
    with open(os.path.join(root, "docs", "program.schema.json")) as fh:
        jsonschema.validate(json.load(open(path)), json.load(fh))


# -- version 2: codes, talkgroups, conditioned skips, block wins ----------------
# Made-up codes and talkgroups throughout.

NAC1 = {"kind": "NAC", "value": 0x123}
NAC2 = {"kind": "NAC", "value": 0x456}
CC1 = {"kind": "CC", "value": 1}


def analog(tone):
    return dict(kind="analog", tone=tone)


def p25(code, tg=None):
    return dict(kind="digital", tone=None, family="P25", code=code, tg=tg)


def test_a_version_1_program_reads_as_version_2_unchanged():
    v1 = doc(version=1, picks=[dict(hz=146_520_000, mode="NFM", tone=100.0)],
             skips=[dict(hz=146_550_000, why="noisy")])
    out = prog.validate(v1)
    assert out["version"] == 2
    assert out["picks"][0]["tone"] == 100.0 and prog.whole(out["skips"][0])


def test_codes_and_talkgroups_are_read_and_checked():
    out = prog.validate(doc(picks=[dict(hz=453_000_000, mode="NFM", digital="P25",
                                        code="NAC 123", talkgroups="10, 20")],
                            skips=[dict(hz=453_000_000, why="other system", code=NAC2)]))
    assert out["picks"][0]["code"] == NAC1 and out["picks"][0]["talkgroups"] == [10, 20]
    assert not prog.whole(out["skips"][0])
    for bad, says in [
        (dict(hz=453_000_000, mode="NFM", digital="DMR", code=NAC1), "P25"),
        (dict(hz=453_000_000, mode="AM", code=NAC1), "NFM"),
        (dict(hz=453_000_000, mode="NFM", code={"kind": "NAC", "value": 0xFFF}), "NAC"),
        (dict(hz=453_000_000, mode="NFM", code={"kind": "CC", "value": 16}), "CC"),
    ]:
        with pytest.raises(prog.ProgramError, match=says):
            prog.validate(doc(picks=[bad]))


def test_one_frequency_may_hold_a_pick_per_code():
    out = prog.validate(doc(picks=[dict(hz=453_000_000, mode="NFM", code=NAC1),
                                   dict(hz=453_000_000, mode="NFM", code=NAC2)]))
    assert len(out["picks"]) == 2
    with pytest.raises(prog.ProgramError):
        prog.validate(doc(picks=[dict(hz=453_000_000, mode="NFM", code=NAC1),
                                 dict(hz=453_000_000, mode="NFM", code="NAC 123")]))


def test_block_wins_whatever_is_more_specific():
    pick = dict(hz=1, mode="NFM", tone=100.0)
    assert prog.decide([pick], [], analog(100.0)) == ("play", pick)
    # A skip of that tone beats a pick of it, however the two are written.
    tone_skip = dict(hz=1, why="x", tone=100.0)
    v, why = prog.decide([pick], [tone_skip], analog(100.0))
    assert v == "skip" and "excluded" in why
    # A skip of another tone leaves this one alone.
    assert prog.decide([pick], [dict(hz=1, why="x", tone=123.0)], analog(100.0))[0] == "play"


def test_unknowns_wait_until_they_can_change_nothing():
    pick = dict(hz=1, mode="NFM", tone=100.0)
    assert prog.decide([pick], [], analog(prog.UNKNOWN)) == ("wait", None)
    assert prog.decide([pick], [], analog(None), final=True)[0] == "skip"
    # A pick with no tone plays whatever tone comes: no reason to wait.
    open_pick = dict(hz=1, mode="NFM")
    assert prog.decide([open_pick], [], analog(prog.UNKNOWN)) == ("play", open_pick)
    # ...unless a tone skip could still apply.
    assert prog.decide([open_pick], [dict(hz=1, why="x", tone=100.0)],
                       analog(prog.UNKNOWN)) == ("wait", None)


def test_a_digital_pick_plays_its_code_and_passes_over_others():
    pick = dict(hz=1, mode="NFM", digital="P25", code=NAC1)
    obs = dict(kind="digital", tone=None, family="P25", code=prog.UNKNOWN)
    assert prog.decide([pick], [], obs) == ("wait", None)
    assert prog.decide([pick], [], p25(NAC1)) == ("play", pick)
    v, why = prog.decide([pick], [], p25(NAC2))
    assert v == "skip" and "NAC 456" in why
    # DMR there: nothing includes it.
    assert prog.decide([pick], [], dict(kind="digital", tone=None, family="DMR", code=CC1))[0] == "skip"
    # An analog signal on a digital-only pick does not play.
    assert prog.decide([pick], [], analog(None))[0] == "skip"
    # A code skip excludes that code from an any-code pick.
    any_p25 = dict(hz=1, mode="NFM", digital="P25")
    assert prog.decide([any_p25], [dict(hz=1, why="x", code=NAC2)], p25(NAC2))[0] == "skip"
    assert prog.decide([any_p25], [dict(hz=1, why="x", code=NAC2)], p25(NAC1))[0] == "play"


def test_talkgroups_pick_calls_never_the_channel():
    pick = dict(hz=1, mode="NFM", digital="P25", talkgroups=[10])
    skip = dict(hz=1, why="x", talkgroups=[20])
    # The channel plays: talkgroups are per call.
    assert prog.decide([pick], [skip], p25(NAC1))[0] == "play"
    calls = [prog.call_ok([pick], [skip], p25(NAC1, tg)) for tg in (10, 20, 30, None)]
    assert calls == [True, False, False, False]
    # Any talkgroup but the skipped one.
    any_tg = dict(hz=1, mode="NFM", digital="P25")
    assert [prog.call_ok([any_tg], [skip], p25(NAC1, tg)) for tg in (10, 20, None)] == [True, False, True]


def test_dsd_neo_gets_only_what_it_can_enforce_exactly():
    picks = [dict(hz=1, mode="NFM", digital="P25", code=NAC1, talkgroups=[10])]
    skips = [dict(hz=1, why="x", code=NAC2), dict(hz=1, why="x", talkgroups=[20])]
    pol = prog.dsd_policy(picks, skips)
    assert pol["args"] == ["--nac-allow", "123", "--nac-block", "456"]
    assert pol["groups"] == [(10, "A"), (20, "B")] and pol["allow_only"]
    # A pick with any code admits every code: no allow list.
    pol = prog.dsd_policy([dict(hz=1, mode="NFM", digital="P25")], [])
    assert pol is None
    # A talkgroup skip tied to a code is the scanner's to check, per call.
    pol = prog.dsd_policy([dict(hz=1, mode="NFM", digital="P25")],
                          [dict(hz=1, why="x", code=NAC2, talkgroups=[20])])
    assert pol is None
    # DMR color codes go as decimal.
    pol = prog.dsd_policy([dict(hz=1, mode="NFM", digital="DMR", code=CC1)], [])
    assert pol["args"] == ["--dcc-allow", "1"] and not pol["allow_only"]


# -- version 2 in the scanner -------------------------------------------------------

P25_AT = [(154_000_000, "P25", 1.0, 0.0, 0.0, 0.05)]


def coded(tmp_path, pick, skips=(), **fake):
    """A running program with one hand-made pick on 154.000 and a fake
    dsd-neo that reads `fake`'s code and calls."""
    from test_scanner import FakeDigital
    d = FakeDigital(**fake)
    s = Scanner(SimRadio(tx=P25_AT), enabled={"vhf_high"}, digital=d,
                heard_path=str(tmp_path / "heard.json"), settings_path=str(tmp_path / "s.json"))
    s.command("hold", mode="until_quiet", s=10)
    run(s, dict(op="add", kind="pick", **{"from": "hand"}, hz=154_000_000, mode="NFM", **pick),
        *[dict(op="add", kind="skip", hz=154_000_000, **k) for k in skips], dict(op="run", on=True))
    return s, d


def test_the_editor_keeps_a_row_per_tone_and_code(tmp_path):
    s = scanner(tmp_path)
    F = 146_940_000
    run(s, dict(op="add", kind="pick", **{"from": "hand"}, hz=F, mode="NFM", digital="P25", code="NAC 123"),
        dict(op="add", kind="pick", **{"from": "hand"}, hz=F, mode="NFM", digital="P25", code="NAC 456",
             talkgroups="10,20"),
        dict(op="add", kind="skip", hz=F, tone=100.0, why="other users"))
    P = s.program
    assert [prog.code_text(p["code"]) for p in P["picks"]] == ["NAC 123", "NAC 456"]
    assert P["picks"][1]["talkgroups"] == [10, 20] and P["skips"][0]["tone"] == 100.0
    # A row is named by its code.
    run(s, dict(op="update", kind="pick", hz=F, at_code="NAC 456", fields=dict(name="Site B")))
    assert P["picks"][1]["name"] == "Site B" and "name" not in P["picks"][0]
    run(s, dict(op="remove", kind="pick", hz=F, at_code="NAC 123"))
    assert [p["name"] for p in P["picks"]] == ["Site B"]
    # A conditioned skip stays beside picks; a skip of the frequency does not.
    run(s, dict(op="add", kind="skip", hz=F))
    assert P["picks"] == [] and len(P["skips"]) == 2
    # A pick removes the whole skip only.
    run(s, dict(op="add", kind="pick", hz=F))
    assert len(P["picks"]) == 1 and [k.get("tone") for k in P["skips"]] == [100.0]
    run(s, dict(op="remove", kind="skip", hz=F, at_tone=100.0))
    assert P["skips"] == []


def test_a_pick_for_one_code_plays_it(tmp_path):
    s, d = coded(tmp_path, dict(digital="P25", code="NAC 123"), code=("NAC", 0x123), talk=(0.5, 6.0))
    lock_events(s, 4)
    assert d.policies[0]["args"] == ["--nac-allow", "123"]
    assert s.locked and s.locked["prog_ok"] and d.voice_n > 0 and not d.mute
    assert s.locked["band"]["group"] == "My program pick" or s.locked["band"]["group"]


def test_a_pick_for_one_code_passes_over_another(tmp_path):
    s, d = coded(tmp_path, dict(digital="P25", code="NAC 123"), code=("NAC", 0x456), talk=(0.5, 6.0))
    logs = [m for m in lock_events(s, 8) if m.get("type") == "log"]
    assert logs and logs[0]["why"].startswith("not in the program: P25, NAC 456"), logs
    assert d.voice_n == 0                                   # muted until it played, and it never did


def test_a_skipped_code_is_passed_over_on_an_any_code_pick(tmp_path):
    s, d = coded(tmp_path, dict(digital="P25"), skips=[dict(code="NAC 456", why="other system")],
                 code=("NAC", 0x456), talk=(0.5, 6.0))
    logs = [m for m in lock_events(s, 8) if m.get("type") == "log"]
    assert logs and logs[0]["why"].startswith("excluded in the program: NAC 456"), logs
    assert d.policies[0]["args"] == ["--nac-block", "456"]


def test_a_talkgroup_pick_mutes_other_calls(tmp_path):
    s, d = coded(tmp_path, dict(digital="P25", talkgroups="10"), code=("NAC", 0x123),
                 talkgroup=20, talk=(0.5, 6.0))
    lock_events(s, 4)
    assert d.policies[0]["groups"] == [(10, "A")] and d.policies[0]["allow_only"]
    assert d.heard_n > 0 and d.voice_n == 0 and d.mute
    s2, d2 = coded(tmp_path, dict(digital="P25", talkgroups="10"), code=("NAC", 0x123),
                   talkgroup=10, talk=(0.5, 6.0))
    lock_events(s2, 4)
    assert d2.voice_n > 0 and not d2.mute
    assert s2.locked and s2.locked["tg_ids"] == {10}


def test_a_group_in_the_program_includes_what_its_skips_do_not(tmp_path):
    # 2m is in the program with no pick on 146.940: any signal there plays,
    # but a skip of one tone passes that tone over.
    tx = [(146_940_000, "NFM/T100.0", 1.0, 0.0, 0.0, 0.05)]
    s = scanner(tmp_path, tx=tx)
    run(s, dict(op="add", kind="skip", hz=146_940_000, tone=100.0, why="other users"),
        dict(op="add", kind="pick", hz=146_520_000), dict(op="groups", ids=["2m"]), dict(op="run", on=True))
    logs = [m for m in lock_events(s, 6) if m.get("type") == "log" and m["f"] == 146_940_000]
    assert logs and logs[0]["why"].startswith("excluded in the program: 100.0 Hz"), logs
