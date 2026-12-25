<div class="cover" markdown="1">

<p class="cover-title">SDRScannerPy</p>
<p class="cover-sub">Operator's Manual</p>
<p class="cover-line">Discovery scanning, scanner programs, priority channels and skip lists</p>
<p class="cover-version">For release v0.3.0<br>December 2026</p>

</div>

<div class="frontmatter" markdown="1">

<p class="fm-head">About this manual</p>

This manual is for the operator at the radio. It covers the scanner's
controls and, more than that, the habits that get the most out of them:
how to run a discovery session, how to read what it found, how to turn
that into a program with priority channels, and what belongs on the skip
list.

It describes release v0.3.0. Installing the program is covered in the
README and on the Releases page of the project's repository; this manual
starts with the program installed and a radio plugged in.

The procedures are written as numbered steps. Tables of settings give a
recommended starting point, not a rule: every site, antenna and band is
different, and Heard is the judge of what works at a given station.

Blank log pages at the back are for a paper record of sessions and
channels. A printed log next to the radio is still the fastest way to
note something heard.

<p class="fm-head">Conventions</p>

| Written as | Means |
|---|---|
| **Play** | A button or a control on the page |
| *Until it stops* | A setting's value, as the page shows it |
| Heard | A tab on the right of the page |
| `146.52` | Something typed, or a file name |

Frequencies in examples are national amateur, weather and service
channels. A manual is no place for anyone's local frequencies, and the
same restraint is good practice for any program or log that leaves the
station.

</div>

<div class="toc" markdown="1">

<p class="toc-head">Contents</p>

<!-- TOC -->

</div>

# 1. The scanner in one page

SDRScannerPy is a discovery scanner. It needs no list of channels to
start. It sweeps the band groups that are checked, stops on whatever is
active, decides what the signal is, and keeps a record of every stop in
Heard. Over sessions, the operator's notes, the skip list and a program
built from Heard shape what it listens to next.

The work follows four stages:

| Stage | What happens | Where |
|---|---|---|
| Survey | Sweep the checked groups and stop on activity | Bands to scan, Play |
| Evaluate | Each stop meets the signal chain's checks | Signal chain |
| Investigate | Listen, read Heard, write notes | Heard, recordings |
| Curate | Keep the good channels, skip the useless ones | Program, Skip list |

**Reading the table.** Each row is one stage of a session, in the order
they happen, with the part of the page that does it. The first two run
on their own once **Play** is pressed. The last two are the operator's
work, and they are what make the next session better than the last.

A session that skips the last two stages still finds signals. It just
finds the same useless ones again tomorrow.

## The page

The left panel holds, top to bottom:

1. **The frequency display**, the activity strip and the readout.
2. **The transport buttons**: Play and Stop, Hold, seek, scan, Skip, and
   Add to skip list.
3. **Volume, squelch and the tuning step.**
4. **Scanner behavior**: what is scanned, and how long a stop lasts.
5. **The Signal chain**: every check a stop meets.
6. **Recordings and data**: where Heard, the program and recordings live.

The right panel has tabs: **Bands to scan**, **Heard**, **Skip list**,
**Program** and **Info**. The Info tab carries a built-in reference for
every control; Ctrl-click any control to open it at that control's
description.

The space bar presses **Hold**, except while typing in a box.

## The transport buttons

| Button | What it does |
|---|---|
| **Play** / **Stop** | Radio on and off. The scanner starts with the radio off |
| **Hold** | Stay on the frequency playing now. The checks leave that stop alone |
| **◀** / **▶** | Find the next signal down or up, and hold it |
| **◀◀** / **▶▶** | Scan continuously down or up |
| **Skip** | Leave this channel; pass it over for the *Temporary skip* time |
| **Add to skip list** | Skip this frequency for good and resume |

**Reading the table.** Hold, seek and a typed frequency all override the
signal chain: nothing releases a channel the operator chose. Skip is
temporary and is forgotten at a restart; Add to skip list is permanent
until removed on the Skip list tab.

## Where things are kept

| Folder | Holds |
|---|---|
| `~/sdrscannerpy/` (the data folder) | Heard, the skip list, the program, the activity map, recordings |
| `~/.local/state/sdrscannerpy/` (the state folder) | Settings, `server.log`, `dsd-neo.log`, the window's browser profile |

The data folder can be changed on the page under **Recordings and data**.
A folder per site or per event works well: set one for the field trip,
set the home folder again on return, and each keeps its own Heard, skip
list and program.

Updating the program replaces only the program file. Both folders stay.

# 2. Before a session

A session is only as good as what goes into it. Five minutes here saves
hours of reading Heard later.

## Checklist

1. **Antenna connected and placed.** Note which antenna and where. A
   change of antenna changes everything Heard records, so a session
   compared with another needs the same one.
2. **Radio chosen.** Pick it in the Radio list at the top of the window.
3. **Groups checked.** On **Bands to scan**, check only what this session
   is about. Fewer groups means each is visited more often.
4. **Hold behavior set.** See the table below.
5. **Signal chain reviewed.** See chapter 5.
6. **Record held audio on**, for any session whose results will be
   reviewed by ear.
7. **The computer left alone.** The scanner shares the machine. On a
   computer with little memory, close large programs before a long run
   and do not start heavy jobs during it.
8. **A line in the session log**: date, time, site, antenna, radio,
   groups and settings. A blank log page is at the back of this manual.

## How long a stop lasts

*When a signal is found* sets how long the scanner stays:

| Setting | Behavior | Good for |
|---|---|---|
| *Play s seconds* | Listen s seconds, then move on | A quick survey of a busy band |
| *Hold until Skip* | Stay until Skip or a transport button | Listening to one thing |
| *Until the signal stops* | Stay until the signal has been gone for the hang time | Quiet bands, single transmissions |
| *Until it stops or s seconds* | Whichever comes first | General discovery: the recommended start |
| *Until it stops, then s seconds* | Stay s seconds after the signal ends | Conversations on a repeater |

**Reading the table.** The first column is the setting's name on the
page. *s* is the Seconds slider, 1 to 120. The cap in *Until it stops or
s seconds* keeps a long broadcast or a stuck carrier from holding the
receiver; *Until it stops, then s seconds* does the opposite, waiting
long enough to catch the reply.

**A recommended start for discovery:** *Until it stops or s seconds*
with s at 20 and a hang time of 5 s. That keeps the scan moving while
still letting most transmissions finish.

## Which signal a look stops on

When one look finds several signals, **Next in order** (the default)
takes the next one in frequency. **Strongest first** takes the strongest
and then visits the weaker ones it passed. Strongest first suits a band
with one or two loud local signals among many weak ones; Next in order
treats every channel the same and is the better default for discovery.

# 3. A discovery session

Discovery answers one question: what is on the air here? Run it with as
few assumptions as possible, then let Heard do the talking.

## Procedure

1. **Start with a small set of groups.** A first session on 2 m and
   70 cm amateur, NOAA weather and one service band is easier to read
   than one across everything.
2. **Set the hold** to *Until it stops or s seconds*, s at 20, hang 5 s.
3. **Choose Scan: Discovery** in Scanner behavior.
4. **Turn Find off-grid signals on.** The activity map then finds busy
   spots between the band plan's channels and scans them too.
5. **Press Play** and note the time in the session log.
6. **Let it run.** An hour shows the busy channels. A few hours, across a
   morning, an afternoon and an evening, show the pattern. Activity
   changes with the hour and the day of the week, so a channel quiet at
   noon may be the busiest one at 7 pm.
7. **Spot-check, do not hover.** Glance at the readout and the activity
   strip now and then. Resist skipping things by hand mid-session unless
   they are plainly junk: the point is to see what the scanner does on
   its own.
8. **Press Stop** and note the time.
9. **Export Heard** (Heard tab, **Export**) to a dated file. Heard keeps
   the newest 5,000 stops; an exported copy keeps a session whole.

## What to watch during the session

| Sign | Likely meaning | Action |
|---|---|---|
| The same channel every few seconds, never voice | A control channel, data, or interference | Note it; deal with it at review |
| A bright slice on the activity strip that never moves | A steady carrier or the computer's own noise | Note it; see chapter 6 |
| Long stops with *possible voice* | Tones or beeps with a bursty level | Listen to one |
| Many short digital stops with no voice | False syncs in the digital decoder | See chapter 5 |
| *Also on* listing signals while one plays | Other activity in the tuner's window | Normal; they get their turn |

**Reading the table.** Each row is something seen on the page during a
run, what usually causes it, and what to do. Most of the actions wait
for review: changing settings mid-session makes the session harder to
judge afterward.

## Time of day matters

A channel's worth depends on when it is heard. A trunked system busy
with clear calls in the afternoon can be almost entirely encrypted in the
evening; a repeater silent all day can fill up at net time. Before
skipping or prioritizing anything on the strength of one session, see
it in another session at a different hour.

# 4. Reading Heard

Heard is the session's record. Every stop is there, with its frequency,
group, length, peak level, why it ended and a note.

## Making Heard readable

1. **Turn on Group by channel.** Each frequency and tone, or each access
   code for digital, becomes one row with its stop count, last time and
   total voice. This is the view to triage from.
2. **Sort by frequency** to see a band's layout, or **by latest stop** to
   see what was busy most recently.
3. **Use the voice menu** to show voice of any kind, analog voice,
   digital voice, or stops with no voice. The no-voice view is where skip
   candidates are found.
4. **Show checked out** reveals the stops the checks released before they
   played. Leave it off at first; turn it on when checking whether a
   check is too strict.

## What the tags mean

| Tag beside the group | Meaning |
|---|---|
| *voice analog* | Played, and the speech check scored it as speech |
| *possible voice* | No speech score, but a bursty level: speech, or a repeating beep |
| *voice DMR*, *voice P25*, *voice C4FM (Fusion)* and so on | The decoder decoded voice in that mode |
| *encrypted voice* | Digital calls, all encrypted, so nothing played |
| *trunked* | A trunked system; hovering shows the voice channels followed |
| *priority* | A stop on a priority pick |
| *found by: strong signal past the noise squelch* | A strong stop the noise squelch handed to the decoder |

**Reading the table.** The tags say what the scanner concluded, not what
a person heard. They are a good first sort. The recording is the final
word.

## Labeling by ear

The most useful review is listening. With **Record held audio** on, each
stop has a play button, and a digital stop has one per decoded call.

1. Filter Heard to one group, or one channel.
2. Play each recording.
3. Write a short note in the stop's note field. A fixed vocabulary makes
   notes easy to count later:

| Label | Means |
|---|---|
| copyable | Voice, every word or nearly every word understood |
| marginal | Voice, understood with effort |
| short | Voice, too short to be worth much: a key-up, a single word |
| fragment | Voice, broken into pieces, not copyable |
| no voice | Tone, CW, data, static or a carrier |

**Reading the table.** The labels run from best to worst. *Copyable*
voice is what a scanner is for; the share of a channel's stops that are
copyable is the best single measure of whether it belongs in a program.

A channel whose stops are all *no voice* after a few sessions belongs on
the skip list. One with a steady run of *copyable* is a pick, and maybe a
priority.

## Triage: pick, skip or watch

For each channel in Group by channel, decide one of three:

| Decision | When | Do |
|---|---|---|
| **Pick** | Copyable voice, more than once | Right-click: *Add to program* |
| **Skip** | Never voice over several sessions at different hours | Add to the skip list or the program's skips (chapter 6) |
| **Watch** | Too little evidence either way | A note, and another session |

**Reading the table.** *Watch* is the honest answer for most channels
after one session. Skip only on evidence; a skipped channel stops
producing the evidence that might have saved it.

# 5. The signal chain

Every stop meets the signal chain: a list of checks, each asking one
question. The first check that fires decides what happens. Whatever no
check drops, plays.

## The checks, in order

| Check | Asks | Fires on |
|---|---|---|
| Skip list | Should it stop here at all? | An entry on the Skip list |
| Wide signal | Should it stop here at all? | A stop inside a wide signal, such as a TV channel |
| P25 check | Is it P25? | A P25 Phase 1 signal (System Fusion looks the same) |
| Noise squelch | Is it only noise? | Audio with no FM quieting |
| Non-P25 digital | Is it another digital mode? | A steady digital buzz that is not P25 |
| Trunked control channel | Is it a control channel? | A trunked system's control channel, once the decoder names one |
| Static | Is it static? | Flat, steady audio with no FM quieting |
| Steady carrier | Is it a dead carrier? | A carrier with no audio, after 10 s |
| Speech, Music, Other sound | What does it sound like? | The sound classifier's verdict |

**Reading the table.** The checks run from the most certain, a frequency
on a list, to the most a matter of opinion, a sound classifier. Each row
has an on/off switch and an action on the page. Checks marked
*experimental* on the page work and are still being tuned.

## The actions

| Action | Effect |
|---|---|
| *Play and classify* | Keep playing; write the verdict in Heard. For learning what a check makes of a band |
| *Pass over* | Leave it for the check's own time |
| *Temporary skip* | Leave it for the *Temporary skip* slider's time |
| *Add to skip list* | Skip it for good, marked *automatic* |
| *Try the decoder* | Hand it to the digital decoder |

**Reading the table.** The actions run from gentlest to harshest, with
*Try the decoder* off to one side. A new band is best met with gentle
actions; harsher ones come once the band is known.

## Recommended starting settings

| Check | Action to start with | Why |
|---|---|---|
| P25 check | *Try the decoder* | Rarely wrong, and clear P25 voice is often the best digital audio |
| Noise squelch | *Pass over* | *Try the decoder* here brings in most false digital syncs |
| Non-P25 digital | *Try the decoder* where DMR or NXDN is wanted; *Pass over* elsewhere | It ends false-sync stops quickly either way |
| Trunked control channel | *Follow its calls* to explore; *Pass over* once the system is known | Following can hold the receiver a long time |
| Static | *Pass over* | 30 minutes away is about right for static |
| Steady carrier | *Pass over* | |
| Speech | *Play and classify* | Never drop speech |
| Music, Other sound | *Pass over* on amateur and service bands | Tone bursts and data score as music or other sound |

**Reading the table.** These are starting points for VHF and UHF
discovery with the decoder installed. The second column is the setting
to choose on the Signal chain panel; the third is the reason. Change one
at a time, and note the change in the session log, so its effect shows
in Heard.

## Digital voice and the decoder

The decoder, dsd-neo, decodes P25 Phase 1 and 2, DMR, NXDN, D-STAR,
System Fusion, dPMR and more. It decrypts nothing. An encrypted call is
marked *encrypted voice* in Heard and stays silent, and since v0.3.0 the
scanner moves on as soon as every call on a stop is encrypted and
nothing clear has played. Amateur digital voice is never encrypted.

**False syncs.** In its automatic mode the decoder tries every protocol.
Given hiss or analog voice it often reports a moment of NXDN, dPMR or
DMR sync and decodes nothing. In Heard that looks like a protocol list
such as *NXDN, dPMR* with *no voice decoded*, and no access code. A real
system shows one protocol and its access code read again and again.

| Route into the decoder | False syncs | Setting |
|---|---|---|
| P25 check | Rare | Leave on *Try the decoder* |
| A program pick with a digital mode | None from other modes | The way to listen to a known digital repeater |
| Noise squelch | Most of them | *Pass over*, unless hunting unknown DMR or NXDN |
| Wide signal check | Removes stops inside TV channels | On |

**Reading the table.** Each row is one way a stop reaches the decoder,
how often it brings in a false sync, and the setting that keeps them
down. The second row is the strongest tool: once a digital repeater is
known, put it in the program with its mode.

## Trunked systems

On a trunked system's control channel the decoder reads the call grants
and sends the scanner to each call's voice channel and back. A busy
system is never quiet for long, so following one can hold the receiver
for hours. The *Trunked control channel* check decides first:
*Pass over* leaves it for 5 minutes; *Follow its calls* stays.

A P25 control channel gets 10 seconds with no voice before it counts as
quiet; most grants come within that. A DMR control channel with no voice
is passed over for 30 minutes, because the decoder does not yet follow
DMR grants.

Following a call retunes to the voice channel whether or not that
channel is on the skip list. A voice channel that never decodes on its
own can therefore be skipped without losing the calls followed to it.

# 6. Skips: what to pass over

The skip list is the scanner's memory of what is not worth a stop. Every
stop it saves is a few seconds given to something that might be voice.

## Three ways to skip

| Kind | Lasts | Applies | Use for |
|---|---|---|---|
| **Temporary skip** | The *Temporary skip* time, 1 minute to 2 hours; gone at a restart | Everywhere | Something busy and dull right now |
| **Skip list** | Until removed | Everywhere, discovery and program | Junk that is always junk |
| **Program skip** | Until removed from the program | While the program runs | Narrow exclusions: one tone, one code, one talkgroup |

**Reading the table.** The skip list is blunt: a frequency, or a range,
passed over always. A program skip can be precise, passing over only a
tone, an access code or a mode on a frequency, and leaving the rest.
Temporary skips count down in radio time by default, so a 30-minute
skip lasts 30 minutes of scanning however long the radio is off.

## Adding to the skip list

- **While it plays:** press **Add to skip list**.
- **From the Skip list tab:** type a frequency (`146.52`) or a range
  (`488-494`) in the box at the top.
- **Into the program instead:** right-click the row on Heard or the Skip
  list, *Add to program's skips*.

Every entry has a reason and a note field. Write the reason. A skip with
no reason is hard to judge a year later.

## Built-in skips

The list starts with the radio's clock harmonics: frequencies where the
radio hears its own internal clock, such as multiples of 24 MHz on an
SDRplay RSPduo or 28.8 MHz on an RTL-SDR. These are not signals. They are
marked *built in* and survive *Clear all*.

## What usually belongs on the skip list

| Seen in Heard | What it usually is | Skip? |
|---|---|---|
| A digital stop on nearly every visit, many visits, never any voice | A data channel, a DMR control channel, or a site that sends only data | Yes, after several sessions at different hours |
| Many stops showing only *NXDN, dPMR* syncs, no access code, never voice | False syncs on hiss or a nearby signal | Yes |
| The voice channel of a trunked system that never decodes on a direct stop | Calls that only make sense from the control channel | Yes; followed calls still reach it |
| A fixed bright slice on the activity strip, steady carrier, no audio | The computer, a power supply, an LED driver, a neighbor's device | Yes, after the dummy-antenna test below |
| A channel inside a TV broadcast channel | The TV signal, not a voice channel | Leave the Wide signal check on rather than skipping by hand |
| Static, again and again, on one channel | Local noise | Usually the Static check handles it |

**Reading the table.** The first column is the pattern to look for in
Heard's Group by channel view, the second what it usually turns out to
be, and the third whether to skip it and when. The common thread is
*never voice, many visits, more than one session*. A single quiet
session is not enough.

## What usually does not

| Seen in Heard | Why to keep it |
|---|---|
| A control channel that has carried voice even a few times | Some systems put calls on the control channel; those are often copyable |
| An amateur repeater with digital syncs and no decoded voice | Probably a mode the decoder does not handle. Listen by hand, look it up, and leave it |
| A P25 control channel whose followed calls are good at some hours | Set the trunk check to *Pass over* at the bad hours instead |
| A busy channel with plenty of voice | Busy is the point |
| Anything with a single session's evidence | Not enough to judge |

**Reading the table.** Each row is a pattern that looks like a skip
candidate and is usually not one, with the reason. Most of them come
down to time of day: a channel's bad hours are not all its hours.

## The skip-candidate rule

A rule that has worked well on real runs:

> Skip a frequency when it was digital on 90% or more of its visits,
> was stopped on 50 times or more, and gave no voice at all, across at
> least three sessions at different hours.

On one station's 20 hours of runs in December 2026, that rule found 11
frequencies out of 519 heard. Even under v0.3.0's hold rules, which
already shorten such stops, those 11 took about a quarter of all the time
spent on stops that gave no voice. Skipping them gave that time back to
everything else.

Apply the rule, then go down the "does not" table above before adding
each one.

## The dummy-antenna test

Some signals come from the station itself: the computer, its USB hub, a
monitor, a phone charger. To find them:

1. Disconnect the antenna, or replace it with a 50-ohm dummy load.
2. Run a short discovery session, 15 to 30 minutes, over the usual
   groups.
3. Whatever Heard records now is coming from inside the station.
4. Skip those frequencies, with the reason *local interference*, or
   better, find the source and move or filter it.

Repeat the test after adding equipment to the station.

## Talkgroups that are always encrypted

A trunked system can carry a mix of clear and encrypted talkgroups. One
that is encrypted every time it is heard will not become clear. Two
choices:

- **In the program**, right-click its stop on Heard: *Exclude TG ... in
  program*. Its calls are muted. The channel itself still plays other
  talkgroups.
- **Leave it to the scanner.** Since v0.3.0 an encrypted call moves the
  stop on at once when nothing clear has played.

Where one system gives almost nothing but encrypted calls at certain
hours, setting the trunk check to *Pass over* for those hours saves the
most time.

## Keeping the skip list healthy

- **Review it now and then.** Systems change. A skip from last year may
  hide a new repeater today.
- **Export it** (Skip list tab, **Export**) after a batch of changes,
  with the date in the file name. **Import** merges a saved copy back.
- **Use the same skips on both sides of a comparison.** When comparing
  two settings, two antennas or two releases, apply the same skip list to
  both runs.

# 7. Building a program

Discovery fills Heard; curating it makes a program. A program lists the
frequencies worth scanning (picks), each in the mode known to be there,
the band-plan groups to scan whole, and the frequencies to pass over
(skips). **Scan: Program** then scans only those.

## Procedure

1. **Start from evidence.** Open Heard with Group by channel and the
   voice filter on voice of any kind.
2. **Add picks from Heard.** Right-click a channel: *Add to program*. The
   pick takes its mode, group, tone and evidence from what Heard saw:
   stops, seconds heard, first and last time, the strongest peak, the
   voice type and the digital protocol.
3. **Name each pick** on the Program tab: a repeater's name, a net, a
   service. A list of names reads far better than a list of numbers.
4. **Add whole groups** where every channel matters, such as NOAA
   weather: right-click the group on Bands to scan, *Add group to
   program*.
5. **Add skips** for what the program should pass over (chapter 6).
6. **Check the digital picks** (below).
7. **Export a copy** (Program tab, **Export**) as a `.sdrprogram.json`
   file, with the date in its name.
8. **Choose Scan: Program** and run it for a session. Heard shows what it
   stopped on and why, as before.

## Tones, codes and talkgroups

| On a pick | Effect | Use when |
|---|---|---|
| CTCSS tone | Stops only when that tone is present | Two users share a frequency with different tones, or a repeater is plagued by interference |
| Access code (NAC, color code, RAN) | Plays only that system | Two digital systems share a frequency |
| Talkgroups | Plays only those talkgroups' calls | A busy trunked system with a few interesting talkgroups |
| Digital mode | Starts the decoder in that mode at once | Any known digital repeater |
| *analog too* | The channel carries both analog and digital | A System Fusion repeater in automatic mode, and nothing else |

**Reading the table.** Each row is a field on a pick, what it does, and
when to set it. Empty means *any*: a pick with no tone stops on any
signal there, and one with no talkgroups plays every call.

**Block wins.** A stop plays when at least one pick matches it and no
skip does. A skip beats a pick however specific each is. A skip of one
access code passes that code over even beside a pick that names it.

## Digital picks done right

- **Set the digital mode.** A pick with its mode set goes straight to the
  decoder in that mode: no half second to two seconds of checks first,
  and no false syncs from other modes.
- **Mark *analog too* only for a channel that really carries analog.** A
  DMR-only repeater marked mixed can flip to analog between calls.
- **Set the access code** when Heard read one consistently. It keeps a
  neighboring system on the same frequency out.

# 8. Priority channels

A priority channel is one where missing a transmission costs something.
The scanner watches priority picks every 2 seconds while it scans, and
switches to one when it becomes active, even with another channel
playing.

## What deserves priority

| Good priority channels | Poor priority channels |
|---|---|
| The repeater the operator uses most | Every repeater in the county |
| A national or local calling frequency, such as 146.52 MHz | A busy channel that is active most of the time |
| NOAA weather, during severe weather | A channel with little copyable voice |
| An event's channels, for the event's duration | A control channel or a data channel |

**Reading the table.** The left column is the kind of channel that
earns priority, the right the kind that does not. A priority channel
should be quiet most of the time and important when it is not. A busy
one would take over the scan constantly.

## Keep the list short

Every priority pick costs a look every 2 seconds. The line under the
priority setting counts the picks and the tuner positions a look takes.
Fewer positions are better: picks that sit close together share one
position. Three to five priority picks is a sensible ceiling; one or two
is better.

## Procedure

1. **Make it a pick first**, from Heard, with its tone or access code set
   so co-channel users do not trigger it.
2. **Tick Priority** at the start of its row on the Program tab.
3. **Choose when it takes over.** *When a priority channel is active*:
   *at the next pause* (the default) waits for the playing stop to pause;
   *at once* cuts in. At the next pause suits most listening; at once
   suits an event or severe weather.
4. **Choose the scan mode.**
   - **Scan: Discovery + priority** keeps discovering on the checked
     groups while watching the priority picks. This is the mode for
     everyday listening.
   - **Scan: Program** watches them while scanning the program.
5. **Test it.** Make a short test transmission on the channel, under the
   operator's own callsign and within the license's privileges, with the
   scanner on another channel. It should switch within a few seconds.
   Heard tags the stop *priority*.

A priority stop leaves the scan's place unchanged: when it ends, the scan
resumes where it was. A typed frequency, a seek, Hold and another
priority stop are never taken over.

# 9. Sessions that build on each other

The scanner improves with use only if each session is planned against
the last.

## A week of discovery

| Day | Session | Purpose |
|---|---|---|
| 1 | Discovery, afternoon, few groups | First look |
| 2 | Discovery, evening, same groups | The other half of the day |
| 3 | Review both, label by ear, triage | Picks, skips, watch list |
| 4 | Discovery with new skips | Confirm the skips cost nothing |
| 5 | Program with first picks | Does the program find what Heard found? |
| 6 | Discovery + priority, a weekend day | Everyday listening, with priority picks |
| 7 | Dummy-antenna test, review | Local interference; tidy the skip list |

**Reading the table.** One row per day, in order. It is an outline, not a
schedule: the point is alternating listening with review, and seeing each
band at more than one time of day before deciding anything.

## Comparing two settings fairly

To learn whether a setting helps, compare it with care:

1. **Change one thing.** Everything else equal: antenna, groups, skips,
   hold behavior.
2. **Run each for the same length** of time.
3. **Mind the hour.** Activity changes through the day. The best design
   runs each setting at the same hours on different days, or swaps their
   order on a second day.
4. **Compare per stop, not per hour.** "Seconds spent on each stop that
   gave no voice" is fair across busy and quiet hours; "minutes of voice
   per hour" mostly measures how busy the hour was.
5. **Listen.** The labels from chapter 4 tell whether more stops meant
   more copyable voice.
6. **Write it down** in the session log, including what went wrong.

# 10. Troubleshooting

| Symptom | Check |
|---|---|
| No radio in the Radio list | Run the program with `--check` in a terminal. It lists each driver found and why any did not load |
| The decoder rows say dsd-neo is missing | Run the program with `--install-dsd-neo` |
| Speech, Music and Other sound say their model is missing | The release program carries the model; a source install needs it downloaded once |
| The scan sits on one channel | Hold may be on (space bar), or the channel was typed in; press ▶▶ or Skip |
| Endless digital stops with no voice | False syncs: set the noise squelch to *Pass over* (chapter 5) |
| A trunked system holds the receiver | Set *Trunked control channel* to *Pass over* |
| The same carrier every sweep | Skip it; run the dummy-antenna test |
| The computer is slow during a run | Close other large programs; the scanner and its window need room |
| A second window will not open | Only one scanner runs at a time; the open window is brought forward |

**Reading the table.** Each row is a symptom and the first thing to
check. The scanner's own output goes to `server.log` in the state
folder, and the decoder's to `dsd-neo.log` there; both are kept to size
automatically.

## Updating

1. Close the scanner.
2. Download the new release over the old file.
3. Check it against the release's `SHA256SUMS`.
4. Run it once with `--install-desktop`.

Heard, the skip list, the program, recordings and settings all stay.

<div class="forms" markdown="1">

# Session log

<table class="form">
<tr><th class="w-date">Date</th><th class="w-time">Start / stop</th><th class="w-site">Site, antenna, radio</th></tr>
<tr><td></td><td></td><td></td></tr>
<tr><th colspan="3">Groups, scan mode, hold setting, signal chain changes</th></tr>
<tr class="tall"><td colspan="3"></td></tr>
<tr><th colspan="3">Notes: what was heard, what went wrong</th></tr>
<tr class="taller"><td colspan="3"></td></tr>
</table>

# Session log

<table class="form">
<tr><th class="w-date">Date</th><th class="w-time">Start / stop</th><th class="w-site">Site, antenna, radio</th></tr>
<tr><td></td><td></td><td></td></tr>
<tr><th colspan="3">Groups, scan mode, hold setting, signal chain changes</th></tr>
<tr class="tall"><td colspan="3"></td></tr>
<tr><th colspan="3">Notes: what was heard, what went wrong</th></tr>
<tr class="taller"><td colspan="3"></td></tr>
</table>

# Session log

<table class="form">
<tr><th class="w-date">Date</th><th class="w-time">Start / stop</th><th class="w-site">Site, antenna, radio</th></tr>
<tr><td></td><td></td><td></td></tr>
<tr><th colspan="3">Groups, scan mode, hold setting, signal chain changes</th></tr>
<tr class="tall"><td colspan="3"></td></tr>
<tr><th colspan="3">Notes: what was heard, what went wrong</th></tr>
<tr class="taller"><td colspan="3"></td></tr>
</table>

# Session log

<table class="form">
<tr><th class="w-date">Date</th><th class="w-time">Start / stop</th><th class="w-site">Site, antenna, radio</th></tr>
<tr><td></td><td></td><td></td></tr>
<tr><th colspan="3">Groups, scan mode, hold setting, signal chain changes</th></tr>
<tr class="tall"><td colspan="3"></td></tr>
<tr><th colspan="3">Notes: what was heard, what went wrong</th></tr>
<tr class="taller"><td colspan="3"></td></tr>
</table>

# Channel notes

<table class="form channels">
<tr><th class="w-mhz">MHz</th><th class="w-code">Tone / code</th><th>What it is</th><th class="w-dec">Pick, skip, watch</th></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
</table>

# Channel notes

<table class="form channels">
<tr><th class="w-mhz">MHz</th><th class="w-code">Tone / code</th><th>What it is</th><th class="w-dec">Pick, skip, watch</th></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
<tr><td></td><td></td><td></td><td></td></tr>
</table>

</div>

<div class="quickref" markdown="1">

# Quick reference

| To | Do |
|---|---|
| Start and stop the radio | **Play** / **Stop** |
| Stay on this channel | **Hold**, or the space bar |
| Leave it for a while | **Skip** |
| Never stop here again | **Add to skip list** |
| Tune a frequency | Type it in the display, Enter |
| Next signal up or down, and hold | **▶** / **◀** |
| Note a stop | Click its frequency or note on Heard |
| Keep a channel | Right-click on Heard: *Add to program* |
| Exclude one tone or code | Right-click a channel row: *Exclude ... in program* |
| Make it priority | Tick *Priority* on its program row |
| Everyday listening | **Scan: Discovery + priority** |
| Look up a control | Ctrl-click it |

| Recommended start | Value |
|---|---|
| When a signal is found | *Until it stops or s seconds*, 20 s, hang 5 s |
| P25 check | *Try the decoder* |
| Noise squelch | *Pass over* |
| Speech | *Play and classify* |
| Music, Other sound | *Pass over* |
| Record held audio | On, for any session to be reviewed |

</div>
