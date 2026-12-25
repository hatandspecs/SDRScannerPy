#!/usr/bin/env python3
"""Measure missed detections against a station that transmits on a
schedule: a repeater's identifier, a beacon, anything that keys up at a
fixed period whether or not anyone is talking.

Fits the period and its phase to the Heard stops on one frequency, lists
every transmission the schedule says was due while the scanner ran, and
counts which ones a stop caught. For each one missed it says what the
receiver was held on instead, which is what a missed detection costs.

    python3 tools/check_ids.py --mhz 146.52
    python3 tools/check_ids.py --mhz 146.52 --period 10 --also ~/sdrscannerpy/scanner-heard-*.json
    python3 tools/check_ids.py --mhz 146.52 --since 2026-12-24T03:00Z --until 2026-12-24T15:00Z

A transmission counts as caught when a stop on the frequency starts within
--tolerance seconds of its due time; as whole when that stop lasted at
least --min-seconds. Time with no stop on any frequency for more than a
minute (the scanner stopped or restarting) is left out of what was due.
The period is fitted from the stops when --period is not given; it needs
two stops one period apart, and a channel that also carries other traffic
can confuse it, so give --period when it is known.

Reads Heard and its archive in the data folder, as check_recordings.py
does, and --also exported Heard files. Nothing is changed. Python
standard library only.
"""
import argparse
import bisect
import datetime as dt
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_recordings import heard_entries  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sdrscannerpy"))
import paths  # noqa: E402

OUTAGE_S = 60.0


def utc(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def entries(data_dir, also, since=None, until=None):
    """Heard entries with a time, each once (by id), oldest first."""
    seen, out = set(), []
    for e in heard_entries(data_dir, also):
        try:
            t0 = utc(e["utc"])
            f = float(e["f"])
        except (KeyError, TypeError, ValueError):
            continue
        key = e.get("id") or f"{e['utc']}-{e['f']}"
        if key in seen or (since and t0 < since) or (until and t0 > until):
            continue
        seen.add(key)
        stayed = float(e.get("stayed") or e.get("seconds") or 0)
        out.append(dict(e, t0=t0, t1=t0 + dt.timedelta(seconds=stayed), fhz=f))
    return sorted(out, key=lambda e: e["t0"])


def fit_period(times, min_s=120.0):
    """The period in seconds: the shortest gap between stops of at least
    `min_s`, refined over every gap that is close to a whole multiple of it."""
    gaps = [(b - a).total_seconds() for a, b in zip(times, times[1:])]
    gaps = [g for g in gaps if g >= min_s]
    if not gaps:
        return None
    base = min(gaps)
    est = []
    for g in gaps:
        k = round(g / base)
        if k >= 1 and abs(g / k - base) <= 0.03 * base:
            est.append(g / k)
    return statistics.median(est) if est else base


def fit_phase(times, period, tol):
    """A reference time on the schedule: the stop whose phase most other
    stops share (within tol), averaged over those that do."""
    t_ref = times[0]
    phases = [((t - t_ref).total_seconds()) % period for t in times]

    def near(a, b):
        d = abs(a - b) % period
        return min(d, period - d) <= tol

    best = max(range(len(phases)), key=lambda i: sum(near(phases[i], p) for p in phases))
    p0 = phases[best]
    group = []
    for p in phases:
        if near(p, p0):
            d = (p - p0 + period / 2) % period - period / 2     # signed, about p0
            group.append(p0 + d)
    return t_ref + dt.timedelta(seconds=statistics.mean(group))


def run_spans(E):
    """The stretches the scanner ran: no gap between stops over OUTAGE_S."""
    spans = []
    for e in E:
        if spans and (e["t0"] - spans[-1][1]).total_seconds() <= OUTAGE_S:
            spans[-1][1] = max(spans[-1][1], e["t1"])
        else:
            spans.append([e["t0"], e["t1"]])
    return spans


def check(E, fhz, period=None, tol=120.0, min_s=1.0, tol_hz=1_000.0):
    on = [e for e in E if abs(e["fhz"] - fhz) <= tol_hz]
    full = [e["t0"] for e in on if float(e.get("seconds") or 0) >= min_s]
    if period is None:
        period = fit_period(full)
    if not period or not full:
        return None
    ref = fit_phase(full, period, tol)
    spans = run_spans(E)
    due = []
    for a, b in spans:
        k = int(((a - ref).total_seconds()) // period)
        t = ref + dt.timedelta(seconds=k * period)
        while t <= b:
            if t >= a:
                due.append(t)
            t += dt.timedelta(seconds=period)
    starts = [e["t0"] for e in on]
    out = []
    for t in due:
        i = bisect.bisect_left(starts, t - dt.timedelta(seconds=tol))
        hit = None
        while i < len(on) and on[i]["t0"] <= t + dt.timedelta(seconds=tol):
            if hit is None or float(on[i].get("seconds") or 0) > float(hit.get("seconds") or 0):
                hit = on[i]
            i += 1
        if hit is not None:
            kind = "whole" if float(hit.get("seconds") or 0) >= min_s else "fragment"
            out.append(dict(due=t, kind=kind, stop=hit, held=[]))
        else:
            held = [e for e in E if e["t0"] <= t + dt.timedelta(seconds=5) and e["t1"] >= t
                    and abs(e["fhz"] - fhz) > tol_hz]
            out.append(dict(due=t, kind="missed", stop=None, held=held))
    return dict(period=period, ref=ref, due=out, stops_on=len(on))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--mhz", type=float, required=True, help="the scheduled station's frequency")
    ap.add_argument("--period", type=float, help="its period in minutes, when known")
    ap.add_argument("--tolerance", type=float, default=120.0, help="seconds either side of due (120)")
    ap.add_argument("--min-seconds", type=float, default=1.0, help="a stop this long catches it whole (1)")
    ap.add_argument("--data-dir", default=paths.data_dir())
    ap.add_argument("--also", nargs="*", default=[], help="exported Heard files to read too")
    ap.add_argument("--since", help="UTC, e.g. 2026-12-24T03:00Z")
    ap.add_argument("--until", help="UTC")
    a = ap.parse_args(argv)
    E = entries(a.data_dir, a.also, a.since and utc(a.since), a.until and utc(a.until))
    if not E:
        print("no Heard entries")
        return 1
    r = check(E, a.mhz * 1e6, a.period and a.period * 60, a.tolerance, a.min_seconds)
    if r is None:
        print(f"{a.mhz} MHz: too few stops to fit a period; give --period")
        return 1
    n = len(r["due"])
    c = {k: sum(d["kind"] == k for d in r["due"]) for k in ("whole", "fragment", "missed")}
    print(f"{a.mhz:.4f} MHz: period {r['period'] / 60:.2f} min, {r['stops_on']} stops on it, "
          f"{E[0]['t0']:%Y-%m-%d %H:%M} to {E[-1]['t1']:%H:%M} UTC")
    print(f"due {n}; caught whole {c['whole']} ({100 * c['whole'] / n:.0f}%), "
          f"as a fragment {c['fragment']}, missed {c['missed']} ({100 * c['missed'] / n:.0f}%)")
    for d in r["due"]:
        line = f"  {d['due']:%H:%M:%S}Z {d['kind']:8}"
        if d["stop"]:
            line += f" stop at {d['stop']['t0']:%H:%M:%S}, {float(d['stop'].get('seconds') or 0):.1f} s"
        elif d["held"]:
            line += " held on " + "; ".join(
                f"{e['fhz'] / 1e6:.4f} ({str(e.get('why', ''))[:50]})" for e in d["held"])
        else:
            line += " sweeping (receiver free)"
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
