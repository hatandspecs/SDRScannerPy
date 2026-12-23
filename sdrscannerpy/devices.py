"""Radio profiles: everything the scanner assumes about the radio, per radio.

Today those assumptions are constants in scanner.py and bands.json, all
the RSPduo's. A profile gathers them so another SoapySDR radio can be
described rather than coded for. The RSPduo profile repeats today's
constants exactly (test_devices.py checks), so wiring profiles in changes
nothing for it.

`verified` says whether the numbers were measured on the radio. The
RTL-SDR's come from its specifications and common practice and are to be
measured on the borrowed unit (PLAN.md, the device phase): settle time,
usable width, the DC spike's width, and the gain to run at.

`list_radios()` reports what is plugged in without opening anything, and
never returns a serial number: SoapySDR puts it in each entry and often in
the label too.
"""
from dataclasses import dataclass, field

CHANNEL_FS = 250_000            # the scanner's channel rate (scanner.LOCK_FS)


@dataclass(frozen=True)
class Profile:
    id: str
    name: str
    driver: str                         # SoapySDR driver key
    args: str                           # device string to open it
    sweep_fs: int                       # sample rate, kept for the whole session
    bandwidth: int                      # analog filter to request; 0 leaves the driver's
    usable_hz: int                      # each side of center, inside the roll-off
    dc_mask_hz: int                     # each side of center, the zero-IF spike
    shift_hz: int                       # window shift on alternate sweeps (> 2 x dc_mask)
    settle_s: float                     # discarded after a retune
    freq_range_hz: tuple                # what the radio tunes
    clock_hz: float                     # reference clock: its multiples are spurs
    filter_edges_hz: tuple = ()         # front-end filter changes; a window must not span one
    antennas: dict = field(default_factory=dict)    # band-plan role -> antenna name
    settings_off: tuple = ()            # writeSetting(k, "false") on open (bias-T etc.)
    gain: dict = field(default_factory=dict)        # gain mode and elements
    stream_args: dict = field(default_factory=dict)  # setupStream keyword args
    service: str = ""                   # what to suggest when samples stop
    verified: bool = False
    # Untested radios: rates to try, best first (the first the radio lists
    # is used), and the usable width as a fraction of each side, so the
    # profile follows the rate the radio gives. Empty / 0 keep sweep_fs
    # and usable_hz as they are.
    rates: tuple = ()
    usable_frac: float = 0.0

    @property
    def needs_resampler(self):
        """True when the channel rate is not a whole fraction of the sweep
        rate, so demod.Channelizer alone cannot reach it."""
        return self.sweep_fs % CHANNEL_FS != 0

    def antenna(self, role):
        """The input for a band-plan role; "" leaves the radio's own
        default input (profiles that name none)."""
        if not self.antennas:
            return ""
        return self.antennas.get(role) or next(iter(self.antennas.values()))

    @property
    def short(self):
        """The name without the detail in brackets or the maker: "RSPduo"."""
        return self.name.split(" (")[0].replace("SDRplay ", "")

    def refined(self, fs, lo_hz, hi_hz):
        """This profile with the rate the radio was opened at and its tuning
        range narrowed to what the radio reports (a stock PlutoSDR stops at
        325 MHz, a bladeRF 1 at 300)."""
        from dataclasses import replace
        lo = max(self.freq_range_hz[0], lo_hz)
        hi = min(self.freq_range_hz[1], hi_hz)
        usable = int(fs / 2 * self.usable_frac) if self.usable_frac else self.usable_hz
        if fs == self.sweep_fs and (lo, hi) == tuple(self.freq_range_hz) and usable == self.usable_hz:
            return self
        return replace(self, sweep_fs=int(fs), usable_hz=usable, freq_range_hz=(lo, hi))


RSPDUO = Profile(
    id="rspduo", name="SDRplay RSPduo (single tuner)", driver="sdrplay",
    args="driver=sdrplay,mode=ST",
    sweep_fs=8_000_000, bandwidth=8_000_000, usable_hz=3_500_000, dc_mask_hz=150_000,
    shift_hz=400_000, settle_s=0.01,
    freq_range_hz=(1_000, 2_000_000_000), clock_hz=24e6,
    filter_edges_hz=(2_000_000, 12_000_000, 30_000_000),
    antennas={"hf": "Tuner 1 50 ohm", "vhf_uhf": "Tuner 2 50 ohm", "uhf_tuner1": "Tuner 1 50 ohm"},
    settings_off=("biasT_ctrl", "rfnotch_ctrl", "dabnotch_ctrl"),
    gain=dict(agc=True, RFGR=4),
    service="is the SDRplay API service running?",
    verified=True,                      # test_live.py, 2026-12-19 and 20
)

RTLSDR = Profile(
    id="rtlsdr", name="RTL-SDR (RTL2832U with R820T/R820T2/R828D)", driver="rtlsdr",
    args="driver=rtlsdr",
    # 2.0 MS/s: 8 x the channel rate, so demod.Channelizer reaches 250 kS/s
    # by whole-number decimation and no resampler is needed. 2.4 MS/s is
    # the usual highest rate without dropped samples over USB 2; 2.0 gives
    # up 0.4 MHz per look for a simpler, proven path. The RTL2832U's own
    # decimating filter is flat to about +/-0.8 MHz at this rate.
    sweep_fs=2_000_000, bandwidth=0, usable_hz=800_000, dc_mask_hz=50_000,
    shift_hz=150_000, settle_s=0.05,
    # R820T/R820T2 tune 24 to 1766 MHz. Below 24 MHz needs direct sampling
    # (most dongles) or the RTL-SDR Blog V4's built-in upconverter with its
    # own driver build; neither is assumed here.
    freq_range_hz=(24_000_000, 1_764_000_000), clock_hz=28.8e6,     # 1.764 GHz as the V4 reports it
    antennas={"hf": "RX", "vhf_uhf": "RX", "uhf_tuner1": "RX"},
    settings_off=("biastee",),          # SoapyRTLSDR's bias-T key (Blog V3/V4)
    # tools/radio_probe.py on a Blog V4, 2026-12-22: on 70 cm the floor
    # leaves the ADC's own noise near 20 dB of gain and a signal's margin
    # stops growing past 36.4 (16.0 dB at 29.7, 17.9 at 36.4, 18.4 at
    # 40.2); on 2 m local noise already sets the floor at any gain.
    gain=dict(agc=False, TUNER=36.4),
    # SoapyRTLSDR's defaults (15 buffers of 262144 bytes) hold about a
    # second of samples at 2 MS/s, all from before a retune. 16384 bytes
    # (4 ms) per buffer keeps what a retune leaves in flight small.
    stream_args=dict(bufflen="16384", buffers="16"),
    service="is the RTL-SDR plugged in, and the DVB-TV driver kept off it?",
    # Measured on a Blog V4 (R828D), 2026-12-22, tools/radio_probe.py: no
    # drops in 20 s at 2.0 MS/s; setFrequency blocks 41 ms and fresh
    # samples follow 7 ms later, settled at once on 19 of 20 hops (one
    # 1250 -> 98 MHz jump took 102 ms); the floor is within 1 dB out to
    # +889/-807 kHz; the DC spike is one bin. Other RTL-SDRs (R820T)
    # are unmeasured.
    verified=True,
)

# -- Built in, not yet tested -------------------------------------------
# Numbers from each radio's published specifications and its SoapySDR
# module's behavior, to be measured (tools/radio_probe.py does it for an
# RTL-SDR; the same steps apply). Each opens at the first of `rates` it
# lists, all whole multiples of 1 MS/s so the channelizer divides to the
# 250 kS/s channel and to broadcast FM's 1 MS/s, and takes the tuning
# range the radio reports. No clock harmonics are skipped (clock_hz 0)
# until measured: the steady-carrier rule passes them over meanwhile.
# Antennas are left at the radio's default input.
_UNTESTED = "untested: built from specifications; reports welcome"

RSP_OTHER = Profile(
    id="rsp", name="SDRplay RSP (RSP1, RSP1A, RSP1B, RSP2, RSPdx)", driver="sdrplay",
    args="driver=sdrplay",
    sweep_fs=8_000_000, bandwidth=8_000_000, usable_hz=3_500_000, dc_mask_hz=150_000,
    shift_hz=400_000, settle_s=0.01,
    freq_range_hz=(1_000, 2_000_000_000), clock_hz=24e6,     # the same 24 MHz reference
    filter_edges_hz=(2_000_000, 12_000_000, 30_000_000),
    settings_off=("biasT_ctrl", "rfnotch_ctrl", "dabnotch_ctrl"),
    gain=dict(agc=True, RFGR=4),
    service="is the SDRplay API service running?",
)

AIRSPY = Profile(
    id="airspy", name="Airspy (R2, Mini)", driver="airspy", args="driver=airspy",
    # 10 MS/s on an R2, 6 on a Mini (2.5 and 3 do not divide to 1 MS/s).
    sweep_fs=10_000_000, rates=(10_000_000, 6_000_000), bandwidth=0,
    usable_hz=4_000_000, usable_frac=0.8, dc_mask_hz=20_000, shift_hz=100_000,
    settle_s=0.05, freq_range_hz=(24_000_000, 1_800_000_000), clock_hz=0,
    gain=dict(agc=False, LNA=10, MIX=10, VGA=10),
)

HACKRF = Profile(
    id="hackrf", name="HackRF One", driver="hackrf", args="driver=hackrf",
    sweep_fs=8_000_000, rates=(8_000_000,), bandwidth=0,
    usable_hz=3_000_000, usable_frac=0.75, dc_mask_hz=150_000, shift_hz=400_000,
    # Its USB transfers hold about a quarter second at 8 MS/s.
    settle_s=0.1, freq_range_hz=(1_000_000, 6_000_000_000), clock_hz=0,
    gain=dict(agc=False, AMP=0, LNA=24, VGA=20),
)

LIMESDR = Profile(
    id="lime", name="LimeSDR (USB, Mini)", driver="lime", args="driver=lime",
    sweep_fs=8_000_000, rates=(8_000_000,), bandwidth=8_000_000,
    usable_hz=3_000_000, usable_frac=0.75, dc_mask_hz=100_000, shift_hz=250_000,
    settle_s=0.05, freq_range_hz=(100_000, 3_800_000_000), clock_hz=0,
    gain=dict(agc=False, overall=40.0),
)

PLUTOSDR = Profile(
    id="pluto", name="ADALM-Pluto (PlutoSDR)", driver="plutosdr", args="driver=plutosdr",
    sweep_fs=8_000_000, rates=(8_000_000,), bandwidth=8_000_000,
    usable_hz=3_200_000, usable_frac=0.8, dc_mask_hz=100_000, shift_hz=250_000,
    # Stock firmware tunes 325 MHz up; the common 70 MHz-6 GHz change is
    # read from the radio when it opens.
    settle_s=0.05, freq_range_hz=(70_000_000, 6_000_000_000), clock_hz=0,
    gain=dict(agc=True),
)

BLADERF = Profile(
    id="bladerf", name="bladeRF (2.0 micro, 1)", driver="bladerf", args="driver=bladerf",
    sweep_fs=8_000_000, rates=(8_000_000,), bandwidth=8_000_000,
    usable_hz=3_000_000, usable_frac=0.75, dc_mask_hz=100_000, shift_hz=250_000,
    settle_s=0.05, freq_range_hz=(47_000_000, 6_000_000_000), clock_hz=0,
    gain=dict(agc=False, overall=30.0),
)

PROFILES = {p.id: p for p in (RSPDUO, RTLSDR, RSP_OTHER, AIRSPY, HACKRF, LIMESDR,
                              PLUTOSDR, BLADERF)}
TESTED = ("rspduo", "rtlsdr")         # on hardware; the rest are built from specifications


def profile_for(info):
    """The profile for one SoapySDR enumeration entry (a dict of strings),
    or None if this radio has none yet."""
    driver = info.get("driver", "")
    if driver == "sdrplay":
        # The RSPduo is listed once per mode; ST is the one the scanner
        # opens. The other RSPs share one untested profile.
        label = info.get("label", "")
        if "RSPduo" in label:
            return RSPDUO if info.get("mode", "ST") == "ST" else None
        return RSP_OTHER if "RSP" in label else None
    return {"rtlsdr": RTLSDR, "airspy": AIRSPY, "hackrf": HACKRF, "lime": LIMESDR,
            "plutosdr": PLUTOSDR, "bladerf": BLADERF}.get(driver)


def _redact(info):
    """An enumeration entry without its serial number, anywhere in it."""
    serial = info.get("serial", "")
    out = {}
    for k, v in info.items():
        if k == "serial":
            continue
        out[k] = v.replace(serial, "<serial>") if serial and isinstance(v, str) else v
    return out


def list_radios(entries=None):
    """What is plugged in, without opening it: one dict per SoapySDR entry
    (serial removed) with 'profile', the profile id or None. `entries`
    stands in for SoapySDR's enumeration in the tests."""
    if entries is None:
        import soapy_env  # noqa: F401  (driver path and quiet logging, before SoapySDR)
        import SoapySDR
        entries = [dict(e) for e in SoapySDR.Device.enumerate()]
    radios = []
    for e in entries:
        e = {str(k): str(v) for k, v in dict(e).items()}
        p = profile_for(e)
        r = _redact(e)
        r["profile"] = p.id if p else None
        radios.append(r)
    return radios


def radio_key(info):
    """A stable name for one radio that does not reveal its serial: the
    same dongle gets the same key every time, so a choice can be
    remembered, and the key alone cannot be turned back into the serial."""
    import hashlib
    raw = f"{info.get('driver', '')}:{info.get('serial', '') or info.get('label', '')}"
    return hashlib.sha256(raw.encode()).hexdigest()[:10]


def available(entries=None):
    """The radios plugged in that have a profile, for choosing one: dicts
    with `id` (profile and radio_key), `profile`, `label` (what the page
    shows, no serial) and `args` (the device string to open it, which
    names the serial: kept by the server, never sent to the page)."""
    if entries is None:
        import soapy_env  # noqa: F401
        import SoapySDR
        entries = [dict(e) for e in SoapySDR.Device.enumerate()]
    out, seen = [], set()
    for e in entries:
        e = {str(k): str(v) for k, v in dict(e).items()}
        p = profile_for(e)
        if not p:
            continue
        rid = f"{p.id}-{radio_key(e)}"
        if rid in seen:
            continue
        seen.add(rid)
        extra = " ".join(v for v in (e.get("product", ""), e.get("tuner", "")) if v)
        model = next((m for m in ("RSP1A", "RSP1B", "RSPdx-R2", "RSPdx", "RSP2", "RSP1")
                      if m in e.get("label", "")), "") if p.id == "rsp" else ""
        label = (model or p.short) + (f" ({extra})" if extra else "")
        if p.id not in TESTED:
            label += ", untested"
        args = p.args + "".join(f",{k}={e[k]}" for k in ("serial", "uri") if e.get(k))
        out.append(dict(id=rid, profile=p.id, label=label, args=args))
    return out


def clock_spurs(profile, lo_hz, hi_hz):
    """Multiples of the radio's reference clock between lo and hi: steady
    carriers of its own that would hold a scan."""
    if not profile.clock_hz:
        return []
    k0 = int(-(-lo_hz // profile.clock_hz))
    out = []
    k = max(k0, 1)
    while k * profile.clock_hz <= hi_hz:
        out.append(k * profile.clock_hz)
        k += 1
    return out
