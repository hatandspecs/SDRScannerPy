"""CTCSS detection on synthetic narrow FM at 25 kHz. No hardware.

    cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python -m pytest -q tests/test_tones.py
"""
import numpy as np
import pytest

from tones import CTCSS_HZ, TONE_DB, ToneDetector

FS = 25_000
BLOCK = FS // 20                         # 50 ms, as the scanner reads


def fm(seconds, tone_hz=None, tone_dev=500.0, voice=True, cnr_db=20.0, seed=0):
    """Complex baseband: a carrier frequency-modulated by an optional tone
    and band-limited "voice" (noise 300-3000 Hz, 3 kHz peak deviation),
    plus channel noise at cnr_db."""
    rng = np.random.default_rng(seed)
    n = int(seconds * FS)
    t = np.arange(n) / FS
    dev = np.zeros(n)
    if tone_hz:
        dev += tone_dev * np.sin(2 * np.pi * tone_hz * t)
    if voice:
        v = rng.standard_normal(n)
        spec = np.fft.rfft(v)
        f = np.fft.rfftfreq(n, 1 / FS)
        spec[(f < 300) | (f > 3000)] = 0
        v = np.fft.irfft(spec, n)
        # Speech comes and goes: syllables about 0.2 s long.
        v *= (np.sin(2 * np.pi * 2.5 * t) > 0)
        dev += 3000 * v / (np.abs(v).max() + 1e-12)
    x = np.exp(1j * 2 * np.pi * np.cumsum(dev) / FS)
    noise = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)
    return x + noise * 10 ** (-cnr_db / 20)


def detect(x):
    det = ToneDetector(FS)
    for i in range(0, len(x) - BLOCK + 1, BLOCK):
        det.push(x[i:i + BLOCK])
    return det.tone()


def test_the_table_is_the_50_standard_tones():
    assert len(CTCSS_HZ) == 50 == len(set(CTCSS_HZ))
    assert CTCSS_HZ[0] == 67.0 and CTCSS_HZ[-1] == 254.1
    assert list(CTCSS_HZ) == sorted(CTCSS_HZ)


@pytest.mark.parametrize("tone", CTCSS_HZ)
def test_every_standard_tone_is_named_under_voice(tone):
    got = detect(fm(1.5, tone, seed=int(tone * 10)))
    assert got is not None and got[0] == tone, got


def test_no_tone_means_none_with_voice_or_without():
    for seed in range(20):
        assert detect(fm(1.5, None, voice=True, seed=seed)) is None
        assert detect(fm(1.5, None, voice=False, seed=100 + seed)) is None


def test_static_alone_never_names_a_tone():
    rng = np.random.default_rng(7)
    for _ in range(20):
        n = (rng.standard_normal(2 * FS) + 1j * rng.standard_normal(2 * FS))
        assert detect(n) is None


def test_neighbors_2_3_hz_apart_are_told_apart():
    assert detect(fm(1.5, 67.0))[0] == 67.0
    assert detect(fm(1.5, 69.3))[0] == 69.3


def test_a_transmitter_off_by_half_a_percent_is_still_named():
    got = detect(fm(1.5, 100.0 * 1.005))
    assert got is not None and got[0] == 100.0, got


def test_weak_signal_and_low_deviation():
    # 10 dB carrier to noise in 25 kHz, tone at 300 Hz deviation.
    got = detect(fm(1.5, 123.0, tone_dev=300.0, cnr_db=10.0, seed=3))
    assert got is not None and got[0] == 123.0, got


def test_needs_a_full_second_first():
    det = ToneDetector(FS)
    x = fm(0.9, 100.0)
    for i in range(0, len(x) - BLOCK + 1, BLOCK):
        det.push(x[i:i + BLOCK])
    assert det.tone() is None


def test_the_tone_follows_a_change_after_a_second():
    det = ToneDetector(FS)
    for x in (fm(1.5, 88.5, seed=1), fm(1.5, 151.4, seed=2)):
        for i in range(0, len(x) - BLOCK + 1, BLOCK):
            det.push(x[i:i + BLOCK])
    assert det.tone()[0] == 151.4


def test_margin_is_wide_on_a_clean_tone():
    got = detect(fm(1.5, 100.0))
    assert got[1] > TONE_DB + 15, got
