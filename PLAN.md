# SDRScannerPy plan

Working notes: decisions, the roadmap and open to-dos. Tracked and kept
fit for a public repository (AGENTS.md, "What stays out of this
repository"). Written
2026-12-20 from the review of shutdown, packaging, scanner features,
device support, the repository move and licensing; brought up to date
the same evening, after the merges and the reorganization.

## Decisions (2026-12-20, identity and order revised 2026-12-21)

| Topic | Decision |
|---|---|
| Identity (2026-12-21) | A discovery scanner: survey, evaluate, investigate, remember. Observation, not a frequency database, is its source of local knowledge. No direct comparisons with other scanners or SDR programs in the docs. `docs/design-principles.md` |
| Phase order | 0, 1, 2, 4, 5, then 3 alongside the remaining 4b and 5 work. Before a public release, confidence before features: the priority list under "Before a public release" |
| Repository | Its own repository, SDRScannerPy, extracted from `sdrplay-rspduo-fedora/python-scanner/` with history; `hatandspecs/SDRScannerPy` on GitHub, private at first (2026-12-20) |
| License | GPL-3.0 (`LICENSE`, the FSF text, SHA-256 `3972dc97...6986`) |
| Contributions | By prior arrangement only (`CONTRIBUTING.md`); control comes from repository permissions, not the license |
| Desktop app | Chrome or Chromium app window (`--app=`), with a launcher that stops the server when the window closes |
| Scanner features | Priority channels, tone squelch, replay last transmission, activity strip; possibly several channels at once |
| Trunking | Through a mainstream existing project, not built here |
| Other radios | RTL-SDR first, on a borrowed unit, as the test of radio independence; a near-term priority since 2026-12-21. KiwiSDR is out of scope |
| Capability roadmap (2026-12-23) | Phase 8: scan and listen at once on two receivers, a raw-signal path for simulcast, trunking proven on the air, the expected scanner features, reliability, easier setup. Every item adds an option; one receiver and today's behavior stay the default |

## Findings behind the decisions

### Shutdown and memory

- Ctrl-C shuts the server down cleanly: on the simulator with a page
  connected, exit code 0 in 0.41 s, no process left, about 140 MB
  returned to the system. `Scanner.run` closes the radio on exit.
- Every growing structure is bounded: the sample queue at 0.5 s, the
  timing deques at 500, Heard at 5,000 entries.
- The VS Code crashes are out-of-memory kills. The kernel log has two on
  2026-12-20: 09:21 (Python, 3.7 GB, the planner loop since fixed) and
  14:24 (Python, 3.0 GB, not identified; the scanner runs at 140 to
  160 MB). A process started from VS Code's terminal lives in VS Code's
  systemd scope, and when the kernel kills it, systemd stops the whole
  scope, VS Code included.
- The machine has 7.8 GB of RAM; at the time of the review 6.5 GB was in
  use and 3.8 GB in swap, Pylance alone 1.3 GB.
- Closing the browser tab does not stop the server: it keeps streaming
  at about 57% of one core until Ctrl-C. Ctrl-Z suspends it, still
  holding its memory and the radio.
- Running a job in its own scope confines an out-of-memory kill to it:

  ```bash
  systemd-run --user --scope -p MemoryMax=3G -p MemorySwapMax=1G ~/.conda/envs/sdrplay_rspduo/bin/python sdrscannerpy/scanner_server.py
  ```

### Desktop window

- A Chrome or Chromium app window gives a plain window with its own
  taskbar entry and an X button, on any distribution with either browser.
  A dedicated `--user-data-dir` keeps the window in its own process, so
  the launcher can wait for it to exit (with a shared profile the command
  returns at once).
- A `.desktop` file and an icon in `~/.local/share/applications` put the
  app in the menu of GNOME, KDE and Xfce alike; a desktop launch also
  gets its own systemd scope.
- Passed over: pywebview (WebKitGTK or Qt WebEngine mix poorly with conda
  envs), a native Qt rewrite (much work, and it gives up the page on a
  phone or the cyberdeck), Flatpak or AppImage (the SDRplay API is a
  closed system service, and USB access complicates sandboxes).

### Features drawn from conventional scanning (2026-12-20 and 2026-12-21)

Requirements research into conventional and digital scanning features
(the detailed notes are in the private lab notebook) produced the list
below. Each item is kept only where it serves the discovery workflow
(`docs/design-principles.md`, "Deciding what to build"); the reason is
given with it.

Strengths to keep: an 8 MHz sweep in about 0.8 s with every channel in
it measured at once, per-group modes with AM told from sideband in the
shared windows, rejection of noise, carriers and P25 before playing with
the reason logged, notes on the skip list and Heard, one page usable
from any device, clear hold modes.

**Chosen, in order of value for the effort:**

1. **Priority channels** (built 2026-12-23, v0.2.0): program picks
   marked priority, looked at every 2 s while scanning, taking over at
   the held channel's next pause or at once. Keeps a known channel of
   interest from being missed while discovery continues.
2. **Instant replay** (planned): the audio is already buffered. Lets a
   short transmission be judged after the fact.
3. **Tone squelch per channel** (done, *only this tone*; replaced
   2026-12-22 by program picks per frequency and tone, with Heard's
   *Group by channel*); **DCS**
   detection and squelch (planned). Separates users sharing a frequency;
   the observed tone or code is evidence for the Heard record.
4. **A thin activity strip** for the current 8 MHz slice, not a full
   waterfall (built). Shows activity the sweep sees but does not stop
   on.
5. **Scanner programs** (built 2026-12-22, Phase 6; `docs/program-format.md`):
   curated, versioned JSON built from Heard and the skip list, with named
   channels, modes and tones. Still planned: a priority flag, a volume
   offset and alerts. This
   replaces a conventional channel memory: entries come from
   observation, not a database.
6. **Talkgroup handling:** stop on listed talkgroups or all, avoid,
   priority; show radio IDs and emergency status. dsd-neo already
   reports talkgroups, radio IDs and call flags.
7. **Finish digital:** hand-over on every family dsd-neo decodes, a
   followed call on more systems, DMR trunk following.
8. **Weather alerts:** the 1050 Hz alert tone and the county-coded
   alert bursts on the NOAA channels, as a priority check with a history.
9. **Two-tone sequential paging** detection, building on the CTCSS
   detector.
10. **CW identification decoding.** Repeaters identify in CW; reading the
    ID names an unknown repeater from observation alone. Two machine-keyed
    IDs (about 20 and 30 WPM) were copied by ear and confirmed with a
    simple envelope-timing decoder on 2026-12-21.
11. **Repeater input:** listen on the input of a held repeater, and switch
    to the output when an input is found, using the standard offsets.
12. **Small ones:** ignore ranges (paging and broadcast bands) in the skip
    list; decode quality, NAC and a system-activity view from dsd-neo;
    alerts as a sound or a browser notification; "only new" Heard
    logging; step choices of 6.25, 7.5 and 8.33 kHz; one global gain or
    attenuator control (after `tools/gain_check.py`); saved setting
    profiles.
13. **Strong nearby transmitter detection:** the sweep already measures
    every channel's level, so flagging signals far above the floor is
    cheap. Useful at events, much less at home.
14. **Several channels at once** from one 8 MHz slice. **Possibly.**

**Not chosen:**

- **A built-in database of systems, and location-based selection.**
  Against the identity: observation is the source of local knowledge,
  and the sweep finds what is active without it. Importing a scanner
  program file covers sharing.
- **Older proprietary analog trunked systems.** Mostly retired.
- **A per-channel IF swap or attenuator.** A wideband receiver handles
  its own spurs with the built-in skip list; one global control is
  enough.
- **Number keys, start-up key sets, jump tags, knob-only operation,
  display customization, an auto power-off timer.** These solve a small
  keypad's problems; the page and the radio turning off when the last
  page closes cover them.
- **Manual trunk channel-number entry.** dsd-neo learns the plan from the
  control channel, and accepts a channel map file where that falls short.

Digital voice uses proprietary voice codecs with patent and licensing
problems, so it is delegated to an existing decoder (dsd-neo) rather than
built here.

Clutter: the controls panel is about right; the Bands tab's "Who uses
it" text is long and could fold away; explanation belongs in Info.

### Other radios

SoapySDR already carries the I/O; modules exist for RTL-SDR (Nooelec
included), HackRF, Airspy, Airspy HF+, other SDRplay models, PlutoSDR,
BladeRF and LimeSDR, several on conda-forge. What is RSPduo-specific:

| Now | Needed |
|---|---|
| 8 MS/s sweep, 7 MHz usable | Rate and usable width per radio; RTL-SDR about 2.4 MS/s, about 3.5 times the positions |
| `Channelizer` needs the input rate to be a whole multiple of 250 kHz | A rational resampler |
| Antenna names in `bands.json` (`Tuner 1 50 ohm`) | Roles (`hf`, `vhf_uhf`) mapped per radio |
| `RFGR`/`IFGR`, notch and bias-T settings | A gain model per radio |
| Front-end filter edges, 24 MHz clock harmonics, DC spike | Spurs and DC handling per radio; RTL-SDR's clock is 28.8 MHz, Airspy has no DC spike |
| `--args driver=sdrplay,mode=ST` | Enumeration (`SoapySDR.Device.enumerate()`) and a radio picker |

### Name and license

- ScanPy is taken (a single-cell genomics package on PyPI), and SDRplay
  is a trademark; SDRScannerPy avoids both.
- No open-source license limits who may modify a copy; repository
  permissions decide what reaches this repository. GPL-3.0 keeps
  distributed copies open, as it does for many SDR programs. GitHub's terms
  allow forks of a public repository on GitHub whatever the license.
- The SDRplay API cannot be redistributed; users install it themselves.
- If outside contributions are ever accepted and relicensing might
  follow, a contributor license agreement is the tool for it.

## Where it stands (2026-12-20, evening)

Phases 0 and 2 are done; tone squelch (Phase 4) and the device modules
(Phase 3, not wired in) are merged. All were committed on `main` by the
user and fast-forwarded: e21c7ee is the devices commit, b20bea8 the page
cache fix between them. The worktrees, branches and stashes have been
removed.

Tested before the merges on each cumulative step (main, +phase2,
+tones, +devices): simulator suites 10, 71 and 152 passed; on the radio,
live tests 7/7 on main and on the full merge, a scan with idle-off and
Ctrl-C (radio closed in 1.6 s), SIGHUP (1.4 s), the launcher with a
stand-in window (server stopped, radio closed), the device listing
(serial redacted; the sdrplay driver also puts it in `label`), and a
6-minute scan reading tones. The author then tried the app: tone squelch
works.

Reorganized the same evening (uncommitted at the time of writing):

- `sdrscannerpy/` holds the program, `tests/` the tests (with a
  `conftest.py`), `tools/` `gain_check.py` and `fetch_yamnet.sh`, `docs/`
  the user guide, how it works, development notes and the screenshot.
- Settings, skip list, Heard and recordings moved out of the repository
  to `~/.local/state/sdrscannerpy/`; `--state-dir` overrides. The author's
  three files were moved there. The live app test uses a temporary
  state folder, so no backup is needed before running it.
- README rewritten: plain-language description, features, screenshot
  (simulator, 2 m repeater with a 100.0 Hz tone), quick start with
  cloning and three ways to start (menu, `sdrscannerpy`,
  `sdrscannerpy --experimental-classify`, a new launcher flag).
- `fm_radio.py` and its test moved to `sdrplay-rspduo-fedora/python/`,
  with a copy of `soapy_env.py`, as the direct-control example. This
  repository is only the scanner now.
- The menu entry was reinstalled to point at `sdrscannerpy/launcher.py`.
- The full simulator suite passes from the new layout: 152 passed, 8
  skipped (the live tests and the soak, which need their flags).
- README: the RTL-SDR named as the second radio; the noise checks
  described as catching most noise, not all of it.

### Field survey, 2026-12-20 evening (done)

A one-hour receive-only survey during a regional amateur net tested two
things the scanner needs: the voice detector on live traffic, and a way to
find the channels that key along with a repeater. Details are kept in the
author's private notes.

- Voice detection on live traffic: 79% of keyed dwells at 0.3 or more,
  median 0.85; unmodulated key-ups scored 0.01 to 0.03.
- A time-division method on one tuner (dwell on the repeater output, sweep
  another band, then listen on each candidate for its tone and voice) is
  worth carrying into the scanner: a channel that comes and goes with a
  repeater is related to it, and its tone tells talker from tail.

### Milestones

- [x] Digital voice decoded live: P25, DMR (2026-12-21 afternoon,
      calls already on the channel).
- [x] A trunked call followed from a P25 control channel to its voice
      channel and decoded (2026-12-21, 20:15 local). Heard live; not
      recorded (recording of decoded calls was built afterward).
- [x] A decoded call recorded and checked by ear on the review page
      (2026-12-21 night: one clear DMR call, "solid, clear voice").
- [ ] A repeater named from its own CW identification. Eight CW IDs
      were heard in the overnight review set alone (2026-12-22).
- [ ] Voice decoded in each mode dsd-neo offers that is on the air
      locally: System Fusion (C4FM), D-STAR, amateur DMR, NXDN, P25.
- [x] Trunked P25 voice followed, recorded and confirmed by ear
      (overnight 2026-12-22: four calls copyable on three talkgroups).
- [ ] Trunked voice followed and decoded on DMR as well as P25.

### Before a public release

Confidence in what exists before more features
(`docs/design-principles.md`, "Testing and honesty about status"):

1. [ ] Radio recovery (`reopen()`) exercised by a real fault on the
       RSPduo, not only simulated ones.
2. [ ] Repeated long-duration runs on hardware: overnight (done
       2026-12-22, 10 h, no radio errors), then a morning into midday.
3. [x] RTL-SDR V4 support end to end (Phase 3; 2026-12-22, a Blog V4:
       measured, then 25 minutes on 2 m and 70 cm).
4. [ ] More P25 trunk-following validation: followed calls on more than
       one evening.
5. [ ] DMR trunk following that decodes grants.
6. [ ] Classifier review against recordings, every run.
7. [ ] Recording and Heard-history integrity: every recording named by a
       Heard entry exists, and every call file is linked.
       `tools/check_recordings.py` (2026-12-24) reports both. First run,
       with tonight's exports: none missing, 363 recordings unnamed (from
       a Heard cleared without export), 37 decoded calls unlinked, all
       talkgroup 0, probably the calls too short to keep; to confirm.
8. [x] Consistency across the documentation, including the README status
       table (reviewed 2026-12-22; repeat after each large change).
9. [ ] Known-good configurations and reproducible test conditions saved
       with each run. Each Play now appends its version, radio and
       settings to `scanner_runs.jsonl` (2026-12-24); still to do: name a
       run's configuration as known good.

### Phase 8: capability roadmap (drawn up 2026-12-23)

From a survey of what scanner users expect and what a second receiver
makes possible. Every item adds an option; none replaces how the scanner
works today. One receiver, the sweep and the signal chain stay the
default, and each addition is a setting or a mode beside them. The
author's working notes are in the private lab notebook.

**The first experiment.** Scout and listener (8.1) on an RSPduo and one
RTL-SDR, then dsd-neo driving the RTL-SDR itself (8.2). One build tests
continuous scanning, trunk following and the raw-signal path together.
Two figures judge it, here and in every later item: **the share of
transmissions caught** and **the time from a transmission starting to
its first audio**.

#### 8.1 Scan and listen at the same time

The design is under "Speculative: two tuners, scout and listener" below:
a scout that sweeps and never holds, a listener that plays, records and
follows calls, and a ranked candidate queue between them.

- [ ] **Two radios first, the RSPduo and an RTL-SDR.** The RSPduo keeps
      its full 8 MS/s single-tuner sweep as the scout; the RTL-SDR
      listens. Dual-tuner mode on the RSPduo alone (about 2 MHz per tuner,
      still to confirm against the API and SoapySDRPlay3) comes after.
- [ ] **A two-receiver model in the simulator**, so the scheduling and the
      queue are tested without a radio.
- [ ] **Processor budget.** Listening costs about 22 ms per 50 ms block,
      44% of one core per channel. Each extra listening channel probably
      needs its own process; measure before deciding.
- [ ] **Estimate before building**: replay Heard logs, with their start
      times and durations, through a model of one and two receivers and
      count what each would have caught. First estimate, from the
      2026-12-23/24 overnight run: one receiver was held on a stop 82% of
      the time and free in time for 35% of 2 s transmissions; a listener
      held only by voice stops would be free for 93%. Releasing the
      trunked control channels alone, on one receiver, gives up to 76%.
      A scheduled repeater identifier measured the same thing directly:
      9 of 22 caught whole, every miss during a hold that gave no voice
      (`tools/check_ids.py`). To repeat on more nights before building.

#### 8.2 A raw-signal path for simulcast

Some large systems transmit the same signal from several sites on one
frequency at once. A receiver within range of two sites hears both,
slightly offset in time, and a digital decoder working from FM
discriminator output can garble or drop the audio even at full signal
strength. The scanner hands dsd-neo the discriminator output today
(Phase 5), which discards amplitude; simulcast-tolerant demodulation
needs the raw I/Q, and P25 Phase 2 uses a related modulation. This
matters only where simulcast systems are on the air, so it is an
option, not a change to the default path.

- [ ] **dsd-neo drives the listener radio itself** (`-i soapy`, Phase 5),
      as a mode beside the PCM path.
- [ ] Confirm dsd-neo's simulcast-tolerant demodulation (CQPSK, for
      linear simulcast modulation) and how it is selected.
- [ ] **Compare the two paths on the same transmissions**, counting
      decode errors and calls lost, on a system known to be simulcast.
- [ ] P25 Phase 2 voice through the raw-signal path.

#### 8.3 Trunking proven on the air

Extends "Before a public release", items 4 and 5.

- [ ] P25 calls followed across many days and more than one system.
- [ ] DMR trunk following that decodes grants and voice.
- [ ] P25 Phase 2 voice on the air.
- [ ] **Published figures** for each: calls caught, calls missed, and
      time to first audio. Heard records the parts since 2026-12-24
      (`sweep_s`, `admitted_s`, `first_voice_s`, P25 header or late
      entry); the scanner joined 59% of P25 transmissions late on the night
      before they were added, counted from dsd-neo's log.

#### 8.4 Scanner features users expect

In this order. Each is a feature to have, beside discovery.

1. [ ] **Instant replay**: the last transmissions' audio, a Replay button
       and key (Phase 4).
2. [ ] **DCS** detection and squelch, per pick (Phase 4).
3. [ ] **Talkgroup priority and names**: a talkgroup marked priority
       takes over as a priority pick does; names shown in the Now panel
       and Heard.
4. [ ] **Weather alerts**: NOAA Weather Radio's SAME header and 1050 Hz
       alert tone, decoded, with an alert that sounds whatever is
       playing.
5. [ ] **Fire tone-out**: two-tone sequential paging, detected and
       logged, with an optional alert per tone pair.
6. [ ] **CHIRP CSV import and export**, for picks (Phase 6).

- [ ] **Optional name import.** The operator's own channel and talkgroup
      names, loaded from a file, label what is heard. The same import can
      name DMR callers: every DMR call already carries the caller's radio
      ID, and amateur IDs map to callsigns through the public RadioID
      list, loaded from the operator's own copy. Observation stays
      the source of what is scanned (Decisions, "Identity"); names only
      annotate it.

#### 8.5 Reliability

Each is already an open item; listed here so they are done alongside the
features above.

- [ ] Audio gaps under load (Live runs, 2026-12-22). On 2026-12-23/24
      the gaps changed after a restart: none for 2 h 15 min, then fewer
      per hour but about six times longer (median longest pause 669 ms
      against 100 ms), nearly all queue drops, mostly on short
      noise-squelch stops. Saving Heard (40 ms) and the activity map
      (115 ms) do not account for it. Each gap line now names the
      slowest timed parts of the worst pause and the time unaccounted
      (2026-12-24, `long-runs`); the next run should say where it goes.
- [x] **Holds that give no voice** (built 2026-12-24 on `hold-policy`;
      judged on the air 2026-12-24 against `long-runs`, 4 h 20 min each:
      mean time per stop with no voice 7.13 s to 6.42 s on the same mix
      of stops, P25 control channels 20.0 s to 14.7 s, NXDN-and-dPMR
      false syncs 8.9 s to 5.9 s, DMR control-channel visits 101 to 9 per
      hour; missed analog voice the same in both arms by ear). From the 2026-12-23/24
      overnight run: the P25 control-channel grace cut from 30 s to 10 s
      (8 of 11 grants came in the first 10 s), DMR control channels with
      no voice passed over for 30 minutes (3 short calls in 1,034 stops),
      and NXDN with dPMR alone, no voice by 4 s, released as a likely
      false sync (none of 501 such stops carried voice). Judge by the
      share of a scheduled repeater ID caught (9 of 22 before) and by
      followed P25 calls with voice (7 before). Also: a stop whose calls
      are all encrypted, with nothing clear played, moves on at once (21
      such stops held 9 to 68 s each that night).
- [x] **Other sound released voice** (found 2026-12-24 from a listening
      review, fixed on `long-runs`): set to Pass over, it ended 51 of a
      night's 75 analog voice stops after a median of about 5 s, each
      after a window had already scored speech, because the pauses
      between words and the hiss under them score neither. It no longer
      fires on a stop that has scored speech.
- [ ] A steady AM signal holding "Until the signal stops" (Live runs,
      2026-12-22).
- [ ] CTCSS leaking into the audio on the high tones (Open items).
- [ ] Recovery from a real radio fault ("Before a public release", 1).
- [ ] **A week-long unattended run**, after the overnight runs.
- [x] **Bounded logs** (found and built 2026-12-24, simulator-tested): `dsd-neo.log` in the state
      folder reached 150 MB in two days and grows for as long as the
      decoder runs, since dsd-neo writes to it directly and is started
      once per session. `server.log` is appended to on every start and
      never trimmed. Both need a size limit with one kept older copy.
      dsd-neo's log is also read back for access codes (`trunk.py`, from
      the offset where the stop began), so rotating it must keep that
      reading correct. Built: `paths.rotate` at 100 MB in `Digital.begin`
      (dsd-neo restarts per stop, so before the new one opens the log and
      before the stop's offset) and 10 MB for `server.log` at launch, one
      `.1` copy each. A single stop lasting hours still grows past it.

- [ ] **Memory and disk over a run.** No run has sampled memory. Every
      10 minutes, append the server's and dsd-neo's resident memory,
      each data folder's size and the stop count to the run record, so
      growth can be read per hour and per stop.
- [ ] **A cap on recordings.** Logs are bounded; recordings are not
      (17 to 27 MB per hour on 2026-12-24, 614 MB in a day). A limit by
      total size or age, oldest first, with Heard's entries keeping their
      labels.
- [ ] **Rotation under way.** The dsd-neo log has only been seen rotating
      at startup. A test with a 10 MB limit would rotate several times an
      hour and show whether reading access codes back survives it.
- [ ] **Missed digital voice.** Listening cannot find it (a digital stop's
      recording is the undecoded signal). Count, from dsd-neo's log, stops
      that synced voice frames but decoded none, per kind of stop.

#### 8.5a Holds that learn within a session (from 2026-12-24)

Fixed rules cut the time on stops with no voice; a fixed skip list would
cut more (on 2026-12-24, 11 digital frequencies that never gave voice in
20 hours took a quarter of the remaining no-voice time). These rules learn
the same thing during a session, so they work in a place with no list.
Ordered by expected payoff.

- [ ] **Doubling skips for digital frequencies that never give voice.** A
      synced digital stop with no voice is passed over a flat 60 s
      (`DIGITAL_IDLE_SKIP_S`); only noise rejects double. Double it per
      no-voice stop in a row on the same frequency, up to 30 minutes,
      reset by voice.
- [ ] **A control channel whose grants lead only to encryption is passed
      over for a while.** After several followed grants in a row that
      were all encrypted, or several visits with no clear call, pass over
      that control channel for 30 minutes, then look again. On
      2026-12-24 one P25 system gave copyable calls in the afternoon
      (14 of 15 trunked calls copyable, median 17.5 s) and almost only
      encrypted grants in the evening (1 clear call in 138 visits), so a
      learned rule keeps the first and drops the second.
- [ ] **Talkgroups learned as encrypted.** A talkgroup encrypted several
      times and never clear is not followed for the rest of the session,
      and its grants count as no call so the control-channel hold can
      end. A program's talkgroup skip mutes a talkgroup but does not end
      the hold.
- [ ] **P25 control-channel backoff.** Only 12 to 14% of control-channel
      visits led to a followed grant, at 15 to 20 s a visit. Double the
      pass-over after each visit with no grant, reset by a grant.
- [ ] **Run both orders at the same hours** before judging a hold rule by
      voice found: the 2026-12-24 comparison ran the new rules only in
      the evening, when voice traffic is higher.

#### 8.6 Easier to set up and support

- [ ] **A setup wizard** on first start: the radio, the antenna's bands,
      and a preset.
- [ ] **Presets** that set the scan mode, stop order, hold and signal
      chain together: **Survey** (wide, quick stops, the chain passing
      over the most), **Balanced** (today's defaults), **Investigate**
      (long holds, every check set to Play and classify).
- [ ] **A ready-made Raspberry Pi 5 image** with the scanner, the drivers
      and the desktop entry.
- [ ] **Test reports for more radios** (Phase 3).
- [ ] **A route for outside contributors**: issue templates, a test
      report form, and a decision on contributions beyond prior
      arrangement (`CONTRIBUTING.md`).

### Phase 7: the program as a memory bank (designed 2026-12-23)

Decided with the user on 2026-12-23. Built and verified in this repository
before the docs, articles and screenshots are updated and before the fresh
public repository is made.

**Discovery detects and records; the program listens for what it names.**
A discovery scan stops on anything and records what it can identify about
each stop in Heard: tone, access code (with its source), protocol and
talkgroups. A program is a bank of memories, built by hand or sent over
from Heard. Discovery never filters by code or talkgroup.

**Picks and skips with conditions** (format version 2,
`docs/program-format.md`). A pick includes and a skip excludes. Each may
carry conditions, each absent meaning *any*:

| Condition | Pick | Skip |
|---|---|---|
| Digital mode | P25, DMR, YSF, DSTAR, NXDN, dPMR, M17 (with `analog` for mixed channels) | that mode only |
| CTCSS tone | that tone only (analog) | that tone only |
| Access code | P25 NAC, DMR color code, NXDN RAN | that code only |
| Talkgroups | those calls play, others muted | those calls muted, the channel plays |

A pick is named by (frequency, tone, code); a skip by (frequency, digital
mode, tone, code). A skip with no conditions passes the frequency over and
removes its picks. A version 1 file reads unchanged: its skips have no
conditions.

**Matching: block wins.** A stop plays when at least one pick matches and
no skip does. A frequency inside one of the program's groups with no pick
on it counts as picked with no conditions. The rule is the same as
dsd-neo's own filters (block wins, every dimension must pass), so a
program means the same thing to both.

**Staged decisions.** What identifies a stop arrives over time: the CTCSS
tone within 1.5 s, the protocol and access code with dsd-neo's sync, a
talkgroup when a call starts. `program.decide` enumerates every value the
unknowns could still take and decides as soon as all of them give the
same verdict; at the deadline (1.5 s for a tone, 3 s for a code) an
unknown counts as absent. Audio is held back until the stop plays.

**Division of labor on a digital stop.** The scanner decides the channel;
dsd-neo decides the calls. `program.dsd_policy` gives dsd-neo what it can
enforce exactly: receive filters (`--nac-allow`/`--nac-block`, `--dcc-*`,
`--ran-*`) and a talkgroup list (`-G`, A rows for picked talkgroups, B
rows for skipped ones). When every digital pick on the frequency lists its
talkgroups, a `*` B row and `-W` make a trunked system follow only those.
What it cannot express (a skipped talkgroup tied to one code) the scanner
checks per call and mutes. With talkgroups in the rule, audio stays muted
between calls and opens only for a call that passes.

**Where identity comes from.**
- CTCSS: the tone detector (tones.py). DCS: not detected yet.
- Access codes: dsd-neo's log on every synced frame (P25 `NAC/CC`, DMR
  `Color Code`, NXDN `RAN`), and its API's `receive_kind`/`receive_value`
  during calls. Heard shows which source each came from. Reading the log
  switches itself off after three failures; the API carries on.
- Talkgroups: the API's call records.

**Heard.** *Group by channel* keys on (frequency, tone or access code). A
channel's right-click menu adds it (with its tone or code), adds the
frequency for anything there, excludes the tone or code, or skips the
frequency. A digital stop's menu adds or excludes each talkgroup decoded
on it.

**Non-amateur identifiers** (NACs, color codes, talkgroups of public
safety or business systems) are kept in the operator's own Heard and
programs. Docs, tests and examples use made-up values.

**Order of work.**
1. Record the access code in Heard; add it to the Group-by-channel key.
   **Built and seen on the air 2026-12-23**: P25 NAC and DMR color code
   confirmed; NXDN RAN not yet seen.
2. Format version 2, the matching engine with staged decisions, the
   Program tab editor (code and talkgroup columns, skip conditions), and
   Heard's add and exclude items. **Built 2026-12-23; simulator-tested and
   page-checked, not yet run on the air.**
3. Talkgroup include and exclude, conventional (mute) and trunked (follow
   only matching, through dsd-neo's group list). **Built 2026-12-23;
   simulator-tested, not yet run on the air.**
4. DCS detection.

The engine has table tests in `tests/test_program.py` (block wins, staged
waits, per-call talkgroups, the dsd-neo policy) and scanner tests against
a fake dsd-neo that reports codes and talkgroups.

### Phase 6: scanner programs (built 2026-12-22, simulator-tested)

Reusable, curated scanner configurations, apart from Heard (what
happened) and the skip list (operator decisions); see
`docs/design-principles.md`.

No canonical scanner program format exists across scanners; CHIRP's CSV
is the nearest shared interchange, and covers memory channels only.
The program is its own JSON format, `sdrscannerpy-program` version 1,
specified in `docs/program-format.md` with `docs/program.schema.json`.

- [x] Versioned, human-readable JSON format with validation on load;
      unknown fields are kept through a load and an export.
- [x] Build a program from Heard and the skip list by choice: a
      right-click on a Heard or Skip list row adds a pick (mode, group,
      tone and evidence from Heard, marked *observed*) or a program skip.
      Editing the mode marks a pick *set*.
- [x] Load, export, and edit outside the application. One working copy
      (`program.json` in the state folder, saved on every edit); several
      programs are kept as files and loaded by hand. No schedules.
- [x] Scan a program: its picks in their own modes, its groups, passing
      its skips; the checked groups and discovery wait. Remembered.
- [x] Importing a program never rewrites Heard; editing Heard never
      changes a program unless chosen.
- [ ] Scan preferences in the program (hold mode, squelch); the format
      keeps unknown fields, so a `settings` object can be added in
      version 1; nothing writes or reads one yet.
- [ ] CHIRP CSV import and export, for picks only.
- [ ] Stale picks (nothing heard in N days) and suggested picks (busy
      frequencies in Heard not yet in the program).
- [x] Scan a program on the air (2026-12-22, both radios; below).
- [ ] A System Fusion repeater in automatic mode on the air: the
      digital-to-analog return is simulator-tested only.

### Live runs, 2026-12-22 (both radios, every action)

Scripted through the page's own commands, phases of 4 to 5 minutes:
defaults; every check set to Decode with recording; skip-list actions,
the speech filter and no discovery; a program built from those phases;
then one set of digital picks with their mode known and again on auto.
Data kept in `~/sdrscannerpy-livetest-2026-12-22/`, apart from the
operator's own. No radio errors, no reopen; both servers closed their
radio on SIGTERM.

| Digital picks, both radios | Mode known | Auto |
|---|---|---|
| Stop to dsd-neo, median | 0.0 s | 0.55 s |
| dsd-neo's first sync after hand-off, median | 0.77 to 0.9 s | 0.8 to 0.9 s |
| Stops synced | 33 of 33 | 37 of 37 |

Found:

- [ ] **A steady AM signal holds "Until the signal stops" forever.** The
      RSPduo sat 300 s on 134.000 MHz, white noise 15 dB up: AM has no
      noise squelch, the static check is NFM only, and the steady-carrier
      rule wants silence. Options: the static check on AM too, or a cap.
- [ ] **Audio gaps under load.** With recording, the classifier or
      dsd-neo running during a stop, the reader's queue overflowed: 43
      gap reports on the RSPduo (33 on one channel, 373 blocks dropped),
      2 on the RTL-SDR; a few single 700 to 800 ms gaps, plausibly YAMNet
      loading on first use (not established). Measure the loop's time per
      block with each of them on.
- [ ] **The P25 check flags DMR.** Of 24 stops on frequencies it called
      P25, dsd-neo decoded 20 as DMR: both are four-level FSK at 4800
      symbols/s. Harmless when decoding (`-ft` takes both); the Heard
      wording and a pick built from a P25 rejection should say "four-level
      FSK digital" until dsd-neo names it.
- [x] **A pick took a CTCSS tone from one reading** (250.3 Hz once, on a
      round-MHz spur) and then stopped only on it. Fixed: a tone is taken
      only when the same one was read on two or more played stops and on
      most of those that read one.
- [ ] **Two or more stops is a weak rule for picks.** Nine of 15 automatic
      picks on the RSPduo were AM airband frequencies on round MHz values,
      most likely local interference. Suggested picks (above) should want
      voice or decoded digital, not only repeated stops.
- [ ] Program mode is remembered across restarts; a script that wants
      discovery after a program run has to switch it off.

### Overnight run, 2026-12-22 (done)

10 h 9 min unattended, 4,668 stops, same groups and settings as the
night run, with strong noise-squelch rejects handed to dsd-neo first. No
radio errors and no reopen; Heard stayed under its 5,000-entry cap.

| Stops | Count | Minutes | Share |
|---|---|---|---|
| Digital: trunked control channels | 1,518 | 287.2 | 52% |
| Digital: other | 878 | 111.7 | 20% |
| Digital: past the noise squelch, synced | 443 | 53.7 | 10% |
| Digital: past the noise squelch, no sync | 583 | 37.2 | 7% |
| Analog stops, voice and other | 125 | 39.6 | 7% |
| Noise squelch, static check, static after a signal | 1,121 | 22.5 | 4% |

- **89 decoded digital calls recorded** (135 s): P25 conventional on
  several network access codes, DMR on several color codes and
  talkgroups, and **trunked P25 voice followed from a control channel
  four times** (7 calls). Not yet checked by ear.
- **The hand-over past the noise squelch carried 63 of the 89 calls**,
  for 91 minutes of receiver time (37 of them on stops with no sync).
- **Digital took 89% of the receiver's time**; one P25 control channel
  alone took 151 minutes. The control-channel time cap is now the most
  valuable open item for discovery.
- **Audio gaps at every digital stop** (about 200 terminal lines, all
  queue drops, pauses up to 998 ms): `Digital.begin()` waited up to 1 s
  for the previous dsd-neo to exit, inside the radio loop. Fixed the same
  day (below).
- `voice_protocol` was empty on 51 of 63 digital-voice stops, so Heard
  showed "voice digital" without the mode.

### Night run, 2026-12-21 (done)

67 min (22:14 to 23:24 local), 711 stops, all eight VHF/UHF groups on
tuner 2's whip, experimental on: signal checks, decoding and recording.
No radio errors; the terminal showed only the startup lines.

| Stops | Count | Minutes |
|---|---|---|
| Digital (handed to dsd-neo) | 334 | 57.0 |
| of which trunked control channels | 212 | 41.6 |
| Noise squelch rejects | 302 | 3.5 |
| Static check rejects | 39 | 1.3 |
| Analog voice | 14 | |

- **Noise escalation works.** 302 noise rejects cost 3.5 min, against
  360 costing 25 min on the evening run: doubling skips stopped the same
  channels being revisited.
- **Digital took 85% of the receiver's time**, trunked control channels
  alone 62%. This is the receiver-time problem of the design principles
  made concrete: next steps are a limit on control-channel time per
  system and remembering a control channel that gave no grants.
- **First decoded digital voice recorded**: one DMR call, 5.3 s, judged
  "solid, clear voice" by ear. Heard linked the call file and the stop
  recording correctly.
- **Listening review**, 48 recordings labeled by the author:
  - decoded call: 1 of 1 clear voice;
  - speech-scored stops: 15 of 15 voice;
  - "static after the signal": 2 of 2 static;
  - static check: 19 of 19 contained nothing worth playing (16 plain
    hiss, 2 faint digital buzz under hiss, 1 faint modulated tone under
    hiss); the evening run's three voice misses did not recur with
    `STEADY_DB` 1.5;
  - unscored stops: 1 voice fragment (a single phoneme), a repeating
    roger beep (the same channel as the evening run), two CW
    identifications (a repeater ID ending `/R` and a machine-keyed ID at
    about 30 WPM, both copied by ear), and two keyed carriers with no
    speech;
  - digital buzz: 3 of 3, distinguishable by ear by pitch.
- **CTCSS leaks into the audio.** The author heard a 200 to 400 Hz tone
  under voice on two channels whose tones read 192.8 and 179.9 Hz. The
  voice band-pass is a 4th-order Butterworth from 300 Hz, which passes
  179.9 Hz at only -20 dB, 192.8 Hz at -17.5 dB, 241.8 Hz at -9.3 dB and
  254.1 Hz at -7.6 dB. Fix in the open items.

### Evening run, 2026-12-21 (done)

2 h 8 min, 674 stops, `--experimental`, the first run of the static and
non-P25 digital checks (Phase 4b), decode digital on, hold *Until it
stops or s seconds* at 60 s, Hang 3 s. No radio errors: the device
reopen was not needed and is still untried on the radio.

| Outcome | Stops | Time |
|---|---|---|
| Digital (dsd-neo) | 244 | 93 min |
| Noise squelch rejects | 360 | 25 min |
| Analog played | 25 | 8 min |
| Static check | 45 | 1.6 min |

- Static fell from 75% of stopped time (afternoon) to 1.6 minutes. The
  user's review of the 19 static rejects: 16 static, 3 voice. Two were
  voice followed by a repeater's squelch tail, which the check called
  static after the voice had played; one, a voice under static at a
  level spread of 1.95 dB, was rejected unheard. Fixed: static after a
  signal ends the stop as if quiet, and the steady limit is 1.5 dB.
- All 23 stops the classifier called speech were voice (public-service
  dispatch, an amateur net, GMRS). One stop of a roger beep repeating
  for 39 s read a level spread of 12.6 dB: spread alone cannot call
  voice, so without the classifier Heard says *possible voice*.
- The digital check sent three NXDN48 channels to dsd-neo 42 times:
  none played, none gave voice; their frames are mostly data.
- Four trunked DMR control channels took 69 minutes: the 30 s
  control-channel grace on every visit, and dsd-neo decoded no call
  grant from them. The long grace is now P25 only.
- Five channels were rejected by the noise squelch about 35 times each,
  once a minute: the pass-over now doubles per rejection in a row.
- Decoded digital voice went to the speaker only. dsd-neo now saves each
  call (Phase 5).

### Annotation run, 2026-12-21 afternoon (done, ended early)

Purpose: data for the static rule and the digital hold, matched against the
user's annotations of Heard and the skip list. Started 14:21 local
(19:21 UTC) with `sdrscannerpy --experimental`, after the dsd-neo
restart fix.

Starting state, written directly to the state files with the scanner
stopped:

- Heard emptied; skip list the 21 built-in entries only (clock harmonics,
  144.385 carrier, 144.39 APRS); `dsd-neo.log` emptied. The earlier files
  were backed up first.
- Settings: Noise squelch on, Use skip list on, Skip P25 off, Decode
  digital and trunking on, Signal check action *Don't stop*, timed hold
  10 s, Hang 3 s, Temporary skip 3 min, no tone filters, Speech and Music
  filters off. Bands: 2 m, 2 m SSB, 70 cm, 70 cm SSB, FRS/GMRS, MURS, UHF,
  VHF high.
- A stop the noise squelch rejects is still written to Heard, marked
  `rejected`, with its noise_db and peak; so the checks being on loses no
  data. YAMNet scores and top three classes are recorded on every kept
  stop whether or not the Speech/Music filters are on.

Changes during the run (each Heard entry records `seconds`, so the run
splits cleanly):

| Local time | UTC | Change |
|---|---|---|
| 14:21 | 19:21 | Start, 10 s hold |
| 14:30:45 | 19:30:45 | Hold raised to 30 s (first 30 s stop: 448.5125) |
| 14:38:21 | 19:38:21 | *Record held audio* on (first file: 436.2250) |

First pass (36 frequencies in about 6 minutes, none stopped more than
twice; findings carried into Phase 4b and Phase 5): 25 of 42 kept analog
stops static by the classifier; every digital stop with its own control
channel and nothing followed from another system; no digital voice
decoded at 10 s.

Recordings and how they join Heard:

- WAVs in `~/.local/state/sdrscannerpy/recordings/`, 25 kHz mono 16-bit
  (about 50 kB/s; at most about 180 MB an hour at 30 s holds).
- File name: UTC start of the stop, frequency, mode, e.g.
  `20261221T193821Z_436.2250MHz_NFM.wav`.
- `recordings/index.csv`, a row per file when the stop ends: file, mhz,
  group, mode, seconds, peak_db, voice, music, top, ended, label (empty).
- **Join on frequency and start second.** Heard's `utc` (and its `id`,
  `<utc>-<Hz>-<n>`) is the stop's start, the same second as the file
  name. Checked on the first file: `20261221T193821Z_436.2250MHz_NFM.wav`
  (29.6 s of audio, 30 s stop) is Heard
  `2026-12-21T19:38:21Z-436225000-95`.
- What is recorded: the audio that is played, from the moment the stop
  opens. Rejected stops hold their audio back and are never played, so
  their files are empty or absent. Digital stops record the FM
  discriminator's audio, not dsd-neo's decoded voice.
- A WAV is created when the stop begins and has no header until its first
  audio, so a file of 0 bytes is either a stop in progress or one that
  never played.

**It ended at 15:43, 82 minutes in, not 2 hours.** The SDRplay API service
crashed: libusb's isochronous transfers failed with ENOMEM, then a libusb
assertion aborted the service. systemd restarted it within 3 s, but the
scanner kept reading the dead stream and never reopened the radio (Phase 0
item below). The trigger was memory pressure: a container build started
on the same machine, already deep in swap. Heavy jobs and a radio run do
not share this machine.

Results (the full report, with frequencies, is in the author's private
notes):

- 260 stops (194 kept, 66 rejected) on 53 frequencies; 167 recordings.
- **Static took 75% of the stopped time**: 43.9 of 58.3 minutes. Speech
  was 1.1 minutes, four stops. Sixteen frequencies were static on nearly
  every visit, at noise_db 46 to 57, under the 58 threshold.
- **Two independent static tests agree on 88%** of the 85 recordings with
  audio: the classifier (noise-class weight at least 0.6, voice under
  0.05) and the audio itself (spectral flatness from 300 Hz to 3 kHz at
  least 0.6, and the spread of 100 ms frame levels under 1.0 dB). All ten
  disagreements are borderline; thresholds of 0.5 and 1.5 dB settle
  them. Static reads flatness 0.65 to 0.83 and spread 0.3 to 1.2 dB;
  steady toned carriers 0.42 to 0.56 and 0.1 to 0.5 dB; speech 0.54 to
  0.68 and 10 to 12 dB. Flatness alone overlaps speech and the spread
  alone overlaps carriers; together they separate all three.
- **False tones in static:** 13 static stops reported a CTCSS tone, most
  often 179.9 Hz on three unrelated channels, which sits on the third
  harmonic of 60 Hz.
- **The noise squelch's gray zone:** stops rejected at noise_db 58 to 61
  with weak peaks include two channels that carried a 100.0 Hz tone in an
  earlier run; probably real signals rejected. Rejected stops have no
  audio, so this run cannot settle it.
- **Digital:** 50 stops, every one reporting its own control channel (the
  restart fix holds). Each stayed the full timed hold (10 s, then 30 s);
  Heard's `seconds` counts open time, which for a stop with no voice is
  the 3 s grace. Voice decoded twice, on calls already on the channel:
  one encrypted, one clear. No call was followed from a control channel
  to completion.
- **Listening review** (the author, 18 recordings, `tools/review_recordings.py`):
  every recording the tests called static is static, impulse noise
  ("rain on a tent") included, and no reported tone on a static recording
  was audible. The audio test is right on 17 of 18 and the classifier rule
  on 14; the audio test's one miss is a digital signal at flatness 0.606,
  while every static recording read 0.67 or more, so **flatness 0.63**
  gets all 18. The classifier misses impulse noise (classed Explosion)
  and Cacophony-heavy static.
- **Steady "toned" signals were digital, most likely NXDN.** Five channels
  kept on nearly every pass with a CTCSS reading and no speech sound like
  "chunky clanging machine gun" digital; dsd-neo run offline on their
  WAVs syncs NXDN at 4800 baud in every one. Their tones came from the
  modulation. They got through because only P25 starts the digital
  hand-over (Phase 5 item) and the noise squelch read them under its
  threshold. Their audio signature, flatness 0.42 to 0.56 with almost no
  level spread, is a third class beside static and speech.
- **Recordings:** 155 of 167 joined Heard on frequency and start second;
  the other 12 are stamped one second later than Heard's `utc`. The join
  needs a one-second tolerance until the direct link exists.

RTL-SDR on conda-forge: `soapysdr-module-rtlsdr` (to confirm when the
device phase starts). The borrowed unit's measurements to take: settle
after a retune, usable width, DC spike width, a tuner gain, overflows at
2.4 MS/s.

## Roadmap

### Phase 0: shutdown and memory (done 2026-12-20)

- [x] Close the radio on SIGTERM and SIGHUP as well as Ctrl-C (closing
      the terminal sends SIGHUP); `test_server.py`.
- [x] Turn the radio off 10 s after the last page disconnects
      (`--idle-off`), server still up; a reload keeps it on.
- [x] One-hour simulator soak test (`test_soak.py`, `SCANNER_SOAK=1`).
      Run 2026-12-20: RSS+swap 165 MB at 5 min, 110-136 MB at 60, threads
      8 and fds 8 throughout, 287 stops.
- [x] README "Stopping, and memory": the `systemd-run` line, Ctrl-Z, the
      closed tab.
- [x] The same stops on the radio (2026-12-20): Ctrl-C closed the radio
      in 1.6 s, SIGHUP in 1.4 s, idle-off after 5 s with no page; the
      live tests watch the `sdrplay` journal and restarted cleanly run
      after run.
- [x] The page is served with `Cache-Control: no-cache`: the app window
      had shown a cached page from before the tone-squelch merge.
- [x] **Recover when the SDRplay service restarts** (built 2026-12-21,
      not yet seen on the radio). After `REOPEN_AFTER` (3) radio errors in
      a row the scanner closes the stream and device and opens them again
      (`SoapyRadio.reopen`), restoring rate, antenna and frequency; the
      stop in progress is logged to Heard ("radio error: ...") and its
      recording closed. Tested with a failing stand-in radio and a fake
      SoapySDR (`tests/test_signal_checks.py`). The page shows the error
      line and a "Radio reopened" notice. Background: on 2026-12-21 the
      service crashed and systemd restarted it in 3 s; the scanner then
      logged "readStream returned -1 for 2 s" every 2 s for an hour and
      never reopened the radio, and Ctrl-C reported "radio thread did not
      stop in 3 s". After a few consecutive read failures: close the
      stream and device, wait, reopen with the same settings, and resume
      the scan, showing "radio lost, reconnecting" on the page. Close the
      WAV and write the Heard entry of the stop in progress, so a crash
      does not leave a recording without an index row.

### Phase 1: repository (started 2026-12-20)

- [x] History extracted with `git filter-repo`; working copy and data
      copied over.
- [x] `LICENSE` (GPL-3.0), `CONTRIBUTING.md`, `.gitignore`,
      `environment.yaml`, `AGENTS.md` with `CLAUDE.md` linked.
- [x] GitHub repository created, private, remote `origin` set.
- [x] First commit and push of the extraction and the new files.
- [x] `python-scanner/` removed from `sdrplay-rspduo-fedora` and that
      repository's documents pointed here.
- [x] A single command, `sdrscannerpy` (Phase 2's `install_desktop.py`).
- [x] Reorganized into `sdrscannerpy/`, `tests/`, `tools/`, `docs/`;
      state outside the repository; README rewritten; FM radio moved to
      `sdrplay-rspduo-fedora/python/` (2026-12-20).
- [ ] Package with `pyproject.toml`, if pip installation is ever wanted;
      not needed for the command.

### Phase 2: desktop app (done 2026-12-20)

- [x] Launcher (`launcher.py`): start the server, wait until it listens,
      open a Chrome or Chromium app window with its own profile, wait for
      it, stop the server. Default browser when neither is installed.
- [x] `.desktop` file, icon and `sdrscannerpy` command
      (`install_desktop.py`, `--uninstall`); README "As a desktop app".
- [x] Window size and position kept by the profile.
- [x] `test_launcher.py` (stand-in browser, no window).
- [x] On the desktop: installed and launched from the menu by the author;
      `server.log` shows `radio: closed` after each window.
- [x] Merged into `main` (eb674a6).
- [x] `--experimental-classify` on the launcher itself (the space form of
      `--server-arg` fails for an argument starting with `--`).
- [ ] Whether GNOME on Wayland shows the SDRScannerPy icon in the dock
      or Chrome's (`--class` and `StartupWMClass` are X11 conventions).

### Phase 4: scanner features

- [x] Priority channel(s): checked every couple of seconds during a scan
      and a hold; a priority hit takes over. Built on `priority-scanning`
      (2026-12-23): program picks ticked Priority, *Discovery + priority*,
      takeover at the next pause or at once; on the air the same evening.
- [x] Tone squelch, CTCSS per frequency: merged (375b03c), tried on the
      radio and by the author. Heard and the readout keep the tone read
      most often.
- [ ] Check the radio's readings against RepeaterBook: 145.03 MHz
      (110.9 Hz, with two 107.2 readings) and 442.65 MHz (199.5 Hz, then
      P25).
- [ ] DCS; per-group tones in `bands.json` if wanted.
- [ ] Replay last transmission: keep the last N transmissions' audio,
      a Replay button and key.
- [ ] Activity strip: per-channel levels for the current slice, drawn
      thin above or below the readout.
- [ ] Possibly: several channels at once from one slice, each demodulated
      and mixed or listed (CPU budget: listening costs about 22 ms per
      50 ms block per channel now).

### Phase 4b: signal checks with their own actions

Static is most of what the scanner stops on. In the 2026-12-21 run, 25 of
42 kept analog stops (15 frequencies) were static, and the noise squelch
passes them: they read noise_db 46 to 56, below the 58 threshold, while
the stops it rejects read 58 to 67. The classifier names them plainly:
top two classes Noise and White noise at about 0.5 to 0.8 each, voice
0.00 to 0.02. Thresholds wait for the author's annotations of that run.

- [ ] **Static check** (experimental mode, needs YAMNet). Static when the
      noise-type classes (Noise, White noise, Static, Pink noise) dominate,
      voice under 0.05, music under 0.1, no steady tone, not digital.
      Decided after about 2 s (two classifier windows), not the full hold.
      Score the summed noise-class weight rather than requiring both top
      two classes: the strict form flags a VHF high band, a 70 cm and a UHF channel on
      one pass and not the next, when a third class such as Synthesizer
      takes second place.
- [ ] **Steady-tone guard.** The tone detector reports tones in noise
      (two UHF land mobile channels read 186.2 Hz and 179.9 Hz on one pass each;
      445.4375 reads 179.9 Hz every pass and classifies as noise). A tone
      exempts a stop from the static check only when it is strong and
      holds through the stop.
- [x] **Static check and non-P25 digital check, no model**
      (`audiofeat.py`, experimental buttons, built 2026-12-21). Over 2 s
      of open audio: spread under 2 dB is steady; steady with flatness
      at least 0.63 and noise_db at least 44 is static; steady, flatness
      0.3 to 0.63 and level at least -22 dBFS is digital buzz. Audio is
      held back until the first verdict, so neither is heard. Static:
      30 min pass-over (neighbors too) or the skip list after 3 in a
      row; digital: 10 min, or to dsd-neo with Decode digital on. Every
      NFM stop logs flatness, spread and rms_db in Heard. Two things the
      simulator showed: P25 audio reads flatness 0.67 (as flat as static;
      the noise_db condition is what keeps it out), and a steady test
      tone reads 0.0 (left alone by the 0.3 floor). The simulator's NXDN
      does not resemble the real audio (0.05 to 0.23), so the digital
      check's scanner tests force the verdict. The thresholds are fitted
      to the 18 recordings they are scored on: the next run tests them.
      The YAMNet static check below is now optional.
- [x] **Spectral flatness and level spread** of the demodulated audio,
      logged in Heard. Tested offline on the 2026-12-21 recordings
      (Annotation run, above): flatness at least 0.63 with a 100 ms frame
      level spread under 1.5 dB marks static. Against the author's
      listening review it is right on 18 of 18 recordings, the classifier
      rule on 14. Neither needs YAMNet, so
      the static check can work outside experimental mode (it is behind
      `--experimental` for now, like the other new checks).
- [x] **An action per check** (built 2026-12-22, simulator-tested). The
      Signal chain panel in Settings lists every check in the order a
      stop meets it (skip list, noise squelch, P25, tone filters, static,
      non-P25 digital, steady carrier, speech and music, decoder), each
      with its switch and its own action: Pass over, Add to skip list,
      or Decode where dsd-neo can take it. `--experimental` is gone: the
      server loads YAMNet and dsd-neo whenever they are installed, and
      YAMNet's runtime loads only when Speech, Music or recording is on.
      Built as two actions plus Decode, not the three-way design below:
      *Don't stop* and *Temporary skip* are the same pass-over with
      different times, and each check keeps its own time. The design as
      first written:

  | Action | Effect | Checked again |
  |---|---|---|
  | Don't stop | Moves on without playing audio | Next pass |
  | Temporary skip | Moves on, skipped for N minutes | When the time runs out |
  | Add to skip list | Moves on, listed with the reason | When removed |

  Don't stop leaves the frequency in the scan: static is passed over,
  and speech, a tone or another class on the next pass stops and
  plays. Temporary skip keeps it out of the scan for the Temporary
  skip slider's time (1 to 120 minutes, one slider for every check).

  Defaults:

  | Check | Default | Reason |
  |---|---|---|
  | Noise squelch | Don't stop | Readings vary pass to pass |
  | Static | Temporary skip, about 30 min | Steady over minutes, can change within an hour |
  | Steady carrier | Temporary skip | Birdies and idle carriers return |
  | Tone filter | Don't stop | About who is talking, not the frequency |
  | Skip P25 | Add to skip list | A P25 system stays P25 |
  | Speech/Music filter | Don't stop | The next pass may carry speech |

- [ ] **Listing needs repeated evidence.** Done for the static and
      digital checks (`CHECK_STRIKES` = 3, in memory per run). Add to skip list acts only
      after the check has fired on about three passes in a row with no
      voice or steady tone on any of them, so one look cannot remove a
      working channel. Skip P25 is the exception: one clear P25 decode is
      enough.
- [ ] **Where a skip came from.** Temporary skips from a check show in
      the Temporary section with the *auto* badge, the check's name and
      the time left; listings carry the check's name and its scores. A
      rejected Heard entry records the action taken in one word.
- [x] Decode digital and trunking keeps precedence: now the P25 check's
      own Decode action, one setting instead of two.
- [ ] **Link recordings to Heard directly.** Done 2026-12-21 except
      playing from the Heard row: Heard's `recording` names the WAV,
      `index.csv` has `heard_id` and the audio measures, and held-back
      audio of rejected stops is recorded. Originally: `Experiment.end` already
      receives the Heard entry: write the WAV's name into it
      (`recording`), add Heard's `id` as a column in `index.csv`, and let
      the Heard row play its recording. Today the join is by frequency and
      start second. Record rejected stops too, held-back audio included,
      when recording is on: they are the false rejects the static rule
      has to avoid, and today they leave no audio.
- [x] **Choose the recordings folder** (built 2026-12-21, the text-field
      form). Experimental box: *Recordings folder*, a path field with Set.
      Created if missing, checked writable (a notice and no change
      otherwise), saved as `recordings_dir`, used from the next stop for
      held audio and, in its `digital/` folder, dsd-neo's calls. A
      recording and its index row stay in the folder they began in.
      `tools/review_recordings.py` reads the folder from the settings.
      Still wanted, from the original design below: a native folder
      dialog, and `--recordings-dir` on the server and launcher.
      Original design:
  - Page: the current folder shown beside *Record held audio*, with a
    *Change folder* button. A browser page cannot hand the server a real
    path (`showDirectoryPicker` returns a handle, not a path), so the
    server, which runs on the same desktop, opens the native folder
    dialog through the XDG desktop portal (`org.freedesktop.portal.
    FileChooser`, directory mode), falling back to `zenity
    --file-selection --directory`, and returns the path to the page.
  - Saved in settings (`rec_dir`), checked writable before use; an
    unwritable or missing folder turns recording off with a message
    rather than failing mid-stop.
  - `--recordings-dir` on the server and launcher, overriding the saved
    choice, for headless use.
  - Changing it takes effect from the next stop; `index.csv` lives in
    whichever folder is current, so each folder stays self-describing.

- [x] **One set of actions for every check (2026-12-22).** *Play and
      classify* (keep playing; the verdict goes in the stop's Heard entry
      as `checks`), *Pass over* (the check's own time), *Temporary skip*
      (the slider's time when it fires), *Add to skip list*, and *Try the
      decoder* on noise squelch, P25 and non-P25 digital. The Decoder row
      has its own switch; off, Try the decoder plays and classifies, and
      program picks are not handed to dsd-neo. YAMNet is three exclude
      checks, Speech, Music and Other sound (neither at 0.3), each with
      its own actions; the old include-style "want" setting is read as
      the classes it did not want. Temporary skips count down while the
      radio runs (default) or always. The page gained the activity strip
      under the frequency, a tone-filter form on the chain, Ctrl-click
      help into an Info controls reference, and an Info section on the
      radio's bandwidth and sampling. Simulator and browser tested; not
      yet run on a radio.
- [ ] **Play and classify on a live run.** Every check set to Play and
      classify for an hour on each radio, then Heard read for what each
      would have dropped: the cheapest way to measure the checks against
      what was actually there.

### Phase 5: trunking (started 2026-12-20)

- [x] Dependency chosen: **dsd-neo** (github.com/arancormonk/dsd-neo,
      GPL-3.0, v2.14.1 of 2026-12-06, actively maintained), a fork of
      DSD-FME: P25 Phase 1 and 2, DMR, NXDN and more, trunk following.
      The lightest of the candidates: one 16 MB portable AppImage
      (x86_64 and aarch64), nothing to build. The other decoders
      considered need a Java runtime or GNU Radio and are far heavier.
- [x] Integration shape: the scanner keeps the radio. dsd-neo is the
      client of two small servers in the scanner, through its standard
      network inputs: raw PCM (s16le mono, 48 kHz by default, `-s`) of the held
      channel's discriminator on TCP 7355 (`-i tcp`), and rigctl on TCP
      4532 (`-U 4532`), where it sends only `F <hz>`, `f`, `M <mode>
      <bw>` (NFM, then FM) and `m`, expecting `RPRT 0`, a frequency, or
      mode and passband on two lines. Calls, talkgroups and radio IDs
      come back over its NDJSON API (`--api <port>`); decoded voice over
      UDP (`-o udp`, 8 kHz s16le, stereo by default) to play in the page.
- [x] `trunk.py`: the rigctl and PCM servers, the discriminator tap
      (from `ChannelDemod.bb`, before the 300 Hz high-pass, resampled
      25 to 48 kHz with `resample.py`), the voice receiver
      and the read-only API client for calls and site identity
      (`tests/test_trunk.py`, 6 pass).
- [x] `tools/fetch_dsd_neo.sh`: downloads v2.14.1 to
      `sdrscannerpy/bin/dsd-neo` and checks the SHA-256 against the
      release digests. It runs on Fedora 45 with no FUSE setup
      (checked 2026-12-20). It has no `--version` flag; an unknown
      option prints the usage. It can also open the radio itself
      (`-i soapy`), which is the fallback if the PCM path proves
      troublesome, at the cost of the scanner giving up the radio.
- [x] `--experimental` (server and launcher) with a page button,
      *Decode digital and trunking* (2026-12-21). P25 found with it lit
      goes to dsd-neo (`trunk.Digital`, started on first use) instead
      of the 10-minute skip; its rigctl retunes move the hold
      (`Scanner._retune`). The hold rules stay in charge: open while
      decoded voice arrives, plus a 3 s grace (30 s once a control
      channel is known and no voice has come); on release the system is
      left like a timed hold's, or 60 s with no voice. Talkgroups show
      in Now and Heard. Tested on the simulator with a stand-in
      (`tests/test_scanner.py`, `tests/test_trunk.py`); the real binary
      has not decoded anything yet.
- [ ] Only P25 is recognized by `quality.py`; DMR and NXDN read as
      noise to the noise squelch. The non-P25 digital check (Phase 4b)
      now hands a steady digital buzz to dsd-neo (`-fa` includes NXDN
      and DMR) with Decode digital on; not yet tried on the radio. A
      discriminator-side NXDN check in `quality.py` is still possible.
      The 2026-12-21 run shows the cost: five NXDN channels played as
      30 s of digital buzz on every pass, their CTCSS readings false.
      Low flatness with near-zero level spread marks them in the audio.
- [x] First radio runs (2026-12-21). dsd-neo identifies a trunked DMR
      system (Connect Plus) on four UHF channels, a trunked P25 Phase 1
      system on a VHF channel, and P25 Phase 2, NXDN and dPMR elsewhere.
      Voice decoded on one DMR channel and one P25 channel, some calls
      encrypted. Heard records protocol, trunked, control and
      followed channels, voice, encryption and talkgroups per stop.
- [x] Trunk state leaked between stops: one long-running dsd-neo kept
      following the first system's control channel and pulled later
      digital stops on other systems to the first system's channels,
      mixing two systems in one Heard entry. `Digital.begin` now starts a fresh
      dsd-neo for every digital stop (`tests/test_trunk.py`). The second
      run shows every digital stop with its own control channel and
      nothing followed from elsewhere.
- [ ] No voice yet from a call followed off a control channel. dsd-neo
      receives the channel identifiers within a few seconds of starting
      ("missing iden params; refusing tune" appears only in those first
      seconds) and then computes call frequencies; in the 2026-12-21
      runs, stops of 10 s and 30 s caught no clear call to follow. Both
      decoded calls were already on the channel when the scanner
      arrived. Heard's `seconds` counts open time, not the stop's length:
      wanted, the stop's length logged beside it.
      `DIGITAL_CC_GRACE_S` (30 s once dsd-neo names a control channel and
      no voice has come) keeps a quiet control channel 30 s under the
      quiet-based holds, which otherwise release it at 3 s plus Hang;
      *Until it stops or s seconds* then gives analog channels the short
      Hang and control channels time for a grant. Further ways forward:
  - a separate, longer hold for digital stops (about 30 s, or until
    voice arrives), so analog and static stops keep the short hold;
  - one dsd-neo per control channel, reused when the scanner returns to
    that frequency, so the channel map survives without systems bleeding
    into each other.
- [x] **Record decoded digital voice** (built 2026-12-21, not yet on the
      radio). With Record held audio on, dsd-neo saves each decoded call
      as its own WAV (`-P -7 recordings/digital/`, 48 kHz) and journals it
      (`--wav-journal recordings/digital/calls.jsonl`: file, start,
      duration, system, talkgroup, radio). The Heard entry lists the calls
      published by the time the stop ends (`calls`); a call still open
      then is in the journal only. dsd-neo is now stopped with TERM and a
      second's grace at the next digital stop, so an open call file is
      closed properly. `tools/review_recordings.py` lists every journaled
      call first, matched to its stop. Before this, decoded voice went to
      the speaker only: the first followed P25 call (2026-12-21, 20:15
      local) was heard live and kept nowhere.
- [x] **Voice in Heard** (built 2026-12-21). Each entry gets `voice_type`:
      `digital` (voice decoded), `encrypted` (digital calls, all
      encrypted), `analog` (played, classifier speech at 0.5 or more, or
      without the classifier a level spread of 4 dB or more), or none.
      The Heard tab shows it beside the group with the mode (*voice
      analog*, *voice DMR*, *voice P25*, *voice D-STAR*, *voice C4FM
      (Fusion)*, from the protocol of the calls that carried voice,
      `digital.voice_protocol`), tags trunked systems, and filters by
      voice (any, analog, digital, none); older entries are judged the
      same way on the page. Without the classifier, spread alone gives
      *possible voice*. With recording on, each row plays its recording
      and each decoded call (`/rec/<heard id>/<n>`, only files the entry
      names); entries keep full paths (`recording_path`, `calls[].path`)
      and the stop's length (`stayed`) beside its open time.
- [ ] **Every mode dsd-neo decodes reaches it.** dsd-neo's auto mode
      decodes every mode but TETRA; the scanner's hand-over is the limit.
      P25 (and System Fusion, the same C4FM) by the P25 check; anything
      else only through the non-P25 digital check, whose thresholds come
      from NXDN alone. Untested on D-STAR (GMSK), amateur DMR, dPMR. Each
      wants a recording of its audio scored by `audiofeat.py`; failing
      that, a discriminator-side detector per family in `quality.py`.
- [ ] **Clear digital voice end to end, on amateur repeaters.** Amateur
      digital voice is never encrypted (FCC Part 97), so it is the
      reliable test of decoding and recording, where the non-amateur
      systems found so far are encrypted or data. dsd-neo auto mode
      covers System Fusion (C4FM), D-STAR, DMR, NXDN/IDAS, P25 and dPMR.
      First test: the author's local System Fusion repeater, keyed from
      the author's own Yaesu C4FM handheld under the author's own callsign.
      Fusion uses the same C4FM modulation as P25 Phase 1, so the P25
      check should hand it over; confirm that, and that the call is
      decoded, recorded and marked `digital` in Heard. Then a D-STAR or
      amateur DMR repeater, which reach dsd-neo only through the non-P25
      digital check, whose thresholds come from NXDN alone.
- [ ] Clear signals only. dsd-neo decrypts nothing it has no key for,
      and none is given: an encrypted call stays silent and is marked
      `encrypted`. The same holds for the weak "basic privacy" schemes
      (DMR basic privacy, NXDN scrambling, analog voice inversion): US
      law (18 U.S.C. 2510) counts any scrambled or encrypted transmission
      as not readily accessible to the public, so they are not to be
      undone either. FRS/GMRS "privacy codes" are CTCSS tones and DCS
      codes, not scrambling: the audio is in the clear and the scanner
      hears it; reading DCS is planned (item 6 above).
- [ ] Report the protocol dsd-neo synced on most often in a stop, not
      every protocol it saw: auto-detect catches brief false syncs (one
      VHF channel read "NXDN, P25p1, dPMR" in one 10 s stop).
- [ ] Test against a real control channel on the radio. Control
      channels found and identified; a
      followed call with decoded voice is the remaining step.

### Phase 3: other radios (RTL-SDR borrowed; near-term)

- [x] Device profiles (`devices.py`): RSPduo equal to today's constants,
      RTL-SDR unverified; serial-free listing, checked on the radio.
      Merged (e21c7ee), not yet used by the scanner.
- [x] Rational resampler (`resample.py`), merged, not yet used.
- [x] Wire the profiles into `scanner.py` (2026-12-22): `use_profile()`
      sets the rate, widths, settle time, filter edges, tuning range,
      antennas and clock harmonics once at start; the RSPduo's profile
      repeats the old constants. The RTL-SDR runs at 2.0 MS/s, a whole
      multiple of 250 kS/s, so the resampler stays unwired. The sweep FFT
      keeps 977 Hz bins and 8 ms reads at either rate. A saved skip list
      takes the running radio's clock harmonics on load.
- [x] Radio picker on the page (2026-12-22): the radios plugged in that
      have a profile, by model and tuner, never a serial (a hash of it
      names each one). Nothing is opened until one is chosen and Play
      pressed; the choice is remembered and offered again only if that
      radio is plugged in. Switching while playing closes one and opens
      the other. *Look again* re-lists with the radio stopped.
      `--radio rspduo|rtlsdr` chooses at start. The page grays out groups
      outside the chosen radio's range.
- [x] RTL-SDR (`soapysdr-module-rtlsdr`, in `environment.yaml`), on a
      borrowed Blog V4, 2026-12-22. `tools/radio_probe.py`: no drops in
      20 s at 2.0 MS/s; retune 41 ms blocking plus 7 ms, settled at once on
      19 of 20 hops; floor within 1 dB to +889/-807 kHz; one-bin DC spike;
      gain set to 36.4 dB from the 70 cm steps. Two scanner runs, 25
      minutes, 2 m and 70 cm, recording and dsd-neo on: 123 stops, no
      errors or gaps; DMR identified on 147.105 and 442.65 (no voice
      decoded in that time). An env with the RTL-SDR module only (no
      SDRplay software) lists and opens it.
- [x] Profiles for other radios through SoapySDR, untested (2026-12-22):
      other SDRplay RSPs, Airspy R2/Mini, HackRF One, LimeSDR,
      ADALM-Pluto, bladeRF; their modules in `environment.yaml` (all load).
      Each opens at the first candidate rate the radio offers and takes
      the tuning range it reports; no clock harmonics skipped until
      measured. `tools/radio_probe.py --radio <id>` measures any of them.
      `docs/radios.md` lists status and how to test and report.
- [ ] Test reports for the untested radios (friends' radios).
- [ ] Airspy HF+ (768 kS/s and up: needs `resample.py` wired in);
      network sources (rtl_tcp, SoapyRemote).
- [ ] RTL-SDR: R820T models unmeasured; HF through the V4's upconverter
      or direct sampling not supported; a longer run, and DMR voice.
- [x] Simulator profiles: `tests/test_devices.py` runs the scanner with
      the RTL-SDR profile on the simulator.
- [ ] Own conda env (`environment.yaml`, `sdrscannerpy`) with the driver
      modules, replacing `sdrplay_rspduo` for these programs.
- KiwiSDR: out of scope.

### Speculative: two tuners, scout and listener

The design behind Phase 8.1, planned since 2026-12-23 as an option beside
the one-receiver scanner, starting with two radios (the RSPduo and an
RTL-SDR) rather than the RSPduo's two tuners. The costs and unknowns
below are still to verify before any code.

**The problem it addresses.** The scanner is blind while it holds. One
tuner does everything: sweep, lock, run the checks, play. At a 30 s hold,
the 2026-12-21 run spends roughly 19 kept stops of 30 s in a pass of 12 to
15 minutes, so about 60 to 75% of each pass is holding, and a
transmission that starts and ends during a hold on another frequency is
never seen. Longer, costlier checks (classifier windows, a dsd-neo grace
long enough to learn a trunked system, tone confirmation) make this
worse: every second of checking is a second of not sweeping.

**Following a trunked system while scanning** is the case the trunk check
cannot solve: one tuner cannot sit on a control channel and sweep at
once, so the check chooses between them. The RSPduo's second tuner could
park on a control channel and follow its calls while the first scans,
at the cost of the dual-tuner mode's narrower bandwidth.

**The idea.** The RSPduo has two tuners. Give them different jobs.

- **Scout (fast, cheap):** sweeps continuously and never holds. Per
  position it does what the sweep does now (power above the floor, the
  skip list) plus the quick checks that decide in milliseconds (noise
  squelch, steady carrier, a P25/DMR sync hint). Each hit goes into a
  candidate queue with its time, level and what the quick checks said.
- **Listener (slow, thorough):** takes the best candidate, tunes to it
  and does the costly work: tone detection, the classifier, the static
  check, dsd-neo with a long grace, the hold, the audio. On release it
  takes the next candidate, which is fresh because the scout kept
  sweeping.

The variant first suggested, a relay where one tuner scans until it
stops and the other carries the scan on from that point, is the same
split with the queue one entry deep: the scan never pauses for a hold.
The queue generalizes it, so the listener can pick the most promising
candidate rather than simply the next one.

**What the queue makes possible.**

- **Prioritizing.** Rank candidates by recency (a hit seconds old beats
  one from the last pass), novelty (not heard recently), priority
  channels, and history: a frequency the listener has found static on
  its last three visits drops down the queue, or the scout stops queuing
  it until a check's temporary skip expires. The listener's slow verdicts
  teach the scout's fast filter.
- **Priority channels for free.** The scout passes a priority channel
  every sweep anyway; a hit there pre-empts the listener.
- **A parked control channel.** With Decode digital on, the listener can
  sit on a trunked system's control channel and follow its calls for as
  long as wanted, while the scout keeps the rest of the band covered and
  queues anything new.
- **Related channels found live.** The field survey found channels that
  key along with a repeater by time division on one tuner: dwell on the
  output, sweep another band, listen. With two tuners the listener holds
  the repeater output while the scout sweeps, simultaneously instead of
  in turns.
- **Two antennas.** Each tuner has its own 50 ohm port, so VHF and UHF
  antennas can stay connected with no splitter loss; the scout's sweep
  order can follow which antenna each band is on.

**Costs and unknowns, to verify before any code.**

- **Width per tuner.** In the RSPduo's dual-tuner mode each tuner runs a
  low-IF of at most about 2 MHz (to confirm against the API and
  SoapySDRPlay3), against today's 8 MS/s single-tuner slice with 7 MHz
  usable. A 2 MHz scout needs about 3.5 times the positions per pass. The
  sweep's per-position cost (retune settle plus 8 ms of samples) then
  decides whether a scout that never stops beats a faster one that does.
- **Driver support.** How SoapySDRPlay3 exposes dual-tuner or
  master/slave mode, whether both tuners can retune independently at
  speed, and whether a retune on one disturbs the other.
- **Clock harmonics** are shared (one 24 MHz reference), so the skip
  list's harmonics hold for both tuners.
- **CPU.** Two streams, the classifier and dsd-neo at once. Listening
  costs about 22 ms per 50 ms block per channel today.
- **Simulator.** A two-tuner model in the simulator so the scheduling is
  tested without the radio.

**How to judge it.** Two figures, measured on the same bands at the same
time of day: the share of transmissions seen at all (from a reference
that records everything, such as a wideband capture), and the median time
from a transmission starting to the scanner reaching it. An estimate is
possible before building anything: replay the Heard logs, with their
start times and durations, through a model of each scheme and count what
each would have caught.

## Open items carried over

- [ ] 446.5 MHz: add to the skip list, or find the source. No repeater on
      it within about 100 miles (RepeaterBook, 2026-12-21), so a strong
      steady reading is local: a device, a birdie, or a simplex link. It
      comes and goes: a carrier on 2026-12-20, static on the 2026-12-21
      afternoon run, silent that evening. List it the next time it holds
      as a carrier.
- [ ] RepeaterBook against what the scanner read (2026-12-21; details in
      the lab notebook): a local 70 cm repeater listed with a 107.2 Hz
      access tone read 131.8 Hz on its output on both stops, so tone
      squelch has to use the tone heard, not the listed access tone.
      442.65 has no listing within about 100 miles: a local, unlisted
      digital source, most likely a DMR hotspot or an unlisted DMR
      repeater (DMR syncs on all three evening stops; read as 199.5 Hz
      and then P25 on 2026-12-20). A listed DMR repeater 50 kHz below is
      too far off-channel to account for it. Worth a long hold with
      dsd-neo to read its color code and talkgroups.
      145.03 has no repeater listing; a regional club's repeater page
      lists it as a local packet node frequency. Packet bursts carry no
      CTCSS, so the steady tones read there on 2026-12-20 are either a
      voice user on the packet channel or a false tone read; worth a look
      the next time it is stopped on. The regional repeater council's
      directory gives some local access tones that differ from
      RepeaterBook's, so check a tone against the coordination record
      before trusting it. A listed 2 m DMR
      repeater was stopped on once, handed to
      dsd-neo (idle, no voice). The nearest System Fusion repeater
      (mixed FM/YSF) was not stopped on: no traffic during the run.
- From the radio checks of 2026-12-20 (merged tree, 6 min on 2 m, 70 cm,
  GMRS, rail, MURS, VHF high): 446.5 MHz holds every 3 s stop at about
  13 dB with no traffic, 26 times in 3 min; a local carrier, not on the
  skip list. 145.03 MHz read 110.9 Hz eight times and 107.2 Hz twice in
  one stop (two users, or the detector wobbling; Heard now keeps the most
  frequent). 442.65 MHz read 199.5 Hz and was then released as P25
  (mixed-mode repeater, or digital fooling the detector). Check both
  tones against RepeaterBook before trusting tone squelch on them.

- [x] `tools/gain_check.py` run 2026-12-21 evening (16 rounds, 85 s, RFGR 4):

  | Config | Weak-probe SNR vs AGC, dB [95% CI] | Floor dBFS/Hz FM / VHF / UHF | FM peak, reads > 0.9 |
  |---|---|---|---|
  | AGC | 16.8 dB (reference) | -103.4 / -103.7 / -110.7 | 1.00, 10% |
  | IFGR 20 | -1.97 [-2.64, -1.22] | -84.6 / -90.7 / -105.7 | 1.00, 100% |
  | IFGR 30 | +0.42 [-0.28, +1.18] | -97.5 / -101.9 / -115.9 | 1.00, 6% |
  | IFGR 40 | -0.20 [-0.92, +0.60] | -106.7 / -111.3 / -125.3 | 0.37, 0% |
  | IFGR 50 | +0.01 [-0.67, +0.67] | -117.4 / -121.2 / -132.4 | 0.12, 0% |

  Fixed IFGR 40 or 50 costs nothing on weak steady signals (both
  intervals include 0) and never comes near clipping, where AGC
  reaches full scale on 10% of FM-broadcast reads; IFGR 20 clips on
  every read and loses 2 dB. The floor still falls 10 dB per 10 dB of
  IFGR at 50, so the antenna's noise dominates throughout: there is
  gain to spare. Weak probes were FM broadcast and NOAA only (none on
  UHF). Candidate change: a fixed IFGR of 40 during the sweep, then a
  run compared with an AGC run. Not made before the next signal-check
  run, so that run changes one thing.
- [ ] Antenna comparison on 2 m and 70 cm: the dual-band slim jim on
      tuner 2 in place of the small whip. Rerun `tools/gain_check.py` with
      it attached first (a bigger antenna may push AGC into clipping),
      then a run of the same length, bands and settings at a similar time
      of day as a whip run. Compare which repeaters appear at all, their
      peak levels, and the stop counts; height and placement matter as
      much as the antenna, so note where it is mounted.
- [ ] Listening overflows (watch only): the terminal prints "radio: audio
      gap on ..." with driver overflows, queue drops and the longest pause
      between reads whenever audio is lost while listening. None on the
      2 h 8 min evening run of 2026-12-21 (674 stops, the terminal showed
      only the startup lines). If one appears, capture that line and the
      page's sweeping count.
- [ ] **CTCSS removal for the high tones** (night run, 2026-12-21): a
      steeper high-pass (an elliptic or higher-order section with its
      stopband edge near 260 Hz), or a notch at the tone read, so 180 to
      255 Hz tones fall at least 40 dB. Check that voice above 300 Hz is
      unchanged and that tone reading, which works on the discriminator,
      is unaffected.
- [x] **Activity map and off-grid discovery** (2026-12-22, `activity.py`):
      every look's whole window in 2.5 kHz cells (looks, busy looks, peak,
      last busy), saved in `activity_map.npz`; off-grid hot spots become
      found channels; *Find off-grid signals* on the page;
      `tools/activity_report.py`. Simulator-tested. Next run: how many
      found channels appear, what they are by ear, and whether any steady
      spur gets through the 90% occupancy rule.
- [x] **A wandering hot spot became many found channels** (RTL-SDR,
      2026-12-22): one weak noise source near 440.17 MHz read as seven
      found channels 0.5 kHz apart, each starting its noise skips afresh;
      30 stops in 15 minutes. Found frequencies now stick within 3 kHz
      and none is found beside an active skip: 1 stop in the next 10
      minutes.
- [ ] **Activity strip** on the page, drawn from the activity map.
- [ ] **Scan strategies, breadth to depth** (proposed 2026-12-22): one
      setting choosing how receiver time is split between surveying and
      investigating. *Survey* (breadth): short holds, digital control
      channels held only long enough to identify, a tight cap on time per
      frequency and per system, found channels favored, more sweeps per
      minute for the activity map. *Balanced*: today's behavior with a
      moderate cap. *Investigate* (depth): long holds, trunk following,
      the full grace for control channels, conversations waited out. Each
      is a preset of existing settings plus one new number, the share of
      receiver time any one frequency or system may take per hour; the
      operator can still change any setting after choosing one.
- [x] **Strong noise-squelch rejects go to dsd-neo first** (2026-12-22):
      on the night run 184 of 302 noise rejects stood over 20 dB and 76
      were on channels that went digital at other times. With decoding
      on, `DIGITAL_PROBE_DB` 20 hands such a stop to dsd-neo for the 3 s
      grace; no sync releases it as noise with the usual doubling skips.
      Measure on the next run: how many of these found a protocol
      (`found_by`), and what they cost in time.
- [x] **dsd-neo stopped off the radio loop** (2026-12-22): `end()` stops
      it in a background thread (TERM, KILL after 1 s); a call published
      while it closes goes to `Digital.late` and is added to its stop's
      Heard entry by `Scanner._late_calls`. `begin()` no longer waits.
      Check on the next run: no "audio gap" lines on digital channels.
- [ ] **Very short decoded calls** (overnight 2026-12-22): median 0.9 s,
      31 of 89 under 0.5 s. dsd-neo.log, P25 only, 77 transmissions: 44
      were joined after their header (dsd-neo saw no HDU), and 17 were still
      sending voice frames when the stop let go. The rest are real: calls
      heard from the header still have a median of 1.26 s of voice, and
      their radios sent end-of-transmission, so many trunked calls are
      short key-ups. Two fixes, built, simulator-tested, not yet tried on
      the air: the stop's baseband from its start (up to 3 s) goes to
      dsd-neo first, which the PCM server now keeps until dsd-neo connects;
      and a digital stop stays open while dsd-neo's API reports a call in
      progress, not only within 0.5 s of decoded audio. Next run: count
      header joins and calls cut at release again. Joining mid-call
      remains for any transmission already under way when the sweep
      reaches it.
- [ ] **Slowed-sounding decoded calls**: two of 89 sounded slowed and
      pitched down though their files are 8 kHz like the rest.
- [ ] **Voice released as noise**: one full-quieting analog voice stop
      failed the noise squelch overnight and, with no digital sync, was
      released. Check its noise reading against the threshold.
- [x] **Voice mode from the call's system name** when dsd-neo's call
      record lacks a protocol, so Heard says "voice P25" rather than
      "voice digital" (51 of 63 digital-voice stops overnight). Built
      2026-12-24 (`scanner.voice_protocols`): the protocol is read from
      the calls' system names (`P25_...`, `DMR_...`). Without it the label
      fell back to every protocol synced on the stop, false syncs
      included ("voice P25, dPMR"); on 2026-12-24's Heard it names 55 of
      58 such stops. New stops only; saved entries keep their labels.
- [ ] **Receiver time on control channels**: tonight 62% of the run went
      to trunked control channels that gave no voice. **Built 2026-12-22,
      simulator-tested: the trunked control channel check** (under the Decoder in the
      chain, `_trunk_check`). Once dsd-neo names a control channel it passes over
      for 5 minutes (`TRUNK_SKIP_S`), skips for the slider's time, adds to
      the Skip list, or follows its calls. A call in progress finishes
      first; manual tunes and digital program picks are exempt. Still to
      do: a run on the air, and remembering control channels whose grants
      were never decoded.
- [ ] Sideband stops are good to about 1 kHz; a fine search after the
      lock, designed from real 40 m and 80 m recordings.
- [ ] HF groups and the AM overlays have run only on the simulator; try
      them on the EFHW (40 m and 80 m SSB nets, the AM end of 40 m).
- [ ] Voice-detection test material: recordings of a scheduled net with
      steady voice traffic.
