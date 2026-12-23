# SDRScannerPy design principles

What the project is for, how it is meant to be used, and the principles
that decide what gets built. The [README](../README.md) has the overview
and the status of each feature; [how-it-works.md](how-it-works.md) has
the signal processing.

## What SDRScannerPy is

An experimental, open-source SDR **discovery scanner**. It is turned on,
surveys configured portions of the spectrum, discovers activity,
evaluates what it encounters, and builds a record of the local RF
environment.

**Turn it on, scan, discover, evaluate, and log.**

It does not need to be told every frequency of interest before it starts.
It finds activity by observation; the operator then reviews what was
found, decides what is interesting, changes the scanner's behavior, and
carries those decisions into later sessions.

It is a personal engineering project driven by amateur-radio interest
and curiosity, not a product. There is no market position, customer
feature list, or user population to optimize for. A feature is worth
building when it makes exploring radio activity more productive,
informative or interesting, even if only a few technically minded radio
enthusiasts would use it. Coding agents accelerate implementation,
testing and documentation; objectives, architecture, signal-processing
judgment, experiments and validation remain with the author.

It is not intended to be a programmed-channel scanner, a public-safety
monitoring product, a front end for a regional frequency database, or a
general-purpose SDR receiver that duplicates every feature of one.

## The operating model

1. Start SDRScannerPy.
2. Select the radio and the frequency ranges to survey.
3. Let it survey those ranges.
4. It detects and evaluates activity.
5. It plays or decodes the signals worth attention.
6. It records observations and audio.
7. The operator reviews the Heard history.
8. The operator edits the Heard and skip lists to reflect what matters.
9. Later sessions reuse those decisions.

A programmed scanner starts from a list of known things to monitor. A
discovery scanner starts from a survey and builds knowledge from what it
encounters. The two coexist: user-defined frequencies and groups
complement discovery rather than define the operating model.

## Observation over a frequency database

The scanner's primary source of local knowledge is its own observations.
No regional frequency database is required, so it:

- finds activity that no published list includes;
- does not depend on the accuracy or upkeep of anyone's records;
- works in an unfamiliar location with no preparation;
- records what is on the air rather than what was assigned;
- lets each operator build their own understanding of their RF
  environment.

Outside information can be useful context, consulted by the operator or,
someday, as an optional source. It is never a requirement for normal
operation, and observations stay primary.

## Heard history, skip list, and scanner programs

Three different things, kept apart.

**Heard history: what happened.** An observational record: frequency,
time, how long the scanner stayed and how long the signal was open,
signal measurements, the CTCSS tone read, classifier results, the
digital protocol, recording links, the reason the scanner moved on, and
the operator's notes. An observation is evidence, not an identification;
the history does not quietly turn observations into claims about what a
frequency is.

**Skip list: what the operator wants to avoid.** Operational decisions: a
frequency is skipped because it is persistent interference, data
traffic, a steady carrier, an unwanted broadcast, already investigated,
or simply unwanted. The reason is kept where possible, and temporary and
permanent skips stay distinguishable. A skip is a decision about
receiver time, not a conclusion about the signal.

**Scanner program: what the operator wants to do next.** A
reusable, curated configuration: chosen frequencies, groups, modes,
tones, skip decisions and scan preferences, representing intent rather
than a raw export of everything heard. A recurring repeater is kept with
its observed tone; something heard once and found irrelevant is left
out. The scanner holds one program at a time; an operator keeps several
as files (general local discovery, amateur VHF/UHF, HF listening, a
field location, an event) and loads the one wanted.

Importing a program does not rewrite history, and editing history does
not change a program unless the operator chooses to. A program is
versioned, human-readable JSON ([program-format.md](program-format.md)):
validated on load, editable outside the application, keeping notes, and
marking which fields were observed and which were entered by hand. A
portable file, not a dependency on a central service.

## The workflow: survey, evaluate, investigate, remember

The stages form one workflow rather than a set of independent features.

**Survey.** Band plans and groups, spectrum sweeps, channelization,
signal measurement, candidate detection, scan scheduling, and
per-frequency settings.

**Evaluate.** Once something is found, decide whether it deserves time:
the noise squelch on discriminator noise, the P25 waveform check, CTCSS
detection and filtering, the static check, the non-P25 digital check,
and speech and music classification. These have different purposes and
different confidence; none is a definitive identification. Each keeps
the measurements behind its verdict.

**Investigate.** Spend more receiver and processing time on what passed:
AM, NFM, WFM, USB and LSB demodulation, playback, digital protocol
identification and clear-voice decoding through dsd-neo, trunked-call
following, and recording for review.

**Remember.** The Heard history, skip decisions, measurements,
classifier results, recording links, digital call details and notes. The
scanner is not only stopping on frequencies; it accumulates evidence the
operator can review and act on.

## Architectural priorities

### Receiver time is the central constraint

Discovery and investigation compete for the receiver. One receiver
cannot survey a wide range while also spending long periods on every
interesting signal: long holds, digital decoding, classification and
trunk following all take time from finding other activity. This is an
architectural problem, not a matter of faster Python.

The software separates:

- **surveying**: finding candidate activity;
- **candidate management**: deciding which observations deserve
  attention;
- **investigation**: giving receiver time to promising candidates;
- **evidence management**: recording what was learned;
- **policy**: deciding what to do next.

The separation is worth having with one receiver, and it is the
foundation for two.

### Two tuners: scout and listener (speculative)

The RSPduo's two tuners suggest one surveying while the other
investigates a queue of candidates, so a long investigation no longer
stops discovery. It needs hardware validation first: dual-tuner behavior
in the driver, master and slave configuration, low-IF bandwidth limits,
retuning interactions between tuners, sample rate and CPU, USB
bandwidth, antenna routing, clock artifacts, and queue management. Two
tuners are not assumed to be two fully independent wideband receivers,
and a single-tuner mode always remains.

### Candidate management

A bounded candidate queue would handle duplicate and repeated
detections, expiry, priority, fairness, investigation length, queue age
and revisits, so that receiver time is used well and no single
persistent signal monopolizes it.

### Evidence apart from decisions

A classifier's conclusion is never the underlying truth. Kept
separately:

1. the original observation;
2. the measured signal characteristics;
3. the classification result;
4. its confidence or supporting evidence;
5. the policy decision;
6. the resulting action.

That lets classifiers and rules improve without losing the evidence, and
makes false positives and false negatives traceable.

## Radio independence

The RSPduo is the radio supported today; the design is not tied to it.
Supporting a very different receiver, starting with the RTL-SDR Blog V4,
tests the line between radio-specific behavior and the common discovery
pipeline: lower sample rate, narrower usable bandwidth, different gain
controls, front end, clock and DC artifacts, antenna and bias-T handling,
and retuning behavior.

No radio is assumed to deliver the RSPduo's 8 MS/s. The channelizer and
scheduler work from each radio's actual capture bandwidth and rate.
Resampling adapts a stream to the processing chain; it does not create
RF information, and a narrower receiver still sees less spectrum at
once. The goal is not identical behavior from every radio but one
discovery architecture that respects what each can do.

Complete support for a radio means: enumeration and selection, a radio
profile, sample-rate handling and resampling, gain and front-end
settings, bandwidth-aware sweep scheduling, simulator support, and
hardware testing with measured performance.

## Testing and honesty about status

Every capability is described at the level it has reached:

- implemented;
- tested on the simulator;
- tested with synthetic signals;
- tested with recorded signals;
- tested on hardware;
- demonstrated on the air;
- measured under stated conditions;
- experimental;
- planned;
- not yet validated.

This matters most for classification and digital decoding. dsd-neo
supporting a protocol does not mean the scanner's detection, hand-over
and decoding have been shown for it, and a classifier that scores well on
a few dozen recordings is not reliable in general. Experimental features
stay in, labeled as experimental. The README keeps the current status of
each part.

Before a public release the work favors confidence over new features:

1. radio recovery on real RSPduo hardware;
2. repeated long-duration stability runs on hardware;
3. complete RTL-SDR V4 support;
4. more P25 trunk-following validation;
5. reliable DMR trunk following;
6. continued classifier review against recordings;
7. recording and Heard-history integrity;
8. consistency across the documentation;
9. known-good configurations and reproducible test conditions.

## Lawful and courteous listening

The scanner only receives. It decodes clear signals only and makes no
attempt at encrypted or scrambled traffic, including consumer and
"basic privacy" schemes. CTCSS and DCS "privacy codes" are squelch
tones, not scrambling, and reading them is ordinary. Amateur digital
voice is never encrypted. Test transmissions use the author's own
callsign.

## Deciding what to build

The question for any feature:

> Does this improve the scanner's ability to discover activity,
> distinguish meaningful signals from irrelevant ones, investigate what
> it finds, or learn from previous observations?

And, more specifically, does it:

- widen the spectrum that can be surveyed;
- reduce the chance of missing intermittent activity;
- improve candidate evaluation or signal identification;
- make better use of receiver time;
- preserve useful evidence, or make the history more useful;
- make the scanner more adaptable to different radios;
- lend itself to measurement or testing?

A feature is not added because another scanner has it. A conventional
scanner feature can still belong here, when it has a reason to exist
within the discovery workflow.

## Guiding principles

1. **Discovery first.** Find activity rather than depend on knowing
   every frequency in advance.
2. **Observation over assumption.** What the receiver observes outranks
   what a database assigns.
3. **No mandatory regional database.** Local knowledge grows from
   scanning and curation.
4. **Evidence over opaque decisions.** Keep the measurements behind
   every classification and action.
5. **Operator control.** Review, edit, skip and curate what the scanner
   finds.
6. **History and configuration are different.** What happened stays
   apart from what the operator wants next.
7. **Portable knowledge.** Scanner programs let a configuration be
   saved, edited and reused.
8. **Radio independence.** Support different SDRs without pretending
   they are the same.
9. **Experimental honesty.** Distinguish implementation, simulation,
   hardware testing, on-air demonstration and measured performance.
10. **Engineering-led development.** Build what is interesting and
    useful, not what a checklist demands.
11. **Coding agents as accelerators.** More development capacity, with
    architecture and technical judgment kept human.
12. **No competitive positioning.** Other tools are references and
    inspiration, not opponents.

The operator starts with an area of interest, not a complete list of
channels. The scanner develops observations; the operator develops
preferences; those preferences become reusable programs. The result is a
discovery instrument that grows more useful through observation and
curation, with no central authority deciding what is worth hearing.
