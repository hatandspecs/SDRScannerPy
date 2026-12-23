#!/usr/bin/env python3
"""Read the scanner's activity map and list where it has seen activity.

Every hot spot is listed with how often it was busy, how strong it got,
when it was last heard, and whether it sits on a band-plan channel or off
the grid. Off-grid hot spots are the ones the band plan alone would never
have stopped on.

    python tools/activity_report.py                 # the scanner's data folder
    python tools/activity_report.py --data-dir DIR --top 60 --off-grid
"""

import argparse
import datetime as dt
import os
import sys

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sdrscannerpy")
sys.path.insert(0, HERE)

import numpy as np  # noqa: E402

from activity import ActivityMap  # noqa: E402
from bands import OWNER  # noqa: E402
import paths  # noqa: E402

GRID = np.array(sorted(OWNER))


def nearest_channel(f):
    i = np.searchsorted(GRID, f)
    near = [GRID[j] for j in (i - 1, i) if 0 <= j < len(GRID)]
    g = min(near, key=lambda c: abs(c - f))
    return int(g), abs(g - f)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-dir", default=None,
                    help="the scanner's data folder (default: the one chosen on its page, "
                         "else ~/sdrscannerpy)")
    ap.add_argument("--top", type=int, default=40, help="hot spots to list")
    ap.add_argument("--min-busy", type=int, default=3, help="busy looks needed")
    ap.add_argument("--off-grid", action="store_true", help="only those off the band plan's channels")
    ap.add_argument("--grid-hz", type=float, default=3000, help="off-grid means farther than this from a channel")
    a = ap.parse_args(argv)
    path = os.path.join(a.data_dir or paths.data_dir(), "activity_map.npz")
    if not os.path.exists(path):
        sys.exit(f"no activity map at {path}: run the scanner first")
    m = ActivityMap(path)
    s = m.summary()
    print(f"{s['mhz_seen']} MHz seen in {s['looks']:,} cell looks; {s['cells_busy']:,} cells busy at least once")
    rows = []
    for h in m.hot_spots(min_busy=a.min_busy, max_occupancy=1.0):
        g, d = nearest_channel(h["f"])
        off = d > a.grid_hz
        if a.off_grid and not off:
            continue
        rows.append((h, g, d, off))
    print(f"\n| MHz | Busy / looks | Occupancy | Peak dB | Width kHz | Last busy | Grid |")
    print("|---|---|---|---|---|---|---|")
    for h, g, d, off in rows[:a.top]:
        last = dt.datetime.fromtimestamp(h["last"]).strftime("%m-%d %H:%M") if h["last"] else ""
        grid = f"off grid ({d / 1e3:.1f} kHz from {g / 1e6:.4f})" if off else f"{g / 1e6:.4f}"
        print(f"| {h['f'] / 1e6:.4f} | {h['busy']} / {h['looks']} | {100 * h['occupancy']:.1f}% "
              f"| {h['peak']:.0f} | {h['width'] / 1e3:.1f} | {last} | {grid} |")
    print(f"\n{len(rows)} hot spots listed of {len(m.hot_spots(min_busy=a.min_busy, max_occupancy=1.0))}"
          f" (occupancy over 90% marks a steady carrier or a spur)")


if __name__ == "__main__":
    main()
