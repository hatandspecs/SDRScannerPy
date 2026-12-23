"""CTCSS tone detection for narrow FM: which sub-audible tone, if any, a
transmission carries.

Repeaters and shared two-way channels key on a tone between 67 and 254 Hz
sent under the voice; a scanner with tone squelch opens only on the
expected one, so one repeater is heard and not the others on the
frequency. The demodulator's audio is band-passed from 300 Hz, which
removes the tone, so this works from the channel itself (`ChannelDemod.bb`,
complex baseband at 25 kHz):

    discriminator -> low-pass 300 Hz -> 1 kHz -> last 1 s
    -> power at each of the 50 standard tones (Goertzel, Hann window)

The closest standard tones are 2.3 Hz apart (67.0 and 69.3), so one second
is about the shortest window that separates them. The strongest tone counts
only when it stands TONE_DB above the band's median level from 60 to
260 Hz, which is where voice that leaks below 300 Hz lands.

Cost (2026-12-20): push about 0.3 ms per 50 ms block, tone() about 4 ms,
so ask every few blocks rather than every one. DCS (digital code
squelch) is not covered here.
"""
import numpy as np
from scipy import signal

# The 50 EIA/TIA standard CTCSS tones, Hz.
CTCSS_HZ = (67.0, 69.3, 71.9, 74.4, 77.0, 79.7, 82.5, 85.4, 88.5, 91.5,
            94.8, 97.4, 100.0, 103.5, 107.2, 110.9, 114.8, 118.8, 123.0, 127.3,
            131.8, 136.5, 141.3, 146.2, 151.4, 156.7, 159.8, 162.2, 165.5, 167.9,
            171.3, 173.8, 177.3, 179.9, 183.5, 186.2, 189.9, 192.8, 196.6, 199.5,
            203.5, 206.5, 210.7, 218.1, 225.7, 229.1, 233.6, 241.8, 250.3, 254.1)
TONE_FS = 1000          # Hz, after decimation
WINDOW_S = 1.0          # the analysis length
# How far above the 60-260 Hz median a tone must stand. On noise alone the
# strongest of 50 exponentially distributed tone powers passes 10 dB about
# 5% of the time, too often for a check made every block; 15 dB is about
# one in a billion. A real tone, sent at about 500 Hz deviation, clears it
# by far.
TONE_DB = 15.0


class ToneDetector:
    """Feed it the channel block by block; ask it for the tone.

        det = ToneDetector(25_000)
        det.push(demod.bb)          # every block
        det.tone()                  # (hz, db) or None; None until 1 s is in
    """

    def __init__(self, fs):
        if fs % TONE_FS:
            raise ValueError(f"{fs} is not a multiple of {TONE_FS}")
        self.fs = fs
        self.decim = fs // TONE_FS
        self.sos = signal.butter(6, 300, fs=fs, output="sos")
        self.zi = np.zeros((self.sos.shape[0], 2))
        self.skip = 0
        self.prev = None
        self.n = int(WINDOW_S * TONE_FS)
        self.buf = np.zeros(self.n)
        self.filled = 0
        t = np.arange(self.n) / TONE_FS
        win = np.hanning(self.n)
        # One row per standard tone: a windowed complex exponential, so the
        # power at each tone is |rows @ x|^2 (Goertzel, as a matrix).
        self.rows = win * np.exp(-2j * np.pi * np.outer(CTCSS_HZ, t))
        fr = np.arange(60.0, 260.5, 0.5)
        self.band = win * np.exp(-2j * np.pi * np.outer(fr, t))

    def reset(self):
        self.zi[:] = 0
        self.skip, self.prev, self.filled = 0, None, 0

    def push(self, bb):
        """Add a block of complex baseband at fs."""
        if not len(bb):
            return
        y = bb if self.prev is None else np.concatenate(([self.prev], bb))
        self.prev = bb[-1]
        d = np.angle(y[1:] * np.conj(y[:-1])) * (self.fs / (2 * np.pi))   # Hz of deviation
        if len(d) < len(bb):
            d = np.concatenate(([0.0], d))           # first block: no sample before it
        d, self.zi = signal.sosfilt(self.sos, d, zi=self.zi)
        d = d[self.skip::self.decim]
        self.skip = (self.skip - len(bb)) % self.decim
        k = min(len(d), self.n)
        self.buf = np.roll(self.buf, -k)
        self.buf[-k:] = d[-k:]
        self.filled = min(self.n, self.filled + k)

    def levels(self):
        """Power at each standard tone and the band median, in dB."""
        x = self.buf - self.buf.mean()
        p = np.abs(self.rows @ x) ** 2 + 1e-12
        floor = np.median(np.abs(self.band @ x) ** 2) + 1e-12
        return 10 * np.log10(p), 10 * np.log10(floor)

    def tone(self):
        """(tone in Hz, dB above the band median), or None."""
        if self.filled < self.n:
            return None
        p, floor = self.levels()
        i = int(np.argmax(p))
        db = float(p[i] - floor)
        return (CTCSS_HZ[i], round(db, 1)) if db >= TONE_DB else None
