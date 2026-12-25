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
  A look with several hits stops on the next in the scan direction or,
  with *Strongest first*, on the strongest, then visits the weaker ones.
  A TV channel or other wideband signal is recognized and passed over,
  not stopped on channel by channel.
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
- **Watches priority channels.** Picks marked priority are checked every
  2 seconds while scanning, in *Discovery + priority* or *Program*, and
  take over the current stop at its next pause, or at once.
- **Five ways to spend time on a signal:** play it for a set time, hold
  it until skipped, stay until it stops, stay until it stops or a time
  limit, or stay until it has been quiet for a set time (for
  conversations).
- **Remembers what it heard.** Every stop goes into the Heard history:
  time, frequency, group, how long it stayed, level, tone, the signal
  measurements, the reason it moved on, the digital protocol, access
  code (P25 NAC, DMR color code, NXDN RAN) and talkgroups, the kind of voice heard (analog or the digital mode), links
  to recordings, and a note. Right-click a recording to show it in its
  folder or copy its path. The skip list holds the operator's
  decisions about where not to spend time, temporary or permanent, single
  frequencies or ranges (`488-494`). Both can be exported, imported and
  cleared.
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
| P25 Phase 2 | Through dsd-neo | Clear voice | dsd-neo reported Phase 2 voice on 4 stops (2026-12-23); not yet checked by ear |
| DMR | Yes: dsd-neo (the P25 check also fires on it) | Clear voice | Yes |
| NXDN, dPMR, System Fusion | Through dsd-neo | Clear voice | Identified on the air; voice not yet decoded |
| D-STAR, M17 | Through dsd-neo | Clear voice | Not yet seen |
| Access codes: P25 NAC, DMR color code, NXDN RAN | Yes, from dsd-neo | Not applicable: recorded, and a program filters on them | NAC and color code yes; RAN not yet seen |
| Talkgroups and trunked control channels | Yes, from dsd-neo | Calls followed and filtered per talkgroup | Yes for P25; per-talkgroup filtering simulator only |
| Other digital signals | As "digital buzz", handed to dsd-neo to try | Only if dsd-neo syncs | Yes |
| Static, noise and steady carriers | Yes: the static, noise squelch and steady-carrier checks | Passed over, not played | Yes |
| Wide signals (digital TV, wideband data) | Yes: a megahertz or more filled evenly | Passed over, not stopped on | Yes, UHF T-band TV |
| Speech, music and other sounds | Yes: YAMNet | Not applicable: a verdict on what plays | Yes |

**Not detected or decoded:** DCS codes, DTMF, MDC-1200, encrypted
voice (never attempted), data modes (APRS and packet, FT8 and the other
HF digital modes, pagers, AIS, ADS-B, ACARS), analog video and SSTV
images, FM stereo, RDS and HD Radio. Data modes play as audio where
their group's mode allows; nothing decodes them. Signals outside the
band plan are reached by typing the frequency or adding a program pick.

### How far each part has been tested

Implemented is not the same as shown on the air. As of 2026-12-24:

| Part | Status |
|---|---|
| Sweep, NFM/AM/WFM listening, noise squelch, P25 check, CTCSS | Hardware-tested on the RSPduo, including a 10-hour unattended run |
| Activity map and off-grid found channels | On air: found channels stopped on and listed in Heard as *Found by the activity map* |
| Strongest first | On air (2026-12-23, 3 h 14 min, 1,496 stops): the longest stretch inside one 7 MHz window was 3.5 minutes |
| Wide signal check | On air (2026-12-24): UHF T-band TV channels passed over twice, no stop on a TV carrier |
| Priority channels | On air (2026-12-23, 3 h 14 min): 29 picks in 4 tuner positions; 188 priority stops on 12 picks, 27% of the time; 30 takeovers, each followed by a stop on the pick. A missed call leaves no record, so the miss rate is unmeasured |
| Sideband (LSB/USB) and the HF groups | Simulator only |
| Static check | Hardware-tested; scored by ear on two runs (16 of 19, then 19 of 19, rejected stops judged correctly) |
| Non-P25 digital check | Hardware-tested; experimental |
| Speech detection (YAMNet) | Hardware-tested; scored by ear (23 of 23, then 15 of 15, speech calls confirmed) |
| dsd-neo protocol identification | On air: P25, DMR, NXDN, dPMR and System Fusion syncs seen |
| Clear digital voice decoded | On air: DMR and P25. Of 89 calls recorded overnight (2026-12-22), 61 were judged voice by ear, many copyable; most of the rest were fragments under half a second, which are now deleted (under 0.5 s or silent). On 2026-12-23, 72 stops decoded voice, 70 of them with recorded calls |
| Trunked call following | On air: P25 calls followed from a control channel to their voice channels, recorded, and confirmed copyable by ear (2026-12-22); DMR trunked voice not yet decoded |
| Trunking check (control channels) | On air (2026-12-23): fired 32 times on *Pass over*, then on *Follow its calls* 7 stops followed calls, 4 with voice. Control channels took 18% of the receiver's time, against 52% in the 10-hour run before the check, with different groups and hours, so the two are not a controlled comparison |
| D-STAR, System Fusion and NXDN voice | Implemented through dsd-neo; not yet decoded on air |
| Radio recovery after errors | Tested against simulated failures; not yet exercised by a real fault |
| RTL-SDR | Hardware-tested on an RTL-SDR Blog V4 (2026-12-22): its numbers measured with `tools/radio_probe.py`, then 25 minutes scanning 2 m and 70 cm with recording and digital identification. No HF: it tunes 24 MHz and up. Other RTL-SDR models are unmeasured |
| Other radios through SoapySDR (other RTL-SDRs, SDRplay RSPs, Airspy, HackRF, LimeSDR, PlutoSDR, bladeRF) | Built in from specifications; untested on hardware ([docs/radios.md](docs/radios.md)) |
| Radio picker | Simulator-tested; not yet used with a real radio |
| Signal chain panel (each check's switch and action) | Hardware-run on the RSPduo and the RTL-SDR (2026-12-22), every action set in turn |
| Scanner programs (Program tab, load, edit, export, scanning one) | The page's whole workflow tested in a browser on the simulator; programs built from Heard and scanned on both radios (2026-12-22) |
| Access codes in Heard | On air (2026-12-23): every P25 (22) and DMR (49) stop dsd-neo identified got its code, nearly all from dsd-neo's log. NXDN RAN not yet seen |
| Program matching on tones, access codes and talkgroups (format version 2) | Tones on air (2026-12-23): 24 priority stops passed over as *not in the program* when the pick's tone was absent. Access codes and talkgroups simulator-tested against a stand-in dsd-neo, and the editor checked in a browser; not yet run on the air |
| A pick's known digital mode | On air, both radios (2026-12-22): the stop reaches dsd-neo at once instead of after about 0.55 s of checks; dsd-neo's own sync time is unchanged (median 0.8 to 0.9 s either way). On a DMR repeater marked mixed, the return to analog fired on idle frames after each call; fixed 2026-12-24 by waiting for dsd-neo's syncs to stop, simulator-tested since. The return on a System Fusion repeater is simulator-tested only |
| Holds on stops that give no voice (shorter P25 grace, DMR control channel and false-sync skips, encrypted calls move on) | On air (2026-12-24): two 4 h 20 min runs, old rules then new. Mean time on a stop that gave no voice fell from 7.1 s to 4.5 s, or 6.4 s with the same mix of stop types; visits to DMR control channels fell from 101 to 9 an hour; missed analog voice, checked by ear, was the same low rate under both. The runs were at different hours |
| Log rotation (dsd-neo past 100 MB, server past 10 MB) | Unit-tested. On air, it has only rotated at startup; no log has passed 100 MB during a run yet |
| Other sound no longer ends a stop that has scored speech | On air (2026-12-24): all 156 analog voice stops labeled by ear were copyable |
| Time to first audio in Heard (`admitted_s`, `first_voice_s`) | On air (2026-12-24): recorded on every stop of both runs |

Planned: replaying the last transmission, a CHIRP CSV bridge for
programs, testing the radios built in but not yet tried, and the
capability additions in [PLAN.md](PLAN.md), Phase 8.

## What it needs

- Linux on x86_64 or aarch64 (64-bit ARM, such as a Raspberry Pi 5).
  Developed on Fedora 45.
- A radio and an antenna. Two are tested: the SDRplay RSPduo and the
  RTL-SDR Blog V4. Other RTL-SDRs, the other SDRplay RSPs, Airspy R2 and
  Mini, HackRF One, LimeSDR, ADALM-Pluto and bladeRF are built in but
  untested; [docs/radios.md](docs/radios.md) says what that means and
  how to help test one.
- The radio's own driver, installed on the computer: step 1 below.
- Google Chrome or Chromium, for the app window. Without either, the
  page opens in the default browser.

## Install

Both methods start with the radio's driver and use a terminal. After
the driver, choose one of two ways to get SDRScannerPy itself:

| Method | Needs | Gets you |
|---|---|---|
| **1. Download the AppImage** (recommended) | A browser or one `curl` command, then three commands | One file, a menu entry and the `sdrscannerpy` command |
| **2. From a git clone** | git and conda | The source, the tests and the tools; what a contributor needs |

Method 1 uses an AppImage from the
[Releases page](https://github.com/hatandspecs/SDRScannerPy/releases/latest):
Python, the scanner and the speech and music model in one program. It
does not carry dsd-neo, the digital voice decoder: step 4 downloads it
from [dsd-neo's own release](https://github.com/arancormonk/dsd-neo/releases),
checked against a pinned checksum. It carries no radio drivers. It uses the ones installed on the computer, so every
radio whose driver is installed and that is plugged in shows up in the
page's Radio list.

**Arch Linux and others on SoapySDR 0.9.** The AppImage uses SoapySDR
0.8, as Fedora, Debian and Ubuntu do, and cannot load modules built for
0.9, which Arch ships. On those systems use Method 2; `--check` says so
when it finds 0.9 modules.

### Step 1, both methods: the radio's driver

Install the software that came with the radio, or its Linux driver,
and SoapySDR's module for it. SoapySDR is the common layer the scanner
reaches every radio through; each kind of radio has a small module for
it.

**RTL-SDR.** Two packages from the distribution, then keep the TV-tuner
driver off the dongle:

| Distribution | Command |
|---|---|
| Fedora | `sudo dnf install -y rtl-sdr soapy-rtlsdr` |
| Ubuntu, Linux Mint, Debian, Raspberry Pi OS | `sudo apt install -y rtl-sdr soapysdr-module-rtlsdr` |

```bash
echo 'blacklist dvb_usb_rtl28xxu' | sudo tee /etc/modprobe.d/blacklist-rtlsdr.conf
```

Unplug the dongle and plug it in again. The RTL-SDR Blog V4 needs an
rtl-sdr library new enough to know it: `rtl_test -t` should print
`RTL-SDR Blog V4 Detected`. Fedora 45's, Ubuntu 24.04's and Linux
Mint 22's do.

**SDRplay (RSPduo and the other RSPs).** Two parts, neither packaged by
the distributions: SDRplay's API, from
[sdrplay.com](https://www.sdrplay.com/downloads/), and the SoapySDR
module for it, SoapySDRPlay3, built from source. On Fedora, the
companion repository
[sdrplay-rspduo-fedora](https://github.com/hatandspecs/sdrplay-rspduo-fedora)
does both: its quick start, steps 1 to 4, ends with
`PASS  system SoapySDR finds the RSPduo`. It can be cloned or
downloaded as a ZIP from its page. On other distributions, install the
API with SDRplay's installer, then build
[SoapySDRPlay3](https://github.com/pothosware/SoapySDRPlay3) as its
README describes; it installs under `/usr/local`, where the scanner
looks.

**Other radios.** The distribution's SoapySDR module for the radio
(Debian and Ubuntu: `soapysdr-module-airspy`, `-hackrf`, `-lms7`,
`-bladerf`), plus the radio's own udev rule.
[docs/radios.md](docs/radios.md) lists each radio's module. Fedora
packages only the RTL-SDR's, among the radios here; a module built from
source and installed under `/usr/local` works the same way.

### Method 1: download the AppImage (recommended)

1. **Download** `SDRScannerPy-x86_64.AppImage` from the
   [latest release](https://github.com/hatandspecs/SDRScannerPy/releases/latest)
   (`SDRScannerPy-aarch64.AppImage` on 64-bit ARM), and move it from
   Downloads to a folder named `Applications` in the home folder. Or
   let one command do both, for either kind of computer:

   ```bash
   mkdir -p ~/Applications && curl -fL -o ~/Applications/SDRScannerPy-$(uname -m).AppImage https://github.com/hatandspecs/SDRScannerPy/releases/latest/download/SDRScannerPy-$(uname -m).AppImage
   ```

2. **Make it runnable:**

   ```bash
   chmod +x ~/Applications/SDRScannerPy-$(uname -m).AppImage
   ```

3. **Check the radio drivers.** This lists each driver module found and
   says why any did not load:

   ```bash
   ~/Applications/SDRScannerPy-$(uname -m).AppImage --check
   ```

   It ends with `Radios this scanner can open:` and the kinds of radio
   it found drivers for.

4. **Add it to the programs menu,** with the command `sdrscannerpy` in
   `~/.local/bin`. This also downloads dsd-neo, the digital decoder
   (GPL-3.0, from its own project), checks it against the pinned
   SHA-256 and unpacks it into `~/.local/share/sdrscannerpy/dsd-neo/`:

   ```bash
   ~/Applications/SDRScannerPy-$(uname -m).AppImage --install-desktop
   ```

   It prints `SHA-256 verified`, then `installed dsd-neo v2.14.1`, and
   ends with where dsd-neo came from and where its license is.
   Without network access, the scanner still runs with digital decoding
   off; `--install-dsd-neo` tries the download again on its own.

5. **Start it** from the programs menu (under Sound & Video), or with
   `sdrscannerpy` in a terminal.

To update, download the new release over the old file and run
`--install-desktop` again. To remove it, run it once with
`--uninstall-desktop`, which also removes the downloaded dsd-neo, then
delete the file.

### Method 2: from a git clone

For working on the code: the tests, the tools and the documents come
with it. The radio driver comes from a conda environment here, not
from the system.

1. **The radio's software.** For the RSPduo, clone sdrplay-rspduo-fedora
   and follow its README's quick start, steps 1, 2, 3 and 5. Its
   installer also builds the conda environment `sdrplay_rspduo`, with
   the SDRplay module, which the steps below use:

   ```bash
   git clone https://github.com/hatandspecs/sdrplay-rspduo-fedora.git ~/git_repos/sdrplay-rspduo-fedora
   ```

   ```bash
   cd ~/git_repos/sdrplay-rspduo-fedora && ./install_sdrplay_fedora.sh
   ```

   It ends with `all checks passed`. For an RTL-SDR only, install
   `rtl-sdr` and blacklist the TV-tuner driver as in step 1 above (the
   conda environment brings the SoapySDR module), and after step 2
   below create the environment from this repository:

   ```bash
   cd ~/git_repos/SDRScannerPy && conda env create -f environment.yaml
   ```

   Then use `~/.conda/envs/sdrscannerpy/bin/python` wherever the steps
   below say `~/.conda/envs/sdrplay_rspduo/bin/python`.

2. **Get SDRScannerPy:**

   ```bash
   git clone https://github.com/hatandspecs/SDRScannerPy.git ~/git_repos/SDRScannerPy
   ```

3. **The optional downloads,** once each: the speech and music model,
   and dsd-neo, the digital decoder (a 16 MB program, GPL-3.0, from its
   own project's release). Both are checked against pinned checksums.

   ```bash
   cd ~/git_repos/SDRScannerPy && tools/fetch_yamnet.sh
   ```

   ```bash
   cd ~/git_repos/SDRScannerPy && tools/fetch_dsd_neo.sh
   ```

4. **Add it to the programs menu,** with the command `sdrscannerpy` in
   `~/.local/bin`. Run it again after moving the repository:

   ```bash
   cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python sdrscannerpy/install_desktop.py
   ```

5. **Start it** from the programs menu or with `sdrscannerpy`.

`tools/build_appimage.sh` builds the AppImage from a clone, the same way
the release does.

## Using it

Close any other program using the radio first: only one can hold it.

1. **Choose the radio** in the Radio list at the top of the page. It
   lists the radios plugged in, by model. *No radio driver found* there
   means no driver module loaded: see step 1 of Install, and run the
   AppImage with `--check`.
2. **Choose what to scan.** Check the groups in *Bands to scan*.
3. **Press ▶ Play.** The scanner stops on the next signal, plays it, and
   moves on according to *When a signal is found*. **Hold** keeps the
   frequency playing now; **Skip** moves on, and passes over that
   frequency for the *Temporary skip* time (1 minute to 2 hours).
4. **Close the window** to stop it; that closes the radio. Started from
   a terminal, Ctrl-C does the same.

The **Info** tab in the window explains every control. To try it
without a radio, start it on simulated stations:

```bash
sdrscannerpy --source sim
```

Settings has the **Signal chain**: every check, grouped by the question
it answers, with an on/off button and a menu for what happens when it
fires: *Play and classify* (keep playing and note the verdict in
Heard), *Pass over*, *Temporary skip*, *Add to skip list*, or *Try the
decoder*. The checks are exclude filters: whatever none drops plays.
The ones marked *experimental* work and are still being tuned:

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

Whatever is set, *When a signal is found* still decides how long the
scanner stays: a digital channel counts as active while a call is being
decoded, so it moves on as any channel would. *Record held audio* saves
what it plays, and each decoded digital call, to the recordings folder
set on the page; the Heard list plays them back. A check whose download
is missing says so on its row (from a git clone, until step 3 of Method
2 is done).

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
