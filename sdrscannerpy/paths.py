"""Where SDRScannerPy keeps things.

Two folders. The **data folder** holds what the operator builds up and may
want to keep, back up or move: Heard (and its archive), the skip list, the
scanner program, the activity map, and the recordings, in its
`audio_recordings/` folder. It is `~/sdrscannerpy/` unless chosen
otherwise on the page (or with `--data-dir`). The **state folder**,
`~/.local/state/sdrscannerpy/`, holds the settings (which name the data
folder), the server log, dsd-neo's log and the window's browser profile.
"""
import json
import os
import shutil
import subprocess

STATE_DIR = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                         "sdrscannerpy")
DATA_DIR = os.path.expanduser("~/sdrscannerpy")
REC_SUBDIR = "audio_recordings"
SETTINGS_FILE = "scanner_settings.json"
HEARD_FILE = "scanner_heard.json"
LOCKOUT_FILE = "scanner_lockouts.json"
# One line per Play: when, the version, the radio and the settings
# (Scanner._note_run), so a run's conditions are on record beside its Heard.
RUNS_FILE = "scanner_runs.jsonl"
# The state folder's logs are kept to this size, with one older copy
# beside each (name.1): dsd-neo's grows about 3 MB an hour of decoding, so
# a night fits in one file.
LOG_LIMIT = 100 << 20
# Everything in the data folder but the recordings.
DATA_FILES = (HEARD_FILE, "scanner_heard_archive.jsonl", LOCKOUT_FILE, "program.json",
              "activity_map.npz")


def settings(state=STATE_DIR):
    try:
        with open(os.path.join(state, SETTINGS_FILE)) as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def data_dir(state=STATE_DIR):
    """The data folder the scanner uses: the one chosen on its page, else
    the default."""
    return settings(state).get("data_dir") or DATA_DIR


def recordings_dir(state=STATE_DIR):
    """The recordings folder: the one chosen on the page, else the data
    folder's audio_recordings/."""
    return settings(state).get("recordings_dir") or os.path.join(data_dir(state), REC_SUBDIR)


def rotate(path, limit=LOG_LIMIT):
    """When the log at `path` is larger than `limit` bytes, move it to
    `path`.1, replacing an older one, so its writer starts a fresh file.
    True when it moved it; any error leaves the log as it is."""
    try:
        if os.path.getsize(path) <= limit:
            return False
        os.replace(path, path + ".1")
        return True
    except OSError:
        return False


def version():
    """The version running: the AppImage's VERSION file beside the
    program, else `git describe` in a clone, else "dev"."""
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(os.path.dirname(here), "VERSION")) as fh:
            return fh.read().strip() or "dev"
    except OSError:
        pass
    try:
        r = subprocess.run(["git", "describe", "--tags", "--always", "--dirty"], cwd=here,
                           capture_output=True, text=True, timeout=5)
        return r.stdout.strip() or "dev"
    except (OSError, subprocess.SubprocessError):
        return "dev"


def has_data(folder):
    return any(os.path.exists(os.path.join(folder, f)) for f in DATA_FILES)


def migrate(state, data):
    """Before 2026-12-22 everything was kept in the state folder. Copy
    Heard, the skip list, the program and the activity map from there into
    the data folder, once: only when the data folder holds none of them.
    The originals stay where they are. Recordings are not moved; Heard
    keeps each one's full path, so the old ones still play. A recordings
    folder left at the old default is forgotten, so new recordings go to
    the data folder's. Returns the files copied."""
    copied = []
    if os.path.realpath(state) != os.path.realpath(data) and has_data(state) and not has_data(data):
        os.makedirs(data, exist_ok=True)
        for f in DATA_FILES:
            src = os.path.join(state, f)
            if os.path.exists(src):
                shutil.copy2(src, os.path.join(data, f))
                copied.append(f)
    path = os.path.join(state, SETTINGS_FILE)
    s = settings(state)
    old = os.path.join(state, "recordings")
    if s.get("recordings_dir") and os.path.realpath(s["recordings_dir"]) == os.path.realpath(old):
        del s["recordings_dir"]
        tmp = path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(s, fh, indent=1)
        os.replace(tmp, path)
    return copied
