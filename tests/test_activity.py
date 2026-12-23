"""The activity map (activity.py): counting busy cells, finding hot spots,
keeping the map between runs."""

import numpy as np

import activity
from activity import CELL_HZ, ActivityMap

C = 450_000_000                     # a window center


def window(signals, n=8192, fs=8_000_000):
    """A flat spectrum with `signals` [(offset Hz, dB, width Hz)] on it."""
    off = (np.arange(n) - n // 2) * fs / n
    psd = np.ones(n)
    for o, db, w in signals:
        psd[np.abs(off - o) <= w / 2] = 10 ** (db / 10)
    return C + off, psd


def test_a_look_counts_every_cell_and_marks_the_busy_ones():
    m = ActivityMap()
    freqs, psd = window([(1_000_000, 30, 8_000)])
    busy = m.observe(freqs, psd, C, busy_db=10, mask_hz=150_000, usable_hz=3_500_000)
    assert len(busy) in (3, 4, 5)                        # 8 kHz over 2.5 kHz cells
    f = m.cell_hz(busy)
    assert np.all(np.abs(f - (C + 1_000_000)) <= 6_000)
    assert m.summary()["mhz_seen"] > 6.5                  # 7 MHz less the DC mask
    i = (C + 1_000_000) // CELL_HZ
    assert m.busy[i] == 1 and m.looks[i] == 1 and m.peak[i] > 29


def test_the_dc_mask_and_the_edges_are_left_out():
    m = ActivityMap()
    freqs, psd = window([(0, 30, 5_000), (3_800_000, 30, 5_000)])
    busy = m.observe(freqs, psd, C, busy_db=10, mask_hz=150_000, usable_hz=3_500_000)
    assert len(busy) == 0
    assert m.looks[C // CELL_HZ] == 0


def test_hot_spots_find_intermittent_signals_and_skip_steady_carriers():
    m = ActivityMap()
    for k in range(20):
        sig = [(2_003_000, 25, 1_000)]                  # a steady carrier: always on
        if k % 4 == 0:
            sig.append((-1_206_250, 30, 10_000))        # off any 12.5 kHz grid, 1 in 4
        freqs, psd = window(sig)
        m.observe(freqs, psd, C, busy_db=10, mask_hz=150_000, usable_hz=3_500_000)
    hs = m.hot_spots(min_busy=3, max_occupancy=0.9)
    assert len(hs) == 1
    h = hs[0]
    assert abs(h["f"] - (C - 1_206_250)) <= 1_500
    assert h["busy"] == 5 and h["looks"] == 20 and h["occupancy"] == 0.25
    assert 7_500 <= h["width"] <= 15_000


def test_the_map_is_saved_and_read_back(tmp_path):
    path = str(tmp_path / "activity_map.npz")
    m = ActivityMap(path)
    freqs, psd = window([(500_000, 20, 5_000)])
    m.observe(freqs, psd, C, busy_db=10, mask_hz=150_000, usable_hz=3_500_000, when=123.0)
    assert m.save()
    again = ActivityMap(path)
    i = (C + 500_000) // CELL_HZ
    assert again.busy[i] == 1 and again.last_busy[i] == 123.0
    assert again.summary() == m.summary()


def test_a_damaged_or_foreign_file_starts_a_fresh_map(tmp_path, monkeypatch):
    path = tmp_path / "activity_map.npz"
    path.write_bytes(b"not a map")
    assert ActivityMap(str(path)).summary()["cells_seen"] == 0
    m = ActivityMap(str(path))
    m.save()
    monkeypatch.setattr(activity, "CELL_HZ", 5_000)
    assert not ActivityMap(str(path)).load()


# -- in the scanner -----------------------------------------------------------

def test_the_sweep_fills_the_map_and_finds_an_off_grid_transmitter(monkeypatch, tmp_path):
    """A transmitter between groups (143.5 MHz, no band-plan channel within
    0.5 MHz) is invisible to the plan, but the 2 m windows see it: the map
    marks it, it becomes a found channel, and the scanner stops on it."""
    import scanner
    from scanner import Scanner, SimRadio, lock_events
    monkeypatch.setattr(scanner, "FOUND_EVERY_S", 0.0)
    tx = [(143_500_000, "NFM", 1.0, 3.0, 0.0, 0.05)]     # 1 s on, 3 s off
    s = Scanner(SimRadio(tx=tx), enabled={"2m"}, heard_path=str(tmp_path / "heard.json"))
    s.command("hold", mode="timed", s=1)
    logs = lock_events(s, 40)
    f = next(f for f in s.found if abs(f - 143_500_000) <= 1_500)   # within the 2.5 kHz cells
    assert s.found[f]["group"] == "Found by the activity map"
    mine = [h for h in logs if h["f"] == f]
    assert mine and mine[0]["group"] == "Found by the activity map"
    i = 143_500_000 // CELL_HZ
    assert s.activity.busy[i] >= 3 and s.activity.looks[i] > s.activity.busy[i]
    s.command("power", on=False)
    s.step()
    assert (tmp_path / "activity_map.npz").exists()            # kept for the next run


def test_found_channels_stay_off_when_discovery_is_off(monkeypatch):
    import scanner
    from scanner import Scanner, SimRadio, lock_events
    monkeypatch.setattr(scanner, "FOUND_EVERY_S", 0.0)
    s = Scanner(SimRadio(tx=[(143_500_000, "NFM", 1.0, 3.0, 0.0, 0.05)]), enabled={"2m"})
    s.command("discover", on=False)
    logs = lock_events(s, 30)
    assert s.found == {} and not [h for h in logs if h["f"] == 143_500_000]
    assert s.activity.busy[143_500_000 // CELL_HZ] >= 3      # still observed


def test_a_steady_carrier_is_mapped_but_not_found(monkeypatch):
    import scanner
    from scanner import Scanner, SimRadio, lock_events
    monkeypatch.setattr(scanner, "FOUND_EVERY_S", 0.0)
    s = Scanner(SimRadio(tx=[(143_500_000, "NFM", 1.0, 0.0, 0.0, 0.05)]), enabled={"2m"})
    lock_events(s, 20)
    assert s.found == {}


def test_a_wandering_hot_spot_keeps_one_frequency_and_its_skips(monkeypatch):
    """One weak noise source read as seven found channels 0.5 kHz apart on
    an RTL-SDR (2026-12-22), each starting its noise skips afresh. The hot
    spot keeps the frequency it was first found at, and is not found again
    while that frequency is passed over."""
    import scanner
    from scanner import Scanner, SimRadio
    monkeypatch.setattr(scanner, "FOUND_EVERY_S", 0.0)
    s = Scanner(SimRadio(tx=[]), enabled={"2m"})
    spot = dict(busy=5, occupancy=0.3)
    at = [143_501_000]
    monkeypatch.setattr(s.activity, "hot_spots", lambda *a: [dict(spot, f=at[0])])
    s._update_found()
    assert list(s.found) == [143_501_000]
    for f in (143_502_500, 143_499_000, 143_503_500):            # within 3 kHz
        at[0] = f
        s._update_found()
        assert list(s.found) == [143_501_000], f
    s._skip_freq(143_501_000, 60, "noise squelch")
    at[0] = 143_506_000                                          # 5 kHz off, skip active
    s._update_found()
    assert s.found == {}
    s.clock += 61                                                # the skip is over
    s._update_found()
    assert list(s.found) == [143_506_000]                        # farther than 3 kHz: its own
