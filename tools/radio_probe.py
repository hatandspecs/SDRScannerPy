#!/usr/bin/env python3
"""Measure a radio for its profile in devices.py. Receive only.

    python tools/radio_probe.py --radio rtlsdr [--gain-at 146.5] [--quick]

--radio is a profile id from devices.py (rtlsdr, airspy, hackrf, lime,
pluto, bladerf, rsp, rspduo). The output names no serial number, so it
can be pasted into a report as it is.

What it measures, in order, and the profile field each one checks:

1. What the driver reports: rates, gains, antennas, settings (no serial).
2. Dropped samples streaming 20 s at the profile's rate.
3. Retune settle (settle_s): it hops between a busy stretch (FM broadcast,
   98 MHz) and a quiet one, and times how long the block power takes to
   reach its new level after setFrequency returns.
4. Usable width and the DC spike (usable_hz, dc_mask_hz): the noise
   floor's shape across the window, averaged over 2 s on a quiet frequency.
5. Gain: the noise floor and the strongest signal, per gain step, at
   --gain-at MHz and on 70 cm, for a radio with a single gain setting
   (RTL-SDR tuner gain, or an overall gain); skipped for AGC radios.
6. Steady carriers on 2 m and 70 cm, against the clock's multiples
   where the profile names a clock (clock_hz).

Close the scanner first if it is using the radio. No other radio is
touched.
"""
import argparse
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "sdrscannerpy"))

import devices  # noqa: E402
from scanner import SoapyRadio  # noqa: E402

P = devices.RTLSDR                     # set from --radio in main()
FS = P.sweep_fs


def psd(x, nfft=2048):
    """Mean power spectrum, fftshifted, in dB; frequencies in Hz."""
    n = len(x) // nfft
    w = np.hanning(nfft).astype(np.float32)
    s = np.abs(np.fft.fft(x[:n * nfft].reshape(n, nfft) * w, axis=1)) ** 2
    s = np.fft.fftshift(s.mean(0))
    f = np.fft.fftshift(np.fft.fftfreq(nfft, 1 / FS))
    return f, 10 * np.log10(s + 1e-20)


def section(t):
    print(f"\n== {t}", flush=True)


def info(r):
    section("driver")
    d, RX = r.dev, r.RX
    print("hardware:", d.getHardwareKey())
    hw = dict(d.getHardwareInfo())
    print("info:", {k: v for k, v in hw.items() if "serial" not in k.lower()})
    print("rates (MS/s):", [round(x / 1e6, 3) for x in d.listSampleRates(RX, 0)])
    print("gains:", list(d.listGains(RX, 0)), "range:", str(d.getGainRange(RX, 0)))
    print("antennas:", list(d.listAntennas(RX, 0)))
    print("settings:", [s.key for s in d.getSettingInfo()])
    print("frequency range:", [str(x) for x in d.getFrequencyRange(RX, 0)])


def drops(r, seconds):
    section(f"streaming {seconds:g} s at {FS / 1e6:g} MS/s")
    r.tune(146_500_000)
    d0 = r.drop_counts()
    t0 = time.monotonic()
    n = 0
    while time.monotonic() - t0 < seconds:
        n += len(r.read(FS // 20))
    dt = time.monotonic() - t0
    d1 = r.drop_counts()
    print(f"read {n / dt / 1e6:.3f} MS/s over {dt:.1f} s; driver overflows "
          f"{d1[0] - d0[0]}, queue drops {d1[1] - d0[1]}")


def settle(r, hops):
    section("retune settle")
    busy, quiet = 98_000_000, 1_250_000_000
    blk = FS // 2000                                   # 0.5 ms blocks
    out = []
    for i in range(hops):
        for to in (busy, quiet):
            r.tune(to)
            x = r.read(blk * 400)                      # 200 ms
            p = 10 * np.log10(np.mean(np.abs(x.reshape(-1, blk)) ** 2, 1) + 1e-20)
            final = np.median(p[-100:])
            # Last block more than 3 dB away from where it ends up.
            bad = np.where(np.abs(p - final) > 3)[0]
            t = (bad[-1] + 1) * 0.5 if len(bad) else 0.0
            out.append((to, t, float(p[0] - final)))
    for to in (busy, quiet):
        ts = [t for f, t, _ in out if f == to]
        print(f"to {to / 1e6:g} MHz: settled after {np.median(ts):.1f} ms median, "
              f"{max(ts):.1f} ms worst ({len(ts)} hops)")
    print("first-read delay after setFrequency (ms):",
          np.round(np.percentile(list(r.first_ms), [50, 95, 100]), 1) if r.first_ms else "n/a")
    print("setFrequency blocking (ms):",
          np.round(np.percentile(list(r.tune_ms), [50, 95, 100]), 1) if r.tune_ms else "n/a")


def shape(r):
    section("window shape: usable width and DC spike")
    r.tune(1_250_000_000)                              # quiet: noise floor only
    r.read(FS // 5)
    f, s = psd(r.read(FS * 2))
    mid = np.median(s[np.abs(f) < 300_000][np.abs(f[np.abs(f) < 300_000]) > 60_000])
    for drop in (1, 3):
        edge = f[(f > 0) & (s < mid - drop)]
        lo = f[(f < 0) & (s < mid - drop)]
        print(f"floor {drop} dB down at +{edge.min() / 1e3:.0f} kHz / "
              f"{lo.max() / 1e3:.0f} kHz" if len(edge) and len(lo) else f"no {drop} dB roll-off")
    near = np.abs(f) < 200_000
    spike = f[near & (s > mid + 3)]
    print(f"bins 3 dB over the floor near center: {len(spike)}, out to "
          f"{np.abs(spike).max() / 1e3:.1f} kHz" if len(spike) else "no DC spike over 3 dB")


def gains(r, mhz_list):
    section("gain")
    key = "TUNER" if "TUNER" in P.gain else "overall" if "overall" in P.gain else None
    if key is None:
        print("skipped: this profile runs with AGC or several gain stages")
        return
    rng = r.dev.getGainRange(r.RX, 0) if key == "overall" else r.dev.getGainRange(r.RX, 0, key)
    steps = [round(x, 1) for x in np.linspace(rng.minimum(), rng.maximum(), 8)]
    for mhz in mhz_list:
        r.tune(int(mhz * 1e6))
        print(f"-- {mhz:g} MHz: gain dB, floor dB, strongest over floor dB, bins 10 dB over")
        for g in steps:
            if key == "overall":
                r.dev.setGain(r.RX, 0, float(g))
            else:
                r.dev.setGain(r.RX, 0, key, float(g))
            r.read(FS // 5)
            f, s = psd(r.read(FS))
            use = np.abs(f) < P.usable_hz
            fl = np.median(s[use])
            print(f"   {g:5.1f}  {fl:7.1f}  {s[use].max() - fl:5.1f}  {int(np.sum(s[use] > fl + 10))}")
    if key == "overall":
        r.dev.setGain(r.RX, 0, float(P.gain["overall"]))
    else:
        r.dev.setGain(r.RX, 0, key, float(P.gain[key]))


def carriers(r):
    section("steady carriers (5 looks, 2 s apart)")
    for lo, hi in ((144e6, 148e6), (420e6, 450e6)):
        step = 2 * P.usable_hz
        c = lo + P.usable_hz
        found = []
        while c - P.usable_hz < hi:
            r.tune(int(c))
            looks = []
            for _ in range(5):
                r.read(FS // 20)
                f, s = psd(r.read(FS // 5), 8192)
                looks.append(s - np.median(s))
                time.sleep(0.3)
            m = np.min(looks, 0)                       # there in every look
            keep = (m > 10) & (np.abs(f) < P.usable_hz) & (np.abs(f) > P.dc_mask_hz)
            for k in np.where(keep)[0]:
                if k == 0 or m[k] >= m[k - 1] and (k + 1 >= len(m) or m[k] >= m[k + 1]):
                    found.append((c + f[k], m[k]))
            c += step
        spurs = devices.clock_spurs(P, lo, hi)
        print(f"{lo / 1e6:g}-{hi / 1e6:g} MHz clock multiples: {[round(x / 1e6, 3) for x in spurs]}")
        for fr, db in found:
            near = any(abs(fr - x) < 5_000 for x in spurs)
            print(f"   {fr / 1e6:10.4f} MHz  {db:5.1f} dB{'  clock multiple' if near else ''}")
        if not found:
            print("   none 10 dB over the floor in every look")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--radio", required=True, choices=sorted(devices.PROFILES),
                    help="the profile to measure against (devices.py)")
    ap.add_argument("--gain-at", type=float, default=146.5, help="MHz for the gain steps")
    ap.add_argument("--quick", action="store_true", help="driver, drops and settle only")
    opt = ap.parse_args()
    global P, FS
    P = devices.PROFILES[opt.radio]
    found = [x for x in devices.available() if x["profile"] == P.id]
    if not found:
        raise SystemExit(f"no {P.short} plugged in (or its SoapySDR module is missing)")
    print(f"measuring: {found[0]['label']}")
    r = SoapyRadio(found[0]["args"], profile=P)
    FS = r.chosen_fs
    P = P.refined(FS, *r.tune_range)              # the rate and range it really has
    try:
        r.configure(FS, P.bandwidth, P.antenna("vhf_uhf"))
        info(r)
        drops(r, 20)
        settle(r, 10)
        if not opt.quick:
            shape(r)
            gains(r, [opt.gain_at, 446.0])
            carriers(r)
    finally:
        r.close()


if __name__ == "__main__":
    main()
