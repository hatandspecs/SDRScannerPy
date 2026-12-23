"""Activity map: what the sweep has seen, kept across sweeps and runs.

Every look at a tuner position already computes the spectrum of the whole
captured window (8 MHz on the RSPduo). The sweep itself only compares the
band plan's channels with the noise floor; this map keeps everything else
the look saw, so activity between channels or outside every group is not
thrown away.

The spectrum is divided into cells CELL_HZ wide. For each cell the map
counts how many looks covered it and how many found it busy (at least
`busy_db` above the window's noise floor), and keeps the strongest level
seen, the sum of levels when busy, and the wall-clock time it was last
busy. The cell counts are the evidence; `hot_spots()` is one reading of
them, and the scanner decides what to do with it.

Memory is fixed: one entry per cell from LO_HZ to HI_HZ (about 13 MB).
`save()` writes a compressed .npz; `load()` reads one back, so the map
builds up over many sessions.
"""

import os
import time

import numpy as np

CELL_HZ = 2_500
LO_HZ = 0
HI_HZ = 1_400_000_000
N_CELLS = (HI_HZ - LO_HZ) // CELL_HZ


class ActivityMap:
    def __init__(self, path=None):
        self.path = path
        self.looks = np.zeros(N_CELLS, np.uint32)
        self.busy = np.zeros(N_CELLS, np.uint32)
        self.peak = np.full(N_CELLS, -np.inf, np.float32)
        self.level_sum = np.zeros(N_CELLS, np.float32)   # dB above floor, when busy
        self.last_busy = np.zeros(N_CELLS, np.float64)   # epoch seconds, 0 never
        self.saved_at = time.monotonic()
        if path and os.path.exists(path):
            self.load()

    # -- recording --------------------------------------------------------

    def observe(self, freqs, psd, center, busy_db, mask_hz, usable_hz, when=None):
        """One look: `freqs` (Hz, ascending) and `psd` from the sweep's
        spectrum of a window tuned to `center`. Bins within `mask_hz` of the
        center (the DC hump) or beyond `usable_hz` from it are left out.
        Returns the indexes of the cells found busy."""
        off = np.abs(freqs - center)
        sel = (off > mask_hz) & (off <= usable_hz) & (freqs >= LO_HZ) & (freqs < HI_HZ)
        if not sel.any():
            return np.array([], np.int64)
        f, p = freqs[sel], psd[sel]
        floor = np.median(p) + 1e-30
        db = 10 * np.log10(p / floor + 1e-30)
        cell = ((f - LO_HZ) // CELL_HZ).astype(np.int64)
        # Bins are in frequency order, so each cell's bins are a run: take
        # the strongest bin of each run. The DC mask splits the window in
        # two, which only starts one more run.
        starts = np.flatnonzero(np.r_[True, cell[1:] != cell[:-1]])
        cells = cell[starts]
        level = np.maximum.reduceat(db, starts)
        self.looks[cells] += 1
        self.peak[cells] = np.maximum(self.peak[cells], level)
        hit = level >= busy_db
        busy = cells[hit]
        self.busy[busy] += 1
        self.level_sum[busy] += level[hit]
        self.last_busy[busy] = time.time() if when is None else when
        return busy

    # -- reading ----------------------------------------------------------

    @staticmethod
    def cell_hz(i):
        """Center frequency of cell i, in Hz."""
        return LO_HZ + (np.asarray(i) + 0.5) * CELL_HZ

    def strip(self, lo_hz, hi_hz, n=280, now=None):
        """The span lo_hz..hi_hz in n bins, for the page's activity strip:
        per bin, the largest share of looks found busy (occ, 0-1) and the
        seconds since any of its cells was last busy (age; None never)."""
        i0 = max(0, int((lo_hz - LO_HZ) // CELL_HZ))
        i1 = min(N_CELLS, int((hi_hz - LO_HZ) // CELL_HZ) + 1)
        now = time.time() if now is None else now
        occ, age = [], []
        if i1 <= i0:
            return dict(lo=lo_hz, hi=hi_hz, occ=occ, age=age)
        edges = np.linspace(i0, i1, n + 1).astype(np.int64)
        o = self.occupancy(np.arange(i0, i1))
        last = self.last_busy[i0:i1]
        for a, b in zip(edges[:-1] - i0, edges[1:] - i0):
            b = max(b, a + 1)
            occ.append(round(float(o[a:b].max()), 3))
            t = float(last[a:b].max())
            age.append(round(now - t) if t > 0 else None)
        return dict(lo=lo_hz, hi=hi_hz, occ=occ, age=age)

    def occupancy(self, i):
        looks = self.looks[i].astype(float)
        return np.divide(self.busy[i], looks, out=np.zeros_like(looks), where=looks > 0)

    def hot_spots(self, min_busy=3, max_occupancy=0.9, max_gap=1):
        """Clusters of busy cells, strongest evidence first.

        A signal wider than one cell lights several in a row; cells within
        `max_gap` empty cells of each other form one cluster. A cluster
        counts once it has been busy on at least `min_busy` looks.
        Clusters busy on more than `max_occupancy` of their looks are left
        out: those are steady carriers and the receiver's own spurs, which
        the skip list and the steady-carrier rule deal with.

        Returns dicts: f (Hz, the busy-weighted center), busy (looks on
        which its busiest cell was busy), looks, occupancy, peak (dB above
        the floor), width (Hz), last (epoch seconds)."""
        idx = np.flatnonzero(self.busy > 0)
        if not len(idx):
            return []
        breaks = np.flatnonzero(np.diff(idx) > max_gap + 1) + 1
        out = []
        for run in np.split(idx, breaks):
            w = self.busy[run].astype(float)
            top = run[np.argmax(w)]
            busy = int(self.busy[top])
            looks = int(self.looks[top])
            occ = busy / looks if looks else 0.0
            if busy < min_busy or occ > max_occupancy:
                continue
            out.append(dict(f=float(np.average(self.cell_hz(run), weights=w)),
                            busy=busy, looks=looks, occupancy=round(occ, 4),
                            peak=round(float(self.peak[run].max()), 1),
                            width=int((run[-1] - run[0] + 1) * CELL_HZ),
                            last=float(self.last_busy[run].max())))
        out.sort(key=lambda h: (-h["busy"], -h["peak"]))
        return out

    def summary(self):
        seen = self.looks > 0
        return dict(cells_seen=int(seen.sum()), cells_busy=int((self.busy > 0).sum()),
                    mhz_seen=round(int(seen.sum()) * CELL_HZ / 1e6, 1),
                    looks=int(self.looks.sum()))

    # -- keeping ----------------------------------------------------------

    def save(self, every_s=0.0):
        """Write the map, at most once per `every_s` seconds."""
        if not self.path or time.monotonic() - self.saved_at < every_s:
            return False
        tmp = self.path + ".tmp.npz"
        np.savez_compressed(tmp, cell_hz=CELL_HZ, lo_hz=LO_HZ, looks=self.looks,
                            busy=self.busy, peak=self.peak, level_sum=self.level_sum,
                            last_busy=self.last_busy)
        os.replace(tmp, self.path)
        self.saved_at = time.monotonic()
        return True

    def load(self):
        try:
            z = np.load(self.path)
            if int(z["cell_hz"]) != CELL_HZ or int(z["lo_hz"]) != LO_HZ \
                    or len(z["looks"]) != N_CELLS:
                return False                    # another layout: start afresh
            self.looks, self.busy = z["looks"].copy(), z["busy"].copy()
            self.peak, self.level_sum = z["peak"].copy(), z["level_sum"].copy()
            self.last_busy = z["last_busy"].copy()
            return True
        except (OSError, ValueError, KeyError):
            return False                        # damaged: start afresh

    def reset(self):
        for a in (self.looks, self.busy, self.level_sum, self.last_busy):
            a[:] = 0
        self.peak[:] = -np.inf
