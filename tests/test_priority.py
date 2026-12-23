"""Priority: program picks flagged priority, watched while the scanner
sweeps the checked groups (Discovery + priority) or runs the program."""

from scanner import DC_MASK_HZ, USABLE_HZ, Scanner, SimRadio, plan_looks
from scanner import lock_events as _run


def lock_events(s, seconds):
    """Heard entries, running to radio time `seconds` (not for seconds)."""
    return [l for l in _run(s, seconds) if l.get("type") == "log"]


def prio(s, hz, tone=None, name=None):
    kw = dict(op="add", kind="pick", hz=hz, mode="NFM", **{"from": "hand"})
    if tone:
        kw["tone"] = tone
    s.command("program", **kw)
    up = dict(priority=True)
    if name:
        up["name"] = name
    s.command("program", op="update", kind="pick", hz=hz, fields=up,
              **({"at_tone": tone} if tone else {}))


def test_look_positions_see_every_pick_clear_of_the_dc_mask():
    fs = [146_760_000, 146_820_000, 147_105_000, 146_475_000, 442_600_000,
          444_850_000, 460_625_000, 460_612_500, 453_975_000, 460_462_500]
    bands = {f: dict(antenna="A") for f in fs}
    looks = plan_looks(bands)
    seen = [f for _, _, w in looks for f in w]
    assert sorted(seen) == sorted(fs)
    for c, _, w in looks:
        assert all(DC_MASK_HZ < abs(f - c) <= USABLE_HZ for f in w)
    assert len(looks) == 3                      # 2 m, 70 cm, land mobile


def test_a_priority_pick_outside_the_checked_groups_is_stopped_on_and_the_cursor_kept():
    tx = [(146_940_000, "NFM", 1.0, 0.0, 3.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"70cm"})
    prio(s, 146_940_000, name="Local repeater")
    s.command("priority", on=True)
    s.command("scan", dir=1, cont=True)
    while not s.locked and s.clock < 6:
        pos, pending = s.pos, s.pending
        s.step()
    assert s.locked and s.locked["f"] == 146_940_000 and s.locked["priority"]
    assert (s.pos, s.pending) == (pos, pending)


def test_without_priority_mode_the_pick_is_not_watched():
    tx = [(146_940_000, "NFM", 1.0, 0.0, 1.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"70cm"})
    prio(s, 146_940_000)
    s.command("scan", dir=1, cont=True)
    lock_events(s, 4)
    assert not s.locked


def _held(preempt, other):
    # Held on 147.300 (2 m, checked); the priority pick 146.940 keys up at
    # 3 s, in the same window.
    tx = [(147_300_000, "NFM", *other, 0.0, 0.05), (146_940_000, "NFM", 1.0, 0.0, 3.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    prio(s, 146_940_000)
    s.command("priority", on=True)
    s.command("preempt", mode=preempt)
    s.command("hold", mode="until_quiet")
    s.command("hang", s=5)
    s.command("scan", dir=1, cont=True)
    logs = lock_events(s, 2.5)
    assert s.locked and s.locked["f"] == 147_300_000, logs
    return s


def test_a_priority_pick_takes_over_at_the_held_channels_next_pause():
    s = _held("pause", (1.0, 0.4))
    logs = lock_events(s, 5.5)
    assert s.locked["f"] == 146_940_000 and s.locked["priority"]
    assert logs[-1]["f"] == 147_300_000 and logs[-1]["why"].startswith("priority")


def test_at_the_next_pause_waits_for_one():
    s = _held("pause", (1.0, 0.0))
    lock_events(s, 5.5)
    assert s.locked["f"] == 147_300_000
    assert s.locked["preempt"] and s.locked["preempt"][0] == 146_940_000


def test_at_once_takes_over_a_channel_still_talking():
    s = _held("now", (1.0, 0.0))
    lock_events(s, 5)
    assert s.locked["f"] == 146_940_000 and s.locked["priority"]


def test_a_priority_pick_outside_the_window_is_looked_back_at_while_holding():
    tx = [(443_000_000, "NFM", 1.0, 0.0, 0.0, 0.05), (431_000_000, "NFM", 1.0, 0.0, 3.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"70cm"})
    prio(s, 431_000_000)
    s.command("priority", on=True)
    s.command("preempt", mode="now")
    s.command("hold", mode="until_quiet")
    s.command("tune", mhz=432.0)
    s.command("scan", dir=1, cont=True)
    lock_events(s, 2.5)
    assert s.locked and s.locked["f"] == 443_000_000
    lock_events(s, 5.5)
    assert s.locked["f"] == 431_000_000 and s.locked["priority"]


def test_a_typed_frequency_is_not_taken_over():
    tx = [(147_300_000, "NFM", 1.0, 0.0, 0.0, 0.05), (146_940_000, "NFM", 1.0, 0.0, 1.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    prio(s, 146_940_000)
    s.command("priority", on=True)
    s.command("preempt", mode="now")
    s.command("tune", mhz=147.3)
    lock_events(s, 4)
    assert s.locked["f"] == 147_300_000 and s.locked["manual"]


def test_a_priority_picks_tone_still_decides():
    for mode, played in (("NFM", False), ("NFM/T100.0", True)):
        tx = [(146_940_000, mode, 1.0, 0.0, 0.5, 0.05)]
        s = Scanner(SimRadio(tx=tx), enabled={"70cm"})
        prio(s, 146_940_000, tone=100.0)
        s.command("priority", on=True)
        s.command("scan", dir=1, cont=True)
        logs = lock_events(s, 5)
        at = [l for l in logs if l["f"] == 146_940_000]
        if s.locked and s.locked["f"] == 146_940_000:
            heard = s.locked["admitted"]
        else:
            heard = any(not l["rejected"] for l in at)
        assert heard == played, (mode, at)


def test_priority_and_preempt_are_saved_and_program_mode_turns_priority_mode_off(tmp_path):
    p = str(tmp_path / "settings.json")
    s = Scanner(SimRadio(tx=[]), enabled={"2m"}, settings_path=p)
    prio(s, 146_940_000)
    s.command("priority", on=True)
    s.command("preempt", mode="now")
    s.step()
    t = Scanner(SimRadio(tx=[]), settings_path=p)
    assert t.priority_on and t.preempt == "now"
    s.command("program", op="run", on=True)
    s.step()
    assert not s.priority_on and s._priority_active()


def test_a_program_stop_is_filed_under_its_frequencys_group_in_heard():
    # A pick's channel has band "program", which Heard's tree filed under
    # Other / Outside the band list (2026-12-23).
    tx = [(146_940_000, "NFM", 3.0, 9.0, 0.5, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"70cm"})
    prio(s, 146_940_000, name="Local repeater")
    s.command("priority", on=True)
    s.command("hold", mode="until_quiet")
    s.command("hang", s=1)
    s.command("scan", dir=1, cont=True)
    logs = [l for l in lock_events(s, 7) if l["f"] == 146_940_000]
    assert logs and all(l["band"] == "2m" and l["group"] == "Local repeater" for l in logs), logs
