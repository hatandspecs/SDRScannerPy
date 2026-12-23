"""Static and steady-digital checks on a held NFM channel's audio. No
machine learning: two measures of the played audio and one of the
discriminator noise decide.

Measured on the recording scale (the WAV files: audio * 0.5), 25 kHz,
over the last WINDOW_S seconds of open audio:

- flatness: spectral flatness over 300 Hz to 3 kHz, Welch average of
  2048-sample Hann segments. 1 is white noise, 0 a pure tone.
- spread: standard deviation of the 100 ms frame levels, dB. Speech is
  bursty; static and a digital signal are steady.
- rms_db: level, dB re full scale.

Scored against the ear on 18 recordings from 2026-12-21 (16 sorted
by the listener, two of them speech), in 2 s windows:

| Heard as             | Flatness     | Spread        | rms        |
|----------------------|--------------|---------------|------------|
| Static (11)          | 0.65 to 0.96 | 0.2 to 1.9 dB | -42 to -20 |
| NXDN-like buzz (5)   | 0.37 to 0.61 | 0.1 to 1.0 dB | -18        |
| Speech (2)           | 0.15 to 0.78 | 4.0 to 14 dB  | -29 to -23 |

Spread alone separates speech from both; flatness then separates static
from digital. In 1 s windows a pause in speech read 0.74 / 0.4 dB, as
steady as static, so nothing is decided on less than WINDOW_S except a
transmission that ends sooner (MIN_S). Static also needs the noise
squelch's reading (quality.py) at STATIC_NOISE_DB or more, where one is
available: voice measured 33 to 43 dB, the static stops 46 to 57. That
keeps an unmodulated carrier, quiet and white, from counting as static,
and a P25 channel too: the simulator's P25 audio reads flatness 0.67, as
flat as static, but a P25 carrier quiets the discriminator. A steady tone
(flatness under TONE_FLAT; 0.0 for the simulator's 600 Hz test tone) is
neither, and is left alone: the real NXDN signals never read under 0.37.

The thresholds were set on the same 18 recordings they are scored on;
the next runs are the test of them. Every NFM stop's Heard entry carries
the three measures (flatness, spread, rms_db) so they can be re-scored.
"""

import numpy as np

from demod import AUDIO_RATE

WINDOW_S = 2.0
MIN_S = 1.0                     # least audio any verdict is made on
SCALE = 0.5                     # audio -> recording scale, as classify.py writes WAVs
SEG = 2048
FRAME = AUDIO_RATE // 10        # 100 ms
# Spread below this: static or digital, not speech. 2.0 on 2026-12-21 let
# a voice under static (a UHF channel, spread 1.95) be rejected unheard; static
# that night read 1.2 or less. Impulsive "rain on a tent" static (up to
# 1.9) may now play: a missed call costs more than a second of static.
STEADY_DB = 1.5
STATIC_FLAT = 0.63              # flatness at or above: static; below: digital
STATIC_NOISE_DB = 44.0
DIGITAL_RMS_DB = -22.0          # a digital signal fills the deviation: loud
TONE_FLAT = 0.3                 # below: a steady tone (a test tone, a tone-only carrier), not judged

_win = np.hanning(SEG)
_fq = np.fft.rfftfreq(SEG, 1 / AUDIO_RATE)
_band = (_fq >= 300) & (_fq <= 3000)


def measure(a):
    """flatness, spread (dB) and rms (dBFS) of recording-scale audio, or
    None if there is less than one segment."""
    a = np.asarray(a, dtype=float)
    if len(a) < max(SEG, FRAME):
        return None
    segs = [a[i:i + SEG] * _win for i in range(0, len(a) - SEG + 1, SEG)]
    p = np.mean(np.abs(np.fft.rfft(segs, axis=1)) ** 2, axis=0)[_band] + 1e-20
    flat = float(np.exp(np.mean(np.log(p))) / np.mean(p))
    n = len(a) // FRAME
    fe = np.mean(a[:n * FRAME].reshape(n, FRAME) ** 2, axis=1) + 1e-15
    spread = float(np.std(10 * np.log10(fe)))
    rms = float(20 * np.log10(np.sqrt(np.mean(a ** 2)) + 1e-12))
    return dict(flatness=round(flat, 3), spread=round(spread, 2), rms_db=round(rms, 1))


def verdict(m, noise_db=None):
    """"static", "digital" or None (worth hearing) for measure()'s result."""
    if m is None or m["spread"] >= STEADY_DB:
        return None
    if m["flatness"] >= STATIC_FLAT:
        if noise_db is not None and noise_db < STATIC_NOISE_DB:
            return None
        return "static"
    if m["flatness"] >= TONE_FLAT and m["rms_db"] >= DIGITAL_RMS_DB:
        return "digital"
    return None


class Features:
    """Open audio of one stop, kept for the checks and the Heard entry."""

    def __init__(self):
        self.parts = []
        self.n = 0                  # samples kept (the last WINDOW_S)
        self.total = 0              # samples seen over the stop
        self.fresh = 0              # samples since the last verdict
        self.whole = []             # a summary over the stop, up to 30 s
        self.whole_n = 0

    def push(self, audio):
        a = np.asarray(audio, dtype=float) * SCALE
        self.parts.append(a)
        self.n += len(a)
        self.total += len(a)
        self.fresh += len(a)
        keep = int(WINDOW_S * AUDIO_RATE)
        while self.n - len(self.parts[0]) >= keep:
            self.n -= len(self.parts.pop(0))
        if self.whole_n < 30 * AUDIO_RATE:
            self.whole.append(a)
            self.whole_n += len(a)

    def seconds(self):
        return self.total / AUDIO_RATE

    def window(self):
        a = np.concatenate(self.parts) if self.parts else np.zeros(0)
        return a[-int(WINDOW_S * AUDIO_RATE):]

    def check(self, noise_db=None):
        """(verdict, measures) over the last WINDOW_S of open audio."""
        self.fresh = 0
        m = measure(self.window())
        return verdict(m, noise_db), m

    def summary(self):
        """Measures over the stop's open audio (its first 30 s), for Heard."""
        if self.whole_n < MIN_S * AUDIO_RATE:
            return None
        return measure(np.concatenate(self.whole))
