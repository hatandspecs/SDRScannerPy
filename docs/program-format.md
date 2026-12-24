# Scanner program format

A scanner program is the curated result of discovery: the frequencies worth
scanning, each with the mode known to be there, the band-plan groups to scan
whole, and the frequencies to pass over. It is one JSON file, readable and
writable by hand or by any program. The machine-readable form of this
specification is [program.schema.json](program.schema.json) (JSON Schema,
draft 2020-12).

The scanner keeps one working copy, `program.json` in its data folder
(`~/sdrscannerpy/` unless another is chosen on the page). The
Program tab edits it, Load replaces it from a file, and Export downloads it.
A program usually lists local channels, so it belongs with the data and not
in a repository.

## Example

A complete program ships with the repository:
[programs/sample-vhf-uhf.sdrprogram.json](../programs/sample-vhf-uhf.sdrprogram.json),
national VHF and UHF calling and service channels for the US. A shorter
one:

```json
{
  "format": "sdrscannerpy-program",
  "version": 2,
  "name": "Club nets",
  "created": "2026-12-22T18:00:00Z",
  "modified": "2026-12-22T18:20:00Z",
  "notes": "Two meters and the national calling frequency.",
  "groups": ["noaa"],
  "picks": [
    {
      "hz": 146520000,
      "mode": "NFM",
      "name": "2 m calling",
      "source": "observed",
      "group": "2m",
      "evidence": {"stops": 14, "heard_s": 61.5, "first": "2026-12-20T14:02:11Z",
                   "last": "2026-12-22T17:40:03Z", "peak_db": -31.2, "voice_type": "analog"}
    },
    {
      "hz": 146940000,
      "mode": "NFM",
      "name": "Club repeater",
      "tone": 100.0,
      "source": "set"
    },
    {
      "hz": 147105000,
      "mode": "NFM",
      "name": "DMR repeater",
      "digital": "DMR",
      "source": "observed"
    },
    {
      "hz": 446500000,
      "mode": "NFM",
      "name": "Fusion repeater, automatic mode",
      "digital": "YSF",
      "analog": true,
      "source": "set"
    },
    {
      "hz": 441000000,
      "mode": "NFM",
      "name": "P25 repeater, club talkgroups",
      "digital": "P25",
      "code": {"kind": "NAC", "value": 291},
      "talkgroups": [10, 20],
      "source": "set"
    }
  ],
  "skips": [
    {"hz": 145000000, "why": "Birdie from the shack computer"},
    {"hz": 146940000, "tone": 123.0, "why": "A distant repeater on the same frequency"},
    {"hz": 441000000, "talkgroups": [30], "why": "Linked net, heard elsewhere"}
  ]
}
```

The codes and talkgroups above are made up. `291` is NAC `123` in hex.

## Top level

| Field | Type | Required | Meaning |
|---|---|---|---|
| `format` | string | yes | Always `"sdrscannerpy-program"`. A file without it is not a program. |
| `version` | integer | yes | `2`. A reader refuses a version newer than it knows. Version 1 files read unchanged. |
| `name` | string, up to 120 characters | no | Shown on the Program tab and used for the exported file's name. |
| `created`, `modified` | string | no | UTC in ISO 8601 (`2026-12-22T18:00:00Z`). The scanner rewrites `modified` on every edit. |
| `notes` | string, up to 4,000 characters | no | Free text. |
| `groups` | array of strings | no | Band-plan group ids, each scanned whole. |
| `picks` | array of objects | no | Single frequencies scanned as channels. |
| `skips` | array of objects | no | What is passed over while the program runs: a frequency, or only what matches the skip's conditions there. |

## Picks

| Field | Type | Required | Meaning |
|---|---|---|---|
| `hz` | integer | yes | Frequency in whole hertz, 100 kHz to 10 GHz. |
| `mode` | string | yes | One of `NFM`, `AM`, `WFM`, `USB`, `LSB`. |
| `name` | string | no | A label, such as a repeater's name. |
| `notes` | string | no | Free text. |
| `tone` | number | no | CTCSS tone in Hz. With it set, the scanner stops only when that tone (or another pick's tone on the same frequency) is present. Absent: any signal stops it. |
| `digital` | string | no | Its digital mode, when known: `P25`, `DMR`, `YSF` (System Fusion), `DSTAR`, `NXDN48`, `NXDN96`, `NXDN` (either width), `dPMR` or `M17`. Needs `mode` `NFM`. |
| `analog` | boolean | no | With `digital` set: analog voice uses the channel too, as on a System Fusion repeater in automatic mode. Absent: `false`. |
| `code` | object | no | The access code it must carry: `{"kind": "NAC", "value": 291}`. `kind` is `NAC` (P25 network access code, 1 to 4094, written in hex on the page as `NAC 123`), `CC` (DMR color code, 0 to 15) or `RAN` (NXDN radio access number, 0 to 63). Needs `mode` `NFM`; with `digital` set, the code must be that mode's. Absent: any code. |
| `talkgroups` | array of integers | no | The talkgroups whose calls play, up to 64. A call on another talkgroup, or a call that names none, is muted. Needs `mode` `NFM`. Absent: every talkgroup. |
| `priority` | boolean | no | A priority channel: watched in Discovery + priority and while the program runs, and switched to when active, even with another channel playing. Its tone and code still decide whether it plays. Absent: `false`. |
| `group` | string | no | The band-plan group it was heard in. Informational. |
| `source` | string | no | `observed`: the mode came from what was heard. `set`: entered or changed by hand. Defaults to `set`. |
| `evidence` | object | no | What Heard recorded there when it was added: `stops`, `heard_s` (seconds open, summed), `first` and `last` (UTC), `peak_db`, `voice_type`, `protocol`. Informational, refreshed by adding the frequency again. |

A pick is named by its frequency, tone and code. One `hz` may appear once
per tone and code: for users who share a frequency with different tones,
for two P25 systems on one frequency with different NACs, and once with
neither. Talkgroups are a field of a pick, not part of its name. With
several picks on one frequency the scanner plays a stop that matches any of
them and credits it (its Heard group) to the pick it matched; a pick there
with no tone and no code matches any signal.

A tone belongs to analog and a code to digital. A pick with a tone and no
`digital` is an analog channel. A pick with `digital`, a `code` or
`talkgroups` matches a digital signal, and an analog one only with
`analog` true.

## Skips

| Field | Type | Required | Meaning |
|---|---|---|---|
| `hz` | integer | yes | Frequency in whole hertz. |
| `why` | string | no | The reason, shown on the Program tab. |
| `notes` | string | no | Free text. |
| `digital` | string | no | Pass over only this digital mode there. |
| `tone` | number | no | Pass over only an analog signal with this CTCSS tone. |
| `code` | object | no | Pass over only this access code, as in a pick. |
| `talkgroups` | array of integers | no | Mute only these talkgroups' calls there. The channel itself still plays. |

A skip covers 3 kHz either side of `hz`, as the skip list does. A skip with
no conditions passes the frequency over, and the frequency's picks go when
it is added. A skip with conditions passes over only what matches them and
sits beside the picks on its frequency. A skip is named by its frequency,
digital mode, tone and code.

## Which wins: block wins

A stop plays when at least one pick matches it and no skip does. An empty
condition means any. A skip beats a pick however specific each is: a skip
of NAC 456 passes NAC 456 over even beside a pick that names it. A
frequency inside one of the program's groups with no pick on it counts as
picked with no conditions, so a skip there excludes only what it names.

The same rule applies per call on a digital stop. A call plays when a pick
that matched the channel lists its talkgroup (or lists none) and no skip
lists it.

Until the scanner has read what decides a stop (a tone takes up to 1.5 s,
an access code up to 3 s), the stop is held silent. It decides as soon as
every possible reading would give the same answer, so a frequency whose
picks name no tone or code plays at once. A tone or code not read by then
counts as absent.

## Group ids

Group ids are the `id` values of the band plan in `sdrscannerpy/bands.py`,
for example `2m`, `70cm`, `noaa`, `murs`, `air`, `marine`, `frs_gmrs`. An id
the scanner does not know is kept in the file and not scanned, so a program
written against a newer band plan still loads.

## Reading and writing rules

- Frequencies are integers in hertz, never strings or MHz, so they compare
  exactly.
- Readers keep fields they do not know, at the top level and inside picks
  and skips, and write them back unchanged. A program passed through a reader
  loses nothing.
- Writers sort `picks` and `skips` by `hz`. Readers do not rely on the order.
- Text is UTF-8. The scanner writes the file with two-space indentation.

## What running a program does

With **Scan this program** lit on the Program tab, the scanner scans the
picks, each in its own mode, plus every channel of the program's groups. It
passes over the program's skips as well as the skip list, and ignores the
groups checked on Bands to scan and off-grid discovery. Every check in the
signal chain still applies. Turned off, the scanner goes back to the checked
groups. The choice is remembered across restarts.

Picks with `priority` true are watched while the program runs, and also
in **Discovery + priority**, which scans the checked groups. The scanner
plans its own tuner positions for them, each clear of the window's DC
mask, and looks at them every 2 seconds while it sweeps. While another
stop plays, a priority pick inside the tuner's window is watched from the
samples already read; one outside it gets a look every 2 seconds, a gap of
a few tens of milliseconds in the audio, except on a digital stop. An
active priority pick takes over at the playing stop's next pause, or at
once with **When a priority channel is active: At once**. A typed or
stepped frequency, a seek, Hold, and another priority stop are never
taken over. A priority stop leaves the scan's place unchanged: the scan
resumes where it was.

A pick with a `digital` mode is decoded by dsd-neo started for that mode
alone, rather than trying every mode in turn:

| Pick | What happens on a stop |
|---|---|
| `digital` set, `analog` absent or false | Handed to dsd-neo at once, without the noise, P25 or digital checks' half second to two seconds of listening first |
| `digital` set, `analog` true | Listened to as any narrow FM channel: analog voice plays. When the P25 detector (which sees four-level FSK, so System Fusion's C4FM too), the noise squelch or the non-P25 digital check finds a digital signal, it goes to dsd-neo in the pick's mode. Once dsd-neo has decoded no voice and logged no sync for a second (a DMR repeater's idle frames after a call keep it digital) and the channel reads as FM voice for half a second, the digital stop ends and an analog stop begins on the same channel |
| no `digital` | The signal chain as configured, dsd-neo in its automatic mode |

On a digital stop for a program with codes or talkgroups, the scanner
decides the channel and dsd-neo decides the calls. dsd-neo is started with
what it can enforce exactly: receive filters for the codes
(`--nac-allow`, `--nac-block` and the DMR and NXDN equivalents), and a
talkgroup list in which picked talkgroups are allowed and skipped ones are
locked out. When every digital pick on the frequency lists its talkgroups,
the list also locks out every other talkgroup and dsd-neo follows only the
listed ones on a trunked system. What dsd-neo cannot be told exactly (a
skipped talkgroup tied to one code) the scanner checks per call and mutes.
Discovery scanning never filters by code or talkgroup; it records them in
Heard.

Without dsd-neo installed, `digital`, `code` and `talkgroups` are kept and
ignored. A pick added from
Heard takes its `digital` mode from the voice decoded there, or from the
same protocol synced on two or more stops; `analog` is set when Heard also
has analog voice on it.

A pick outside the radio's tuning range is kept in the program and not
scanned. An RTL-SDR, for instance, has no HF.

## Versioning

Additions that older readers can ignore (a new optional field) keep the
version. A change that would make an older reader misread a file (a field
whose meaning changes, a new required field) raises it, and older readers
refuse the file rather than guess.

Version 2 added `code` and `talkgroups` to picks and conditions to skips. A
version 1 reader would ignore a skip's conditions and pass the whole
frequency over, so the version was raised. A version 1 file reads as
version 2 unchanged: its skips have no conditions and still mean the whole
frequency.
