# SDRScannerPy

An experimental, open-source SDR discovery scanner for exploring the
radio activity around a station. It only receives; it never transmits.

Rather than starting from a channel list or a regional frequency
database, it surveys the frequency ranges checked, finds activity on
its own, evaluates each signal, investigates the ones worth attention,
and records what it encountered. The operator reviews that record,
keeps or skips what it found, and shapes the next session with it.

**Turn it on, scan, discover, evaluate, and log.**

It runs on the Linux desktop with an SDRplay RSPduo or an RTL-SDR, both
software-defined radios: receivers that hand the computer the raw radio
signal instead of sound. The signal processing (finding signals,
filtering, demodulating, measuring) is done in Python, with NumPy and
SciPy. The RSPduo takes in 8 MHz of spectrum at once and an RTL-SDR
about 1.6 MHz, so each look checks dozens to hundreds of channels.

![SDRScannerPy on its simulator, holding on a 2 m repeater, with the Bands to scan tab open](docs/screenshot.png)

*Stopped on a 2 m amateur repeater, running on the built-in simulator.*

## What it is, and what it is not

SDRScannerPy is a personal engineering project, built around one idea:
the scanner should find activity by observation, not by being told in
advance where to look. Its own observations are its source of local
knowledge, so it can be used in an unfamiliar place, can turn up
activity that no published list includes, and records what was actually
heard rather than what was assigned.

It is not a programmed-channel scanner, a public-safety monitoring
product, a front end for a frequency database, or a general-purpose SDR
receiver, and it does not try to reproduce every feature of those
tools. Each feature earns its place by helping the scanner discover
activity, tell meaningful signals from noise, investigate what it
finds, or learn from what it has heard. The
[design principles](docs/design-principles.md) set this out.

## What it does today

The work follows four stages: **survey, evaluate, investigate,
remember.**

- **Surveys the bands checked.** 49 groups of the US band plan, from AM
  broadcast at 0.53 MHz to the 23 cm ham band at 1300 MHz, sorted into
  Broadcast, HF, VHF and UHF. The plan is a JSON file, so another
  country's or a local plan can replace it. Every channel in a window is
  compared with the noise floor on each look; no channel list is needed.
- **Keeps an activity map of everything it sees.** Each look covers
  about 7 MHz, and all of it goes into a map kept between runs: how often
  each 2.5 kHz slice was busy, how strong it got, and when. Busy spots off
  the band plan's channels, or between groups, become found channels and
  are scanned too.
- **Evaluates each signal before spending time on it.** A noise squelch
  on the discriminator noise, a P25 waveform check, CTCSS tone reading,
  and (experimental) a static check, a non-P25 digital
  check, and speech and music detection. They run as one signal chain,
  shown on the page grouped by the question each answers; each can be switched
  off, and each says what happens when it fires: pass the frequency
  over, add it to the skip list, or hand it to the digital decoder. Each
  keeps its measurements in the record, not only its verdict.
- **Investigates what passes.** Plays narrow FM, AM, wideband FM, and
  upper and lower sideband; reads the CTCSS tone and records it, so Heard
  can list a shared frequency once per tone; and, experimentally,
  hands digital channels to [dsd-neo](https://github.com/arancormonk/dsd-neo)
  to identify the protocol, decode clear voice, and follow trunked
  calls. It decodes only unencrypted signals; it does not attempt
  encrypted or scrambled traffic.
- **Five ways to spend time on a signal:** play it for a set time, hold
  it until skipped, stay until it stops, stay until it stops or a time
  limit, or stay until it has been quiet for a set time (for
  conversations).
- **Remembers what it heard.** Every stop goes into the Heard history:
  time, frequency, group, how long it stayed, level, tone, the signal
  measurements, the reason it moved on, the digital protocol, access
  code (P25 NAC, DMR color code, NXDN RAN) and talkgroups, the kind of voice heard (analog or the digital mode), links
  to recordings, and a note. The skip list holds the operator's
  decisions about where not to spend time, temporary or permanent. Both
  can be exported, imported and cleared.
- **Turns discovery into a scanner program.** Right-click what Heard
  found to add it to the program, with its mode, tone or access code and
  the evidence, or to exclude just that tone, code or talkgroup; add the
  groups worth scanning whole and the frequencies to pass over. Scanning
  the program covers only those. Picks say what to listen to and skips
  what to pass over, and a skip always wins. On a digital channel, calls
  on talkgroups the program does not play are muted, and dsd-neo follows
  only the picked talkgroups on a trunked system. A program is one JSON file
  with a [documented format](docs/program-format.md), to export, edit,
  share and load again.
  [programs/sample-vhf-uhf.sdrprogram.json](programs/sample-vhf-uhf.sdrprogram.json)
  is a starting point for the US: national calling frequencies, MURS,
  marine 16 and 9, the aeronautical emergency frequency, the ISS
  downlink, and the NOAA Weather Radio and FRS/GMRS groups. Load it on
  the Program tab.
- **Tunes by hand.** Type a frequency, or step it with the arrow keys or
  the mouse wheel.
- **Runs as a desktop app**, in its own window with an entry in the
  programs menu. Closing the window turns the radio off. Settings are
  kept between runs; it always starts with the radio off.
- **Works without a radio** on a built-in simulator, for trying it out.

### What it detects and decodes

*Detects* means it recognizes the signal and records it in Heard.
*Plays or decodes* means it turns the signal into audio or decoded
voice. *On the air* says whether that has been seen working on a real
radio, or only on the simulator or in dsd-neo's own documentation.

| Signal | Detects | Plays or decodes | On the air |
|---|---|---|---|
| Any signal above the noise floor in the checked groups, on or off the band plan's channels | Yes: the sweep and the activity map | In the group's mode | Yes |
| Narrow FM voice | Yes: FM quieting (noise squelch), and speech by sound | Plays | Yes |
| AM voice (airband, broadcast, ham AM) | By band plan | Plays | Yes, airband |
| Wideband FM broadcast | By band plan | Plays, mono | Yes |
| Upper and lower sideband voice | By band plan | Plays | Simulator only |
| CW (Morse) | By band plan | Plays as a tone; not decoded to text | Simulator only |
| CTCSS tones (all 50) | Yes | Not applicable: recorded, and a program filters on them | Yes |
| P25 Phase 1 | Yes: its four-level FSK signature, then dsd-neo | Clear voice, and trunked calls followed | Yes |
| P25 Phase 2 | Through dsd-neo | Clear voice | Not yet seen |
| DMR | Yes: dsd-neo (the P25 check also fires on it) | Clear voice | Yes |
| NXDN, dPMR, System Fusion | Through dsd-neo | Clear voice | Identified on the air; voice not yet decoded |
| D-STAR, M17 | Through dsd-neo | Clear voice | Not yet seen |
| Access codes: P25 NAC, DMR color code, NXDN RAN | Yes, from dsd-neo | Not applicable: recorded, and a program filters on them | NAC and color code yes; RAN not yet seen |
| Talkgroups and trunked control channels | Yes, from dsd-neo | Calls followed and filtered per talkgroup | Yes for P25; per-talkgroup filtering simulator only |
| Other digital signals | As "digital buzz", handed to dsd-neo to try | Only if dsd-neo syncs | Yes |
| Static, noise and steady carriers | Yes: the static, noise squelch and steady-carrier checks | Passed over, not played | Yes |
| Speech, music and other sounds | Yes: YAMNet | Not applicable: a verdict on what plays | Yes |

**Not detected or decoded:** DCS codes, DTMF, MDC-1200, encrypted
voice (never attempted), data modes (APRS and packet, FT8 and the other
HF digital modes, pagers, AIS, ADS-B, ACARS), analog video and SSTV
images, FM stereo, RDS and HD Radio. Data modes play as audio where
their group's mode allows; nothing decodes them. Signals outside the
band plan are reached by typing the frequency or adding a program pick.

### How far each part has been tested

Implemented is not the same as shown on the air. As of 2026-12-23:

| Part | Status |
|---|---|
| Sweep, NFM/AM/WFM listening, noise squelch, P25 check, CTCSS | Hardware-tested on the RSPduo, including a 10-hour unattended run |
| Activity map and off-grid found channels | Simulator-tested; not yet run on the air |
| Sideband (LSB/USB) and the HF groups | Simulator only |
| Static check | Hardware-tested; scored by ear on two runs (16 of 19, then 19 of 19, rejected stops judged correctly) |
| Non-P25 digital check | Hardware-tested; experimental |
| Speech detection (YAMNet) | Hardware-tested; scored by ear (23 of 23, then 15 of 15, speech calls confirmed) |
| dsd-neo protocol identification | On air: P25, DMR, NXDN, dPMR and System Fusion syncs seen |
| Clear digital voice decoded | On air: DMR and P25. Of 89 calls recorded overnight (2026-12-22), 61 were judged voice by ear, many copyable; most of the rest were fragments under half a second. Two changes for that (the stop's first seconds now go to dsd-neo, and a call in progress holds the stop) are simulator-tested only |
| Trunked call following | On air: P25 calls followed from a control channel to their voice channels, recorded, and confirmed copyable by ear (2026-12-22); DMR trunked voice not yet decoded |
| D-STAR, System Fusion and NXDN voice | Implemented through dsd-neo; not yet decoded on air |
| Radio recovery after errors | Tested against simulated failures; not yet exercised by a real fault |
| RTL-SDR | Hardware-tested on an RTL-SDR Blog V4 (2026-12-22): its numbers measured with `tools/radio_probe.py`, then 25 minutes scanning 2 m and 70 cm with recording and digital identification. No HF: it tunes 24 MHz and up. Other RTL-SDR models are unmeasured |
| Other radios through SoapySDR (other RTL-SDRs, SDRplay RSPs, Airspy, HackRF, LimeSDR, PlutoSDR, bladeRF) | Built in from specifications; untested on hardware ([docs/radios.md](docs/radios.md)) |
| Radio picker | Simulator-tested; not yet used with a real radio |
| Signal chain panel (each check's switch and action) | Hardware-run on the RSPduo and the RTL-SDR (2026-12-22), every action set in turn |
| Scanner programs (Program tab, load, edit, export, scanning one) | The page's whole workflow tested in a browser on the simulator; programs built from Heard and scanned on both radios (2026-12-22) |
| Access codes in Heard | On air (2026-12-23): every P25 (22) and DMR (49) stop dsd-neo identified got its code, nearly all from dsd-neo's log. NXDN RAN not yet seen |
| Program matching on tones, access codes and talkgroups (format version 2) | Simulator-tested against a stand-in dsd-neo, and the editor checked in a browser; not yet run on the air |
| A pick's known digital mode | On air, both radios (2026-12-22): the stop reaches dsd-neo at once instead of after about 0.55 s of checks; dsd-neo's own sync time is unchanged (median 0.8 to 0.9 s either way). The return from digital to analog on a mixed (System Fusion) channel is simulator-tested only |

Planned: priority channels, replaying the last transmission, an
activity strip, a CHIRP CSV bridge for programs, and testing the radios
built in but not yet tried.

## What it needs

- Linux. Developed on Fedora 45.
- A radio and an antenna. Two are tested: the SDRplay RSPduo and the
  RTL-SDR Blog V4. Other RTL-SDRs, the other SDRplay RSPs, Airspy R2 and
  Mini, HackRF One, LimeSDR, ADALM-Pluto and bladeRF are built in but
  untested; [docs/radios.md](docs/radios.md) says what that means and
  how to help test one. The radio is chosen on the page from those
  plugged in; nothing is opened until one is chosen and Play pressed.
- For the RSPduo: SDRplay's API, the SoapySDR driver for it, and the
  conda environment `sdrplay_rspduo`. All three come from the companion
  repository
  [sdrplay-rspduo-fedora](https://github.com/hatandspecs/sdrplay-rspduo-fedora).
- For an RTL-SDR only: the conda environment in `environment.yaml`,
  which brings its driver, and on Fedora the `rtl-sdr` package for
  permission to open it.
- Google Chrome or Chromium, for the app window. Without either, the
  page opens in the default browser.

## Quick start

1. **Install the radio software.** For an RTL-SDR only, skip to the
   box after this step. For the RSPduo, clone sdrplay-rspduo-fedora and
   follow its README's quick start, steps 1, 2, 3 and 5 (check the USB
   connection, download SDRplay's installer, install the API, connect
   the antennas). Then build the conda environment as its "Optional: the
   conda env" section describes:

   ```bash
   git clone https://github.com/hatandspecs/sdrplay-rspduo-fedora.git ~/git_repos/sdrplay-rspduo-fedora
   ```

   ```bash
   cd ~/git_repos/sdrplay-rspduo-fedora && ./install_sdrplay_fedora.sh
   ```

   It ends with `all checks passed`.

   > **RTL-SDR only.** Install the system package (the permission to
   > open the dongle) and keep the TV-tuner driver off it:
   >
   > ```bash
   > sudo dnf install -y rtl-sdr
   > ```
   >
   > ```bash
   > echo 'blacklist dvb_usb_rtl28xxu' | sudo tee /etc/modprobe.d/blacklist-rtlsdr.conf
   > ```
   >
   > Then, after step 2, create the environment from the repository:
   >
   > ```bash
   > cd ~/git_repos/SDRScannerPy && conda env create -f environment.yaml
   > ```
   >
   > and use `~/.conda/envs/sdrscannerpy/bin/python` wherever the steps
   > below say `~/.conda/envs/sdrplay_rspduo/bin/python`.

2. **Get SDRScannerPy.**

   ```bash
   git clone https://github.com/hatandspecs/SDRScannerPy.git ~/git_repos/SDRScannerPy
   ```

3. **Add it to the programs menu.** This also adds the command
   `sdrscannerpy`, in `~/.local/bin`. Run it again after moving the
   repository.

   ```bash
   cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python sdrscannerpy/install_desktop.py
   ```

4. **Start it**, in one of three ways. Close any other program using
   the radio first: only one can hold it.

   - **From the programs menu:** open SDRScannerPy (under Sound & Video).
   - **From a terminal:**

     ```bash
     sdrscannerpy
     ```

   - **The optional parts.** Speech and music detection and the
     digital decoder each need a download, once. The speech and music
     model:

     ```bash
     cd ~/git_repos/SDRScannerPy && tools/fetch_yamnet.sh
     ```

     The digital decoder, dsd-neo (a 16 MB program, GPL-3.0, checked
     against its published checksum):

     ```bash
     cd ~/git_repos/SDRScannerPy && tools/fetch_dsd_neo.sh
     ```

     Each is picked up at the next start. Settings has the **Signal
     chain**: every check, grouped by the question it answers, with an
     on/off button and a menu for what happens when it fires: *Play and
     classify* (keep playing and note the verdict in Heard), *Pass over*,
     *Temporary skip*, *Add to skip list*, or *Try the decoder*. The checks
     are exclude filters: whatever none drops plays. The ones marked
     *experimental* work and are still being tuned:

     | Check | What it catches |
     |---|---|
     | ***Should it stop here at all?*** | |
     | **Skip list** | Frequencies never stopped on |
     | ***Is it digital?*** | |
     | **Decoder** | Not a check: dsd-neo on or off, where the checks below send a stop set to **Try the decoder**. Off, those play and classify instead |
     | **P25 check**, **Noise squelch** | P25 digital; noise with no FM quieting, which is also how DMR and NXDN look to an FM receiver. Either can hand the stop to dsd-neo: the voice is played, and on a trunked system's control channel the scanner follows each call to its voice channel |
     | **Non-P25 digital** | Steady digital sound that is not P25, passed over or decoded |
     | **Trunked control channel** | A decoded trunked system's control channel. Passed over for 5 minutes by default, since following one can hold the receiver for hours; *Follow its calls* stays and follows each call |
     | ***Is it a real signal, or junk?*** | |
     | **Static**, **Steady carrier** | Steady static the noise squelch let through; a carrier that never changes |
     | ***What does it sound like?*** | |
     | **Speech**, **Music**, **Other sound** | What a sound classifier hears: talk, music, or neither (tones, sirens, data). Music and Other sound set to Pass over keep the scanner on speech |

     Whatever is set, *When a signal is found* still decides how long
     the scanner stays: a digital channel counts as active while a call
     is being decoded, so it moves on as any channel would. *Record held
     audio* saves what it plays, and each decoded digital call, to the
     recordings folder set on the page; the Heard list plays them back.
     A check whose download is missing says so on its row.

5. **Use it.** Check the groups to scan in *Bands to scan*, then press
   **▶ Play**. The scanner stops on the next signal, plays it, and moves
   on according to *When a signal is found*. **Hold** keeps the
   frequency playing now; **Skip** moves on, and passes over that
   frequency for the *Temporary skip* time (1 minute to 2 hours). The **Info** tab
   in the window explains every control.

To try it without a radio, start it on the simulator:

```bash
sdrscannerpy --source sim
```

Started from a terminal, Ctrl-C stops it and closes the radio.

## Documentation

| Document | What it covers |
|---|---|
| [docs/design-principles.md](docs/design-principles.md) | What the project is for, the operating model, and the principles that decide what gets built |
| [docs/radios.md](docs/radios.md) | The radios built in, which are tested, and how to test one and report |
| [docs/user-guide.md](docs/user-guide.md) | Every control on the page, the signal chain, scanner programs, the band groups, editing the band plan, where settings are kept, starting and stopping |
| [docs/program-format.md](docs/program-format.md) | The scanner program file, field by field, with its [JSON Schema](docs/program.schema.json) |
| [docs/how-it-works.md](docs/how-it-works.md) | The sweep, the listening chain, the noise, P25 and tone checks, and the signal processing, with the measurements behind them |
| [docs/development.md](docs/development.md) | Tests, with and without the radio, and the repository layout |

Two articles on the author's site describe the project in prose, with
photographs, screenshots and the numbers from the long runs on the air:

- [SDRScannerPy: A Discovery Scanner for an SDR](https://hatandspecs.github.io/hamradio/articles/sdrscannerpy-discovery-scanner-2026-12/):
  what it does and why, for a general reader.
- [SDRScannerPy: Design, Signal Processing, and How I Tested It](https://hatandspecs.github.io/hamradio/articles/sdrscannerpy-design-2026-12/):
  the signal chain, the checks, trunking, and the test and listening
  results.

Heard, the skip list, the program and recordings are kept in
`~/sdrscannerpy/` (recordings in its `audio_recordings/`), or another
folder chosen on the page; settings and logs in
`~/.local/state/sdrscannerpy/`. Both are outside the repository.

## How it came together

SDRScannerPy is a hobby project, written by one amateur radio operator
in spare time. It is possible because of three things that were out of
reach for most hobbyists not long ago:

- **Open-source software.** The hard parts were already built and shared
  by others: NumPy and SciPy for the signal processing, SoapySDR for
  talking to radios, dsd-neo for digital voice, YAMNet and LiteRT for
  recognizing speech, aiohttp for the page, and Linux underneath it all.
  This project is mostly glue and experiments on top of that work.
- **Off-the-shelf software-defined radios.** Receivers that hand a
  computer the raw radio spectrum are easy to come by, so ideas
  that once needed a lab full of equipment can be tried at a desk.
- **AI coding assistants.** Much of the implementation, the tests and
  the documentation was written with an AI coding assistant (Claude
  Code). The author decides what to build and
  checks the results; the assistant makes each change, test and rewrite
  far quicker.

Together they make a fast loop possible: design a change, run it on the
air, measure what happened, listen to the recordings, and adjust, often
several times in one day. That part is genuinely exciting. Star Trek
showed engineers talking a problem through with the ship's computer:
proposing an idea, running the test, reading the measurements, trying
the next thing. Some of that is now real. One person at a desk can
design, iterate, investigate, test and measure with a computer as a
working partner, in quick rounds, and that is a lot of fun.

None of it needs special access. If you have an idea for a radio tool of
your own, the same pieces are available to you, and this repository is
offered in that spirit: as one example of what they make possible, with
its rough edges and its test results left in view.

## Built on

| Project | Used for |
|---|---|
| [NumPy](https://numpy.org/), [SciPy](https://scipy.org/) | All of the signal processing |
| [SoapySDR](https://github.com/pothosware/SoapySDR) and [SoapySDRPlay3](https://github.com/pothosware/SoapySDRPlay3) | Access to the radio |
| SDRplay API (from SDRplay, installed by the user) | The RSPduo's driver service |
| [rtl-sdr (librtlsdr)](https://osmocom.org/projects/rtl-sdr/wiki) and [SoapyRTLSDR](https://github.com/pothosware/SoapyRTLSDR) | The RTL-SDR's driver |
| [dsd-neo](https://github.com/arancormonk/dsd-neo) | Digital voice decoding and trunk following (experimental) |
| [YAMNet](https://github.com/tensorflow/models/tree/master/research/audioset/yamnet) on [LiteRT](https://ai.google.dev/edge/litert) | Speech and music detection (experimental) |
| [aiohttp](https://docs.aiohttp.org/) | The scanner's web page |
| [pytest](https://pytest.org/) | The tests |

Thanks to everyone who builds and maintains them.

## License

GNU General Public License, version 3 ([LICENSE](LICENSE)).
Contributions by prior arrangement only; see
[CONTRIBUTING.md](CONTRIBUTING.md).
