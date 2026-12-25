"""Speech, music and other-sound detection for the scanner, and recording.

The model loads on first use: with the Speech, Music and Other sound checks
off and no recording, nothing is classified.

    held audio, 25 kHz  ->  resample_poly to 16 kHz  ->  YAMNet (TFLite)
      every 0.5 s on the last 0.975 s  ->  521 AudioSet class scores
      voice = strongest speech class, music = strongest music class

YAMNet is Google's AudioSet classifier (`fetch_yamnet.sh` downloads it).
It was trained on full-range audio; the scanner's NFM and AM audio is
300 Hz to 3 kHz, so its scores on radio traffic are unproven. The recorder
exists to check them: it saves each hold as a WAV with its scores in
`recordings/index.csv` in the state folder.
"""
import csv
import os
import queue
import threading
import time
import wave

import numpy as np
from scipy import signal

from demod import AUDIO_RATE

MODEL_RATE = 16_000
FRAME = 15_600                      # 0.975 s at 16 kHz, YAMNet's window
HOP_S = 0.5                         # one verdict every half second
THRESHOLD = 0.3                     # a class counts at this score or above
FIRST_FRAME_S = FRAME / MODEL_RATE
FAILS_TO_RELEASE = 3                # later windows in a row of one class to fire
SKIP_S = 30.0                       # a channel a check passed over is left this long
SOUNDS = ("speech", "music", "other")
SOUND_WORDS = dict(speech="speech", music="music", other="neither speech nor music")
VOICE = {"Speech", "Child speech, kid speaking", "Conversation", "Narration, monologue",
         "Speech synthesizer", "Shout", "Whispering"}      # synthesizer: NOAA weather
MUSIC = {"Music", "Singing", "Choir", "Rapping"}
# Plus every genre and mood class, "Pop music" through "Scary music" in the
# class map. On FM broadcast a choral station scored "Vocal music", "A
# capella" and "Gospel music" at 0.2-0.7 while "Music" sat below 0.3.
# Single instruments are left out: "Bell" or "Chime" could fire on a tone.
MUSIC_SPAN = ("Pop music", "Scary music")
HERE = os.path.dirname(os.path.abspath(__file__))



# A recording whose loudest sample is no more than this (of 32767) holds
# nothing to hear, and is not kept.
SILENT_PCM = 3

class Yamnet:
    def __init__(self, model_dir):
        from ai_edge_litert.interpreter import Interpreter
        self.it = Interpreter(model_path=os.path.join(model_dir, "yamnet.tflite"))
        self.it.allocate_tensors()
        self.inp = self.it.get_input_details()[0]["index"]
        self.out = self.it.get_output_details()[0]["index"]
        with open(os.path.join(model_dir, "yamnet_class_map.csv")) as fh:
            self.names = [r["display_name"] for r in csv.DictReader(fh)]
        self.voice = [i for i, n in enumerate(self.names) if n in VOICE]
        lo, hi = (self.names.index(n) for n in MUSIC_SPAN)
        self.music = sorted({i for i, n in enumerate(self.names) if n in MUSIC}
                            | set(range(lo, hi + 1)))

    def scores(self, x16):
        """x16: FRAME samples at 16 kHz, -1..1. Returns (voice, music, top,
        top3), top3 being the three highest classes as (name, score)."""
        self.it.set_tensor(self.inp, np.clip(x16, -1, 1).astype(np.float32))
        self.it.invoke()
        s = self.it.get_tensor(self.out).reshape(-1, len(self.names)).mean(0)
        best = np.argsort(s)[::-1][:3]
        top3 = [(self.names[i], float(s[i])) for i in best]
        return float(s[self.voice].max()), float(s[self.music].max()), top3[0][0], top3


def top_classes(frames, n=3):
    """What the model thought the stop was: each class's score averaged
    over every window of the stop (0 in a window where it was not among
    that window's top three), the n highest, as [name, score]."""
    total = {}
    for f in frames:
        for name, score in (f[3] if len(f) > 3 else [(f[2], None)]):
            if score is not None:
                total[name] = total.get(name, 0.0) + score
    best = sorted(total.items(), key=lambda kv: -kv[1])[:n]
    return [[name, round(t / len(frames), 2)] for name, t in best]


def sound_of(voice, music):
    """One window's class: the stronger of speech and music at THRESHOLD or
    above, else "other" (tones, sirens, synthesizer sounds, hiss)."""
    if max(voice, music) < THRESHOLD:
        return "other"
    return "speech" if voice >= music else "music"


class Experiment:
    """The scanner's audio tap: classifies and records held audio.

    The scanner calls start(L) when it stops on a channel, audio(L, a) with
    each block it plays, verdict(L) to ask whether to keep the channel, and
    end(L, log) when it moves on.
    """

    COMMANDS = ("record",)

    def __init__(self, model_dir=os.path.join(HERE, "models"),
                 rec_dir=os.path.join(HERE, "recordings"), model=None, sync=False):
        # The model and its runtime load on first use: with Speech and
        # Music both off and no recording, the check costs nothing.
        self._model, self.model_dir = model, model_dir
        self.rec_dir = rec_dir
        self.fire = set()                   # the sound checks on (SOUNDS); the scanner sets it
        self.fired = set()                  # the ones that fired on this hold
        self.recording = False
        self.q = queue.Queue(maxsize=200)
        self.lock = threading.Lock()
        self.hold = None                    # id of the hold being classified
        self.frames = []                    # (voice, music, top) for this hold
        self.wav = None
        self.sync = sync                    # tests: classify inline, no thread
        if not sync:
            threading.Thread(target=self._worker, daemon=True, name="classifier").start()

    @property
    def model(self):
        if self._model is None:
            self._model = Yamnet(self.model_dir)
        return self._model

    def active(self):
        """Classifying at all: a sound check on, or recording."""
        return bool(self.fire) or self.recording

    # -- commands from the page ------------------------------------------
    def command(self, name, kw):
        if name == "record":
            self.recording = bool(kw.get("on"))

    def state(self):
        return dict(fire=sorted(self.fire), recording=self.recording, threshold=THRESHOLD)

    def status(self, L):
        with self.lock:
            last = self.frames[-1] if (L and self.hold == L.get("hold")) and self.frames else None
        d = self.state()
        if last:
            d.update(voice=round(last[0], 2), music=round(last[1], 2), top=last[2],
                     sound=sound_of(last[0], last[1]))
        return d

    # -- the scanner's hooks ------------------------------------------------
    def start(self, L):
        with self.lock:
            self.hold = L["hold"]
            self.frames = []
            self.fired = set()
        self.q.put(("start", L["hold"], None))
        if self.sync:
            self._drain()
        if self.recording:
            self._open_wav(L)

    def audio(self, L, a):
        if not self.active():
            return
        try:
            self.q.put_nowait(("audio", L["hold"], a))
        except queue.Full:                  # never stall the radio thread
            pass
        if self.sync:
            self._drain()
        if self.wav:
            pcm = (np.clip(a * 0.5, -1, 1) * 32767).astype("<i2")
            self.wav.writeframes(pcm.tobytes())
            if len(pcm):
                self.wav_peak = max(self.wav_peak, int(np.abs(pcm.astype(np.int32)).max()))

    def verdict(self, L):
        """The sound check that fires on this hold, as (class, reason), or
        None. The windows so far decide when they all agree; after that,
        FAILS_TO_RELEASE windows in a row of one class. Each class fires once a hold, so a check set
        to play and classify is noted once."""
        if not self.fire or L.get("manual") or L.get("seek"):
            return None
        with self.lock:
            frames = list(self.frames) if self.hold == L["hold"] else []
        if not frames:
            return None
        sounds = [sound_of(v, m) for v, m, *_ in frames]
        if len(set(sounds)) == 1:
            # Every window so far agrees: one window, or several heard
            # while the stop was still being checked.
            c = sounds[0]
        elif len(sounds) >= FAILS_TO_RELEASE and len(set(sounds[-FAILS_TO_RELEASE:])) == 1:
            c = sounds[-1]
        else:
            return None
        if c not in self.fire or c in self.fired:
            return None
        if c == "other" and "speech" in sounds:
            # A stop that has scored speech is a voice stop: the windows
            # that score neither are its pauses and the hiss under it. On
            # 2026-12-23/24 Other sound released 51 of 75 analog voice stops
            # this way, every one after a window of speech at 0.5 or more.
            return None
        self.fired.add(c)
        return c, f"{SOUND_WORDS[c]} ({frames[-1][2]})"

    def end(self, L, log):
        with self.lock:
            frames = list(self.frames) if self.hold == L.get("hold") else []
        if frames:
            log.update(voice=round(max(f[0] for f in frames), 2),
                       music=round(max(f[1] for f in frames), 2),
                       top=max(set(f[2] for f in frames), key=[f[2] for f in frames].count),
                       sound=max(SOUNDS, key=[sound_of(f[0], f[1]) for f in frames].count),
                       classes=top_classes(frames))
        if self.wav:
            self.wav.close()
            self.wav = None
            if self.wav_peak <= SILENT_PCM:
                # Nothing to hear: a stop the checks released before it
                # played, or one muted from start to end. Not kept, so the
                # recordings folder holds only what can be listened to.
                try:
                    os.remove(os.path.join(self.wav_dir, self.wav_name))
                except OSError:
                    pass
                return
            log["recording"] = self.wav_name      # the Heard entry names its file
            log["recording_dir"] = self.wav_dir
            log["recording_path"] = os.path.join(self.wav_dir, self.wav_name)
            self._index(L, log)

    # -- recording ----------------------------------------------------------
    def _open_wav(self, L):
        # The folder can change between stops (the page's Recordings
        # folder); a recording and its index row stay together in the one
        # it was started in.
        self.wav_dir = self.rec_dir
        os.makedirs(self.wav_dir, exist_ok=True)
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        self.wav_name = f"{stamp}_{L['f'] / 1e6:.4f}MHz_{L['band']['mode']}.wav"
        self.wav = wave.open(os.path.join(self.wav_dir, self.wav_name), "wb")
        self.wav.setnchannels(1)
        self.wav.setsampwidth(2)
        self.wav.setframerate(AUDIO_RATE)
        self.wav_peak = 0

    INDEX_COLS = ["file", "mhz", "group", "mode", "seconds", "peak_db",
                  "voice", "music", "top", "ended", "label",
                  "heard_id", "flatness", "spread", "rms_db"]

    def _index(self, L, log):
        path = os.path.join(self.wav_dir, "index.csv")
        cols = self.INDEX_COLS
        if os.path.exists(path):
            # An index begun before a column was added keeps its own
            # columns, so its rows stay aligned with its header.
            with open(path, newline="") as fh:
                head = next(csv.reader(fh), None) or cols
            cols, new = [c for c in cols if c in head], False
        else:
            new = True
        row = dict(file=self.wav_name, mhz=f"{L['f'] / 1e6:.4f}", group=L["band"]["group"],
                   mode=L["band"]["mode"], seconds=log.get("seconds"), peak_db=log.get("peak"),
                   voice=log.get("voice", ""), music=log.get("music", ""), top=log.get("top", ""),
                   ended=log.get("why"), label="", heard_id=log.get("id", ""),
                   flatness=log.get("flatness", ""), spread=log.get("spread", ""),
                   rms_db=log.get("rms_db", ""))
        with open(path, "a", newline="") as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(cols)
            w.writerow([row[c] for c in cols])

    # -- classification, on its own thread -----------------------------------
    def _worker(self):
        while True:
            self._step(self.q.get())

    def _drain(self):
        while not self.q.empty():
            self._step(self.q.get_nowait())

    _w_hold, _w_buf, _w_since = None, np.zeros(0, np.float32), 0

    def _step(self, item):
        # Keep the last 0.975 s at 25 kHz and resample a whole window at once:
        # resampling each 50 ms block alone would put filter edges in it.
        n25 = FRAME * AUDIO_RATE // MODEL_RATE              # 24375 samples
        kind, h, a = item
        if kind == "start" or h != self._w_hold:
            self._w_hold, self._w_buf, self._w_since = h, np.zeros(0, np.float32), 0
            if kind == "start":
                return
        self._w_buf = np.concatenate((self._w_buf, a.astype(np.float32)))[-n25:]
        self._w_since += len(a)
        if len(self._w_buf) == n25 and self._w_since >= HOP_S * AUDIO_RATE:
            self._w_since = 0
            x16 = signal.resample_poly(self._w_buf, MODEL_RATE, AUDIO_RATE)
            r = self.model.scores(x16[:FRAME])
            with self.lock:
                if self.hold == h:
                    self.frames.append(r)
