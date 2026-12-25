# Developing SDRScannerPy

Tests, and where everything is. Changes are by prior arrangement; see
[CONTRIBUTING.md](../CONTRIBUTING.md).

## Tests

All tests are in `tests/`. Two tiers. The first needs no radio: synthetic signals and the
simulator, about 15 minutes because the simulator produces the full
8 MS/s (generating it is about 70% of the run time). Besides tone
transmitters, `SimRadio` has `NOISE` (static about 12 kHz wide, reading
66.6 dB where the radio's reads 67.6) and `P25` (four-level FSK at
4800 symbols/s) for the noise squelch and P25 tests.
`test_classify.py` skips its model tests until `tools/fetch_yamnet.sh`
has run.

```bash
cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python -m pytest -q tests
```

`test_server.py` runs the simulator server as a separate process: Ctrl-C,
SIGTERM and SIGHUP each end it cleanly with the radio closed, and the
radio turns off after the last page closes but not on a reload.

`test_launcher.py` runs the launcher with a stand-in browser (a script
that records its arguments), so no window opens: closing the window, a
Ctrl-C, an already running scanner, a port held by something else, and
the menu entry installed into a temporary folder and checked with
`desktop-file-validate`.

`test_soak.py` runs the simulator server for an hour with a page
connected and stopping on a signal every few seconds, and fails if
memory grows more than 25 MB after a 10-minute warm-up or threads or
open files keep climbing. It is skipped unless `SCANNER_SOAK=1`;
`SCANNER_SOAK_MIN` sets the length.

```bash
cd ~/git_repos/SDRScannerPy && SCANNER_SOAK=1 ~/.conda/envs/sdrplay_rspduo/bin/python -m pytest -q -s tests/test_soak.py
```

The second, `test_live.py`, runs the RSPduo and the app, receive only,
and is skipped unless `RSPDUO_LIVE=1`. It refuses to start while another
program holds the radio. It checks:

- no TX channel, bias-T off and notches off;
- the 8 MS/s stream rate;
- the 144.000 MHz clock harmonic through the channelizer;
- three real sweeps, timed;
- the strongest FM station, demodulated;
- the scanner server as a separate process, driven over its WebSocket,
  with a state folder of its own so the user's settings are untouched.

While it runs it watches the server's output for tracebacks and the
radio's serial number, the server's CPU and memory in `/proc`, and the
`sdrplay` service journal for errors.

```bash
cd ~/git_repos/SDRScannerPy && RSPDUO_LIVE=1 ~/.conda/envs/sdrplay_rspduo/bin/python -m pytest -v -s tests/test_live.py
```

Live run of 2026-12-19, 7 of 7 passed, after the speed changes: 7.75
MS/s; the 144.000 MHz harmonic 24.5 dB above the floor and locked by the
app at 23.6 dB; 93.7 MHz FM at 24.6 dB; settle after a retune at most
5 ms; `setFrequency` a median 17 ms; no dropped samples listening or
sweeping. Each tuner position took a median 47 ms (62 ms before) and an
app sweep 0.8 s (1.34 s before). The first sweep of a run is slower,
2.3 s, while the driver warms up.

## Repository layout

| Path | What it is |
|---|---|
| `sdrscannerpy/` | The program |
| `sdrscannerpy/launcher.py` | The desktop app: the server plus a Chrome or Chromium app window; closing the window stops both |
| `sdrscannerpy/install_desktop.py` | Adds or removes the menu entry, the icon and the `sdrscannerpy` command |
| `sdrscannerpy/scanner_server.py` | Web server (aiohttp): serves the page, runs the scanner thread, streams status and audio over a WebSocket |
| `sdrscannerpy/scanner.html` | The page |
| `sdrscannerpy/scanner.py` | Sweep, detection, hold modes, skip list; `SoapyRadio` (reader thread) and `SimRadio` |
| `sdrscannerpy/bands.json` | The band plan: groups, categories, antennas, default skips |
| `sdrscannerpy/bands.py` | Loads and checks the band plan; which group owns a frequency; the clock-harmonic skip defaults |
| `sdrscannerpy/demod.py` | `Channelizer` and `ChannelDemod` (NFM, AM, WFM, LSB, USB) |
| `sdrscannerpy/quality.py` | Noise squelch and P25 detection for a held NFM channel |
| `sdrscannerpy/tones.py` | CTCSS tone detection, for the tone readout and tone squelch |
| `sdrscannerpy/activity.py` | The activity map: busy counts, peak level and last-heard time per 2.5 kHz cell of everything the sweep saw (and the watch while holding, `Scanner._watch`), its hot spots, and saving it between runs |
| `tools/activity_report.py` | Lists the activity map's hot spots, on the band plan's grid or off it |
| `sdrscannerpy/audiofeat.py` | Experimental static and non-P25 digital checks: spectral flatness and level spread of the audio |
| `sdrscannerpy/classify.py` | YAMNet speech and music check (experimental) and the recorder; the model loads on first use |
| `sdrscannerpy/paths.py` | Where things are kept: the data folder (`~/sdrscannerpy/`, chosen on the page) and the state folder; the one-time copy from the old layout |
| `sdrscannerpy/program.py` | Scanner programs: the format's validation, loading and saving, and picks built from Heard. Plain data, no radio; spec in `docs/program-format.md` |
| `sdrscannerpy/devices.py` | Radio profiles (RSPduo; RTL-SDR, measured on a Blog V4) and a serial-free radio listing; `scanner.use_profile()` builds the scanner for one at start |
| `sdrscannerpy/resample.py` | Streaming rational resampler, for radios whose rates do not divide to 250 kS/s; not yet used (the RTL-SDR runs at 2.0 MS/s, which does) |
| `sdrscannerpy/soapy_env.py` | Points SoapySDR at this env's driver, quiets its logging, counts overflows |
| `sdrscannerpy/drivers.py` | Which SoapySDR driver modules load and why one did not: the AppImage's `--check`, and the page's *No radio driver found* |
| `sdrscannerpy/icons/sdrscannerpy.svg` | The app icon |
| `sdrscannerpy/models/` | The YAMNet model, once downloaded (gitignored) |
| `tests/` | Tests, as above; `conftest.py` puts `sdrscannerpy/` on the import path |
| `tools/fetch_yamnet.sh` | Downloads the YAMNet model and class map |
| `tools/radio_probe.py` | Receive-only measurement of a radio for its profile (`--radio <id>`): drops, retune settle, usable width, center spike, gain steps, steady carriers; see `docs/radios.md` |
| `tools/gain_check.py` | Receive-only measurement: AGC against fixed IF gain for the sweep (not yet run) |
| `tools/check_recordings.py` | Checks Heard against the recordings: missing files, recordings no entry names, decoded calls no entry lists, and what the old state folder still holds; changes nothing |
| `tools/check_ids.py` | Missed detections against a station on a schedule (a repeater's identifier): fits the period from Heard, counts each due transmission caught, caught as a fragment or missed, and what held the receiver at each miss; changes nothing |
| `tools/review_recordings.py` | Listening review of the recordings: a local page with a player, a "what it sounds like" menu and a notes box per recording, saved as typed (below) |
| `tools/fetch_dsd_neo.sh` | Downloads dsd-neo into a clone and checks its SHA-256, both pinned in `sdrscannerpy/dsd_neo.py` |
| `sdrscannerpy/dsd_neo.py` | dsd-neo's version and checksum pins; installs it for the AppImage (`--install-desktop`, `--install-dsd-neo`) into `~/.local/share/sdrscannerpy/dsd-neo/`, and finds the one the scanner runs |
| `tools/collect_conda_licenses.py` | Copies each conda package's license files into the AppImage, with an index |
| `tools/build_appimage.sh` | Builds `dist/SDRScannerPy-<arch>.AppImage` from a clone (micromamba or conda, curl) |
| `docs/manual/` | The operator's manual for print: `manual.md` (the source) and `print.css`, half letter for binding; `tools/build_manual.py` builds `sdrscannerpy-manual.pdf` and a saddle-stitch `sdrscannerpy-manual-booklet.pdf` there, which git ignores |
| `tools/build_manual.py` | Builds both manual PDFs with Chrome or Chromium and poppler's `pdftotext`; needs the Python packages `markdown` and `pypdf` |
| `appimage/` | What only the AppImage uses: its environment (SoapySDR's core, no driver modules), `AppRun`, the desktop entry and `self_test.py` (`--self-test`) |
| `.github/workflows/appimage.yml` | Builds and self-tests the AppImage for x86_64 and aarch64; on a `v*` tag, publishes both to a GitHub Release with `SHA256SUMS` |
| `docs/` | This guide, the user guide, how it works, the radios, the program format and its JSON Schema, and the screenshot |
| `environment.yaml` | The Python packages the program needs |
| `LICENSE` | GPL-3.0 |
| `CONTRIBUTING.md` | How changes are accepted |
| `AGENTS.md` | Notes for coding assistants (`CLAUDE.md` links to it) |

## Reviewing recordings by ear

With *Record held audio* on, every stop is a WAV in the recordings
folder, `~/sdrscannerpy/audio_recordings/` unless chosen otherwise. `tools/review_recordings.py`
turns a run's recordings into a listening review, which is how the static
rule and the classifier are checked against what a person hears:

```bash
cd ~/git_repos/SDRScannerPy && python3 tools/review_recordings.py
```

It picks the longest recording of every frequency with at least 5 s of
audio, joins each to its Heard entry (start times may differ by a second),
groups them by what Heard says they were (speech, noise, digital, other),
and serves a page at http://127.0.0.1:8075/. Each row shows the stop's
frequency, time, peak, tone and classifier classes, a player, a menu of
what it sounds like and a notes box; notes save as they are typed. Ctrl-C
stops it with nothing lost. `--freqs 146.94 446.0` limits it to named
frequencies, `--per-freq 3` takes more recordings of each, and
`--review DIR` reopens an earlier review.

A review is written to `<data folder>/reviews/<date>/`: `selection.json`
(the rows, fixed once picked) and `notes.json` (the answers, keyed by
file name). Both name local frequencies, so they stay out of the
repository. Standard library only; it listens on 127.0.0.1 and serves only
the selected files. `tests/test_review_recordings.py` covers picking and
saving.

The modules are plain files run from `sdrscannerpy/`, not an installed
package: each script finds the others because Python puts a script's own
folder on the import path.
