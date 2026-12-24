"""What keeps long unattended runs in order: the state folder's logs kept
to size, a record of each run's conditions at Play, and the check that
Heard and the recordings agree."""
import json
import os
import sys

import paths

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_rotate_moves_only_an_oversized_log_and_keeps_one_older_copy(tmp_path):
    log = tmp_path / "dsd-neo.log"
    log.write_bytes(b"x" * 10)
    assert not paths.rotate(str(log), limit=10)            # at the limit: left alone
    log.write_bytes(b"y" * 11)
    assert paths.rotate(str(log), limit=10)
    assert not log.exists() and (tmp_path / "dsd-neo.log.1").read_bytes() == b"y" * 11
    log.write_bytes(b"z" * 12)
    assert paths.rotate(str(log), limit=10)                 # the older copy is replaced
    assert (tmp_path / "dsd-neo.log.1").read_bytes() == b"z" * 12
    assert not paths.rotate(str(tmp_path / "none.log"))     # no log: nothing to do


def test_version_reads_the_appimage_file_else_falls_back(tmp_path, monkeypatch):
    v = paths.version()
    assert isinstance(v, str) and v
    # The AppImage's layout: VERSION beside the program's folder.
    prog = tmp_path / "sdrscannerpy"
    prog.mkdir()
    (tmp_path / "VERSION").write_text("v9.9.9\n")
    monkeypatch.setattr(paths, "__file__", str(prog / "paths.py"))
    assert paths.version() == "v9.9.9"


def test_dsd_neo_log_is_rotated_when_a_stop_begins_and_codes_still_read(tmp_path, monkeypatch):
    """dsd-neo starts afresh per stop, so its log is cut at begin(), before
    the stop's offset is taken: this stop's codes are still counted."""
    import trunk
    from test_trunk import LOG
    monkeypatch.setattr(paths, "LOG_LIMIT", 1000)
    monkeypatch.setattr(paths.rotate, "__defaults__", (1000,))
    log = tmp_path / "dsd-neo.log"
    log.write_bytes(b"old\n" * 400)                         # over the limit
    d = trunk.Digital(lambda a: None, command=["sleep", "60"], log_path=str(log))
    try:
        d.begin(441_000_000)
        assert (tmp_path / "dsd-neo.log.1").stat().st_size == 1600
        assert d._log_at == (log.stat().st_size if log.exists() else 0)
        with open(log, "ab") as fh:
            fh.write(LOG)
        d.read_codes()
        assert d.access[("NAC", 0x1A2, None, "log")] == 1
    finally:
        d.close()


def test_play_notes_the_run_without_the_radio_id_or_folders(tmp_path):
    from scanner import Scanner, SimRadio
    s = Scanner(SimRadio(), enabled={"2m"}, powered=False, data_dir=str(tmp_path))
    for on in (True, True, False, True):                    # the second: already on
        s.command("power", on=on)
        s.step()                                            # commands apply on a step
    lines = [json.loads(x) for x in (tmp_path / paths.RUNS_FILE).read_text().splitlines()]
    assert len(lines) == 2
    r = lines[0]
    assert r["started"].endswith("Z") and r["version"]
    assert r["settings"]["enabled"] == ["2m"]
    assert not {"radio", "data_dir", "recordings_dir"} & set(r["settings"])


def test_check_recordings_reports_missing_unnamed_and_unlinked(tmp_path, capsys):
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    try:
        import check_recordings as c
    finally:
        sys.path.pop(0)
    data, rec = tmp_path / "data", tmp_path / "data" / "audio_recordings"
    (rec / "digital").mkdir(parents=True)
    kept, stray, gone = rec / "a.wav", rec / "stray.wav", rec / "gone.wav"
    kept.write_bytes(b"")
    stray.write_bytes(b"")
    (rec / "digital" / "call1.wav").write_bytes(b"")
    (rec / "digital" / "calls.jsonl").write_text(
        json.dumps(dict(type="publish", file="call1.wav")) + "\n" +
        json.dumps(dict(type="publish", file="call2.wav")) + "\n" +
        json.dumps(dict(type="publish", file="bad.wav", failed=True)) + "\n")
    (data / paths.HEARD_FILE).write_text(json.dumps([
        dict(recording_path=str(kept)),
        dict(recording_path=str(gone),
             calls=[dict(file="call1.wav", path=str(rec / "digital" / "call1.wav"))])]))
    r = c.check(str(data), str(rec))
    assert r["missing"] == [str(gone)]
    assert r["unnamed"] == [str(stray)]
    assert r["unlinked"] == ["call2.wav"]
    # An exported Heard names the stray: it no longer counts.
    export = tmp_path / "export.json"
    export.write_text(json.dumps(dict(type="heard", entries=[dict(recording_path=str(stray))])))
    assert c.check(str(data), str(rec), [str(export)])["unnamed"] == []
    assert c.main(["--data-dir", str(data), "--show", "1"]) == 1
    assert "missing: 1" in capsys.readouterr().out


def test_voice_protocol_comes_from_the_calls_system_names():
    from scanner import protocol_from_system, voice_protocols
    assert [protocol_from_system(n) for n in ("P25_625", "DMR_CC_1", "NXDN48", "", None, "XYZ")] == \
        ["P25", "DMR", "NXDN", None, None, None]
    h = dict(digital=dict(voice=True, voice_protocol=""),
             calls=[dict(system="P25_425"), dict(system="DMR_CC_1"), dict(system="")])
    voice_protocols(h)
    assert h["digital"]["voice_protocol"] == "DMR, P25"
    kept = dict(digital=dict(voice=True, voice_protocol="P25p1"), calls=[dict(system="DMR_CC_1")])
    voice_protocols(kept)                                   # dsd-neo's own answer stays
    assert kept["digital"]["voice_protocol"] == "P25p1"
    silent = dict(digital=dict(voice=False, voice_protocol=""), calls=[dict(system="P25_1")])
    voice_protocols(silent)                                 # no voice: nothing to name
    assert silent["digital"]["voice_protocol"] == ""


def test_check_recordings_reports_the_old_state_folder(tmp_path):
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    try:
        import check_recordings as c
    finally:
        sys.path.pop(0)
    rec = tmp_path / "recordings"
    rec.mkdir()
    (rec / "a.wav").write_bytes(b"x" * 10)
    (rec / "b.wav").write_bytes(b"x" * 5)
    (tmp_path / paths.HEARD_FILE).write_text("[]")
    o = c.old_state(str(tmp_path), {os.path.realpath(str(rec / "a.wav"))})
    assert (o["files"], o["bytes"], o["named"]) == (2, 15, 1)
    assert o["heard"] == str(tmp_path / paths.HEARD_FILE)
    assert c.old_state(str(tmp_path / "none"), set())["files"] == 0


# -- Time to first audio, audio-gap parts, the scheduled-station check -------

def test_p25_joins_counts_header_and_late_entry_across_reads():
    import trunk
    s = (b"10:00:00 Sync: +P25p1 NAC/CC: 625;  HDU\n"
         b"10:00:00 Sync: +P25p1 NAC/CC: 625;  LDU1\n"
         b"10:00:01 Sync: +P25p1 NAC/CC: 625;  LDU2\n"
         b"10:00:01 Sync: +P25p1 NAC/CC: 625;  TDU\n"
         b"10:00:03 Sync: +P25p1  [NID parity override]NAC/CC: 625;  LDU2 (late entry)\n")
    assert trunk.p25_joins(s) == (1, 1, True)
    # The transmission still running at the end of one read is not counted
    # again when the next read starts with its frames.
    more = (b"10:00:03 Sync: +P25p1 NAC/CC: 625;  LDU1\n"
            b"10:00:04 Sync: +P25p1 NAC/CC: 625;  TDU\n"
            b"10:00:05 Sync: +P25p1 NAC/CC: 625;  \x1b[0mHDU\n")
    assert trunk.p25_joins(more, True) == (1, 0, True)


def test_heard_carries_time_to_first_audio():
    from scanner import Scanner, SimRadio, lock_events
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    logs = [m for m in lock_events(s, 30) if m.get("type") == "log"]
    assert logs
    e = logs[0]
    assert e["admitted_s"] >= 0 and e["admitted_s"] <= e["stayed"]
    assert "sweep_s" not in logs[0] or logs[0]["sweep_s"] > 0
    assert any("sweep_s" in m for m in logs)              # once a sweep pass has ended


def test_a_digital_stop_records_its_first_voice():
    import test_scanner
    from scanner import lock_events
    s, d = test_scanner.digital_scanner(talk=(1.0, 3.0), hold="until_quiet", hold_s=1.0)
    logs = [m for m in lock_events(s, 40) if m.get("type") == "log" and m.get("digital")]
    assert logs, "no digital stop"
    e = logs[0]
    assert e["digital"]["voice"] and 0.9 <= e["first_voice_s"] <= 3.0
    assert "admitted_s" not in e                          # digital audio is dsd-neo's voice


def test_an_audio_gap_says_where_the_pause_went(capsys):
    from scanner import Scanner, SimRadio
    s = Scanner(SimRadio(tx=[]), enabled={"2m"})
    s._read_at = 0.0
    with s._timed("Heard save"):
        pass
    s._sect["Heard save"] = 0.40                          # as if it had taken 400 ms
    assert Scanner._pause_parts(0.65, dict(s._sect)) == "Heard save 400 ms, unaccounted 250 ms"
    assert Scanner._pause_parts(0.30, {"status": 0.004}) == "unaccounted 296 ms"


def test_check_ids_counts_a_schedule_caught_missed_and_what_held_it(tmp_path):
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import check_ids
    import datetime as dt
    t0 = dt.datetime(2026, 12, 24, 3, 0, tzinfo=dt.timezone.utc)
    z = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
    heard = []
    # The scanner busy all along: one stop every 50 s somewhere else.
    for i in range(0, 4 * 3600, 50):
        heard.append(dict(id=f"x{i}", utc=z(t0 + dt.timedelta(seconds=i)), f=460_000_000,
                          seconds=40, stayed=45, why="quiet; DMR, trunked"))
    # An ID every 10 minutes from 03:02; caught at 03:02, 03:12, 03:42 (a fragment), 04:02.
    for m, secs in ((2, 4), (12, 3), (42, 0.4), (62, 4)):
        heard.append(dict(id=f"id{m}", utc=z(t0 + dt.timedelta(minutes=m, seconds=3)), f=146_520_000,
                          seconds=secs, stayed=secs + 1, why="quiet"))
    (tmp_path / "scanner_heard.json").write_text(json.dumps(heard))
    E = check_ids.entries(str(tmp_path), [])
    r = check_ids.check(E, 146_520_000)
    assert abs(r["period"] - 600) < 1
    kinds = [d["kind"] for d in r["due"]]
    assert kinds.count("whole") == 3 and kinds.count("fragment") == 1
    assert kinds.count("missed") == len(kinds) - 4 and kinds.count("missed") >= 18
    missed = [d for d in r["due"] if d["kind"] == "missed"]
    assert all(d["held"] and d["held"][0]["fhz"] == 460_000_000 for d in missed)
    assert check_ids.main(["--mhz", "146.52", "--data-dir", str(tmp_path)]) == 0
