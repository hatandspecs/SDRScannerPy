"""Streaming rational resampling, for radios whose rate is not a whole
multiple of the channel rate.

The RSPduo sweeps at 8 MS/s, and `demod.Channelizer` reaches 250 kS/s by
whole-number decimation (32). An RTL-SDR runs at about 2.4 MS/s: 2.4 MS/s
to 250 kS/s is 5/48. `Resampler` does any p/q block by block, and the
output is exactly what one call over the whole stream would give, so
block boundaries leave no trace.

    r = Resampler(2_400_000, 250_000)      # up 5, down 48
    y = r.process(x)                       # any block length

How: scipy.signal.upfirdn (polyphase) on each block plus a tail of the
input before it. upfirdn's output k sits at upsampled index k * down from
the start of what it is given, so each call starts at an input index that
is a multiple of `down`; then output k is stream output
start * up / down + k, on the same grid every time. Only outputs whose
inputs have all arrived are returned; the filter is causal, so the output
lags by half its length (`delay_s`).
"""
from math import gcd

import numpy as np
from scipy import signal


class Resampler:
    def __init__(self, fs_in, fs_out, taps_per_phase=16, cutoff=0.45):
        g = gcd(int(fs_in), int(fs_out))
        self.up, self.down = int(fs_out) // g, int(fs_in) // g
        self.fs_in, self.fs_out = fs_in, fs_out
        # Complex samples: the output holds -fs_out/2 to +fs_out/2, so the
        # low-pass edge is `cutoff` x the lower of the two rates, two-sided
        # (0.45 -> +/-112.5 kHz at 250 kS/s, as demod.Channelizer's last
        # stage). Designed at the upsampled rate; gain `up` makes up for
        # the zeros upsampling puts in.
        n = taps_per_phase * max(self.up, self.down) | 1
        edge_hz = cutoff * min(fs_in, fs_out)
        self.taps = signal.firwin(n, edge_hz, fs=fs_in * self.up) * self.up
        self.delay_s = (n - 1) / 2 / (fs_in * self.up)
        # Input kept from block to block: the filter's span at the input
        # rate, plus up to `down` more to reach a multiple of `down`.
        self.keep = -(-(n - 1) // self.up) + self.down + 1
        self.tail = None
        self.consumed = 0           # input samples seen
        self.produced = 0           # output samples returned

    def process(self, x):
        x = np.asarray(x)
        if self.tail is None:       # the stream is taken to start after zeros
            self.tail = np.zeros(self.keep, dtype=np.result_type(x.dtype, np.float32))
        data = np.concatenate((self.tail, x))
        data_start = self.consumed - len(self.tail)        # stream index of data[0]
        self.consumed += len(x)
        n = len(self.taps)
        # The earliest input the next output needs, then down to a multiple
        # of `down` (never before the data we hold).
        need = (self.produced * self.down - (n - 1)) // self.up
        start = max(need // self.down * self.down, -(-data_start // self.down) * self.down)
        y = signal.upfirdn(self.taps, data[start - data_start:], up=self.up, down=self.down)
        m0 = start * self.up // self.down                  # stream output index of y[0]
        # Outputs whose every input has arrived: floor(m * down / up) <= consumed - 1.
        m_end = (self.consumed * self.up - 1) // self.down + 1
        out = y[self.produced - m0:m_end - m0]
        self.produced += len(out)
        self.tail = data[-self.keep:]
        return out.astype(np.result_type(x.dtype, np.float32), copy=False)
