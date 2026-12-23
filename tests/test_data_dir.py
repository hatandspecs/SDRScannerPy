"""The data folder (paths.py): where Heard, the skip list, the program, the
activity map and the recordings are kept, and choosing another. No radio.

    cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python -m pytest -q tests/test_data_dir.py
"""
import json
import os

import paths
import program as prog
from scanner import Scanner, SimRadio


def scanner(tmp_path, data="data", **kw):
    return Scanner(SimRadio(tx=[]), enabled={"2m"}, data_dir=str(tmp_path / data),
                   settings_path=str(tmp_path / "state" / "scanner_settings.json"), **kw)


def apply(s, name, **kw):
    logs = []
    s.on_log = logs.append
    s.command(name, **kw)
    while not s.cmds.empty():
        s._apply(*s.cmds.get())
    return logs


def test_everything_is_kept_in_the_data_folder(tmp_path):
    (tmp_path / "state").mkdir()
    s = scanner(tmp_path)
    d = tmp_path / "data"
    assert s.data_dir == str(d) and s.rec_dir == str(d / "audio_recordings")
    apply(s, "lockout_add", mhz=146.52)
    apply(s, "program", op="add", kind="pick", hz=146_940_000)
    s.activity.save()
    for f in ("scanner_lockouts.json", "program.json", "activity_map.npz"):
        assert (d / f).exists(), f
    assert not (tmp_path / "state" / "scanner_lockouts.json").exists()
    # The default folder is not written into the settings: it stays the default.
    saved = json.loads((tmp_path / "state" / "scanner_settings.json").read_text())
    assert "data_dir" not in saved and "recordings_dir" not in saved


def test_an_empty_folder_gets_a_copy_and_the_old_one_stays(tmp_path):
    (tmp_path / "state").mkdir()
    s = scanner(tmp_path)
    apply(s, "program", op="add", kind="pick", hz=146_940_000)
    logs = apply(s, "data_dir", path=str(tmp_path / "usb"))
    assert any(m.get("type") == "data_dir" for m in logs)
    new = tmp_path / "usb"
    assert s.data_dir == str(new) and s.rec_dir == str(new / "audio_recordings")
    assert prog.load(str(new / "program.json"))["picks"][0]["hz"] == 146_940_000
    assert (tmp_path / "data" / "program.json").exists()           # left in place
    saved = json.loads((tmp_path / "state" / "scanner_settings.json").read_text())
    assert saved["data_dir"] == str(new) and "recordings_dir" not in saved
    # Remembered at the next start.
    again = scanner(tmp_path)
    assert again.data_dir == str(new) and again.program["picks"][0]["hz"] == 146_940_000


def test_a_folder_with_data_is_opened(tmp_path):
    (tmp_path / "state").mkdir()
    other = tmp_path / "field"
    other.mkdir()
    p = prog.new("Field day")
    p["picks"] = [dict(hz=446_000_000, mode="NFM", source="set")]
    prog.save(str(other / "program.json"), p)
    (other / "scanner_heard.json").write_text(json.dumps([dict(f=446_000_000, utc="x", id="a")]))
    s = scanner(tmp_path)
    apply(s, "program", op="add", kind="pick", hz=146_940_000)
    apply(s, "data_dir", path=str(other))
    assert s.program["name"] == "Field day" and len(s.heard) == 1
    assert prog.load(str(tmp_path / "data" / "program.json"))["picks"][0]["hz"] == 146_940_000


def test_a_chosen_recordings_folder_stays_put(tmp_path):
    (tmp_path / "state").mkdir()
    s = scanner(tmp_path)
    apply(s, "recordings_dir", path=str(tmp_path / "clips"))
    apply(s, "data_dir", path=str(tmp_path / "usb"))
    assert s.rec_dir == str(tmp_path / "clips")
    saved = json.loads((tmp_path / "state" / "scanner_settings.json").read_text())
    assert saved["recordings_dir"] == str(tmp_path / "clips")


def test_an_unwritable_folder_is_refused(tmp_path):
    (tmp_path / "state").mkdir()
    s = scanner(tmp_path)
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o500)
    try:
        logs = apply(s, "data_dir", path=str(ro / "sub"))
    finally:
        ro.chmod(0o700)
    assert s.data_dir == str(tmp_path / "data")
    assert any(m.get("type") == "notice" and "cannot write" in m["text"] for m in logs)


def test_the_old_state_folder_is_copied_once(tmp_path):
    state, data = tmp_path / "state", tmp_path / "home" / "sdrscannerpy"
    state.mkdir()
    (state / "scanner_heard.json").write_text("[]")
    (state / "scanner_lockouts.json").write_text("[]")
    (state / "scanner_settings.json").write_text(json.dumps(
        {"recordings_dir": str(state / "recordings"), "squelch": 12}))
    assert paths.migrate(str(state), str(data)) == ["scanner_heard.json", "scanner_lockouts.json"]
    assert (data / "scanner_heard.json").exists() and (state / "scanner_heard.json").exists()
    saved = json.loads((state / "scanner_settings.json").read_text())
    assert saved == {"squelch": 12}                 # the old default recordings folder is forgotten
    (data / "scanner_heard.json").write_text('[{"f": 1}]')
    assert paths.migrate(str(state), str(data)) == []           # never again over newer data
    assert json.loads((data / "scanner_heard.json").read_text()) == [{"f": 1}]


def test_a_chosen_recordings_folder_survives_the_copy(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    (state / "scanner_settings.json").write_text(json.dumps({"recordings_dir": "/mnt/clips"}))
    paths.migrate(str(state), str(tmp_path / "data"))
    assert json.loads((state / "scanner_settings.json").read_text())["recordings_dir"] == "/mnt/clips"
