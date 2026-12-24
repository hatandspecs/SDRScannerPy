# AGENTS.md — SDRScannerPy

A receive-only band scanner that takes raw IQ from a software-defined
radio through SoapySDR and does the signal processing in NumPy and
`scipy.signal`: a web server (`sdrscannerpy/scanner_server.py`, page at
http://127.0.0.1:8074/) shown in a Chrome app window by
`sdrscannerpy/launcher.py`. Two radios are supported: the SDRplay
RSPduo and the RTL-SDR (measured on a Blog V4), chosen on the page from
the radios plugged in (`--radio` chooses one at start); none is assumed. GPL-3.0; contributions by prior arrangement
(`CONTRIBUTING.md`).

Extracted from `sdrplay-rspduo-fedora/python-scanner/` on 2026-12-20 with
`git filter-repo --subdirectory-filter`, so the history before that date
is the scanner's commits from there. GitHub: `hatandspecs/SDRScannerPy`,
public. The terminal FM radio (`fm_radio.py`) moved back to
`sdrplay-rspduo-fedora/python/` on 2026-12-20 as the direct-control
example; this repository is only the scanner.

## Layout (2026-12-20)

- `sdrscannerpy/`: the program, as plain modules (no package, no
  `__init__.py`). Scripts there find each other because Python puts a
  script's folder on the import path; `HERE` in each module is that folder.
- `tests/`: `conftest.py` inserts `../sdrscannerpy` into `sys.path`; tests
  that start a subprocess use `HERE` = the program folder as `cwd`. Run
  from the repository root: `python -m pytest -q tests`.
- `tools/`: `fetch_yamnet.sh` (writes `sdrscannerpy/models/`),
  `build_appimage.sh` (writes `build/` and `dist/`, both gitignored) and
  `gain_check.py` (inserts the program folder itself).
- `appimage/`: what only the AppImage uses (below, "The AppImage").
- `docs/`: `user-guide.md`, `how-it-works.md`, `development.md`,
  `screenshot.png`. The README is the plain-language overview and quick
  start; detail belongs in `docs/`.
- **Two folders, both outside the repository (`paths.py`, 2026-12-22).**
  The data folder, `~/sdrscannerpy/` by default and chosen on the page
  (`data_dir` command, saved as `data_dir`): `scanner_lockouts.json`,
  `scanner_heard.json` (newest 5,000; older stops appended to
  `scanner_heard_archive.jsonl`, so analyze both after a long run),
  `program.json`, `activity_map.npz`, and `audio_recordings/` (the
  user's requirement: recordings default there). The state folder,
  `~/.local/state/sdrscannerpy/` (`$XDG_STATE_HOME`, `--state-dir`):
  `scanner_settings.json`, `server.log`, `dsd-neo.log`,
  `browser-profile/`. `scanner_runs.jsonl` in the data folder has one line
  per Play (`Scanner._note_run`: version, radio label, settings without
  the radio id or folders): the conditions of a run, for comparing runs.
  The logs rotate at `paths.LOG_LIMIT` (dsd-neo's, in `Digital.begin`,
  since dsd-neo restarts per stop) and 10 MB (`server.log`, at launch).
  A stop that runs for hours, a followed trunked system, can still pass the
  limit until it ends. The first start after the split copied the old
  files from the state folder (`paths.migrate`; originals left), and old
  recordings stayed in the state folder's `recordings/`. Tools read the
  data folder through `paths.data_dir()`. A test that starts a real
  server must pass both `--state-dir` and `--data-dir`, or it writes into
  the user's home.
- **After moving the repository, rerun `sdrscannerpy/install_desktop.py`**:
  `~/.local/bin/sdrscannerpy` holds the absolute path to `launcher.py`.

## The AppImage (2026-12-23)

The recommended install: `SDRScannerPy-<arch>.AppImage` from GitHub
Releases, built by `.github/workflows/appimage.yml` on a `v*` tag
(`tools/build_appimage.sh`, the same locally). Install is in a terminal
by design: the radio's driver needs one anyway, so a click-only route was
dropped on 2026-12-23.

- **It ships no radio drivers.** `appimage/environment.yaml` has
  SoapySDR's core only; the build fails if the env brings a module.
  `AppRun` sets `SOAPY_SDR_PLUGIN_PATH` to every system
  `SoapySDR/modules0.8` folder (Fedora `lib64`, Debian/Ubuntu
  `lib/<arch>-linux-gnu`, `/usr/local` for source builds such as
  SoapySDRPlay3). Verified: the conda-forge SoapySDR appends that path
  to `$CONDA_PREFIX/lib/SoapySDR/modules0.8`, colon-separated, and loads
  a system-built module into its process.
- **Fedora packages only `soapy-rtlsdr`** among the radios with
  profiles (plus airspyhf and uhd). Debian/Ubuntu/Mint have rtlsdr,
  airspy, hackrf, lms7 and bladerf modules, no plutosdr. **Arch ships
  SoapySDR 0.9**: its `modules0.9` cannot load into 0.8, so Arch users
  use a git clone; `drivers.report` says so when it finds them.
- **Fedora 45's, Ubuntu 24.04's and Mint 22's librtlsdr 2.0.1 know the
  Blog V4** (`RTL-SDR Blog V4 Detected` is in the library).
- **dsd-neo is installed from its own project's release** (since v0.2.1);
  neither the AppImage nor the release carries it. `--install-desktop`
  (or `--install-dsd-neo`) downloads the pinned AppImage from dsd-neo's own
  release into `~/.local/share/sdrscannerpy/dsd-neo/` and unpacks it there
  (`dsd_neo.install`, with the wrapper `dsd_neo.WRAPPER`): an AppImage cannot
  mount inside another without FUSE. `dsd_neo.binary()` picks
  `$SDRSCANNERPY_DSD_NEO`, then a clone's `bin/dsd-neo`, then the install.
  The build also drops readline (used only by Python's
  interactive prompt) and ships every conda package's license files in
  `usr/share/licenses/conda/` (`tools/collect_conda_licenses.py`, which
  fails the build on a package with no notices). dsd-neo expects libusb,
  libexpat and libxcb from the system, as on any desktop; a bare container
  lacks them and fails `--self-test` there. The self-test installs dsd-neo
  into a temporary folder, so it needs network access.
- **Nothing in the AppImage may depend on its build path.** conda's
  OpenSSL has `/home/runner/.../usr/ssl/cert.pem` compiled in, which
  exists only on the build machine, so v0.2.1's dsd-neo download failed
  on every user's computer (`CERTIFICATE_VERIFY_FAILED`) while CI's
  self-test, run beside the build folder, passed. `AppRun` sets
  `SSL_CERT_FILE` (the system bundle, else `usr/ssl/cert.pem`), and the
  workflow deletes `build/appimage` before the self-test so the next such
  leak fails CI.
- **libstdc++:** `AppRun` preloads the system's when it is newer than the
  bundled one, for system modules built with a newer GCC; the dsd-neo
  wrapper drops the preload again.
- **The launcher's working folder is the state folder,** not
  `sdrscannerpy/`, which is read-only in the AppImage and was dsd-neo's
  working folder.
- **One launcher per user** (`launcher.hold_lock`, `launcher.lock` in the
  state folder). A second start, or a start against a scanner with a
  page open (`POST /raise`), brings the window forward and exits. GNOME
  on Wayland may only flag the window, hence the `notify-send`.
- **`--install-desktop` from the AppImage** writes a command that runs
  `$APPIMAGE`, the file's path, never the mount point; rerun it after
  moving the file.
- **The full suite runs in CI** (`.github/workflows/tests.yml`, every
  push). It starts many simulated scanners and needs several GB; on a
  small workstation, run the test files a change touches, one or two at
  a time, and never beside the running app. Tests must never reach the
  real desktop: `test_launcher.py` stubs the browser and `notify-send`.
- **Version pins.** dsd-neo's version and both architectures' SHA-256
  live in `sdrscannerpy/dsd_neo.py`, one per line in the exact format
  `tools/fetch_dsd_neo.sh` parses with sed (`test_dsd_neo.py` checks it).
  YAMNet's two digests are pinned in `tools/fetch_yamnet.sh`.

## Project identity

An SDR **discovery** scanner: turn it on, survey, discover, evaluate,
investigate, and log. Its own observations are its source of local
knowledge; a regional frequency database is never a requirement. It is a
personal engineering project, not a product. `docs/design-principles.md`
is the full statement; the points that decide day-to-day work:

- **The test for a feature:** does it improve the scanner's ability to
  discover activity, tell meaningful signals from irrelevant ones,
  investigate what it finds, or learn from what it has heard? Not
  "another scanner has it".
- **Evidence apart from decisions.** Keep the observation, the
  measurements, the classifier result, its confidence, the policy
  decision and the action as separate fields, so a classifier or rule can
  improve without losing the evidence. Heard records what happened; the
  skip list records operator decisions; a scanner program (planned)
  records intended configuration. Do not conflate them.
- **Experimental honesty.** Say which level a feature has reached:
  implemented, simulator, synthetic signals, recorded signals, hardware,
  on air, measured. dsd-neo supporting a protocol does not mean the
  scanner's detection, hand-over and decoding have been shown for it.
  The README's status table is the public record; update it when a level
  changes.
- **No direct comparisons in the docs.** Do not name, rank against, or
  tabulate features against other scanners or SDR programs. A generic
  reference that explains something ("a programmed scanner starts from a
  channel list") is fine. Components actually used (dsd-neo, SoapySDR,
  YAMNet) are named as dependencies.
- **Clear signals only.** Decode unencrypted traffic; never attempt
  encryption or scrambling, including "basic privacy" schemes.

## Start here

**This repository began fresh on 2026-12-23** with one commit and no
history. The earlier history is in a private archive repository. Never
merge, cherry-pick or add it as a remote here; copy files across if
something is needed.

| Read | For |
|---|---|
| `README.md` | What it is and is not, features, how far each is tested, screenshot, Install (the radio's driver, then the AppImage or a git clone) and Using it |
| `docs/design-principles.md` | The project identity: operating model, Heard/skip/program separation, evidence over verdicts, receiver time, radio independence, the decision criteria |
| `docs/user-guide.md`, `docs/how-it-works.md`, `docs/development.md` | The page and settings; the DSP and its measurements; tests and layout |
| `PLAN.md` | The roadmap and to-dos. Tracked, and kept fit for a public repository (see below) |
| `sdrscannerpy/bands.json` | The band plan: groups, categories, antennas, default skips |
| Heard entries | Every field the analysis needs: `voice_type`, `digital.voice_protocol`, `stayed` (the stop) beside `seconds` (open time), `recording_path`, `calls[].path` (dsd-neo's per-call WAVs). `seconds` alone misled one analysis: it is open time, not the stop |
| `sdrscannerpy/activity.py`, `tools/activity_report.py` | The activity map (2026-12-22): every look's whole window in 2.5 kHz cells, sweep looks and, since 2026-12-23, the hold's watch twice a second (`Scanner._watch`, the held channel left out so it does not read busier than it is), kept in `activity_map.npz` beside Heard; off-grid hot spots become found channels (`Scanner._update_found`, band id `found`). Hot spots are read every 30 s of wall time, so tests set `scanner.FOUND_EVERY_S` to 0 |
| `sdrscannerpy/program.py`, `docs/program-format.md`, `docs/program.schema.json` | Scanner programs (2026-12-22): format `sdrscannerpy-program` v1, one working copy `program.json` beside Heard, the Program tab, right-click on Heard and Skip list rows. `Scanner._build_chan()` is the one place the scan plan is built (program picks and groups while `program_run`, else checked groups plus found channels); route any new plan source through it. Change the spec, the schema and `validate()` together; `test_program.py` reads the schema |
| `sdrscannerpy/audiofeat.py` | The experimental static and non-P25 digital checks: spectral flatness and level spread over 2 s, no model. Thresholds fitted to 18 ear-checked recordings; the simulator's NXDN does not resemble real NXDN audio, so its scanner tests force the verdict |
| `tools/check_recordings.py` | Heard against the recordings, before trusting a run's files: missing, unnamed, unlinked calls, and the pre-2026-12-22 state folder's leftovers. `--also` takes exported Heard files, since Clear drops entries but not their recordings |
| `tools/check_ids.py` | The one measured miss rate: a scheduled transmitter (a repeater ID) as ground truth. First use 2026-12-24: 9 of 22 IDs caught whole, every miss during a hold with no voice. Fits the phase from every in-phase stop; a hand fit with a cruder phase named different holds, so use the tool |
| Heard timing fields | `sweep_s`, `admitted_s` (analog), `first_voice_s` (digital), `digital.p25_header` / `p25_late` (2026-12-24): time to first audio in parts, PLAN 8.3's figure. Each gap line now ends with the slowest timed parts of the worst pause and what was unaccounted (`Scanner._timed`) |
| `tools/review_recordings.py` | Listening review of a run's recordings: a local page to play each one and note what it is (`docs/development.md`, "Reviewing recordings by ear"). Use it before trusting a classifier or a static rule |
| `sdrplay-rspduo-fedora` (sibling repository) | Installing the SDRplay API, the SoapySDRPlay3 driver module and the conda env `sdrplay_rspduo`, which every command here runs in |

## What stays out of this repository

The repository is public. Field-survey write-ups,
raw survey data, and unsanitized findings go to the author's private lab
notebook, `hamradio-source/lab-notebook/sdrscannerpy/` (a sibling private
repository, excluded from its website), not here. That covers:

- identities of non-amateur systems heard (trunked system, site, NAC and
  color code numbers, talkgroups) and lists of local non-amateur channels;
- other clubs' link or backhaul frequencies and tones, and anything else a
  club does not publish itself;
- other operators' callsigns from logs or net notes;
- paths and files that exist only on the workstation.

`PLAN.md` and `docs/` describe such findings in general terms ("a trunked
DMR system on four UHF channels") and keep the numbers that matter to the
code: levels, scores, timings. `notes/` is gitignored for scratch notes.

## Depends on the radio setup in sdrplay-rspduo-fedora

- **The programs run from that repository's conda env**,
  `~/.conda/envs/sdrplay_rspduo/bin/python`, because its install script
  builds the SoapySDRPlay3 driver module into that env. This
  repository's `environment.yaml` names the Python packages; that env has
  all of them. A separate env becomes worthwhile with the device phase
  (`PLAN.md`).
- **Memory pressure can crash the SDRplay API service mid-run.** On
  2026-12-21 a container build started during a scan on the 7.8 GB
  workstation (already deep in swap); libusb's isochronous transfers failed
  with ENOMEM and the service aborted. systemd restarts it in about 3 s;
  the scanner then reopens the device after three radio errors in a row
  (`SoapyRadio.reopen`, added the same day, not yet proven on the radio).
  Do not run heavy jobs during a radio run; check `journalctl -u sdrplay`
  for a core dump when the scan goes quiet or "radio: reopening" appears
  in the server output.
- **The driver facts the code relies on** (details in that repository's
  AGENTS.md):
  - **Python must name the RSPduo mode to open it.**
    `SoapySDR.Device("driver=sdrplay")` raises "no match" from conda
    Python, though enumeration from Python returns all four modes and
    `SoapySDRUtil --probe` opens the radio from C++.
    `"driver=sdrplay,mode=ST"` (single tuner) opens it
    (`diagnose_soapy_python.sh`, run 2026-12-19, section 6). Not timing;
    10 retries over 10 s had all failed. Every program and the installer's
    capture check now default to `mode=ST`. Dual-tuner work would need
    `mode=DT` and is untried.
  - **Conda SoapySDR finds its driver through `$CONDA_PREFIX`**, not its
    own prefix, and ignores `SOAPY_SDR_ROOT`. `~/.conda/envs/sdrplay_rspduo/bin/python`
    run by path from `(base)` loads no sdrplay module and gives the same
    "no match" error, even with `mode=ST`. `soapy_env.py` sets
    `CONDA_PREFIX` to `sys.prefix`; both programs import it before
    SoapySDR. `conda run` and `conda activate` need no help.
  - **The sdrplay driver logs the serial at INFO** on every open and tuner
    swap (`SerNo: ...`). `soapy_env.py` sets the SoapySDR log level to
    WARNING. Any new program must import it, or terminal captures pasted
    into an article will carry the serial.
  - **With AGC on, a desktop SDR program's `IFGR` slider shows the stored
    value, not the AGC's.** Seen 2026-12-19: switching to fixed `IFGR` 30 moved levels
    10 dB on tuner 1 and 2 dB on tuner 2, both showing 20 under AGC.
  - **SoapySDRPlay3 lists the RSPduo once per mode**: `- Single Tuner`,
    `- Dual Tuner`, `- Master`, `- Master (RSPduo sample rate=8Mhz)`
    (modes ST, DT, MA, MA8). `- Slave` appears only while another program
    holds Master; the 2026-12-19 run listed four. Single tuner can switch antenna ports while streaming; dual
    tuner has no Hi-Z. Gains are `IFGR` (20 to 59) and `RFGR` (0 to 9),
    both reductions.

## Where it stands

- **Nothing slow may run in the radio loop** (2026-12-22). A 10-hour run
  printed about 200 "audio gap ... queue drop(s)" lines with pauses up to
  998 ms, all at digital stops: `trunk.Digital.begin()` waited up to 1 s
  for the previous dsd-neo to exit. `end()` now stops it in a background
  thread and `begin()` only joins it; calls dsd-neo publishes while closing
  arrive through `Digital.late` and `Scanner._late_calls`. "0 driver
  overflows, N queue drops" in the terminal always means the scanner's own
  loop stalled, not the radio or USB.
- **The noise squelch cannot tell digital from noise** (2026-12-22): with
  decoding on, a stop it rejects at `DIGITAL_PROBE_DB` (20 dB) or more
  goes to dsd-neo for the 3 s grace first (`found_by` "strong signal past
  the noise squelch"); overnight that path carried 63 of 89 recorded calls.
- **One radio per process, set by `scanner.use_profile()`** (2026-12-22).
  It rebinds the module constants (`SWEEP_FS`, `USABLE_HZ`, `DC_MASK_HZ`,
  `SETTLE_S`, `NFFT`, `LOCK_READ`, `FREQ_RANGE_MHZ`, the clock skips) and
  each group's antenna from `devices.py`; the RSPduo profile repeats the
  old values. `from scanner import USABLE_HZ` in a test copies the
  RSPduo's number at import, so a test that switches profiles reads
  `scanner.USABLE_HZ` and restores the RSPduo after (the `rtl` fixture
  in `tests/test_devices.py`). The RTL-SDR runs at 2.0 MS/s so the
  Channelizer divides by 8 and `resample.py` stays unwired; 2.4 MS/s
  needs it. The sweep FFT scales to keep 977 Hz bins.
- **Radios are profiles, never drivers** (2026-12-22): every radio goes
  through SoapySDR; the author wants that abstraction kept rather than
  vendor libraries. A new radio is a `devices.py` profile plus its
  conda-forge `soapysdr-module-*`. Only `rspduo` and `rtlsdr` (Blog V4)
  are tested (`devices.TESTED`); the rest are labeled untested on the
  page and refined on open from the rate and range the radio reports.
  Rates must be whole multiples of 1 MS/s (channels and broadcast FM by
  whole-number decimation). The page's radio picker opens nothing until
  a radio is chosen and Play pressed; the choice is stored by a hash of
  the serial, never the serial.
- **RTL-SDR on this machine**: Fedora's `rtl-sdr` package gives the udev
  rule; `dvb_usb_rtl28xxu` is blacklisted (librtlsdr also detaches it on
  open). The driver module is in `environment.yaml`; the `sdrscannerpy`
  env made from it has the RTL-SDR module only, a clean test of a
  machine with no SDRplay software. `tools/radio_probe.py` re-measures a
  dongle. Test runs used `--state-dir ~/sdrscannerpy-rtlsdr-test` to
  keep the RSPduo's Heard clean (now `--data-dir` does that; `--state-dir`
  alone no longer moves Heard).
- **Short decoded calls are measured in `dsd-neo.log`, not the journal**
  (2026-12-22). The journal only has published calls, so it cannot show a
  call cut at release or joined after its header. Count P25 HDU/LDU/TDU
  runs per dsd-neo session (the author's notebook keeps a script for it).
  Overnight: 44 of 77 joined midway, 17 cut at release, and calls heard
  from the header still had a median of 1.26 s of voice. Pre-roll
  (`DIGITAL_PREROLL_S`, `PcmServer` pending audio) and the
  call-in-progress hold followed; not yet run on the air.
- **History in brief (2026-12-19 and 20):** `fm_radio.py 93.7` (now in
  sdrplay-rspduo-fedora) played
  music from the radio on 2026-12-19; the scanner grew from there to
  per-mode groups (NFM, AM, WFM, LSB, USB), seek and scan, typed tuning,
  skip list and Heard with notes, noise squelch and P25 skipping, HF ham
  groups with AM overlays, a JSON band plan, category trees, persisted
  settings and five hold modes. 53 simulator tests pass (2026-12-20).
- **The scanner never changes the sample rate after startup** (since
  2026-12-19). The first live run died with `sdrplay_api_Update ...
  ServiceNotResponding` then `readStream returned -1`, after switching
  8 MS/s to 250 kS/s and back on each stop. Stops now channelize the
  8 MS/s stream in software (`demod.Channelizer`); only tuner positions
  retune, and `SoapyRadio.tune` skips a repeat frequency. Do not
  reintroduce per-stop rate or bandwidth changes. A read error restarts
  the stream, and the scanner thread reports and retries instead of
  dying.
- **Tier 2 live tests (`test_live.py`, `RSPDUO_LIVE=1`): 7 of 7 passed
  on 2026-12-20**, with the user's permission given in that message.
  Measured: 8 MS/s sustained, peak I/Q 0.17 to 0.27; 144.000 MHz harmonic
  16 to 24 dB; 46 to 48 ms median per tuner position with a 1.6 s first
  position; sweeps 0.78 to 0.89 s; tuner settle at most 6 ms (AGC off);
  168.000 MHz locked at 18 to 21 dB; 93.7 MHz played; server 56 to 57% of
  one core, 139 to 157 MB; no overflows. Running them touches the radio:
  hand the user the command unless they say otherwise in that message.
  The app test gives the server a temporary `--state-dir` (2026-12-20),
  so the user's settings and Heard are untouched; no backup needed.
- **Driver overflow marks are counted, not printed.** The sdrplay
  driver writes a bare `O` per buffer overflow at the SSI log level,
  which `setLogLevel` does not filter; the user saw a line of 35 after
  startup. `soapy_env.py` registers a log handler that counts them. The
  scanner splits the count into sweeping (harmless) and listening (an
  audio gap, also printed), and shows both on the page. The first live
  report (2026-12-20) had listening overflows in bursts on UHF channels
  (a 70 cm repeater and two UHF land mobile channels) after a long run, not at stream
  start, so the startup-stall theory does not explain them. The listen
  block costs ~22 ms of its 50 ms budget offline, so steady overload is
  not it either. The printed line now splits driver overflows (host or
  USB fell behind) from queue drops (the scanner loop stalled 0.5 s) and
  gives the longest pause between reads; read that before changing
  anything.
- **`SoapyRadio` reads on its own thread** (since 2026-12-19). The
  driver's buffer is fixed at 8 x 65536 samples, 65 ms at 8 MS/s, with no
  stream argument to enlarge it (`build/SoapySDRPlay3-system/
  SoapySDRPlay.hpp`). Reading only when the DSP was ready dropped samples
  at almost every stop, plus every few seconds on some channels (the
  user's run, after the rate fix). The binding releases the GIL in
  `readStream`. A retune clears the queue and discards blocks read before
  it; the queue is capped at 0.5 s. The scanner sorts drops into
  listening and sweeping, and ignores drops after more than 1 s without
  a read (radio off, or Hold with nothing playing). A fake device in
  `test_scanner.py` checks it without the radio. Runs on the radio in the
  live tests (2026-12-20), with no overflows there.
- **Ctrl-C closes the pages' sockets in `on_shutdown`**; without that,
  aiohttp printed a page of CancelledError/InvalidStateError tracebacks.
- **Every way of stopping closes the radio** (2026-12-20, Phase 0).
  aiohttp handles SIGINT and SIGTERM; SIGHUP (the terminal closed) is
  added in `scanner_server.hangup`, which points fds 1 and 2 at
  /dev/null first: a print to the dead terminal raises EIO, and in the
  radio thread's error path that ended the thread before
  `radio.close()`. The retry wait is `stop.wait`, not `time.sleep`, so
  shutdown never waits out a 10 s backoff. `Scanner.run` prints
  `radio: closed`. `test_server.py` checks all three signals on the
  simulator as a separate process.
- **The radio turns off when the last page closes**, after `--idle-off`
  (10 s; 0 never). The server stays up. Its state lives in
  `app["idle"]`, a dict made before start, because an aiohttp app's own
  items freeze at startup. The Phase 2 launcher will stop the whole
  server when its window closes; this covers plain browser tabs.
- **Desktop app (Phase 2, 2026-12-20): `launcher.py` +
  `install_desktop.py`.** The window is Chrome or Chromium `--app` with
  its own `--user-data-dir` (`~/.local/state/sdrscannerpy/
  browser-profile`): a separate profile is a separate browser process,
  which is the only reason the launcher can wait for the window to
  close. With a shared profile the command hands the page to the running
  browser and returns at once. The launcher's signal handler only raises
  `SystemExit`; stopping children inside it deadlocks, because it can
  interrupt `browser.wait()` and `Popen` allows one waiter. Tests use a
  stand-in browser via `SDRSCANNERPY_BROWSER`, so no window opens; the
  installer honors `XDG_DATA_HOME` and `SDRSCANNERPY_BIN_DIR` for them.
- **File dialogs open in the data folder because the launcher writes the
  profile's `Default/Preferences`** (`selectfile.last_directory`,
  `savefile.default_directory`, `download.default_directory` with
  `prompt_for_download`) before each launch. A page cannot choose where
  a file dialog opens, and the browser reads preferences only at start
  and writes its own copy on exit, so it is skipped while `SingletonLock`
  exists, and a data folder changed on the page reaches the dialogs at
  the next launch.
  Unverified on the desktop: whether GNOME on Wayland matches the
  window to the menu entry's icon (`--class` and `StartupWMClass` are
  X11 conventions; Chrome on Wayland may show its own icon in the dock).
- **The VS Code crashes were out-of-memory kills**, not leftovers: a
  stopped server leaves no process and returns its 140 to 160 MB. The
  kernel log of 2026-12-20 shows two kills of 3 to 3.7 GB Python
  processes started from VS Code's terminal; systemd then stops VS
  Code's whole scope. On this 7.8 GB machine, `systemd-run --user
  --scope -p MemoryMax=...` (docs/user-guide.md, "Stopping, and memory") confines a
  kill to the job. `journalctl -k | grep -i "out of memory"` finds them.
- **Squelch is per group by choice.** The master squelch applies to
  every group unless its "Override master squelch" box on the Bands tab
  is checked. Overrides persist in `scanner_settings.json`
  (gitignored, in memory for `--source sim`).
- **Hold-mode changes apply at once**, including to a channel tuned by
  hand or found with ◀ ▶; only the Hold button keeps a channel
  regardless. The picker is a segmented button group, and volume,
  master squelch and hang sit in the left panel's Settings.
- **CB and CB sideband (added 2026-12-19).** CB is 40 AM channels as
  an explicit list (the gaps are the old radio-control frequencies).
  `cb_ssb` owns channels 36 to 40 in LSB, the US convention; unchecked,
  they are not scanned at all (the user wants no AM there). LSB/USB in `demod.py` use a complex band-pass (passes -3000 to
  -300 Hz for LSB, at least 61 dB rejection of the other side) and a slow
  AGC. Detection measures the sideband itself (`DET_CENTER_HZ`), since
  there is no carrier.
- **Every frequency has one owner (`bands.owner_map`, 2026-12-19).** The
  user's rule: unchecking a group inside another must silence it, not
  hand it back to the outer group. Gridded inner groups and NOAA
  (`OWNS_RANGE`) take their whole range from the outer group; MURS,
  FRS/GMRS and CB sideband take only their channels. Before this,
  "narrowest wins" kept 37 Railroad/VHF high pairs 2.5 to 5 kHz apart
  (15 vs 12.5 kHz grids) and one at MURS 151.82. A new group needs no
  flag unless it is a channel list that should own its whole range.
- **Spill needs unchecked channels measured.** `_sweep_step` measures
  every owner channel in the window (`KNOWN_F`) but stops only on
  checked ones, and a hit counts only if nothing within `SPILL_HZ` (30
  kHz) is `SPILL_DB` (20 dB) stronger. `PEAK_HZ` (10 kHz) alone never
  compared 12.5 kHz neighbors, so a strong station could also stop the
  scan on the channel beside it. The leak test fails if either piece is
  removed (checked by disabling the measurement).
- **Noise squelch and P25 detection (`quality.py`, 2026-12-19).** Built
  from a radio survey of 111 scanner stops plus 3 s on each of the
  user's 32 hand skips; the thresholds and the recordings' numbers are
  in `docs/how-it-works.md`. Two lessons: the noise test must use
  the absolute 5-10 kHz discriminator level (58 dB re 1 Hz rms; pure
  noise is 67.6), because its ratio to the voice band calls every pause
  in a conversation noise; and P25 control channels look like clean FM
  on noise alone (quiet discriminator, steady envelope), so they need
  their own test (flat band to 2.4 kHz, four levels). NFM only, never on
  a typed frequency; a found channel's audio is held for the first half
  second. Toggles, with "Use skip list", persist in
  `scanner_settings.json`, all on by default.
- **Device profiles (`devices.py`, `resample.py`, 2026-12-20), not yet
  wired in.** `RSPDUO` equals the scanner's constants; `RTLSDR` (2.4 MS/s,
  28.8 MHz clock) is unverified until the borrowed unit arrives.
  `list_radios` strips the serial from every field, not only `serial`,
  since the sdrplay driver puts it in `label` too (checked on the
  radio, 2026-12-20). `Resampler` keeps an input tail and
  starts each block on a multiple of `down`, so block-wise output equals
  whole-stream output; its passband edge is `cutoff * min(fs_in, fs_out)`.
- **Tone squelch (`tones.py`, branch `phase4-tones`, 2026-12-20).**
  CTCSS by Goertzel on the NFM discriminator, decimated to 1 kHz, one
  second window, 15 dB over the 60-260 Hz median. Read every fourth block
  (`tone()` costs ~4 ms). Admission is now two gates, `q_ok` (noise/P25)
  and `tone_ok`, joined in `_maybe_admit`; `rejected` in Heard means
  "never admitted", for any reason. The simulator takes a mode like
  `"NFM/T100.0"`. Not yet tried on the radio; DCS not done.
- **A powered-off Scanner never advances `clock`**, so `lock_events` on
  one loops forever. In a test that only needs commands applied, call
  `s.step()` once.
- **Headless Chrome hangs, not errors, on a page script that never
  settles.** A state handler that forced a band-table redraw hung
  `--virtual-time-budget` and `--timeout` alike, with a blank page and
  nothing in the console. To find such a fault, bisect on a scratch copy
  of `scanner.html`, served with `--source sim`; serving the HTML
  statically renders fine and hides it.
- **Heard is server-side (`scanner_heard.json`, 2026-12-19)**, up to
  5,000 entries with notes, sent whole in `hello`; each stop has an `id`,
  a UTC time and `rejected` (released by a quality check before it was
  heard). Imports merge and skip bad entries rather than raising: a
  command that raises in the radio thread sends the scanner into its
  error-recovery path.
- **Do not replace a page function by slicing to the next function's
  name.** Replacing `drawLockouts` up to `logRow` silently deleted
  `status()` and the experimental UI between them; the page loaded with
  "status is not a function". Replace exact text, then compare the
  page's function names with a copy from before the edit.
- **Scan speed is mostly the retune.** `setFrequency` blocks a median
  17 ms inside the driver. Reads are 16384 samples (a retune discards
  the read in flight), the next position is tuned before the current
  one is analyzed, and `SETTLE_S` is 10 ms against a measured settle of
  at most 5 ms (`test_settle_after_retune`, 2026-12-19). Sweep 1.34 s
  to 0.8 s. Re-measure before lowering `SETTLE_S` further.
- **The AGC moves the gain after most retunes** (2026-12-20): 3 to 9 dB,
  starting 11 to 39 ms after `setFrequency`, in 152 of 200 retunes with
  AGC on and 0 of 200 with it off. `test_settle_after_retune` turns AGC
  off to measure the tuner alone (settle at most 6 ms). A sweep reads at
  10 to 18 ms, so a few reads straddle a step. Measured the same day
  (100 retunes per case, read at 10 ms and again at 60 ms on the same
  retune): on the FM broadcast window the SNR differs by a median 0.03
  dB, 5-95% within 1.5 dB, and 700 of 700 detections agree, AGC on or
  off. So the sweep does not wait for the AGC. The lagging gain shows as
  a higher peak at 10 ms (0.49 of full scale against 0.15 at 60 ms), well
  short of clipping. On VHF high the two reads disagree both ways and as
  much with AGC off: that is bursty traffic, not gain. With AGC off the
  peak was 0.06 and VHF high gave 23 detections against 91 with it on;
  the runs were minutes apart, so unconfirmed, but do not switch to
  fixed gain without checking it costs no weak signals.
- **`test_app_end_to_end` tunes 168.000 MHz**, not 144.000: 144.000 is in
  the 2 m CW group (USB), which listens above the dial, so a bare
  carrier on the dial reads near zero there. Correct behavior, stale
  test.
- **The band plan is `bands.json`** (2026-12-20), or the
  file `SCANNER_BANDS` names; `bands.py` only loads, checks and answers
  ownership. Edit groups there, not in Python. Field reference: docs/user-guide.md,
  "Band plan file". Categories are `broadcast` (by the groups'
  `category` field: AM and FM broadcast), then `hf`/`vhf`/`uhf` by
  `below_mhz`.
- **Settings persist** (2026-12-20) in `scanner_settings.json`, written
  on every change listed in `Scanner.SAVED`, atomically. Checked groups,
  hold mode and s, hang, squelch, toggles, and the page's own
  prefs (volume, tuning step, show checked out) via the `page` command.
  An explicit `enabled=` to `Scanner` wins over the file, which the
  tests rely on. First-run hold mode is "timed" (Play s seconds). Power, Hold and direction are deliberately not
  saved: every start is radio off (the user's rule, 2026-12-20).
- **HF groups (2026-12-20)** are per band, phone and CW-and-data, all on
  the `hf` antenna (tuner 1, where the EFHW goes). None is checked by
  default, and none has been heard on the radio yet.
- **The amateur AM windows are overlays**, the one break in "every
  frequency has one owner": phone scans its whole band in sideband and
  the AM group rescans its window in AM. `KNOWN_F` therefore has one
  entry per frequency *and mode*; the peak and spill rules compare only
  channels measured the same way; `am_carrier` (a 122 Hz look at the
  raw block, carrier plus mirrored sidebands) decides AM against
  sideband. Proven on the simulator only.
- **Enter in the VFO used to press the focused button too.** After a
  click on a scan button, typing 146.850 and Enter tuned there and then
  started a scan, which stopped in VHF high: it looked like a wrong group
  lookup. Buttons now blur on click and the VFO claims Enter and Escape.
  Space (Hold) relies on the same blur.
- **A seek looks into the DC-mask blind spot.** Channels within 150 kHz
  of a position's center are measured only from the other parity, a
  sweep later, so a seek used to pass over them; it now checks those
  ahead of it from the shifted center before moving on.
- **A sideband stop is only good to about 1 kHz.** The sweep's 977 Hz
  bins cannot place a carrierless signal closer, which is enough to make
  voice sound off-pitch. A fine search after the lock (for the
  suppressed-carrier edge, on the 250 kS/s channel) is the fix, best
  designed from real 40 m and 80 m recordings rather than the
  simulator's single-tone sideband, which gives every candidate dial
  within 2 kHz the same score.
- **The planner's filter clamp once looped forever**: clamping a center
  inside its filter edge, then stepping on, clamped it back each time,
  and the window list grew until the machine ran out of memory and
  took VS Code with it. The clamped window is the last one in its span.
  `test_tuner_positions_stay_inside_the_hf_filters` bounds the count.
- **Headless Chrome's virtual clock skips idle time**, so a page script
  that waits for the server with `setTimeout` sees no reply. Drive
  clicks over the DevTools protocol with real-time waits instead (aiohttp
  is enough; no Playwright or Selenium here).
- **Tuning step.** ↑ ↓ and the wheel step by the page's Tuning step.
  Auto uses the narrowest gridded group's channel spacing, or a list
  group's closest spacing (`step_hz` in `band_table`). A single selected
  digit steps by its own place value instead. A hand-tuned frequency
  inside the current 8 MHz takes no retune.
- **The signal chain replaced `--experimental` (2026-12-22).** The user
  asked for every check in the main interface, with its switch and its
  action: skip list, noise squelch, P25, tone filters (removed later the
  same day), static, non-P25
  digital, steady carrier, speech, music, other sound, decoder, trunked
  control channel. Actions live in `Scanner.actions` (`CHECK_ACTIONS` says which
  each check offers; saved as `actions`). Read an action through
  `_act(kind)`, never `self.actions[...]` directly: it turns "decode"
  into "play" while the Decoder row is off (`decoder_on`) or dsd-neo is
  missing. `_reject(f, s, why, kind)` applies it and **returns whether to
  release**: "play" only notes the verdict on the stop (`_note`, saved
  in Heard as `checks`) and returns False, so every caller is
  `if self._reject(...): self._release(...)`. A play-and-classify check
  fires on every block, so notes are de-duplicated and the classifier
  fires each class once a hold (`Experiment.fired`). The checks are
  exclude filters by the user's choice (2026-12-22): Speech, Music and
  Other sound each fire on their class; there is no "stay only on". The server loads YAMNet and dsd-neo whenever they are
  installed and passes `experimental=True`; the flags are accepted and
  ignored. What survives of the older rule (nothing runs unless asked):
  YAMNet's runtime loads on first use, only with Speech, Music, Other
  sound or recording on, and `test_classify.py` checks that through
  `/proc/<pid>/maps`. The page groups the rows by the question
  each answers (2026-12-22, the user's choice): should it stop here, is it
  digital (P25, noise squelch, non-P25 digital, with the Decoder switch at
  their head and the trunk check under it), real signal or junk (static,
  steady carrier), what it sounds like (speech, music, other). A "right
  channel" group with the tone filters was there until the tone filters
  were removed from discovery (below). Rows within a group run in time order; across
  groups the order is conceptual, and each row shows when it runs. The
  noise squelch belongs with the digital checks: its Try the decoder is
  the main way DMR and NXDN reach dsd-neo. The rows are not numbered.
- **The trunked control channel check (2026-12-22)** runs in the
  digital branch of `_locked_step`, right after dsd-neo's system record
  sets `L["cc"]`. `_trunk_check` skips manual locks, program picks with a
  digital mode (`hint`), holds, and stops with `self.digital.calls`
  (a call in progress finishes first), and runs once a stop
  (`trunk_done`). Its actions are `("pass", "temp", "list", "play")` and
  the page labels "play" as *Follow its calls*. A saved settings file
  with no trunk action gets "pass", not the old global check action:
  the check exists because following cost 292 of 609 minutes overnight.
- **Holds that give no voice (2026-12-24, `hold-policy`).** The P25
  control-channel grace is 10 s (`DIGITAL_CC_GRACE_S`, was 30); a DMR
  control channel with no voice is skipped `DMR_CC_SKIP_S` (30 min) in
  `_release`; NXDN with dPMR alone and no voice by `COSYNC_WAIT_S` is
  released by `_cosync_check` and skipped `COSYNC_SKIP_S`. All three
  exclude manual, program, priority, seek and Hold. The evidence is one
  night (lab notebook, overnight run 2026-12-23/24); judge them by the
  share of a scheduled ID caught (`tools/check_ids.py`) against that
  night's 9 of 22, and by followed P25 calls with voice (7 that night).
  When DMR grant following works, `DMR_CC_SKIP_S` should go.
  `_encrypted_check` releases a stop whose calls in progress are all
  encrypted and that has played nothing clear; it runs after the system
  record is read, or Heard loses "trunked" for a followed call.
- **Commands are queued until the next `step()`.** A test that sends
  `s.command(...)` and asserts before stepping sees the old state.
- **Tuning with the radio stopped turns it on**, as Play does; before
  2026-12-22 it hit `NoRadio`, raised, and backed off up to 10 s a time.
  Heard's double-click sends `tune` with `hold=True`: a manual lock plus
  hold, marked `unhold_scans`, so turning hold off releases it and the
  scan resumes (a typed frequency stays parked).
- **The VFO edits by position.** A click selects a 3-digit group or one
  digit (`GROUPS`, `selRange`); typing fills from the first selected digit
  with a cursor (`ed.cur`) and never from the leading digit. "." in a
  fresh whole-number entry right-aligns the typed MHz.
- **A seek's stop is not checked (2026-12-22).** The user expected < and >
  to stop on the next signal; the checks were releasing each stop in about
  a second (Other sound set to Pass over), so the seek looked like a scan.
  `_lock` treats `self.seek` like `manual` for every check (`L["seek"]`):
  no noise, static, sound, tone or trunk check, P25 still decoded. The
  skip list and temporary skips still choose the hit.
- **Hold makes the stop a hand-chosen one (2026-12-23).** Hold pressed
  before a check decided (the noise squelch at 0.5 s) let the check release
  the stop, leaving the scan paused on nothing. `_hold_stop`, called from
  the `pause` command, marks the stop `held` and passes every check, with
  only P25 decode left, as for a seek; `_reject` also notes instead of
  releasing while paused, as a backstop. A stop already digital stays with
  dsd-neo. Found by the chain matrix's transport run.
- **Heard import keeps a fixed set of fields (2026-12-23).** `_import_heard`
  builds each entry field by field; anything not named is dropped.
  `_heard_extras` carries the classifier, audio-check and dsd-neo fields
  (`HEARD_FLOATS`, `HEARD_STRS`, `HEARD_JSON`). A new field on Heard
  entries (Phase 7's access codes, for one) must be added there, or an
  export and import loses it. `--source sim` ignores `--data-dir`, so a
  page check seeds Heard through `heard_import` on the websocket.
- **Access codes come from dsd-neo's log and its API (2026-12-23).** The
  API gives a code only during a call (`receive_kind`/`receive_value` per
  call slot; `event` rows are call history, silent otherwise, by design
  in dsd-neo's docs on main too). The log carries it on every synced
  frame: P25 `NAC/CC: %03llX;` (hex), DMR `| Color Code=%02d |`, NXDN
  `RAN: %02u;`. On the air (VHF high, UHF, 70 cm) every identified P25
  and DMR stop got a code, nearly all from the log alone; one call came
  through both with `receive_kind` 3 = NAC, as documented. NXDN RAN is
  unconfirmed (8 NXDN sync lines, none with a RAN). Counts are keyed
  (kind, value, raw_kind, source); `scanner.access_codes` merges one code
  from both feeds and keeps `sources`. Log reading fails safe: any
  exception counts, three in a row turn it off for the session
  (`log_codes_on`) with one printed line, and the API's codes go on.
  `event` is subscribed in its own request (id 2). The bundled binary is
  an AppImage: `strings` on it finds nothing; extract it
  (`--appimage-extract`, in a scratch folder) and search
  `usr/bin/dsd-neo`. `Digital.access` is swapped, not mutated, because
  the API thread writes it while the radio thread reads.
- **Sound checks act only on an admitted stop (2026-12-22).** The
  classifier gets audio from the start (pending audio is fed to the tap),
  and its verdict used to count at about 1 s, before the tone filter
  (1.5 s) and static / non-P25 digital (2 s), so Other sound released noise
  for 30 s that Static would have left for 30 min. `_locked_step` now asks
  `tap.verdict` only once `L["admitted"]`; `Experiment.verdict` fires when
  every window so far agrees. Found by the chain matrix (state-flow test
  over every switch and action, detectors scripted).
- **No tone filters on discovery; programs match by block wins
  (format v2, 2026-12-23).** The user's call: a tone filter is an include
  filter in a chain of exclude filters, and a program does that job.
  Tone and code detection stay in discovery (Heard's `tone`, `access`,
  `talkgroup_ids`). A pick is named by (hz, tone, code), a skip by (hz,
  digital, tone, code) (`prog.ident`); page edits send `at_tone`,
  `at_code`, `at_digital` to name the row. A stop plays when a pick
  matches and no skip does (`prog.decide`, staged: it enumerates what the
  unknowns could be and waits until all agree). `_prog_at` returns
  (picks, skips) for a frequency, with an implicit any-pick inside a
  program group; only whole skips (`prog.whole`) go in
  `is_locked_out`. On digital stops `_program_digital` decides the
  channel, `prog.call_ok` each call, and `prog.dsd_policy` hands dsd-neo
  receive filters and a `-G` group CSV (with `-W` when every digital pick
  lists talkgroups). `Digital.mute` drops voice without counting it;
  with talkgroups in the rule it stays muted between calls, or the first
  packet of a wrong call leaks. Release reasons are "not in the program:
  ..." and "excluded in the program: ...", not "wrong tone"/"no tone".
- **Page ids are global; check before adding one.** `#skipcount` was
  already the Skip list tab's counter, and a second element with that id
  left the new countdown buttons dead with no error. Ctrl-click help
  (`data-help` or `HELP_BY_ID`, landing on an id in the Info tab's
  controls reference) must open the tab before it sets the flag that
  swallows the next click, or it swallows its own tab switch. The
  browser test that caught both is a CDP script driving the simulator.
- **Program picks are their own channels in the sweep** (`self._picks`,
  2026-12-22). They are measured like found channels and replace a plan
  channel on the same frequency, and while a program runs the stop rule
  uses its groups (`_scan_groups()`), not the checked ones. Before that, a
  pick outside the checked groups never stopped and one on a plan channel
  took the plan's band (so no digital hint). A pick's `digital` mode starts
  dsd-neo with that mode's flag (`trunk.MODE_FLAGS`); `analog` too makes it
  mixed (`_digital_or_analog`).
- **A mixed stop turns analog only once dsd-neo stops syncing**
  (2026-12-24). The four-level check behind "is this still digital" knows
  P25 and Fusion's C4FM, not DMR: a DMR repeater's idle frames after a call
  read as quieted FM, and a held DMR pick marked mixed flipped to analog
  after every call and played the data as hash. `_digital_or_analog` now
  also waits for `Digital.sync_n` (every `Sync:` line in dsd-neo's log,
  read by `read_codes`) to stand still for `MIXED_ANALOG_S`. Without the
  log (`log_codes_on` off) it falls back to voice alone.
- **A held stop stays held across a new stop** (2026-12-24). `_lock` calls
  `_hold_stop` when `self.paused`, so the stop the mixed switch begins is
  checked as a held one; before, static released one with Hold on. A held
  analog stop on a digital pick keeps the pick's hand-off (`p25_only` plus
  noise with a `hint`), or DMR played as raw FM for the whole hold.
- **The scan's place is `pos`, `served` and `pending` together**
  (2026-12-23). Strongest first keeps `served` (stops made in this window)
  and `pending` (the window's first-look hits still to visit); wherever
  `pos` moves, call `_new_pass()` to clear both, and `_seat()` returns to
  the pending window before anything else. A live run once sat in one
  T-band window for good because `_seat` reset the pass while `pending`
  still named it. A stop found by a priority look (`L["look"]`) never moves
  `pos`, on lock or on release.
- **Priority (2026-12-23).** Picks with `priority: true` become
  `self.prio` (rebuilt by `_plan_priority` on every program change and
  `_replan`), looked at from positions of their own (`plan_looks`, each pick
  clear of the DC mask), not from the sweep's windows, every
  `PRIORITY_EVERY_S` while sweeping. Active in Discovery + priority
  (`priority_on`) or while the program runs (`_priority_active`). While
  holding, picks in the window come from `_watch` and the rest from a
  look-back in `_locked_step` (same antenna only, never on a digital stop);
  `_take_over` switches at the next pause or at once (`preempt`), and
  `_preemptible` excludes typed, sought, parked, held (paused) and priority
  stops. The status message's `priority` is the summary; the held stop's
  flag is `prio_stop`. Not yet tested against two keyed repeaters on the air.
- **Wide signal check (2026-12-23).** `wide_spans` uses the median power
  per 50 kHz block, so narrow carriers at block edges do not fake a wide
  signal; `_wide_seen` joins pieces split by the DC mask and remembers
  spans for `WIDE_KEEP_S`. The user's T-band crawl was digital TV channels
  17 and 19, stopped on channel by channel at about 15 dB. Seen working on
  the air 2026-12-24 with T-band checked: the TV channels skipped twice and
  Heard held no stop on them (a wide skip writes no Heard entry, so check
  Heard for its absence, not for an entry).
- **Decoded calls shorter than `CALL_MIN_S` (0.5 s) or never louder than
  `CALL_SILENT_PCM` are deleted** (2026-12-23, `audible_call`), and a stop
  whose calls were all such is logged as no voice. Of 35 digital stops one
  afternoon, the only two marked voice were single 0.18 s clips, one
  silent. The cost: a real call cut to under half a second at release is
  dropped too (see the dsd-neo.log entry above for how often calls are
  cut). Analog recordings get the same treatment at `classify.SILENT_PCM`.
- **Heard's play buttons have a right-click menu** (2026-12-24): *Show in
  folder* posts `/reveal/{id}/{n}` and *Copy file path* gets
  `/recpath/{id}/{n}`. Both resolve the file through `recording_file`, as
  `/rec` does, never a path from the request. `/reveal` refuses a foreign
  `Origin`, since any open site could post to the local port. It calls the
  freedesktop `FileManager1.ShowItems` over `dbus-send`, else `xdg-open`
  on the folder, with `host_env()` dropping the AppImage's
  `LD_LIBRARY_PATH` and Python variables. `tests/test_reveal.py` stubs
  both tools, so no file manager opens during the tests.
- **`lock_events(s, t)` runs until radio time `t`**, not for `t` more
  seconds; a second call with the same `t` does nothing.
- **The page script can be syntax-checked with `gjs`** (no Node on this
  machine): extract the `<script>` body to a file and run
  `gjs -c "const GLib = imports.gi.GLib; new Function(new TextDecoder().decode(GLib.file_get_contents('page.js')[1]))"`.
- **A second branch on the air goes in a git worktree** (2026-12-24:
  `../SDRScannerPy-hold-policy`), never a branch switch in the clone a
  scanner is running from. A worktree lacks the gitignored
  `sdrscannerpy/models/` (YAMNet) and `sdrscannerpy/bin/dsd-neo`: copy
  both from the clone, or the run differs. `dsd_neo.binary()` takes the
  checkout's `bin/dsd-neo` before the installed copy, so a clone and the
  AppImage can run different dsd-neo files; on 2026-12-24 both were the
  pinned v2.14.1, by checksum.
- **Launched from a terminal, the launcher prints there**, not to
  `server.log` (it writes the log only with no tty). For a run whose gap
  lines matter, start it detached:
  `setsid python sdrscannerpy/launcher.py </dev/null >/dev/null 2>&1 &`.
- **The workstation runs the release AppImage, not this clone**
  (since 2026-12-24, v0.2.2): `~/.local/bin/sdrscannerpy` execs
  `~/Applications/SDRScannerPy-x86_64.AppImage`, and dsd-neo is the one
  `--install-desktop` put in `~/.local/share/sdrscannerpy/dsd-neo/`. Code
  on a branch reaches the air only through the clone's launcher
  (`~/.conda/envs/sdrplay_rspduo/bin/python sdrscannerpy/launcher.py`),
  with the AppImage's scanner closed first: one radio, one scanner. To
  update the AppImage: close the scanner, download over the file, check it
  against the release's `SHA256SUMS`, run `--install-desktop`. Never
  download over the file while it runs.
- **Test a release the way a user installs it**, before saying it works:
  the README's Method 1 against a scratch `HOME`, downloading from
  `releases/latest`. CI's self-test passed on v0.2.1 while every user's
  dsd-neo download failed; a scratch-home install found it in a minute.
- **Live runs: give the server its own `--state-dir` and `--data-dir`**
  (as `~/sdrscannerpy-livetest-2026-12-22/`) and drive it over its
  WebSocket; a client must skip binary frames (audio). Results there.
- **`Scanner.command(name, /, **kw)` is positional-only** so commands
  may carry a `name` field (`check`, `program`); a keyword `name` used to
  raise TypeError.
- **YAMNet voice/music gate (added 2026-12-19).** `classify.Experiment` is the
  scanner's `tap` (hooks `start`, `audio`, `verdict`, `end`, plus its
  own commands `want` and `record`), run on a worker thread. YAMNet via
  `ai-edge-litert` 2.5.0 (pip, in `environment.yaml`); the model and
  class map come from `tools/fetch_yamnet.sh` into `sdrscannerpy/models/`
  (gitignored, `SHA256SUMS` written). THRESHOLD 0.3, SKIP_S 30,
  FAILS_TO_RELEASE 3. Recordings and `index.csv` (with an empty `label`
  column) go to `recordings/` in the state folder. Not yet run on radio
  audio; whether a wideband model works on 3 kHz NFM is the open
  question, and the labeled recordings are how to answer it.
- **Listening costs 19 to 26 ms of CPU per 50 ms block** (worst case
  33 ms, WFM highest); stage 1 of the channelizer (`upfirdn`, 81 taps,
  /8) is 12 ms of that. A numpy polyphase version and `oaconvolve` were
  both slower; splitting stage 1 into /4 and /2 saved under 1 ms.
- **The page vocabulary is fixed by the user:**
  - ▶ Play / ■ Stop is radio power: `power` command, and the server
    starts with it off.
  - "Hold" stops the scan and holds the playing frequency (the `pause`
    command internally).
  - ◀ ▶ "find next signal ... and hold".
  - The left panel holds the VFO, the readout and the controls only.
    Bands to scan, Heard, Skip list and Info are tabs on the right, with
    Info last.
  - The readout under the VFO has fixed one-line rows, because changing
    heights made the panel hard to read.
  - No "Reading the table" paragraphs in the app. The blog's editorial
    style is for articles. Help lives in the Info tab (Quick start, Using
    the scanner with the hold-mode table, How it works, at a lay level;
    the user's structure, 2026-12-20) and in tooltips.
- **`--source sim` keeps lockouts in memory.** A sim run once wrote
  `scanner_lockouts.json`, the file the live scanner loads, and
  put 146.52 MHz in it. That file also overrides `DEFAULT_LOCKOUTS`
  entirely once it exists: delete it (in the data folder) to pick up
  new defaults.

## How I work — standing preferences

These are the same in every repository of mine. They are restated in each one
so that any assistant reads them, not only the one configured on my machine.

**Git is mine.** Never run `git commit` or `git push`, in any repository, for
any reason. Reading history is encouraged — `log`, `diff`, `status`, `show` —
and so is telling me when a good commit point has been reached, or drafting a
commit message for me to use. Finish the work, leave it uncommitted, and say
what changed and where.

**Hardware is mine.** Do not build SD-card images, `rsync` to a device, open an
`ssh` session to one, or run anything on a Raspberry Pi or the cyberdeck unless
I ask in that message. Hand me the exact commands to copy and paste — one block
per step, in order — say what each should print, and stop. I will run them and
paste the output back. Local work in the repository needs no such restraint.

**Writing.** No British spellings; US throughout. Design documents are
declarative: no hero's-journey narrative, no second-person "you", and never
state something as fact and then refute it a few lines later. For an article
already published, ask whether I want a dated update section or an in-place
rewrite. A dated update is the better default, because the wrong turns are part
of why a piece is worth reading, but it is my call rather than a rule. Do not repeat
a warning I have already acknowledged.

**Images.** Look at any photograph or screenshot before adding it to an
article, a slide deck, or a repository. Phone numbers show up in radio screens
and log captures, coordinates show up in beacon lines and station pages, and
backgrounds show rooms. Say what you found and redact it rather than guess.

**Destructive commands.** `/dev/sdX` stays a placeholder in any flashing or
disk-writing instructions. Never substitute a real device node.

**Amateur radio.** Test traffic uses my own callsign and its SSIDs — never
another operator's call, unless I explicitly ask for one.

**Working style.** I start fresh sessions often rather than carrying one for
weeks, so assume no memory of previous conversations. Everything you need
should be in this file or in the documents it points at.

**Keeping this file true is part of the work.** Anything dated here records
what was true on that date, not what is true now — check it against the
repository before relying on it, and correct it when it is wrong. When a
session has changed how the project works, turned up a gotcha worth the next
session not rediscovering, or outdated something in a "where it stands"
section, propose the edit to this file before the session ends. Do not wait to
be asked, and do not save it for a tidy-up later: the next session starts cold,
and this file is most of what it gets.
