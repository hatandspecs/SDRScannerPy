"""Scanner tests on the simulator; no radio needed.

    cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python -m pytest -q tests/test_scanner.py
"""

import collections
import time

import numpy as np

from bands import BANDS, BY_ID, band_channels, channel_map
from demod import AUDIO_RATE, ChannelDemod
from scanner import (DIGITAL_CC_GRACE_S, DC_MASK_HZ, LOCK_FS, LOCK_OFFSET_HZ, USABLE_HZ, Scanner, SimRadio,
                     lock_events, plan_windows)


def tone_peak_hz(audio):
    a = audio[len(audio) // 4:]
    spec = np.abs(np.fft.rfft(a * np.hanning(len(a))))
    f = np.fft.rfftfreq(len(a), 1 / AUDIO_RATE)
    return f[np.argmax(spec)], spec


def synth(mode, seconds=0.5, fs=LOCK_FS):
    t = np.arange(int(fs * seconds)) / fs
    if mode == "NFM":
        x = np.exp(2j * np.pi * LOCK_OFFSET_HZ * t + 1j * 5 * np.sin(2 * np.pi * 600 * t))
    else:
        x = (1 + 0.6 * np.sin(2 * np.pi * 600 * t)) * np.exp(2j * np.pi * LOCK_OFFSET_HZ * t)
    return (x + 0.3).astype(np.complex64)          # 0.3: a DC offset like the radio's


def test_demod_recovers_tone():
    for mode in ("NFM", "AM"):
        d = ChannelDemod(LOCK_FS, LOCK_OFFSET_HZ, mode)
        x = synth(mode)
        audio = np.concatenate([d.process(x[i:i + 12_500]) for i in range(0, len(x), 12_500)])
        f, _ = tone_peak_hz(audio)
        assert abs(f - 600) < 10, (mode, f)


def test_every_channel_covered_by_one_of_two_sweeps():
    chan = channel_map({b["id"] for b in BANDS})
    seen = set()
    for parity in (0, 1):
        for c, ant, fs in plan_windows(chan, parity):
            for f in fs:
                d = abs(f - c)
                assert DC_MASK_HZ < d <= USABLE_HZ
                assert chan[f]["antenna"] == ant
            seen.update(fs)
    assert seen == set(chan)


def test_each_frequency_belongs_to_one_group():
    from bands import OWNER
    chan = channel_map({"vhf_high", "murs", "noaa"})
    assert chan[154_570_000]["id"] == "murs"
    assert chan[162_400_000]["id"] == "noaa"
    assert chan[150_000_000]["id"] == "vhf_high"
    # No two groups keep channels closer than either group's own spacing
    # (Railroad's 15 kHz grid against VHF high's 12.5 kHz one used to leave
    # 37 such pairs). Sideband groups meeting on a 1 kHz grid are 1 kHz apart.
    step = lambda b: b["step_khz"] * 1000 if b.get("step_khz") else 5_000
    f = np.array(sorted(OWNER))
    assert not [(a, b) for a, b in zip(f[:-1], f[1:]) if OWNER[a]["id"] != OWNER[b]["id"]
                and b - a < min(5_000, step(OWNER[a]), step(OWNER[b]))]


def test_unchecked_inner_group_is_not_heard_through_outer():
    vhf = channel_map({"vhf_high"})
    assert not [f for f in vhf if 156_000_000 <= f <= 157_425_000]        # Marine
    assert not [f for f in vhf if 160_210_000 <= f <= 161_570_000]        # Railroad
    assert not [f for f in vhf if 162_390_000 <= f <= 162_560_000]        # NOAA
    assert 154_570_000 not in vhf and 151_812_500 in vhf                  # MURS channels only
    assert 27_385_000 not in channel_map({"cb"})                          # CB sideband
    assert 462_562_500 not in channel_map({"uhf"})                        # FRS
    assert 463_000_000 in channel_map({"uhf"})                            # business, kept


def test_unchecked_station_does_not_leak_into_a_checked_neighbor():
    # NOAA and a railroad channel, both always on, with only VHF high
    # checked: their spill into 162.3875 or 160.2125 must not stop the scan.
    # Strong enough to read 14 dB on 162.3875 without that measurement.
    tx = [(162_400_000, "NFM", 1.0, 0.0, 0.0, 0.3),
          (160_215_000, "NFM", 1.0, 0.0, 0.0, 0.3)]
    s = Scanner(SimRadio(tx=tx), enabled={"vhf_high"})
    assert lock_events(s, 8) == [] and s.locked is None
    s = Scanner(SimRadio(tx=tx), enabled={"vhf_high", "noaa"})
    lock_events(s, 8)
    assert s.locked and s.locked["f"] == 162_400_000


def test_adjacent_stations_of_similar_strength_are_both_heard():
    # The spill rule must not hide a real station 12.5 kHz from another.
    tx = [(150_000_000, "NFM", 1.0, 0.0, 0.0, 0.3),
          (150_012_500, "NFM", 1.0, 0.0, 0.0, 0.2)]
    s = Scanner(SimRadio(tx=tx), enabled={"vhf_high"})
    s.command("hold", mode="timed", s=2)
    assert {l["f"] for l in lock_events(s, 12)} == {150_000_000, 150_012_500}


def test_typed_frequency_takes_its_owner():
    from scanner import band_for
    assert band_for(162_400_000)["id"] == "noaa"
    assert band_for(151_820_000)["id"] == "murs"
    assert band_for(151_812_500)["id"] == "vhf_high"
    assert band_for(151_830_000)["id"] == "vhf_high"     # between MURS channels
    assert band_for(27_385_000)["id"] == "cb_ssb"


def test_locks_plays_and_releases():
    tx = [(146_940_000, "NFM", 3.0, 7.0, 1.0, 0.05)]
    audio = []
    s = Scanner(SimRadio(tx=tx), on_audio=audio.append, enabled={"2m"})
    s.command("hold", mode="until_quiet")
    logs = lock_events(s, 25)
    assert [l["f"] for l in logs] == [146_940_000, 146_940_000]
    for l in logs:
        assert l["why"] == "quiet"
        assert 2.0 < l["seconds"] <= 3.1, l      # caught within one sweep of keying up
    f, _ = tone_peak_hz(np.concatenate(audio))
    assert abs(f - 600) < 10


def test_default_lockouts_and_neighbors():
    # A steady carrier on the locked-out 144.000 MHz must not stop the scan,
    # nor light up 144.005 beside it.
    tx = [(144_000_000, "CW", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    assert lock_events(s, 10) == []
    assert s.locked is None


def test_steady_carrier_is_released_and_modulation_is_not():
    # A bare carrier off the harmonic list (first live run: 120.000 MHz held
    # the scanner) goes after DEAD_S of silence and is skipped; a station
    # that never stops but carries audio stays.
    tx = [(146_700_000, "CW", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("hold", mode="until_quiet")
    logs = lock_events(s, 15)
    assert len(logs) == 1 and logs[0]["why"] == "steady carrier, no audio", logs
    assert 10.0 <= logs[0]["seconds"] <= 11.0
    assert lock_events(s, 40) == [] and s.locked is None     # skipped, not relocked
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("hold", mode="until_quiet")
    assert lock_events(s, 30) == [] and s.locked["f"] == 146_940_000


def test_skip_and_lockout():
    tx = [(127_000_000, "AM", 1.0, 0.0, 0.0, 0.03)]       # ATIS: never stops
    s = Scanner(SimRadio(tx=tx), enabled={"air"})
    s.command("hold", mode="until_quiet")
    lock_events(s, 2)
    assert s.locked and s.locked["f"] == 127_000_000
    s.command("skip")
    logs = lock_events(s, 10)
    assert logs[0]["why"] == "skipped" and s.locked is None
    lock_events(s, 75)                                     # skip expires after 60 s
    assert s.locked and s.locked["f"] == 127_000_000
    s.command("lockout")
    lock_events(s, 90)
    assert s.locked is None
    assert any(abs(lo["mhz"] - 127.0) < 1e-6 for lo in s.lockouts)


def test_unchecked_band_is_not_scanned():
    tx = [(462_562_500, "NFM", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    assert lock_events(s, 5) == [] and s.locked is None
    s.command("bands", ids=["2m", "frs_gmrs"])
    lock_events(s, s.clock + 5)                  # lock_events runs to an absolute time
    assert s.locked and s.locked["band"]["id"] == "frs_gmrs"


def test_every_band_has_channels_and_text():
    for b in BANDS:
        assert band_channels(b), b["id"]
        assert b["group"] and b["who"] and b["mode"] in ("NFM", "AM", "WFM", "LSB", "USB")
        assert BY_ID[b["id"]] is b



def test_hold_modes():
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05)]            # never stops
    # Play for s seconds, then move on, and leave it alone for a while.
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("hold", mode="timed", s=4)
    logs = lock_events(s, 6)
    assert len(logs) == 1 and logs[0]["why"] == "time up" and 3.9 <= logs[0]["seconds"] <= 4.1
    assert s.locked is None
    # Stay until the signal stops or s seconds pass: the time limit wins here.
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("hold", mode="until_quiet_or_timed", s=3)
    assert lock_events(s, 5)[0]["why"] == "time up"
    # Stay parked: through a silence, until Skip.
    tx = [(146_940_000, "NFM", 2.0, 6.0, 0.5, 0.05)]            # 2 s on, 6 s off
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("hold", mode="park")
    assert lock_events(s, 12) == [] and s.locked["f"] == 146_940_000
    s.command("skip")
    assert lock_events(s, 13)[0]["why"] == "skipped"
    # Stay until the signal stops: released after the hang time.
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    assert s.hold == "timed"                                   # the default
    s.command("hold", mode="until_quiet")
    assert lock_events(s, 6)[0]["why"] == "quiet"


def test_skip_list_button_resumes_scanning():
    tx = [(146_700_000, "CW", 1.0, 0.0, 0.0, 0.05),
          (146_940_000, "NFM", 2.0, 3.0, 4.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("hold", mode="park")                 # would otherwise stay forever
    lock_events(s, 2)
    assert s.locked["f"] == 146_700_000
    s.command("lockout")                           # "Add to skip list"
    logs = lock_events(s, 8)
    assert logs[0]["why"] == "locked out"
    assert any(abs(lo["mhz"] - 146.7) < 1e-6 for lo in s.lockouts)
    assert s.locked and s.locked["f"] == 146_940_000   # scanning resumed and found the next


def test_typed_skip_list_entries():
    s = Scanner(SimRadio(tx=[]), enabled={"2m"})
    n = len(s.lockouts)
    s.command("lockout_add", mhz=146.52)
    s.command("lockout_add", mhz=146.52)           # duplicate ignored
    s.command("lockout_add", mhz=5000)             # out of range ignored
    lock_events(s, 0.5)
    assert len(s.lockouts) == n + 1 and s.is_locked_out(146_520_000)
    s.command("unlockout", mhz=146.52)
    lock_events(s, 1.0)
    assert not s.is_locked_out(146_520_000)


def test_broadcast_fm_locks_and_plays():
    audio = []
    s = Scanner(SimRadio(tx=[(99_100_000, "WFM", 1.0, 0.0, 0.0, 0.05)]),
                on_audio=audio.append, enabled={"bcast_fm"})
    s.command("hold", mode="timed", s=3)
    logs = lock_events(s, 5)
    assert logs and logs[0]["f"] == 99_100_000 and logs[0]["group"] == "FM broadcast"
    f, _ = tone_peak_hz(np.concatenate(audio))
    assert abs(f - 1000) < 10


def test_seek_up_and_down_stop_on_the_next_signal():
    # Three stations always on; < and > step between them and stay.
    tx = [(145_100_000, "NFM", 1.0, 0.0, 0.0, 0.05),
          (146_000_000, "NFM", 1.0, 0.0, 0.0, 0.01),     # weakest, but in the middle
          (147_300_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("tune", mhz=144.5)                         # start below all three
    s.command("scan", dir=1, cont=False)
    lock_events(s, 2)
    assert s.locked["f"] == 145_100_000 and s.locked["park"]
    s.command("scan", dir=1, cont=False)
    lock_events(s, 4)
    assert s.locked["f"] == 146_000_000                  # next up, not the strongest
    lock_events(s, 20)
    assert s.locked["f"] == 146_000_000                  # stays: seek parks
    s.command("scan", dir=-1, cont=False)
    lock_events(s, 22)
    assert s.locked["f"] == 145_100_000
    s.command("scan", dir=-1, cont=False)                # wraps to the top
    lock_events(s, 25)
    assert s.locked["f"] == 147_300_000


def test_seek_stays_on_a_signal_the_checks_would_pass_over():
    # < and > stop on the next signal and stay: the checks leave the stop
    # alone, as they do a typed frequency. A continuous scan still drops it.
    tx = [(146_520_000, "NOISE", 1.0, 0.0, 0.0, 0.05),
          (147_300_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("check", name="noise", action="pass")
    s.command("tune", mhz=146.0)
    s.command("scan", dir=1, cont=False)
    lock_events(s, 2)
    assert s.locked["f"] == 146_520_000 and s.locked["seek"]
    lock_events(s, 12)
    assert s.locked and s.locked["f"] == 146_520_000      # still there
    s.command("scan", dir=1, cont=False)                  # the next one up
    lock_events(s, 15)
    assert s.locked["f"] == 147_300_000

    s = Scanner(SimRadio(tx=tx[:1]), enabled={"2m"})
    s.command("check", name="noise", action="pass")
    s.command("scan", dir=1, cont=True)
    logs = lock_events(s, 4)
    assert logs and logs[0]["why"] == "no FM quieting (noise or digital)"


def test_hold_keeps_a_stop_the_checks_would_pass_over():
    # Hold pressed before the noise verdict: the stop stays, as a seek's
    # does. A check releasing it would leave the scan paused on nothing.
    tx = [(146_520_000, "NOISE", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("check", name="noise", action="pass")
    s.command("scan", dir=1, cont=True)
    s.command("power", on=True)
    for _ in range(400):
        s.step()
        if s.locked:
            break
    assert s.locked and s.locked["f"] == 146_520_000 and not s.locked["admitted"]
    s.command("pause", on=True)
    t = s.clock
    while s.clock < t + 3.0:
        s.step()
    assert s.locked and s.locked["f"] == 146_520_000 and s.locked["admitted"]
    s.command("pause", on=False)                          # Hold off: scanning again
    s.step()
    assert s.locked is None and not s.paused


def test_continuous_scan_moves_on_in_its_direction():
    # Two stations taking turns; >> visits them in order going up.
    tx = [(145_100_000, "NFM", 2.0, 4.0, 0.0, 0.05),     # gaps longer than the hang
          (147_300_000, "NFM", 2.0, 4.0, 3.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("hold", mode="until_quiet")
    s.command("scan", dir=1, cont=True)
    logs = lock_events(s, 20)
    seq = [l["f"] for l in logs]
    assert seq[:4] == [145_100_000, 147_300_000, 145_100_000, 147_300_000], seq


def test_strongest_first_stops_on_the_strongest_then_the_weaker_ones():
    # Three stations key up together. Next in order takes them up the band;
    # Strongest first takes the strongest, then comes back for the weaker
    # two, which the cursor did not move past.
    tx = [(145_100_000, "NFM", 8.0, 40.0, 0.5, 0.02),
          (146_000_000, "NFM", 16.0, 40.0, 0.5, 0.01),
          (147_300_000, "NFM", 2.0, 40.0, 0.5, 0.05)]
    for order, want in (("next", [145_100_000, 146_000_000]),
                        ("strongest", [147_300_000, 145_100_000, 146_000_000])):
        s = Scanner(SimRadio(tx=tx), enabled={"2m"})
        s.command("stop_order", mode=order)
        s.command("hold", mode="until_quiet")
        s.command("scan", dir=1, cont=True)
        seq = [l["f"] for l in lock_events(s, 22)]
        assert seq[:len(want)] == want, (order, seq)


def test_strongest_first_does_not_starve_a_weaker_station():
    # Both always on, timed holds: the weaker one still gets its turn.
    tx = [(145_100_000, "NFM", 1.0, 0.0, 0.0, 0.02),
          (147_300_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("stop_order", mode="strongest")
    s.command("hold", mode="timed", s=2)
    s.command("scan", dir=1, cont=True)
    seq = [l["f"] for l in lock_events(s, 12)]
    assert seq[:2] == [147_300_000, 145_100_000], seq


def test_strongest_first_moves_on_from_a_window_that_stays_busy():
    # 145.500 keys up after the first look at its window has stopped on
    # 145.100. Strongest first visits only what that first look found, so
    # the scan goes on to 70 cm; 145.500 waits for the next sweep. Taking
    # every new hit instead held a busy window for good (2026-12-23).
    tx = [(145_100_000, "NFM", 1.0, 0.0, 0.0, 0.05),
          (145_500_000, "NFM", 1.0, 0.0, 3.0, 0.05),
          (443_000_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m", "70cm"})
    s.command("stop_order", mode="strongest")
    s.command("hold", mode="timed", s=4)
    s.command("scan", dir=1, cont=True)
    seq = [l["f"] for l in lock_events(s, 12)]
    assert seq[:2] == [145_100_000, 443_000_000], seq


def test_a_seek_stops_on_the_next_signal_whatever_the_stop_order():
    tx = [(145_100_000, "NFM", 1.0, 0.0, 0.0, 0.01),
          (147_300_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("stop_order", mode="strongest")
    s.command("tune", mhz=144.5)
    s.command("scan", dir=1, cont=False)
    lock_events(s, 2)
    assert s.locked["f"] == 145_100_000 and s.locked["park"]


def test_the_stop_order_is_saved_and_a_bad_one_ignored(tmp_path):
    p = str(tmp_path / "settings.json")
    s = Scanner(SimRadio(tx=[]), enabled={"2m"}, settings_path=p)
    assert s.stop_order == "next"
    s.command("stop_order", mode="loudest")
    s.step()
    assert s.stop_order == "next"
    s.command("stop_order", mode="strongest")
    s.step()
    assert Scanner(SimRadio(tx=[]), settings_path=p).stop_order == "strongest"


def test_a_hold_watches_the_rest_of_the_window():
    # Held on 146.940 by hand. 147.300 is in the same window and is listed,
    # with the stronger of two first; 443.000 is outside it and is not.
    from activity import CELL_HZ, LO_HZ
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05),
          (147_300_000, "NFM", 1.0, 0.0, 0.0, 0.02),
          (145_300_000, "NFM", 1.0, 0.0, 0.0, 0.04),
          (443_000_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    got = []
    s = Scanner(SimRadio(tx=tx), enabled={"2m", "70cm"}, on_status=got.append)
    s.command("tune", mhz=146.94)
    s.step()
    assert s.locked and s.locked["f"] == 146_940_000
    cell = lambda f: (f - LO_HZ) // CELL_HZ
    looks_held, looks_other = s.activity.looks[cell(146_940_000)], s.activity.looks[cell(147_300_000)]
    lock_events(s, 3)
    assert s.locked and s.locked["f"] == 146_940_000
    watch = next(m["watch"] for m in reversed(got) if m.get("mode") == "locked")
    assert [w["f"] for w in watch] == [145_300_000, 147_300_000], watch
    assert watch[0]["group"] == s.chan[145_300_000]["group"]
    # The map keeps filling during the hold, except at the held channel.
    assert s.activity.looks[cell(147_300_000)] >= looks_other + 4
    assert s.activity.looks[cell(146_940_000)] == looks_held


def test_a_hold_watches_found_nothing_when_the_window_is_quiet():
    s = Scanner(SimRadio(tx=[(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05)]), enabled={"2m"})
    s.command("tune", mhz=146.94)
    lock_events(s, 2)
    assert s.locked and s.locked.get("watch") == []


def test_wide_spans_finds_a_wide_signal_and_not_busy_channels():
    from scanner import wide_spans
    fs, n = 8_000_000, 8192
    freqs = np.linspace(-fs / 2, fs / 2, n, endpoint=False) + 500e6
    rng = np.random.default_rng(3)
    psd = rng.exponential(1.0, n) / 8 + 1.0                 # a flat noise floor
    tv = (freqs > 497e6) & (freqs < 499.5e6)                # 2.5 MHz of one wide signal
    psd[tv] *= 30
    for f in np.arange(501e6, 503e6, 25e3):                 # every other channel keyed, 80 at once
        psd[np.abs(freqs - f) < 4e3] *= 300
    whole, parts = wide_spans(freqs, psd, 500e6, 150_000, 3_500_000)
    assert len(whole) == 1 and abs(whole[0][0] - 497e6) < 60e3 and abs(whole[0][1] - 499.5e6) < 60e3
    assert parts == []


def test_wide_signal_check_passes_over_a_tv_channel_and_keeps_a_real_signal():
    # A digital TV channel across 500 to 506 MHz: every 12.5 kHz channel in
    # it reads above the squelch. Off, the scan crawls through them; on, it
    # passes over them and stops on the real station beside them.
    tx = [(503_000_000, "WIDE", 1.0, 0.0, 0.0, 0.01),
          (509_500_000, "NFM", 2.0, 4.0, 3.0, 0.05)]
    for on, inside in ((False, True), (True, False)):
        s = Scanner(SimRadio(tx=tx), enabled={"t_band"})
        s.command("check", name="wide", on=on)
        s.command("hold", mode="timed", s=2)
        s.command("scan", dir=1, cont=True)
        fs = [l["f"] for l in lock_events(s, 8)]
        assert any(500e6 <= f <= 506e6 for f in fs) == inside, (on, fs)
        if on:
            assert 509_500_000 in fs, fs
            lo, hi, _ = s.wide[0]
            assert lo < 500.1e6 and hi > 505.9e6, s.wide


def test_a_skip_list_range_skips_every_channel_in_it():
    tx = [(145_200_000, "NFM", 1.0, 0.0, 0.0, 0.05),       # inside the range
          (147_300_000, "NFM", 1.0, 0.0, 0.0, 0.05)]       # outside it
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("lockout_add", mhz=145.0, to_mhz=145.5)
    s.command("hold", mode="timed", s=2)
    s.command("scan", dir=1, cont=True)
    fs = {l["f"] for l in lock_events(s, 8)}
    assert 147_300_000 in fs and 145_200_000 not in fs, fs
    assert s.is_locked_out(145_000_000) and s.is_locked_out(145_500_000)
    assert not s.is_locked_out(145_520_000)
    r = [lo for lo in s.lockouts if lo.get("to_mhz")]
    assert len(r) == 1 and r[0]["mhz"] == 145.0 and r[0]["to_mhz"] == 145.5 and r[0]["by"] == "you"


def test_range_entries_are_noted_removed_and_imported_apart_from_a_frequency():
    s = Scanner(SimRadio(tx=[]), enabled={"2m"})
    s.command("lockout_add", mhz=145.0, to_mhz=145.5)
    s.command("lockout_add", mhz=145.0)                   # inside the range: already covered
    s.command("lockout_add", mhz=147.0)
    s.command("lockout_add", mhz=150.0, to_mhz=149.0)      # either order
    s.command("lockout_add", mhz=145.0, to_mhz=145.0)      # not a range: dropped, reported
    s.step()
    added = sorted((lo["mhz"], lo.get("to_mhz")) for lo in s.lockouts if lo.get("by") == "you")
    assert added == [(145.0, 145.5), (147.0, None), (149.0, 150.0)], added
    s.command("lockout_note", mhz=145.0, to_mhz=145.5, note="TV channel")
    s.command("unlockout", mhz=147.0)
    s.step()
    you = {(lo["mhz"], lo.get("to_mhz")): lo for lo in s.lockouts if lo.get("by") == "you"}
    assert set(you) == {(145.0, 145.5), (149.0, 150.0)} and you[(145.0, 145.5)]["note"] == "TV channel"
    s.command("lockout_import", entries=[dict(mhz=488.0, to_mhz=494.0, why="TV 17"),
                                         dict(mhz=500.0, to_mhz=2000.0)])  # beyond the tuner
    s.step()
    got = [lo for lo in s.lockouts if lo.get("by") == "import"]
    assert [(lo["mhz"], lo["to_mhz"]) for lo in got] == [(488.0, 494.0)]


def test_tune_finds_group_and_mode():
    s = Scanner(SimRadio(tx=[(99_100_000, "WFM", 1.0, 0.0, 0.0, 0.05)]), enabled={"2m"})
    s.command("tune", mhz=99.1)                          # band not checked: still tunes
    lock_events(s, 1)
    L = s.locked
    assert L["band"]["id"] == "bcast_fm" and L["band"]["mode"] == "WFM" and L["manual"]
    s.command("tune", mhz=121.9)
    lock_events(s, 2)
    assert s.locked["band"]["mode"] == "AM" and s.locked["f"] == 121_900_000
    s.command("tune", mhz=162.55)
    lock_events(s, 3)
    assert s.locked["band"]["id"] == "noaa"              # the owner of the channel
    lock_events(s, 30)
    assert s.locked["f"] == 162_550_000                  # direct tuning stays put
    s.command("tune", mhz=200.0)
    lock_events(s, 31)
    assert s.locked["band"]["group"] == "Outside the band list"


def test_power_and_hold():
    tx = [(146_940_000, "NFM", 2.0, 6.0, 0.5, 0.05)]            # 2 s on, 6 s off
    s = Scanner(SimRadio(tx=tx), enabled={"2m"}, powered=False)
    lock_events(s, 0)
    for _ in range(5):
        s.step()
    assert s.clock == 0 and s.locked is None                    # off: nothing read
    s.command("power", on=True)
    lock_events(s, 1.5)
    assert s.locked and s.locked["f"] == 146_940_000
    s.command("pause", on=True)                                  # Hold
    assert lock_events(s, 12) == [] and s.locked                 # held through the silence
    s.command("pause", on=False)                                 # un-hold: scanning again
    logs = lock_events(s, 13)
    assert logs and logs[0]["why"] == "scan"


class FakeDev:
    """Just enough of a SoapySDR device to drive SoapyRadio's reader thread:
    it streams a counter whose value says which frequency it was read at."""

    def __init__(self, fs=8_000_000):
        self.fs, self.freq, self.on, self.t = fs, 0.0, False, time.monotonic()

    def activateStream(self, st): self.on, self.t = True, time.monotonic()
    def deactivateStream(self, st): self.on = False
    def setFrequency(self, rx, ch, hz): self.freq = hz
    def setAntenna(self, *a): pass
    def setSampleRate(self, rx, ch, fs): self.fs = fs
    def setBandwidth(self, *a): pass

    def readStream(self, st, bufs, n, timeoutUs=0):
        class R: pass
        r = R()
        self.t += n / self.fs                         # real-time pacing, against the
        time.sleep(max(0.0, self.t - time.monotonic()))   # clock so short reads keep up
        bufs[0][:n] = self.freq / 1e6                 # every sample carries its frequency
        r.ret = n
        return r


def fake_radio():
    import collections, threading
    from scanner import SoapyRadio
    r = SoapyRadio.__new__(SoapyRadio)
    r.dev, r.stream, r.RX, r.fs, r.antenna, r.freq = FakeDev(), None, 0, 8_000_000, "x", None
    r.active, r.cv, r.q, r.qn, r.gen, r.err = False, threading.Condition(), collections.deque(), 0, 0, None
    r.sw_drops, r.last_read, r._run, r._thr = 0, 0.0, False, None
    r.tune_ms, r.first_ms, r._t_tuned = collections.deque(), collections.deque(), None
    return r


def test_reader_thread_keeps_up_and_drops_samples_from_before_a_retune():
    r = fake_radio()
    try:
        r.tune(100e6)
        x = r.read(400_000)
        assert np.all(x.real == 100)
        r.tune(200e6)
        x = r.read(400_000)                           # nothing from 100 MHz survives
        assert np.all(x.real == 200)
        # The DSP stalls for 0.3 s (shorter than the half-second queue):
        # nothing is dropped, and the samples are all still there.
        time.sleep(0.3)
        assert r.qn >= 0.25 * 8_000_000 and r.sw_drops == 0
        r.read(int(0.3 * 8_000_000))
        # A stall longer than the queue drops the oldest samples, and says so.
        time.sleep(0.8)
        r.read(1000)
        assert r.sw_drops > 0
        assert r.qn <= 0.5 * 8_000_000
    finally:
        r._pause()


def test_group_squelch_overrides_the_master():
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.002)]           # always on, about 35 dB
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("band_squelch", id="2m", db=50)                   # 2 m alone: nothing passes
    assert lock_events(s, 2) == [] and s.locked is None
    s.command("squelch", db=4)                                  # master moves; 2 m keeps its own
    lock_events(s, 3)
    assert s.locked is None
    s.command("band_squelch", id="2m", db=None)                 # back to the master
    lock_events(s, 4)
    assert s.locked and s.locked["f"] == 146_940_000


def test_tune_with_hold_resumes_the_scan_when_hold_comes_off():
    # Heard's double-click: tune there with Hold on. Taking Hold off scans
    # again, where a frequency tuned by hand without it stays parked.
    tx = [(146_940_000, "NFM", 2.0, 6.0, 0.5, 0.05), (146_520_000, "NFM", 30.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("tune", mhz=146.52, hold=True)
    s.step()                                                            # commands apply on a step
    assert s.paused and s.locked["f"] == 146_520_000 and s.locked["manual"]
    assert lock_events(s, 10) == [] and s.locked["f"] == 146_520_000   # held
    s.command("pause", on=False)
    s.step()
    assert s.locked is None or s.locked["f"] != 146_520_000             # released
    assert not s.paused
    logs = lock_events(s, 20)                                            # 146.94 keys at 16 s
    assert any(e["f"] == 146_940_000 for e in logs) or (s.locked and s.locked["f"] == 146_940_000)

    s2 = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s2.command("tune", mhz=146.52)                                       # no hold
    s2.command("pause", on=True)
    s2.command("pause", on=False)
    s2.step()
    assert s2.locked and s2.locked["f"] == 146_520_000                  # still parked


def test_hold_setting_applies_to_the_signal_playing_now():
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("tune", mhz=146.94)                               # by hand: held
    lock_events(s, 5)
    assert s.locked and s.locked["manual"]
    s.command("hold", mode="timed", s=2)                        # held 5 s already: goes now
    logs = lock_events(s, 5.5)
    assert logs and logs[0]["why"] == "time up"


def test_cb_sideband_plays_in_lsb():
    # A 1 kHz tone on LSB at channel 38: the scanner finds it on the
    # sideband, labels it CB sideband, and the audio is the 1 kHz tone.
    audio = []
    s = Scanner(SimRadio(tx=[(27_385_000, "LSB", 1.0, 0.0, 0.0, 0.02)]),
                on_audio=audio.append, enabled={"cb", "cb_ssb"})
    s.command("hold", mode="timed", s=2)
    logs = lock_events(s, 4)
    assert logs and logs[0]["f"] == 27_385_000 and logs[0]["group"] == "CB sideband"
    assert logs[0]["demod"] == "LSB"
    f, _ = tone_peak_hz(np.concatenate(audio))
    assert abs(f - 1000) < 10
    # The same channel with only CB checked is AM.
    from bands import channel_map
    assert 27_385_000 not in channel_map({"cb"})          # no AM on 36-40
    assert channel_map({"cb", "cb_ssb"})[27_385_000]["mode"] == "LSB"


# -- noise squelch, P25 detection, skip-list toggle ---------------------------

def test_noise_is_released_before_it_is_heard():
    tx = [(146_520_000, "NOISE", 1.0, 0.0, 0.0, 0.05)]
    audio = []
    s = Scanner(SimRadio(tx=tx), on_audio=audio.append, enabled={"2m"})
    logs = lock_events(s, 6)
    assert logs and all(l["why"] == "no FM quieting (noise or digital)" for l in logs)
    assert len(logs) == 1                                 # then skipped for a minute
    assert not any(np.any(a) for a in audio)              # not one block of static played
    # With the noise squelch off, it plays like any signal.
    audio = []
    s = Scanner(SimRadio(tx=tx), on_audio=audio.append, enabled={"2m"})
    s.command("noise_squelch", on=False)
    lock_events(s, 4)
    assert s.locked and s.locked["f"] == 146_520_000 and any(np.any(a) for a in audio)


def test_p25_is_released_and_skipped():
    tx = [(154_000_000, "P25", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"vhf_high"})
    logs = lock_events(s, 8)
    assert [l["why"] for l in logs] == ["P25 digital"]
    assert s.is_locked_out(154_000_000)                   # skipped, for 10 minutes
    s = Scanner(SimRadio(tx=tx), enabled={"vhf_high"})
    s.command("p25_skip", on=False)
    lock_events(s, 4)
    assert s.locked and s.locked["f"] == 154_000_000


def test_voice_waits_half_a_second_then_plays_in_full():
    # A real signal is checked first: its audio arrives late, none of it lost.
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    audio = []
    s = Scanner(SimRadio(tx=tx), on_audio=audio.append, enabled={"2m"})
    lock_events(s, 3)
    assert s.locked and s.locked["admitted"]
    f, _ = tone_peak_hz(np.concatenate(audio))
    assert abs(f - 600) < 10


def test_typed_frequency_is_never_checked():
    tx = [(146_520_000, "NOISE", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("pause", on=True)
    s.command("tune", mhz=146.52)
    lock_events(s, 3)
    assert s.locked and s.locked["f"] == 146_520_000 and s.locked["q"] is None


def test_skip_list_can_be_ignored():
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("lockout_add", mhz=146.94)
    assert lock_events(s, 4) == [] and s.locked is None
    s.command("use_skips", on=False)
    lock_events(s, s.clock + 3)                           # lock_events runs to an absolute time
    assert s.locked and s.locked["f"] == 146_940_000
    s.command("use_skips", on=True)
    s.step()
    assert s.is_locked_out(146_940_000)


def test_add_to_skip_list_with_the_list_off_still_leaves_the_frequency():
    # With the list off its entry is unused, so the button passes over the
    # frequency for the slider's time; the scan used to come straight back.
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("use_skips", on=False)
    lock_events(s, 3)
    assert s.locked and s.locked["f"] == 146_940_000
    s.command("lockout")
    lock_events(s, s.clock + 3)
    assert s.locked is None
    assert any(abs(lo["mhz"] - 146.94) < 1e-6 for lo in s.lockouts)
    assert abs(s.skips[146_940_000] - s.clock - s.skip_min * 60) < 4  # the slider's time, less the 3 s run


# -- Heard list and skip-list notes, export and import ------------------------

def test_heard_is_kept_saved_noted_and_marks_checked_out_stops(tmp_path):
    path = tmp_path / "heard.json"
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05),
          (146_520_000, "NOISE", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"}, heard_path=str(path))
    s.command("hold", mode="timed", s=1)
    lock_events(s, 8)
    assert s.heard and all(h["id"] and h["utc"].endswith("Z") for h in s.heard)
    assert {h["rejected"] for h in s.heard if h["f"] == 146_520_000} == {True}
    assert {h["rejected"] for h in s.heard if h["f"] == 146_940_000} == {False}
    hid = s.heard[0]["id"]
    s.command("heard_note", id=hid, note="net control")
    s.step()
    again = Scanner(SimRadio(tx=[]), enabled={"2m"}, heard_path=str(path))
    assert next(h for h in again.heard if h["id"] == hid)["note"] == "net control"


def test_heard_import_merges_and_skips_bad_entries():
    s = Scanner(SimRadio(tx=[]), enabled={"2m"})
    n = s._import_heard([{"id": "a", "f": 146_940_000, "utc": "2026-12-18T10:00:00Z", "note": "x"},
                         {"id": "b", "f": 162_400_000, "utc": "2026-12-19T10:00:00Z"},
                         {"f": "not a number"}, "junk"])
    assert n == 2 and [h["id"] for h in s.heard] == ["b", "a"]          # newest first
    s._import_heard([{"id": "a", "f": 146_940_000, "utc": "2026-12-18T10:00:00Z"}])
    assert next(h for h in s.heard if h["id"] == "a")["note"] == "x"  # a note made here stays


def test_heard_import_keeps_what_the_checks_and_decoder_found():
    # An exported Heard comes back whole: voice, sound, spread, dsd-neo's
    # report. Import used to keep only the basics, so channels showed no voice.
    s = Scanner(SimRadio(tx=[]), enabled={"2m"})
    e = {"id": "a", "f": 146_850_000, "utc": "2026-12-23T10:00:00Z", "tone": 146.2,
         "voice": 0.9, "sound": "Speech", "spread": 6.5, "classes": [["Speech", 0.9]],
         "digital": {"protocols": ["P25p1"], "voice": True}, "voice_type": "analog",
         "rms_db": True, "evil": {"x": 1}, "top": "x" * 500}
    assert s._import_heard([e]) == 1
    h = s.heard[0]
    assert (h["voice"], h["sound"], h["spread"], h["voice_type"]) == (0.9, "Speech", 6.5, "analog")
    assert h["classes"] == [["Speech", 0.9]] and h["digital"]["voice"] is True
    assert "rms_db" not in h and "evil" not in h and len(h["top"]) == 80


def test_skip_list_notes_and_import(tmp_path):
    path = tmp_path / "skip.json"
    s = Scanner(SimRadio(tx=[]), enabled={"2m"}, lockout_path=str(path))
    n = s._import_lockouts([{"mhz": 146.52, "why": "simplex", "note": "calling"},
                            {"mhz": 144.39, "note": "APRS digi"},       # already listed
                            {"mhz": 5000}, {"mhz": "x"}])
    assert n == 2
    s.command("lockout_note", mhz=146.52, note="national calling")
    s.step()
    again = Scanner(SimRadio(tx=[]), enabled={"2m"}, lockout_path=str(path))
    by = {lo["mhz"]: lo for lo in again.lockouts}
    assert by[146.52]["note"] == "national calling" and by[144.39]["note"] == "APRS digi"
    assert sum(1 for lo in again.lockouts if lo["mhz"] == 144.39) == 1


# -- HF groups, filter edges, trees -------------------------------------------

def test_hf_groups_take_the_right_frequencies_and_modes():
    from bands import category
    from scanner import band_for
    for hz, gid, mode in [(7_258_000, "40m_ph", "LSB"), (7_290_000, "40m_am", "AM"),
                          (3_916_000, "80m_ph", "LSB"), (3_885_000, "75m_am", "AM"),
                          (14_230_000, "20m_ph", "USB"), (14_074_000, "20m_cw", "USB"),
                          (10_136_000, "30m_cw", "USB"), (5_357_000, "60m", "USB"),
                          (29_100_000, "10m_am", "AM"), (29_600_000, "10m_fm", "NFM"),
                          (144_200_000, "2m_ssb", "USB"), (432_100_000, "70cm_ssb", "USB")]:
        b = band_for(hz)
        assert (b["id"], b["mode"]) == (gid, mode), hz
    # The AM windows overlay the phone groups: phone keeps them in sideband.
    assert channel_map({"40m_ph"})[7_290_000]["mode"] == "LSB"
    assert channel_map({"40m_am"})[7_290_000]["mode"] == "AM"
    assert 7_280_000 not in channel_map({"40m_am"})
    assert {category(BY_ID[i]) for i in ("cb", "cb_ssb", "10m_fm")} == {"hf"}
    assert {category(BY_ID[i]) for i in ("bcast_am", "bcast_fm")} == {"broadcast"}
    assert category(BY_ID["6m"]) == "vhf" and category(BY_ID["mil_air"]) == "uhf"
    assert [b["lo"] for b in BANDS] == sorted(b["lo"] for b in BANDS)


def test_tuner_positions_stay_inside_the_hf_filters():
    # The RSPduo picks a front-end filter by the tuned center; a position
    # must not reach across 2, 12 or 30 MHz to channels on the other side.
    from scanner import FILTER_EDGES_HZ
    side = lambda hz: int(np.searchsorted(FILTER_EDGES_HZ, hz, side="right"))
    chan = channel_map({b["id"] for b in BANDS})
    for parity in (0, 1):
        w = plan_windows(chan, parity)
        assert len(w) < 200                          # and the planner ends
        for c, ant, fs in w:
            assert {side(f) for f in fs} == {side(c)}, (c, parity)


def test_two_sideband_stations_4_khz_apart_are_both_heard():
    # Sideband stations sit a few kHz apart; the 10 kHz peak rule for FM
    # channels would hide the weaker one.
    tx = [(7_200_000, "LSB", 1.0, 0.0, 0.0, 0.02),
          (7_204_000, "LSB", 1.0, 0.0, 0.0, 0.01)]
    s = Scanner(SimRadio(tx=tx), enabled={"40m_ph"})
    s.command("hold", mode="timed", s=2)
    found = {l["f"] for l in lock_events(s, 12)}
    # The sweep's 977 Hz bins place a sideband station to about 1 kHz.
    for f in (7_200_000, 7_204_000):
        assert any(abs(g - f) <= 1_000 for g in found), (f, found)


def test_skip_list_and_heard_entries_carry_their_group():
    s = Scanner(SimRadio(tx=[]), enabled={"2m"})
    assert next(lo for lo in s.lockouts if lo["mhz"] == 144.0)["band"] == "2m_cw"
    s._apply("lockout_add", {"mhz": 7.29})
    assert next(lo for lo in s.lockouts if lo["mhz"] == 7.29)["band"] == "40m_am"
    s._import_heard([dict(f=146_850_000, utc="2026-12-20T01:00:00Z", id="a"),
                     dict(f=2_000_000_000, utc="2026-12-20T01:01:00Z", id="b")])
    assert {h["id"]: h["band"] for h in s.heard} == {"a": "2m", "b": None}


def test_am_window_overlays_the_phone_band():
    # An AM station on 7.295 and a sideband one on 7.287, inside the AM
    # window. Phone alone hears both in sideband; AM alone only the AM
    # station; both checked, each in its own mode.
    am = (7_295_000, "AM", 1.0, 0.0, 0.0, 0.02)
    ssb = (7_287_000, "LSB", 1.0, 0.0, 0.0, 0.02)

    def stops(enabled, tx):
        s = Scanner(SimRadio(tx=tx), enabled=enabled)
        s.command("hold", mode="timed", s=1)
        return {(l["f"], l["demod"]) for l in lock_events(s, 10)}

    got = stops({"40m_am"}, [am, ssb])
    assert got == {(7_295_000, "AM")}, got
    got = stops({"40m_ph", "40m_am"}, [am, ssb])
    assert (7_295_000, "AM") in got, got
    assert any(m == "LSB" and abs(f - 7_287_000) <= 1_000 for f, m in got), got
    assert not [f for f, m in got if m == "LSB" and 7_294_000 <= f <= 7_301_000], got
    got = stops({"40m_ph"}, [ssb])
    assert got and all(m == "LSB" for f, m in got), got


def test_an_alternative_band_plan_loads_from_scanner_bands(tmp_path):
    # Another country's plan, in a file of its own: the scanner uses it.
    import json, os, subprocess, sys
    plan = {"antennas": {"main": "Tuner 2 50 ohm"}, "default_antenna": "main",
            "categories": [{"id": "vhf", "name": "VHF", "below_mhz": 1000}],
            "groups": [{"id": "pmr", "group": "PMR446", "lo": 446.00625, "hi": 446.19375,
                        "mode": "NFM", "channels": [446.00625, 446.01875, 446.03125],
                        "default": True},
                       {"id": "2m", "group": "2 m", "lo": 144.0, "hi": 146.0, "mode": "NFM",
                        "step_khz": 12.5}]}
    p = tmp_path / "plan.json"
    p.write_text(json.dumps(plan))
    code = ("from bands import BANDS, BY_ID, category; from scanner import band_for; "
            "print(len(BANDS), BY_ID['pmr']['antenna'], category(BY_ID['2m']), "
            "band_for(446_018_750)['group'])")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         cwd=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sdrscannerpy"),
                         env=dict(os.environ, SCANNER_BANDS=str(p)))
    assert out.stdout.split() == ["2", "Tuner", "2", "50", "ohm", "vhf", "PMR446"], out.stderr
    plan["groups"][0]["mode"] = "FM"
    p.write_text(json.dumps(plan))
    out = subprocess.run([sys.executable, "-c", "import bands"], capture_output=True, text=True,
                         cwd=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sdrscannerpy"),
                         env=dict(os.environ, SCANNER_BANDS=str(p)))
    assert "group pmr: mode must be one of" in out.stderr


def test_settings_are_saved_as_made_and_restored_at_startup(tmp_path):
    path = str(tmp_path / "settings.json")
    first = Scanner(SimRadio(), settings_path=path, powered=False)
    assert first.hold == "timed"                     # the first-run default
    for name, kw in [("bands", dict(ids=["2m", "70cm", "no_such_group"])),
                     ("squelch", dict(db=14)), ("hang", dict(s=4)),
                     ("hold", dict(mode="until_quiet_or_timed", s=25)),
                     ("band_squelch", dict(id="2m", db=20)),
                     ("noise_squelch", dict(on=False)),
                     ("page", dict(prefs=dict(vol=0.4, tstep="auto")))]:
        first.command(name, **kw)
    first.command("power", on=True)
    first.command("scan", dir=-1)
    first.command("pause", on=True)
    first.step()                                     # commands apply in the radio thread
    again = Scanner(SimRadio(), settings_path=path, powered=False)
    assert again.enabled == {"2m", "70cm"}
    assert (again.squelch_db, again.hang_s) == (14, 4)
    assert (again.hold, again.hold_s) == ("until_quiet_or_timed", 25)
    assert again.band_sq == {"2m": 20} and again.noise_sq is False
    assert again.page == dict(vol=0.4, tstep="auto")
    # Running, held and scanning down at shutdown: none of it comes back.
    assert (again.powered, again.paused, again.direction) == (False, False, 1)
    # An explicit choice wins over the file; a damaged file means defaults.
    assert Scanner(SimRadio(), settings_path=path, enabled={"noaa"}, powered=False).enabled == {"noaa"}
    open(path, "w").write("{not json")
    assert Scanner(SimRadio(), settings_path=path, powered=False).hold == "timed"


def test_until_it_stops_then_s_seconds_waits_s_after_the_signal():
    # 2 s on, 6 s off: a conversation with slow replies.
    tx = [(146_940_000, "NFM", 2.0, 6.0, 0.5, 0.05)]
    # s longer than the gaps: it stays through every reply, whatever Hang is.
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("hang", s=2)
    s.command("hold", mode="until_quiet_then_timed", s=8)
    assert lock_events(s, 16) == [] and s.locked["f"] == 146_940_000
    # s shorter than the gap: released once the channel has been quiet s seconds.
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("hold", mode="until_quiet_then_timed", s=4)
    logs = lock_events(s, 10)
    assert logs and logs[0]["why"] == "quiet"


# -- Digital (dsd-neo) holds, the temporary skip, tone filters ----------------

class FakeDigital:
    """Stands in for trunk.Digital: counts a voice packet per pushed block
    while the hold's time (pushed audio, 25 kHz) is inside `talk`."""

    def __init__(self, talk=(0.0, 0.0), encrypted=False, system=None,
                 talkgroup=101, protocol="P25p1", code=None):
        self.on_tune, self.voice_n, self.calls, self.system = None, 0, [], system
        self.talk, self.began, self.ended, self.t = talk, [], 0, 0.0
        self.encrypted, self.talkgroup, self.protocol = encrypted, talkgroup, protocol
        self.policies, self.mute, self.heard_n = [], False, 0
        # An access code dsd-neo's log shows on every synced frame:
        # ("NAC", 0x123), or None.
        self.code = code
        self.access = collections.Counter()

    def begin(self, f, mode=None, policy=None):
        self.began.append(f)
        self.modes = getattr(self, "modes", []) + [mode]
        self.policies.append(policy)
        self.t = 0.0
        if self.code:                                     # its own codes, read afresh each stop
            self.access = collections.Counter()

    def read_codes(self):
        if self.code and self.t > 0.2:
            self.access[(self.code[0], self.code[1], None, "log")] += 1

    def push(self, bb):
        self.t += len(bb) / AUDIO_RATE
        if self.talk[0] <= self.t < self.talk[1]:
            if not self.encrypted:                        # dsd-neo plays no encrypted voice
                self.heard_n += 1                         # decoded, played or not
                if not self.mute:
                    self.voice_n += 1
            self.calls = [dict(name="Dispatch", talkgroup=self.talkgroup, protocol=self.protocol,
                               encrypted=self.encrypted)]
        else:
            self.calls = []

    def end(self):
        self.ended += 1

    def running(self):
        return True


P25_TX = [(154_000_000, "P25", 1.0, 0.0, 0.0, 0.05)]


def digital_scanner(talk, hold, hold_s=10.0, **kw):
    d = FakeDigital(talk, **kw)
    s = Scanner(SimRadio(tx=P25_TX), enabled={"vhf_high"}, digital=d)
    s.command("digital", on=True)
    s.command("hold", mode=hold, s=hold_s)
    return s, d


def test_digital_holds_while_a_call_decodes_then_follows_the_hold_rule():
    s, d = digital_scanner(talk=(0.5, 6.0), hold="until_quiet")
    logs = lock_events(s, 12)
    assert d.began == [154_000_000] and d.ended == 1
    log = logs[0]
    assert log["why"] == "quiet; P25p1, voice decoded"
    assert log["digital"]["protocol"] == "P25p1" and log["digital"]["voice"]
    assert not log["digital"]["trunked"] and not log["digital"]["encrypted"]
    assert log["talkgroups"] == ["Dispatch"]
    # Open through the call, then the 2 s hang: let go about 8 s in.
    assert 5.0 <= log["seconds"] <= 7.5, log
    assert s.is_locked_out(154_000_000)                   # the others get a look


def test_heard_records_the_access_code_dsd_neo_read():
    # NAC, color code or RAN: a digital channel's tone. The one read most
    # often is `access`, every one in `accesses`, and it is in the line.
    import collections
    s, d = digital_scanner(talk=(0.5, 3.0), hold="until_quiet")
    d.access = collections.Counter({("NAC", 0x123, None, "log"): 4, ("NAC", 0x123, 3, "api"): 1,
                                    ("NAC", 0x456, None, "log"): 1})
    log = lock_events(s, 8)[0]
    # The log's and the API's reports of one code are one code, from both.
    assert log["access"] == dict(kind="NAC", value=0x123, raw_kind=3, n=5, sources=["api", "log"])
    assert log["accesses"][1]["sources"] == ["log"]
    assert [a["value"] for a in log["accesses"]] == [0x123, 0x456]
    assert log["why"].endswith("voice decoded, NAC 123")
    # An exported Heard keeps it; a malformed one is dropped on import.
    t = Scanner(SimRadio(tx=[]), enabled={"2m"})
    bad = dict(log, id="b", access={"kind": "NAC", "value": "123"}, accesses=[{"kind": 5}])
    assert t._import_heard([log, bad]) == 2
    got = {h["id"]: h for h in t.heard}
    assert got[log["id"]]["access"]["value"] == 0x123 and len(got[log["id"]]["accesses"]) == 2
    assert "access" not in got["b"] and "accesses" not in got["b"]


def test_a_malformed_access_report_costs_the_code_not_the_entry():
    s, d = digital_scanner(talk=(0.5, 3.0), hold="until_quiet")
    d.access = {"not": "a tuple key"}
    log = lock_events(s, 8)[0]
    assert log["digital"] and "access" not in log


def test_digital_gets_the_stop_from_its_start():
    # The half second of checks before the stop goes digital is sent to
    # dsd-neo first, so a call's header is not lost.
    class Counting(FakeDigital):
        def begin(self, f, **kw):
            super().begin(f, **kw)
            self.at_begin = None

        def push(self, bb):
            super().push(bb)
            if self.at_begin is None:
                self.at_begin = 0.0
            self.at_begin += len(bb)

    d = Counting()
    s = Scanner(SimRadio(tx=P25_TX), enabled={"vhf_high"}, digital=d)
    s.command("digital", on=True)
    s.command("hold", mode="until_quiet")
    while not (s.locked and s.locked.get("digital")):
        s.step()
    # Everything from the stop's start (baseband at 25 kHz): at least the
    # first verdict's half second.
    assert d.at_begin / AUDIO_RATE >= 0.45, d.at_begin / AUDIO_RATE
    assert "preroll" not in s.locked


def test_digital_stays_open_while_dsd_neo_reports_a_call():
    # dsd-neo's decoded audio can pause mid-call; a call in progress on its
    # API keeps the stop open all the same.
    class Quiet(FakeDigital):
        def push(self, bb):
            n = self.voice_n
            super().push(bb)
            if self.t >= 1.0:
                self.voice_n = n                          # no audio after the first second

    d = Quiet(talk=(0.5, 9.0))
    s = Scanner(SimRadio(tx=P25_TX), enabled={"vhf_high"}, digital=d)
    s.command("digital", on=True)
    s.command("hold", mode="until_quiet")
    logs = lock_events(s, 16)
    assert logs[0]["seconds"] >= 9.0, logs[0]


def test_digital_with_no_voice_leaves_after_the_grace_and_stays_away():
    s, d = digital_scanner(talk=(0, 0), hold="until_quiet")
    logs = lock_events(s, 10)
    assert [l["why"] for l in logs] == ["quiet; digital, protocol not identified, no voice decoded"]
    assert s.skips[154_000_000] - s.clock > 50            # a minute, not a timed-hold gap


def test_digital_timed_hold_lets_go_mid_call():
    s, d = digital_scanner(talk=(0.5, 60.0), hold="timed", hold_s=4)
    logs = lock_events(s, 8)
    assert logs[0]["why"] == "time up; P25p1, voice decoded"


def test_digital_follows_retunes_only_during_a_hold():
    s, d = digital_scanner(talk=(0.5, 60.0), hold="park")
    s.command("digital_tune", hz=155_000_000)             # no hold yet: ignored
    lock_events(s, 3)
    assert s.locked and s.locked.get("digital") and s.locked["f"] == 154_000_000
    d.on_tune(155_025_000)                                # dsd-neo follows a grant
    lock_events(s, 4)
    assert s.locked["f"] == 155_025_000 and s.locked["home"] == 154_000_000
    s.command("skip")
    logs = lock_events(s, 5)
    assert logs[0]["f"] == 154_000_000                    # logged as the system, not the call
    assert logs[0]["digital"]["trunked"] and logs[0]["digital"]["followed_mhz"] == [155.025]
    assert logs[0]["why"] == "skipped; P25p1, trunked, voice decoded"
    assert s.is_locked_out(154_000_000)


def test_digital_off_skips_p25_as_before():
    d = FakeDigital()
    s = Scanner(SimRadio(tx=P25_TX), enabled={"vhf_high"}, digital=d)
    logs = lock_events(s, 8)
    assert [l["why"] for l in logs] == ["P25 digital"] and d.began == []


def test_skip_button_uses_the_temporary_skip_minutes():
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("skip_min", min=500)
    lock_events(s, 0.1)
    assert s.skip_min == 120                              # clamped to 1..120
    s.command("skip_min", min=5)
    lock_events(s, 3)
    assert s.locked
    s.command("skip")
    lock_events(s, 3.2)
    assert 290 < s.skips[146_940_000] - s.clock <= 300


def test_clear_all_heard_and_skipped_keeps_the_radios_own_entries():
    from bands import DEFAULT_LOCKOUTS
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("lockout_add", mhz=146.52)
    lock_events(s, 3)
    s.command("skip")
    lock_events(s, 3.2)
    assert s.heard and s.skips and len(s.lockouts) == len(DEFAULT_LOCKOUTS) + 1
    s.command("heard_clear")
    s.command("lockout_clear")
    lock_events(s, 3.3)
    assert s.heard == [] or all(h["utc"] for h in s.heard)  # only what came after
    assert s.skips == {} or 146_940_000 not in s.skips or s.locked
    assert sorted(lo["mhz"] for lo in s.lockouts) == sorted(d["mhz"] for d in DEFAULT_LOCKOUTS)


def test_typed_p25_frequency_is_decoded_with_digital_on():
    d = FakeDigital()
    s = Scanner(SimRadio(tx=P25_TX), enabled={"vhf_high"}, digital=d)
    s.command("digital", on=True)
    s.command("pause", on=True)
    s.command("tune", mhz=154.0)
    lock_events(s, 3)
    assert s.locked and s.locked.get("digital") and d.began == [154_000_000]
    assert s.locked["manual"]                             # and stays, as a typed frequency does


def test_temporary_skips_say_why_who_and_how_long():
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05), (146_520_000, "NOISE", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("skip_min", min=2)
    s.command("noise_squelch", on=True)
    lock_events(s, 6)
    t = {round(k["mhz"], 4): k for k in s.temp_skips()}
    assert t[146.52]["by"] == "auto" and t[146.52]["why"].startswith("noise squelch")
    while not (s.locked and s.locked["f"] == 146_940_000):
        s.step()
    s.command("skip")
    lock_events(s, s.clock + 0.2)
    t = {round(k["mhz"], 4): k for k in s.temp_skips()}
    assert t[146.94]["by"] == "you" and t[146.94]["why"] == "Skip button"
    assert 110 < t[146.94]["left"] <= 120
    s.command("skip_end", mhz=146.94)
    lock_events(s, s.clock + 0.1)
    assert 146.94 not in {round(k["mhz"], 4) for k in s.temp_skips()}


def test_skip_list_entries_say_who_added_them():
    from scanner import _lockout_by
    s = Scanner(SimRadio(tx=[]), enabled={"2m"})
    assert {lo["by"] for lo in s.lockouts} == {"builtin"}
    s.command("lockout_add", mhz=146.52)
    s.command("lockout_import", entries=[dict(mhz=147.0, why="from a friend")])
    lock_events(s, 0.1)
    by = {round(lo["mhz"], 4): lo["by"] for lo in s.lockouts}
    assert by[146.52] == "you" and by[147.0] == "import"
    # A list saved before the field existed is read the same way.
    assert _lockout_by(dict(mhz=146.52, why="Added by hand on the page")) == "you"


def test_status_reports_the_toggles_so_the_buttons_follow():
    got = []
    s = Scanner(SimRadio(tx=[]), enabled={"2m"}, on_status=got.append)
    for name, key in (("use_skips", "use_skips"), ("noise_squelch", "noise_squelch"),
                      ("p25_skip", "p25_skip")):
        for on in (False, True):
            s.command(name, on=on)
            s.step()
            assert got[-1][key] is on, (name, on)


def test_rejected_frequency_goes_on_the_skip_list_when_asked():
    tx = [(146_520_000, "NOISE", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("check_action", action="list")
    lock_events(s, 6)
    auto = [lo for lo in s.lockouts if lo["by"] == "auto"]
    assert [round(lo["mhz"], 4) for lo in auto] == [146.52]
    assert auto[0]["why"] == "Noise squelch"
    assert 146_520_000 not in s.skips                    # listed, not passed over
    # Neighbors of a noise burst are only ever passed over for a while.
    assert all(abs(f - 146_520_000) <= 10_000 for f in s.skips)
    # Don't stop (the default) leaves the list alone.
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    lock_events(s, 6)
    assert not [lo for lo in s.lockouts if lo["by"] == "auto"] and 146_520_000 in s.skips


def test_digital_on_turns_skip_p25_off_and_restores_it():
    s = Scanner(SimRadio(tx=[]), enabled={"2m"}, digital=FakeDigital())
    assert s.p25_skip
    s.command("digital", on=True)
    s.command("p25_skip", on=True)                       # refused while decoding
    lock_events(s, 0.1)
    assert s.digital_on and not s.p25_skip
    s.command("digital", on=False)
    lock_events(s, 0.2)
    assert not s.digital_on and s.p25_skip



def test_encrypted_digital_says_so_and_names_the_control_channel():
    s, d = digital_scanner(talk=(0.5, 4.0), hold="until_quiet", encrypted=True,
                           system=dict(protocol="P25p1", cc_freq_hz=154_000_000))
    s.command("check", name="trunk", action="play")   # follow its calls
    logs = lock_events(s, 40)
    dg = logs[0]["digital"]
    assert dg["encrypted"] and not dg["voice"] and dg["trunked"] and dg["control_mhz"] == 154.0
    # Moved on as soon as the call was known encrypted (hold-policy, 2026-12-24).
    assert logs[0]["why"] == "encrypted, not decoded: moved on; P25p1, trunked, encrypted: not decoded"
    assert logs[0]["stayed"] < 2.0


CC = dict(protocol="P25p1", cc_freq_hz=154_000_000)


def test_trunk_check_passes_over_a_control_channel_by_default():
    from scanner import TRUNK_SKIP_S
    s, d = digital_scanner(talk=(0.0, 0.0), hold="until_quiet", system=CC)
    logs = lock_events(s, 6)
    log = logs[0]
    assert log["why"].startswith("trunk check: trunked control channel"), log["why"]
    assert log["seconds"] < 3, log                       # not the 30 s control-channel grace
    assert s.is_locked_out(154_000_000)
    assert abs(s.skips[154_000_000] - (s.clock + TRUNK_SKIP_S)) < 10


def test_trunk_check_temporary_skip_and_skip_list():
    s, d = digital_scanner(talk=(0.0, 0.0), hold="until_quiet", system=CC)
    s.command("skip_min", min=30)
    s.command("check", name="trunk", action="temp")
    logs = lock_events(s, 6)
    assert "temporary skip" in s.skip_info[154_000_000][0]
    assert s.skips[154_000_000] - s.clock > 29 * 60
    s, d = digital_scanner(talk=(0.0, 0.0), hold="until_quiet", system=CC)
    s.command("check", name="trunk", action="list")
    lock_events(s, 6)
    assert any(abs(lo["mhz"] - 154.0) < 1e-6 for lo in s.lockouts)


def test_trunk_check_lets_a_call_finish_and_follows_when_set_to():
    s, d = digital_scanner(talk=(0.5, 5.0), hold="until_quiet", system=CC)
    logs = lock_events(s, 10)
    assert logs[0]["why"].startswith("trunk check: trunked control channel"), logs[0]["why"]
    assert logs[0]["seconds"] >= 4.5, logs[0]             # the call played out first
    s, d = digital_scanner(talk=(0.0, 0.0), hold="until_quiet", system=CC)
    s.command("check", name="trunk", action="play")
    logs = lock_events(s, 40)
    assert logs[0]["why"].startswith("quiet;") and logs[0]["seconds"] >= DIGITAL_CC_GRACE_S
    assert "trunked control channel" in logs[0].get("checks", [])
    s, d = digital_scanner(talk=(0.0, 0.0), hold="until_quiet", system=CC)
    s.command("check", name="trunk", on=False)
    logs = lock_events(s, 40)
    assert logs[0]["seconds"] >= DIGITAL_CC_GRACE_S and not logs[0].get("checks")


def test_trunk_check_leaves_a_frequency_tuned_by_hand_alone():
    s, d = digital_scanner(talk=(0.0, 0.0), hold="until_quiet", system=CC)
    s.command("tune", mhz=154.0)
    lock_events(s, 10)
    assert s.locked and s.locked["f"] == 154_000_000 and s.locked["manual"]


def test_heard_past_the_cap_moves_to_the_archive_not_dropped(tmp_path, monkeypatch):
    """A long run keeps every observation: entries past HEARD_MAX are
    appended to the archive file, oldest first, and Heard keeps the newest."""
    import json
    import scanner
    monkeypatch.setattr(scanner, "HEARD_MAX", 3)
    path = tmp_path / "scanner_heard.json"
    s = Scanner(SimRadio(tx=[]), enabled={"2m"}, heard_path=str(path))
    for k in range(5):
        s.heard.insert(0, dict(type="log", id=f"e{k}", f=146_520_000, utc=f"t{k}"))
        s._trim_heard()
    assert [h["id"] for h in s.heard] == ["e4", "e3", "e2"]
    lines = (tmp_path / scanner.HEARD_ARCHIVE).read_text().splitlines()
    assert [json.loads(x)["id"] for x in lines] == ["e0", "e1"]


# -- actions: play and classify, temporary skip, the decoder switch -----------

def test_noise_set_to_play_and_classify_plays_and_notes_it():
    tx = [(146_520_000, "NOISE", 1.0, 0.0, 0.0, 0.05)]
    audio = []
    s = Scanner(SimRadio(tx=tx), on_audio=audio.append, enabled={"2m"})
    s.command("check", name="noise", action="play")
    s.command("hold", mode="timed", s=2)
    logs = lock_events(s, 4)
    assert logs and logs[0]["why"] == "time up", logs
    assert logs[0]["checks"] == ["noise squelch: no FM quieting (noise, or digital)"]
    assert any(np.any(a) for a in audio)


def test_noise_set_to_temporary_skip_takes_the_slider():
    tx = [(146_520_000, "NOISE", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("check", name="noise", action="temp")
    s.command("skip_min", min=12)
    logs = lock_events(s, 4)
    assert logs and logs[0]["why"] == "no FM quieting (noise or digital)"
    left = s.skips[146_520_000] - s.clock
    assert 11.9 * 60 < left <= 12 * 60
    t = {x["mhz"]: x for x in s.temp_skips()}
    assert "temporary skip" in t[146.52]["why"]


def test_p25_set_to_play_and_classify_stays():
    s = Scanner(SimRadio(tx=P25_TX), enabled={"vhf_high"})
    s.command("check", name="p25", action="play")
    s.command("hold", mode="timed", s=2)
    logs = lock_events(s, 4)
    assert logs and logs[0]["why"] == "time up", logs
    assert "P25 digital (P25 check)" in logs[0]["checks"]


def test_carrier_set_to_play_and_classify_stays():
    tx = [(146_700_000, "CW", 1.0, 0.0, 0.0, 0.05)]
    s = Scanner(SimRadio(tx=tx), enabled={"2m"})
    s.command("check", name="carrier", action="play")
    s.command("hold", mode="until_quiet")
    assert lock_events(s, 15) == [] and s.locked is not None
    assert s.locked["classified"] == ["steady carrier, no audio"]


def test_decoder_off_turns_try_the_decoder_into_play():
    d = FakeDigital(talk=(0.5, 6.0))
    s = Scanner(SimRadio(tx=P25_TX), enabled={"vhf_high"}, digital=d)
    s.command("check", name="p25", on=True, action="decode")
    s.command("check", name="decoder", on=False)
    s.command("hold", mode="timed", s=2)
    logs = lock_events(s, 4)
    assert d.began == []
    assert logs and not logs[0].get("digital"), logs
    assert "P25 digital (P25 check)" in logs[0]["checks"]
    assert not s.decoder_on and not s.digital_on
    # On again: the P25 check's decode comes back.
    s.command("check", name="decoder", on=True)
    s.step()                                  # lock_events counts absolute radio time
    assert s.digital_on


def test_temporary_skips_count_down_always_or_only_while_running():
    for mode, gone in (("running", False), ("always", True)):
        s = Scanner(SimRadio(tx=[]), enabled={"2m"})
        s.command("skip_count", mode=mode)
        s.command("power", on=False)
        s.step()
        s._skip_freq(146_520_000, 0.3, "test")
        t0 = time.monotonic()
        while time.monotonic() - t0 < 0.5:
            s.step()
        assert (not s.temp_skips()) == gone, mode


def test_status_carries_the_activity_strip():
    tx = [(146_940_000, "NFM", 1.0, 0.0, 0.0, 0.05)]
    got = []
    s = Scanner(SimRadio(tx=tx), enabled={"2m"}, on_status=got.append)
    for _ in range(40):
        s.step()
    st = next(m["strip"] for m in got if "strip" in m)
    assert st["hi"] - st["lo"] > 1e6 and len(st["occ"]) == len(st["age"]) == 280
    assert st["lo"] < st["center"] < st["hi"]


def test_a_malformed_command_is_dropped_and_is_not_a_radio_error():
    """A command missing an argument, or with a bad one, used to raise out
    of step() into run()'s radio-error handling: three in a row reopened
    the device. Now it is dropped, the page is told, and the scan goes on."""
    import threading
    logs = []
    radio = SimRadio(tx=[])
    reopened = []
    radio.reopen = lambda: reopened.append(1)
    statuses = []
    s = Scanner(radio, enabled={"2m"}, on_log=logs.append, on_status=statuses.append)
    for _ in range(3):
        s.command("pause")                       # needs on=
    s.command("tune", mhz="not a number")
    s.command("squelch", db=12)                  # a good one after them still applies
    stop = threading.Event()
    t = threading.Thread(target=s.run, args=(stop,), daemon=True)
    t.start()
    end = time.monotonic() + 10
    while s.squelch_db != 12 and time.monotonic() < end:
        time.sleep(0.05)
    stop.set()
    t.join(5)
    errors = [m["text"] for m in logs if m.get("type") == "error"]
    assert s.squelch_db == 12
    assert sum("'pause' not applied: missing 'on'" in e for e in errors) == 3, errors
    assert any("'tune' not applied" in e for e in errors), errors
    assert not any(str(m.get("text", "")).startswith("Radio error") for m in statuses)
    assert not reopened
