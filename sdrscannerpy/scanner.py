"""Band scanner core: survey, evaluate, investigate, remember.

Survey (coarse). The RSPduo shows at most 8 MHz at once, so the checked
groups are cut into tuner positions ("windows") 7 MHz apart. At each
window the scanner takes about 8 ms of samples at 8 MS/s and estimates the
spectrum of the whole window with scipy.signal.welch (8 Hann-windowed
segments of 8192 points, 977 Hz per bin). Two things are read from that
one spectrum:

- every band-plan channel in the window, and every channel found by the
  activity map, is compared with the window's noise floor (the median
  bin); one more than the squelch setting above it is a hit, and the next
  hit in the scan direction that is not skipped is stopped on;
- every 2.5 kHz cell of the window, on the grid or not, is added to the
  activity map (activity.py): looks, busy looks, peak level, last heard.
  Clusters of busy cells off the band plan's channels become found
  channels (`_update_found`), scanned like the plan's own, so activity
  between channels or outside every group is not missed for want of a
  channel definition.

The radio's own DC offset makes a hump at the tuned center, so each
window ignores 150 kHz either side of its center. Alternate sweeps shift
every window by 400 kHz, so a channel hidden by the center on one sweep
is seen on the next.

Lock (fine). The radio keeps its 8 MS/s rate and, unless the channel sits
too near the center or the edge, its tuning: changing the rate on every
stop made the SDRplay service stop responding. The channel is cut out in
software (demod.Channelizer, to 250 kHz with the channel 62.5 kHz off
center) and demodulated to 25 kHz audio. Evaluation follows: the noise
squelch, the P25 check, CTCSS, and the experimental static, digital and
speech checks; digital channels may go to dsd-neo (trunk.py). The hold
mode decides how long the scanner stays, and the stop goes into Heard
with its measurements and the reason it ended.

Time is counted in samples read, not wall-clock time, so the simulator
runs the same logic faster than real time in tests.
"""

import collections
import contextlib
import json
import os
import queue
import threading
import time
import wave

import numpy as np
from scipy import signal

import bands as bands_mod
from bands import (BANDS, BY_ID, DEFAULT_ANTENNA, DEFAULT_LOCKOUTS, OVERLAY_CHANNELS, OWNER,
                   channel_map, contains, owns_range, _given_up)
from demod import AUDIO_RATE, ChannelDemod, Channelizer
import audiofeat
from activity import ActivityMap
import devices
import paths
import program as prog
from quality import Quality
from tones import CTCSS_HZ, ToneDetector

# The radio's numbers. These are the RSPduo's; use_profile() sets them
# for another radio (devices.py), once, before a Scanner is made.
PROFILE = devices.RSPDUO
SWEEP_FS = 8_000_000
SWEEP_BW = 8_000_000
USABLE_HZ = 3_500_000          # each side of the window center
DC_MASK_HZ = 150_000           # each side of the window center
SHIFT_HZ = 400_000             # window shift on alternate sweeps
SETTLE_S = 0.01                # discarded after a retune; measured max 5 ms (test_live)
NFFT = 8192
FRAMES = 8
LOCK_FS = 250_000
LOCK_BW = 200_000
LOCK_OFFSET_HZ = 62_500
# Per mode: (channel sample rate, channel offset) after the Channelizer.
# The radio stays at SWEEP_FS while locked; the channel is cut out of the
# 8 MHz in software. Switching the RSPduo's sample rate on every stop
# overloaded the SDRplay API service (ServiceNotResponding, 2026-12-19).
# A 200 kHz broadcast FM station does not fit at 250 kS/s, so WFM uses
# 1 MS/s with the station 150 kHz up, as the FM example in
# sdrplay-rspduo-fedora (python/fm_radio.py) does.
LOCK = {"NFM": (LOCK_FS, LOCK_OFFSET_HZ),
        "AM": (LOCK_FS, LOCK_OFFSET_HZ),
        "WFM": (1_000_000, 150_000),
        "LSB": (LOCK_FS, LOCK_OFFSET_HZ),
        "USB": (LOCK_FS, LOCK_OFFSET_HZ)}
LOCK_READ = SWEEP_FS // 20          # 50 ms; a multiple of every decimation
WATCH_S = 0.5                       # while holding, a look at the rest of the window this often
WATCH_LIST = 6                      # the most signals the page is told about
MANUAL_SHIFT_HZ = 1_000_000         # a typed frequency sits this far above the tuner
DET_HALF_HZ = {"NFM": 4_000, "AM": 3_000, "WFM": 75_000, "LSB": 1_350, "USB": 1_350}
# Where each mode's energy sits, from the channel frequency: a sideband
# signal has no carrier, only its audio 300 Hz to 3 kHz to one side.
DET_CENTER_HZ = {"LSB": -1_650, "USB": 1_650}
LOCKOUT_TOL_HZ = 3_000
HEARD_MAX = 5_000                 # Heard entries kept (and saved), newest first
# A mixed program pick held as digital turns back to analog after dsd-neo
# has been quiet this long and the channel has read as FM voice on this many
# 100 ms measures in a row.
MIXED_ANALOG_S = 1.0
MIXED_ANALOG_N = 5
# How to get dsd-neo, as the page and the log say it: from the AppImage, its
# own option; from a checkout, the fetch script (dsd_neo.py).
DSD_NEO_HOW = ("run SDRScannerPy-<arch>.AppImage --install-dsd-neo, which downloads it from "
               "dsd-neo's own release" if os.environ.get("APPIMAGE") else "run tools/fetch_dsd_neo.sh")
PROGRAM_FILE = "program.json"     # the scanner program's working copy, beside Heard
HEARD_ARCHIVE = "scanner_heard_archive.jsonl"   # older entries move here, never dropped
# Off-grid discovery (activity.py). A hot spot in the activity map farther
# than OFFGRID_HZ from every band-plan channel, busy on at least
# FOUND_MIN_BUSY looks but on no more than FOUND_MAX_OCC of them (steady
# carriers and the receiver's spurs stay out), becomes a found channel and
# is scanned like the plan's own: inside a checked group, or outside every
# group, above 30 MHz (HF is sideband and CW territory, with its own fine
# search). At most FOUND_MAX at once, the busiest first, re-read every
# FOUND_EVERY_S. The map is saved every ACTIVITY_SAVE_S and at power off.
ACTIVITY_FILE = "activity_map.npz"
OFFGRID_HZ = 3_000
FOUND_MIN_BUSY = 3
FOUND_MAX_OCC = 0.9
FOUND_MAX = 40
FOUND_EVERY_S = 30.0
# A hot spot's busiest cell wanders a kHz or two between reads: on an
# RTL-SDR, 2026-12-22, one weak noise source near 440.17 MHz became seven
# found channels from 440.166 to 440.1695, each starting its noise skips
# afresh, and was stopped on about 30 times in 10 minutes. A hot spot
# within FOUND_KEEP_HZ of a frequency found before keeps that frequency,
# so its skips and noise strikes carry over, and none is found within
# PEAK_HZ of a frequency being passed over.
FOUND_KEEP_HZ = 3_000
ACTIVITY_SAVE_S = 60.0
NOTE_MAX = 500                    # characters in a note
PEAK_HZ = 10_000               # a hit must be the strongest channel this close
# Farther out, a hit this far below a channel within SPILL_HZ is that
# channel's spill, not a station: a strong NFM signal measured 62-65 dB
# above the next 12.5 kHz channel's own reading in the simulator. Two real
# stations of similar strength on adjacent channels are both kept.
SPILL_HZ = 30_000
SPILL_DB = 20.0
SKIP_S = 60.0                     # the Skip button, unless the page sets it
SKIP_MIN_RANGE = (1, 120)         # the page's temporary skip, in minutes
# Steady-carrier rule. A bare carrier demodulates to receiver noise only,
# whose level tracks the SNR: about NOISE_K * 10**(-snr/20) after the voice
# filter (measured on synthetic carriers, demod.py). Speech beats that by
# far at a strong SNR. A channel open DEAD_S seconds with no 50 ms block
# above DEAD_MARGIN times the carrier noise is released and skipped.
# Below DEAD_MIN_SNR the two overlap, so the rule stays out of it.
DEAD_S = 10.0
# Noise squelch and P25 detection (quality.py), NFM only, never on a channel
# tuned by hand. A found channel is checked for the first half second before
# its audio plays, so a false stop is never heard.
NOISE_SKIP_S = 60.0               # a channel released as noise is left this long
DIGITAL_SKIP_S = 600.0            # a P25 control channel transmits for good
# With Digital on (dsd-neo, trunk.py) a channel found to be P25 is decoded
# instead. It counts as open while decoded voice arrives (a call), and as
# open for DIGITAL_GRACE_S from the start while dsd-neo finds the signal and
# any call in progress; then the hold rules apply as to any channel. On
# release the channel is left like a timed hold's, or DIGITAL_IDLE_SKIP_S
# if no voice came at all (a control channel with no calls).
DIGITAL_GRACE_S = 3.0
# With Digital on, a stop the noise squelch would reject that stands at
# least this far above the floor goes to dsd-neo instead, for the usual
# grace: digital modulation reads as "no FM quieting" to the noise check.
# On 2026-12-21, 184 of 302 noise rejects were over 20 dB (noise seldom
# is) and 76 were on channels that went digital at other times.
DIGITAL_PROBE_DB = 20.0
# Once dsd-neo reports a P25 control channel and no voice has come yet, the
# grace is this long instead, so a trunked system has time to grant a call
# and be followed. It matters under the quiet-based holds, which released a
# quiet control channel at 3 s plus Hang; Play s seconds stays s seconds
# either way. dsd-neo has the channel identifiers it needs to follow a
# grant within a few seconds of starting (dsd-neo.log, 2026-12-21). P25
# only: in two hours on 2026-12-21 dsd-neo decoded no call grant from four
# DMR control channels (Connect Plus, Capacity Max), and the long grace
# cost 69 minutes there. 10 s, not 30, since 2026-12-24: of 251 stops on
# a P25 control channel overnight, 11 saw a group voice grant, 8 of them
# in the first 10 s; the 30 s grace held that channel 158 of 567 minutes.
DIGITAL_CC_GRACE_S = 10.0
# A DMR control channel that gave no voice is left this long, not
# DIGITAL_IDLE_SKIP_S: DMR grant following does not decode grants yet
# (PLAN 8.3), and overnight on 2026-12-23/24 four DMR control channels
# took 145 minutes in 1,034 stops for 3 short calls and no follows,
# coming back every 70 s. Every miss of a scheduled repeater ID that night
# fell during holds like these.
DMR_CC_SKIP_S = 1800.0
# Only NXDN and dPMR synced together, nothing else, and no voice after
# COSYNC_WAIT_S: released as a likely false sync and left COSYNC_SKIP_S.
# 501 stops whose syncs were only NXDN and dPMR gave no voice overnight on
# 2026-12-23/24, 58 minutes of them with both; stops where they came beside
# P25 or DMR did carry voice, so only the pair alone counts.
COSYNC = frozenset(("NXDN", "dPMR"))
COSYNC_WAIT_S = 4.0
COSYNC_SKIP_S = 600.0
DIGITAL_VOICE_S = 0.5             # open this long after the last decoded voice
# A digital stop also counts as open while dsd-neo's API reports a call in
# progress: its decoded audio can pause longer than DIGITAL_VOICE_S plus
# Hang mid-call; on 2026-12-22, 17 of 77 P25 calls were still sending
# voice frames when their stop let go.
# The baseband since the stop began, up to DIGITAL_PREROLL_S, is sent to
# dsd-neo when the stop goes digital, so the half second of checks and
# dsd-neo's own start no longer cost the start of a call (44 of those 77
# calls were joined after their header).
DIGITAL_PREROLL_S = 3.0
DIGITAL_IDLE_SKIP_S = 60.0
# The signal chain's checks, in the order they act on a stop, and what
# each may do when it fires: "pass" (don't stop: pass over the frequency
# for a while), "list" (add it to the skip list) or "decode" (hand it to
# dsd-neo, when installed). The page's Signal chain panel shows them so.
# What a check does when it fires: "play" (keep playing, and note the
# verdict in the stop's Heard entry), "pass" (pass over the frequency for
# the check's own time), "temp" (a temporary skip, the Skip-for slider's
# time when it fires), "list" (the skip list) or "decode" (try dsd-neo; with
# the decoder off or not installed, "play"). The first is the default.
CHECK_ACTIONS = {
    "noise": ("pass", "temp", "list", "decode", "play"),    # 0.5 s: no FM quieting
    "p25": ("decode", "pass", "temp", "list", "play"),      # 0.5 s: P25's four-level FSK
    "static": ("pass", "temp", "list", "play"),             # 2 s: flat, steady audio
    "digital": ("pass", "temp", "list", "decode", "play"),  # 2 s: steady digital, not P25
    "carrier": ("pass", "temp", "list", "play"),            # 10 s: a carrier, no audio
    "speech": ("pass", "temp", "list", "play"),             # 2-3 s (YAMNet): someone talking
    "music": ("pass", "temp", "list", "play"),              # music
    "other": ("pass", "temp", "list", "play"),              # neither: tones, sirens, hiss
    # A trunked system's control channel, once dsd-neo reports one: data all
    # the time, voice only when a call is granted. "play" is following its
    # calls, as before there was this check. Over 10 h on 2026-12-22 control
    # channels took 292 of 609 minutes of the RSPduo's time in 1,548 stops,
    # and 18 of those stops followed a call.
    "trunk": ("pass", "temp", "list", "play"),
}
TRUNK_SKIP_S = 300.0              # Pass over a control channel this long
SOUND_CHECKS = ("speech", "music", "other")
SKIP_COUNT = ("running", "always")    # temporary skips count down while the radio runs, or always
# A wide signal (a digital TV channel, a wideband data carrier): a stretch
# at least WIDE_MIN_HZ long whose 50 kHz blocks all have a median WIDE_DB
# above the quietest tenth of the window. Busy land mobile channels never fill a
# solid megahertz; a TV channel fills six. Its narrow FM channels are not
# stopped on, and the stretch is remembered WIDE_KEEP_S of radio time, so
# the next window does not stop on the part of it at its edge.
WIDE_MIN_HZ = 1_000_000
WIDE_BLOCK_HZ = 50_000
WIDE_DB = 6.0
WIDE_KEEP_S = 120.0
# Priority: program picks flagged "priority", watched while the scanner
# sweeps the checked groups (Discovery + priority) or runs the program.
PRIORITY_EVERY_S = 2.0            # a look at the priority positions this often (radio time)
PRIORITY_STALE_S = 2.5            # a priority hit not seen again in this long is dropped
PREEMPT = ("pause", "now")        # take over at the held channel's next pause, or at once
NONP25_WAIT_S = 1.0
# A decoded call recording shorter than this, or never louder than
# CALL_SILENT_PCM, is a few frames or muted ones, not speech: deleted, and
# the stop is not counted as voice decoded on its account. The decoder
# marked weak DMR stops "voice" on a 0.18 s clip peaking at 57 (2026-12-23).
CALL_MIN_S = 0.5
CALL_SILENT_PCM = 200               # a noise handoff's protocols settle this long before the Non-P25 check reads them
WIDE_EDGE_HZ = 12_500             # a channel this close to a wide signal's edge is in it
STOP_ORDER = ("next", "strongest")    # a look with several hits: the next in the scan direction, or the strongest
TONE_WAIT_S = 1.5                 # a channel with a tone set must show it this soon
TONE_SKIP_S = 30.0                # and is left this long when it does not
PROGRAM_CODE_WAIT_S = 3.0         # a digital program stop's protocol and code must show this soon
# Experimental signal checks (--experimental; audiofeat.py), NFM channels
# found by the scan only. Static and a steady digital sound that is not P25
# (NXDN or DMR, most likely) are told from speech by two plain measures of
# the audio, flatness and level spread, over 2 s. With either check on, a
# channel's audio is held back until the first verdict: 2 s of open audio,
# or what there is after FEAT_WAIT_S, so a static or digital stop is never
# heard. A rejected channel is passed over for STATIC_SKIP_S or BUZZ_SKIP_S;
# with the skip-list action it goes on the list only after CHECK_STRIKES
# verdicts in a row, and is passed over for NOISE_SKIP_S between them.
STATIC_SKIP_S = 1800.0
BUZZ_SKIP_S = 600.0
# A channel the noise squelch rejects again and again is passed over for
# longer each time: NOISE_SKIP_S, doubled per rejection in a row, at most
# NOISE_SKIP_MAX_S. Five channels were rejected about 35 times each in two
# hours on 2026-12-21, once a minute.
NOISE_SKIP_MAX_S = 1800.0
CHECK_STRIKES = 3
FEAT_WAIT_S = 3.0
DEAD_MARGIN = 2.5
REOPEN_AFTER = 3                  # radio errors in a row before reopening the device
DEAD_MIN_SNR = 18.0
NOISE_K = {"AM": 0.63, "NFM": 0.25}
# What to do on finding a signal. "s" means the page's seconds setting.
HOLD_MODES = {
    "timed": "Play s seconds",
    "park": "Hold until Skip",
    "until_quiet": "Until the signal stops",
    "until_quiet_or_timed": "Until it stops or s seconds",
    # Patient: the Hang wait, but s long, for channels with conversations on
    # them, while Until the signal stops keeps a short Hang elsewhere.
    "until_quiet_then_timed": "Until it stops, then s seconds",
}
# The RSPduo's front-end filters change at these frequencies, chosen by the
# tuned center; a frequency on an edge belongs to the filter above it. A tuner position stays between two of them, so 160 m is not
# heard through the 2-12 MHz filter from a center at 4 MHz. Only the HF
# edges are listed; above 30 MHz the plan is as it was.
FILTER_EDGES_HZ = (2_000_000, 12_000_000, 30_000_000)
# Sideband stations sit a few kHz apart and have no carrier: a hit need
# only be the strongest within 2 kHz, and spill is looked for within 6. One
# station lights the 1 kHz channels within about 1.5 kHz of its dial (the
# sweep's bins are 977 Hz), so 3 kHz hid a second station 4 kHz away.
# The same bins limit where a sideband stop lands to about +/-1 kHz.
PEAK_MODE_HZ = {"LSB": 2_000, "USB": 2_000}
SPILL_MODE_HZ = {"LSB": 6_000, "USB": 6_000}
# Every group's channels, for measuring: one entry per frequency and mode,
# so an overlay's channel (AM on 40 m) is measured as AM beside the phone
# group's sideband measurement of the same frequency.
_KNOWN = sorted([(f, b["mode"], b["id"]) for f, b in OWNER.items()]
                + [(f, b["mode"], b["id"]) for f, b in OVERLAY_CHANNELS])
KNOWN_F = np.array([k[0] for k in _KNOWN], dtype=np.int64)
KNOWN_MODE = np.array([k[1] for k in _KNOWN])
KNOWN_BAND = [BY_ID[k[2]] for k in _KNOWN]
# Full-carrier AM, told from sideband on the same frequency (am_carrier):
# within 150 Hz of the channel a line stands AM_CARRIER_DB above the audio
# 0.3 to 3 kHz either side, and the two sides match within AM_SYMMETRY_DB
# (AM's sidebands mirror each other; a sideband signal has one side only).
# The sweep's 977 Hz bins cannot see this, so the raw block is looked at
# again, 122 Hz per bin, for the few channels that need it.
AM_CARRIER_DB = 10.0
AM_SYMMETRY_DB = 10.0
FREQ_RANGE_MHZ = (0.5, 1300.0)      # what the page may tune or add to the skip list


_BUILTIN = {(round(d["mhz"], 4), d.get("why", "")) for d in DEFAULT_LOCKOUTS}


def use_profile(p):
    """Build the scanner for radio profile p (devices.py): its sample rate,
    usable width, DC mask, settle time, front-end filter edges, tuning
    range, antenna inputs and clock harmonics. One radio per process: call
    it once at start, before any Scanner exists. The RSPduo's profile
    repeats this module's own values, so for it nothing changes.

    The sweep's FFT keeps the RSPduo's bin width (977 Hz) and read length
    (8 ms) at any rate, so the detection rules hold unchanged."""
    global PROFILE, SWEEP_FS, SWEEP_BW, USABLE_HZ, DC_MASK_HZ, SHIFT_HZ, SETTLE_S
    global NFFT, LOCK_READ, MANUAL_SHIFT_HZ, FILTER_EDGES_HZ, FREQ_RANGE_MHZ
    global DEFAULT_ANTENNA, DEFAULT_LOCKOUTS, _BUILTIN
    if p.sweep_fs % 1_000_000 or 8192 * p.sweep_fs % 8_000_000:
        # 250 kS/s for the channels and 1 MS/s for broadcast FM, both by
        # whole-number decimation.
        raise ValueError(f"{p.name}: {p.sweep_fs} S/s is not a whole multiple of "
                         f"1 MS/s (resample.py is not wired in yet)")
    PROFILE = p
    SWEEP_FS, SWEEP_BW = p.sweep_fs, p.bandwidth
    USABLE_HZ, DC_MASK_HZ, SHIFT_HZ, SETTLE_S = p.usable_hz, p.dc_mask_hz, p.shift_hz, p.settle_s
    NFFT = 8192 * p.sweep_fs // 8_000_000
    LOCK_READ = p.sweep_fs // 20
    # A typed frequency sits this far above the tuner: clear of the DC
    # mask, with a broadcast station's 100 kHz either side still usable.
    MANUAL_SHIFT_HZ = min(1_000_000, p.usable_hz // 2)
    FILTER_EDGES_HZ = tuple(p.filter_edges_hz)
    lo, hi = p.freq_range_hz
    FREQ_RANGE_MHZ = (max(0.5, lo / 1e6), min(1300.0, hi / 1e6))
    # The band plan names the RSPduo's inputs; another radio's come from
    # each group's antenna role.
    rsp = p.id == devices.RSPDUO.id
    for b in BANDS:
        b.setdefault("antenna_plan", b["antenna"])
        b["antenna"] = b["antenna_plan"] if rsp else p.antenna(b.get("antenna_role", ""))
    DEFAULT_ANTENNA = bands_mod.DEFAULT_ANTENNA if rsp else p.antenna("vhf_uhf")
    radio = p.short                                         # "RSPduo", "RTL-SDR"
    DEFAULT_LOCKOUTS = (bands_mod.clock_harmonics(p.clock_hz / 1e6, radio)
                        + bands_mod.PLAN_SKIPS)
    _BUILTIN = {(round(d["mhz"], 4), d.get("why", "")) for d in DEFAULT_LOCKOUTS}


def in_range(f):
    """True if the radio tunes f (Hz)."""
    lo, hi = PROFILE.freq_range_hz
    return lo <= f <= hi


def channels_for(enabled):
    """channel_map(enabled), less what the radio cannot tune (an RTL-SDR
    has no HF)."""
    return {f: b for f, b in channel_map(enabled).items() if in_range(f)}


def _lockout_by(lo):
    """Who put a skip-list entry there: "builtin" (the radio's clock
    harmonics and the band plan's skips), "you", or "import". Entries saved
    before the field existed are worked out from their text."""
    if lo.get("by") in ("builtin", "you", "import", "auto"):
        return lo["by"]
    if (round(lo["mhz"], 4), lo.get("why", "")) in _BUILTIN:
        return "builtin"
    why = lo.get("why", "")
    return "you" if why.startswith(("Locked out from the page", "Added by hand")) else "import"


def _with_by(entries):
    for lo in entries:
        lo["by"] = _lockout_by(lo)
    return entries


def _reconcile_clock(entries):
    """A saved skip list with this radio's clock harmonics, not another's:
    the list is kept across sessions, and the radio may have changed. The
    harmonics are built in; nothing else in the list is touched."""
    keep = [e for e in entries
            if not (e.get("by") == "builtin" and bands_mod.CLOCK_WHY in e.get("why", ""))]
    have = {round(e["mhz"], 4) for e in keep}
    add = [dict(d) for d in DEFAULT_LOCKOUTS
           if bands_mod.CLOCK_WHY in d["why"] and round(d["mhz"], 4) not in have]
    return keep + _with_by(_tag_bands(add, "mhz", 1e6))


def _utc_now():
    """When a skip-list entry was added, as Heard records its times."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def band_for(f):
    """The group a typed frequency f (Hz) belongs to, checked or not.

    A channel is its owner's. Between channels it is the narrowest group
    containing f, except a group of scattered channels (MURS, FRS/GMRS)
    claims only frequencies beside one of its own. Outside every band:
    listen in narrow FM on tuner 2."""
    f = int(round(f))
    for b in BANDS:                     # an AM window is typed into for its AM
        if b["overlay"] and b["lo"] * 1e6 - 1 <= f <= b["hi"] * 1e6 + 1:
            return b
    if f in OWNER:
        return OWNER[f]
    inside = [b for b in BANDS if b["lo"] * 1e6 - 1 <= f <= b["hi"] * 1e6 + 1 and not b["overlay"]]
    inside = [b for b in inside
              if owns_range(b) or not any(contains(o, b) for o in BANDS)
              or any(_given_up(f, o, b) for o in BANDS if contains(o, b))]
    if inside:
        return min(inside, key=lambda b: b["hi"] - b["lo"])
    return dict(id=None, group="Outside the band list", mode="NFM", antenna=DEFAULT_ANTENNA,
                lo=f / 1e6, hi=f / 1e6)


def lockout_covers(lo, f):
    """True if skip list entry `lo` covers f Hz: one frequency, or a range
    from "mhz" to "to_mhz"."""
    a = lo["mhz"] * 1e6
    b = lo.get("to_mhz")
    if b is None:
        return abs(f - a) <= LOCKOUT_TOL_HZ
    return a - LOCKOUT_TOL_HZ <= f <= b * 1e6 + LOCKOUT_TOL_HZ


def lockout_is(lo, mhz, to_mhz=None):
    """True if `lo` is the entry from mhz (to to_mhz, for a range)."""
    b = lo.get("to_mhz")
    return (abs(lo["mhz"] - float(mhz)) < 1e-6
            and ((b is None and to_mhz is None) or (b is not None and to_mhz is not None
                                                     and abs(b - float(to_mhz)) < 1e-6)))


def lockout_range(mhz, to_mhz):
    """(lo, hi) in MHz, rounded, for a range entry; None if it is not one
    the scanner can use (inside the tuning range, low below high)."""
    try:
        a, b = round(float(mhz), 4), round(float(to_mhz), 4)
    except (TypeError, ValueError):
        return None
    a, b = min(a, b), max(a, b)
    lo, hi = FREQ_RANGE_MHZ
    if not (lo <= a < b <= hi):
        return None
    return a, b


def _tag_bands(entries, key, scale):
    """Set each entry's "band" to the id of the group its frequency belongs
    to (None outside every group), for the page's trees. Redone on every
    load, so entries follow the band list when it changes."""
    for e in entries:
        try:
            e["band"] = band_for(float(e[key]) * scale)["id"]
        except (KeyError, TypeError, ValueError):
            e["band"] = None
    return entries


# dsd-neo's system names in its call records ("P25_625", "DMR_CC_1") lead
# with the protocol; the first that matches names it.
SYSTEM_PROTOCOLS = (("P25", "P25"), ("DMR", "DMR"), ("NXDN", "NXDN"), ("YSF", "YSF"),
                    ("FUSION", "YSF"), ("DSTAR", "DSTAR"), ("D-STAR", "DSTAR"),
                    ("DPMR", "dPMR"), ("M17", "M17"))


def protocol_from_system(name):
    """The protocol a dsd-neo system name begins with, or None."""
    s = str(name or "").upper()
    return next((p for k, p in SYSTEM_PROTOCOLS if s.startswith(k)), None)


def voice_protocols(h):
    """Fill in a digital Heard entry's voice protocol from its calls' system
    names when dsd-neo's call records gave none, so Heard says "voice P25"
    and not "voice digital"."""
    d = h.get("digital")
    if not d or not d.get("voice") or d.get("voice_protocol"):
        return
    found = sorted({p for c in h.get("calls") or []
                    for p in [protocol_from_system(c.get("system"))] if p})
    if found:
        d["voice_protocol"] = ", ".join(found)


def voice_type(h):
    """Whether a Heard entry carried voice, and what kind: "digital" (voice
    decoded), "encrypted" (digital calls, all encrypted), "analog" (played,
    and the classifier scored speech at 0.5 or more), "possible" (no
    classifier score, but a level spread of 4 dB or more: speech read 3.4
    to 21 on 2026-12-21, static under 2, but a roger beep repeating for
    39 s read 12.6, so spread alone says only possible), or None. The
    page uses the same rule for entries saved before this field existed."""
    d = h.get("digital")
    if d:
        return "digital" if d.get("voice") else ("encrypted" if d.get("encrypted") else None)
    if h.get("rejected"):
        return None
    if h.get("voice") is not None:
        return "analog" if h["voice"] >= 0.5 else None
    return "possible" if (h.get("spread") or 0) >= 4.0 else None


def plan_windows(chan, parity):
    """Group channels {f: band} into tuner windows for one sweep.

    Returns [(center_hz, antenna, [f, ...])]. Channels within DC_MASK_HZ of
    a center are left out of that sweep; the other parity covers them.
    """
    by_ant = {}
    for f, b in chan.items():
        by_ant.setdefault(b["antenna"], []).append(f)
    out = []
    shift = SHIFT_HZ * parity
    for ant, freqs in sorted(by_ant.items()):
        freqs = np.array(sorted(freqs))
        # Split into spans separated by more than one window, so empty
        # stretches between bands are not swept, and at the filter edges.
        side = np.searchsorted(FILTER_EDGES_HZ, freqs, side="right")
        cuts = np.where((np.diff(freqs) > 2 * USABLE_HZ) | (np.diff(side) != 0))[0] + 1
        for span in np.split(freqs, cuts):
            k = int(np.searchsorted(FILTER_EDGES_HZ, span[0], side="right"))
            top = FILTER_EDGES_HZ[k] if k < len(FILTER_EDGES_HZ) else None
            if span[-1] - span[0] <= 2 * (USABLE_HZ - SHIFT_HZ):
                # Fits in one window: center on it. This keeps the tuner in
                # the band's own preselector filter; AM broadcast would
                # otherwise be tuned at 4 MHz, inside the 2-12 MHz filter.
                c = int((span[0] + span[-1]) / 2) - SHIFT_HZ // 2 + shift
                d = np.abs(span - c)
                out.append((c, ant, [int(f) for f in span[d > DC_MASK_HZ]]))
                continue
            c, done = span[0] - shift + USABLE_HZ, -np.inf
            while c - USABLE_HZ <= span[-1]:
                last = top is not None and c > top - USABLE_HZ - shift
                if last:                            # stay inside the filter
                    c = top - USABLE_HZ - shift
                d = np.abs(span - c)
                sel = span[(d <= USABLE_HZ) & (d > DC_MASK_HZ) & (span > done)]
                if len(sel):
                    out.append((int(c), ant, [int(f) for f in sel]))
                if last:
                    break
                done = c + USABLE_HZ
                c += 2 * USABLE_HZ
    out.sort(key=lambda w: w[0])                    # frequency order, both tuners
    return out


class SoapyRadio:
    """A SoapySDR receiver behind a small interface, set up from its
    profile (devices.py): the RSPduo by default, or an RTL-SDR.

    `gain` overrides the profile's: the RSPduo's LNA state (RFGR, 0 = most
    gain, AGC on) or the RTL-SDR's tuner gain in dB (AGC off)."""

    def __init__(self, args=None, rfgr=None, profile=None, gain=None):
        import soapy_env  # noqa: F401  (before SoapySDR)
        import SoapySDR
        from SoapySDR import SOAPY_SDR_CF32, SOAPY_SDR_RX
        self.S, self.RX, self.CF32 = SoapySDR, SOAPY_SDR_RX, SOAPY_SDR_CF32
        self.profile = profile = profile or devices.RSPDUO
        self.args = args or profile.args
        self.gain = dict(profile.gain)
        if rfgr is not None:
            self.gain["RFGR"] = rfgr
        if gain is not None:
            self.gain["TUNER" if "TUNER" in self.gain else "RFGR"] = gain
        self.rfgr = self.gain.get("RFGR")
        self.fs = None
        self.bw = None
        self.antenna = None
        self.freq = None
        self._open()
        self.name = self.dev.getHardwareKey()
        # The rate to sweep at: the profile's, or for a radio not yet
        # measured the first of its candidates the radio offers. And what
        # it tunes, as it reports it. The scanner refines the profile with
        # both (devices.Profile.refined).
        self.chosen_fs = self._pick_rate()
        try:
            rs = self.dev.getFrequencyRange(self.RX, 0)
            self.tune_range = (min(x.minimum() for x in rs), max(x.maximum() for x in rs))
        except Exception:
            self.tune_range = tuple(self.profile.freq_range_hz)
        # A reader thread drains the stream all the time. The driver holds
        # only 8 x 65536 samples (65 ms at 8 MS/s) and drops the rest, so
        # reading only when the DSP is ready dropped samples at nearly every
        # stop on the first live runs. The binding releases the GIL while it
        # waits in readStream, so the thread runs alongside the DSP.
        self.cv = threading.Condition()
        self.q = collections.deque()
        self.qn = 0
        self.gen = 0                              # bumped on every retune
        self.err = None
        self.sw_drops = 0
        self.last_read = 0.0
        self._run = False
        self._thr = None
        self.reopens = 0
        # Retune timing, for the live tests: how long setFrequency blocks,
        # and how long until the first block read after it arrives.
        self.tune_ms = collections.deque(maxlen=500)
        self.first_ms = collections.deque(maxlen=500)
        self._t_tuned = None

    def _pick_rate(self):
        p = self.profile
        if not p.rates:
            return p.sweep_fs
        listed = [float(x) for x in self.dev.listSampleRates(self.RX, 0)]
        ranges = [(x.minimum(), x.maximum()) for x in self.dev.getSampleRateRange(self.RX, 0)]
        for fs in p.rates:
            if any(abs(fs - x) < 1_000 for x in listed) or any(lo <= fs <= hi for lo, hi in ranges):
                return int(fs)
        raise RuntimeError(f"{p.short}: offers none of {[f / 1e6 for f in p.rates]} MS/s; "
                           f"it lists {[round(x / 1e6, 3) for x in listed]}")

    def _open(self):
        """Open the device and its stream; restore the rate, antenna and
        frequency if it was open before (reopen)."""
        self.dev = self.S.Device(self.args)
        keys = [s.key for s in self.dev.getSettingInfo()]
        # Off: the bias-T, which puts DC on the antenna port (RSPduo tuner
        # 2, RTL-SDR Blog V3/V4) and nothing here needs; and the RSPduo's
        # MW/FM broadcast and DAB notches, which would silence two bands
        # the scanner offers.
        for k in self.profile.settings_off:
            if k in keys:
                self.dev.writeSetting(k, "false")
        g = self.gain
        if self.dev.hasGainMode(self.RX, 0):
            self.dev.setGainMode(self.RX, 0, bool(g.get("agc")))
        names = self.dev.listGains(self.RX, 0)
        for k, v in g.items():
            if k == "overall":                    # the driver spreads it over its stages
                self.dev.setGain(self.RX, 0, float(v))
            elif k != "agc" and k in names:
                self.dev.setGain(self.RX, 0, k, float(v))
        if self.dev.hasDCOffsetMode(self.RX, 0):
            self.dev.setDCOffsetMode(self.RX, 0, True)
        if self.antenna:
            self.dev.setAntenna(self.RX, 0, self.antenna)
        if self.fs is not None:
            self.dev.setSampleRate(self.RX, 0, self.fs)
            try:
                self.dev.setBandwidth(self.RX, 0, self.bw)
            except Exception:
                pass
        if self.freq is not None:
            self.dev.setFrequency(self.RX, 0, self.freq)
        if self.profile.stream_args:
            self.stream = self.dev.setupStream(self.RX, self.CF32, [0],
                                               self.S.SoapySDRKwargs(self.profile.stream_args))
        else:
            self.stream = self.dev.setupStream(self.RX, self.CF32)
        self.active = False

    def _start(self):
        if self.active:
            return
        self.dev.activateStream(self.stream)
        self.active = True
        self.err = None
        self._run = True
        self._thr = threading.Thread(target=self._reader, daemon=True, name="radio-reader")
        self._thr.start()

    def _pause(self):
        if self.active:
            self._run = False
            if self._thr:
                self._thr.join(timeout=2)
            self.dev.deactivateStream(self.stream)
            self.active = False
            with self.cv:
                self.q.clear()
                self.qn = 0

    def _reader(self):
        # 16384 samples (2 ms) per read: a retune discards the read in
        # flight, and with 65536 that was up to 8 ms thrown away each time.
        buf = np.empty(1 << 14, np.complex64)
        timeouts = 0
        while self._run:
            gen = self.gen
            sr = self.dev.readStream(self.stream, [buf], len(buf), timeoutUs=200_000)
            if sr.ret > 0:
                timeouts = 0
                with self.cv:
                    if gen == self.gen:           # not from before a retune
                        if self._t_tuned is not None:
                            self.first_ms.append((time.monotonic() - self._t_tuned) * 1e3)
                            self._t_tuned = None
                        self.q.append(buf[:sr.ret].copy())
                        self.qn += sr.ret
                        cap = int((self.fs or 8e6) * 0.5)
                        while self.qn > cap:      # nobody read for half a second
                            self.qn -= len(self.q.popleft())
                            self.sw_drops += 1    # the scanner decides if it mattered
                    self.cv.notify()
            elif sr.ret == -4:                    # driver overflow; soapy_env counts it
                continue
            else:                                 # -1 is a timeout
                timeouts += 1
                if timeouts >= 10:                # 2 s with no samples
                    with self.cv:
                        self.err = f"readStream returned {sr.ret} for 2 s"
                        self.cv.notify()
                    timeouts = 0

    def configure(self, fs, bw, antenna):
        if fs == self.fs and antenna == self.antenna:
            return
        self._pause()
        if antenna != self.antenna:
            if antenna:                           # "" keeps the radio's default input
                self.dev.setAntenna(self.RX, 0, antenna)
            self.antenna = antenna
        if fs != self.fs:
            self.bw = bw
            self.dev.setSampleRate(self.RX, 0, fs)
            try:
                self.dev.setBandwidth(self.RX, 0, bw)
            except Exception:
                pass
            self.fs = fs

    def tune(self, hz):
        if hz != self.freq:                       # each change is an API update
            t = time.monotonic()
            self.dev.setFrequency(self.RX, 0, hz)
            self.freq = hz
            with self.cv:                         # what is queued is the old frequency
                self.gen += 1
                self.q.clear()
                self.qn = 0
                self._t_tuned = time.monotonic()
            self.tune_ms.append((self._t_tuned - t) * 1e3)

    def read(self, n):
        self._start()
        out = np.empty(n, np.complex64)
        got = 0
        deadline = time.monotonic() + 3.0
        with self.cv:
            while got < n:
                if self.err:
                    e, self.err = self.err, None
                    raise RuntimeError(f"{e}; {self.profile.service}")
                if not self.q:
                    if time.monotonic() > deadline:
                        raise RuntimeError(f"no samples for 3 s; {self.profile.service}")
                    self.cv.wait(0.25)
                    continue
                deadline = time.monotonic() + 3.0     # samples are flowing
                blk = self.q[0]
                k = min(len(blk), n - got)
                out[got:got + k] = blk[:k]
                got += k
                if k == len(blk):
                    self.q.popleft()
                else:
                    self.q[0] = blk[k:]
                self.qn -= k
            self.last_read = time.monotonic()
        return out

    def stop_stream(self):
        """Radio off (the page's Stop). The next read starts it again."""
        self._pause()

    def overflows(self):
        """Samples dropped: by the driver, or by the queue while listening."""
        return sum(self.drop_counts())

    def drop_counts(self):
        """(driver overflows, queue drops). The driver's mean the host or USB
        did not keep up; the queue's mean the scanner loop stalled 0.5 s."""
        import soapy_env
        return soapy_env.overflows(), self.sw_drops

    def recover(self):
        """Restart the stream after an error; settings stay as they were."""
        try:
            self._pause()
        except Exception:
            self.active = False
        time.sleep(0.5)
        self._start()

    def reopen(self):
        """Close the device and open it again, settings restored. A stream
        restart (recover) cannot outlive a restart of the SDRplay service:
        the old handle is dead. On 2026-12-21 the service crashed mid-run
        and the scanner retried the dead handle for an hour."""
        try:
            self._pause()
        except Exception:
            self._run = False
            self.active = False
        try:
            self.dev.closeStream(self.stream)
        except Exception:
            pass
        self.dev = None
        import gc
        gc.collect()
        time.sleep(1.0)
        self._open()                              # raises if the service is still down
        with self.cv:
            self.gen += 1
            self.q.clear()
            self.qn = 0
            self.err = None
        self.reopens += 1

    def skip(self, n):
        self.read(n)

    def close(self):
        if self.dev is None:                      # already closed (the scanner closes on exit)
            return
        self._pause()
        self.dev.closeStream(self.stream)
        self.dev = None                           # unmakes the device: radio released
        import gc
        gc.collect()


class NoRadio:
    """No radio chosen yet: the scanner waits with the radio off. Nothing
    here opens a device."""

    name = "no radio chosen"

    def __init__(self):
        self.fs = SWEEP_FS

    def read(self, n):
        raise RuntimeError("no radio chosen")

    def configure(self, fs, bw, antenna):
        pass

    def tune(self, hz):
        pass

    def skip(self, n):
        raise RuntimeError("no radio chosen")

    def stop_stream(self):
        pass

    def close(self):
        pass


class SimRadio:
    """Simulated receiver: noise plus transmitters that key on and off.

    Each transmitter is (freq_hz, mode, on_s, off_s, start_s, level): it
    transmits for on_s, is silent for off_s, and repeats, starting at
    start_s. off_s = 0 means always on. Modulation is a 600 Hz tone, except
    NOISE (noise about 12 kHz wide: static, as the noise squelch sees it),
    P25 (four-level FSK at 4800 symbols/s, +/-600 and +/-1800 Hz), NXDN
    (NXDN48: 2400 symbols/s, +/-350 and +/-1050 Hz) and WIDE (flat noise
    6 MHz wide centered on freq_hz, as a digital TV channel is). A mode
    of "NFM/T100.0" adds a 100.0 Hz CTCSS tone at 500 Hz deviation.
    """

    DEFAULT_TX = [
        (146_940_000, "NFM", 3.0, 9.0, 1.0, 0.05),     # 2 m repeater
        (462_562_500, "NFM", 2.0, 11.0, 4.0, 0.03),    # FRS channel 1
        (121_900_000, "AM", 2.5, 10.0, 6.0, 0.04),     # ground control
        (154_570_000, "NFM", 2.0, 14.0, 8.0, 0.02),    # MURS
        (160_785_000, "NFM", 3.0, 20.0, 2.0, 0.03),    # railroad
        (443_000_000, "NFM", 3.0, 15.0, 10.0, 0.04),   # 70 cm repeater
        (127_000_000, "AM", 1.0, 0.0, 0.0, 0.02),      # ATIS, never stops
        (144_000_000, "CW", 1.0, 0.0, 0.0, 0.01),      # the clock spur
    ]

    def __init__(self, tx=None, noise=1e-3, realtime=False, seed=1):
        self.tx = list(self.DEFAULT_TX if tx is None else tx)
        self.noise = noise
        self.realtime = realtime
        self.rng = np.random.default_rng(seed)
        self.t = 0.0
        self.fs = SWEEP_FS
        self.fc = 146e6
        self.name = "simulator"
        r = np.random.default_rng(seed + 1)
        # Periodic tables, so a transmitter is continuous across reads.
        # Noise 12 kHz wide, made in the frequency domain at 200 kHz so the
        # table is periodic and nothing of it lands on the next channels.
        n, fs = 1 << 18, 200_000
        spec = np.zeros(n, complex)
        k = int(6_000 * n / fs)
        spec[:k + 1] = r.standard_normal(k + 1) + 1j * r.standard_normal(k + 1)
        spec[-k:] = r.standard_normal(k) + 1j * r.standard_normal(k)
        z = np.fft.ifft(spec)
        self._noise = z / np.sqrt(np.mean(np.abs(z) ** 2))
        self._noise_fs = fs
        # Four-level FSK: P25 Phase 1 (4800 symbols/s, +/-600 and +/-1800
        # Hz) and NXDN48 (2400 symbols/s, +/-350 and +/-1050 Hz). Phase at
        # each symbol center, frequency linear between centers.
        self._fsk = {}
        for mode, rate, (a, b) in (("P25", 4800, (600.0, 1800.0)),
                                   ("NXDN", 2400, (350.0, 1050.0))):
            lev = np.array([-b, -a, a, b])[r.integers(0, 4, 4096)]
            steps = 2 * np.pi / rate * (lev + np.roll(lev, -1)) / 2
            self._fsk[mode] = (1 / rate, lev, np.concatenate(([0.0], np.cumsum(steps))))

    def configure(self, fs, bw, antenna):
        self.fs = fs

    def tune(self, hz):
        self.fc = hz

    def _advance(self, n):
        if self.realtime:
            time.sleep(n / self.fs)
        self.t += n / self.fs

    def skip(self, n):
        self._advance(n)

    def read(self, n):
        t = self.t + np.arange(n) / self.fs
        x = self.noise * (self.rng.standard_normal(n) + 1j * self.rng.standard_normal(n))
        for f, mode, on, off, start, level in self.tx:
            mode, _, tone = mode.partition("/T")
            df = f - self.fc
            if mode == "WIDE":
                if abs(df) - 3e6 < 0.5 * self.fs:
                    x = x + level * self._wide(n, df)
                continue
            if abs(df) > 0.45 * self.fs:
                continue
            if off:
                keyed = ((t - start) % (on + off) < on) & (t >= start)
            else:
                keyed = t >= start
            if not keyed.any():
                continue
            carrier = np.exp(2j * np.pi * df * t)
            if mode == "NFM":
                carrier = np.exp(2j * np.pi * df * t
                                 + 1j * (3000 / 600) * np.sin(2 * np.pi * 600 * t)
                                 + (1j * (500 / float(tone)) * np.sin(2 * np.pi * float(tone) * t)
                                    if tone else 0))
            elif mode == "AM":
                carrier = carrier * (1 + 0.6 * np.sin(2 * np.pi * 600 * t))
            elif mode == "LSB":                      # a 1 kHz tone on lower sideband
                carrier = np.exp(2j * np.pi * (df - 1000) * t)
            elif mode == "NOISE":
                u = (t * self._noise_fs) % len(self._noise)
                i = np.floor(u).astype(np.int64)
                w = u - i
                z = self._noise[i] * (1 - w) + self._noise[(i + 1) % len(self._noise)] * w
                carrier = carrier * z
            elif mode in self._fsk:
                T, lev, phs = self._fsk[mode]
                P = len(lev)
                k = np.floor(t / T).astype(np.int64)
                tau = t - k * T
                j = k % P
                v0, v1 = lev[j], lev[(j + 1) % P]
                ph = ((k // P) * phs[-1] + phs[j]
                      + 2 * np.pi * (v0 * tau + (v1 - v0) * tau ** 2 / (2 * T)))
                carrier = carrier * np.exp(1j * ph)
            elif mode == "WFM":                      # 1 kHz tone at 50 kHz deviation
                carrier = np.exp(2j * np.pi * df * t
                                 + 1j * (50_000 / 1000) * np.sin(2 * np.pi * 1000 * t))
            x = x + level * keyed * carrier
        self._advance(n)
        return x.astype(np.complex64)

    def _wide(self, n, df, width=6e6):
        """Complex noise, flat across `width` Hz centered `df` from the tuner."""
        z = self.rng.standard_normal(n) + 1j * self.rng.standard_normal(n)
        Z = np.fft.fft(z)
        fr = np.fft.fftfreq(n, 1 / self.fs)
        Z[np.abs(fr - df) > width / 2] = 0
        return np.fft.ifft(Z)

    def close(self):
        pass



def audible_call(path):
    """Whether a decoded call recording can hold speech: at least
    CALL_MIN_S long and louder than CALL_SILENT_PCM somewhere. One that
    cannot be read counts as audible, so nothing is deleted on a guess."""
    try:
        with wave.open(path) as w:
            n, rate, width = w.getnframes(), w.getframerate(), w.getsampwidth()
            if width != 2 or not rate:
                return True
            a = np.frombuffer(w.readframes(n), np.int16)
    except (OSError, EOFError, wave.Error):
        return True
    return n / rate >= CALL_MIN_S and a.size > 0 and int(np.abs(a.astype(np.int32)).max()) > CALL_SILENT_PCM


def plan_looks(bands):
    """Tuner positions for a priority look: [(center, antenna, [f, ...])]
    covering every channel in bands ({f: band}), each clear of its
    position's DC mask. The sweep's positions can leave a channel in the
    mask until the other parity's sweep, which a priority channel cannot
    wait for. Few positions: each costs a retune and a read."""
    clear = DC_MASK_HZ + 12_500
    step = 25_000
    by_ant = collections.defaultdict(list)
    for f, b in bands.items():
        by_ant[b.get("antenna", DEFAULT_ANTENNA)].append(int(f))
    looks = []
    for ant in sorted(by_ant):
        left = sorted(by_ant[ant])
        while left:
            lo = left[0]
            best = None
            # Centers that see lo clear of the mask, from the one that puts
            # lo at the window's low edge down to just above it, and the
            # one just below it: the one seeing most channels wins.
            for c in list(range(lo + USABLE_HZ - step, lo + clear, -step)) + [lo - clear]:
                seen = [f for f in left if abs(f - c) <= USABLE_HZ - step and abs(f - c) > clear]
                if lo in seen and (best is None or len(seen) > len(best[1])):
                    best = (c, seen)
            c, seen = best
            looks.append((int(c), ant, seen))
            left = [f for f in left if f not in set(seen)]
    looks.sort(key=lambda w: w[0])
    return looks


def added_positions(enabled):
    """{group id: tuner positions it adds to a sweep of the other checked
    groups}, for the Bands tab. Overlapping and neighboring groups share
    positions, so a group's own count overstates what it costs."""
    enabled = set(enabled)
    cur = len(plan_windows(channels_for(enabled), 0))
    return {i: (cur - len(plan_windows(channels_for(enabled - {i}), 0)) if i in enabled
                else len(plan_windows(channels_for(enabled | {i}), 0)) - cur) for i in BY_ID}

def channel_snr_db(psd, freqs, chans, half_hz):
    """Mean power at each channel against the median bin, in dB."""
    floor = float(np.median(psd)) + 1e-30
    cs = np.concatenate(([0.0], np.cumsum(psd)))
    lo = np.searchsorted(freqs, np.asarray(chans) - half_hz)
    hi = np.searchsorted(freqs, np.asarray(chans) + half_hz)
    hi = np.maximum(hi, lo + 1)
    mean = (cs[hi] - cs[lo]) / (hi - lo)
    return 10 * np.log10((mean + 1e-30) / (floor + 1e-30)), floor


def wide_spans(freqs, psd, center, mask_hz, usable_hz, min_hz=None, block_hz=None, db=None):
    """What one look shows of wide signals: (whole, parts), lists of
    (lo, hi) in Hz. A run is a stretch of block_hz blocks whose median
    power is all db above the quietest tenth of the window's usable bins. Whole:
    runs at least min_hz long, or two that meet the DC mask from either
    side and together are. Parts: shorter runs, at least a third of
    min_hz, that end at the mask or the window's edge, so may be the
    visible part of a wide signal; the caller keeps those that adjoin one
    it knows."""
    min_hz = WIDE_MIN_HZ if min_hz is None else min_hz
    block_hz = WIDE_BLOCK_HZ if block_hz is None else block_hz
    db = WIDE_DB if db is None else db
    off = freqs - center
    use = (np.abs(off) > mask_hz) & (np.abs(off) <= usable_hz)
    if use.sum() < 10:
        return [], []
    floor = float(np.percentile(psd[use], 10)) + 1e-30
    sides = []                                   # per side: [(lo, hi, at_mask, at_edge)]
    for side in (off < 0, off > 0):
        sel = use & side
        runs = []
        if sel.any():
            f, p = freqs[sel], psd[sel]
            blk = ((f - f[0]) // block_hz).astype(np.int64)
            starts = np.flatnonzero(np.r_[True, blk[1:] != blk[:-1]])
            lo = f[starts]
            hi = np.r_[f[starts[1:] - 1], f[-1]]
            # The median of each block, not its mean: a wide signal fills
            # the block, while a strong narrow carrier raises the mean of
            # the block it sits in (and, at a block's edge, of two).
            med = np.array([np.median(b) for b in np.split(p, starts[1:])])
            busy = 10 * np.log10(med / floor) >= db
            n = len(busy)
            i = 0
            while i < n:
                if not busy[i]:
                    i += 1
                    continue
                j = i
                while j + 1 < n and busy[j + 1]:
                    j += 1
                first, last = i == 0, j == n - 1
                runs.append([int(lo[i]), int(hi[j]), first, last])
                i = j + 1
        sides.append(runs)
    whole, parts = [], []
    lower, upper = sides
    # The lower side's last block meets the mask, its first the window edge;
    # the upper side the other way round.
    low_at_mask = lower[-1] if lower and lower[-1][3] else None
    up_at_mask = upper[0] if upper and upper[0][2] else None
    joined = None
    if low_at_mask and up_at_mask and up_at_mask[1] - low_at_mask[0] >= min_hz:
        joined = (low_at_mask[0], up_at_mask[1])
        whole.append(joined)
    for runs, mask_i, edge_i in ((lower, 3, 2), (upper, 2, 3)):
        for lo, hi, first, last in runs:
            at_mask, at_edge = (last, first) if mask_i == 3 else (first, last)
            if joined and at_mask:
                continue                                # part of the joined one
            if hi - lo >= min_hz:
                whole.append((lo, hi))
            elif (at_mask or at_edge) and hi - lo >= min_hz / 3:
                parts.append((lo, hi))
    return whole, parts


def am_carrier(x, center, f, fs=None):
    """True if the IQ block x, tuned to center, holds a full AM carrier at f:
    a line within 150 Hz of f well above its audio, with matching audio on
    both sides. x is mixed so f sits at 0 Hz, averaged down by 64 and
    transformed, 122 Hz per bin at 8 MS/s."""
    fs = fs or SWEEP_FS
    n = len(x) // 64 * 64
    y = x[:n] * np.exp(-2j * np.pi * (f - center) * np.arange(n) / fs)
    y = y.reshape(-1, 64).mean(axis=1)
    p = np.abs(np.fft.fftshift(np.fft.fft(y * np.hanning(len(y))))) ** 2
    fr = np.fft.fftshift(np.fft.fftfreq(len(y), 64 / fs))
    lo, hi = p[(fr >= -3000) & (fr <= -300)], p[(fr >= 300) & (fr <= 3000)]
    carrier = p[np.abs(fr) <= 150].max()
    audio = np.median(np.concatenate((lo, hi))) + 1e-30
    sym = abs(10 * np.log10((lo.mean() + 1e-30) / (hi.mean() + 1e-30)))
    return 10 * np.log10(carrier / audio) >= AM_CARRIER_DB and sym <= AM_SYMMETRY_DB


def block_psd(x, fs, nfft):
    """Welch power spectral density: Hann-windowed segments of nfft points,
    no overlap, averaged. Returns (offset from the tuned center in Hz, PSD),
    both ordered from the lowest frequency up."""
    f, p = signal.welch(x, fs=fs, window="hann", nperseg=nfft, noverlap=0,
                        detrend=False, return_onesided=False, scaling="density")
    return np.fft.fftshift(f), np.fft.fftshift(p)



# What a Heard entry carries beyond the basics, kept on import so an
# exported Heard comes back whole: the classifier's and the audio checks'
# figures, and what dsd-neo reported. Import used to drop them all, so
# Group by channel counted no voice in a re-imported Heard (2026-12-23).
HEARD_FLOATS = ("stayed", "noise_db", "noise_db_min", "snr_end", "voice", "music",
                "flatness", "spread", "rms_db", "sweep_s", "admitted_s", "first_voice_s")
HEARD_STRS = ("band", "top", "sound", "voice_type", "found_by")
HEARD_JSON = ("classes", "talkgroups", "talkgroup_ids", "checks", "digital", "access", "accesses")


def access_codes(counts):
    """dsd-neo's access codes for a stop, most reported first, as
    {"kind", "value", "raw_kind", "n", "sources"}; at most 8. `counts` is
    trunk.Digital.access: (kind, value, raw_kind, source) -> reports, the
    source "api" (documented, during calls only) or "log" (every synced
    frame, in a format that is not a contract). Anything unexpected in it
    means no code, never a lost Heard entry."""
    try:
        merged = {}
        for (k, v, r, src), n in (counts or {}).items():
            # One code, whichever feed reported it: the log's reports carry
            # no kind number, the API's do.
            m = merged.setdefault((k, v), dict(kind=k, value=v, raw_kind=None, n=0, sources=[]))
            m["n"] += n
            if r is not None:
                m["raw_kind"] = r
            if src not in m["sources"]:
                m["sources"] = sorted(m["sources"] + [src])
        return sorted(merged.values(), key=lambda a: (-a["n"], a["kind"], a["value"]))[:8]
    except Exception:
        return []


def access_text(a):
    """NAC in hex, as it is written on the air and in the radio; the
    others in decimal. Same as trunk.access_text."""
    if not a:
        return ""
    return f"NAC {a['value']:03X}" if a["kind"] == "NAC" else f"{a['kind']} {a['value']}"


def _heard_extras(e):
    out = {}
    for k in HEARD_FLOATS:
        if isinstance(e.get(k), (int, float)) and not isinstance(e.get(k), bool):
            out[k] = float(e[k])
    for k in HEARD_STRS:
        if isinstance(e.get(k), str):
            out[k] = e[k][:80]
    for k in HEARD_JSON:
        v = e.get(k)
        if isinstance(v, (list, dict)) and len(json.dumps(v)) <= 4000:
            out[k] = v
    # An access code is matched on later (the program): its shape is checked.
    ok = lambda a: (isinstance(a, dict) and isinstance(a.get("kind"), str)
                    and isinstance(a.get("value"), int) and not isinstance(a.get("value"), bool))
    if "access" in out and not ok(out["access"]):
        del out["access"]
    if "accesses" in out:
        out["accesses"] = [a for a in out["accesses"] if ok(a)][:8] if isinstance(out["accesses"], list) else []
        if not out["accesses"]:
            del out["accesses"]
    return out

class Scanner:
    def __init__(self, radio=None, on_status=None, on_audio=None, on_log=None,
                 enabled=None, lockout_path=None, powered=True, settings_path=None,
                 tap=None, heard_path=None, digital=None, experimental=False,
                 recordings_dir=None, radios=None, open_radio=None, radio_id=None,
                 data_dir=None):
        # The radio. Given one (the tests, the simulator), it is used as
        # it is. Otherwise `radios` lists what is plugged in
        # (devices.available) and none is opened until one is chosen on
        # the page (the "radio" command) and Play pressed; `open_radio(id)`
        # opens it. The last choice is remembered and offered again only
        # if that same radio is plugged in.
        self.radio = radio if radio is not None else NoRadio()
        self.radios = list(radios or [])
        # What the Radio list says when it is empty because no driver
        # loaded (drivers.radio_list_note), rather than because nothing is
        # plugged in. Set by the server.
        self.radio_note = ""
        self.open_radio = open_radio
        self.radio_id = None
        self.experimental = experimental    # offers the signal checks below
        self.on_status = on_status or (lambda m: None)
        self.on_audio = on_audio or (lambda a: None)
        self.on_log = on_log or (lambda m: None)
        self.tap = tap                      # experimental classifier/recorder, or None
        self.digital = digital              # experimental dsd-neo (trunk.Digital), or None
        self._dig_stops = {}                # dsd-neo stop number -> Heard id, for late calls
        if digital:
            digital.on_tune = lambda hz: self.command("digital_tune", hz=hz)
        self.holds = 0
        # Every setting the page makes is saved as it is made and read back
        # here, so a new session starts where the last one left off. The
        # values below are for a first run. An explicit `enabled` (the
        # tests) wins over the saved groups.
        self.settings_path = settings_path
        saved = self._load_settings()
        # The data folder (paths.py): Heard, the skip list, the program, the
        # activity map and, in its audio_recordings/, the recordings. Given
        # one (the server), the page can choose another; it is saved. Without
        # one (the tests), heard_path and lockout_path say where each goes.
        self.data_default, self.data_dir = data_dir, None
        if data_dir:
            d = saved.get("data_dir") or data_dir
            if not self._writable(d):
                print(f"data folder {d}: cannot write there; using {data_dir}", flush=True)
                d = data_dir
            self.data_dir = os.path.abspath(os.path.expanduser(d))
            os.makedirs(self.data_dir, exist_ok=True)
            heard_path = os.path.join(self.data_dir, paths.HEARD_FILE)
            lockout_path = os.path.join(self.data_dir, paths.LOCKOUT_FILE)
            recordings_dir = recordings_dir or os.path.join(self.data_dir, paths.REC_SUBDIR)
        if radio is None:
            ids = {x["id"] for x in self.radios}
            want = radio_id or saved.get("radio")
            if want in ids:
                self.radio_id = want
                use_profile(devices.PROFILES[self._radio_entry(want)["profile"]])
        num = lambda k, d, lo, hi: min(hi, max(lo, float(saved.get(k, d))))
        self.enabled = set(enabled if enabled is not None else
                           [i for i in saved.get("enabled", []) if i in BY_ID]
                           if "enabled" in saved else
                           [b for b, v in BY_ID.items() if v["default"]])
        self.squelch_db = num("squelch", 10.0, 0, 60)   # bands may set their own
        self.band_sq = {k: v for k, v in saved.get("band_squelch", {}).items() if k in BY_ID}
        self.noise_sq = bool(saved.get("noise_squelch", True))
        self.p25_skip = bool(saved.get("p25_skip", True))
        self.use_skips = bool(saved.get("use_skips", True))
        self.hang_s = num("hang", 2.0, 0, 30)
        self.hold = saved.get("hold") if saved.get("hold") in HOLD_MODES else "timed"
        self.hold_s = num("hold_s", 10.0, 1, 600)
        self.skip_min = num("skip_min", SKIP_S / 60, *SKIP_MIN_RANGE)
        self.digital_on = bool(saved.get("digital", False)) and digital is not None
        # What noise squelch, P25 and the steady-carrier rule do with a
        # frequency they reject: "pass" (don't stop: pass over it for a
        # while) or "list" (add it to the skip list for good).
        self.check_action = saved.get("check_action") if saved.get("check_action") in ("pass", "list") else "pass"
        # Each check's own action (CHECK_ACTIONS). Settings from before
        # there was one per check take check_action for all, and "decode"
        # where Digital was on.
        acts = saved.get("actions") if isinstance(saved.get("actions"), dict) else {}
        self.actions = {}
        for k, allowed in CHECK_ACTIONS.items():
            v = acts.get(k)
            if v not in allowed and k == "trunk":
                v = allowed[0]                  # newer than check_action: its own default
            elif v not in allowed:
                v = "decode" if self.digital_on and "decode" in allowed else self.check_action
            if v == "decode" and digital is None:
                v = self.check_action
            self.actions[k] = v
        # The decoder itself, on or off: off, every check set to try it
        # plays and classifies instead, and program picks are not handed.
        self.decoder_on = bool(saved.get("decoder", True))
        if "actions" in saved:              # P25 decoding is the P25 check's action now
            self.digital_on = digital is not None and self.actions["p25"] == "decode" and (
                self.digital_on or not self.p25_skip)
        self.carrier_check = bool(saved.get("carrier_check", True))
        self.wide_check = bool(saved.get("wide_check", True))
        self.wide = []                      # [(lo_hz, hi_hz, until)]: wide signals seen lately
        self.trunk_check = bool(saved.get("trunk_check", True))
        # Skip P25 is off while Digital is on (decoding replaces it); this is
        # what it was before, to restore when Digital goes off.
        self.p25_before = saved.get("p25_before")
        self.page = saved.get("page", {}) if isinstance(saved.get("page"), dict) else {}
        # Tone filters on discovery were removed 2026-12-22: a discovery scan
        # records each stop's tone in Heard, and a program pick carries the
        # tone to stop on. A saved "tones" entry is ignored.
        x = saved.get("experimental") if isinstance(saved.get("experimental"), dict) else {}
        # Speech, Music and Other sound: each fires on what YAMNet hears.
        # Settings from when the check kept only the classes asked for
        # ("want") switch on the classes that were not asked for.
        sc = saved.get("sound_checks")
        if isinstance(sc, dict):
            self.sound_on = {k: bool(sc.get(k)) for k in SOUND_CHECKS}
        else:
            want = {"voice": "speech", "music": "music"}
            kept = {want[w] for w in x.get("want", []) if w in want}
            self.sound_on = {k: bool(kept) and k not in kept for k in SOUND_CHECKS}
        if self.tap:
            self.tap.command("record", {"on": x.get("recording", False)})
        self._sync_tap()
        self.skip_count = saved.get("skip_count") if saved.get("skip_count") in SKIP_COUNT else "running"
        self.stop_order = saved.get("stop_order") if saved.get("stop_order") in STOP_ORDER else "next"
        self.priority_on = bool(saved.get("priority", False))     # Discovery + priority
        self.preempt = saved.get("preempt") if saved.get("preempt") in PREEMPT else "pause"
        self.prio, self.prio_looks = {}, []                     # {f: band}, plan_looks
        self._prio_at = -PRIORITY_EVERY_S                       # radio clock of the last look
        self._idle_t = None
        # Static and steady-digital checks (experimental, audiofeat.py).
        self.static_check = experimental and bool(x.get("static_check", False))
        self.buzz_check = experimental and bool(x.get("digital_check", False))
        self.strikes = {}                   # (f, kind) -> verdicts in a row
        # Where recordings go: held audio (tap) and dsd-neo's decoded calls
        # (its digital/ subfolder). The page can change it; saved.
        self.rec_dir = None
        rd = saved.get("recordings_dir") or recordings_dir
        if rd and not self._set_rec_dir(rd) and recordings_dir and rd != recordings_dir:
            self._set_rec_dir(recordings_dir)     # the saved one is gone: the default
        self.paused = False                 # "Hold": no scanning; a lock stays put
        self.powered = powered              # Play / Stop: the radio streams or not
        self.lockout_path = lockout_path
        self.lockouts = self._load_lockouts()
        self.heard_path = heard_path
        self.heard = self._load_heard()     # newest first
        self.skips = {}                     # f -> clock time the skip ends
        self.skip_info = {}                 # f -> (why, "you" or "auto"), for the page
        self.cmds = queue.Queue()
        self.clock = 0.0                    # seconds of samples read
        self.parity = 0
        self.windows = []
        self.win_i = 0
        self.sweep_acc = 0.0                # sweep time, excluding time locked
        self.last_sweep_s = None
        self.sweeps = 0                     # completed sweeps, for timing them
        self.ovf_sweep = 0                  # driver overflows (samples dropped)
        self.ovf_listen = 0
        # The activity map lives beside Heard; the simulator keeps none on disk.
        self.activity = ActivityMap(os.path.join(os.path.dirname(heard_path), ACTIVITY_FILE)
                                    if heard_path else None)
        self.discover = bool(saved.get("discover", True))
        self.found = {}                     # f -> band dict, from the activity map
        self._found_seen = set()            # every frequency found, this session
        self._found_at = -1e9
        # The scanner program (program.py): a working copy beside Heard,
        # edited on the page's Program tab. Scanning it is a mode: its picks
        # and groups instead of the checked groups and found channels.
        self.program_path = (os.path.join(os.path.dirname(heard_path), PROGRAM_FILE)
                             if heard_path else None)
        self.program = self._load_program()
        self.program_run = bool(saved.get("program_run", False)) and self._program_scannable()
        self.chan = {}
        self._replan()
        self.locked = None                  # dict while locked
        self.center = None                  # where the tuner is
        self.last_window = None
        # Not saved, nor are power, Hold or a seek: every start is radio off,
        # scanning upward once Play is pressed.
        self.direction = 1                  # +1 scans up, -1 down
        self.seek = False                   # True: stop at the next signal and stay
        self.look = None                    # a seek's look into a DC-mask blind spot
        self.pos = None                     # cursor in Hz; None = start of the list
        # Strongest first: the hits stopped on in the window ahead of the
        # cursor, which stays where it was so the weaker ones there are
        # still visited. Emptied when the cursor moves.
        self.served = set()
        # Strongest first: (center, hits) from the first look at a window,
        # the only ones still to visit there. A hit that appears later
        # waits for the next sweep, so a busy window cannot hold the scan.
        self.pending = None

    # -- lockouts ---------------------------------------------------------
    def _load_lockouts(self):
        if self.lockout_path and os.path.exists(self.lockout_path):
            with open(self.lockout_path) as fh:
                return _reconcile_clock(_with_by(_tag_bands(json.load(fh), "mhz", 1e6)))
        return _with_by(_tag_bands([dict(d) for d in DEFAULT_LOCKOUTS], "mhz", 1e6))

    def _skip_freq(self, f, seconds, why, by="auto"):
        """Pass over f for `seconds` of radio time, noting why and who."""
        self.skips[f] = self.clock + seconds
        self.skip_info[f] = (why, by)

    def _act(self, kind):
        """What check `kind` does when it fires: its action, with "decode"
        read as "play" while the decoder is off or not installed."""
        a = self.actions.get(kind, self.check_action)
        if a == "decode" and (self.digital is None or not self.decoder_on):
            return "play"
        return a

    def _note(self, L, text):
        """A check fired on a stop set to play and classify: kept for its
        Heard entry, once."""
        n = L.setdefault("classified", [])
        # Once per check: the static check's note carries its flatness,
        # which differs on every verdict (a live run, 2026-12-22, noted
        # static 8 times on one stop).
        if text.split(" (")[0] not in (x.split(" (")[0] for x in n):
            n.append(text)

    def _encrypted_check(self, L):
        """Move on from a stop whose calls in progress are all encrypted and
        that has played nothing clear: nothing on it can be heard. Its Heard
        entry still says encrypted, with the system and talkgroup. Not on a
        frequency tuned by hand, a seek or Hold. True if released. Overnight
        on 2026-12-23/24, 21 such stops held 9 to 68 s each, 12 of them
        trunked calls followed to encrypted talkgroups."""
        calls = self.digital.calls
        if (not calls or not all(c.get("encrypted") for c in calls) or L["clear"]
                or L["voiced"] or L["manual"] or L.get("seek") or self.paused):
            return False
        self._release("encrypted, not decoded: moved on")
        return True

    def _cosync_check(self, L):
        """Release a digital stop whose only syncs are NXDN and dPMR together
        and no voice came by COSYNC_WAIT_S: a likely false sync (COSYNC).
        Not on a frequency tuned by hand, a program pick, a seek or Hold.
        True if released."""
        if (set(L["protos"]) != COSYNC or L["voiced"] or self.digital.calls
                or L["manual"] or L.get("seek") or L.get("prog") or L.get("hint")
                or L.get("priority") or self.paused or self.clock - L["dig_start"] < COSYNC_WAIT_S):
            return False
        why = "NXDN with dPMR only, no voice: likely a false sync"
        self._skip_freq(L.get("home", L["f"]), COSYNC_SKIP_S, why)
        self._release(why)
        return True

    def _trunk_check(self, L):
        """The trunking check, once dsd-neo has reported a control channel:
        True if the stop was released. Not on a frequency tuned by hand or
        a program pick with its digital mode, not during Hold, and not while
        a call plays: a call in progress finishes first."""
        if (not L["cc"] or L.get("trunk_done") or L["manual"] or L.get("seek") or L.get("hint")
                or self.paused or self.digital.calls):
            return False
        L["trunk_done"] = True
        if not self.trunk_check:
            return False
        why = "trunked control channel"
        if self._reject(L["f"], TRUNK_SKIP_S, why, "trunk"):
            self._release(f"trunk check: {why}")
            return True
        return False

    def _reject(self, f, seconds, why, kind=None):
        """Check `kind` fired on f: pass over it for `seconds`, skip it for
        the slider's time, or put it on the skip list, as that check's action
        says. Set to play and classify, only notes it. True if the stop is
        to be released."""
        act = self._act(kind) if kind else self.check_action
        held = self.paused and self.locked is not None and self.locked["f"] == f
        if act == "play" or held:
            # A backstop for _hold_stop: Hold keeps the stop it was pressed
            # on. Releasing it would leave the scan paused on nothing, so the
            # check's verdict becomes a note.
            if self.locked is not None and self.locked["f"] == f:
                self._note(self.locked, why)
            return False
        if act == "temp":
            self._skip_freq(f, self.skip_min * 60, f"{why} (temporary skip)")
            return True
        listed = any(lockout_covers(lo, f) for lo in self.lockouts)
        if act != "list" or not self.use_skips:
            # Not adding, or the list is not in use: pass over it for now.
            self._skip_freq(f, seconds, why)
        if act == "list" and not listed:
            self.lockouts.append(dict(mhz=round(f / 1e6, 6), why=f"{why[:1].upper()}{why[1:]}",
                                      added=_utc_now(), by="auto"))
            _tag_bands(self.lockouts, "mhz", 1e6)
            self.lockouts.sort(key=lambda d: d["mhz"])
            self._save_lockouts()
        return True

    # -- the scanner program (program.py) -------------------------------------
    def _load_program(self):
        if self.program_path and os.path.exists(self.program_path):
            try:
                return prog.load(self.program_path)
            except (OSError, prog.ProgramError) as e:
                # Kept aside, not overwritten: the next save starts afresh.
                bad = self.program_path + ".unreadable"
                os.replace(self.program_path, bad)
                print(f"program: {self.program_path} unreadable ({e}); moved to {bad}", flush=True)
        return prog.new()

    def _program_scannable(self):
        return bool(self.program["picks"] or self.program["groups"])

    def _prog_at(self, f, band):
        """The running program's (picks, skips) on f, for the stop's verdict
        (program.decide); None when no program runs or nothing there has a
        say. A frequency a program group covers and no pick names is an
        include of anything: its picks, when it has some, say what plays."""
        if not self.program_run and not (band.get("priority") and self._priority_active()):
            return None
        picks = self._picks_at(f)
        skips = [x for x in self.program["skips"] if abs(x["hz"] - f) <= LOCKOUT_TOL_HZ
                 and not prog.whole(x)]
        if not picks and band.get("id") != "program":
            if not skips:
                return None
            picks = [dict(hz=f, mode=band.get("mode") or "NFM")]
        return (picks, skips) if picks or skips else None

    def _prog_tones(self, rows):
        """The tones the page shows a program stop waiting for."""
        if not rows or any(p.get("tone") is None and not p.get("digital") for p in rows[0]):
            return None
        t = sorted({float(p["tone"]) for p in rows[0] if p.get("tone")})
        return t or None

    def _picks_at(self, f):
        """The running program's picks on f: one per tone."""
        return [p for p in self.program["picks"] if abs(p["hz"] - f) <= LOCKOUT_TOL_HZ]

    def _program_changed(self, replan=False):
        prog.touch(self.program)
        if self.program_path:
            prog.save(self.program_path, self.program)
        if self.program_run and not self._program_scannable():
            self.program_run, replan = False, True
            self.on_log(dict(type="notice", text="The program is empty; scanning the checked groups again"))
        if replan:
            self._replan()
        else:
            self._plan_priority()                  # a pick's priority flag may have changed
        self.on_log(dict(type="program", program=self.program, running=self.program_run))

    def _program_cmd(self, kw):
        """The Program tab: op is new, load, meta, add, update, remove,
        groups or run."""
        op, P = kw.get("op"), self.program
        note = lambda t: self.on_log(dict(type="notice", text=t))
        hz = kw.get("hz")
        if hz is not None:
            try:
                hz = int(round(float(hz)))
            except (TypeError, ValueError):
                return note("Not a frequency")
        kind = "skips" if kw.get("kind") == "skip" else "picks"
        if op == "new":
            self.program = prog.new(kw.get("name") or "My program")
            self.program_run = False
            return self._program_changed(replan=True)
        if op == "load":
            try:
                doc = (prog.loads(kw["text"]) if isinstance(kw.get("text"), str)
                       else prog.validate(kw.get("doc")))
            except prog.ProgramError as e:
                return note(f"Not loaded: {e}")
            self.program = doc
            self.program_run = self.program_run and self._program_scannable()
            note(f"Loaded {doc['name']}: {len(doc['picks'])} picks, {len(doc['groups'])} groups, "
                 f"{len(doc['skips'])} skips")
            return self._program_changed(replan=True)
        if op == "meta":
            if "name" in kw:
                P["name"] = prog._text(kw["name"], prog.NAME_MAX) or P["name"]
            if "notes" in kw:
                P["notes"] = prog._text(kw["notes"], prog.NOTES_MAX)
            return self._program_changed(replan=self.program_run)
        # A row is named by its frequency, tone and code (a skip also by its
        # digital mode). "tone", "code" and "digital" in a command give the
        # new row's; "at_tone", "at_code" and "at_digital" name the row an
        # update or remove is for. Absent: whatever it has.
        def tone_of(v):
            t = None if v in (None, "", "any") else float(v)
            if t is not None and t not in CTCSS_HZ:
                raise prog.ProgramError(f"{t} Hz is not a CTCSS tone")
            return t
        try:
            tone = tone_of(kw["tone"]) if "tone" in kw else prog.ANY
            code = prog.parse_code(kw["code"]) if "code" in kw else prog.ANY
            tgs = prog.parse_talkgroups(kw.get("talkgroups"))
            at = dict(tone=(None if kw["at_tone"] in (None, "") else float(kw["at_tone"]))
                      if "at_tone" in kw else prog.ANY,
                      code=prog.parse_code(kw["at_code"]) if "at_code" in kw else prog.ANY,
                      digital=(kw["at_digital"] or None) if "at_digital" in kw else prog.ANY)
        except (TypeError, ValueError) as e:
            return note(f"Not a tone: {e}")
        except prog.ProgramError as e:
            return note(str(e))
        dig = kw.get("digital") if kw.get("digital") in prog.DIGITAL else None
        if op == "add" and hz is not None:
            if kind == "picks":
                while (j := next((k for k, x in enumerate(P["skips"])
                                  if abs(x["hz"] - hz) <= prog.MATCH_HZ and prog.whole(x)), None)) is not None:
                    P["skips"].pop(j)       # a frequency skipped whole is a pick or a skip, not both
                i = prog.find(P["picks"], hz, tone=tone, code=code)
                if kw.get("from") == "hand":
                    # Typed on the Program tab: what the operator says, not
                    # what was heard.
                    mode = kw.get("mode") if kw.get("mode") in prog.MODES else band_for(hz)["mode"]
                    if mode not in prog.MODES:
                        mode = "NFM"
                    p = dict(hz=hz, mode=mode, source="set")
                    if band_for(hz).get("id"):
                        p["group"] = band_for(hz)["id"]
                    if kw.get("name"):
                        p["name"] = prog._text(kw["name"], prog.NAME_MAX)
                    if dig and mode == "NFM":
                        p["digital"] = dig
                        p["analog"] = bool(kw.get("analog"))
                    for k, v in (("tone", tone), ("code", code)):
                        if v is not prog.ANY and v is not None:
                            p[k] = v
                    if tgs:
                        p["talkgroups"] = tgs
                    try:
                        prog._conditions(p, "the pick", "picks")
                    except prog.ProgramError as e:
                        return note(str(e))
                    ev = prog.evidence(self.heard, hz)
                    if ev:
                        p["evidence"] = ev
                    if i is not None:
                        P["picks"][i] = p
                        note(f"{hz / 1e6:.4f} MHz was already in the program; replaced")
                        i = -1
                else:
                    p = prog.pick_from_heard(self.heard, hz, mode=kw.get("mode"),
                                             group=band_for(hz).get("id"), tone=tone, code=code)
                    if tgs:
                        p["talkgroups"] = tgs
                if i == -1:
                    pass
                elif i is not None and tgs and not P["picks"][i].get("talkgroups"):
                    what = prog.describe(P["picks"][i])
                    return note(f"{hz / 1e6:.4f} MHz{' with ' + what if what else ''} already plays "
                                "every talkgroup; set its talkgroups on the Program tab to narrow it")
                elif i is not None:
                    old = P["picks"][i]     # already there: fresher evidence, and any talkgroups added
                    if "evidence" in p:
                        old["evidence"] = p["evidence"]
                    if tgs:
                        old["talkgroups"] = sorted(set(old.get("talkgroups") or []) | set(tgs))
                    what = prog.describe(old)
                    note(f"{hz / 1e6:.4f} MHz{' with ' + what if what else ''} is already in the program; "
                         + ("its talkgroups are added" if tgs else "its evidence is updated"))
                else:
                    P["picks"].append(p)
            else:
                cond = {k: v for k, v in (("digital", dig), ("tone", tone), ("code", code), ("talkgroups", tgs))
                        if v is not prog.ANY and v is not None}
                i = prog.find(P["skips"], hz, tone=cond.get("tone"), code=cond.get("code"),
                              digital=cond.get("digital"))
                if not cond:
                    # The frequency itself: its picks go, they could not play.
                    while (j := prog.find(P["picks"], hz)) is not None:
                        P["picks"].pop(j)
                if i is not None:
                    old = P["skips"][i]
                    if tgs:
                        old["talkgroups"] = sorted(set(old.get("talkgroups") or []) | set(tgs))
                else:
                    lo = next((x for x in self.lockouts if lockout_covers(x, hz)), None)
                    why = kw.get("why") or (lo or {}).get("why") or "added from Heard"
                    sk = dict(hz=hz, why=prog._text(why, prog.NAME_MAX), **cond)
                    try:
                        prog._conditions(sk, "the skip", "skips")
                    except prog.ProgramError as e:
                        return note(str(e))
                    P["skips"].append(sk)
            P[kind].sort(key=prog._sort_key)
            return self._program_changed(replan=self.program_run)
        if op == "update" and hz is not None:
            i = prog.find(P[kind], hz, 0, tone=at["tone"], code=at["code"],
                          digital=at["digital"] if kind == "skips" else prog.ANY)
            if i is None:
                return note(f"{hz / 1e6:.4f} MHz is not in the program")
            it, fields = P[kind][i], kw.get("fields") or {}
            before = dict(it)
            if kind == "picks" and "priority" in fields:
                if fields["priority"]:
                    it["priority"] = True
                else:
                    it.pop("priority", None)
            for k in ("name", "notes", "why"):
                if k in fields:
                    t = prog._text(fields[k], prog.NOTES_MAX if k == "notes" else prog.NAME_MAX)
                    if t:
                        it[k] = t
                    else:
                        it.pop(k, None)
            if kind == "picks" and fields.get("mode") in prog.MODES and fields["mode"] != it["mode"]:
                it["mode"], it["source"] = fields["mode"], "set"
            if "digital" in fields:
                d = fields["digital"]
                if d in prog.DIGITAL and (kind == "skips" or it["mode"] == "NFM"):
                    it["digital"] = d
                    if kind == "picks":
                        it["source"] = "set"
                        it.setdefault("analog", False)
                elif not d:
                    it.pop("digital", None)
                    it.pop("analog", None)
            if kind == "picks" and "analog" in fields and it.get("digital"):
                it["analog"], it["source"] = bool(fields["analog"]), "set"
            if kind == "picks" and fields.get("mode") and fields["mode"] != "NFM":
                for k in ("digital", "analog", "code", "talkgroups"):
                    it.pop(k, None)
            try:
                if "tone" in fields:
                    t = None if fields["tone"] in (None, "") else float(fields["tone"])
                    it["tone"] = t if t in CTCSS_HZ else None
                if "code" in fields:
                    it["code"] = prog.parse_code(fields["code"])
                if "talkgroups" in fields:
                    it["talkgroups"] = prog.parse_talkgroups(fields["talkgroups"])
                prog._conditions(it, f"{it['hz'] / 1e6:.4f} MHz", kind)
            except (TypeError, ValueError, prog.ProgramError) as e:
                it.clear(); it.update(before)
                return note(str(e) if isinstance(e, prog.ProgramError) else "Not a tone")
            # Its new name must be free: one row per frequency, tone and code.
            k = prog.ident(it, kind)
            if any(x is not it and prog.ident(x, kind) == k for x in P[kind]):
                it.clear(); it.update(before)
                what = prog.describe(dict(tone=k[1], code=dict(zip(("kind", "value"), k[2])) if k[2] else None))
                return note(f"{hz / 1e6:.4f} MHz already has a {kind[:-1]} with " + (what or "no tone or code"))
            if kind == "skips" and prog.whole(it):
                while (j := prog.find(P["picks"], it["hz"], 0)) is not None:
                    P["picks"].pop(j)
            P[kind].sort(key=prog._sort_key)
            return self._program_changed(replan=self.program_run)
        if op == "remove" and hz is not None:
            i = prog.find(P[kind], hz, 0, tone=at["tone"], code=at["code"],
                          digital=at["digital"] if kind == "skips" else prog.ANY)
            if i is not None:
                P[kind].pop(i)
            return self._program_changed(replan=True)
        if op == "groups":
            if kw.get("add"):
                ids = P["groups"] + list(kw["add"] if isinstance(kw["add"], list) else [kw["add"]])
            elif kw.get("take"):
                ids = list(self.enabled)
            else:
                ids = kw.get("ids", [])
            P["groups"] = sorted(g for g in set(ids) if g in BY_ID)
            return self._program_changed(replan=self.program_run)
        if op == "run":
            on = bool(kw.get("on"))
            if on and not self._program_scannable():
                return note("The program has no picks or groups to scan yet")
            self.program_run = on
            if on:
                self.priority_on = False            # Program watches its priority picks itself
            self._replan()
            self._save_settings()
            if self.locked and not self.locked.get("manual"):
                self._release("program " + ("on" if on else "off"))
            self.on_log(dict(type="program", program=self.program, running=self.program_run))

    @staticmethod
    def _writable(path):
        """True if `path` is a folder that can be written to (created if
        missing)."""
        p = os.path.abspath(os.path.expanduser(str(path or "").strip()))
        try:
            if not str(path or "").strip() or len(p) > 1024:
                raise OSError("no folder given")
            os.makedirs(p, exist_ok=True)
            probe = os.path.join(p, ".sdrscannerpy-write-test")
            with open(probe, "w"):
                pass
            os.remove(probe)
        except OSError:
            return False
        return True

    def _set_rec_dir(self, path):
        """Point the recordings at `path` (created if missing); False, with
        a notice on the page, if it cannot be written to."""
        p = os.path.abspath(os.path.expanduser(str(path or "").strip()))
        if not self._writable(p):
            self.on_log(dict(type="notice", text=f"Recordings folder {p}: cannot write there"))
            return False
        self.rec_dir = p
        if self.tap is not None:
            self.tap.rec_dir = p
        if self.digital is not None and hasattr(self.digital, "rec_dir"):
            self.digital.rec_dir = os.path.join(p, "digital")
        return True

    def _set_data_dir(self, path):
        """Keep Heard, the skip list, the program and the activity map in
        `path` from now on. A folder that already holds them is opened: its
        lists replace these. An empty one is given a copy of these. The old
        folder is left as it is. Recordings follow when they were in the
        old folder's audio_recordings/; a folder chosen for them stays."""
        if not self.data_dir:
            return False
        p = os.path.abspath(os.path.expanduser(str(path or "").strip()))
        if p == self.data_dir:
            return False
        if not self._writable(p):
            self.on_log(dict(type="notice", text=f"Data folder {p}: cannot write there"))
            return False
        if self.locked:
            self._release("data folder changed")
        self.activity.save()
        rec_followed = self.rec_dir == os.path.join(self.data_dir, paths.REC_SUBDIR)
        opened = paths.has_data(p)
        self.data_dir = p
        self.heard_path = os.path.join(p, paths.HEARD_FILE)
        self.lockout_path = os.path.join(p, paths.LOCKOUT_FILE)
        self.program_path = os.path.join(p, PROGRAM_FILE)
        act = os.path.join(p, ACTIVITY_FILE)
        if opened:
            self.heard = self._load_heard()
            self.lockouts = self._load_lockouts()
            self.program = self._load_program()
            self.program_run = self.program_run and self._program_scannable()
            self.activity = ActivityMap(act)
            self.found, self._found_seen, self._found_at = {}, set(), -1e9
            self._replan()
        else:
            self._save_heard()
            self._save_lockouts()
            prog.save(self.program_path, self.program)
            self.activity.path = act
            self.activity.save()
        if rec_followed:
            self._set_rec_dir(os.path.join(p, paths.REC_SUBDIR))
        self.on_log(dict(type="notice", text=(f"Opened the data in {p}" if opened else
                                              f"Data now kept in {p}")))
        return True

    def recording_file(self, hid, n):
        """The file of a Heard entry's recording: n = 0 the stop's own,
        1... its decoded digital calls. None unless that entry names it, so
        the page can play only what the scanner recorded."""
        h = next((x for x in list(self.heard) if x.get("id") == hid), None)
        if not h:
            return None
        if n == 0 and h.get("recording"):
            folder, name = h.get("recording_dir") or self.rec_dir, h["recording"]
        elif 1 <= n <= len(h.get("calls") or []):
            folder = h.get("calls_dir") or (self.rec_dir and os.path.join(self.rec_dir, "digital"))
            name = h["calls"][n - 1].get("file")
        else:
            return None
        if not folder or not name or os.path.basename(name) != name:
            return None
        path = os.path.join(folder, name)
        return path if os.path.isfile(path) else None

    def temp_skips(self):
        """The temporary skips still running, for the Skip list tab."""
        for f in [f for f, end in self.skips.items() if end <= self.clock]:
            del self.skips[f]
            self.skip_info.pop(f, None)
        out = []
        for f, end in sorted(self.skips.items()):
            why, by = self.skip_info.get(f, ("", "auto"))
            out.append(dict(mhz=f / 1e6, left=round(end - self.clock), why=why, by=by,
                            band=band_for(f)["id"]))
        return out

    def _load_heard(self):
        if self.heard_path and os.path.exists(self.heard_path):
            with open(self.heard_path) as fh:
                return _tag_bands(json.load(fh), "f", 1)
        return []

    def _archive_path(self):
        return (os.path.join(os.path.dirname(self.heard_path), HEARD_ARCHIVE)
                if self.heard_path else None)

    def _trim_heard(self):
        """Keep the newest HEARD_MAX entries in Heard; append the older ones
        to the archive (JSON lines, oldest first) instead of dropping them,
        so a long run loses no observation."""
        over = self.heard[HEARD_MAX:]
        if not over:
            return
        path = self._archive_path()
        if path:
            with open(path, "a") as fh:
                for h in reversed(over):
                    fh.write(json.dumps(h) + "\n")
        del self.heard[HEARD_MAX:]

    def _save_heard(self):
        if self.heard_path:
            tmp = self.heard_path + ".tmp"
            with open(tmp, "w") as fh:
                json.dump(self.heard, fh)
            os.replace(tmp, self.heard_path)

    def _import_heard(self, entries):
        """Merge entries from a file by id; returns how many were usable."""
        have = {h["id"]: h for h in self.heard}
        n = 0
        for e in entries if isinstance(entries, list) else []:
            try:
                f = int(round(float(e["f"])))
                h = dict(id=str(e.get("id") or f"{e.get('utc', '')}-{f}"), f=f,
                         utc=str(e.get("utc", "")), time=str(e.get("time", "")),
                         group=str(e.get("group", "")), demod=str(e.get("demod", "")),
                         seconds=float(e.get("seconds", 0)), peak=float(e.get("peak", 0)),
                         why=str(e.get("why", "")), rejected=bool(e.get("rejected", False)),
                         tone=e.get("tone") if e.get("tone") in CTCSS_HZ else None,
                         note=str(e.get("note", ""))[:NOTE_MAX], type="log")
                h.update(_heard_extras(e))
            except (KeyError, TypeError, ValueError):
                continue
            if h["id"] in have and not h["note"]:
                h["note"] = have[h["id"]].get("note", "")   # keep a note made here
            have[h["id"]] = h
            n += 1
        self.heard = _tag_bands(sorted(have.values(), key=lambda h: (h.get("utc", ""), h["id"]),
                                       reverse=True), "f", 1)
        self._trim_heard()
        self._save_heard()
        return n

    def _import_lockouts(self, entries):
        """Merge skip-list entries from a file; returns how many were usable."""
        n = 0
        lo_, hi_ = FREQ_RANGE_MHZ
        for e in entries if isinstance(entries, list) else []:
            try:
                mhz = round(float(e["mhz"]), 4)
            except (KeyError, TypeError, ValueError):
                continue
            to = None
            if e.get("to_mhz") is not None:
                r = lockout_range(mhz, e["to_mhz"])
                if r is None:
                    continue
                mhz, to = r
            if not lo_ <= mhz <= hi_:
                continue
            why = str(e.get("why", "Imported"))[:NOTE_MAX]
            note = str(e.get("note", ""))[:NOTE_MAX]
            cur = next((x for x in self.lockouts if lockout_is(x, mhz, to)), None) if to is not None else \
                next((x for x in self.lockouts if x.get("to_mhz") is None
                      and abs(x["mhz"] - mhz) * 1e6 <= LOCKOUT_TOL_HZ), None)
            if cur:
                cur["why"] = why or cur["why"]
                if note:
                    cur["note"] = note
            else:
                added = str(e.get("added", ""))[:20] or _utc_now()
                self.lockouts.append(dict(mhz=mhz, why=why, added=added, by="import",
                                          **({"to_mhz": to} if to is not None else {}),
                                          **({"note": note} if note else {})))
            n += 1
        self.lockouts.sort(key=lambda d: d["mhz"])
        self._save_lockouts()
        return n

    def _load_settings(self):
        if self.settings_path and os.path.exists(self.settings_path):
            try:
                with open(self.settings_path) as fh:
                    d = json.load(fh)
                return d if isinstance(d, dict) else {}
            except (OSError, ValueError):
                return {}                   # a damaged file: start from defaults
        return {}

    def _note_run(self):
        """A line in the data folder's runs file for this Play: the time
        (UTC), the version, the radio by model (no serial, no id) and the
        settings, so a run's conditions are kept beside its Heard. Nothing
        here may stop Play."""
        if not self.data_dir:
            return
        try:
            s = self._settings()
            for k in ("radio", "data_dir", "recordings_dir"):
                s.pop(k, None)
            e = self._radio_entry(self.radio_id) if self.radio_id else None
            line = dict(started=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        version=paths.version(),
                        radio=(e or {}).get("label", ""), profile=(e or {}).get("profile", ""),
                        settings=s)
            os.makedirs(self.data_dir, exist_ok=True)
            with open(os.path.join(self.data_dir, paths.RUNS_FILE), "a") as fh:
                fh.write(json.dumps(line, sort_keys=True) + "\n")
        except Exception as ex:  # noqa: BLE001  (a record of the run, never a reason to stop it)
            print(f"runs: could not note this run: {type(ex).__name__}: {ex}", flush=True)

    def _settings(self):
        """The settings as they are saved, as a dict."""
        d = dict(enabled=sorted(self.enabled), squelch=self.squelch_db, hang=self.hang_s,
                 hold=self.hold, hold_s=self.hold_s,
                 band_squelch=self.band_sq, noise_squelch=self.noise_sq,
                 p25_skip=self.p25_skip, use_skips=self.use_skips, page=self.page,
                 skip_min=self.skip_min, digital=self.digital_on,
                 check_action=self.check_action, p25_before=self.p25_before,
                 discover=self.discover, radio=self.radio_id,
                 actions=self.actions, carrier_check=self.carrier_check, trunk_check=self.trunk_check,
                 wide_check=self.wide_check, program_run=self.program_run, decoder=self.decoder_on,
                 sound_checks=self.sound_on, skip_count=self.skip_count,
                 stop_order=self.stop_order, priority=self.priority_on, preempt=self.preempt)
        x = {}
        if self.tap:
            t = self.tap.state()
            x.update(recording=t["recording"])
        if self.experimental:
            x.update(static_check=self.static_check, digital_check=self.buzz_check)
        if self.rec_dir and not (self.data_dir and self.rec_dir == os.path.join(
                self.data_dir, paths.REC_SUBDIR)):
            d["recordings_dir"] = self.rec_dir       # chosen, not the default
        if self.data_dir and self.data_dir != os.path.abspath(self.data_default):
            d["data_dir"] = self.data_dir
        if x:
            d["experimental"] = x
        return d

    def _save_settings(self):
        if self.settings_path:
            d = self._settings()
            tmp = self.settings_path + ".tmp"
            with open(tmp, "w") as fh:
                json.dump(d, fh, indent=1)
            os.replace(tmp, self.settings_path)

    def squelch_for(self, band):
        """The band's own squelch if it has one, else the default."""
        return self.band_sq.get(band.get("id"), self.squelch_db)

    def _save_lockouts(self):
        _tag_bands(self.lockouts, "mhz", 1e6)
        if self.lockout_path:
            with open(self.lockout_path, "w") as fh:
                json.dump(self.lockouts, fh, indent=1)

    def is_locked_out(self, f, skips=True):
        """On the skip list (while it is in use), on the running program's
        skips, or skipped for a while."""
        if self.use_skips and any(lockout_covers(lo, f) for lo in self.lockouts):
            return True
        if self.program_run and any(abs(f - x["hz"]) <= LOCKOUT_TOL_HZ and prog.whole(x)
                                    for x in self.program["skips"]):
            return True
        if not skips:
            return False
        return any(abs(f - s) <= LOCKOUT_TOL_HZ and self.clock < end
                   for s, end in self.skips.items())

    # -- commands from the web page, applied in the radio thread ------------
    def command(self, name, /, **kw):
        self.cmds.put((name, kw))

    # Commands that change a saved setting.
    SAVED = ("radio", "check", "bands", "squelch", "band_squelch", "hang", "noise_squelch", "p25_skip",
             "use_skips", "hold", "page", "want", "record", "skip_min", "digital",
             "check_action", "static_check", "digital_check", "recordings_dir", "discover",
             "program", "data_dir", "skip_count", "stop_order", "priority", "preempt")

    # -- choosing the radio -------------------------------------------------
    def _radio_entry(self, rid):
        return next((x for x in self.radios if x["id"] == rid), None)

    def _find_radios(self):
        try:
            return self.find_radios() if hasattr(self, "find_radios") else self.radios
        except Exception as e:
            self.on_log(dict(type="notice", text=f"Could not list radios: {e}"))
            return self.radios

    def _close_radio(self):
        if not isinstance(self.radio, NoRadio):
            try:
                self.radio.close()
            except Exception as e:
                print(f"radio: close failed: {e}", flush=True)
            self.radio = NoRadio()
            print("radio: closed", flush=True)

    def _open_chosen(self):
        """Open the chosen radio for Play; False (and a notice) if none is
        chosen or it will not open."""
        if not self.radio_id or not self.open_radio:
            self.on_log(dict(type="notice", text="Choose a radio first"))
            return False
        e = self._radio_entry(self.radio_id)
        try:
            self.radio = self.open_radio(self.radio_id)
        except Exception as ex:
            self.radio = NoRadio()
            self.on_log(dict(type="notice", text=f"Could not open {e['label']}: {ex}"))
            return False
        print(f"radio: {e['label']} open", flush=True)
        # A radio not yet measured: its real rate and tuning range.
        fs = getattr(self.radio, "chosen_fs", None)
        rng = getattr(self.radio, "tune_range", None)
        if fs and rng:
            p = PROFILE.refined(fs, *rng)
            if p is not PROFILE:
                print(f"radio: {fs / 1e6:g} MS/s, tunes {p.freq_range_hz[0] / 1e6:g} to "
                      f"{p.freq_range_hz[1] / 1e6:g} MHz", flush=True)
                use_profile(p)
                self.lockouts = _reconcile_clock(self.lockouts)
                self.center = self.look = None
                self._replan()
                self.on_log(dict(type="radio", id=self.radio_id, label=e["label"]))
        return True

    def _choose_radio(self, rid):
        """Switch to radio `rid`: let go of the current one, build the
        scanner for the new one's profile, and play on if playing."""
        e = self._radio_entry(rid)
        if e is None:
            self.on_log(dict(type="notice", text="That radio is not plugged in; look again"))
            return
        if rid == self.radio_id and not isinstance(self.radio, NoRadio):
            return
        was_on = self.powered
        if self.locked:
            self._release("radio changed")
        self.powered = False
        self._close_radio()
        use_profile(devices.PROFILES[e["profile"]])
        self.radio_id = rid
        self.lockouts = _reconcile_clock(self.lockouts)
        self._save_lockouts()
        self.center = self.look = None
        self._replan()
        if was_on:
            self.powered = self._open_chosen()
        self.on_log(dict(type="radio", id=rid, label=e["label"]))

    def _decoding(self):
        """True if any check hands what it finds to dsd-neo."""
        return self.digital is not None and self.decoder_on and (
            self.digital_on or any(self._act(k) == "decode" for k in CHECK_ACTIONS))

    def _sync_tap(self):
        """The classifier listens while any of Speech, Music and Other sound
        is on (or recording)."""
        if self.tap is not None:
            self.tap.fire = {k for k, on in self.sound_on.items() if on}

    def _set_check(self, name, on=None, action=None):
        """One check of the signal chain: on or off, and its action."""
        if name == "skiplist":
            if on is not None:
                self.use_skips = bool(on)
            return
        if name == "wide":
            if on is not None:
                self.wide_check = bool(on)
                if not self.wide_check:
                    self.wide = []
            return
        if name == "decoder":
            if on is not None:
                self.decoder_on = bool(on)
                self._set_check("p25")          # its decode follows the decoder
            return
        if name not in CHECK_ACTIONS:
            return
        if action is not None and action in CHECK_ACTIONS[name]:
            if action == "decode" and self.digital is None:
                self.on_log(dict(type="notice", text="The digital decoder is not installed: "
                                                     + DSD_NEO_HOW))
            else:
                self.actions[name] = action
        if name in SOUND_CHECKS and on is not None:
            self.sound_on[name] = bool(on)
            self._sync_tap()
        elif name == "noise" and on is not None:
            self.noise_sq = bool(on)
        elif name == "static" and on is not None and self.experimental:
            self.static_check = bool(on)
        elif name == "digital" and on is not None and self.experimental:
            self.buzz_check = bool(on)
        elif name == "carrier" and on is not None:
            self.carrier_check = bool(on)
        elif name == "trunk" and on is not None:
            self.trunk_check = bool(on)
        elif name == "p25":
            # The P25 check finds P25; its action decodes it (dsd-neo, trunk
            # following) or passes it over or lists it.
            p25_on = (self.p25_skip or self.digital_on) if on is None else bool(on)
            dec = p25_on and self._act("p25") == "decode"
            self.digital_on, self.p25_skip = dec, p25_on and not dec
        # A digital stop ends when the decoder goes off, or when no check
        # hands to it any more; a program pick's own mode keeps it.
        L = self.locked
        if L and L.get("digital") and (not self.decoder_on or (
                not L.get("hint") and not self.digital_on and not self._decoding())):
            self._release("decoder off" if not self.decoder_on else "no check set to the decoder")

    def _apply(self, name, kw):
        self._apply_one(name, kw)
        if name in self.SAVED:
            self._save_settings()

    def _apply_one(self, name, kw):
        if name == "bands":
            self.enabled = set(i for i in kw["ids"] if i in BY_ID)
            self._replan()
        elif name == "squelch":
            self.squelch_db = min(60.0, max(0.0, float(kw["db"])))
        elif name == "page":
            # The page's own preferences (volume, tuning step, ...), kept
            # with the rest so they survive a new browser or a cleared cache.
            prefs = kw.get("prefs")
            if isinstance(prefs, dict) and len(json.dumps(prefs)) < 4000:
                self.page.update(prefs)
        elif name == "band_squelch":
            bid = kw.get("id")
            if bid in BY_ID:
                if kw.get("db") is None:
                    self.band_sq.pop(bid, None)          # back to the default
                else:
                    self.band_sq[bid] = min(60.0, max(0.0, float(kw["db"])))
        elif name == "skip_min":
            self.skip_min = min(SKIP_MIN_RANGE[1], max(SKIP_MIN_RANGE[0], float(kw["min"])))
        elif name == "check_action":
            # One action for every check (the older control): the ones not
            # handing to the decoder take it.
            if kw.get("action") in ("pass", "list"):
                self.check_action = kw["action"]
                for k, v in self.actions.items():
                    if v != "decode":
                        self.actions[k] = kw["action"]
        elif name == "program":
            self._program_cmd(kw)
        elif name == "skip_count":
            if kw.get("mode") in SKIP_COUNT:
                self.skip_count = kw["mode"]
        elif name == "stop_order":
            if kw.get("mode") in STOP_ORDER:
                self.stop_order = kw["mode"]
        elif name == "priority":
            # Discovery + priority: the checked groups, with the program's
            # priority picks watched. Turning it on leaves Program mode.
            self.priority_on = bool(kw.get("on"))
            if self.priority_on and self.program_run:
                self.program_run = False
                self._replan()
                self.on_log(dict(type="program", program=self.program, running=self.program_run))
            self._plan_priority()
        elif name == "preempt":
            if kw.get("mode") in PREEMPT:
                self.preempt = kw["mode"]
        elif name == "check":
            self._set_check(kw.get("name"), kw.get("on"), kw.get("action"))
        elif name == "data_dir":
            if self._set_data_dir(kw.get("path")):
                # The page starts over from the new folder's lists.
                self.on_log(dict(type="data_dir", path=self.data_dir))
        elif name == "recordings_dir":
            if self._set_rec_dir(kw.get("path")):
                self.on_log(dict(type="notice", text=f"Recordings now go to {self.rec_dir}"))
        elif name in ("static_check", "digital_check") and self.experimental:
            setattr(self, "static_check" if name == "static_check" else "buzz_check", bool(kw["on"]))
        elif name == "digital":
            on = bool(kw["on"]) and self.digital is not None
            if on and not self.digital_on:
                self.p25_before, self.p25_skip = self.p25_skip, False
            elif not on and self.digital_on:
                self.p25_skip = self.p25_before if self.p25_before is not None else True
                self.p25_before = None
            self.digital_on = on
            # The older Digital button: decoding for every check that can.
            for k, allowed in CHECK_ACTIONS.items():
                if "decode" in allowed:
                    if on:
                        self.actions[k] = "decode"
                    elif self.actions[k] == "decode":
                        self.actions[k] = self.check_action
            if not self.digital_on and self.locked and self.locked.get("digital"):
                self._release("digital off")
        elif name == "digital_tune":
            # dsd-neo following a call: from its rigctl thread, through here.
            if self.locked and self.locked.get("digital"):
                self._retune(int(kw["hz"]))
        elif name == "hang":
            self.hang_s = min(30.0, max(0.0, float(kw["s"])))
        elif name == "p25_skip" and self.digital_on:
            pass                                # off while Digital decodes P25
        elif name in ("noise_squelch", "p25_skip", "use_skips"):
            setattr(self, {"noise_squelch": "noise_sq", "p25_skip": "p25_skip",
                           "use_skips": "use_skips"}[name], bool(kw["on"]))
        elif name == "hold":
            if kw.get("mode") in HOLD_MODES:
                self.hold = kw["mode"]
            if "s" in kw:
                self.hold_s = min(600.0, max(1.0, float(kw["s"])))
            # Takes effect at once: the signal playing now follows the new
            # rule, even one tuned by hand or found with < or >. Only the
            # Hold button keeps a channel regardless.
            self.seek = False
            if self.locked:
                self.locked["park"] = False
        elif self.tap and name in self.tap.COMMANDS:
            self.tap.command(name, kw)
        elif name == "radio":
            self._choose_radio(kw.get("id"))
        elif name == "radios_refresh":
            if self.powered:
                self.on_log(dict(type="notice", text="Stop the radio before looking for radios again"))
            elif self.open_radio:
                self.radios = self._find_radios()
                if self.radio_id not in {x["id"] for x in self.radios}:
                    self._close_radio()
                    self.radio_id = None
                self.on_log(dict(type="radios", radio_id=self.radio_id, radio_note=self.radio_note,
                                 radios=[dict(id=x["id"], label=x["label"], profile=x["profile"])
                                         for x in self.radios]))
                self.on_log(dict(type="notice", text=f"Radios found: {len(self.radios)}"))
        elif name == "power":
            on = bool(kw["on"])
            if on and isinstance(self.radio, NoRadio) and not self._open_chosen():
                on = False
            if on and not self.powered:
                self._note_run()
            self.powered = on
            if not self.powered:
                self.activity.save()
            if not self.powered and hasattr(self.radio, "stop_stream"):
                self.radio.stop_stream()
        elif name == "discover":
            self.discover = bool(kw["on"])
            self._found_at = -1e9
            self._update_found()
            self.chan = self._build_chan()
            self.windows = plan_windows(self.chan, self.parity)
            self.win_i = min(self.win_i, max(0, len(self.windows) - 1))
        elif name == "activity_reset":
            self.activity.reset()
            self.activity.save()
            self._found_seen = set()
            self._found_at = -1e9
            self._update_found()
        elif name == "pause":                   # the page's Hold button
            self.paused = bool(kw["on"])
            if self.paused and self.locked:
                self._hold_stop(self.locked)
            # un-hold: carry on scanning. A frequency tuned by hand stays
            # parked, unless it was tuned with Hold on (a double-click in
            # Heard), which is a hold like any other.
            if not self.paused and self.locked and (not self.locked["manual"]
                                                   or self.locked.get("unhold_scans")):
                self._release("scan")
        elif name == "skip" and self.locked:
            self._skip_freq(self.locked.get("home", self.locked["f"]), self.skip_min * 60,
                            "Skip button", by="you")
            self._release("skipped")
        elif name == "scan":
            # < and > find the next signal and stay; << and >> keep scanning.
            self.direction = 1 if int(kw.get("dir", 1)) >= 0 else -1
            self.seek = not kw.get("cont", True)
            self._new_pass()
            self.paused = False
            if self.locked:
                self._release("scan")
        elif name == "tune":
            f = round(float(kw["mhz"]) * 1e6)
            lo, hi = FREQ_RANGE_MHZ
            # Tuning with the radio stopped turns it on, as Play would: the
            # lock needs the radio, and a frequency is tuned to be heard.
            if not self.powered and isinstance(self.radio, NoRadio) and not self._open_chosen():
                pass
            elif lo * 1e6 <= f <= hi * 1e6:
                self.powered = True
                if self.locked:
                    self._release("tuned away")
                self._lock(f, 0.0, band=band_for(f), manual=True)
                if kw.get("hold"):              # Heard's double-click: tune and hold
                    self.paused = True
                    if self.locked:
                        self.locked["unhold_scans"] = True
        elif name == "lockout" and self.locked:
            b = self.locked["band"]
            self.lockouts.append(dict(mhz=self.locked["f"] / 1e6, added=_utc_now(), by="you",
                                      why=f"Locked out from the page ({b['group']})"))
            self._save_lockouts()
            if not self.use_skips:
                # The list is not in use: pass over it for the slider's
                # time, as a check set to list does, or the scan comes
                # straight back to it (the chain matrix, 2026-12-23).
                self._skip_freq(self.locked.get("home", self.locked["f"]), self.skip_min * 60,
                                "added to the skip list, which is off", by="you")
            self._release("locked out")
        elif name == "lockout_add":
            if kw.get("to_mhz") is not None:
                # A range, typed as 488-494: every channel in it is skipped.
                r = lockout_range(kw["mhz"], kw["to_mhz"])
                if r is None:
                    raise ValueError(f"not a range the scanner tunes: {kw['mhz']} to {kw['to_mhz']} MHz")
                entry, listed = dict(mhz=r[0], to_mhz=r[1]), any(lockout_is(x, *r) for x in self.lockouts)
            else:
                mhz = round(float(kw["mhz"]), 4)
                lo, hi = FREQ_RANGE_MHZ
                if not lo <= mhz <= hi:
                    raise ValueError(f"{mhz} MHz is outside the tuning range")
                entry = dict(mhz=mhz)
                listed = any(lockout_covers(x, mhz * 1e6) for x in self.lockouts)
            if not listed:
                self.lockouts.append(dict(entry, why="Added by hand on the page",
                                          added=_utc_now(), by="you"))
                self.lockouts.sort(key=lambda d: (d["mhz"], d.get("to_mhz") or 0))
                self._save_lockouts()
                if self.locked and self.is_locked_out(self.locked["f"], skips=False):
                    self._release("locked out")
        elif name == "lockout_note":
            for lo in self.lockouts:
                if lockout_is(lo, kw["mhz"], kw.get("to_mhz")):
                    lo["note"] = str(kw.get("note", ""))[:NOTE_MAX]
            self._save_lockouts()
        elif name == "lockout_import":
            n = self._import_lockouts(kw.get("entries"))
            self.on_log(dict(type="notice", text=f"Skip list: imported {n} of "
                                                 f"{len(kw.get('entries') or [])} entries"))
        elif name == "heard_note":
            for h in self.heard:
                if h["id"] == kw.get("id"):
                    h["note"] = str(kw.get("note", ""))[:NOTE_MAX]
                    self.on_log(dict(type="heard_note", id=h["id"], note=h["note"]))
            self._save_heard()
        elif name == "heard_clear":
            self.heard = []
            self._save_heard()
            self.on_log(dict(type="heard", entries=self.heard))
        elif name == "lockout_clear":
            # Everything added, and every temporary skip, goes; the radio's
            # own clock harmonics and the band plan's skips stay, or the
            # scanner would stop on its own interference.
            self.lockouts = _with_by(_tag_bands([dict(d) for d in DEFAULT_LOCKOUTS], "mhz", 1e6))
            self.skips, self.skip_info = {}, {}
            self._save_lockouts()
        elif name == "heard_import":
            n = self._import_heard(kw.get("entries"))
            self.on_log(dict(type="heard", entries=self.heard))
            self.on_log(dict(type="notice", text=f"Heard: imported {n} of "
                                                 f"{len(kw.get('entries') or [])} entries"))
        elif name == "skip_end":
            f = min(self.skips, key=lambda g: abs(g - float(kw["mhz"]) * 1e6), default=None)
            if f is not None and abs(f - float(kw["mhz"]) * 1e6) <= LOCKOUT_TOL_HZ:
                del self.skips[f]
                self.skip_info.pop(f, None)
        elif name == "unlockout":
            self.lockouts = [lo for lo in self.lockouts
                             if not lockout_is(lo, kw["mhz"], kw.get("to_mhz"))]
            self._save_lockouts()
        self.status()

    def _update_found(self):
        """Read the activity map for off-grid hot spots and make them found
        channels. True if the set changed."""
        now = time.monotonic()
        if self.discover and now - self._found_at < FOUND_EVERY_S:
            return False
        self._found_at = now
        found = {}
        if self.discover:
            seen = np.array(sorted(self._found_seen), dtype=np.int64)
            passed = np.array(sorted(g for g, t in self.skips.items() if t > self.clock),
                              dtype=np.int64)
            for h in self.activity.hot_spots(FOUND_MIN_BUSY, FOUND_MAX_OCC):
                f = int(round(h["f"] / 500) * 500)
                if f < 30_000_000:
                    continue
                if len(seen):
                    k = int(np.argmin(np.abs(seen - f)))
                    if abs(int(seen[k]) - f) <= FOUND_KEEP_HZ:
                        f = int(seen[k])            # the same hot spot as before
                if f in found:
                    continue
                if len(passed) and np.min(np.abs(passed - f)) <= PEAK_HZ:
                    continue                    # passed over nearby (noise, a check)
                i = np.searchsorted(KNOWN_F, f)
                near = min(abs(int(KNOWN_F[j]) - f) for j in (i - 1, i) if 0 <= j < len(KNOWN_F))
                if near <= OFFGRID_HZ or self.is_locked_out(f, skips=False):
                    continue
                b = band_for(f)
                if b.get("id") is not None and (b["id"] not in self.enabled
                                                or b["mode"] not in ("NFM", "AM")):
                    continue                    # an unchecked group, or not voice FM/AM
                found[f] = dict(id="found", found=True, group="Found by the activity map",
                                mode=b["mode"] if b.get("id") else "NFM",
                                antenna=b.get("antenna", DEFAULT_ANTENNA),
                                lo=f / 1e6, hi=f / 1e6, overlay=False,
                                busy=h["busy"], occupancy=h["occupancy"])
                if len(found) >= FOUND_MAX:
                    break
        changed = found.keys() != self.found.keys()
        self.found = found
        self._found_seen.update(found)
        return changed

    def _known_in(self, c):
        """Indexes into KNOWN_F of every group's channels within one window
        of center c, outside the DC mask."""
        lo, hi = np.searchsorted(KNOWN_F, [c - USABLE_HZ, c + USABLE_HZ], side="right")
        idx = np.arange(lo, hi)
        return idx[np.abs(KNOWN_F[lo:hi] - c) > DC_MASK_HZ]

    def _build_chan(self):
        """{f: band} to scan: the program's picks and groups while it runs,
        else the checked groups and, with discovery on, found channels."""
        if not self.program_run:
            chan = channels_for(self.enabled)
            if self.discover:
                chan.update(self.found)
            return chan
        chan = channels_for({g for g in self.program["groups"] if g in BY_ID})
        return self._pick_channels(self.program["picks"], chan)

    def _pick_channels(self, picks, chan):
        """Add program picks to chan ({f: band}) as channels to scan, and
        return it."""
        for p in picks:
            f = p["hz"]
            if not in_range(f) or p["mode"] not in LOCK:
                continue
            b = band_for(f)
            if f in chan and chan[f].get("program"):
                # A second pick on f, with another tone or code: one channel
                # to scan, named for both until the stop says which
                # (program.decide). A digital mode to start dsd-neo in only
                # when every pick there names the same one; analog when any
                # pick can be analog.
                here = [x for x in picks if x["hz"] == f]
                names = [x.get("name") for x in here if x.get("name")]
                digs = {x.get("digital") for x in here}
                chan[f] = dict(chan[f], group=" / ".join(dict.fromkeys(names)) or chan[f]["group"],
                               priority=any(x.get("priority") for x in here),
                               digital=digs.pop() if len(digs) == 1 else None,
                               analog=any(x.get("analog", not x.get("digital")) for x in here))
                continue
            chan[f] = dict(id="program", program=True, found=False, overlay=False,
                           group=p.get("name") or f"{self.program['name']} pick",
                           mode=p["mode"], antenna=b.get("antenna", DEFAULT_ANTENNA),
                           lo=f / 1e6, hi=f / 1e6,
                           # Known digital mode, and whether analog voice
                           # shares the channel (System Fusion's automatic
                           # mode): see _lock.
                           digital=p.get("digital"),
                           analog=bool(p.get("analog", not p.get("digital"))),
                           priority=bool(p.get("priority")))
        return chan

    # -- priority -------------------------------------------------------------
    def _priority_active(self):
        """Priority picks are watched: in Discovery + priority, or while the
        program runs."""
        return bool(self.prio) and (self.priority_on or self.program_run)

    def _plan_priority(self):
        """The program's priority picks as channels, and the positions a
        look at them takes."""
        picks = [p for p in self.program["picks"] if p.get("priority")]
        self.prio = self._pick_channels(picks, {})
        self.prio_looks = plan_looks(self.prio)

    def _priority_summary(self):
        return dict(on=self.priority_on, active=self._priority_active(),
                    picks=len(self.prio), looks=len(self.prio_looks),
                    preempt=self.preempt)

    def _preemptible(self, L):
        """Whether a priority channel may take over the held stop: never a
        typed, stepped, sought or parked one, never on Hold (paused), and
        never another priority stop."""
        return (self._priority_active() and not L["manual"] and not L["park"]
                and not L.get("seek") and not self.paused and not L.get("priority"))

    def _priority_hits(self, x, freqs, psd, c, ant, held=()):
        """Priority picks with a signal in a look centered on c."""
        view = {f: b for f, b in self.prio.items() if b["antenna"] == ant
                and DC_MASK_HZ < abs(f - c) <= USABLE_HZ and f not in held}
        if not view:
            return []
        return self._window_hits(x, freqs, psd, c, list(view), extra=view)

    def _priority_look(self, ant=None, seen_from=None):
        """A look at each priority position (on antenna ant only, when
        given; one whose picks are all in view from seen_from, the window
        in hand, is left out). Returns (f, snr, band, center) for the
        strongest priority signal, or None. The radio is left at the last
        position looked at."""
        self._prio_at = self.clock
        best = None
        for c, a, fs in self.prio_looks:
            if ant is not None and a != ant:
                continue
            if seen_from is not None and all(DC_MASK_HZ < abs(f - seen_from) <= USABLE_HZ for f in fs):
                continue
            if all(self.is_locked_out(f) for f in fs):
                continue
            self.radio.configure(SWEEP_FS, SWEEP_BW, a)
            self.radio.tune(c)
            self.center = c
            self._skip(int(SETTLE_S * SWEEP_FS))
            x = self._read(NFFT * FRAMES)
            off, psd = block_psd(x, SWEEP_FS, NFFT)
            freqs = c + off
            self.activity.observe(freqs, psd, c, self.squelch_db, DC_MASK_HZ, USABLE_HZ)
            for f, snr, b in self._priority_hits(x, freqs, psd, c, a):
                if best is None or snr > best[1]:
                    best = (f, snr, b, c)
        return best

    def _priority_due(self):
        return (self._priority_active() and self.prio_looks
                and self.clock - self._prio_at >= PRIORITY_EVERY_S)

    def _scan_groups(self):
        """The groups being scanned: the program's while it runs, else the
        checked ones."""
        return ({g for g in self.program["groups"] if g in BY_ID} if self.program_run
                else self.enabled)

    def _replan(self):
        self.chan = self._build_chan()
        self._picks = {f: b for f, b in self.chan.items() if b.get("program")}
        self._plan_priority()
        self.windows = plan_windows(self.chan, self.parity)
        self.added = added_positions(self.enabled)
        self.win_i = 0
        if hasattr(self, "pos"):                    # not during __init__
            self._seat()

    # -- status -----------------------------------------------------------
    def state(self):
        st = dict(type="state", enabled=sorted(self.enabled), squelch=self.squelch_db,
                    radio_id=self.radio_id, radio_note=self.radio_note,
                    radios=[dict(id=x["id"], label=x["label"], profile=x["profile"])
                            for x in self.radios],
                    band_squelch=self.band_sq,
                    hang=self.hang_s, hold=self.hold, hold_s=self.hold_s,
                    noise_squelch=self.noise_sq, p25_skip=self.p25_skip, use_skips=self.use_skips,
                    hold_modes=HOLD_MODES, paused=self.paused, powered=self.powered,
                    direction=self.direction, seek=self.seek, lockouts=self.lockouts,
                    windows=len(self.windows), added=self.added, radio=self.radio.name,
                    page=self.page,
                    skip_min=self.skip_min, skip_min_range=SKIP_MIN_RANGE,
                    temp_skips=self.temp_skips(), check_action=self.check_action,
                    actions=self.actions, carrier_check=self.carrier_check, trunk_check=self.trunk_check,
                    check_actions={k: list(v) for k, v in CHECK_ACTIONS.items()},
                    decoder=self.decoder_on, sound_checks=self.sound_on,
                    skip_count=self.skip_count, stop_order=self.stop_order, wide_check=self.wide_check,
                    priority=self._priority_summary(), preempts=list(PREEMPT),
                    ctcss=list(CTCSS_HZ),
                    classifier=self.tap is not None,
                    program=self.program, program_run=self.program_run,
                    digital=dict(available=self.digital is not None, on=self.digital_on, how=DSD_NEO_HOW),
                    discover=self.discover,
                    activity=dict(self.activity.summary(),
                                  found=[dict(mhz=f / 1e6, busy=b["busy"], occupancy=b["occupancy"])
                                         for f, b in sorted(self.found.items())]))
        if self.experimental:
            st["signal_checks"] = self._checks_state()
        if self.rec_dir:
            st["recordings_dir"] = self.rec_dir
        if self.data_dir:
            st["data_dir"] = self.data_dir
        if self.tap:                            # only with --experimental-classify
            st["experimental"] = self.tap.state()
        return st

    def status(self):
        m = dict(type="status", paused=self.paused, powered=self.powered, sweep_s=self.last_sweep_s, sweeps=self.sweeps,
                 ovf_sweep=self.ovf_sweep, ovf_listen=self.ovf_listen,
                 windows=len(self.windows), squelch=self.squelch_db, hang=self.hang_s,
                 band_squelch=self.band_sq,
                 hold=self.hold, hold_s=self.hold_s,
                 direction=self.direction, seek=self.seek,
                 lockouts=self.lockouts, enabled=sorted(self.enabled),
                 skip_min=self.skip_min, digital_on=self.digital_on,
                 # The page draws its toggles from these: without them a
                 # click changed the setting but the button stayed lit.
                 use_skips=self.use_skips, noise_squelch=self.noise_sq,
                 p25_skip=self.p25_skip, check_action=self.check_action,
                 actions=self.actions, carrier_check=self.carrier_check, trunk_check=self.trunk_check,
                 program_run=self.program_run, decoder=self.decoder_on,
                 sound_checks=self.sound_on, skip_count=self.skip_count,
                 stop_order=self.stop_order, wide_check=self.wide_check,
                 wide=self._wide_in_view(), priority=self._priority_summary(),
                 temp_skips=self.temp_skips())
        if self.experimental:
            m["signal_checks"] = self._checks_state()
        if self.rec_dir:
            m["recordings_dir"] = self.rec_dir
        if self.locked:
            L = self.locked
            m.update(mode="locked", f=L["f"], group=L["band"]["group"],
                     band=L["band"]["id"], demod=L["band"]["mode"], snr=L["snr"],
                     open=L["open"], held=round(self.clock - L["start"], 1),
                     manual=L["manual"], parked=L["park"], checking=not L["admitted"],
                     noisy=L["noisy"], tone=L["tone"], want_tone=L["want_tone"],
                     watch=[dict(f=f, snr=round(v, 1), group=b["group"],
                                 priority=bool(b.get("priority")))
                            for f, v, b in L.get("watch", [])[:WATCH_LIST]],
                     prio_stop=bool(L.get("priority")),
                     preempt=(dict(f=L["preempt"][0], group=L["preempt"][2]["group"])
                              if L.get("preempt") else None))
            if L.get("digital"):
                d = self.digital
                m.update(digital=dict(home=L["home"], calls=list(d.calls),
                                      running=d.running(), talkgroups=L["tgs"],
                                      system=(d.system or {}).get("protocol")))
        else:
            m.update(mode="scanning", window=self.last_window, pos=self.pos)
        if self.tap:
            m["experimental"] = self.tap.status(self.locked)
        now = time.monotonic()
        if self.center is not None and now - getattr(self, "_strip_t", 0) >= 0.5:
            # The activity strip under the frequency: the tuner's usable
            # window, from what the sweep has seen there.
            self._strip_t = now
            m["strip"] = dict(self.activity.strip(self.center - USABLE_HZ, self.center + USABLE_HZ),
                              center=self.center, mask=DC_MASK_HZ,
                              found=[f for f in self.found
                                     if abs(f - self.center) <= USABLE_HZ])
        self.on_status(m)

    def _checks_state(self):
        return dict(static=self.static_check, digital=self.buzz_check)

    # -- the loop -----------------------------------------------------------
    def step(self):
        """One window of sweep, or one 50 ms block while locked."""
        while not self.cmds.empty():
            name, kw = self.cmds.get()
            try:
                self._apply(name, kw)
            except (KeyError, TypeError, ValueError) as e:
                # A malformed command (a missing or wrong argument) is the
                # page's mistake, not the radio's: drop it and say so. Left
                # to the loop it counted as a radio error, and three in a
                # row reopened the device.
                why = f"missing {e}" if isinstance(e, KeyError) else str(e)
                print(f"command {name!r} not applied: {why}", flush=True)
                self.on_log(dict(type="error", text=f"Command {name!r} not applied: {why}"))
        if getattr(self.digital, "late", None):
            with self._timed("late calls"):
                self._late_calls()
        if not self.powered or (self.paused and not self.locked) or not self.windows:
            self._idle_tick()
        else:
            self._idle_t = None
        if not self.powered:
            time.sleep(0.05)
            now = time.monotonic()
            if now - getattr(self, "_idle_status", 0) > 1.0:   # keep the page current
                self._idle_status = now
                self.status()
        elif self.locked:
            self._locked_step()
        elif self.paused or not self.windows:
            time.sleep(0.05)
        else:
            self._sweep_step()

    def _idle_tick(self):
        """The radio is not running: with temporary skips set to count down
        always, take the wall time off each skip, since the radio's clock
        stands still."""
        now = time.monotonic()
        last, self._idle_t = self._idle_t, now
        if last is not None and self.skip_count == "always":
            for f in self.skips:
                self.skips[f] -= now - last

    @contextlib.contextmanager
    def _timed(self, name):
        """Time a piece of the loop's work between radio reads, so a pause
        that drops audio can say where the time went (audio gaps, 8.5)."""
        t = time.perf_counter()
        try:
            yield
        finally:
            sect = getattr(self, "_sect", None)
            if sect is None:
                sect = self._sect = collections.defaultdict(float)
            sect[name] += time.perf_counter() - t

    @staticmethod
    def _pause_parts(gap, parts):
        """A pause's parts as text, slowest first, 10 ms or more each; what
        no part accounts for (other threads, the processing between) last."""
        done = sum(parts.values())
        items = sorted(((v, k) for k, v in parts.items() if v >= 0.01), reverse=True)
        out = [f"{k} {v * 1e3:.0f} ms" for v, k in items]
        out.append(f"unaccounted {max(0.0, gap - done) * 1e3:.0f} ms")
        return ", ".join(out)

    def _read(self, n):
        with self._timed("radio read"):
            x = self.radio.read(n)
        work = getattr(self, "_sect", None) or {}      # this pause's timed parts
        self._sect = collections.defaultdict(float)
        self.clock += n / self.radio.fs
        # Drops since the last read, whenever they happened. A pause of more
        # than a second between reads is the radio off or held with nothing
        # playing; drops then are not gaps in anything.
        if hasattr(self.radio, "drop_counts"):
            parts = self.radio.drop_counts()
        else:
            parts = (self.radio.overflows() if hasattr(self.radio, "overflows") else 0, 0)
        now = time.monotonic()
        seen = getattr(self, "_ovf_seen", parts)
        drv, que = parts[0] - seen[0], parts[1] - seen[1]
        gap = now - getattr(self, "_read_at", now)        # the loop's time away
        if gap > 1.0:
            drv = que = 0
            # And for a second after: the RSPduo reported 188 driver
            # overflows just after its stream came back from 90 s off (live
            # run, 2026-12-22), none at the run's first start. Logged, not
            # counted: nothing was playing or being swept from yet.
            self._resumed_at = now
        elif now - getattr(self, "_resumed_at", -10.0) < 1.0 and (drv or que):
            print(f"radio: {drv} driver overflow(s), {que} queue drop(s) in the first second "
                  f"after the stream resumed; not counted", flush=True)
            drv = que = 0
        elif self.locked:
            if gap > getattr(self, "_worst_gap", 0.0):
                self._worst_work = (gap, dict(work))
            self._worst_gap = max(getattr(self, "_worst_gap", 0.0), gap)
        self._ovf_seen, self._read_at = parts, now
        if drv or que:
            # While sweeping a drop only costs a stale look at one position;
            # while listening it is a gap in the audio, so say so, and say
            # whose: the driver (host or USB) or the queue (this loop stalled).
            if self.locked:
                self.ovf_listen += drv + que
                # Stamped in UTC, to line a gap up with Heard (its utc).
                print(f"radio: {time.strftime('%H:%M:%SZ', time.gmtime())} audio gap on "
                      f"{self.locked['f'] / 1e6:.4f} MHz: "
                      f"{drv} driver overflow(s), {que} queue drop(s); "
                      f"longest pause between reads {self._worst_gap * 1e3:.0f} ms"
                      + (f" ({self._pause_parts(*self._worst_work)})"
                         if getattr(self, "_worst_work", None) else ""),
                      flush=True)
                self._worst_gap = 0.0
                self._worst_work = None
            else:
                self.ovf_sweep += drv + que
        return x

    def _skip(self, n):
        self.radio.skip(n)
        self.clock += n / self.radio.fs

    def _sweep_step(self):
        t0 = self.clock
        if not self.seek and self._priority_due():
            # A look at the priority picks first. Their stop leaves the
            # sweep where it was: cursor, served and pending untouched.
            hit = self._priority_look()
            if hit:
                f, snr, b, c = hit
                if self.center != c:
                    self.radio.configure(SWEEP_FS, SWEEP_BW, b["antenna"])
                    self.radio.tune(c)
                    self.center = c
                    self._skip(int(SETTLE_S * SWEEP_FS))
                self._lock(f, snr, b, priority=True)
                self.sweep_acc += self.clock - t0
                self.status()
                return
            t0 = self.clock
        c, ant, chans = self.windows[self.win_i]
        self.center = c
        self.radio.configure(SWEEP_FS, SWEEP_BW, ant)
        self.radio.tune(c)
        self._skip(int(SETTLE_S * SWEEP_FS))
        x = self._read(NFFT * FRAMES)
        # Retune to the next position now, so it settles while this one is
        # analyzed; on a hit here the radio comes back. Only within a sweep
        # and on the same antenna (a new plan or antenna means a fresh start).
        ahead = None
        nxt = self.win_i + self.direction
        if 0 <= nxt < len(self.windows) and self.windows[nxt][1] == ant:
            ahead = self.windows[nxt][0]
            self.radio.tune(ahead)
            self.center = ahead
        off, psd = block_psd(x, SWEEP_FS, NFFT)
        freqs = c + off
        # Everything the look saw goes into the activity map, on the grid
        # or not: the evidence for found channels and for later analysis.
        self.activity.observe(freqs, psd, c, self.squelch_db, DC_MASK_HZ, USABLE_HZ)
        hits = self._window_hits(x, freqs, psd, c, chans)
        d = self.direction
        strongest = self.stop_order == "strongest" and not self.seek
        best = None
        here = strongest and self.pending is not None and self.pending[0] == c
        cand = []
        for f, s, b in hits:
            if self.pos is not None and (f - self.pos) * d <= 0:
                continue                            # behind the cursor
            if f in self.served:
                continue                            # stopped on already, this time past
            if here and f not in self.pending[1]:
                continue                            # not in the first look: next sweep
            cand.append(f)
            # The next signal in the scan direction, or with Strongest
            # first the strongest. A seek always means the next one.
            if best is None or ((s > best[1]) if strongest else (f - best[0]) * d < 0):
                best = (f, s, b)
        if best and strongest:
            if here:
                self.pending[1].discard(best[0])
            else:
                self.pending = (c, set(cand) - {best[0]})
        self.last_window = c
        self.sweep_acc += self.clock - t0
        # A seek means the next signal, but channels in this position's DC
        # mask are only measured from the other parity's center, a sweep
        # later. Those between the cursor and the next hit (or the end of
        # this position) are looked at first, from the shifted center; then
        # this position is read again. A look is never itself looked past.
        looking = self.windows[self.win_i] is self.look
        blind = [] if not self.seek or looking else sorted(
            f for f, b in self.chan.items()
            if b["antenna"] == ant and abs(f - c) <= DC_MASK_HZ
            and (self.pos is None or (f - self.pos) * d > 0)
            and (best is None or (f - best[0]) * d < 0)
            and not self.is_locked_out(f))
        if blind:
            self.look = (c + SHIFT_HZ if self.parity == 0 else c - SHIFT_HZ, ant, blind)
            if d > 0:
                self.windows.insert(self.win_i, self.look)      # this one follows it
            else:
                self.windows.insert(self.win_i + 1, self.look)
                self.win_i += 1
            best = None
        elif not best:
            # Nothing ahead in this window: move the cursor past it.
            pos = max(chans) if d > 0 else min(chans)
            if self.pos is not None:                # after a look, never back
                pos = max(pos, self.pos) if d > 0 else min(pos, self.pos)
            self.pos = pos
            self._new_pass()
            self.win_i += d
            if not 0 <= self.win_i < len(self.windows):
                self.last_sweep_s = round(self.sweep_acc, 2)
                self.sweeps += 1
                self.sweep_acc = 0.0
                self.parity ^= 1
                with self._timed("sweep-end rebuild"):
                    if self._update_found() and not self.program_run:
                        self.chan = self._build_chan()
                with self._timed("activity save"):
                    self.activity.save(ACTIVITY_SAVE_S)
                with self._timed("sweep-end rebuild"):
                    self.windows = plan_windows(self.chan, self.parity)
                self.pos = None
                self._seat()
        if best:
            if ahead is not None:                   # back to where the hit was
                self.radio.tune(c)
                self.center = c
                self._skip(int(SETTLE_S * SWEEP_FS))
            self._lock(*best)
        self.status()

    def _new_pass(self):
        """The cursor moved: Strongest first starts afresh."""
        self.served.clear()
        self.pending = None

    def _wide_in_view(self):
        """Wide signals in or beside the tuner's window, for the page."""
        c = self.center
        if c is None:
            return []
        return [[lo, hi] for lo, hi, t in self.wide
                if t > self.clock and hi >= c - USABLE_HZ and lo <= c + USABLE_HZ]

    def _wide_seen(self, freqs, psd, c):
        """The wide signals to pass over at this look: those it finds, and
        those found lately beyond its edges. What this look covers it
        measures afresh, so a wide signal that has gone is forgotten here.
        A short run at the mask or the window's edge counts when it adjoins
        a wide signal already known, and stretches with no more than a DC
        mask between them are one."""
        if not self.wide_check:
            return []
        now = self.clock
        lo_w, hi_w = c - USABLE_HZ, c + USABLE_HZ
        kept = [(lo, hi, t) for lo, hi, t in self.wide
                if t > now and not (lo >= lo_w and hi <= hi_w)]
        whole, parts = wide_spans(freqs, psd, c, DC_MASK_HZ, USABLE_HZ)
        spans = [(lo, hi, t) for lo, hi, t in kept] + [(lo, hi, now + WIDE_KEEP_S) for lo, hi in whole]
        join = 2 * DC_MASK_HZ + 2 * WIDE_BLOCK_HZ
        for lo, hi in parts:
            if any(lo - join <= h and hi + join >= l for l, h, _ in spans):
                spans.append((lo, hi, now + WIDE_KEEP_S))
        merged = []
        for lo, hi, t in sorted(spans):
            if merged and lo - merged[-1][1] <= join:
                a, b, u = merged[-1]
                merged[-1] = (a, max(b, hi), max(u, t))
            else:
                merged.append((lo, hi, t))
        self.wide = merged
        return [(lo, hi) for lo, hi, _ in merged if hi >= lo_w and lo <= hi_w]

    def _window_hits(self, x, freqs, psd, c, chans, extra=None):
        """The signals a look at the window centered on `c` can stop on:
        (f, snr, band) for each channel in `chans` (and each found channel
        or program pick in view) above its squelch, where its signal
        peaks, not skipped, and not an AM station's sideband. The sweep
        chooses among them; a hold watches them."""
        # Measure every known channel in view, checked or not, so a signal
        # on an unchecked group's channel is seen where it peaks and does
        # not make a checked neighbor a few kHz away look like a hit. Found
        # channels are measured the same way.
        known = self._known_in(c)
        # Channels off the band plan's list, or in a mode of their own:
        # found channels in discovery, a program's picks while it runs. A
        # pick on a plan channel replaces it, so its mode and digital hint
        # are the ones used.
        given = extra is not None                   # a priority look's picks
        if not given:
            extra = (self._picks if self.program_run else
                     self.found if self.discover else {})
        fx = sorted(f for f in extra if DC_MASK_HZ < abs(f - c) <= USABLE_HZ)
        if fx and (self.program_run or given):
            known = known[~np.isin(KNOWN_F[known], fx)]
        fa, ma = KNOWN_F[known], KNOWN_MODE[known]
        bands = [KNOWN_BAND[k] for k in known]
        if fx:
            fa = np.concatenate([fa, np.array(fx, dtype=np.int64)])
            ma = np.concatenate([ma, np.array([extra[f]["mode"] for f in fx])])
            bands = bands + [extra[f] for f in fx]
        sa = np.full(len(fa), -np.inf)
        for mode in DET_HALF_HZ:
            sel = ma == mode
            if sel.any():
                sa[sel], _ = channel_snr_db(psd, freqs, fa[sel] + DET_CENTER_HZ.get(mode, 0),
                                            DET_HALF_HZ[mode])
        # Only checked channels (and found ones) in this window can be
        # stopped on.
        mine = set(chans)
        groups = self._scan_groups()
        sq = np.array([self.squelch_for(b) if (b["id"] in groups or b.get("found")
                                               or b.get("program"))
                       and int(f) in mine else np.inf for f, b in zip(fa, bands)])
        # AM windows checked here: a sideband hit near one of their carriers
        # is that AM station's sideband, and is left to the AM channel.
        am_on = [b for b in BANDS if b["overlay"] and b["id"] in groups]
        wide = self._wide_seen(freqs, psd, c)
        hits = []
        for i in np.where(sa >= sq)[0]:
            f, s, md, b = int(fa[i]), float(sa[i]), ma[i], bands[i]
            if md == "NFM" and any(lo - WIDE_EDGE_HZ <= f <= hi + WIDE_EDGE_HZ for lo, hi in wide):
                continue                            # inside a wide signal: not a channel
            # A strong signal spills into the channels beside it. Count a hit
            # only where it peaks, among channels measured the same way, so a
            # locked-out carrier does not light up its neighbors.
            same = ma == md
            near = same & (np.abs(fa - f) <= PEAK_MODE_HZ.get(md, PEAK_HZ))
            if s < sa[near].max() or self.is_locked_out(f):
                continue
            if sa[same & (np.abs(fa - f) <= SPILL_MODE_HZ.get(md, SPILL_HZ))].max() - s >= SPILL_DB:
                continue                            # a stronger neighbor's spill
            if b["overlay"] and b["mode"] == "AM" and not am_carrier(x, c, f):
                continue                            # no carrier: sideband, not AM
            if md in ("LSB", "USB") and any(
                    o["lo"] * 1e6 - 6_000 <= f <= o["hi"] * 1e6 + 6_000 for o in am_on):
                g = [h for h, o in OVERLAY_CHANNELS if o in am_on and abs(h - f) <= 6_000]
                if any(am_carrier(x, c, h) for h in g):
                    continue                        # an AM station's sideband
            hits.append((f, s, b))
        return hits

    def _lock(self, f, snr, band=None, manual=False, priority=False):
        band = band or self.chan[f]
        look = priority                             # found by a priority look, not the sweep
        if not priority and not manual and self._priority_active():
            # The sweep stopped on a priority pick: the pick's own channel,
            # so its tone or code decides, and the stop is a priority one.
            pf = next((p for p in self.prio if abs(p - f) <= LOCKOUT_TOL_HZ), None)
            if pf is not None and band.get("mode") == self.prio[pf]["mode"]:
                band, priority = self.prio[pf], True
        # Strongest first leaves the cursor short of the weaker hits it went
        # past, and remembers this one so the next look does not stop on it
        # again; every other stop moves the cursor to it. A priority look's
        # stop leaves the sweep exactly where it was.
        served = not manual and not self.seek and self.stop_order == "strongest" and not look
        if look:
            pass
        elif served:
            self.served.add(f)
        else:
            self.pos = f
            self._new_pass()
        fs, off = LOCK[band["mode"]]
        if manual:
            # A typed or stepped frequency. If it is already inside the
            # 8 MHz the radio covers, and clear of the DC spike, take it from
            # there: stepping through channels then costs no API update.
            same_ant = getattr(self.radio, "antenna", band["antenna"]) == band["antenna"]
            if (self.center is None or not same_ant
                    or not DC_MASK_HZ < abs(f - self.center) <= USABLE_HZ):
                self.center = f - MANUAL_SHIFT_HZ
                self.radio.configure(SWEEP_FS, SWEEP_BW, band["antenna"])
                self.radio.tune(self.center)
                self._skip(int(SETTLE_S * SWEEP_FS))
        # Otherwise the channel is already in the 8 MHz just swept; the radio
        # is left exactly as it is.
        self.locked = dict(f=f, band=band, snr=snr, peak=snr, open=True, fs=fs, off=off,
                           chan=Channelizer(SWEEP_FS, fs, f - self.center, off),
                           hold=self.holds + 1,
                           start=self.clock, last_open=self.clock, last_audio=self.clock,
                           wall=time.strftime("%H:%M:%S"), manual=manual,
                           utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                           park=manual or self.seek,
                           demod=ChannelDemod(fs, off, band["mode"]), served=served,
                           priority=priority, look=look, preempt=None)
        nfm = band["mode"] == "NFM"
        # A program pick with its digital mode known: dsd-neo starts in that
        # mode alone. Digital only: straight to it, no check's wait. Analog
        # too: the chain runs as for any channel, with the P25 detector on
        # whatever the checks say, and hands a digital signal over when it
        # sees one; _digital_or_analog brings analog back.
        # A seek (< or >) stops on the next signal and stays, so its stop is
        # checked as a typed frequency is: not at all. The skip list and
        # temporary skips still decide which hit is next.
        hand = manual or self.seek
        self.locked["seek"] = self.seek and not manual
        hint = (band.get("digital") if self.digital is not None and self.decoder_on
                and not hand and nfm else None)
        mixed = bool(hint and band.get("analog"))
        feat_check = not hand and nfm and (self.static_check or self.buzz_check)
        check = not hand and nfm and (self.noise_sq or self.p25_skip or self.digital_on
                                      or feat_check or mixed)
        # A typed frequency is never checked, except for P25 with Digital on,
        # so a control channel tuned by hand is still decoded.
        p25_only = hand and nfm and self.digital_on
        # A running program's say on this frequency: its picks and skips
        # (block wins, program.decide). Played at once when nothing that is
        # still to be read could change the answer.
        rows = None if hand or not nfm else self._prog_at(f, band)
        ok = rows is None or prog.decide(*rows, dict(kind="analog", tone=prog.UNKNOWN))[0] == "play"
        self.locked.update(q=Quality() if check or p25_only else None, q_ok=not check,
                           p25_only=p25_only, prog=rows, prog_ok=rows is None,
                           tone_det=ToneDetector(AUDIO_RATE) if nfm else None,
                           tone=None, tone_n=collections.Counter(),
                           want_tone=self._prog_tones(rows), tone_ok=ok,
                           admitted=not check and ok,
                           # When its audio began to play (time to first audio).
                           admit_at=self.clock if (not check and ok) else None,
                           pending=[], noisy=False, p25_hits=0,
                           feat=audiofeat.Features() if nfm else None,
                           feat_ok=not feat_check,
                           preroll=(collections.deque(maxlen=int(DIGITAL_PREROLL_S * 20))
                                    if (self._decoding() or hint) and (check or p25_only) else None))
        self.locked.update(hint=hint, mixed=mixed)
        self.blocks = 0
        self.holds += 1
        if self.tap:
            self.tap.start(self.locked)
        if hint and not self.locked["mixed"]:
            self._go_digital(self.locked)
            self.locked["via"] = f"program: {hint}"
        if self.paused and not manual:
            # A stop begun with Hold on (a mixed channel turning back to
            # analog) is held as the one before it was, or a check could
            # release it and leave the scan paused on nothing.
            self._hold_stop(self.locked)

    def _watch(self, L, raw):
        """While holding, the radio still delivers the whole window: look at
        it as the sweep would, on samples already read. The activity map
        keeps filling, and L["watch"] holds the other signals that a sweep
        look would stop on, strongest first. No radio time, no audio gap."""
        L["watched"] = self.clock
        c, ant = self.center, L["band"]["antenna"]
        if c is None:
            return
        tail = raw[-NFFT * FRAMES:]                        # the length of a sweep look
        off, psd = block_psd(tail, SWEEP_FS, NFFT)
        freqs = c + off
        # The held channel is left out of the map: looked at only while it
        # is held, it would read busier than it is.
        md = L["band"]["mode"]
        away = np.abs(freqs - L["f"]) > max(2 * DET_HALF_HZ.get(md, 6_250), 12_500)
        self.activity.observe(freqs[away], psd[away], c, self.squelch_db, DC_MASK_HZ, USABLE_HZ)
        with self._timed("activity save"):
            self.activity.save(ACTIVITY_SAVE_S)
        if L.get("watch_c") != (c, ant):
            L["watch_chans"] = [f for f, b in self.chan.items() if b["antenna"] == ant
                                and DC_MASK_HZ < abs(f - c) <= USABLE_HZ]
            L["watch_c"] = (c, ant)
        held = {L["f"], L.get("home", L["f"])}
        hits = [h for h in self._window_hits(tail, freqs, psd, c, L["watch_chans"])
                if h[0] not in held]
        if self._preemptible(L):
            # Priority picks in view: watched here, at no cost.
            ph = self._priority_hits(tail, freqs, psd, c, ant, held)
            if ph:
                f, snr, b = max(ph, key=lambda h: h[1])
                L["preempt"] = (f, snr, b, c, self.clock)
                hits = [h for h in hits if h[0] != f] + [(f, snr, b)]
            elif L.get("preempt") and L["preempt"][3] == c:
                L["preempt"] = None                         # gone again
        L["watch"] = sorted(hits, key=lambda h: -h[1])

    def _locked_step(self):
        L = self.locked
        raw = self._read(LOCK_READ)
        if self.clock - L.get("watched", -WATCH_S) >= WATCH_S:
            self._watch(L, raw)
        if not L.get("digital") and self._preemptible(L) and self._priority_due():
            # Priority picks outside the window: a quick look there and
            # back (a gap of a few tens of ms in the audio). Not on a
            # digital stop, where the decoder would lose its sync; not on
            # another antenna, which costs a pause of the stream.
            c0 = self.center
            hit = self._priority_look(ant=L["band"]["antenna"], seen_from=c0)
            if self.center != c0:
                self.radio.tune(c0)
                self.center = c0
                self._skip(int(SETTLE_S * SWEEP_FS))
            if hit:
                L["preempt"] = hit + (self.clock,)
        x = L["chan"].process(raw)                         # 50 ms, at L["fs"]
        freqs, psd = block_psd(x, L["fs"], 1024 * (L["fs"] // LOCK_FS))
        md = L["band"]["mode"]
        snr, _ = channel_snr_db(psd, freqs, [L["off"] + DET_CENTER_HZ.get(md, 0)], DET_HALF_HZ[md])
        L["snr"] = float(snr[0])
        audio = L["demod"].process(x)
        if not L.get("digital"):
            if L["q"] is not None and self._check_quality(L):
                return                                     # released
            # _check_quality may have just made it digital (P25, Digital on).
            if (not L.get("digital") and L["tone_det"] is not None
                    and self._check_tone(L)):
                return                                     # released
        if not L.get("digital"):
            L["open"] = L["snr"] >= self.squelch_for(L["band"]) - 3 and not L["noisy"]
            if L["open"] and L["feat"] is not None:
                L["feat"].push(audio)
            if self._check_audio(L):
                return                                     # released
        if not L.get("digital") and L.get("preroll") is not None:
            L["preroll"].append(L["demod"].bb.copy())  # for dsd-neo, if it goes digital
        if L.get("digital") and L.get("mixed") and self._digital_or_analog(L):
            return                                         # back to analog: a new stop
        if L.get("digital"):
            # Its audio is dsd-neo's decoded voice, which trunk.Digital
            # sends to the page itself; here only the hold is kept.
            self.digital.push(L["demod"].bb)
            # Timed on the scanner's clock: a count of voice packets says
            # one arrived since the last block.
            n = self.digital.voice_n
            if n != L["voice_n"]:
                L.update(voice_n=n, last_voice=self.clock, voiced=True)
                L.setdefault("first_voice_at", self.clock)
                # The protocol the voice came on, for Heard's "voice DMR".
                for c in self.digital.calls:
                    if c.get("protocol") and not c.get("encrypted"):
                        L["vprotos"].add(c["protocol"])
            p25 = any(p.startswith("P25") for p in L["protos"])
            grace = (DIGITAL_CC_GRACE_S if L["cc"] and p25 and not L["voiced"]
                     else DIGITAL_GRACE_S)
            calls = L.get("calls_ok", self.digital.calls) if L.get("prog") else self.digital.calls
            L["open"] = (self.clock - L["last_voice"] < DIGITAL_VOICE_S
                         or bool(calls)                        # a call in progress (one that plays)
                         or self.clock - L["dig_start"] < grace)
            if (L.get("probe_n") and not L["protos"] and not self.paused
                    and self.clock - L["dig_start"] >= DIGITAL_GRACE_S):
                # Handed over past the noise squelch and dsd-neo found no
                # sync in the grace: noise after all, whatever the hold mode.
                self._release("no FM quieting, no digital sync")
                return True
            # What dsd-neo reports, kept for the Heard entry: protocol,
            # control channel (a trunked system), encrypted or clear calls.
            for c in self.digital.calls:
                name = c["name"] or (f"TG {c['talkgroup']}" if c["talkgroup"] else "")
                if name and name not in L["tgs"]:
                    L["tgs"].append(name)
                if c.get("talkgroup"):
                    L.setdefault("tg_ids", set()).add(int(c["talkgroup"]))
                if c.get("protocol"):
                    L["protos"].add(c["protocol"])
                L["enc"] |= bool(c.get("encrypted"))
                L["clear"] |= not c.get("encrypted")
            sysrec = self.digital.system or {}
            if sysrec.get("protocol"):
                L["protos"].add(str(sysrec["protocol"]))
            if L["protos"] and L.get("sync_at") is None:
                L["sync_at"] = self.clock              # dsd-neo's first sync, for Heard
            if self._nonp25_handoff(L):
                return True
            if sysrec.get("cc_freq_hz"):
                L["cc"] = int(sysrec["cc_freq_hz"])
            if self._cosync_check(L):
                return True
            if self._encrypted_check(L):           # after the system record: Heard names it
                return True
            if L.get("prog") and self._program_digital(L):
                return True
            if self._trunk_check(L):
                return True
            if L["open"]:
                L["last_open"] = self.clock
                L["peak"] = max(L["peak"], L["snr"])
            L["last_audio"] = self.clock               # no steady-carrier rule
        elif L["open"] and not L["admitted"]:
            L["last_open"] = self.clock
            L["peak"] = max(L["peak"], L["snr"])
            L["pending"].append(audio)                     # played once it passes
            if self.tap:                                   # recorded either way
                self.tap.audio(L, audio)
        elif L["open"]:
            L["last_open"] = self.clock
            k = NOISE_K.get(L["band"]["mode"])            # none measured for WFM
            if (k is None or L["snr"] < DEAD_MIN_SNR
                    or np.sqrt(np.mean(audio ** 2)) > DEAD_MARGIN * k * 10 ** (-L["snr"] / 20)):
                L["last_audio"] = self.clock
            L["peak"] = max(L["peak"], L["snr"])
            self.on_audio(audio)
            if self.tap:
                self.tap.audio(L, audio)
        elif L["admitted"]:
            self.on_audio(np.zeros_like(audio))
        self.blocks += 1
        if self._take_over(L):
            return
        if self.blocks % 4 == 0:
            with self._timed("status"):
                self.status()
        # The sound checks judge what passed the rest: the classifier listens
        # from the start, but its verdict counts only once the stop is
        # admitted (P25, noise squelch, tone filter, static and non-P25
        # digital all passed). Acting on it earlier let Other sound release
        # a noise burst for 30 s that Static would have passed over for 30
        # minutes (the chain matrix, 2026-12-22).
        if self.tap and not self.paused and not L.get("digital") and L["admitted"]:
            v = self.tap.verdict(L)
            if v is not None and self._reject(L["f"], getattr(self.tap, "SKIP_S", SKIP_S),
                                              f"{v[0]} check: {v[1]}", v[0]):
                self._release(f"{v[0]} check: {v[1]}")
                return
        held = self.clock - L["start"]
        hold = "park" if (L["park"] or self.paused) else self.hold
        if hold == "park":
            pass
        elif hold in ("timed", "until_quiet_or_timed") and held >= self.hold_s:
            # Let every other channel have a look before this one again.
            self._skip_freq(L["f"], max(self.hold_s, 2 * (self.last_sweep_s or 0.5)),
                            "timed hold over: the other channels' turn")
            self._release("time up")
        elif hold in ("until_quiet", "until_quiet_or_timed", "until_quiet_then_timed"):
            wait = self.hold_s if hold == "until_quiet_then_timed" else self.hang_s
            if self.clock - L["last_open"] > wait:
                self._release("quiet")
            elif (self.carrier_check and self.clock - L["last_audio"] > DEAD_S
                  and self._reject(L["f"], SKIP_S, "steady carrier, no audio", "carrier")):
                self._release("steady carrier, no audio")

    def _take_over(self, L):
        """A priority pick active while another stop holds: take over at the
        held channel's next pause, or at once (the Priority setting)."""
        P = L.get("preempt")
        if P and self.clock - P[4] > PRIORITY_STALE_S:
            L["preempt"] = P = None
        if not P or not self._preemptible(L):
            return False
        if self.preempt == "pause" and L["open"]:
            return False
        f, snr, b, c, _ = P
        self._release(f"priority: {b['group']} active")
        if self.center != c:
            self.radio.configure(SWEEP_FS, SWEEP_BW, b["antenna"])
            self.radio.tune(c)
            self.center = c
            self._skip(int(SETTLE_S * SWEEP_FS))
        self._lock(f, snr, b, priority=True)
        self.status()
        return True

    def _stop_code(self, L, fam):
        """The access code read most often on this stop for family `fam`, as
        a program code; None if none yet."""
        if self.blocks % 4 == 0 and hasattr(self.digital, "read_codes"):
            try:
                with self._timed("dsd-neo log read"):
                    self.digital.read_codes()
            except Exception:
                pass
        for a in access_codes(getattr(self.digital, "access", None)):
            if prog.CODE_FAMILY.get(a["kind"]) == fam:
                return {"kind": a["kind"], "value": a["value"]}
        return None

    def _program_digital(self, L):
        """A digital program stop: the verdict on its protocol and code, then
        each call's, by its talkgroup. Audio waits for the first; a call
        that does not play is muted, and does not hold the stop open. True
        if the stop was released."""
        fams = [prog.family(prog.digital_of(p)) for p in sorted(L["protos"])]
        # dsd-neo started for one mode alone decodes only that family.
        fams.append(prog.family(L.get("hint")) if L.get("hint") in prog.DIGITAL else None)
        fam = next((x for x in fams if x), None)
        final = self.clock - L["dig_start"] >= PROGRAM_CODE_WAIT_S
        code = self._stop_code(L, fam) if fam else None
        obs = dict(kind="digital", tone=None,
                   family=fam if fam or final else prog.UNKNOWN,
                   code=code if code or final else prog.UNKNOWN)
        if not L["prog_ok"]:
            v, x = prog.decide(*L["prog"], obs, final=final)
            if v == "skip":
                self._skip_freq(L["f"], TONE_SKIP_S, x)
                self._release(x)
                return True
            if v == "wait":
                return False
            L["prog_ok"] = True
            if x.get("name"):
                L["band"] = dict(L["band"], group=x["name"])
        # Per call: its talkgroup, and its own code when the API gave one.
        ok = []
        for c in self.digital.calls:
            cc = c.get("access")
            o = dict(obs, family=fam, code=({"kind": cc["kind"], "value": cc["value"]}
                                            if cc and cc.get("kind") in prog.CODE_FAMILY else code),
                     tg=c.get("talkgroup"))
            if prog.call_ok(*L["prog"], o):
                ok.append(c)
        # With talkgroups in the rule, audio is unverified until a call
        # that passes is seen, so it stays muted between calls too.
        by_tg = any(m.get("talkgroups") for rows in L["prog"] for m in rows)
        self.digital.mute = not ok if by_tg else bool(self.digital.calls) and not ok
        L["calls_ok"] = ok
        return False

    def _go_digital(self, L):
        """P25 found with Digital on: hand the channel to dsd-neo. The
        noise, tone and steady-carrier checks stop; the hold rules stay."""
        L.update(digital=True, home=L["f"], q=None, tone_det=None, want_tone=None,
                 tone_ok=True, q_ok=True, noisy=False, admitted=True, pending=[],
                 dig_start=self.clock, last_voice=-1e9, voiced=False, tgs=[], tg_ids=set(),
                 protos=set(), vprotos=set(), enc=False, clear=False, cc=None, followed=[])
        # dsd-neo saves each decoded call when Record held audio is on.
        self.digital.recording = bool(self.tap and self.tap.state().get("recording"))
        mode = L.get("hint")
        # A program stop: what dsd-neo can enforce itself (receive filters,
        # talkgroups) goes to it at start; its audio waits for the verdict.
        policy = prog.dsd_policy(*L["prog"]) if L.get("prog") else None
        L["prog_ok"] = not L.get("prog")
        self.digital.mute = bool(L.get("prog"))
        kw = {"policy": policy} if policy else {}
        with self._timed("dsd-neo start"):
            self.digital.begin(L["f"], mode, **kw) if (mode or kw) else self.digital.begin(L["f"])
        L["analog_n"] = 0
        # The stop so far, sent first: dsd-neo reads it faster than real
        # time, so a call's header and first words are not lost.
        for bb in L.pop("preroll", None) or ():
            self.digital.push(bb)
        L["voice_n"] = self.digital.voice_n

    def _digital_or_analog(self, L):
        """A mixed pick (analog and digital on one channel, as a System
        Fusion repeater in automatic mode) held as digital: once dsd-neo
        has been silent for a while and the channel carries FM-quieted
        audio that is not four-level FSK, analog voice is back. The
        digital stop ends and an analog stop starts on the same channel.
        True if it switched."""
        # dsd-neo still syncing is still digital: a DMR repeater sends idle
        # frames for seconds after a call, which the four-level check (P25
        # and Fusion's C4FM) does not know and which read as quieted FM.
        # Taken for analog voice, they played as hash (K3ARL held, 2026-12-24).
        if self.blocks % 2 == 0 and hasattr(self.digital, "read_codes"):
            try:
                with self._timed("dsd-neo log read"):
                    self.digital.read_codes()
            except Exception:
                pass
        n = getattr(self.digital, "sync_n", 0)
        if n != L.get("sync_n", 0):
            L.update(sync_n=n, last_sync=self.clock)
        if (L["f"] != L["home"] or self.digital.calls
                or self.clock - L["last_voice"] < MIXED_ANALOG_S
                or self.clock - L.get("last_sync", -1e9) < MIXED_ANALOG_S
                or self.clock - L["dig_start"] < MIXED_ANALOG_S):
            return False
        q = L.setdefault("mix_q", Quality())
        q.push(L["demod"].bb)
        if not q.ready() or self.blocks % 2:
            return False
        m = q.measure()
        voice = (not m["noise"] and not m["p25"]
                 and L["snr"] >= self.squelch_for(L["band"]))
        L["analog_n"] = L["analog_n"] + 1 if voice else 0
        if L["analog_n"] < MIXED_ANALOG_N:
            return False
        f, snr, band = L["f"], L["snr"], L["band"]
        self._release("analog voice after digital (mixed channel)")
        self.skips.pop(f, None)                 # the release passed it over; it is in use
        self._lock(f, snr, band)
        self.locked.update(via="analog after digital", q_ok=True, admitted=True,
                           admit_at=self.clock)
        return True

    def _retune(self, f):
        """Follow dsd-neo to another frequency within the same hold: a
        trunked call's voice channel, or back to the control channel."""
        L = self.locked
        band = band_for(f) or L["band"]
        if band["mode"] != "NFM":
            band = L["band"]
        same_ant = getattr(self.radio, "antenna", band["antenna"]) == band["antenna"]
        if (self.center is None or not same_ant
                or not DC_MASK_HZ < abs(f - self.center) <= USABLE_HZ):
            self.center = f - MANUAL_SHIFT_HZ
            self.radio.configure(SWEEP_FS, SWEEP_BW, band["antenna"])
            self.radio.tune(self.center)
            self._skip(int(SETTLE_S * SWEEP_FS))
        if f != L["home"] and f / 1e6 not in L["followed"]:
            L["followed"].append(f / 1e6)
        L.update(f=f, band=band, chan=Channelizer(SWEEP_FS, L["fs"], f - self.center, L["off"]),
                 demod=ChannelDemod(L["fs"], L["off"], "NFM"))

    def _check_quality(self, L):
        """Noise squelch and P25 detection; True if the channel was released.

        Until the first verdict (half a second) the audio is held back. Then
        every 100 ms: no FM quieting mutes the channel (the hang time then
        releases it), and P25 twice in a row releases it."""
        q = L["q"]
        q.push(L["demod"].bb)
        if not q.ready() or (L["admitted"] and self.blocks % 2):
            return False
        m = q.measure()
        L["quality"] = m
        if L["p25_only"]:
            # A held pick known to be digital also goes to dsd-neo on noise,
            # as it would unheld: DMR and NXDN read as no FM quieting, not
            # as P25, and would otherwise play as hash for the whole hold.
            if m["p25"] or (L.get("hint") and m["noise"]):
                self._go_digital(L)
                if L.get("hint") and not m["p25"]:
                    L["via"] = f"program: {L['hint']}"
            return False
        L.setdefault("noise_dbs", []).append(m["noise_db"])
        hinted = bool(L.get("hint"))
        L["p25_hits"] = L["p25_hits"] + 1 if (m["p25"] and (self.p25_skip or self.digital_on
                                                              or hinted)) else 0
        if L["p25_hits"] >= (2 if L["admitted"] else 1) and (self.digital_on or hinted):
            # The P25 detector sees four-level FSK: P25, and System Fusion's
            # C4FM too. A pick's known mode says which.
            self._go_digital(L)
            if hinted:
                L["via"] = f"program: {L['hint']}"
            return False
        if L["p25_hits"] >= (2 if L["admitted"] else 1) and self._reject(
                L["f"], DIGITAL_SKIP_S, "P25 digital (P25 check)", "p25"):
            self._release("P25 digital")
            return True
        L["noisy"] = bool(m["noise"] and self.noise_sq)
        if L["noisy"] and not L.get("hint") and self._act("noise") == "play":
            self._note(L, "noise squelch: no FM quieting (noise, or digital)")
            L["noisy"] = False
        if L["noisy"] and not L["admitted"]:
            # Noise is not channelized: the channels beside it carry the same
            # burst at the same level, so leave them too, or the scanner
            # stops on each in turn (5 kHz steps on 2 m).
            lo, hi = np.searchsorted(KNOWN_F, [L["f"] - PEAK_HZ, L["f"] + PEAK_HZ + 1])
            if L.get("hint") or (self._act("noise") == "decode" and L["peak"] >= DIGITAL_PROBE_DB):
                # Strong: likely digital, which the noise check cannot tell
                # from noise. dsd-neo gets the grace to find a sync; with
                # none, _release leaves it as noise (doubling skips).
                n = self.strikes.get((L["f"], "noise"), 0) + 1
                self.strikes[(L["f"], "noise")] = n
                for g in set(KNOWN_F[lo:hi]):
                    if int(g) != L["f"]:
                        self._skip_freq(int(g), NOISE_SKIP_S,
                                        f"beside {L['f'] / 1e6:.4f} (handed to dsd-neo)")
                self._go_digital(L)
                L.update(via=(f"program: {L['hint']}" if L.get("hint")
                              else "strong signal past the noise squelch"), probe_n=n)
                return False
            for g in set(KNOWN_F[lo:hi]):
                # Only the channel stopped on goes to the skip list; the
                # ones beside it are passed over for a while either way.
                if int(g) == L["f"]:
                    n = self.strikes.get((L["f"], "noise"), 0) + 1
                    self.strikes[(L["f"], "noise")] = n
                    wait = min(NOISE_SKIP_S * 2 ** (n - 1), NOISE_SKIP_MAX_S)
                    self._reject(int(g), wait, "noise squelch" + (f" ({n} in a row)" if n > 1 else ""),
                                 "noise")
                else:
                    self._skip_freq(int(g), NOISE_SKIP_S, f"noise squelch (beside {L['f'] / 1e6:.4f})")
            self._release("no FM quieting (noise or digital)")
            return True
        if not L["noisy"]:
            L["q_ok"] = True
            self.strikes.pop((L["f"], "noise"), None)
            self._maybe_admit(L)
        return False

    def _check_tone(self, L):
        """CTCSS: note the tone, and, on a running program's pick with a
        tone, hold the channel to it.

        The tone is read every fourth block (200 ms) from a one-second
        window. A pick with a tone plays only once that tone (or another
        pick's on the same frequency) is seen; another tone, or none within
        TONE_WAIT_S, releases it. True if the channel was released."""
        L["tone_det"].push(L["demod"].bb)
        if self.blocks % 4:
            return False
        t = L["tone_det"].tone()
        if t is not None and L["open"]:
            # Shown and logged: the tone read most often, so one odd reading
            # (a neighbor tone, a burst of voice) does not replace it.
            L["tone_n"][t[0]] += 1
            L["tone"] = L["tone_n"].most_common(1)[0][0]
        if L["tone_ok"] or not L.get("prog"):
            return False
        # The program's verdict on what has been read: play as soon as no
        # tone still to come could change it; release only once the wait
        # is over, so one odd reading does not lose a channel.
        final = self.clock - L["start"] >= TONE_WAIT_S
        # The tone read most often so far; none read is "not yet" until the
        # wait is over, then "no tone".
        tone = L["tone"] if L["tone"] is not None else (None if final else prog.UNKNOWN)
        v, x = prog.decide(*L["prog"], dict(kind="analog", tone=tone), final=final)
        if v == "play":
            L["tone_ok"] = True
            # Two picks on one frequency, one per tone: the stop is the one
            # whose tone it carries.
            if x.get("name"):
                L["band"] = dict(L["band"], group=x["name"])
            self._maybe_admit(L)
            return False
        if v == "skip" and final:
            self._skip_freq(L["f"], TONE_SKIP_S, x)
            self._release(x)
            return True
        return False

    def _check_audio(self, L):
        """The static and steady-digital checks (experimental); True if the
        channel was released. The first verdict admits the channel or not;
        after that the last 2 s are checked again every second of audio."""
        F = L.get("feat")
        if (F is None or L["manual"] or L.get("seek") or L.get("held") or L.get("digital")
                or not (self.static_check or self.buzz_check)):
            return False
        full = F.n >= audiofeat.WINDOW_S * AUDIO_RATE
        if not L["feat_ok"]:
            if not full and self.clock - L["start"] < FEAT_WAIT_S:
                return False
            if F.total < audiofeat.MIN_S * AUDIO_RATE:
                L["feat_ok"] = True                        # too little to judge: play it
                self._maybe_admit(L)
                return False
        elif not full or F.fresh < AUDIO_RATE:
            return False
        nd = L.get("noise_dbs")
        noise_db = sorted(nd[-10:])[len(nd[-10:]) // 2] if nd else None
        v, m = F.check(noise_db)
        if v == "static" and self.static_check and self._act("static") == "play":
            self._note(L, f"static (flatness {m['flatness']:.2f})")
        elif v == "static" and self.static_check and L["feat_ok"]:
            # Static after a signal that passed: a repeater's squelch tail,
            # or a signal fading out. The stop is over, as if quiet; the
            # channel is left like a timed hold's, not for half an hour
            # (two voice repeaters were, on 2026-12-21).
            self._skip_freq(L["f"], max(self.hold_s, 2 * (self.last_sweep_s or 0.5)),
                            "static after the signal")
            self._release(f"quiet: static after the signal (flatness {m['flatness']:.2f})")
            return True
        elif v == "static" and self.static_check:
            return self._reject_check(L, "static", m)
        if v == "digital" and self.buzz_check:
            if L.get("hint") or self._act("digital") == "decode":
                self._go_digital(L)                        # dsd-neo may decode it
                L["via"] = f"program: {L['hint']}" if L.get("hint") else "steady digital sound"
                return False
            if self._act("digital") == "play":
                self._note(L, "steady digital sound, not P25")
            else:
                return self._reject_check(L, "digital", m)
        if not L["feat_ok"]:
            self.strikes.pop((L["f"], "static"), None)
            self.strikes.pop((L["f"], "digital"), None)
            L["feat_ok"] = True
            self._maybe_admit(L)
        return False

    def _nonp25_handoff(self, L):
        """A stop the noise check handed to dsd-neo, which names only
        protocols other than P25: the Non-P25 digital check's action
        applies, as it would had that check heard the buzz itself (the
        noise check fires first, so it never got the chance). Decided a
        second after the first sync, since false NXDN and dPMR syncs often
        come beside a real P25 one. True if the stop is released."""
        if (not L.get("probe_n") or not self.buzz_check or not L["protos"]
                or L.get("manual") or L.get("seek") or L.get("held") or self.paused
                or L.get("nonp25_seen") or self.clock - L["sync_at"] < NONP25_WAIT_S):
            return False
        L["nonp25_seen"] = True
        if any(p.startswith("P25") for p in L["protos"]) or self._act("digital") not in ("pass", "temp", "list"):
            return False
        home = L.get("home", L["f"])
        why = f"non-P25 digital ({', '.join(sorted(L['protos']))}), by the Non-P25 check"
        n = self.strikes.get((home, "digital"), 0) + 1
        self.strikes[(home, "digital")] = n
        if self._act("digital") == "list" and n < CHECK_STRIKES:
            self._skip_freq(home, NOISE_SKIP_S, f"{why}: {n} of {CHECK_STRIKES} for the skip list")
        elif not self._reject(home, BUZZ_SKIP_S, why, "digital"):
            return False
        self._release(why)
        return True

    def _reject_check(self, L, kind, m):
        """Release a channel the static or digital check rejected."""
        f = L["f"]
        n = self.strikes.get((f, kind), 0) + 1
        self.strikes[(f, kind)] = n
        what = ("static" if kind == "static" else
                "steady digital sound, not P25 (NXDN or DMR likely)")
        why = f"{what} (flatness {m['flatness']:.2f}, spread {m['spread']:.1f} dB)"
        wait = STATIC_SKIP_S if kind == "static" else BUZZ_SKIP_S
        # Three in a row before a listing, whether or not the skip list is
        # in use: with it off, the first verdict used to go straight onto
        # it (the chain matrix, 2026-12-22).
        if self._act(kind) == "list" and n < CHECK_STRIKES:
            self._skip_freq(f, NOISE_SKIP_S, f"{what}: {n} of {CHECK_STRIKES} for the skip list")
        else:
            self._reject(f, wait, why, kind)
        if kind == "static":
            # As with the noise squelch: static is not channelized, so the
            # channels beside it carry the same noise. Passed over, never listed.
            # As long as the channel itself is passed over; a minute if it
            # went on the skip list instead.
            left = self.skips.get(f, self.clock) - self.clock
            lo, hi = np.searchsorted(KNOWN_F, [f - PEAK_HZ, f + PEAK_HZ + 1])
            for g in set(int(g) for g in KNOWN_F[lo:hi]) - {f}:
                self._skip_freq(g, left if left > 0 else NOISE_SKIP_S,
                                f"static (beside {f / 1e6:.4f})")
        self._release(why)
        return True

    def _hold_stop(self, L):
        """Hold pressed on a stop: from then on it is checked as a seek's
        stop is, not at all but for P25 with Digital on and a pick's own
        digital mode (DMR read as noise goes to dsd-neo). Otherwise a check
        could release it and leave the scan paused on nothing (the chain
        matrix's transport run, 2026-12-23). A stop already handed to
        dsd-neo stays with it."""
        if L.get("digital") or L.get("held"):
            return
        nfm = L.get("tone_det") is not None
        L["held"] = True
        # P25 with Digital on, and a pick's own digital mode whatever the
        # setting, as the stop would have unheld.
        L["p25_only"] = nfm and (self.digital_on or bool(L.get("hint")))
        if not L["p25_only"]:
            L["q"] = None
        elif L.get("q") is None:
            L["q"] = Quality()
        L.update(q_ok=True, tone_ok=True, feat_ok=True, noisy=False, want_tone=None)
        self._maybe_admit(L)

    def _maybe_admit(self, L):
        """Play the channel once every check it is subject to has passed."""
        if (not L["admitted"] and L["q_ok"] and L["tone_ok"] and L.get("feat_ok", True)
                and not L["noisy"]):
            L["admitted"] = True
            L["admit_at"] = self.clock
            for a in L["pending"]:
                self.on_audio(a)
            L["pending"] = []

    def _release(self, why):
        L = self.locked
        calls = None
        if L.get("digital"):
            with self._timed("dsd-neo end"):
                self.digital.end()
            if hasattr(self.digital, "recorded"):
                raw = self.digital.recorded()
                calls = self._audible_calls(raw)
                if raw and not calls:
                    L["voiced"] = False             # a few frames, not a call
            # Left like a timed hold's channel, so the others get a look; a
            # system that gave no voice at all, longer.
            home = L["home"]
            wait = (max(self.hold_s, 2 * (self.last_sweep_s or 0.5)) if L["voiced"]
                    else DIGITAL_IDLE_SKIP_S)
            why_skip = "digital stop over" + ("" if L["voiced"] else ", no voice decoded")
            if (L["cc"] and not L["voiced"] and not L["followed"] and "DMR" in L["protos"]
                    and not any(p.startswith("P25") for p in L["protos"])
                    and not (L["manual"] or L.get("prog") or L.get("hint") or L.get("priority"))):
                wait = DMR_CC_SKIP_S
                why_skip = "DMR control channel, no voice: its grants are not followed yet"
            if L.get("probe_n"):
                if L["protos"]:
                    self.strikes.pop((home, "noise"), None)   # digital, not noise
                else:
                    # No sync: noise after all, left as the noise squelch would.
                    n = L["probe_n"]
                    wait = max(wait, min(NOISE_SKIP_S * 2 ** (n - 1), NOISE_SKIP_MAX_S))
                    why_skip = "noise squelch, no digital sync" + (f" ({n} in a row)" if n > 1 else "")
            if self.clock + wait > self.skips.get(home, 0):
                self._skip_freq(home, wait, why_skip)
            L["f"] = home
        # band: the group the frequency belongs to, as _tag_bands files
        # entries on load, so Heard's tree puts a program pick or a found
        # channel under its own group, not "Outside the band list" (the
        # channel's own band is "program" or "found"). group keeps its name.
        log = dict(type="log", time=L["wall"], f=L["f"], group=L["band"]["group"],
                   band=band_for(L["f"])["id"],
                   demod=L["band"]["mode"],
                   seconds=round(L["last_open"] - L["start"], 1),
                   # How long the scanner stayed; `seconds` is the time open.
                   stayed=round(self.clock - L["start"], 1),
                   peak=round(L["peak"], 1), why=why,
                   utc=L["utc"], id=f"{L['utc']}-{L['f']}-{L['hold']}",
                   # Released by the noise or P25 check before it was heard.
                   rejected=not L["admitted"], tone=L.get("tone"), note="")
        # Time to first audio, in parts (PLAN 8.3): the sweep pass that found
        # the stop, and from the stop to its audio playing (analog) or to
        # dsd-neo's first voice (digital).
        if self.last_sweep_s is not None:
            log["sweep_s"] = self.last_sweep_s
        if L.get("admit_at") is not None and not L.get("digital"):
            log["admitted_s"] = round(L["admit_at"] - L["start"], 2)
        if L.get("first_voice_at") is not None:
            log["first_voice_s"] = round(L["first_voice_at"] - L["start"], 2)
        if L.get("noise_dbs"):
            # What the noise squelch measured over the stop (5-10 kHz noise,
            # dB; pure noise ~67.6, voice 33-43, released at 58 or more),
            # kept to tune the threshold against stops heard as static.
            nd = sorted(L["noise_dbs"])
            log.update(noise_db=nd[len(nd) // 2], noise_db_min=nd[0], snr_end=round(L["snr"], 1))
        s = L["feat"].summary() if L.get("feat") is not None else None
        if s:
            # Static and digital measures over the audio (audiofeat.py), on
            # every NFM stop with a second of it, rejected stops included.
            log.update(s)
        if L.get("via"):
            log["found_by"] = L["via"]
        if L.get("priority"):
            log["priority"] = True
        if L.get("classified"):
            # Checks set to play and classify that fired on this stop.
            log["checks"] = L["classified"]
        if L.get("digital"):
            d = dict(protocol=", ".join(sorted(L["protos"])),
                     # Seconds from the stop to dsd-neo, and from dsd-neo
                     # to its first sync; the mode it was started in.
                     handed_s=round(L["dig_start"] - L["start"], 2),
                     sync_s=(round(L["sync_at"] - L["dig_start"], 2)
                             if L.get("sync_at") is not None else None),
                     mode=L.get("hint") or "auto",
                     voice_protocol=", ".join(sorted(L["vprotos"])),
                     trunked=bool(L["followed"] or L["cc"]),
                     control_mhz=L["cc"] / 1e6 if L["cc"] else None,
                     followed_mhz=L["followed"], voice=L["voiced"],
                     encrypted=L["enc"], clear_calls=L["clear"])
            # P25 transmissions joined at their header or late (header missed).
            ph, pl = getattr(self.digital, "p25_header", 0), getattr(self.digital, "p25_late", 0)
            if ph or pl:
                d.update(p25_header=ph, p25_late=pl)
            # One line for the Ended column; the parts are in `digital`.
            what = d["protocol"] or "digital, protocol not identified"
            if d["trunked"]:
                what += ", trunked"
            if d["voice"]:
                what += ", voice decoded"
            elif d["encrypted"]:
                what += ", encrypted: not decoded"
            else:
                what += ", no voice decoded"
            if d["encrypted"] and d["voice"]:
                what += " (some calls encrypted)"
            acc = access_codes(getattr(self.digital, "access", None))
            if acc:
                # The channel's access code (NAC, color code, RAN): what a
                # tone is to an analog channel. The one reported most often;
                # every one seen in `accesses`.
                log.update(access=acc[0], accesses=acc)
                what += f", {access_text(acc[0])}"
            log.update(digital=d, talkgroups=L["tgs"], why=f"{why}; {what}")
            if L.get("tg_ids"):
                log["talkgroup_ids"] = sorted(L["tg_ids"])[:64]
            if calls:
                # dsd-neo's per-call recordings, in recordings/digital/.
                for c in calls:
                    c["path"] = os.path.join(self.digital.rec_dir, c["file"])
                log.update(calls=calls, calls_dir=self.digital.rec_dir)
            voice_protocols(log)
            if hasattr(self.digital, "seq"):
                self._dig_stops[self.digital.seq] = log["id"]
        if self.tap:
            with self._timed("recording close"):
                self.tap.end(L, log)
        vt = voice_type(log)
        if vt:
            log["voice_type"] = vt
        self.heard.insert(0, log)
        with self._timed("Heard save"):
            self._trim_heard()
            self._save_heard()
        with self._timed("page update"):
            self.on_log(log)
        self.locked = None
        if not L.get("served") and not L.get("look"):
            self.pos = L["f"]
            self._new_pass()
        self._seat()

    def _audible_calls(self, calls):
        """The calls whose recordings can hold speech (audible_call); the
        rest are deleted."""
        d = getattr(self.digital, "rec_dir", None)
        if not d:
            return list(calls)
        kept = []
        for c in calls:
            path = os.path.join(d, c["file"])
            if audible_call(path):
                kept.append(c)
            else:
                try:
                    os.remove(path)
                except OSError:
                    pass
        return kept

    def _late_calls(self):
        """Calls dsd-neo published while it was being stopped (see
        trunk.Digital.end): add them to their stop's Heard entry."""
        changed = False
        while self.digital.late:
            seq, calls = self.digital.late.pop(0)
            hid = self._dig_stops.pop(seq, None)
            h = next((h for h in self.heard if h.get("id") == hid), None) if hid else None
            calls = self._audible_calls(calls)
            if h is None or not calls:
                continue
            for c in calls:
                c["path"] = os.path.join(self.digital.rec_dir, c["file"])
            if h.get("digital") and not h["digital"].get("voice"):
                h["digital"]["voice"] = True        # the call came after the stop ended
                h["why"] = h["why"].replace(", no voice decoded", ", voice decoded")
            h.setdefault("calls", []).extend(calls)
            h["calls_dir"] = self.digital.rec_dir
            voice_protocols(h)
            vt = voice_type(h)
            if vt:
                h["voice_type"] = vt
            changed = True
        if changed:
            self._save_heard()

    def _seat(self):
        """Point win_i at the first window, in the scan direction, holding a
        channel beyond the cursor; wrap to the far end if there is none."""
        if not self.windows:
            return
        d = self.direction
        order = range(len(self.windows)) if d > 0 else range(len(self.windows) - 1, -1, -1)
        if self.pending is not None:
            # Strongest first, part way through a window: back to it, with
            # the cursor where it was (perhaps still at the start).
            for i in order:
                if self.windows[i][0] == self.pending[0]:
                    self.win_i = i
                    return
        if self.pos is not None:
            for i in order:
                if any((f - self.pos) * d > 0 for f in self.windows[i][2]):
                    self.win_i = i
                    return
        self.pos = None
        self._new_pass()
        self.win_i = order[0]

    def run(self, stop):
        errors = 0
        while not stop.is_set():
            try:
                self.step()
                errors = 0
            except Exception as e:                # keep the page alive; say what broke
                errors += 1
                print(f"radio error ({errors}): {e}", flush=True)
                self.on_status(dict(type="error", text=f"Radio error: {e}. Retrying."))
                if self.locked:
                    # Log the stop that was playing (and close its
                    # recording), rather than drop it.
                    try:
                        self._release(f"radio error: {e}")
                    except Exception as e3:
                        print(f"could not log the stop: {e3}", flush=True)
                        self.locked = None
                self.center = None                # retune on the next lock or sweep
                stop.wait(min(10, 2 * errors))    # ends at once on shutdown
                if stop.is_set():
                    break
                try:
                    # The stream first; after REOPEN_AFTER errors in a row,
                    # the whole device (the service may have restarted).
                    if errors >= REOPEN_AFTER and hasattr(self.radio, "reopen"):
                        print("radio: reopening the device", flush=True)
                        self.radio.reopen()
                        print("radio: reopened", flush=True)
                        self.on_log(dict(type="notice", text="Radio reopened after errors"))
                    elif hasattr(self.radio, "recover"):
                        self.radio.recover()
                except Exception as e2:
                    print(f"recover failed: {e2}", flush=True)
        self.activity.save()
        self.radio.close()
        print("radio: closed", flush=True)


def lock_events(scanner, seconds):
    """Run a scanner on a non-realtime source for `seconds` of radio time and
    return the log entries; used by the tests."""
    logs = []
    scanner.on_log = logs.append
    while scanner.clock < seconds:
        scanner.step()
    return logs


if __name__ == "__main__":                    # quick look at the simulator
    s = Scanner(SimRadio(), on_log=print)
    print(len(s.windows), "windows per sweep")
    lock_events(s, 60)
    print("sweep takes", s.last_sweep_s, "s of radio time (plus retune latency on a real radio)")
