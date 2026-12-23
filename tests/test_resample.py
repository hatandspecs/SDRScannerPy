"""Streaming rational resampling. No hardware.

    cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python -m pytest -q tests/test_resample.py
"""
import numpy as np
import pytest

from resample import Resampler


def tone(fs, f, n, phase=0.0):
    return np.exp(1j * (2 * np.pi * f * np.arange(n) / fs + phase)).astype(np.complex64)


def run(r, x, sizes):
    out, i = [], 0
    for k in sizes:
        out.append(r.process(x[i:i + k]))
        i += k
    out.append(r.process(x[i:]))
    return np.concatenate(out)


@pytest.mark.parametrize("fs_in,fs_out", [(2_400_000, 250_000), (2_048_000, 250_000),
                                           (8_000_000, 250_000), (250_000, 25_000),
                                           (1_000_000, 1_200_000)])
def test_blocks_give_exactly_the_whole_stream_result(fs_in, fs_out):
    rng = np.random.default_rng(1)
    n = fs_in // 10
    x = (rng.standard_normal(n) + 1j * rng.standard_normal(n)).astype(np.complex64)
    whole = Resampler(fs_in, fs_out).process(x)
    sizes = rng.integers(1, 20_000, 40)
    sizes = sizes[np.cumsum(sizes) < n]
    pieces = run(Resampler(fs_in, fs_out), x, sizes)
    assert len(pieces) == len(whole)
    np.testing.assert_allclose(pieces, whole, rtol=0, atol=1e-4)


def test_output_count_tracks_the_ratio():
    r = Resampler(2_400_000, 250_000)
    total_in = total_out = 0
    for _ in range(50):
        total_out += len(r.process(np.zeros(16_384, np.complex64)))
        total_in += 16_384
        assert abs(total_out - total_in * 250_000 / 2_400_000) <= 1


@pytest.mark.parametrize("f", [0, 40_000, 62_500, -62_500, 90_000])
def test_a_tone_keeps_its_frequency_and_level(f):
    # 62.5 kHz is where the scanner puts a channel (LOCK_OFFSET_HZ).
    fs_in, fs_out = 2_400_000, 250_000
    y = Resampler(fs_in, fs_out).process(tone(fs_in, f, fs_in // 2))
    y = y[len(y) // 4:]                                   # past the filter's start-up
    spec = np.abs(np.fft.fft(y * np.hanning(len(y))))
    peak = np.fft.fftfreq(len(y), 1 / fs_out)[np.argmax(spec)]
    assert abs(peak - f) < 2 * fs_out / len(y)
    assert abs(np.sqrt(np.mean(np.abs(y) ** 2)) - 1) < 0.02   # passband gain 1


def test_a_tone_outside_the_new_band_is_removed():
    fs_in, fs_out = 2_400_000, 250_000
    # 500 kHz would alias to 0 Hz at 250 kS/s and 160 kHz to -90 kHz;
    # both must be filtered first.
    for f in (500_000, 160_000):
        y = Resampler(fs_in, fs_out).process(tone(fs_in, f, fs_in // 2))
        y = y[len(y) // 4:]
        assert 20 * np.log10(np.sqrt(np.mean(np.abs(y) ** 2)) + 1e-12) < -50, f


def test_ratio_is_reduced():
    r = Resampler(2_400_000, 250_000)
    assert (r.up, r.down) == (5, 48)
    r = Resampler(8_000_000, 250_000)
    assert (r.up, r.down) == (1, 32)
