"""Scanner programs: the curated result of discovery, as a JSON document.

A program is a bank of memories: the frequencies worth scanning (picks,
the includes), each with the mode known to be there and optional
conditions (a tone, a digital mode, an access code, talkgroups), the
band-plan groups to scan whole, and the excludes (skips): a frequency
passed over whole, or only what matches a skip's own conditions. Block
wins: a stop plays when a pick matches it and no skip does. The scanner keeps one working copy in its state
folder; the page loads, edits and exports it. The format is specified in
docs/program-format.md and docs/program.schema.json.

Everything here is plain data in and out: no radio, no scanner.
"""
import json
import os
import time

FORMAT = "sdrscannerpy-program"
VERSION = 2                 # 2: conditions on skips, codes and talkgroups (version 1 reads as is)
MODES = ("NFM", "AM", "WFM", "USB", "LSB")
SOURCES = ("observed", "set")
# A pick's digital mode, when known: dsd-neo is started for that mode
# alone (trunk.MODE_FLAGS). "NXDN" is NXDN of either width.
DIGITAL = ("P25", "DMR", "YSF", "DSTAR", "NXDN48", "NXDN96", "NXDN", "dPMR", "M17")
NAME_MAX = 120
NOTES_MAX = 4000
MATCH_HZ = 3_000            # a Heard entry or skip this close is the same frequency
# Access codes: P25 network access code (hex on the air, 001 to FFE), DMR
# color code, NXDN radio access number. The family is what carries it.
CODE_RANGE = {"NAC": (1, 0xFFE), "CC": (0, 15), "RAN": (0, 63)}
CODE_FAMILY = {"NAC": "P25", "CC": "DMR", "RAN": "NXDN"}
TALKGROUPS_MAX = 64
TG_MAX = 4_294_967_295


class ProgramError(ValueError):
    """A document that is not a program this version can read."""


def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def new(name="My program"):
    t = utc_now()
    return dict(format=FORMAT, version=VERSION, name=_text(name, NAME_MAX) or "My program",
                created=t, modified=t, notes="", groups=[], picks=[], skips=[])


def _text(v, n):
    return str(v).strip()[:n] if v is not None else ""


def _hz(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ProgramError(f"{what}: hz must be a number of hertz")
    hz = int(round(v))
    if not 100_000 <= hz <= 10_000_000_000:
        raise ProgramError(f"{what}: hz {hz} is not a radio frequency (100 kHz to 10 GHz)")
    return hz


def parse_code(v):
    """A code from the page or a file: {"kind", "value"}, the text "NAC 293"
    (hex), "CC 1", "RAN 12", or None/"" for any. ProgramError otherwise."""
    if v in (None, "", "any"):
        return None
    if isinstance(v, str):
        parts = v.replace(":", " ").split()
        if len(parts) != 2 or parts[0].upper() not in CODE_RANGE:
            raise ProgramError(f'"{v}" is not a code: write NAC 293, CC 1 or RAN 12')
        kind = parts[0].upper()
        try:
            value = int(parts[1], 16 if kind == "NAC" else 10)
        except ValueError:
            raise ProgramError(f'"{v}" is not a code: write NAC 293, CC 1 or RAN 12') from None
        v = {"kind": kind, "value": value}
    if not isinstance(v, dict) or v.get("kind") not in CODE_RANGE:
        raise ProgramError("a code is NAC, CC or RAN with a value")
    val = v.get("value")
    lo, hi = CODE_RANGE[v["kind"]]
    if isinstance(val, bool) or not isinstance(val, int) or not lo <= val <= hi:
        shown = (f"{lo:03X} to {hi:03X} (hex)" if v["kind"] == "NAC" else f"{lo} to {hi}")
        raise ProgramError(f"{v['kind']} must be {shown}")
    return {"kind": v["kind"], "value": val}


def code_text(c):
    """NAC in hex, as on the air; the others in decimal."""
    if not c:
        return ""
    return f"NAC {c['value']:03X}" if c["kind"] == "NAC" else f"{c['kind']} {c['value']}"


def parse_talkgroups(v):
    """A sorted list of talkgroup ids from a list or "10, 20 3100"; None
    (any) when empty. ProgramError for anything else."""
    if v in (None, "", []):
        return None
    if isinstance(v, str):
        v = [x for x in v.replace(",", " ").split() if x]
    if not isinstance(v, list):
        raise ProgramError("talkgroups is a list of numbers")
    out = set()
    for x in v:
        try:
            n = int(x)
        except (TypeError, ValueError):
            raise ProgramError(f'talkgroup "{x}" is not a number') from None
        if isinstance(x, bool) or not 0 <= n <= TG_MAX:
            raise ProgramError(f"talkgroup {x} is out of range")
        out.add(n)
    if len(out) > TALKGROUPS_MAX:
        raise ProgramError(f"at most {TALKGROUPS_MAX} talkgroups")
    return sorted(out)


def family(digital):
    """NXDN48 and NXDN96 are both NXDN; the other modes are themselves."""
    return "NXDN" if digital in ("NXDN", "NXDN48", "NXDN96") else digital


def _tone(v, what):
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 60 <= v <= 260:
        raise ProgramError(f"{what}: tone must be a CTCSS tone in Hz, or absent")
    return float(v)


def _conditions(it, what, kind):
    """Check and normalize a pick's or skip's conditions in place."""
    it_tone = _tone(it.get("tone"), what)
    if it_tone is None:
        it.pop("tone", None)
    else:
        it["tone"] = it_tone
    if it.get("digital") is not None and it["digital"] not in DIGITAL:
        raise ProgramError(f"{what}: digital must be one of {', '.join(DIGITAL)}")
    try:
        c = parse_code(it.get("code"))
        tgs = parse_talkgroups(it.get("talkgroups"))
    except ProgramError as e:
        raise ProgramError(f"{what}: {e}") from None
    for k, v in (("code", c), ("talkgroups", tgs)):
        if v is None:
            it.pop(k, None)
        else:
            it[k] = v
    if c and it.get("digital") and family(it["digital"]) != CODE_FAMILY[c["kind"]]:
        raise ProgramError(f"{what}: a {c['kind']} is {CODE_FAMILY[c['kind']]}'s, not {it['digital']}'s")
    if kind == "picks" and (c or tgs) and it.get("mode") != "NFM":
        raise ProgramError(f"{what}: a code or talkgroups need mode NFM")


def code_key(c):
    return (c["kind"], c["value"]) if c else None


def ident(it, kind):
    """What makes a row itself: a pick is its frequency, tone and code (its
    talkgroups are a field of it); a skip adds its digital mode, since a
    skip of "P25 there" and one of "DMR there" are two."""
    key = (it["hz"], it.get("tone"), code_key(it.get("code")))
    return key + ((it.get("digital"),) if kind == "skips" else ())


def whole(skip):
    """A skip with no conditions: the frequency itself is passed over."""
    return not any(skip.get(k) for k in ("digital", "tone", "code", "talkgroups"))


def _sort_key(d):
    c = d.get("code")
    return (d["hz"], d.get("tone") or 0, c["kind"] if c else "", c["value"] if c else -1,
            d.get("digital") or "")


def validate(doc):
    """A normalized copy of `doc`, or ProgramError. Fields this version does
    not know are kept as they are, so a file written by a newer minor
    version survives a load and an export."""
    if not isinstance(doc, dict):
        raise ProgramError("a program is a JSON object")
    if doc.get("format") != FORMAT:
        raise ProgramError(f'not a program: "format" must be "{FORMAT}"')
    v = doc.get("version")
    if not isinstance(v, int) or isinstance(v, bool) or v < 1:
        raise ProgramError('"version" must be a whole number, 1 or more')
    if v > VERSION:
        raise ProgramError(f"version {v} is newer than this scanner reads ({VERSION})")
    out = dict(doc)
    out["name"] = _text(doc.get("name"), NAME_MAX) or "Unnamed program"
    out["notes"] = _text(doc.get("notes"), NOTES_MAX)
    for k in ("created", "modified"):
        out[k] = _text(doc.get(k), 40) or utc_now()
    groups = doc.get("groups", [])
    if not isinstance(groups, list) or not all(isinstance(g, str) for g in groups):
        raise ProgramError('"groups" must be a list of group ids')
    out["groups"] = list(dict.fromkeys(groups))
    out["version"] = VERSION          # version 1 reads as version 2 unchanged
    for key in ("picks", "skips"):
        items = doc.get(key, [])
        if not isinstance(items, list):
            raise ProgramError(f'"{key}" must be a list')
        seen, clean = set(), []
        for i, it in enumerate(items):
            if not isinstance(it, dict):
                raise ProgramError(f"{key}[{i}] must be an object")
            it = dict(it)
            it["hz"] = _hz(it.get("hz"), f"{key}[{i}]")
            _conditions(it, f"{key}[{i}]", key)
            # A pick is a frequency, a tone and a code: one frequency may be
            # listed once per tone or code (users sharing it), and once with
            # neither. A skip is also told apart by its digital mode.
            k = ident(it, key)
            if k in seen:
                what = ", ".join(x for x in (f"tone {it['tone']}" if it.get("tone") else "",
                                             code_text(it.get("code")), it.get("digital") or "") if x)
                raise ProgramError(f"{key}[{i}]: {it['hz']} Hz is listed twice" + (f" with {what}" if what else ""))
            seen.add(k)
            for t, n in (("name", NAME_MAX), ("notes", NOTES_MAX), ("why", NAME_MAX)):
                if t in it:
                    it[t] = _text(it[t], n)
            if key == "picks":
                if it.get("mode") not in MODES:
                    raise ProgramError(f"picks[{i}]: mode must be one of {', '.join(MODES)}")
                if it.get("source", "set") not in SOURCES:
                    raise ProgramError(f'picks[{i}]: source must be "observed" or "set"')
                it.setdefault("source", "set")
                if it.get("evidence") is not None and not isinstance(it["evidence"], dict):
                    raise ProgramError(f"picks[{i}]: evidence must be an object")
                if "analog" in it and not isinstance(it["analog"], bool):
                    raise ProgramError(f"picks[{i}]: analog must be true or false")
                if it.get("digital") and it["mode"] != "NFM":
                    raise ProgramError(f"picks[{i}]: a digital mode needs mode NFM")
            clean.append(it)
        out[key] = sorted(clean, key=_sort_key)
    return out


def loads(text):
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as e:
        raise ProgramError(f"not JSON: {e.msg} at line {e.lineno}") from None
    return validate(doc)


def load(path):
    with open(path) as fh:
        return loads(fh.read())


def dumps(doc):
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def save(path, doc):
    """Write atomically: a crash mid-write leaves the old copy."""
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        fh.write(dumps(doc))
    os.replace(tmp, path)


def touch(doc):
    doc["modified"] = utc_now()
    return doc


ANY = object()                    # find/evidence: whatever the tone


def same_tone(a, b):
    return (a is None and b is None) or (a is not None and b is not None and abs(float(a) - float(b)) < 0.05)


def find(items, hz, tol=MATCH_HZ, tone=ANY, code=ANY, digital=ANY):
    """Index of the entry within `tol` of hz, nearest first; None if none.
    With `tone`, `code` or `digital` given (None for an entry without one),
    only the entry with that value matches: a row is named by them."""
    best = None
    for i, it in enumerate(items):
        d = abs(it["hz"] - hz)
        if tone is not ANY and not same_tone(it.get("tone"), tone):
            continue
        if code is not ANY and code_key(it.get("code")) != code_key(code):
            continue
        if digital is not ANY and (it.get("digital") or None) != (digital or None):
            continue
        if d <= tol and (best is None or d < abs(items[best]["hz"] - hz)):
            best = i
    return best


def heard_code(h):
    """A Heard entry's access code as a program code, or None."""
    a = h.get("access")
    if isinstance(a, dict) and a.get("kind") in CODE_RANGE and isinstance(a.get("value"), int):
        return {"kind": a["kind"], "value": a["value"]}
    return None


def evidence(heard, hz, tol=MATCH_HZ, tone=ANY, code=ANY):
    """What Heard saw on hz (with `tone` or `code`, only the stops that carried it):
    stops, time heard, first and last seen, the strongest peak and the most
    common voice type and digital protocol. None if Heard has nothing there."""
    hits = [h for h in heard if abs(h.get("f", 0) - hz) <= tol and not h.get("rejected")
            and (tone is ANY or same_tone(h.get("tone"), tone))
            and (code is ANY or code_key(heard_code(h)) == code_key(code))]
    if not hits:
        return None
    times = sorted(h.get("utc", "") for h in hits if h.get("utc"))

    def common(vals):
        vals = [v for v in vals if v]
        return max(set(vals), key=vals.count) if vals else None

    ev = dict(stops=len(hits), heard_s=round(sum(h.get("seconds") or 0 for h in hits), 1),
              first=times[0] if times else None, last=times[-1] if times else None,
              peak_db=max((h["peak"] for h in hits if h.get("peak") is not None), default=None))
    vt = common([h.get("voice_type") for h in hits])
    proto = common([(h.get("digital") or {}).get("protocol") for h in hits])
    if vt:
        ev["voice_type"] = vt
    if proto:
        ev["protocol"] = proto
    return {k: v for k, v in ev.items() if v is not None}


def pick_from_heard(heard, hz, mode=None, name=None, group=None, tone=ANY, code=ANY):
    """A pick for hz built from what Heard saw there: its mode, its group (else `group`),
    a tone it carried, and the evidence. Source "observed". With `tone`
    given, the pick is that channel: that tone (None: any tone), from the
    stops that carried it. With `code` given, likewise for a digital
    channel's access code (None: any code)."""
    near = [h for h in heard if abs(h.get("f", 0) - hz) <= MATCH_HZ
            and (tone is ANY or tone is None or same_tone(h.get("tone"), tone))
            and (code is ANY or code is None or code_key(heard_code(h)) == code_key(code))]
    common = lambda k: (max(set(v), key=v.count) if (v := [h.get(k) for h in near if h.get(k)]) else None)
    p = dict(hz=int(round(hz)), mode=mode or common("demod") or "NFM", source="observed")
    if p["mode"] not in MODES:
        p["mode"] = "NFM"
    nm = name or next((h["note"] for h in near if h.get("note")), None)
    if nm:
        p["name"] = _text(nm, NAME_MAX)
    g = common("band") or group
    if g and g not in ("found", "program"):
        p["group"] = g
    # A tone filter only from a tone read again and again: the detector can
    # read one out of noise, and a pick with a tone stops only on it (a
    # single 250.3 Hz reading on a spur muted that pick on 2026-12-22).
    tones = [h["tone"] for h in near if not h.get("rejected")
             and isinstance(h.get("tone"), (int, float)) and 60 <= h["tone"] <= 260]
    if tone is not ANY:
        tones = []                    # the tone asked for, not a guess
        if tone is not None:
            p["tone"] = float(tone)
    if tones:
        tone = max(set(tones), key=tones.count)
        if tones.count(tone) >= 2 and tones.count(tone) * 2 > len(tones):
            p["tone"] = float(tone)
    # The digital mode heard there, and whether analog voice was heard too
    # (a System Fusion repeater in automatic mode carries both).
    heard_ok = [h for h in near if not h.get("rejected")]
    dig = common_digital(heard_ok)
    if dig and p["mode"] == "NFM":
        p["digital"] = dig
        if any(h.get("voice_type") in ("analog", "possible")
               or (not h.get("digital") and (h.get("seconds") or 0) >= 2) for h in heard_ok):
            p["analog"] = True
    if code is not ANY and code is not None:
        p["code"] = {"kind": code["kind"], "value": code["value"]}
        p["mode"] = "NFM"
        fam = CODE_FAMILY[code["kind"]]
        if family(p.get("digital")) != fam:
            p["digital"] = fam if fam != "NXDN" else (dig if family(dig) == "NXDN" else "NXDN")
            p.pop("analog", None)
    ev = evidence(heard, hz, tone=ANY if tone is None else tone, code=ANY if code is None else code)
    if ev:
        p["evidence"] = ev
    return p


def digital_of(protocol):
    """A program's digital mode for a dsd-neo protocol name ("P25p1",
    "DMR", "YSF", "NXDN", ...); None for one it does not name."""
    p = (protocol or "").upper().replace("-", "")
    for key, mode in (("P25", "P25"), ("DMR", "DMR"), ("YSF", "YSF"), ("FUSION", "YSF"),
                      ("DSTAR", "DSTAR"), ("NXDN48", "NXDN48"), ("NXDN96", "NXDN96"),
                      ("NXDN", "NXDN"), ("DPMR", "dPMR"), ("M17", "M17")):
        if key in p:
            return mode
    return None


def common_digital(heard):
    """The digital mode a frequency carried most often: from the voice
    protocol where voice was decoded, else from syncs on two or more stops
    (one sync alone is too often a false one on noise)."""
    voiced = [digital_of(m) for h in heard
              for m in ((h.get("digital") or {}).get("voice_protocol") or "").split(", ") if m]
    voiced = [m for m in voiced if m]
    if voiced:
        return max(set(voiced), key=voiced.count)
    synced = [digital_of(m) for h in heard
              for m in ((h.get("digital") or {}).get("protocol") or "").split(", ") if m]
    synced = [m for m in synced if m]
    if synced:
        best = max(set(synced), key=synced.count)
        if synced.count(best) >= 2:
            return best
    return None


# -- matching: block wins -------------------------------------------------
#
# A stop is described by what has been read so far (`obs`): "kind" is
# "analog" or "digital"; "tone" (Hz or None), "family" (P25, DMR, NXDN,
# YSF, DSTAR, dPMR, M17, or None when dsd-neo identified nothing) and
# "code" ({"kind", "value"} or None), each UNKNOWN until it is read; and,
# for one call, "tg". A pick includes what it matches and a skip excludes
# what it matches; a stop plays when a pick matches and no skip does.
#
# Which conditions apply to which kind of stop:
# - a tone is analog's: a pick with a tone and no digital mode is an
#   analog channel, and does not match a digital stop;
# - a digital mode, a code and talkgroups are digital's: a row with one
#   matches an analog stop only when it also says analog (a System
#   Fusion repeater in automatic mode);
# - talkgroups are a call's: a pick with talkgroups includes the channel,
#   and only those calls on it play; a skip with talkgroups excludes
#   those calls, never the channel.

UNKNOWN = object()
_OTHER_TONE = -1.0
_OTHER_CODE = {"kind": "?", "value": -1}


def _analog_ok(m):
    return (not m.get("digital") and not m.get("code") and not m.get("talkgroups")) or bool(m.get("analog"))


def _digital_ok(m):
    return m.get("tone") is None or bool(m.get("digital"))


def matches(m, obs, call=False):
    """Does pick or skip `m` match `obs` (no UNKNOWN in it)? With `call`,
    its talkgroups are checked against obs["tg"] too."""
    if obs["kind"] == "analog":
        if not _analog_ok(m):
            return False
        t = m.get("tone")
        return t is None or (obs["tone"] is not None and same_tone(t, obs["tone"]))
    if not _digital_ok(m):
        return False
    fam = obs["family"]
    if m.get("digital") and family(m["digital"]) != fam:
        return False
    c = m.get("code")
    if c and (CODE_FAMILY[c["kind"]] != fam or code_key(c) != code_key(obs["code"])):
        return False
    if call and m.get("talkgroups"):
        return obs.get("tg") is not None and int(obs["tg"]) in m["talkgroups"]
    return True


def _channel(picks, skips, obs):
    inc = [p for p in picks if matches(p, obs)]
    exc = [s for s in skips if not s.get("talkgroups") and matches(s, obs)]
    return inc, exc


def _candidates(picks, skips, obs, final):
    """Every complete obs the unknowns could turn out to be."""
    rows = list(picks) + list(skips)
    tones = [obs["tone"]] if obs.get("tone", None) is not UNKNOWN else (
        [None] if final else [None, _OTHER_TONE] + sorted({m["tone"] for m in rows if m.get("tone")}))
    fams = [obs.get("family")] if obs.get("family", None) is not UNKNOWN else (
        [None] if final else [None, "?"] + sorted({family(m["digital"]) for m in rows if m.get("digital")}
                                                 | {CODE_FAMILY[m["code"]["kind"]] for m in rows if m.get("code")}))
    out = []
    for t in tones:
        for fam in fams:
            if obs.get("code", None) is not UNKNOWN:
                codes = [obs.get("code")]
            elif final:
                codes = [None]
            else:
                codes = [None, _OTHER_CODE] + [m["code"] for m in rows if m.get("code")
                                                and CODE_FAMILY[m["code"]["kind"]] == fam]
            for c in codes:
                out.append(dict(obs, tone=t, family=fam, code=c))
    return out


def decide(picks, skips, obs, final=False):
    """("play", pick), ("skip", why) or ("wait", None) for a stop, given
    the picks and skips on its frequency. It decides as soon as every way
    the unknowns could turn out agrees; at `final`, an unknown is taken as
    absent (no tone, no code)."""
    verdicts = set()
    first = None
    for o in _candidates(picks, skips, obs, final):
        inc, exc = _channel(picks, skips, o)
        v = "play" if inc and not exc else "skip"
        verdicts.add(v)
        if first is None:
            first = (v, o, inc, exc)
        if len(verdicts) > 1:
            return ("wait", None)
    v, o, inc, exc = first
    if v == "play":
        return ("play", inc[0])
    if exc:
        return ("skip", "excluded in the program" + (f": {describe(exc[0])}" if describe(exc[0]) else ""))
    return ("skip", f"not in the program: {describe_obs(o)}")


def call_ok(picks, skips, obs):
    """Does one call play, on a channel that plays? Its talkgroup in
    obs["tg"] (None when the call named none)."""
    inc = [p for p in picks if matches(p, obs, call=True)]
    exc = [s for s in skips if matches(s, obs, call=True)]
    return bool(inc) and not exc


def describe(m):
    """A row's conditions, as the page shows them: "P25, NAC 293, TG 10, 20"."""
    parts = []
    if m.get("digital"):
        parts.append(m["digital"] + (" or analog" if m.get("analog") else ""))
    if m.get("tone"):
        parts.append(f"{m['tone']:.1f} Hz")
    if m.get("code"):
        parts.append(code_text(m["code"]))
    if m.get("talkgroups"):
        parts.append("TG " + ", ".join(str(t) for t in m["talkgroups"]))
    return ", ".join(parts)


def describe_obs(o):
    if o["kind"] == "analog":
        return f"analog, {o['tone']:.1f} Hz" if o.get("tone") else "analog, no tone"
    parts = [o.get("family") or "digital, protocol not identified"]
    if o.get("code"):
        parts.append(code_text(o["code"]))
    return ", ".join(parts)


def dsd_policy(picks, skips):
    """What dsd-neo can enforce on a digital stop, exactly, from the picks
    and skips on its frequency: {"args": receive-filter options,
    "groups": [(talkgroup, "A" or "B")], "allow_only": bool}, or None.

    Allow lists per code kind only when every pick that can carry that
    family names a code (a pick with any code admits them all); block
    lists from skips with a code and no talkgroups, since block wins in
    dsd-neo too. Talkgroups: A rows and a "*" B row (with -W, so a trunked
    system follows only those) when every digital pick lists its
    talkgroups; B rows from skips with talkgroups and no code or mode,
    which hold whatever the code. What it cannot say exactly (talkgroups
    that depend on the code) the scanner checks per call instead."""
    dig = [p for p in picks if _digital_ok(p)]
    excl = [s for s in skips if _digital_ok(s)]
    args = []
    for kind, flag in (("NAC", "nac"), ("CC", "dcc"), ("RAN", "ran")):
        fam = CODE_FAMILY[kind]
        can = [p for p in dig if family(p.get("digital")) in (None, fam)
               and (not p.get("code") or p["code"]["kind"] == kind)]
        fmt = (lambda v: f"{v:03X}") if kind == "NAC" else str
        if can and all(p.get("code") for p in can):
            args += [f"--{flag}-allow", "/".join(fmt(v) for v in sorted({p["code"]["value"] for p in can}))]
        block = sorted({s["code"]["value"] for s in excl if s.get("code") and s["code"]["kind"] == kind
                        and not s.get("talkgroups")})
        if block:
            args += [f"--{flag}-block", "/".join(fmt(v) for v in block)]
    groups, allow_only = {}, False
    if dig and all(p.get("talkgroups") for p in dig):
        for p in dig:
            for t in p["talkgroups"]:
                groups[t] = "A"
        allow_only = True
    for s in excl:
        if s.get("talkgroups") and not s.get("code") and not s.get("digital"):
            for t in s["talkgroups"]:
                groups[t] = "B"                     # block wins
    if not args and not groups:
        return None
    return dict(args=args, groups=sorted(groups.items()), allow_only=allow_only)
