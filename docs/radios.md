# Radios

SDRScannerPy reaches every radio through
[SoapySDR](https://github.com/pothosware/SoapySDR): one interface, with a
small driver module per kind of radio. What the scanner needs to know about
a radio beyond that (its sample rate, how much of each look is usable, the
spike at the tuned center, how long a retune takes, what it tunes, its
antenna inputs and its clock) is a *profile* in `sdrscannerpy/devices.py`.
Adding a radio is adding a profile and its SoapySDR module; no radio has
code of its own.

## What is built in

Only two radios have been tested on hardware. The rest are built from
their specifications and their SoapySDR modules' behavior, and show as
*untested* in the page's Radio list.

| Radio | Profile | SoapySDR module (conda-forge name) | Status |
|---|---|---|---|
| SDRplay RSPduo | `rspduo` | SoapySDRPlay3, with SDRplay's API (from sdrplay-rspduo-fedora) | **Tested**: 10-hour runs, sweep, listening, digital decoding |
| RTL-SDR Blog V4 | `rtlsdr` | `soapysdr-module-rtlsdr` | **Tested**: measured with `tools/radio_probe.py`, 25 minutes on 2 m and 70 cm |
| Other RTL-SDRs (R820T, R820T2) | `rtlsdr` | `soapysdr-module-rtlsdr` | Untested; the V4's numbers are assumed |
| SDRplay RSP1, RSP1A, RSP1B, RSP2, RSPdx | `rsp` | SoapySDRPlay3 | Untested; the RSPduo's numbers, the radio's default antenna input |
| Airspy R2, Mini | `airspy` | `soapysdr-module-airspy` | Untested; 10 MS/s on an R2, 6 on a Mini |
| HackRF One | `hackrf` | `soapysdr-module-hackrf` | Untested; 8 MS/s |
| LimeSDR USB, Mini | `lime` | `soapysdr-module-lms7` | Untested; 8 MS/s |
| ADALM-Pluto | `pluto` | `soapysdr-module-plutosdr` | Untested; 8 MS/s; stock firmware starts at 325 MHz, so 2 m needs the common 70 MHz change |
| bladeRF 2.0 micro, bladeRF 1 | `bladerf` | `soapysdr-module-bladerf` | Untested; 8 MS/s |

How to read the status: *tested* means the profile's numbers were
measured on that radio and the scanner ran on it on the air. *Untested*
means the radio appears in the list, opens at a rate it offers, and takes
the tuning range it reports, but nobody has yet checked that the sweep
finds signals, that retunes settle in time, or that its gain setting
suits scanning.

What every untested profile assumes until measured:

- **Rates.** Each opens at the first of its candidate rates that the
  radio offers, all whole multiples of 1 MS/s, so channels and broadcast
  FM are cut out by whole-number decimation.
- **Usable width.** 75 to 80% of each side of the window.
- **Clock harmonics.** None skipped: the steady-carrier rule passes over
  the radio's own spurs once it has stopped on them.
- **Antenna.** The radio's default input for every group.
- **Gain.** A middle setting; AGC on the PlutoSDR and the RSPs.

Not built in yet: radios whose rates do not divide to 1 MS/s (the
Airspy HF+ runs at 768 kS/s and up, and needs the resampler in
`resample.py` wired in), network sources (rtl_tcp, SoapyRemote), and HF
on an RTL-SDR through direct sampling or the V4's upconverter.

## Installing a radio's driver

Where the SoapySDR module comes from depends on how SDRScannerPy was
installed:

- **The AppImage** uses the computer's own modules, from its
  `SoapySDR/modules0.8` folders, as the README's Install, step 1,
  describes. The table above names each module; the distribution's
  package names differ (Fedora `soapy-rtlsdr`, Debian and Ubuntu
  `soapysdr-module-rtlsdr`). `SDRScannerPy-x86_64.AppImage --check` lists
  what it found and why a module did not load.
- **A git clone** uses the conda environment's modules, below.

The environment in `environment.yaml` brings every module above except
SoapySDRPlay3, which comes with SDRplay's API from
[sdrplay-rspduo-fedora](https://github.com/hatandspecs/sdrplay-rspduo-fedora):

```bash
cd ~/git_repos/SDRScannerPy && conda env create -f environment.yaml
```

Some radios also need a system package for the udev rule that lets a
user open them without root. On Fedora, for an RTL-SDR, HackRF, Airspy
or PlutoSDR:

```bash
sudo dnf install -y rtl-sdr hackrf airspyone_host libiio
```

Fedora has no package for the LimeSDR's or the bladeRF's rule; each
project publishes its own (LimeSuite's `udev-rules`, bladeRF's
`host/misc/udev`).

An RTL-SDR also needs the TV-tuner driver kept off it:

```bash
echo 'blacklist dvb_usb_rtl28xxu' | sudo tee /etc/modprobe.d/blacklist-rtlsdr.conf
```

## Testing an untested radio

Help with any radio above is welcome. Three steps, each receive-only:

1. **See that it is found.** Start the scanner and open the *Radio*
   list at the top of the page: the radio should be there, marked
   *untested*. If it is not, SoapySDR cannot see it:

   ```bash
   ~/.conda/envs/sdrscannerpy/bin/SoapySDRUtil --find
   ```

   That output includes the radio's serial number; leave it out of a
   report.

2. **Measure it.** With the scanner closed:

   ```bash
   cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrscannerpy/bin/python tools/radio_probe.py --radio hackrf
   ```

   (with the radio's profile id from the table). It takes about two
   minutes and prints dropped samples, retune settle time, the usable
   width, the center spike, the gain steps and steady carriers on 2 m
   and 70 cm. It prints no serial number, so it can be pasted as it is.

3. **Scan with it.** Choose it on the page, check a band with known
   activity (a local repeater's band), turn on *Record held audio*,
   and leave it 15 minutes or more. Then note whether it stopped on the
   signals expected, and how the recordings sound.

A report with the probe's output, the radio's model, and what the
15-minute run heard is enough to set its profile's numbers and mark it
tested.
