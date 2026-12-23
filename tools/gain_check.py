"""AGC against fixed gain, for the sweep: does a fixed IF gain lose weak
signals, and what gain does "AGC off" actually leave the radio at?

Receive only, about three minutes. Close the scanner and any other program using the radio first.

    cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python tools/gain_check.py

Why it is built this way (2026-12-20). A first comparison ran AGC on, then
AGC off, minutes apart: VHF high gave 91 detections against 23, and the
peak level fell from 0.81 to 0.06 of full scale. Two things were not
separable there:

  1. Time. Two-way traffic changes in seconds, so two runs minutes apart
     differ whatever the gain.
  2. The gain itself. setGainMode(False) freezes the IF gain wherever it
     was, and with AGC on the stored IFGR is not the AGC's (AGENTS.md), so
     "AGC off" was never a known setting.

So here every configuration is visited in turn, round after round, and
compared within the round it shared with AGC (paired); and fixed gain is
set explicitly, at several IFGR values. Weak-signal sensitivity is judged
on steady signals that are on the air the whole time (weak FM broadcast
stations, NOAA Weather Radio), not on bursty traffic, which is reported
only as a secondary count.

Each read is taken the way the sweep takes it: come from a neighboring
position, tune, skip SETTLE_S, read NFFT * FRAMES samples.

What the report answers:

  * Weak steady SNR, fixed minus AGC, mean over rounds with a bootstrap
    95% interval. Below about -1 dB means that fixed gain costs weak signals.
  * Noise floor in dB full scale per Hz. Floors that move dB for dB with
    IFGR mean the noise is the antenna's, so there is gain to spare. A floor
    that stops falling means the ADC's own noise has taken over, so weak
    signals are being lost. That is the likely mechanism behind the 0.06.
  * Peak I/Q, the fraction of reads above 0.9 of full scale on the FM window
    (the strongest signals here). Above 0.9 is close to clipping, and
    clipping makes false signals.
  * Bursty detections per round, fixed minus AGC: a rough check only.

Nothing transmits; the serial number is never read or printed.
"""
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sdrscannerpy"))
import soapy_env  # noqa: F401  (before SoapySDR)
from scanner import (DC_MASK_HZ, DET_HALF_HZ, FRAMES, KNOWN_F, KNOWN_MODE, NFFT, SETTLE_S,
                     SWEEP_BW, SWEEP_FS, USABLE_HZ, SoapyRadio, block_psd, channel_snr_db)

ANT = "Tuner 2 50 ohm"
SQ = 10.0                       # the default squelch, dB
FIXED_IFGR = (20, 30, 40, 50)   # dB of IF gain reduction; 20 is the most gain
CONFIGS = ["agc"] + [f"ifgr{g}" for g in FIXED_IFGR]
ROUNDS, CAL_ROUNDS, RETUNES = 16, 3, 3
# (name, center, the two positions a sweep would come from)
WINDOWS = [("FM broadcast", 92_700_000, (84_700_000, 100_700_000)),
           ("VHF high + NOAA", 160_000_000, (152_000_000, 168_000_000)),
           ("UHF", 446_000_000, (438_000_000, 454_000_000))]


def channels(c):
    """The scanner's own channels in view of a window, with their mode."""
    lo, hi = np.searchsorted(KNOWN_F, [c - USABLE_HZ, c + USABLE_HZ + 1])
    f, m = KNOWN_F[lo:hi], KNOWN_MODE[lo:hi]
    keep = (np.abs(f - c) > DC_MASK_HZ) & np.isin(m, ["WFM", "NFM", "AM"])
    return f[keep], m[keep]


def measure(r, c, prev, chans, modes):
    """One sweep-style read: (SNR per channel, floor dBFS/Hz, peak I/Q)."""
    r.tune(prev)
    r.read(SWEEP_FS // 100)
    r.tune(c)
    r.skip(int(SETTLE_S * SWEEP_FS))
    x = r.read(NFFT * FRAMES)
    off, psd = block_psd(x, SWEEP_FS, NFFT)
    snr = np.empty(len(chans))
    for md in set(modes):
        sel = modes == md
        snr[sel], floor = channel_snr_db(psd, c + off, chans[sel], DET_HALF_HZ[md])
    peak = float(max(np.abs(x.real).max(), np.abs(x.imag).max()))
    return snr, 10 * np.log10(floor), peak


def set_config(r, cfg):
    if cfg == "agc":
        r.dev.setGainMode(r.RX, 0, True)
    else:
        r.dev.setGainMode(r.RX, 0, False)
        r.dev.setGain(r.RX, 0, "IFGR", int(cfg[4:]))
    r.read(SWEEP_FS // 5)                     # 200 ms for the change to land


def boot_ci(d, n=4000, rng=np.random.default_rng(0)):
    d = np.asarray(d)
    if len(d) < 2:
        return float("nan"), float("nan")
    m = rng.choice(d, (n, len(d))).mean(axis=1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def main():
    r = SoapyRadio()
    try:
        r.configure(SWEEP_FS, SWEEP_BW, ANT)
        print(f"gains: {list(r.dev.listGains(r.RX, 0))}, IFGR range "
              f"{r.dev.getGainRange(r.RX, 0, 'IFGR')}; RFGR fixed at "
              f"{r.dev.getGain(r.RX, 0, 'RFGR'):.0f}", flush=True)
        win = [(name, c, prev, *channels(c)) for name, c, prev in WINDOWS]

        # 1. Calibrate with AGC: weak steady probes are channels between 6
        #    and 25 dB in every read, varying less than 2 dB.
        set_config(r, "agc")
        probes = []
        for name, c, prev, ch, md in win:
            s = np.array([measure(r, c, prev[k % 2], ch, md)[0]
                          for k in range(CAL_ROUNDS * RETUNES)])
            ok = (s.min(axis=0) >= 6) & (s.max(axis=0) <= 25) & (s.std(axis=0) < 2)
            probes.append(ok)
            print(f"{name}: {len(ch)} channels, {ok.sum()} weak steady probes "
                  f"{[round(f / 1e6, 4) for f in ch[ok]][:12]}", flush=True)
        if not any(p.any() for p in probes):
            sys.exit("no weak steady signals found; is the antenna on tuner 2?")

        # 2. Interleaved rounds: every configuration, in a rotated order so no
        #    configuration always follows the same one.
        res = {cfg: dict(probe=[], floor={w[0]: [] for w in win}, peak_fm=[], det=[])
               for cfg in CONFIGS}
        t0 = time.monotonic()
        for rnd in range(ROUNDS):
            order = CONFIGS[rnd % len(CONFIGS):] + CONFIGS[:rnd % len(CONFIGS)]
            for cfg in order:
                set_config(r, cfg)
                p_snr, det = [], 0
                for (name, c, prev, ch, md), pr in zip(win, probes):
                    for k in range(RETUNES):
                        snr, floor, peak = measure(r, c, prev[k % 2], ch, md)
                        p_snr.extend(snr[pr].tolist())
                        res[cfg]["floor"][name].append(floor)
                        if name == "FM broadcast":
                            res[cfg]["peak_fm"].append(peak)
                        else:
                            det += int(((snr >= SQ) & ~pr).sum())
                res[cfg]["probe"].append(np.mean(p_snr))
                res[cfg]["det"].append(det)
            print(f"round {rnd + 1}/{ROUNDS}, {time.monotonic() - t0:.0f} s", flush=True)
    finally:
        r.dev.setGainMode(r.RX, 0, True)      # as the scanner runs it
        r.close()

    # 3. Report, each fixed setting against AGC in the same rounds.
    a = res["agc"]
    print("\nconfig  | weak probe SNR vs AGC, dB [95% CI] | floor dBFS/Hz "
          + " / ".join(w[0] for w in WINDOWS)
          + " | FM peak max, reads >0.9 | bursty detections vs AGC per round")
    for cfg in CONFIGS:
        x = res[cfg]
        fl = " / ".join(f"{np.median(x['floor'][w[0]]):.1f}" for w in WINDOWS)
        pk = np.array(x["peak_fm"])
        if cfg == "agc":
            print(f"{cfg:7s} | mean probe SNR {np.mean(a['probe']):.1f} dB (reference)  | {fl} | "
                  f"{pk.max():.2f}, {np.mean(pk > 0.9):.0%} | {np.mean(a['det']):.1f} per round")
            continue
        d = np.array(x["probe"]) - np.array(a["probe"])
        dd = np.array(x["det"]) - np.array(a["det"])
        lo, hi = boot_ci(d)
        dlo, dhi = boot_ci(dd)
        print(f"{cfg:7s} | {d.mean():+.2f} [{lo:+.2f}, {hi:+.2f}]"
              f"{'  LOSES WEAK SIGNALS' if hi < -1 else ''} | {fl} | "
              f"{pk.max():.2f}, {np.mean(pk > 0.9):.0%} | "
              f"{dd.mean():+.1f} [{dlo:+.1f}, {dhi:+.1f}]")
    print("\nReading it: a fixed IFGR is as good as AGC for the sweep if its weak-probe"
          "\ninterval includes 0 or sits above -1 dB, and its FM peak stays below 0.9."
          "\nFloors falling ~10 dB per 10 dB of IFGR mean the antenna's noise still"
          "\ndominates; a floor that stops falling marks where the ADC's noise takes over.")


if __name__ == "__main__":
    main()
