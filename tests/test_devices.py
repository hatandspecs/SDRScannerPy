"""Radio profiles. No hardware: SoapySDR's enumeration is stood in for.

    cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python -m pytest -q tests/test_devices.py
"""
import json
import os

import pytest

import scanner
from devices import PROFILES, RSPDUO, RTLSDR, clock_spurs, list_radios, profile_for

HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sdrscannerpy")
FAKE_SERIAL = "DEADBEEF0000"


def test_rspduo_profile_is_todays_constants():
    # Wiring profiles in must change nothing for the RSPduo.
    assert RSPDUO.sweep_fs == scanner.SWEEP_FS
    assert RSPDUO.bandwidth == scanner.SWEEP_BW
    assert RSPDUO.usable_hz == scanner.USABLE_HZ
    assert RSPDUO.dc_mask_hz == scanner.DC_MASK_HZ
    assert RSPDUO.shift_hz == scanner.SHIFT_HZ
    assert RSPDUO.settle_s == scanner.SETTLE_S
    assert RSPDUO.filter_edges_hz == scanner.FILTER_EDGES_HZ
    assert not RSPDUO.needs_resampler
    plan = json.load(open(os.path.join(HERE, "bands.json")))
    assert RSPDUO.antennas == plan["antennas"]


@pytest.mark.parametrize("p", PROFILES.values(), ids=PROFILES.keys())
def test_every_profile_is_self_consistent(p):
    assert p.usable_hz < p.sweep_fs / 2
    assert p.dc_mask_hz < p.usable_hz
    assert p.shift_hz > 2 * p.dc_mask_hz, "a shift that small leaves channels in the blind spot"
    assert p.freq_range_hz[0] < p.freq_range_hz[1]
    plan = json.load(open(os.path.join(HERE, "bands.json")))
    if p.antennas:                     # none named: the radio's default input for all
        assert set(plan["antennas"]) <= set(p.antennas), "a band-plan role has no antenna"


def test_rtlsdr_runs_at_a_whole_multiple_of_the_channel_rate():
    assert not RTLSDR.needs_resampler        # 2.0 MS/s / 250 kS/s = 8
    assert RTLSDR.verified                   # a Blog V4, tools/radio_probe.py
    assert RTLSDR.antenna("hf") == "RX"


def test_enumeration_entries_map_to_profiles():
    duo = dict(driver="sdrplay", label=f"SDRplay Dev0 RSPduo {FAKE_SERIAL} - Single Tuner",
               mode="ST", serial=FAKE_SERIAL)
    assert profile_for(duo) is RSPDUO
    assert profile_for(dict(duo, mode="DT")) is None          # dual tuner: not described
    assert profile_for(dict(driver="sdrplay", label="SDRplay Dev0 RSP1A")).id == "rsp"
    assert profile_for(dict(driver="rtlsdr", label="Generic RTL2832U OEM :: BEEF0001")) is RTLSDR
    assert profile_for(dict(driver="audio")) is None              # no profile for it


def test_listing_never_carries_a_serial():
    entries = [dict(driver="sdrplay", label=f"SDRplay Dev0 RSPduo {FAKE_SERIAL} - Single Tuner",
                    mode="ST", serial=FAKE_SERIAL),
               dict(driver="rtlsdr", label="Generic RTL2832U OEM :: BEEF0002",
                    serial="BEEF0002", manufacturer="Realtek")]
    radios = list_radios(entries)
    text = json.dumps(radios)
    assert FAKE_SERIAL not in text and "BEEF0002" not in text
    assert all("serial" not in r for r in radios)
    assert [r["profile"] for r in radios] == ["rspduo", "rtlsdr"]
    assert "<serial>" in radios[0]["label"]


def test_clock_spurs():
    assert clock_spurs(RSPDUO, 100e6, 150e6) == [120e6, 144e6]
    assert clock_spurs(RTLSDR, 140e6, 150e6) == [144e6]        # 5 x 28.8 MHz


# -- the scanner built for an RTL-SDR, in the simulator ----------------------
import pytest  # noqa: E402

import scanner  # noqa: E402


@pytest.fixture
def rtl():
    scanner.use_profile(RTLSDR)
    yield
    scanner.use_profile(RSPDUO)


def test_rtlsdr_profile_sets_the_scanners_numbers(rtl):
    assert scanner.SWEEP_FS == 2_000_000 and scanner.LOCK_READ == 100_000
    assert scanner.NFFT == 2048                       # 977 Hz bins, as on the RSPduo
    assert scanner.FREQ_RANGE_MHZ == (24.0, 1300.0)
    clock = {d["mhz"] for d in scanner.DEFAULT_LOCKOUTS if "clock harmonic" in d["why"]}
    assert {144.0, 432.0} <= clock and 120.0 not in clock
    # No HF: nothing below 24 MHz is planned.
    assert all(f >= 24e6 for f in scanner.channels_for(set(scanner.BY_ID)))


def test_rtlsdr_scanner_finds_2m_and_70cm_in_the_simulator(rtl):
    s = scanner.Scanner(scanner.SimRadio(tx=[(146_940_000, "NFM", 3.0, 9.0, 1.0, 0.05),
                                             (446_000_000, "NFM", 2.0, 6.0, 2.0, 0.04)]),
                        enabled={"2m", "70cm"})
    assert {w[1] for w in s.windows} == {"RX"}
    while s.clock < 40:
        s.step()
    assert {146_940_000, 446_000_000} <= {h["f"] for h in s.heard}


def test_switching_back_restores_the_rspduo(rtl):
    scanner.use_profile(RSPDUO)
    assert scanner.SWEEP_FS == 8_000_000 and scanner.NFFT == 8192
    assert scanner.DEFAULT_ANTENNA == "Tuner 2 50 ohm"
    assert scanner.BY_ID["2m"]["antenna"] == "Tuner 2 50 ohm"
    assert 120.0 in {d["mhz"] for d in scanner.DEFAULT_LOCKOUTS}


def test_a_saved_skip_list_takes_this_radios_clock_harmonics(rtl):
    old = [dict(mhz=120.0, why="RSPduo clock harmonic (5 x 24 MHz), not a signal", by="builtin"),
           dict(mhz=146.52, why="Locked out from the page", by="you")]
    out = scanner._reconcile_clock(old)
    mhz = {e["mhz"] for e in out}
    assert 120.0 not in mhz and 146.52 in mhz and 144.0 in mhz


# -- choosing the radio --------------------------------------------------------
ENTRIES = [dict(driver="rtlsdr", label="Generic RTL2832U OEM :: BEEF0002", serial="BEEF0002",
                product="Blog V4", tuner="Rafael Micro R828D"),
           dict(driver="sdrplay", label="SDRplay Dev0 RSPduo BEEF0003 - Single Tuner",
                mode="ST", serial="BEEF0003")]


def test_available_radios_carry_no_serial_where_the_page_sees_them():
    from devices import available
    radios = available(ENTRIES)
    assert [r["profile"] for r in radios] == ["rtlsdr", "rspduo"]
    for r in radios:
        assert "BEEF0002" not in r["id"] + r["label"] and "BEEF0003" not in r["id"] + r["label"]
    assert radios[0]["label"] == "RTL-SDR (Blog V4 Rafael Micro R828D)"
    assert "serial=BEEF0002" in radios[0]["args"]                # kept by the server only
    assert available(ENTRIES)[0]["id"] == radios[0]["id"]        # the same radio, the same id


def _picker(tmp_path, opened, chosen=None):
    radios = [dict(id="sim-rtlsdr", profile="rtlsdr", label="Simulator, RTL-SDR numbers"),
              dict(id="sim-rspduo", profile="rspduo", label="Simulator, RSPduo numbers")]

    def open_radio(rid):
        opened.append(rid)
        return scanner.SimRadio(tx=[(146_940_000, "NFM", 3.0, 9.0, 1.0, 0.05)])
    return scanner.Scanner(None, radios=radios, open_radio=open_radio, radio_id=chosen,
                           enabled={"2m"}, powered=False,
                           settings_path=str(tmp_path / "settings.json"))


def test_no_radio_is_opened_until_one_is_chosen(tmp_path):
    opened, logs = [], []
    s = _picker(tmp_path, opened)
    s.on_log = logs.append
    assert s.radio_id is None and isinstance(s.radio, scanner.NoRadio)
    s.command("power", on=True)
    s.step()
    assert not s.powered and opened == []
    assert any(m.get("text") == "Choose a radio first" for m in logs)
    s.command("radio", id="sim-rtlsdr")
    s.step()
    assert opened == [] and scanner.SWEEP_FS == 2_000_000       # chosen, not yet opened
    s.command("power", on=True)
    while s.clock < 20:
        s.step()
    assert opened == ["sim-rtlsdr"] and s.powered
    assert 146_940_000 in {h["f"] for h in s.heard}
    scanner.use_profile(RSPDUO)


def test_switching_radios_while_playing_closes_one_and_opens_the_other(tmp_path):
    opened = []
    s = _picker(tmp_path, opened, chosen="sim-rtlsdr")
    s.command("power", on=True)
    for _ in range(50):
        s.step()
    s.command("radio", id="sim-rspduo")
    s.step()
    assert opened == ["sim-rtlsdr", "sim-rspduo"] and s.powered
    assert scanner.SWEEP_FS == 8_000_000
    # Remembered, and offered again next time only if plugged in.
    assert _picker(tmp_path, []).radio_id == "sim-rspduo"
    scanner.use_profile(RSPDUO)


# -- the radios built in but not yet tested -------------------------------------
@pytest.mark.parametrize("pid", sorted(PROFILES))
def test_every_profile_builds_a_scanner(pid):
    p = PROFILES[pid]
    try:
        scanner.use_profile(p)
        assert scanner.SWEEP_FS == p.sweep_fs
        s = scanner.Scanner(scanner.SimRadio(tx=[]), enabled={"2m", "70cm"})
        assert s.windows, pid
        if p.rates:                                  # each candidate rate builds too
            for fs in p.rates:
                scanner.use_profile(p.refined(fs, *p.freq_range_hz))
    finally:
        scanner.use_profile(RSPDUO)


def test_enumeration_entries_of_other_radios_map_to_their_profiles():
    from devices import AIRSPY, BLADERF, HACKRF, LIMESDR, PLUTOSDR, RSP_OTHER, available
    cases = [(dict(driver="sdrplay", label="SDRplay Dev0 RSP1A BEEF0005", serial="BEEF0005"), RSP_OTHER),
             (dict(driver="sdrplay", label="SDRplay Dev0 RSPdx BEEF0006", serial="BEEF0006"), RSP_OTHER),
             (dict(driver="airspy", label="AirSpy One [DEADBEEF00000007]", serial="DEADBEEF00000007"), AIRSPY),
             (dict(driver="hackrf", label="HackRF One #0 DEADBEEF00000000", serial="DEADBEEF00000000"), HACKRF),
             (dict(driver="lime", label="LimeSDR Mini [USB 3.0] 1D3AC1", serial="1D3AC1"), LIMESDR),
             (dict(driver="plutosdr", label="PlutoSDR #0 usb:1.5.5", uri="usb:1.5.5"), PLUTOSDR),
             (dict(driver="bladerf", label="bladeRF #0 [ABCD]", serial="ABCD"), BLADERF)]
    for e, p in cases:
        assert profile_for(e) is p, e
    radios = available([e for e, _ in cases])
    assert all(r["label"].endswith(", untested") for r in radios)
    assert radios[0]["label"].startswith("RSP1A") and radios[1]["label"].startswith("RSPdx")
    assert "uri=usb:1.5.5" in radios[5]["args"]


def test_a_profile_takes_the_rate_and_range_the_radio_reports():
    from devices import AIRSPY, PLUTOSDR
    mini = AIRSPY.refined(6_000_000, 24e6, 1.8e9)
    assert mini.sweep_fs == 6_000_000 and mini.usable_hz == 2_400_000
    stock = PLUTOSDR.refined(8_000_000, 325e6, 3.8e9)
    assert stock.freq_range_hz == (325e6, 3.8e9)
    assert RTLSDR.refined(2_000_000, -1000, 1.764e9) is RTLSDR      # tested: unchanged
    assert RSPDUO.refined(8_000_000, -1000, 2e9) is RSPDUO
