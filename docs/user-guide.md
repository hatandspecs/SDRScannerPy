# SDRScannerPy user guide

SDRScannerPy surveys the bands checked, finds activity without a channel
list, evaluates each signal, and keeps a Heard history of what it found;
the skip list and the operator's notes shape the next session. The
[design principles](design-principles.md) explain why it works that way.
This guide covers everything on the page, the band groups, the band plan file, saved
state, scanner programs, the signal chain in detail, and how the program starts and stops.
The [README](../README.md) has the overview and the quick start;
[how-it-works.md](how-it-works.md) has the signal processing.

## The page

**Left panel.** Top to bottom, in the order an operator reaches for
them: the frequency display (VFO), the activity strip and the readout;
the transport buttons; volume, master squelch and the tuning step;
**Scanner behavior**; the **Signal chain**; and **Recordings and data**.
Hold spans the full width above the
transport buttons, and Add to skip list and Skip the full width
below them, so each is a straight move up or down from any transport
button. The space bar presses Hold, except while typing in a box or the
frequency.

- **VFO.** Reads `XXX.XXX.XXX` MHz. One click selects the whole number,
  a second click the three-digit block under the pointer (the leading
  thousands digit, for 1.2 GHz, is a block of its own), a third a single
  digit. Typed digits fill the selection by position from its first digit,
  the underlined one being next, and carry on to the following digits
  after it: a block takes three, a digit one. In the whole number a `.`
  ends the MHz, so `146.52`, `7.074` and `1296.1` type as written. Typing a
  frequency and pressing Enter tunes there, in the
  mode of the group that owns it (checked or not), and holds; inside an
  amateur AM window that is the AM group. A frequency tuned this way
  overrides the signal chain: no check releases it, whatever its action
  (P25 is still handed to the decoder). ↑ ↓ and the
  mouse wheel step by the selected digit's place value, or by the Tuning
  step when no single digit is selected.
- **Readout.** Fixed-width lines that do not change size: scan state,
  group, level above noise (`XX.X dB`), time on the channel (`XXX s`),
  the signal state (present, gone and hanging, released), and on narrow
  FM the CTCSS tone heard (on a running program's pick with a tone, the
  tones it stops on).
- **Transport.**

  | Button | Action |
  |---|---|
  | ▶ Play / ■ Stop | Radio on and off. The server starts with the radio off |
  | Hold | Stop scanning and hold the frequency playing now. The signal chain's checks leave that stop alone, even one still deciding, and a check that fires leaves a note instead; P25 still goes to the decoder when the Decoder row is on, and a program pick with a digital mode still goes to it in that mode. A mixed pick still turns from digital to analog and back, and the stop that begins is held too. Hold off carries on scanning; with nothing stopped, Hold pauses the scan |
  | ◀ / ▶ | Find the next signal down or up, and hold it. The skip list and temporary skips still apply, but the signal chain's checks leave the stop alone, as they do a frequency tuned by hand; press again for the next one |
  | ◀◀ / ▶▶ | Scan continuously down or up |
  | Skip for *t* | Leave this channel and resume; it is passed over for *t*, the *Temporary skip* setting (1 minute to 2 hours) |
  | Add to skip list | Skip this frequency permanently and resume |

- **Also on.** While a channel plays, the line under the signal level lists
  up to six other signals in the tuner's window that a scan would stop on,
  strongest first, with their group and level. The radio receives the
  whole window while holding, so the scanner looks at it twice a second
  on samples it is already reading: no radio time, no gap in the audio.
  The activity strip and map keep filling during the hold too, except at
  the held channel itself. Signals outside the window are not seen until
  the scan moves on.

- **Scanner behavior.** What is scanned (Discovery, Discovery + priority
  or Program, and Find off-grid signals; with priority, when a priority
  channel takes over), which signal a look stops on when it finds several
  (Next in order, the default, or Strongest first, which then visits the
  weaker ones it went past before moving on; ◀ / ▶ always find the next
  signal), how long a stop lasts (When a signal
  is found, its seconds, and the hang time), and skipping: the
  temporary-skip time and whether temporary skips count down only while
  the radio runs (the default) or always, by the clock.
- **Signal chain.** Every
  check a stop meets, grouped by the question it answers, from the most
  certain (a frequency, a modulation signature) to the most a matter of
  opinion (a sound classifier). Each row shows when it runs. Each check
  fires on what it finds, and the first that fires decides: the checks
  are exclude filters, and whatever no check drops plays. Each has an
  on/off button and a menu for what happens when it fires, remembered
  between runs (see "Noise squelch and P25 detection" in
  [how-it-works.md](how-it-works.md#how-it-works)). Ctrl-click (Cmd-click
  on a Mac) any control to open the Info tab at its description, with
  examples.

  | Check | When | Fires on | Pass over leaves it |
  |---|---|---|---|
  | **Should it stop here at all?** | | | |
  | Skip list | before the radio stops | an entry in the Skip list tab. Off: the list is ignored, clock harmonics included; temporary skips still apply | no actions |
  | **Is it digital?** | | | |
  | Decoder | where Try the decoder sends a stop | not a check: the switch for where checks set to *Try the decoder* send a stop, and for program picks with a digital mode. On: they go to dsd-neo. Off: those play and classify instead | no actions |
  | P25 check | narrow FM, first 0.5 s | a P25 Phase 1 channel (System Fusion's C4FM looks the same) | 10 minutes |
  | Noise squelch | narrow FM, first 0.5 s | audio that is only noise, no FM quieting. Digital signals read as noise too, hence *Try the decoder* | 1 minute, doubled each time in a row, up to 30 |
  | Non-P25 digital (experimental) | 2 s; or a second after dsd-neo's first sync on a stop the noise squelch handed over | a steady, loud digital buzz that is not P25 (DMR or NXDN, most likely), or a handed-over stop dsd-neo names only as protocols other than P25 | 10 minutes |
  | Trunked control channel | once dsd-neo reports a control channel | a trunked system's control channel, which carries data and no voice. Not checked on a frequency tuned by hand, a program pick with a digital mode, while held, or while a call is being decoded. *Follow its calls* is this check's Play and classify: it stays and follows each call to its voice channel | 5 minutes |
  | **Is it a real signal, or junk?** | | | |
  | Static (experimental) | 2 s | flat, steady audio with no FM quieting | 30 minutes |
  | Steady carrier | 10 s | a carrier with no audio on it | 1 minute |
  | **What does it sound like?** | | | |
  | Speech (experimental) | about 1 s, once the checks above pass | someone talking, as YAMNet hears it | 30 s |
  | Music (experimental) | about 1 s, once the checks above pass | music | 30 s |
  | Other sound (experimental) | about 1 s, once the checks above pass | neither speech nor music: tones, sirens, data, hiss | 30 s |

  The actions, the same for every check (Try the decoder only where a
  digital signal may be the cause: noise squelch, P25, non-P25 digital):

  | Action | Effect |
  |---|---|
  | Play and classify | Keeps playing and writes the verdict in the stop's Heard entry (`checks`, shown as *classified:* under Ended). Each check notes a stop once. For learning what a check makes of a band before letting it act |
  | Pass over (the default, except P25) | Passed over for the check's own time (above). It shows under *Temporary* in the Skip list tab |
  | Temporary skip | Passed over for the *Temporary skip* slider's time when the check fires, marked *(temporary skip)* in the Skip list tab |
  | Add to skip list | Added to the skip list for good, labeled *automatic*; Remove there undoes it. The static and non-P25 digital checks wait for 3 verdicts in a row first; channels beside a noise burst are still only passed over for a minute |
  | Try the decoder (the default for P25) | Handed to dsd-neo (see "Decode digital and trunking" below). From the noise squelch, only a strong stop (20 dB or more) is handed, for 3 s; with no digital sync it is released as noise. With the Decoder row off, plays and classifies |

  *Experimental* marks a check that works and is still being tuned
  against what it hears. Speech, Music and Other sound need their model
  downloaded once (`tools/fetch_yamnet.sh`; the AppImage carries it), and
  the decoder needs dsd-neo (the AppImage's `--install-desktop` or
  `--install-dsd-neo`; in a git clone, `tools/fetch_dsd_neo.sh`); until
  then the row says so. The model loads
  only when one of the three is on, or recording is on.

  **Temporary skips** count down in radio time by default: a skip set for
  30 minutes lasts 30 minutes of scanning, however long the radio is off
  in between. *Count down always* makes them count by the clock instead,
  radio on or off. Skips are not kept across a restart either way.

  Below the chain, **Find off-grid signals (N found)**: lit, busy spots
  the activity map finds off the band plan's channels are scanned too, as
  *Found by the activity map* (see [how-it-works](how-it-works.md), "The
  activity map"); off, only the plan's channels are scanned and the map
  still fills. Then **Record held audio** and the **Recordings folder**
  (see "Speech and music detection" below).

  The *Temporary skip* slider sets how long the **Skip** button passes a
  frequency over, 1 minute to 2 hours. The Skip list tab shows every
  temporary skip with its reason, who made it (*you* or *automatic*), the
  time left (radio time by default: it stops while the radio is off,
  unless *Count down always* is chosen) and *End now*;
  permanent entries are labeled *you*, *automatic*, *built in* (the
  radio's clock harmonics and the band plan) or *imported*. The
  Heard and the skip list each have a *Sort* menu (frequency
  either way, newest or oldest first, within each group) and *Clear all*,
  which asks for a second click; clearing the skip list keeps the built-in
  entries.

  Then Tuning step (Auto,
  5, 10, 12.5, 25 or 100 kHz; Auto uses the narrowest group's channel
  spacing), and *When a signal is found*:

  | Setting | Behavior |
  |---|---|
  | Play s seconds (default) | Listen for s seconds, then continue |
  | Hold until Skip | Stay until Skip or a transport button |
  | Until the signal stops | Stay until the signal has been gone for the hang time |
  | Until it stops or s seconds | Whichever comes first: a cap on the one above |
  | Until it stops, then s seconds | Stay until the signal has been gone for s seconds, in place of the hang time: for conversations, where replies take longer than a short hang |

  s is set with the Seconds slider, 1 to 120. Changes apply at once,
  including to the channel being held. "Until it stops or s seconds"
  caps a stop, so a long transmission or a broadcast station cannot
  keep the scan; "Until it stops, then s seconds" lengthens the wait
  after one, leaving Hang short for "Until the signal stops".

  Every setting here, the checked groups, the per-group squelch
  overrides and the page's volume and tuning step are saved as they are
  changed and restored on the next start (see "Saved state").

**Right panel, as tabs.**

- **Bands to scan.** A tree: Broadcast, HF, VHF and UHF, each with its groups
  under it. Check the groups to sweep. A category's own box checks or
  unchecks every group under it; it shows a dash when only some are
  checked, and clicking it then checks them all. Click a category's row
  to fold or unfold it; Expand all and Collapse all do every category,
  and the folds are remembered in the browser. Positions added is how
  many tuner positions a group adds to a sweep of the other checked
  groups; groups that overlap or sit close together share positions.
  Each group uses the master squelch unless its "Override master
  squelch" box is checked, which gives it its own level in dB.
- **Heard.** Every stop, as the same tree (category, then group, then
  the stops in it, newest first), up to 5,000 and saved between runs (older stops move to `scanner_heard_archive.jsonl`, see *Saved state*): time, frequency, group (with the CTCSS
  tone, if one was heard), length (time open, then how long the scanner
  stayed, when they differ), peak level, why it ended, and a note. Click a frequency (or the note) to write a note.
  Double-click a frequency to tune there with Hold on; taking Hold off
  scans again from there. *Group by channel* (beside the sort) adds a
  level under each group: one row per frequency and CTCSS tone, such as
  `146.8500 · 146.2 Hz  7 stops · last 22:41 · 5 voice · 3 m 10 s`, with
  its stops under it, folded until clicked. A frequency two users share
  with different tones shows as two channels; a stop with no tone groups
  under *no tone*. A decoded digital stop groups by its access code
  instead, the one dsd-neo read most often: `NAC 293` (P25, in hex as on
  the air), `CC 1` (DMR color code), `RAN 12` (NXDN); one with no code
  read groups under *digital*. The code also shows beside the group in
  the stop's row, with where dsd-neo reported it: *log* (its log, which
  carries the code on every frame it syncs, calls or not), *api* (its
  API, which reports a code only during a call), or *api+log*; and at
  the end of the *Ended* line. The log's format can change between
  dsd-neo versions: if reading it fails three times in a row, the
  scanner stops reading it for the session, says so in its output, and
  keeps the API's codes. The sort
  orders the channels too: by frequency, or by their latest stop.
  Right-click a channel for *Add ... to program* (a pick with that tone
  or code), *Add ... to program, anything there*, *Exclude ... in
  program* (a skip of that tone or code only), or *Skip ... in program,
  everything there*. On a digital stop's row, the menu also adds or
  excludes each talkgroup dsd-neo decoded on it. With the radio stopped, tuning turns it on. Enter or
  clicking away saves it, Escape cancels. Stops a signal-chain check
  released before they played (the noise squelch, the P25 check, static,
  non-P25 digital, or a tone or code the program does not play) are
  "checked out": hidden unless *Show checked out* is ticked, then listed
  dimmed with the check's reason. The tab counts both. Stops the sound
  checks released after playing are not checked out. A stop that
  carried voice says what kind beside its group: *voice analog* (played,
  and the speech classifier scored it 0.5 or more), *possible voice*
  (no classifier score, but a bursty level, a spread of 4 dB or more:
  speech, or a repeating beep), *voice DMR*, *voice P25*, *voice D-STAR*,
  *voice C4FM (Fusion)*, *voice NXDN* and so on (dsd-neo decoded voice
  in that mode), or *encrypted voice* (digital calls, all encrypted, so
  nothing played). A trunked system is tagged *trunked*; hovering shows
  the voice channels followed. The voice menu shows all stops, voice of
  any kind, analog voice, digital voice, or stops with no voice.
  With **Record held audio** on, each stop has a
  **play** button for its recording, and a digital stop one per decoded
  call, labeled with its talkgroup and length; click again to stop. The
  entry keeps each file's full path (`recording_path`, and `path` for
  each call under `calls`).
- **Skip list.** Every skipped frequency, as the same tree, with its
  reason, a note, and a delete button. Click the description to write a
  note. A frequency outside every group is listed under Other. The box
  at the top takes one frequency (`146.52`) or a range (`488-494`, or
  `488 to 494`): a range skips every channel from the first frequency to
  the second, and shows as a red bar along the bottom of the activity
  strip. A range is listed under the group of its first frequency, and
  exports and imports with its end as `to_mhz`.
- **Right-click** a row on Heard or the Skip list for *Add to program* or
  *Add to program's skips*.
- **Right-click a play button** on Heard for *Show in folder*, which opens
  the file manager on the recording's folder with the file selected (any
  file manager that offers the desktop's FileManager1 service: Files,
  Dolphin, Nemo, Caja, Thunar; otherwise the folder opens without a
  selection), or *Copy file path*. The button briefly says what happened.
- **Export and Import**, on both tabs. Export writes the list to a JSON
  file through the browser's save dialog (a download where the browser
  has none); Import reads one through a file picker and merges it:
  Heard by entry, the skip list by frequency, keeping notes already
  made here. Unreadable entries are skipped and the page says how many
  were taken.
- **Program.** The scanner program: the frequencies worth scanning,
  curated from Heard and the skip list (see "Scanner programs" below).
- **Info.** A quick start, using the scanner, how it works underneath in plain terms, how the radio's bandwidth and sampling are used, and a controls reference with examples. Each section folds; a contents list at the top links to every section and topic, and opening a link unfolds its section. Expand all and Collapse all work as on the other tabs, and which sections are open is remembered (the first visit opens Quick start).

- **Activity strip.** Under the frequency, the activity map for the
  tuner's window: the share of looks each slice was busy as bar height
  and brightness, blue if busy in the last minute, gray if earlier; the
  frequency now as a white line, found channels as yellow ticks, the skip
  list as red ticks, and the blind spot at the window's center darkened.
  Pointing at it shows the frequency and its figures; clicking tunes
  there.

## Groups

US allocations, in band order. AM and FM broadcast have a category of
their own, Broadcast; every other group goes under the category the
middle of its range falls in: HF below 30 MHz, VHF to 300 MHz, UHF
above. Mode is what the scanner demodulates.

**Broadcast**

| Group | MHz | Mode | Spacing (kHz) | Tuner | Checked by default |
|---|---|---|---|---|---|
| AM broadcast | 0.53–1.7 | AM | 10 | 1 | no |
| FM broadcast | 88.1–107.9 | WFM | 200 | 2 | no |

**HF**

| Group | MHz | Mode | Spacing (kHz) | Tuner | Checked by default |
|---|---|---|---|---|---|
| 160 m CW and data | 1.8–1.84 | USB | 2 | 1 | no |
| 160 m phone | 1.842–1.999 | LSB | 1 | 1 | no |
| 80 m CW and data | 3.5–3.598 | USB | 2 | 1 | no |
| 80 m phone | 3.6–4 | LSB | 1 | 1 | no |
| 75 m AM | 3.87–3.89 | AM | 5 | 1 | no |
| 60 m | 5.3305–5.4035 | USB | 5-channel list | 1 | no |
| 40 m CW and data | 7–7.123 | USB | 2 | 1 | no |
| 40 m phone | 7.125–7.3 | LSB | 1 | 1 | no |
| 40 m AM | 7.285–7.3 | AM | 5 | 1 | no |
| 30 m CW and data | 10.1–10.15 | USB | 2 | 1 | no |
| 20 m CW and data | 14–14.148 | USB | 2 | 1 | no |
| 20 m phone | 14.15–14.35 | USB | 1 | 1 | no |
| 17 m CW and data | 18.068–18.108 | USB | 2 | 1 | no |
| 17 m phone | 18.11–18.168 | USB | 1 | 1 | no |
| 15 m CW and data | 21–21.198 | USB | 2 | 1 | no |
| 15 m phone | 21.2–21.45 | USB | 1 | 1 | no |
| 12 m CW and data | 24.89–24.928 | USB | 2 | 1 | no |
| 12 m phone | 24.93–24.99 | USB | 1 | 1 | no |
| CB radio | 26.965–27.405 | AM | 40-channel list | 1 | no |
| CB sideband | 27.365–27.405 | LSB | 5-channel list | 1 | no |
| 10 m CW and data | 28–28.298 | USB | 2 | 1 | no |
| 10 m phone | 28.3–29.5 | USB | 1 | 1 | no |
| 10 m AM | 29–29.2 | AM | 5 | 1 | no |
| 10 m FM | 29.52–29.7 | NFM | 20 | 1 | no |

**VHF**

| Group | MHz | Mode | Spacing (kHz) | Tuner | Checked by default |
|---|---|---|---|---|---|
| VHF low band | 30–50 | NFM | 20 | 2 | no |
| 6 m CW and data | 50–50.098 | USB | 2 | 2 | no |
| 6 m SSB | 50.1–50.3 | USB | 1 | 2 | no |
| 6 m FM | 51–54 | NFM | 20 | 2 | no |
| Civil airband | 118–137 | AM | 25 | 2 | yes |
| 2 m amateur | 144–148 | NFM | 5 | 2 | yes |
| 2 m CW and data | 144–144.098 | USB | 2 | 2 | no |
| 2 m SSB | 144.1–144.275 | USB | 1 | 2 | no |
| VHF high band | 148–174 | NFM | 12.5 | 2 | yes |
| MURS | 151.82–154.6 | NFM | 5-channel list | 2 | yes |
| Marine VHF | 156–157.425 | NFM | 25 | 2 | yes |
| Railroad | 160.215–161.565 | NFM | 15 | 2 | yes |
| NOAA Weather Radio | 162.4–162.55 | NFM | 7-channel list | 2 | no |
| 1.25 m amateur | 222–225 | NFM | 20 | 2 | yes |

**UHF**

| Group | MHz | Mode | Spacing (kHz) | Tuner | Checked by default |
|---|---|---|---|---|---|
| Military airband | 225–400 | AM | 25 | 2 | no |
| 70 cm amateur | 420–450 | NFM | 12.5 | 2 | yes |
| 70 cm CW and data | 432–432.098 | USB | 2 | 2 | no |
| 70 cm SSB | 432.1–432.3 | USB | 1 | 2 | no |
| UHF land mobile | 450–470 | NFM | 12.5 | 2 | yes |
| FRS and GMRS | 462.55–467.725 | NFM | 30-channel list | 2 | yes |
| UHF T-band | 470–512 | NFM | 12.5 | 2 | no |
| 33 cm amateur | 902–928 | NFM | 25 | 1 | no |
| 23 cm amateur | 1240–1300 | NFM | 25 | 1 | no |

**Amateur bands are split per band** along the FCC Part 97.305 phone
sub-bands, at the Extra-class edges so every licensee's phone is
inside. Phone is LSB below 10 MHz and USB above, on a 1 kHz grid. CW and
data are played as USB on a 2 kHz grid: CW comes out as a tone, and FT8
or RTTY sound as they do on any receiver. A CW group stops one step
short of the phone group above it, so the boundary channel is phone's
(432.100 MHz is the 70 cm SSB calling frequency). 160 m phone ends at
1.999 MHz: 2.000 is a filter edge ("Filter edges" in
[how-it-works.md](how-it-works.md)) and would cost a tuner
position on its own.

**Every frequency belongs to one group**, so a group's checkbox alone
decides whether it is heard. A group inside a wider one is cut out of
it:

| Outer group | Gives up | How much |
|---|---|---|
| VHF high band | Marine VHF, Railroad, NOAA Weather Radio | Their whole range |
| VHF high band | MURS | Its 5 channels only |
| UHF land mobile | FRS and GMRS | Its 30 channels only |
| CB radio | CB sideband | Channels 36 to 40 |
| 2 m amateur | 2 m CW and data, 2 m SSB | Their whole ranges |
| 70 cm amateur | 70 cm CW and data, 70 cm SSB | Their whole ranges |

"Whole range" also removes outer channels within half the outer
spacing of the range's edges; "channels only" removes outer channels
within half the outer spacing of each inner channel and keeps the
business and public-safety channels between them. Unchecking an inner
group silences it rather than handing it back to the outer group, so
CB channels 36 to 40 are only ever scanned in LSB, the US convention for
sideband on CB. Groups that only touch at an edge (2 m and VHF high at
148 MHz) keep one copy of the shared channel, in the narrower group.
The Bands tab lists each outer group's exclusions under its range.

**The amateur AM windows are overlays**, the one exception. Hams do not
keep sideband out of the AM windows, so 80, 40 and 10 m phone scan
their whole phone band in sideband, AM window included, and 75 m AM,
40 m AM and 10 m AM rescan their windows in AM:

| Checked | In the AM window |
|---|---|
| Phone only | Everything in sideband |
| AM only | Only signals with a carrier, in AM; sideband stations are passed over |
| Both | Each signal in its own mode: AM where there is a carrier, sideband where there is not |

A carrier is told from sideband on the raw samples, 122 Hz per bin: a
line within 150 Hz of the channel at least 10 dB above its audio, with
audio of matching level on both sides (AM's sidebands mirror each
other; sideband has one). With both checked, a sideband hit within 6 kHz
of an AM carrier is taken as that station's sideband and left to the AM
channel. A silent AM carrier and a single whistled tone on sideband look
alike, and both count as AM.

The group list lives in `sdrscannerpy/bands.json` (see "Band plan file" below), each
group with its antenna input. Every HF group, CB and AM broadcast
included, is on the `hf` antenna, `Tuner 1 50 ohm`: the 75-10 m EFHW, which feeds 50 ohms through its
transformer, goes there in place of the 915 MHz whip (and any 915 MHz
filter, which would block HF). VHF and UHF stay on tuner 2, and 33 cm
and 23 cm on tuner 1 (on an RTL-SDR, everything is on its one input).
The RSPduo itself tunes to 2 GHz; the scanner's 0.5–1300 MHz limit
(`FREQ_RANGE_MHZ` in `scanner.py`) follows the group list, and on an
RTL-SDR starts at 24 MHz.

## Band plan file

The groups, their categories, antennas and default skip entries are read
from `sdrscannerpy/bands.json` at startup. To use a different plan, for another
country or a local band plan, edit that file, or put a copy anywhere and
start the server with `SCANNER_BANDS` naming it:

```bash
cd ~/git_repos/SDRScannerPy && SCANNER_BANDS=/path/to/my_plan.json ~/.conda/envs/sdrplay_rspduo/bin/python sdrscannerpy/scanner_server.py
```

A plan that does not load stops the server at startup with the file,
group and field at fault. Frequencies are in MHz.

| Key | What it holds |
|---|---|
| `antennas` | Names for the radio's antenna inputs, e.g. `"hf": "Tuner 1 50 ohm"`. The RSPduo's are `Tuner 1 50 ohm`, `Tuner 2 50 ohm` and `Tuner 1 Hi-Z`. Moving every HF group to another input is one edit here |
| `default_antenna` | The `antennas` name for a frequency outside every group |
| `categories` | The tree's top level, in order: `id`, `name`, and optionally `below_mhz`. A group with a `category` field goes there; any other goes in the first category whose `below_mhz` is above the middle of its range. A category without `below_mhz` (Broadcast) holds only groups that name it |
| `skip` | Default skip-list entries, `{"mhz": ..., "why": "..."}`, used until the page saves a skip list of its own. The running radio's clock harmonics (24 MHz for the RSPduo, 28.8 MHz for an RTL-SDR) are added to these by the code |
| `groups` | One entry per group, below |

Each group:

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | Short and unique; the page saves which groups are checked by id |
| `group` | yes | The name shown |
| `lo`, `hi` | yes | The range |
| `mode` | yes | `NFM`, `AM`, `WFM`, `LSB` or `USB` |
| `step_khz` or `channels` | one of them | A grid from `lo` to `hi` every `step_khz`, or a list of channel frequencies |
| `antenna` | no | An `antennas` name; `default_antenna` if left out |
| `category` | no | A `categories` id, overriding the frequency rule (AM and FM broadcast use `broadcast`) |
| `default` | no | `true` to check the group on a first run |
| `who`, `notes` | no | The text in the Bands tab |
| `owns_range` | no | For a channel-list group inside another: take the whole range from it, not only its channels (NOAA in VHF high) |
| `overlay` | no | Take nothing from the group it lies in and rescan its channels in its own mode (the amateur AM windows) |

Nesting needs no field: a group whose range lies inside a wider one's
takes its channels from it, as described under Groups. The plan is read
once, so restart the server after editing it. The skip list and Heard
list carry over and are sorted into the new groups. The saved checked
groups carry over too, less any id the new plan no longer has; to start
from each group's `default` instead, delete `scanner_settings.json`
from the state folder (`~/.local/state/sdrscannerpy/`).

## Saved state

Two folders per user, both outside the repository, so an update or a
fresh clone keeps them.

The **data folder**, `~/sdrscannerpy/`, holds what the scanner builds up:
Heard, the skip list, the program, the activity map, and the recordings in
`~/sdrscannerpy/audio_recordings/`. Recordings and data, at the end of
the left panel, has
**Data folder (Heard, skip list, program)**: type a folder and press Set
(or Enter). A folder that already holds the scanner's files is opened, and
its Heard, skip list and program replace the ones shown. An empty folder
gets a copy of the current ones. The old folder is left as it is, so a
folder per site or per event works: set one, then set the other to switch
back. Recordings follow the data folder unless a **Recordings folder** of
their own has been set. Both choices are remembered. `--data-dir DIR`
changes the default the page starts from.

The **state folder**, `~/.local/state/sdrscannerpy/` (or
`$XDG_STATE_HOME/sdrscannerpy/`; `--state-dir` puts it elsewhere), holds
the settings, which name the data folder, plus `server.log`, `dsd-neo.log`
and the desktop window's browser profile. The two logs are kept to size:
`dsd-neo.log` past 100 MB and `server.log` past 10 MB are moved to
`dsd-neo.log.1` and `server.log.1`, replacing older copies, when dsd-neo
next starts for a stop and when the scanner next starts. A night's
decoding fits in one file.

Before 2026-12-22 everything was kept in the state folder. The first start
after the update copies Heard, the skip list, the program and the activity
map from there into the data folder, if the data folder holds none of
them, and leaves the originals in place. Old recordings stay where they
were and still play from Heard, which keeps each one's full path; new ones
go to `audio_recordings/`. `tools/check_recordings.py` (below) reports
how much is left there and whether anything in Heard still names it.

**Checking Heard against the recordings.** `tools/check_recordings.py`
reads Heard, its archive and the recordings folder and reports recordings
Heard names that are missing, recordings no Heard entry names, and decoded
calls dsd-neo saved that no entry lists. It changes nothing. Heard saved
with Export before a Clear still names its recordings: pass those files
with `--also`.

```bash
cd ~/git_repos/SDRScannerPy && python3 tools/check_recordings.py --also ~/sdrscannerpy/scanner-heard-*.json
```

**Measuring missed detections.** A station that transmits on a schedule,
such as a repeater's identifier every so many minutes, is a known count
of transmissions. `tools/check_ids.py --mhz <MHz>` fits the schedule to
Heard's stops on that frequency, lists each transmission that was due
while the scanner ran, and says which were caught, caught as a fragment
(a stop under a second), or missed, and for each miss what the receiver
was held on instead. Give `--period` in minutes when it is known; a busy
channel can confuse the fit. It reads Heard, its archive and `--also`
files, and changes nothing.

```bash
cd ~/git_repos/SDRScannerPy && python3 tools/check_ids.py --mhz 146.52 --also ~/sdrscannerpy/scanner-heard-*.json
```

| File | Folder | Holds | Default |
|---|---|---|---|
| `scanner_lockouts.json` | data | The skip list | Clock harmonics on channels, 144.3842 MHz (a steady local carrier) and 144.390 MHz APRS, used until the file exists |
| `scanner_settings.json` | state | Everything on the controls panel and Bands tab, written as it changes: checked groups, squelch, per-group overrides, hang, the signal chain's switches and actions, whether the program is being scanned, *When a signal is found* and s, the page's volume, tuning step and *Show checked out*, and the data and recordings folders when chosen | Each group's `default`; squelch 10, hang 2 s, toggles on, Play s seconds. A damaged file means defaults. Never saved: Play/Stop, Hold, scan direction; every start is radio off, scanning upward once Play is pressed |
| `program.json` | data | The scanner program's working copy, saved on every edit (format in [program-format.md](program-format.md)). An unreadable one is moved aside to `program.json.unreadable` | An empty program |
| `scanner_heard.json` | data | The Heard list, with notes: the newest 5,000 stops | Empty |
| `activity_map.npz` | data | The activity map: for every 2.5 kHz of spectrum the sweep has seen, how often it was busy, its strongest level and when it was last heard. Read with `tools/activity_report.py` | Absent until the first sweep; saved every minute and at power off |
| `scanner_heard_archive.jsonl` | data | Every older stop, moved here when Heard passes 5,000 rather than dropped: one JSON entry per line, oldest first, the same fields as Heard. A long run loses no observation | Absent until Heard first fills |
| `scanner_runs.jsonl` | data | One line per press of Play: the time (UTC), the version, the radio by model and the settings, so each run's conditions are on record beside its Heard. No serial number and no folder paths | Absent until the first Play |

| `audio_recordings/` | data | Recordings of held audio, with `index.csv`, and decoded digital calls in `digital/` | Created when first needed |

`--source sim` writes none of them.

## Radios

Each radio is described by a profile in `sdrscannerpy/devices.py`
(the list, and which are tested, is in [radios.md](radios.md)): its sample rate, how much of each look is
usable, the width of the spike at the tuned center, how long a retune
takes to settle, its tuning range, its antenna inputs and its clock
frequency.

**Choosing the radio.** The *Radio* list at the top of the page shows
the radios plugged in that have a profile, by model and tuner (never a
serial number). Nothing is opened until one is chosen and **Play**
pressed. The choice is remembered, and offered again next time only if
that same radio is plugged in. Choosing another radio while playing
closes the first and opens the second; the page fetches the
groups and tuner positions for the new one. **Look again** lists the
radios once more, for one plugged in after the start (stop the radio
first). On the simulator (`--source sim`) the list offers the simulator
with either radio's numbers.

| | SDRplay RSPduo | RTL-SDR (measured on a Blog V4) |
|---|---|---|
| Sample rate | 8 MS/s | 2.0 MS/s |
| Usable per look | 7 MHz | 1.6 MHz |
| Tunes | 1 kHz to 2 GHz (the scanner uses 0.5 to 1300 MHz) | 24 MHz to 1.76 GHz (the scanner uses 24 to 1300 MHz) |
| Antenna inputs | Tuner 1, tuner 2 | One |
| Gain | AGC, LNA state from `--rfgr` | Fixed, `--gain` dB (36.4 by default) |
| Its own steady carriers | Multiples of 24 MHz (120.000, 144.000, ...) | Multiples of 28.8 MHz (144.000, 432.000, ...) |

How to read it: the usable width sets how many tuner positions a sweep
takes, so the same groups take about four times as many positions on an
RTL-SDR, and each retune there costs about 50 ms against the RSPduo's
10 ms. Checked 2 m and 70 cm sweep in about 1.4 s on the RTL-SDR. Groups
outside the radio's range (HF on an RTL-SDR) are grayed out on the page
and never swept. Each radio's clock harmonics go on the skip list as
built-in entries; when the radio changes, the saved list takes the new
radio's and drops the old one's. On an RTL-SDR, every group is on its
one antenna input, whatever the band plan names.

Heard, the skip list and the activity map are kept in the same data
folder whichever radio runs. To keep one radio's history apart, give it
a data folder of its own on the page.

`tools/radio_probe.py` measures an RTL-SDR for its profile: dropped
samples, retune settle, usable width, the center spike, signal and
noise at each gain step, and steady carriers on 2 m and 70 cm. Its
output on another model is worth comparing with the Blog V4's numbers
in `devices.py` before trusting the profile there.

## Starting and stopping

The README's quick start covers the three usual ways to start it: the
application menu, the `sdrscannerpy` command, and the server on its own. Underneath, the program is a web server,
`sdrscannerpy/scanner_server.py`, and the window is a page it serves; the
server can be run on its own, with the page opened in any browser at
http://127.0.0.1:8074/.

The server alone, on the radio:

```bash
cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python sdrscannerpy/scanner_server.py
```

The server on the simulator, no radio:

```bash
cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python sdrscannerpy/scanner_server.py --source sim
```

Server options (`sdrscannerpy/scanner_server.py --help`):

| Option | Default | Effect |
|---|---|---|
| `--source soapy\|sim` | `soapy` | `sim` is a simulated radio: no hardware, settings kept in memory |
| `--radio rspduo\|rtlsdr` | none | Choose the first radio of that kind at start; without it the radio is chosen on the page |
| `--args` | the radio's own | SoapySDR device string; for the RSPduo `driver=sdrplay,mode=ST` (single tuner, required) |
| `--rfgr` | `4` | RSPduo LNA state; 0 is the most gain |
| `--gain` | `36.4` | RTL-SDR tuner gain in dB, AGC off |
| `--host`, `--port` | `127.0.0.1`, `8074` | Where the page is served |
| `--experimental`, `--experimental-classify` | | Accepted and ignored: every check is on the page's Signal chain now |
| `--idle-off S` | `10` | Turn the radio off S seconds after the last page closes; `0` never |
| `--state-dir DIR` | `~/.local/state/sdrscannerpy` | Where settings and logs are kept |
| `--data-dir DIR` | `~/sdrscannerpy` | The data folder used until another is chosen on the page: Heard, the skip list, the program, the activity map and recordings |

### The desktop window

`sdrscannerpy/launcher.py`, which the menu entry and the `sdrscannerpy`
command run, opens the page in a window of its own (a Chrome or Chromium
app window: no tabs, no address bar, its own taskbar entry) and stops the
scanner when the window closes, which closes the radio. Its own browser
profile keeps the window's size and position between runs.

To add it to the application menu, with its icon, and as the command
`sdrscannerpy`, run once with the scanner's Python (again after moving
the repository):

```bash
cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python sdrscannerpy/install_desktop.py
```

It writes `~/.local/bin/sdrscannerpy`,
`~/.local/share/applications/sdrscannerpy.desktop` and the icon under
`~/.local/share/icons/hicolor/`, all per user and following the
freedesktop.org standards, so GNOME, KDE, Xfce and others list it.
`--uninstall` removes all three. Then either click SDRScannerPy in the
menu, or:

```bash
sdrscannerpy
```

| Case | What the launcher does |
|---|---|
| Window closed | Stops the server; the radio closes |
| Ctrl-C in the launcher's terminal | Closes the window and stops the server |
| A scanner already on the port | Opens another window on it and leaves that server running |
| Port held by another program | Stops with a message; `--port` picks another |
| No Chrome or Chromium | Opens the default browser; the server runs until Ctrl-C (its radio turns off 10 s after the last page closes) |
| Started from the menu, no terminal | The server's output goes to `~/.local/state/sdrscannerpy/server.log` |

`--source sim` and `--port` work as for the server; `--server-arg=ARG` passes anything else to it (repeatable; the
`=` is needed for an argument that starts with `--`).

### Stopping, and memory

| What happens | Result |
|---|---|
| Ctrl-C, `kill` (SIGTERM), or closing the terminal window (SIGHUP) | The server stops and closes the radio: `radio: closed`, exit code 0 (after a closed terminal nothing can print) |
| The last page (browser tab) closes | After `--idle-off` seconds the radio turns off (`radio: off, no page open ...`); the server keeps running, and Play on a new page turns the radio back on. A reload in that time keeps it on |
| Ctrl-Z | Only suspends the server: it keeps its memory and the radio. `fg` resumes it; then Ctrl-C |

A stopped server leaves nothing running, and all its memory (about 140
to 160 MB) goes back to the system. A program started from VS Code's
terminal runs inside VS Code's own systemd scope: if any program there
runs out of memory, the kernel kills it and systemd then stops the whole
scope, VS Code included. On a machine short of memory, start the server
(or any large job) in a scope of its own, so an out-of-memory kill stays
there:

```bash
cd ~/git_repos/SDRScannerPy && systemd-run --user --scope -p MemoryMax=3G -p MemorySwapMax=1G ~/.conda/envs/sdrplay_rspduo/bin/python sdrscannerpy/scanner_server.py
```

## Scanner programs

Discovery fills Heard; curating it makes a program. A program lists the
frequencies worth scanning (*picks*), each in the mode known to be
there, the band-plan groups to scan whole, and the frequencies to pass
over (*skips*). The Program tab shows and edits the one program the
scanner keeps; the format is specified in
[program-format.md](program-format.md), so a program can also be
written or read by hand or by another tool.

| To | Do |
|---|---|
| Add a frequency heard | Right-click its row on Heard: *Add to program*. Its mode, group and any CTCSS tone come from what Heard saw there, with the evidence: stops, seconds heard, first and last time, the strongest peak, the voice type and the digital protocol. Adding it again refreshes the evidence |
| Add a skip | Right-click a row on Heard or the Skip list: *Add to program's skips* passes the whole frequency over and takes its picks out. On a *Group by channel* row, *Exclude ... in program* passes over only that tone or access code |
| Include or exclude a talkgroup | Right-click a digital stop on Heard: *Add TG ... to program* (with the stop's access code, when read) or *Exclude TG ... in program* |
| Add a frequency by hand | The row above Picks: the frequency in MHz, its mode (Auto takes the band plan's), its digital mode if known, *analog too* for a channel that carries both, and a name; **Add pick**, or **Add skip** |
| Add a whole group | Right-click its row on Bands to scan: *Add group to program*; or choose it in the list beside Groups and press **Add group** |
| Name, describe | Type in the name box or Notes; each saves when the box is left |
| Edit a pick | Its name, mode, digital mode and *+analog*, tone (empty: any), access code (`NAC 293`, `CC 1`, `RAN 12`; empty: any), talkgroups (separated by commas; empty: every one) and notes, in the row. Changing the mode or digital mode marks it *set* rather than *observed*. A refused edit (a code out of range, a tone or code another pick there already has) says why and puts the box back |
| Edit a skip | Its digital mode, tone, access code and talkgroups narrow it: with none set it passes the frequency over; with some, only what they match. Talkgroups on a skip mute those calls and leave the channel playing |
| Scan whole groups | *Use the checked groups* makes the program's groups the ones checked on Bands to scan; the × beside each takes it out |
| Mark priority channels | Tick *Priority* at the start of a pick's row. Priority picks are watched in **Scan: Discovery + priority** and in **Scan: Program**: a look every 2 seconds while scanning, and they take over another channel when active (**When a priority channel is active**: at the next pause, the default, or at once). The line under the setting counts the picks and the tuner positions a look takes. A priority stop is tagged *priority* in Heard and in the Now panel |
| Scan it | **Scan: Program** in the left panel (or **Scan this program** on the tab); **Scan: Discovery** goes back to the checked groups, and **Scan: Discovery + priority** scans them with the priority picks watched. Program scans only the picks, each in its own mode, and the program's groups, passing over its skips and the skip list. The checked groups and off-grid discovery wait until it is off. Remembered across restarts |
| Keep or share a copy | **Export** saves it as a `.sdrprogram.json` file |
| Start from the sample | **Load** `programs/sample-vhf-uhf.sdrprogram.json` from the repository: national VHF and UHF calling and service channels for the US, no local frequencies |
| Use another | **Load** reads a program file and replaces this one, after asking; a file that is not a valid program is refused with the reason, and the current one is kept. **New** starts an empty one, after asking |

**Which wins.** A stop plays when at least one pick matches it and no
skip does: block wins, however specific the pick. A frequency inside
one of the program's groups with no pick on it counts as picked for
anything, so a skip there excludes only what it names. Until the tone
(up to 1.5 s) or the access code (up to 3 s) that would decide a stop is
read, the stop is silent; a frequency whose picks and skips name neither
plays at once. A stop passed over says why in Heard: *not in the
program: analog, 123.0 Hz*, or *excluded in the program: NAC 456*.

**Talkgroups.** On a digital stop the scanner decides the channel and
dsd-neo the calls. A call plays when its talkgroup is listed on a pick
that matched (or the pick lists none) and on no skip; other calls are
muted and do not hold the stop open. When every digital pick on a
frequency lists its talkgroups, dsd-neo follows only those on a trunked
system.

Every check in the signal chain still applies while a program runs. A
pick's **digital mode** changes what happens on a digital channel:

| Pick | On a stop |
|---|---|
| Digital mode set, *analog* off | Straight to dsd-neo, started for that mode alone, without the half second to two seconds the checks listen first |
| Digital mode set, *analog* on (a System Fusion repeater in automatic mode, which carries both) | Played as analog FM. When the P25 detector (it sees System Fusion's C4FM too), the noise squelch or the non-P25 digital check finds a digital signal, dsd-neo takes it in the pick's mode. When the digital voice stops, the decoder has stopped syncing (a DMR repeater sends idle frames for some seconds after a call) and analog voice comes back, that stop ends and an analog one begins on the same channel. Mark a pick mixed only when it really carries analog: a DMR-only repeater marked mixed can turn analog between calls where the decoder's log is unavailable |
| No digital mode | As in discovery: the checks decide, dsd-neo tries every mode |

A pick added from Heard takes its digital mode from the voice dsd-neo
decoded there, or from the same protocol synced on two or more stops, and
is marked *analog* too when Heard also has analog voice on it. Heard
records, for every digital stop, the mode dsd-neo was started in, how
long the stop took to reach it (`handed_s`) and how long dsd-neo took to
sync (`sync_s`).

**Time to first audio.** Every Heard entry records the parts of the wait
between a signal and hearing it: `sweep_s`, the length of the last full
sweep pass (how long the sweep takes to come back to a frequency);
`admitted_s` on an analog stop, seconds from the stop to its audio
playing, once the checks it was subject to passed; `first_voice_s` on a
digital stop, seconds from the stop to dsd-neo's first decoded voice; and
in `digital`, `p25_header` and `p25_late`, how many P25 transmissions the
stop joined at their header and how many it joined late, the header
already gone.

The program is saved as `program.json` in the data folder on every edit.
In the app window opened by the launcher, the Load and Export file
dialogs (and any other download from the page) open in the data folder
each time the window starts, including a folder given with
`--server-arg=--data-dir=PATH`; browsing elsewhere holds until the window
closes. A data folder chosen on the page takes effect on the dialogs at
the next launch. In an ordinary browser tab the browser's own download
folder applies.
A program usually lists local channels, so keep exported copies outside
any public repository.

## The signal chain in detail

Every check is on the Signal chain panel (see "The page"). The static
and non-P25 digital checks need no download. Speech and music detection
needs its model, and Try the decoder needs dsd-neo; the server's output and the
panel name the command that fetches each.

### Static and non-P25 digital

Two checks, no download and no model. Each stop on a narrow FM channel
found by the scan is measured over its last 2 s of audio:

- **flatness** over 300 Hz to 3 kHz (1 is white noise, 0 a pure tone);
- **level spread**, the standard deviation of 100 ms frame levels in
  dB (speech is bursty; static and digital signals are steady).

| Heard as | Flatness | Spread | Level |
|---|---|---|---|
| Static | 0.65 to 0.96 | under 1.5 dB | any |
| Digital buzz (NXDN-like) | 0.37 to 0.61 | under 1.5 dB | loud, about -18 dBFS |
| Speech | 0.15 to 0.78 | 4 to 14 dB | any |

Spread separates speech from the other two; flatness then separates
static from digital. The static verdict also needs the noise squelch's
reading at 44 dB or more (voice reads 33 to 43), so a quiet carrier or a
P25 channel is never called static, and a steady tone (flatness under
0.3) is left alone. The limits come from recordings checked by ear on
2026-12-21: 18 in the afternoon, all sorted correctly, and 19 static
rejects that evening, 16 right. Of the 3 misses, 2 were voice followed by
a repeater's squelch tail (now handled, below) and 1 was a voice under
static at a spread of 1.95 dB, which is why the limit is 1.5, not 2.
Impulsive static (pops, "rain on a tent", up to 1.9 dB) may now play: a
missed call costs more than a second of static.
Each Heard entry carries the three measures (`flatness`, `spread`,
`rms_db`) for every narrow FM stop with a second of audio, rejected
stops included, so they can be checked against more.

- **Static check**: static is passed over for 30 minutes (and the 5 kHz
  channels beside it with it), or, with its action *Add to skip list*,
  put on the list after three static verdicts in a row, passed over for
  a minute between them. Static after a signal that already played (a
  repeater's squelch tail, a signal fading out) only ends the stop, as
  if quiet, and the channel is passed over like a timed hold's.
- **Non-P25 digital check**: a steady digital buzz is passed over for
  10 minutes, or listed after three in a row. With *Try the decoder* as its
  action it goes to dsd-neo instead, which decodes NXDN and DMR:
  clear voice plays, an encrypted call does not.

With either check on, a channel's audio is held back until the first
verdict: 2 s of audio, or what there is after 3 s. Nothing of a static
or digital stop is heard, and a signal that passes plays from its start,
2 s late. A transmission of under a second plays unjudged. Typed
frequencies are never checked.

### Speech and music detection

The held audio is resampled to 16 kHz and scored every 0.5 s by
YAMNet, a general audio-event model, run with TensorFlow Lite through
`ai-edge-litert`.

- **Speech**, **Music** and **Other sound** are three checks, each
  firing on its class: the stronger of the speech and music scores at
  0.3 or more names a window speech or music; below that it is other
  sound (tones, sirens, data bursts, synthesizer sounds, hiss). The first
  scored window decides; after that, three windows in a row of one class.
  Each class fires once a stop. Other sound never fires on a stop that
  has already scored speech: the windows of neither there are the pauses
  between words and the hiss under them. With Music and Other sound set to Pass
  over, the scanner stays only on speech, which is what the earlier
  "Speech only" setting did; settings saved with that are read that way.
  Typed frequencies are never gated.
- **Record held audio** writes each hold to
  `<UTC>_<MHz>_<mode>.wav` in the recordings folder (25 kHz, mono) and a row in
  its `index.csv` with the voice and music scores, the top class,
  the stop's Heard id and audio measures, and an empty `label` column to
  fill in by hand. The Heard entry names its file in `recording`. A
  stop's audio is recorded from its start, including audio a check held
  back and then rejected.
- **Recordings folder**: where recordings go, `audio_recordings/` in the
  data folder unless set otherwise. Type a folder and press Set (or Enter);
  it is created if missing, refused with a notice if it cannot be
  written to, used from the next stop, and remembered. Decoded digital
  calls go to its `digital/` folder. `tools/review_recordings.py` finds
  it from the scanner's settings.

YAMNet was trained on wideband web audio, not 3 kHz radio channels, so
its scores on scanner audio need measuring; the labeled recordings are
the way to do it. First measurement, FM broadcast on 2026-12-20, 13
stations through the scanner's WFM chain, scored every 0.5 s, and again
band-limited to 300-3000 Hz as NFM or AM audio would be:

| Station audio | Frames over 0.3, full | Band-limited |
|---|---|---|
| Talk, 2 stations | voice 100%, music 0% | voice 95-100% |
| Music, 11 stations | music 89-100% (one 57% before the change below), voice 0% | music 61-100% |

Music is scored over "Music", "Singing", "Choir", "Rapping" and every
genre and mood class: a choral station scored "Vocal music" and "Gospel
music" while "Music" stayed under 0.3. Tone bursts on 2 m (2.1-2.6 kHz)
scored as music too, so on amateur and public-safety channels pass over
Music and Other sound rather than relying on Other sound alone. Narrow audio costs music more than voice. The model and class map are downloaded once into
`sdrscannerpy/models/`, with checksums recorded in `SHA256SUMS` there:

Download the model (once):

```bash
cd ~/git_repos/SDRScannerPy && tools/fetch_yamnet.sh
```

The model folder is gitignored.

### Decode digital and trunking

With the P25 check's action set to **Try the decoder** and the Decoder
row on, a narrow FM channel the P25 check flags (or, with the non-P25
digital check on and set to Try the decoder, a
steady digital buzz) is handed to [dsd-neo](https://github.com/arancormonk/dsd-neo)
(GPL-3.0) instead of being skipped for 10 minutes. dsd-neo decodes P25,
DMR, NXDN and more, and plays the voice it decodes. On a trunked
system's control channel it reads the calls and sends the scanner to
each call's voice channel and back. The Now panel shows the protocol,
the talkgroup and the radio talking, and Heard lists the talkgroups
heard during the stop.

Following a control channel can hold the receiver for hours, since a
busy system is never quiet for long, so the **Trunked control channel**
check (under the Decoder, in the chain's *Is it digital?* group)
decides first. Once dsd-neo names a control
channel, the check passes over it for 5 minutes by default, or skips it
for the slider's time, or adds it to the Skip list. Set to *Follow its
calls*, it stays and follows calls as above. A call already in progress
finishes before the check acts, and a frequency tuned by hand or a
program pick with a digital mode is never checked.

The hold rules stay in charge. A digital channel counts as active while
decoded voice is arriving or dsd-neo reports a call in progress, and for
its first 3 s while dsd-neo locks on.
Once dsd-neo names a P25 control channel and no voice has come, that
grace is 10 s, long enough for most grants: overnight on 2026-12-23/24,
8 of the 11 stops that saw a voice grant saw it within 10 s. After it a
control channel with no call in progress counts as quiet. DMR control
channels keep the 3 s grace: in two hours on 2026-12-21 dsd-neo decoded
no call grant from four of them, and 30 s each visit cost 69 minutes.

| When a signal is found | A digital stop |
|---|---|
| Play s seconds | Stays s seconds, following any calls, then moves on, even mid-call |
| Until the signal stops | Stays while calls continue; moves on once the Hang time passes with no call |
| Hold until Skip, or a typed frequency | Stays until Skip |

On leaving, the channel is passed over like a timed hold's, so the
others get a look; one that gave no voice at all is passed over for a
minute. Two kinds of stop that overnight runs showed give no voice are
left longer:

- **A DMR control channel with no voice** is passed over for 30 minutes.
  DMR grant following does not decode grants yet, and four such channels
  took 145 minutes in 1,034 stops overnight for three short calls.
- **A stop whose only digital syncs are NXDN and dPMR together**, with no
  voice after 4 s, is released as a likely false sync and passed over for
  10 minutes. In 501 such stops overnight none carried voice. NXDN or
  dPMR alone, or either beside P25 or DMR, is held as usual.

Neither applies to a frequency tuned by hand, a program or priority pick,
a seek, or a stop held with Hold.

**An encrypted call moves the stop on at once.** When every call dsd-neo
reports in progress is encrypted and nothing clear has played on the
stop, the scanner moves on as soon as it knows, since nothing on it can be
heard. Heard still records the stop as encrypted, with its system and
talkgroup. A stop that has already played clear voice stays through an
encrypted call; a frequency tuned by hand, a seek and Hold stay too.

The scanner keeps the radio. dsd-neo receives the channel's FM
discriminator over TCP and asks for retunes over the rigctl protocol, on
ports chosen free on 127.0.0.1 at start. The stop's audio from its
first moment, up to 3 s, is kept and sent to dsd-neo first, so the
checks and dsd-neo's own start do not cost the beginning of a call. A
transmission already under way when the scan reaches it is still joined
partway through, and many trunked calls are short: a second or less is
common. A fresh
dsd-neo is started for each digital stop, so one system's state never
carries into the next, and stopped in the background when the stop ends,
so the scan never waits for it (a call it finishes saving as it closes
is still added to that stop's Heard entry); its output goes to
`dsd-neo.log` in the state folder. P25 is recognized by the P25 check
(System Fusion, the same C4FM modulation, should be too); other
protocols (NXDN, DMR, D-STAR) by the non-P25 digital check, or by
their strength: digital modulation reads as "no FM quieting" to the noise
squelch, so with the noise squelch set to Try the decoder, a stop it would reject that
stands 20 dB or more above the floor goes to dsd-neo first (Heard: *found
by: strong signal past the noise squelch*). With no sync within the 3 s
grace it is released as *no FM quieting, no digital sync* and passed over
as noise, its skips doubling as usual. Weaker noise is rejected at once.

dsd-neo decodes P25 Phase 1 and 2, DMR, NXDN and IDAS, D-STAR, System
Fusion, dPMR, ProVoice and M17. It decrypts nothing: an encrypted call
is marked *encrypted voice* in Heard and stays silent. Amateur digital
voice is never encrypted.

With **Record held audio** on, dsd-neo also saves each decoded call as
its own WAV in the recordings folder's `digital/` (8 kHz mono, named by time,
system and talkgroup) and adds a line to `digital/calls.jsonl` in the recordings folder
with the call's length, system, talkgroup and radio. The stop's Heard
entry lists its calls under `calls`, each with its path, and Heard
plays them. `tools/review_recordings.py` puts
every decoded call at the top of its listening page.

dsd-neo comes from its own project's release, never from SDRScannerPy's.
The AppImage's `--install-desktop` downloads it, checks it against the
pinned SHA-256 and unpacks it into `~/.local/share/sdrscannerpy/dsd-neo/`;
`--install-dsd-neo` does that alone. In a git clone, download it once
(16 MB, to `sdrscannerpy/bin/`, gitignored; the script deletes a
mismatch):

```bash
cd ~/git_repos/SDRScannerPy && tools/fetch_dsd_neo.sh
```

### Avoiding false syncs

dsd-neo in its automatic mode tries every protocol it knows. Given hiss,
analog voice or a TV channel, it often reports a moment of NXDN, dPMR or
DMR sync and then decodes nothing. Heard shows that as a protocol list
such as *NXDN, dPMR* or *DMR, NXDN, dPMR* with *no voice decoded*, and no
access code or one read only a few times. A real system shows one
protocol and its access code read again and again.

The routes into the decoder differ in how often they bring in false
syncs:

| Route | False syncs | Setting |
|---|---|---|
| P25 check, Try the decoder | Rare: it recognizes the P25 pattern before handing over | Leave on |
| Program pick with a digital mode | None from other protocols: dsd-neo starts in that mode alone | The way to listen to a known DMR or System Fusion repeater |
| Noise squelch, Try the decoder | Most of them: every strong stop that reads as hiss goes to dsd-neo in automatic mode | Pass over where little DMR or NXDN is on the air, or once those systems are in the program |
| Non-P25 digital, Pass over or Temporary skip | Ends a false-sync stop about a second after dsd-neo names only non-P25 protocols; ends real DMR and NXDN stops the same way | When DMR and NXDN outside the program are not wanted |
| Wide signal on | Removes the stops inside TV channels, each a chance for a false sync | On, especially with UHF T-band checked |

For discovery with digital voice from known repeaters only: those
repeaters in the program with their digital modes, the P25 check on Try
the decoder, the noise squelch on Pass over, and Wide signal on. To hunt
for unknown DMR or NXDN instead, set the noise squelch to Try the decoder
and read Heard afterward for channels that decoded voice. A decoded
call recording shorter than half a second, or with nothing audible in it,
is a few frames rather than a call: it is deleted, and a stop with only
such calls counts as *no voice decoded*.
