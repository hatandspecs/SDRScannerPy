# How SDRScannerPy works

The sweep, the listening chain, the signal checks and the DSP, with
the measurements behind the thresholds. The [user guide](user-guide.md)
covers using it.

## How it works

**Sweeping.** The RSPduo sees 8 MHz at once, so the checked groups are
cut into tuner positions 7 MHz apart, visited in frequency order. At
each position the scanner takes 8 ms of samples at 8 MS/s, estimates the
spectrum with `scipy.signal.welch`, and compares every channel with the
noise floor. It stops on the next channel above its group's squelch in
the scan direction, past a cursor at the last frequency it was on.
With *Strongest first* it stops on the strongest hit in the look
instead, then visits the weaker hits it went past before the cursor
moves on (`served` and `pending` in `scanner.py`), so a strong channel
cannot hold the scan in one window. In 3 h 14 min on the RSPduo on
2026-12-23 (1,496 stops) the longest stretch with every stop inside
7 MHz was 3.5 minutes.

**Wide signals.** A digital TV channel or a wideband data carrier fills
a megahertz or more evenly, and every narrow FM channel inside it reads
above the squelch. `wide_spans` cuts each look into 50 kHz blocks and
takes the median power of each, so a narrow carrier at a block edge
cannot fake a wide signal; a run of blocks at least 1 MHz long, every one
6 dB or more above the floor, is a wide signal. Channels inside it, or
within 12.5 kHz of its edges, are not stopped on, and the span is
remembered for 120 s of radio time, joined across the DC mask. It shows
as a violet bar along the top of the activity strip. Before the check,
the scanner stopped on UHF T-band TV channels channel by channel at
about 15 dB; on 2026-12-24 with T-band checked it passed over them twice
and Heard held no stop on a TV carrier. *Wide signal* on the signal
chain turns it off.

**The activity map.** The same spectrum covers far more than the
channels being checked, so every look also goes into an activity map
(`activity.py`): the window, less the DC mask and the edges, is cut into
2.5 kHz cells, and each cell keeps how many looks covered it, how many
found it at least the squelch above the floor, its strongest level, and
when it was last busy. The map is saved beside Heard (`activity_map.npz`)
and builds up across runs. Every 30 s the scanner reads it for **hot
spots**: runs of busy cells, busy on at least 3 looks but no more than
90% of them (steady carriers and the receiver's own spurs are busy on
nearly every look). A hot spot more than 3 kHz from every band-plan
channel, above 30 MHz, inside a checked group or outside every group,
becomes a **found channel** at its busy-weighted center, rounded to
500 Hz: it is measured on each look like the plan's channels and
stopped on like them, and Heard names its group *Found by the activity
map*. At most 40 are kept, the busiest first. This is coarse-to-fine
discovery without extra radio time: the coarse view is the whole window
on every look, the fine one the lock on a single channel.

**Priority channels.** A program pick can be marked priority. In
*Discovery + priority* and in *Program*, `plan_looks` groups the
priority picks into as few tuner positions as it can, each pick at
least 12.5 kHz clear of its position's DC mask (29 picks took 4
positions on one antenna on 2026-12-23). While sweeping, the scanner
looks at those positions every 2 s. While holding a stop, picks inside
the held window are watched on samples it is already reading; picks
outside it get a quick look there and back on the same antenna, a gap
of a few tens of milliseconds in the audio, and never during a digital
stop, where dsd-neo would lose its sync. An active pick takes over at
the held channel's next pause (the default) or at once. A typed,
stepped, sought or held stop is never taken over, and neither is
another priority stop. A pick's tone or access code still decides its
own stop, so a priority repeater keyed by a different user's tone is
passed over as *not in the program*. A missed call leaves no record, so
the count of takeovers shows the mechanism works, not how many calls it
missed: on 2026-12-23, 30 takeovers in 3 h 14 min, each followed by a
stop on the pick, and 188 priority stops on 12 picks, 27% of the
receiver's time.

**Mixed channels.** A pick marked both digital and analog (a System
Fusion repeater in automatic mode) starts as analog and goes to dsd-neo
when a check sees digital. It turns back to analog once dsd-neo has
decoded no voice and logged no sync for a second and the channel reads
as FM voice for half a second. The sync condition was added on
2026-12-24: a DMR repeater's idle frames after a call read as quieted
FM, so a held DMR pick marked mixed turned analog after every call and
played the data as hash. A stop that begins while Hold is on is held
too.

**Decoded calls.** A call dsd-neo records that is shorter than 0.5 s or
never above 200 in its 16-bit samples is deleted (`audible_call`), and
a stop whose calls were all such counts as no voice decoded. Of 89
calls recorded overnight on 2026-12-22, 61 were voice by ear and most
of the rest were fragments under half a second.

**Listening.** The radio stays at 8 MS/s. The channel is cut out in
software by `demod.Channelizer` (two `scipy.signal.upfirdn` stages, /8
then /4) to 250 kHz, with the channel 62.5 kHz off center (1 MS/s and
150 kHz for broadcast FM), and `demod.ChannelDemod` produces 25 kHz
audio in NFM, AM, WFM, LSB or USB. Sideband uses a complex band-pass
(−3000 to −300 Hz for LSB, at least 61 dB rejection of the other side)
and a slow AGC; detection measures the sideband itself, since there is
no carrier. Keeping the sample rate fixed is deliberate: changing it on
every stop made the SDRplay API service stop responding.

**Reading.** A reader thread drains the driver into a queue capped at
0.5 s, so the driver's buffer (about 65 ms at 8 MS/s) never fills while
the scanner is busy. It reads 16384 samples (2 ms) at a time: a retune
clears the queue and discards the read in flight, which at 65536 was up
to 8 ms thrown away per position.

**Retuning ahead.** Once a position's samples are in, the radio is
retuned to the next position before the first is analyzed, so the
analysis (about 12 ms) overlaps the next position's settling; on a hit
the radio is tuned back. After a retune `SETTLE_S` (10 ms) of samples
is discarded; the radio measured settled within 5 ms every time.
`tests/test_live.py` prints how long `setFrequency` blocks (median 17 ms, in
the driver, and the largest cost left), how long until the first new
block, and the settle time. Together these took the 18-position sweep
from 1.34 s to about 0.8 s on the radio. Dropped samples are counted as listening or sweeping and
shown on the page.

**Spill.** A strong station shows up on the channels beside it. Every
group's channels in view are measured, checked or not, and a hit counts
only where the signal peaks (within 10 kHz) and only if no channel
within 30 kHz is 20 dB or more stronger. In the simulator a strong NFM
station reads 62 to 65 dB above the next 12.5 kHz channel, so this
removes spill and still keeps two real stations of similar strength on
adjacent channels. Measuring unchecked channels is what stops a strong
NOAA station, unchecked, from stopping the scan on VHF high's 162.3875.

**Noise squelch and P25 detection** (`quality.py`). Power above the
noise floor cannot tell a voice from static, a signal too weak to hear,
or a digital channel; on 2026-12-19 most of the scanner's bad stops
passed a 10 dB squelch, and P25 control channels read up to 30 dB. Both
checks look at the FM discriminator output of the held channel at
25 kHz over the last half second, and run on narrow FM channels the
scanner finds, never on one typed or stepped to.

- **Before the audio plays.** A found channel is checked for its first
  half second, its audio held back meanwhile ("checking the signal" on
  the readout) and then played in full. A failing channel is released
  without a sound of it reaching the speaker.
- **Noise squelch.** A carrier quiets the discriminator: noise between
  5 and 10 kHz falls as the signal rises, talking or not. With no
  signal it sits at 67.6 dB re 1 Hz rms, set by the channel filter. A
  channel is noise unless that band is under 58 dB. Released at the
  start, it and every channel within 10 kHz (which carry the same
  noise) are left for 60 s ("no FM quieting (noise or digital)");
  later in a transmission it mutes the channel, and the hang time ends
  the stop. Measuring the absolute level rather than its ratio to the
  voice band keeps pauses in a conversation open.
- **P25.** Phase 1 (C4FM) is four-level FSK at 4800 symbols/s, ±600 and
  ±1800 Hz. Its discriminator output is a flat band ending sharply at
  2.4 kHz, steady in level, about 1.1 to 1.5 kHz rms, with the low
  kurtosis of four equally likely levels; every one of those must hold
  (`P25_RULES`). Detected at the start, or twice running later, the
  channel is released ("P25 digital") and left for 10 minutes, since a
  control channel never stops.

Measured on the radio, 2026-12-19, from 111 scanner stops and 3 s on
each of 32 hand-skipped frequencies:

| Recording | 5–10 kHz noise (dB) | P25 rule |
|---|---|---|
| Pure noise | 67.1 to 68.3 | never |
| Weak or noise-like stops | 58 to 63 | never |
| FM voice (146.43 MHz), pauses included | 33 to 43 | never |
| P25 control channels (7) | 35 and 52 (the two measured) | 91 to 100 % of half-second windows |

The seven P25 channels were trunked control and voice channels on VHF
and UHF. Strong digital that is not P25 (DMR, 6.25 kHz NXDN-like
signals) fails the noise squelch instead, since it never quiets the
discriminator; with decoding on, a stop that fails it at 20 dB or more
above the floor goes to dsd-neo for a 3 s look before being treated as
noise. Each check costs about 5 ms per 100 ms. AM
and sideband are not checked.

**Tone squelch** (`tones.py`). Many repeaters and business channels key
with a subaudible CTCSS tone, one of 50 from 67.0 to 254.1 Hz, so a
shared frequency can carry several users told apart only by tone. On
every narrow FM stop the discriminator output is filtered to 300 Hz,
decimated to 1 kHz, and each of the 50 tones measured by the Goertzel
algorithm over the last second; a tone 15 dB above the median of
60-260 Hz is reported. The tone shows under the signal level on the Now
panel and in Heard, where *Group by channel* lists a frequency once per
tone. A discovery scan stops on any tone. On a running program's stop
the tone is one of the readings `program.decide` waits for: a pick with
a tone plays only once that tone is seen (one frequency may be picked
once per tone; any of their tones admits it, and the stop is credited to
the pick whose tone it carried), and another tone ("not in the program:
analog, 123.0 Hz") or none within 1.5 s ("not in the program: analog,
no tone") leaves the channel for 30 s. A skip of one tone passes that
tone over whatever the picks say. A typed frequency or a seek ignores pick tones. The first tone
reading takes one second, so such a pick plays about a second late, none
of the audio lost. DCS (digital codes) is not detected. Tone filters on
discovery (*only this tone*) were removed on 2026-12-22: they were an
include filter in a chain of exclude filters, and what they did is a
program's job.

**The radio's own signals.** The DC spike at the tuned center is avoided
twice: each position ignores 150 kHz around its center, and alternate
sweeps shift by 400 kHz. A group narrow enough for one position is
centered in it, which keeps the tuner in that group's preselector filter.
Every harmonic of the 24 MHz reference clock that lands on a channel is
on the default skip list (120.000 MHz held the scanner on its first live
run). In the two "until the signal stops" settings, a carrier 18 dB or
more above the noise with no audio for 10 s is released and skipped for
60 s.

**Bias-T and notches** are forced off when the radio opens.

## Signal processing and dependencies

All demodulation is NumPy and `scipy.signal`, written out in
`sdrscannerpy/demod.py`. No SDR framework does any of it.

| Package | Used for |
|---|---|
| SoapySDR (with SoapySDRPlay3 and the SDRplay API) | Opening the RSPduo and streaming complex IQ as `CF32` (complex float32) |
| NumPy | Mixing (complex oscillator multiply), the FM discriminator, the AM envelope, the SSB AGC, levels and statistics |
| `scipy.signal` | Filter design (`firwin`, `butter`), filtering with state kept across blocks (`lfilter`, `sosfilt`), polyphase decimation (`upfirdn`), the sweep spectrum (`welch`), resampling for the classifier (`resample_poly`) |
| aiohttp | The scanner's web server and WebSocket |
| Web Audio API (the browser) | Playing the scanner's audio: 16-bit PCM at 25 kHz over the WebSocket, queued as `AudioBuffer`s |
| `ai-edge-litert` | Experimental only: running YAMNet |

### Channel selection

`demod.Channelizer` takes the 8 MS/s sweep stream and produces what the
radio would give if it were tuned to the channel at the listening rate:

1. Mix by a complex oscillator (precomputed per block length,
   complex64) so the channel sits at the listening offset.
2. Decimate in `scipy.signal.upfirdn` stages, each with a `firwin`
   low-pass of 10 × d + 1 taps and a history buffer carried between
   blocks:
   - NFM, AM, LSB, USB: /8 to 1 MS/s (81 taps, 300 kHz cutoff), then /4
     to 250 kHz (41 taps, 100 kHz cutoff), channel at +62.5 kHz.
   - WFM: one /8 stage to 1 MS/s (81 taps, 400 kHz cutoff), channel at
     +150 kHz.

`demod.ChannelDemod` then mixes the channel to 0 Hz and low-passes it
with a `firwin` FIR (8 kHz cutoff for NFM, 5 kHz for AM and sideband,
100 kHz for WFM) applied by `lfilter`, decimating to 25 kHz (250 kHz for
WFM).

### Per mode

| Mode | Detector (NumPy) | After detection (`scipy.signal`) |
|---|---|---|
| NFM | Phase change per sample, `angle(x[n] · conj(x[n−1]))`, scaled so 5 kHz deviation is 1.0 | 300–3000 Hz Butterworth band-pass (`butter` order 4, `sosfilt`), which also removes CTCSS tones and DC |
| AM | Envelope `abs(x)`, divided by a running mean of itself, minus 1 (removes the carrier and levels the audio) | The same 300–3000 Hz band-pass |
| LSB / USB | 129-tap complex FIR: a 1350 Hz `firwin` low-pass shifted to −1650 Hz (LSB) or +1650 Hz (USB), passing −3000 to −300 Hz or +300 to +3000 Hz at −6 dB at the band edges, with at least 61 dB rejection of the other sideband from 300 to 3000 Hz; the real part is the audio | Slow AGC (fast attack, slow release, since there is no carrier to set the level), then the 300–3000 Hz band-pass |
| WFM | Phase change per sample at 250 kHz, scaled so 75 kHz deviation is 1.0 | 75 µs de-emphasis (one-pole IIR, `lfilter`), 101-tap 11 kHz `firwin` low-pass, decimate /10 to 25 kHz mono |

Every filter keeps its state between blocks, so the audio does not
depend on where the stream is cut into blocks. Sideband is detected
without a beat-frequency oscillator, so a station off frequency by a few
hundred hertz sounds high or low in pitch, as on any SSB receiver
without a clarifier.

### Detection while sweeping

`scipy.signal.welch` over 8 ms at 8 MS/s: Hann-windowed segments of
8192 points (977 Hz per bin), no overlap, two-sided. A channel's level
is its mean power in dB against the median bin of the 8 MHz window,
which stands in for the noise floor. For sideband channels the power is
measured over the sideband itself, not the channel center.

A hit must be the strongest channel within 10 kHz (2 kHz for sideband,
where one station lights the 1 kHz channels within about 1.5 kHz of its
dial and stations sit a few kHz apart). The same 977 Hz bins place a
sideband stop to about 1 kHz of the station's dial, which is enough to
make voice sound high or low. Selecting the 100 Hz digit of the
frequency and stepping it with the arrow keys retunes by hand.

**Filter edges.** The RSPduo switches front-end filters at 2, 12 and 30
MHz (and higher), chosen by the tuned center. Below 30 MHz a tuner
position never reaches across one: from a center at 4 MHz, 160 m would
be heard through the 2-12 MHz filter. `FILTER_EDGES_HZ` in
`scanner.py` lists them; above 30 MHz the plan is unchanged.
