#!/usr/bin/env python3
"""Listen to the scanner's recordings and write down what each one is.

A small local page: one row per recording, with the stop's facts from Heard
(frequency, time, peak, tone, classifier classes), a player, a "what it
sounds like" menu and a notes box. Notes save to a JSON file as they are
typed, so the page can be closed and reopened at any time.

    python3 tools/review_recordings.py                 # pick, then serve
    python3 tools/review_recordings.py --freqs 146.52 436.225
    python3 tools/review_recordings.py --review DIR    # reopen a review

Then open http://127.0.0.1:8075/ . Ctrl-C stops it; the notes are already
saved. Python standard library only; it listens on 127.0.0.1 only and
serves nothing but the selected recordings.

A review lives in its own folder, by default
`<data folder>/reviews/<date>/`, outside the repository: it names local
frequencies. The folder holds `selection.json` (the rows, written once)
and `notes.json` (your answers, keyed by recording file name).

How recordings are picked, unless --freqs names frequencies: every
frequency with at least --min-seconds of recorded audio, its longest
recording, up to --per-freq of them, grouped by what Heard says it was
(digital, speech, noise-like, other). Heard's start time and the file name
can differ by a second, so the join allows one second either way.
"""
import argparse
import datetime as dt
import html
import json
import os
import sys
import tempfile
from urllib.parse import quote, unquote
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sdrscannerpy"))
import paths  # noqa: E402  (standard library only)

STATE = paths.STATE_DIR
NOISE_CLASSES = {"Noise", "White noise", "Static", "Pink noise"}
KINDS = ["", "static / hiss only", "weak signal under static", "voice", "carrier, silent",
         "carrier with hum or tone", "data / digital buzz", "music", "beeps or tones",
         "something else (see notes)", "can't tell"]
GROUPS = {
    "decoded": "Digital voice decoded by dsd-neo (one file per call). What do you hear?",
    "static": "The static check rejected it: held back, never played. Pure static, or something worth hearing?",
    "speech": "The classifier heard speech. Is it a voice?",
    "noise": "Classified as noise. Pure static, or something weak underneath?",
    "digital": "Handed to the digital decoder. What does the raw channel sound like?",
    "other": "Neither speech nor noise to the classifier. What is it?",
}
WAV_HEADER = 44
AUDIO_RATE = 25_000                     # demod.AUDIO_RATE: 16-bit mono


# -- picking ------------------------------------------------------------------
def _utc(s):
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")


def _file_key(name):
    """(start time, Hz) from `20261221T193821Z_436.2250MHz_NFM.wav`."""
    stamp, mhz = name.split("_")[:2]
    return dt.datetime.strptime(stamp, "%Y%m%dT%H%M%SZ"), round(float(mhz[:-3]) * 1e6)


def _kind(e):
    if e.get("why", "").startswith("static"):
        return "static"
    if e.get("digital"):
        return "digital"
    if (e.get("voice") or 0) >= 0.5:
        return "speech"
    noise = sum(w for c, w in (e.get("classes") or []) if c in NOISE_CLASSES)
    return "noise" if noise >= 0.5 else "other"


def recordings_dir(state):
    """The scanner's recordings folder: the one set on its page (saved in
    its settings, in the state folder), else the data folder's
    audio_recordings/."""
    return paths.recordings_dir(state)


def pick(data, freqs=None, per_freq=1, min_seconds=5.0, ended=None, rec_dir=None):
    """The longest recording per frequency, joined to its Heard entry: by
    the entry's `recording` field, or (older runs) by frequency and start
    within 1 s. `ended`: only stops whose Ended text starts with one of
    these (e.g. "static"). `data`: the data folder, holding Heard."""
    rec_dir = rec_dir or os.path.join(data, paths.REC_SUBDIR)
    heard = json.load(open(os.path.join(data, paths.HEARD_FILE)))
    if ended:
        heard = [e for e in heard if any(e.get("why", "").startswith(x) for x in ended)]
    by_f, by_name = {}, {}
    for e in heard:
        by_f.setdefault(e["f"], []).append(e)
        if e.get("recording"):
            by_name[e["recording"]] = e
    rows = []
    for name in sorted(os.listdir(rec_dir)):
        if not name.endswith(".wav"):
            continue
        try:
            start, hz = _file_key(name)
        except ValueError:
            continue
        secs = (os.path.getsize(os.path.join(rec_dir, name)) - WAV_HEADER) / (2 * AUDIO_RATE)
        if secs < min_seconds:
            continue
        if freqs and not any(abs(hz - f) < 500 for f in freqs):
            continue
        e = by_name.get(name)
        if e is None:
            match = [e for e in by_f.get(hz, []) if not e.get("recording")
                     and abs((_utc(e["utc"]) - start).total_seconds()) <= 1]
            if not match:
                continue
            e = match[0]
        rows.append(dict(file=name, hz=hz, audio_s=round(secs, 1), time=e.get("time", ""),
                         seconds=e.get("seconds"), peak=e.get("peak"), tone=e.get("tone"),
                         voice=e.get("voice"), classes=e.get("classes"), why=e.get("why", ""),
                         flatness=e.get("flatness"), spread=e.get("spread"),
                         kind=_kind(e)))
    chosen = []
    for hz in sorted({r["hz"] for r in rows}):
        mine = sorted((r for r in rows if r["hz"] == hz), key=lambda r: -r["audio_s"])
        chosen += mine[:per_freq]
    order = list(GROUPS)
    chosen.sort(key=lambda r: (order.index(r["kind"]), r["hz"]))
    for n, r in enumerate(chosen, 1):
        r["n"] = n
    return chosen


def decoded_calls(data, rec_dir=None):
    """dsd-neo's per-call recordings (recordings/digital/calls.jsonl), each
    matched to the digital stop it came from: the latest digital Heard
    entry that began before the call, within two minutes."""
    rec_dir = rec_dir or os.path.join(data, paths.REC_SUBDIR)
    path = os.path.join(rec_dir, "digital", "calls.jsonl")
    if not os.path.exists(path):
        return []
    heard = json.load(open(os.path.join(data, paths.HEARD_FILE)))
    stops = sorted(((_utc(e["utc"]).replace(tzinfo=dt.timezone.utc).timestamp(), e)
                    for e in heard if e.get("digital")), key=lambda x: x[0])
    rows = []
    for line in open(path, "rb"):
        try:
            j = json.loads(line)
        except ValueError:
            continue
        if j.get("type") != "publish" or j.get("failed") or not j.get("file"):
            continue
        name = "digital/" + os.path.basename(j["file"])
        if not os.path.exists(os.path.join(rec_dir, name)):
            continue
        t = j.get("start") or j.get("t") or 0
        stop = next((e for s, e in reversed(stops) if s <= t + 2 and t - s < 120), None)
        bits = [j.get("system") or "digital"]
        if j.get("target"):
            bits.append(f"talkgroup {j['target']}")
        if j.get("source"):
            bits.append(f"from {j['source']}")
        rows.append(dict(file=name, hz=(stop or {}).get("f", 0),
                         audio_s=round((j.get("duration_ms") or 0) / 1000, 1),
                         time=dt.datetime.fromtimestamp(t).strftime("%H:%M:%S"),
                         seconds=None, peak=None, tone=None, voice=None, classes=None,
                         why="decoded call: " + ", ".join(bits)
                             + (f" (stop: {stop.get('why', '')})" if stop else ""),
                         kind="decoded"))
    return rows


# -- notes --------------------------------------------------------------------
class Review:
    def __init__(self, folder):
        self.folder = folder
        self.sel = json.load(open(os.path.join(folder, "selection.json")))
        self.files = {r["file"] for r in self.sel}
        self.notes_path = os.path.join(folder, "notes.json")

    def notes(self):
        try:
            return json.load(open(self.notes_path))
        except (OSError, ValueError):
            return {}

    def save(self, name, kind, note):
        d = self.notes()
        d[name] = {"kind": kind[:100], "note": note[:4000]}
        fd, tmp = tempfile.mkstemp(dir=self.folder, suffix=".tmp")
        with os.fdopen(fd, "w") as fh:
            json.dump(d, fh, indent=1)
        os.replace(tmp, self.notes_path)


# -- page ---------------------------------------------------------------------
def page(review):
    e = html.escape
    rows, last = [], None
    for r in review.sel:
        if r["kind"] != last:
            last = r["kind"]
            rows.append(f'<tr class="grp"><td colspan="5">{e(GROUPS.get(last, last))}</td></tr>')
        facts = [f'{r["hz"] / 1e6:.4f} MHz', f'{e(r["time"])} local', f'{r["audio_s"]:.0f} s']
        if r.get("peak") is not None:
            facts.append(f'peak {r["peak"]:.0f} dB')
        if r.get("tone"):
            facts.append(f'tone {r["tone"]} Hz')
        if r.get("voice") is not None:
            facts.append(f'voice score {r["voice"]:.2f}')
        cls = ", ".join(f"{e(c)} {w:.2f}" for c, w in (r.get("classes") or []))
        opts = "".join(f'<option value="{e(k)}">{e(k) or "pick one"}</option>' for k in KINDS)
        rows.append(f'''<tr data-file="{e(r["file"])}"><td class="n">{r["n"]}</td>
<td><div class="f">{" &middot; ".join(facts)}</div>
<div class="c">Classifier: {cls or "none"} &middot; ended: {e(r.get("why", ""))}</div>
<div class="fn">{e(r["file"])}</div></td>
<td><audio controls preload="none" src="/wav/{e(quote(r["file"]))}"></audio></td>
<td><select>{opts}</select></td>
<td><textarea rows="2" placeholder="What do you hear?"></textarea><span class="st"></span></td></tr>''')
    return f'''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>Recording review</title><style>
body{{font:15px/1.4 system-ui,sans-serif;margin:1.5rem;background:#16181c;color:#e6e6e6}}
h1{{font-size:1.3rem}} p{{max-width:60rem;color:#bbb}}
table{{border-collapse:collapse;width:100%}} td{{border-bottom:1px solid #333;padding:.5rem;vertical-align:top}}
tr.grp td{{background:#23262d;color:#9fd0ff;font-weight:600;padding-top:1rem}}
.n{{color:#888;width:2rem}} .f{{font-weight:600}} .c{{color:#aaa;font-size:.9em}} .fn{{color:#666;font-size:.8em}}
audio{{width:16rem}} select,textarea{{background:#0f1114;color:#e6e6e6;border:1px solid #555;border-radius:4px;font:inherit}}
textarea{{width:100%;min-width:16rem;resize:vertical}} .st{{font-size:.8em;color:#7c7}}
</style></head><body>
<h1>Recording review ({len(review.sel)} recordings)</h1>
<p>Press play in a row, pick what it sounds like, and type anything else in the box. Everything
saves as you go (a green "saved" appears). Starting one recording pauses the others. Close the
tab and press Ctrl-C in the terminal when done; nothing is lost.</p>
<table>{"".join(rows)}</table>
<script>
const notes = {json.dumps(review.notes())};
document.querySelectorAll("tr[data-file]").forEach(tr => {{
  const f = tr.dataset.file, sel = tr.querySelector("select"), ta = tr.querySelector("textarea"),
        st = tr.querySelector(".st"); let timer;
  if (notes[f]) {{ sel.value = notes[f].kind || ""; ta.value = notes[f].note || ""; }}
  const save = () => {{ clearTimeout(timer); timer = setTimeout(async () => {{
    st.textContent = "saving...";
    try {{
      const r = await fetch("/notes", {{method: "POST", headers: {{"Content-Type": "application/json"}},
        body: JSON.stringify({{file: f, kind: sel.value, note: ta.value}})}});
      st.textContent = r.ok ? "saved" : "NOT saved";
    }} catch (err) {{ st.textContent = "NOT saved: is the server still running?"; }}
  }}, 400); }};
  sel.addEventListener("change", save); ta.addEventListener("input", save);
  tr.querySelector("audio").addEventListener("play", ev =>
    document.querySelectorAll("audio").forEach(a => {{ if (a !== ev.target) a.pause(); }}));
}});
</script></body></html>'''


def handler(review, rec_dir):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/":
                return self._send(200, page(review).encode(), "text/html; charset=utf-8")
            name = unquote(self.path[5:]) if self.path.startswith("/wav/") else None
            if name in review.files:            # only the selected files, never a path
                with open(os.path.join(rec_dir, name), "rb") as fh:
                    return self._send(200, fh.read(), "audio/wav")
            self._send(404, b"not found", "text/plain")

        def do_POST(self):
            if self.path != "/notes":
                return self._send(404, b"not found", "text/plain")
            try:
                d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            except ValueError:
                return self._send(400, b"bad json", "text/plain")
            if d.get("file") not in review.files:
                return self._send(400, b"unknown file", "text/plain")
            review.save(d["file"], str(d.get("kind", "")), str(d.get("note", "")))
            self._send(200, b"ok", "text/plain")
    return H


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--state-dir", default=STATE, help="the scanner's state folder, for its settings")
    ap.add_argument("--data-dir", help="the scanner's data folder, holding Heard (default: the one "
                                       "its settings name, else ~/sdrscannerpy)")
    ap.add_argument("--review", help="review folder (default <data folder>/reviews/<today>)")
    ap.add_argument("--freqs", nargs="*", type=float, help="only these frequencies, in MHz")
    ap.add_argument("--per-freq", type=int, default=1, help="recordings per frequency")
    ap.add_argument("--min-seconds", type=float, default=5.0, help="shortest recording to include")
    ap.add_argument("--ended", nargs="*", help="only stops whose Ended text starts with one of these, "
                                               "e.g. static")
    ap.add_argument("--recordings", help="recordings folder (default: the one set on the scanner's "
                                         "page, else <data folder>/audio_recordings)")
    ap.add_argument("--port", type=int, default=8075)
    ap.add_argument("--pick-only", action="store_true", help="write selection.json and stop")
    a = ap.parse_args(argv)
    data = a.data_dir or paths.data_dir(a.state_dir)
    rec = (a.recordings or paths.settings(a.state_dir).get("recordings_dir")
           or os.path.join(data, paths.REC_SUBDIR))
    folder = a.review or os.path.join(data, "reviews", dt.date.today().isoformat())
    os.makedirs(folder, exist_ok=True)
    sel_path = os.path.join(folder, "selection.json")
    if not os.path.exists(sel_path):
        freqs = [round(f * 1e6) for f in a.freqs] if a.freqs else None
        sel = decoded_calls(data, rec) + pick(data, freqs, a.per_freq,
                                              a.min_seconds, a.ended, rec)
        for n, r in enumerate(sel, 1):
            r["n"] = n
        if not sel:
            sys.exit("no recordings matched: is recording on, and are there stops in Heard?")
        with open(sel_path, "w") as fh:
            json.dump(sel, fh, indent=1)
        print(f"picked {len(sel)} recordings into {sel_path}")
    if a.pick_only:
        return
    review = Review(folder)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port),
                              handler(review, rec))
    print(f"review page: http://127.0.0.1:{a.port}/   notes: {review.notes_path}   (Ctrl-C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped; notes are in", review.notes_path)


if __name__ == "__main__":
    main()
