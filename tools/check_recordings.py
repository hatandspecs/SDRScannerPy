#!/usr/bin/env python3
"""Check that Heard and the recordings agree: every recording a Heard
entry names exists, and every recording on disk belongs to an entry.

Reads Heard (`scanner_heard.json`) and its archive
(`scanner_heard_archive.jsonl`) in the data folder, and the recordings
folder: analog recordings at its top, decoded calls in `digital/` with
dsd-neo's journal `digital/calls.jsonl`. Reports, as counts with up to
--show examples each:

  missing    a recording or call a Heard entry names that is not on disk
  unnamed    a recording on disk that no Heard entry names
  unlinked   a call dsd-neo published (its journal) that no entry lists

Heard saved with Export (or copied aside before Clear) still names its
recordings: --also reads such files too, so they do not count as unnamed.
Before 2026-12-22 everything was kept in the state folder
(~/.local/state/sdrscannerpy/). Its recordings stayed there when the data
folder took over (paths.migrate), and Heard entries made then still play
them, so they are reported, with their size and how many entries name them,
and never moved or deleted here.

Recordings made before Heard kept their paths, or in a folder no longer
used, are not looked for. Nothing is changed. Exits 1 when something is
missing, else 0: an unnamed recording is a leftover, not a fault.

    python3 tools/check_recordings.py
    python3 tools/check_recordings.py --data-dir ~/sdrscannerpy --show 20
    python3 tools/check_recordings.py --also ~/sdrscannerpy/scanner-heard-*.json

Python standard library only.
"""
import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sdrscannerpy"))
import paths  # noqa: E402  (standard library only)

ARCHIVE = "scanner_heard_archive.jsonl"
JOURNAL = "calls.jsonl"


def heard_entries(data_dir, also=()):
    """Heard's entries, the archive's first (oldest first), then those of
    any exported Heard files in `also`."""
    out = []
    try:
        with open(os.path.join(data_dir, ARCHIVE)) as fh:
            for line in fh:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    try:
        with open(os.path.join(data_dir, paths.HEARD_FILE)) as fh:
            h = json.load(fh)
        out += h if isinstance(h, list) else []
    except (OSError, ValueError):
        pass
    for path in also:
        try:
            with open(path) as fh:
                h = json.load(fh)
        except (OSError, ValueError) as e:
            print(f"skipped {path}: {e}", file=sys.stderr)
            continue
        h = h.get("entries", h.get("heard", h)) if isinstance(h, dict) else h
        out += h if isinstance(h, list) else []
    return [e for e in out if isinstance(e, dict)]


def journal_files(rec_dir):
    """The file names of the calls dsd-neo published in this folder."""
    names = []
    try:
        with open(os.path.join(rec_dir, "digital", JOURNAL)) as fh:
            for line in fh:
                try:
                    j = json.loads(line)
                except ValueError:
                    continue
                if j.get("type") == "publish" and not j.get("failed") and j.get("file"):
                    names.append(os.path.basename(j["file"]))
    except OSError:
        pass
    return names


def check(data_dir, rec_dir, also=()):
    entries = heard_entries(data_dir, also)
    named, missing, call_names = set(), [], set()
    for e in entries:
        p = e.get("recording_path")
        if p:
            named.add(os.path.realpath(p))
            if not os.path.isfile(p):
                missing.append(p)
        for c in e.get("calls") or []:
            p = c.get("path") or (os.path.join(e["calls_dir"], c["file"])
                                  if e.get("calls_dir") and c.get("file") else None)
            if c.get("file"):
                call_names.add(c["file"])
            if p:
                named.add(os.path.realpath(p))
                if not os.path.isfile(p):
                    missing.append(p)
    on_disk = sorted(glob.glob(os.path.join(rec_dir, "*.wav")) +
                     glob.glob(os.path.join(rec_dir, "digital", "*.wav")))
    unnamed = [p for p in on_disk if os.path.realpath(p) not in named]
    unlinked = [n for n in journal_files(rec_dir) if n not in call_names]
    return dict(entries=len(entries), on_disk=len(on_disk), missing=missing,
                unnamed=unnamed, unlinked=unlinked, named=named)


def old_state(state, named):
    """What the state folder still keeps from before the data folder: its
    recordings (count, bytes, and how many Heard names) and a Heard copy."""
    rec = os.path.join(state, "recordings")
    files = [p for p in glob.glob(os.path.join(rec, "*.wav")) + glob.glob(os.path.join(rec, "digital", "*.wav"))]
    size = sum(os.path.getsize(p) for p in files if os.path.isfile(p))
    used = sum(os.path.realpath(p) in named for p in files)
    heard = os.path.join(state, paths.HEARD_FILE)
    return dict(folder=rec, files=len(files), bytes=size, named=used,
                heard=heard if os.path.isfile(heard) else None)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data-dir", help="the data folder (default: the one the scanner uses)")
    ap.add_argument("--recordings-dir", help="the recordings folder (default: the scanner's)")
    ap.add_argument("--also", nargs="*", default=[], metavar="FILE",
                    help="exported Heard files whose recordings count as named")
    ap.add_argument("--show", type=int, default=5, help="examples shown per kind (default 5)")
    opt = ap.parse_args(argv)
    data_dir = os.path.expanduser(opt.data_dir) if opt.data_dir else paths.data_dir()
    rec_dir = (os.path.expanduser(opt.recordings_dir) if opt.recordings_dir
               else paths.recordings_dir() if not opt.data_dir
               else os.path.join(data_dir, paths.REC_SUBDIR))
    r = check(data_dir, rec_dir, [os.path.expanduser(p) for p in opt.also])
    print(f"Heard: {r['entries']} entries in {data_dir}")
    print(f"recordings: {r['on_disk']} files in {rec_dir}")
    for kind, what in (("missing", "named in Heard but not on disk"),
                       ("unnamed", "on disk, named by no Heard entry"),
                       ("unlinked", "published by dsd-neo, listed by no Heard entry")):
        items = r[kind]
        print(f"{kind}: {len(items)} {what}")
        for p in items[:opt.show]:
            print(f"  {p}")
        if len(items) > opt.show:
            print(f"  ... and {len(items) - opt.show} more")
    o = old_state(paths.STATE_DIR, r["named"])
    if o["files"] or o["heard"]:
        print(f"old state folder: {o['files']} recordings, {o['bytes'] / 1e6:.0f} MB, in {o['folder']}; "
              f"{o['named']} named by Heard" + (f"; an old Heard copy, {o['heard']}" if o["heard"] else ""))
        print("  kept from before the data folder (2026-12-22); safe to remove once nothing "
              "in Heard names them and the old Heard is not wanted")
    return 1 if r["missing"] else 0


if __name__ == "__main__":
    sys.exit(main())
