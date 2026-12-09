"""Preflight: a free check of a take's refs and voice bindings BEFORE it is rendered. Advisory only: it never blocks a
render, it returns WARN lines (and ok/note lines) so a wrong ref is caught before credits are spent.

A take is what render_clip gets (or what build_video_prompt returns):
  {"clip_id", "prompt", "image_urls", "audio_urls", "video_urls", "model", "duration"}
  (or {"prompt", "attach": {"image_urls", "audio_urls", "video_urls"}, "model", "duration"}), optional "beat_text".
The prompt names its refs the way build_video_prompt writes them: "Use @Image2 only for MAYA's face and hair",
"Use @Audio1 only for MAYA's voice", "Use @Image4 only for the product: ...". Lines are `NAME says: "..."`.

Checks per take
  refs      every @ImageN / @AudioN / @VideoN in the prompt has an attached file at that slot (count), every attached
            file is named in the prompt, no placeholder (<...>) left in the attach list, and the file at a slot bound to
            a character doesn't carry ANOTHER character's name (order)
  voices    every speaking character has an @Audio bound to their voice, unless this take creates their voice ref (the
            first take they speak in while no voice ref exists anywhere yet); a voices/NAME*.wav that exists but isn't
            bound is a WARN
  faces     every on-screen character has a face / character-sheet @Image bound (any face in any ref bleeds onto an
            unbound person)
  product   a take that shows the product binds an @Image to a real product photo
  night     a night scene says the windows are dark ("fully dark outside, windows black")
  duration  the take fits the model's min/max seconds, and the spoken lines fit the take
Across takes (same ad)
  each character's voice sits in the same @Audio slot and uses the same file in every take; one voice file is never
  bound to two characters.
"""
import pathlib, re

from . import prices

KINDS = ("Image", "Audio", "Video")
BIND = re.compile(r"@?\b(Image|Audio|Video)(\d+)\s+(?:only\s+for|=|is\s+for|for)\s+(.*?)"
                  r"(?=(?:,|;|\s+and)?\s+(?:Use\s+)?@?\b(?:Image|Audio|Video)\d+\s+(?:only\s+for|=|for\s)|[.;\n]|$)",
                  re.I)
MENTION = re.compile(r"@(Image|Audio|Video)(\d+)(?!\d)")
SPEAK = re.compile(r"\b([A-Z][A-Z'\-]+(?:\s[A-Z][A-Z'\-]+)?)\b(\s*\([^)]*\))?\s+says\b")
POSS = re.compile(r"\b([A-Z][A-Za-z'\-]+)(?:'s|’s)\b")
SCENE_NAME = re.compile(r"^\s*-?\s*([A-Z][A-Z'\-]{1,30}):", re.M)
QUOTE = re.compile(r"\"[^\"]*\"|“[^”]*”")
NIGHT = re.compile(r"\bnight\b|\bevening\b|after dark|\bmidnight\b|\b(?:[1-4]|1[0-2])\s*(?:am|a\.m\.)\b", re.I)
DARK = re.compile(r"windows?\s+(?:are\s+|stay\s+|look\s+)?(?:black|dark|pitch[- ]black)|dark\s+outside|black\s+outside|"
                  r"no\s+daylight|(?:black|dark|pitch[- ]black)\s+windows?", re.I)
DAYLIGHT = re.compile(r"\bdaylight\b|\bsunlight\b|\bsunny\b|\bmorning sun\b", re.I)
FACE = re.compile(r"\bface\b|\bhair\b|\bsheet\b|\blook\b|\bidentity\b|\bcharacter\b|\bperson\b|\bfull body\b", re.I)
OUTFIT = re.compile(r"\bclothes\b|\boutfit\b|\bwardrobe\b", re.I)
VOICE = re.compile(r"\bvoice\b", re.I)
PRODUCT = re.compile(r"\bproduct\b", re.I)
ROOM = re.compile(r"\broom\b|\blayout\b|\bfurniture\b|\bset\b|\bbackground\b|\bkitchen\b|\bbedroom\b|\bliving room\b", re.I)
INSERT = re.compile(r"hands and objects only|close-up on hands and object|\binsert\b", re.I)
NO_PRODUCT = re.compile(r"\b(?:no|without|not)\b[^.\n]{0,20}\bproduct\b", re.I)
OFF = re.compile(r"off[- ]screen|\bV\.?O\.?\b|voice ?over|on the phone|phone call", re.I)
NOT_NAMES = {"SHOT", "SHOTS", "SCENE", "RULES", "STYLE", "VOICES", "CONTINUITY", "PACE", "REFERENCES", "NOTES", "TIME",
             "WHERE", "MOOD", "VO", "OK", "TV", "AI", "USE", "IGNORE", "NO", "THE", "A", "I", "ONE", "BEAT", "PACKAGING",
             "CAST", "SETTING", "PRONOUNCE", "VOICEOVER", "NARRATOR"}
SILENT = re.compile(r"\bsilent(?:\s+(?:shot|take|insert))?\b|\bno speech\b|\bnobody (?:speaks|talks)\b|\bno dialogue\b|"
                    r"\bno talking\b", re.I)
HANDS_ONLY = re.compile(r"ignore (?:her|his|their|its|the) face|\bno (?:people'?s )?faces?\b|face (?:is )?not in (?:the )?frame|"
                        r"\bno face in frame\b|hands and objects only|hands only|close-up on hands", re.I)
# a story-state word in a face ref's file name or its binding: the model copies the ref's expression into the take
DISTRESS = re.compile(r"sad|tear|cry|crying|hurt|miser|upset|tired|exhaust|worn|angry|scared|worried|anxious|stress|"
                      r"grief|griev|broken|(?:^|_)start|(?:^|_)before|_low\b|distress", re.I)
# the same, in prose (a SCENE note or a Mood line): only words that describe a person's feeling
DISTRESS_TEXT = re.compile(r"\bsad\b|tear(?:y|s|ful)|\bcry|\bcries\b|\bhurt\b|miserable|\bupset\b|exhausted|"
                           r"worn[- ]out|\bangry\b|\bscared\b|\bworried\b|anxious|stressed|grie(?:f|ving)|heartbroken|"
                           r"distraught|devastated|\btired\b|in pain\b", re.I)
UPBEAT = re.compile(r"calm|happy|relie|rested|smil|after|\bend\b|_end|proud|vindicat|glow|warm|joy|content|healed|"
                    r"healthy|confident|composed|bright|relaxed", re.I)
# a payoff / happy beat: the scene text (outside the quoted lines) or the beat's tags say so
PAYOFF = re.compile(r"\bpayoff\b|\bpay-off\b|\bhappy ending\b", re.I)
GLAD = re.compile(r"relie(?:f|ved)|vindicat|\bhappy\b|\bproud\b|triumph|victor|\bwins?\b|\brested\b|\bjoy|grateful|"
                  r"beaming|laugh|at peace|\bcontent(?:ed)?\b|composed|confident|half smile|dry (?:clear )?eyes|"
                  r"warm smile|\bcalm\b|\bsmil(?:e|es|ing)\b", re.I)
NEGATED = re.compile(r"\b(?:not|no|never|without|isn't|aren't)\s+(?:\w+\s+){0,1}\w+", re.I)
MOOD = re.compile(r"^\s*Mood:\s*(.+)$", re.I | re.M)
# a door (or gate) moving on screen: the most often broken physical action in AI video
DOOR = re.compile(r"\b(?:opens?|opening|swings?\s+open|pulls?\s+open|pushes?\s+open|closes?|closing|shuts?|slams?)\s+"
                  r"(?:the\s+|her\s+|his\s+|their\s+|a\s+)?(?:\w+\s+)?(?:door|gate)s?\b|"
                  r"\b(?:door|gate)\s+(?:opens|swings|closes|slams|creaks open)\b", re.I)
VOICE_MIN_S, VOICE_MAX_S = 2.0, 30.0   # Kie: "Each reference audio must be between 2 and 30 seconds" (422, not billed)
AUDIO_EXT = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg")
IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")


# ------------------------------------------------------------------------------------------------ parsing
def _blocks(prompt):
    """{HEADER: text} for the block template (REFERENCES, SCENE, SHOTS...); '' holds text before any header."""
    out, cur = {"": []}, ""
    for line in (prompt or "").splitlines():
        m = re.match(r"^\s*([A-Z][A-Z ]{2,20}):\s*$", line)
        if m:
            cur = m.group(1).strip()
            out.setdefault(cur, [])
            continue
        out.setdefault(cur, []).append(line)
    return {k: "\n".join(v) for k, v in out.items()}


def bindings(text):
    """{(kind, n): role} from 'Use @Image2 only for MAYA's face...' / 'Image1 = ...' (first binding of a slot wins)."""
    out = {}
    for kind, n, role in BIND.findall(text or ""):
        out.setdefault((kind.title(), int(n)), role.strip())
    return out


def mentions(text):
    return {(k.title(), int(n)) for k, n in MENTION.findall(text or "")}


def canon(name, cast):
    """A name as the cast spells it: 'DIAZ' -> 'OFFICER DIAZ' when the cast has a two-word name ending (or starting)
    with it, so a voices/DIAZ.wav or "DIAZ's face" binds to OFFICER DIAZ instead of a phantom second person."""
    n = str(name or "").upper().replace("_", " ").strip()
    if not n or n in cast:
        return n
    for c in sorted(cast, key=len, reverse=True):
        if " " in c and n in c.split():
            return c
    return n


def _names_in(role, cast):
    """Characters a binding role names: NAME's ..., or a bare cast name."""
    multi = [c for c in cast if " " in c and re.search(rf"\b{re.escape(c)}\b", role or "", re.I)]
    got = list(multi)
    got += [n.upper() for n in POSS.findall(role or "")]
    got += [w for w in re.findall(r"\b([A-Z][A-Z'\-]+)\b", role or "") if w in cast]
    if not got:
        got = [c for c in cast if len(c) > 2 and re.search(rf"\b{re.escape(c)}\b", role or "", re.I)]
    return [n for n in dict.fromkeys(canon(g, cast) for g in got) if n not in NOT_NAMES and n != "IT"]


def _vfiles(proj, n):
    """voices/ files for a character: NAME.wav, NAME_2.wav, or the last/first word of a two-word name (DIAZ.wav for
    OFFICER DIAZ)."""
    v = (proj or {}).get("voices", {})
    for k in (n, n.replace(" ", "_"), *reversed(n.split())):
        if v.get(k):
            return v[k]
    return []


def speakers(text):
    """[(NAME, on_screen)] for every `NAME says` / `NAME (off screen) says` in the prompt (dialogue quotes stripped)."""
    body = QUOTE.sub('""', text or "")
    out = {}
    for name, paren, in SPEAK.findall(body):
        n = name.strip().upper()
        if n in NOT_NAMES or len(n) < 2:
            continue
        out.setdefault(n, not (paren and OFF.search(paren)))
    return list(out.items())


def _base(x):
    s = str(x or "")
    return pathlib.PurePosixPath(re.sub(r"[?#].*$", "", s)).name or s


def _has_name(path, name):
    b = re.sub(r"[^a-z0-9]+", " ", _base(path).lower())
    return bool(re.search(rf"(?:^| ){re.escape(name.lower())}(?: |$|\d)", b))


def _is_placeholder(x):
    return bool(re.match(r"^\s*<.*>\s*$", str(x or "")))


def _norm_take(t, i):
    t = dict(t or {})
    att = t.get("attach") or {}
    plan = t.get("plan") or {}
    get = lambda k: t.get(k) if t.get(k) is not None else (att.get(k) if att.get(k) is not None else plan.get(k))  # noqa: E731
    return {"clip_id": str(t.get("clip_id") or t.get("id") or t.get("beat") or plan.get("clip_id") or f"take{i + 1}"),
            "prompt": str(t.get("prompt") or plan.get("prompt") or ""),
            "Image": list(get("image_urls") or []), "Audio": list(get("audio_urls") or []),
            "Video": list(get("video_urls") or []),
            "model": str(t.get("model") or plan.get("model") or ""),
            "duration": t.get("duration") or plan.get("duration"),
            "beat_text": str(t.get("beat_text") or ""), "order": t.get("first_at") or t.get("order") or i,
            "pad": bool(t.get("pad_ref_video") or plan.get("pad_ref_video"))}


def _natkey(cid):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", str(cid).lower())]


def _line_secs(text):
    return max(2.8, len(text.split()) / 2.4 + 0.5)


# ------------------------------------------------------------------------------------------------ project folder
def load_project(ad_dir):
    """An ad folder (ads/<slug>/): voices/, refs/ (product photos, character sheets), SCRIPT.md beats, takes/*.json
    (render requests saved by render_clip with project_dir). Returns (project, takes)."""
    import json
    d = pathlib.Path(ad_dir).expanduser()
    proj = {"dir": str(d), "voices": {}, "product_photos": [], "images": [], "beats": {}, "night_beats": set()}
    vd = d / "voices"
    if vd.is_dir():
        for v in sorted(vd.iterdir()):
            if v.suffix.lower() in AUDIO_EXT:
                n = re.split(r"[-_. ]", v.stem)[0].upper()
                proj["voices"].setdefault(n, []).append(str(v))
                full = re.split(r"[-. ]", v.stem)[0].replace("_", " ").upper().strip()
                if full != n and not re.search(r"\b(?:V\d+|TAKE\d*|\d+)$", full):   # OFFICER_DIAZ.wav -> OFFICER DIAZ
                    proj["voices"].setdefault(full, []).append(str(v))
    for sub in ("refs", "sheets", "chars"):
        rd = d / sub
        if rd.is_dir():
            for p in sorted(rd.rglob("*")):
                if p.suffix.lower() in IMG_EXT:
                    proj["images"].append(str(p))
                    rel = str(p.relative_to(d)).lower()
                    if "product" in rel or re.fullmatch(r"p\d+", p.stem.lower()):
                        proj["product_photos"].append(str(p))
    scr = d / "SCRIPT.md"
    if scr.is_file():
        from .scriptfmt import parse_script
        _, beats = parse_script(scr.read_text(encoding="utf-8", errors="ignore"))
        for b in beats:
            proj["beats"][str(b["id"])] = b
    takes = []
    td = d / "takes"
    if td.is_dir():
        for f in sorted(td.glob("*.json")):
            try:
                t = json.loads(f.read_text())
                t.setdefault("clip_id", f.stem)
                takes.append(t)
            except (OSError, ValueError):
                continue
    return proj, takes


def _beat_for(proj, cid):
    """T3 / T3b / 3 -> beat 3 of SCRIPT.md (the editing guide's naming)."""
    m = re.match(r"^\D*?(\d+)", str(cid))
    return (proj or {}).get("beats", {}).get(m.group(1)) if m else None


# ------------------------------------------------------------------------------------------------ the check
def check(takes, focus="", project=None, product_words=None, voice_source=None):
    """takes: list of take dicts (see module doc). focus: one clip_id to report on (others still count for the
    cross-take checks). Returns {"lines", "takes": {clip: [lines]}, "general": [...], "warnings": n, "text"}."""
    proj = project or {}
    ts = [_norm_take(t, i) for i, t in enumerate(takes or [])]
    seen = {}
    for t in ts:                         # one entry per clip id: the last request wins, the first one sets the order
        if t["clip_id"] in seen:
            t["order"] = seen[t["clip_id"]]["order"]
        seen[t["clip_id"]] = t
    ts = list(seen.values())
    pw = [w.strip() for w in (product_words or []) if str(w).strip()]
    prod_rx = re.compile(r"\bproduct\b" + "".join(rf"|\b{re.escape(w)}\b" for w in pw), re.I)
    declared = {str(k).upper(): str(v) for k, v in (voice_source or {}).items()}

    # pass 1: parse
    for t in ts:
        text = t["prompt"]
        bl = _blocks(text)
        t["binds"] = bindings(text)
        t["mentions"] = mentions(text)
        spk = speakers(text)
        beat = _beat_for(proj, t["clip_id"])
        t["silent"] = bool(SILENT.search(QUOTE.sub('""', text))) and not spk   # a silent insert: no lines, no voices
        if beat and not t["silent"]:
            for it in beat["items"]:
                if it["kind"] == "say" and it["speaker"] not in dict(spk):
                    spk.append((it["speaker"], True))
        if t["beat_text"] and not t["silent"]:
            from .scriptfmt import parse_script
            bt = t["beat_text"] if re.search(r"^\s*(#+\s*)?BEAT\b", t["beat_text"], re.I | re.M) else \
                "BEAT 1:\n" + t["beat_text"]
            for b in parse_script(bt)[1][:1]:
                for it in b["items"]:
                    if it["kind"] == "say" and it["speaker"] not in dict(spk):
                        spk.append((it["speaker"], True))
        t["spk"] = spk
        cast = {n for n, _ in spk}
        cast |= {n.upper() for n in SCENE_NAME.findall(bl.get("SCENE", ""))} - NOT_NAMES
        for (k, _), role in t["binds"].items():
            cast |= set(_names_in(role, cast)) if (FACE.search(role) or OUTFIT.search(role) or VOICE.search(role)) else set()
        t["cast"] = cast
        t["blocks"] = bl
        t["beat"] = beat
    all_cast = set().union(*[t["cast"] for t in ts]) if ts else set()
    all_cast |= {canon(v, all_cast) for v in proj.get("voices", {})}
    for t in ts:                         # on screen: speakers on screen + cast names in SCENE / SHOTS outside quotes
        body = QUOTE.sub('""', "\n".join(v for k, v in t["blocks"].items() if k in ("SCENE", "SHOTS", "")))
        body = "\n".join(BIND.sub(" ", l) for l in body.splitlines())
        on = {n for n, vis in t["spk"] if vis}
        on |= {c for c in all_cast if re.search(rf"\b{re.escape(c)}\b", body)}
        off = {n for n, vis in t["spk"] if not vis}
        t["on_screen"] = sorted(on - off)

    # voice bindings: character -> [(clip, slot, file)]
    vb = {}
    for t in ts:
        t["voice_slots"] = {}
        for (k, i), role in sorted(t["binds"].items()):
            if k != "Audio":
                continue
            who = _names_in(role, all_cast)
            if not who:
                continue
            f = t["Audio"][i - 1] if i <= len(t["Audio"]) else None
            t["voice_slots"][who[0]] = (i, f)
            vb.setdefault(who[0], []).append((t["clip_id"], i, f))
    order = sorted(ts, key=lambda t: (float(t["order"]) if isinstance(t["order"], (int, float)) else 0.0,
                                      _natkey(t["clip_id"])))
    first_unbound = {}
    for t in order:
        for n, _ in t["spk"]:
            if n not in t["voice_slots"]:
                first_unbound.setdefault(n, t["clip_id"])

    general = []
    # cross-take: same slot, same file, no shared voice
    for n, rows in sorted(vb.items()):
        slots = {}
        for cid, i, _ in rows:
            slots.setdefault(i, []).append(cid)
        if len(slots) > 1:
            general.append(f"WARN {n}'s voice sits in different slots: " + "; ".join(
                f"@Audio{i} in {', '.join(c)}" for i, c in sorted(slots.items()))
                + ": keep each character's voice in the same @Audio slot in every take")
        files = {}
        for cid, _, f in rows:
            if f:
                files.setdefault(_base(f), []).append(cid)
        if len(files) > 1:
            general.append(f"WARN {n}'s voice uses different files: " + "; ".join(
                f"{f} in {', '.join(c)}" for f, c in sorted(files.items()))
                + ": bind the same voice clip in every take or the voice drifts between shots")
    owners = {}
    for n, rows in vb.items():
        for cid, _, f in rows:
            if f and not _is_placeholder(f):
                owners.setdefault(_base(f), {}).setdefault(n, cid)
    for f, who in sorted(owners.items()):
        if len(who) > 1:
            general.append(f"WARN shared voice: {', '.join(sorted(who))} {'both' if len(who) == 2 else 'all'} bind {f} ("
                           + ", ".join(f"{n} in {c}" for n, c in sorted(who.items())) + "): one voice per character")

    report = {}
    for t in ts:
        if focus and t["clip_id"] != focus:
            continue
        report[t["clip_id"]] = _take_lines(t, ts, proj, all_cast, vb, first_unbound, declared, prod_rx, pw)
    if focus:
        general = [g for g in general if re.search(rf"\b{re.escape(focus)}\b", g)]
    warns = sum(l.startswith("WARN") for ls in report.values() for l in ls) + sum(g.startswith("WARN") for g in general)
    lines = list(general)
    for cid, ls in report.items():
        lines += [f"{cid}: {l}" for l in ls]
    text = "\n".join(["PREFLIGHT (advisory: nothing is blocked)"] + ["  " + g for g in general]
                     + [f"  {cid:6} {'WARN' if any(l.startswith('WARN') for l in ls) else 'ok'}\n"
                        + "\n".join(f"         {l}" for l in ls) for cid, ls in report.items()]
                     + [f"{warns} warning(s)" + ("" if warns else ": refs and voice bindings look clean")])
    return {"warnings": warns, "general": general, "takes": report, "lines": lines, "text": text,
            "warn_lines": [l for l in lines if re.match(r"^(?:[^:]{1,40}: )?WARN ", l)]}


def _take_lines(t, ts, proj, all_cast, vb, first_unbound, declared, prod_rx, pw):
    out = []
    W = out.append
    cid, text, binds = t["clip_id"], t["prompt"], t["binds"]
    if not text.strip():
        return ["WARN no prompt text"]
    # ---- refs: count + order
    for kind in KINDS:
        att = t[kind]
        n_att = len(att) + (1 if kind == "Video" and t["pad"] else 0)
        named = sorted(i for k, i in t["mentions"] | set(binds) if k == kind)
        over = [i for i in named if i > n_att]
        if over:
            W(f"WARN the prompt names {', '.join(f'@{kind}{i}' for i in over)} but only {len(att)} {kind.lower()} "
              f"ref(s) are attached: attach them in that order (build_video_prompt's attach list) or fix the numbers")
        silent = [i for i in range(1, len(att) + 1) if (kind, i) not in t["mentions"] and (kind, i) not in binds]
        if silent:
            W(f"WARN attached but never named in the prompt: {', '.join(f'@{kind}{i}' for i in silent)} "
              f"({', '.join(_base(att[i - 1]) for i in silent)}): give each one job ('Use @{kind}{silent[0]} only for "
              f"...') or the model leaks it into the take")
        ph = [i for i, x in enumerate(att, 1) if _is_placeholder(x)]
        if ph:
            W(f"WARN @{kind}{ph[0]} is still a placeholder ({att[ph[0] - 1]}): attach the real file")
    for (kind, i), role in sorted(binds.items()):
        if i > len(t[kind]):
            continue
        f = t[kind][i - 1]
        if _is_placeholder(f):
            continue
        who = _names_in(role, all_cast)
        if kind in ("Image", "Audio") and who:
            others = [c for c in all_cast if c not in who and len(c) > 2 and _has_name(f, c)]
            if others and not any(_has_name(f, w) for w in who):
                W(f"WARN @{kind}{i} is bound to {who[0]} ({role[:40]}) but the attached file is {_base(f)} "
                  f"(looks like {others[0]}'s): the refs are out of order")
        if kind == "Image" and PRODUCT.search(role) and any(_has_name(f, c) for c in all_cast if len(c) > 2):
            W(f"WARN @Image{i} is the product slot but the attached file is {_base(f)} (a character ref?)")
        if kind == "Audio" and f and not re.match(r"^https?://", str(f)) and pathlib.Path(str(f)).suffix.lower() \
                not in AUDIO_EXT + (".mp4", ".mov", ""):
            W(f"WARN @Audio{i} is {_base(f)}: not an audio file")
    # ---- voices
    for n, vis in t["spk"]:
        slot = t["voice_slots"].get(n)
        vfiles = _vfiles(proj, n)
        if slot:
            i, f = slot
            if f is None:
                continue                                  # counted above (named but not attached)
            if vfiles and not any(_base(v) == _base(f) for v in vfiles) and not _has_name(f, n) \
                    and not any(f"@Audio{i} is bound to {n}" in l for l in out):
                W(f"note {n}: @Audio{i} attaches {_base(f)}, not voices/{_base(vfiles[0])}")
            continue
        elsewhere = [(c, i, f) for c, i, f in vb.get(n, []) if c != cid]
        if declared.get(n) == cid:
            W(f"ok   {n}: this take creates {n}'s voice ref (voice_source); cut it with voice_clip after")
        elif vfiles:
            W(f"WARN {n} speaks but no @Audio is bound to {n}'s voice, though {_base(vfiles[0])} exists: attach it "
              f"(audio_urls) and add 'Use @AudioN only for {n}'s voice'")
        elif elsewhere:
            c, i, f = elsewhere[0]
            W(f"WARN {n} speaks but no @Audio is bound here; {c} binds {n}'s voice as @Audio{i}"
              + (f" ({_base(f)})" if f else "") + f": bind the same clip in the same slot")
        elif declared.get(n) and declared[n] != cid:
            W(f"WARN {n} has no voice ref yet and {declared[n]} is meant to create it: render that first, cut "
              f"voices/{n.replace(' ', '_')}.wav (voice_clip), then bind it here")
        elif first_unbound.get(n) == cid:
            W(f"ok   {n}: no voice ref yet, so this take creates it (cut voices/{n.replace(' ', '_')}.wav with voice_clip after; "
              f"bind it in every later take)")
        else:
            W(f"WARN {n} has no voice ref and {first_unbound.get(n)} is meant to create it: render that first, cut "
              f"voices/{n.replace(' ', '_')}.wav (voice_clip), then bind it here so the voice matches")
    # ---- faces / character sheets for everyone on screen
    face_for = {}
    for (k, i), role in binds.items():
        if k == "Image" and FACE.search(role) and not PRODUCT.search(role) and not ROOM.search(role.split("'")[0]):
            for n in _names_in(role, all_cast):
                face_for.setdefault(n, i)
    hands_only = bool(HANDS_ONLY.search(text))   # a hands / phone insert: nobody's face is in frame
    for n in ([] if hands_only else t["on_screen"]):
        if n not in face_for:
            outfit = [i for (k, i), r in binds.items() if k == "Image" and n in _names_in(r, all_cast)]
            W(f"WARN {n} is on screen but no face / character-sheet @Image is bound to {n}"
              + (f" (only @Image{outfit[0]}, not a face)" if outfit else "")
              + ": any face in the refs can bleed onto them; attach their face lock or sheet")
    # ---- product
    body = QUOTE.sub('""', "\n".join(v for k, v in t["blocks"].items() if k not in ("REFERENCES",)))
    body = "\n".join(l for l in body.splitlines() if not BIND.search(l))
    shows = (bool(prod_rx.search(body)) and not NO_PRODUCT.search(body)) or (
        bool(INSERT.search(text)) and not t["spk"])
    if t["beat"] and pw and any(prod_rx.search(it["text"]) for it in t["beat"]["items"] if it["kind"] == "act"):
        shows = True
    if shows:
        pslots = [i for (k, i), r in binds.items() if k == "Image" and (PRODUCT.search(r) or (pw and prod_rx.search(r)))]
        if not pslots:
            W("WARN this take shows the product but no @Image is bound to a real product photo: attach one "
              "('Use @ImageN only for the product: its exact shape, color and finish'); AI can't invent it right")
        elif proj.get("product_photos"):
            real = {_base(p) for p in proj["product_photos"]}
            got = [t["Image"][i - 1] for i in pslots if i <= len(t["Image"])]
            if got and not any(_base(g) in real or "product" in str(g).lower() for g in got):
                W(f"note product slot attaches {', '.join(_base(g) for g in got)}: not one of the product photos in "
                  f"refs/ ({', '.join(sorted(real)[:3])}); fine if it was made from one")
    # ---- story state: a happy / payoff beat must not bind a face ref made in the story's low moment
    _state_lines(W, t, proj, face_for, binds)
    # ---- physical action: a door that opens on screen
    shots = QUOTE.sub('""', t["blocks"].get("SHOTS", "") or t["blocks"].get("", ""))
    m_door = DOOR.search(shots)
    if m_door and not re.search(r"already open", shots, re.I):
        W(f"WARN a door moves on screen (\"{m_door.group(0).strip()}\"): AI video breaks doors (they bend, slide, open "
          "the wrong way or through people). Start the shot with the door already open (cut on the action) or keep "
          "the swing off screen; in review, step through it frame by frame")
    # ---- voice refs: Kie takes 2-30 s per reference audio
    for i, f in enumerate(t["Audio"], 1):
        d = _audio_secs(f)
        if d is not None and not VOICE_MIN_S <= d <= VOICE_MAX_S:
            W(f"WARN @Audio{i} ({_base(f)}) is {d:.2f}s: Kie rejects reference audio under {VOICE_MIN_S:g} s or over "
              f"{VOICE_MAX_S:g} s (the render fails, not billed). Re-cut it with voice_clip (it pads a short line with "
              "the take's own room tone to >= 2.2 s)")
    # ---- night: windows dark
    scene_txt = QUOTE.sub('""', "\n".join(v for k, v in t["blocks"].items() if k in ("SCENE", "", "REFERENCES")))
    night = bool(NIGHT.search(scene_txt)) or bool(t["beat"] and NIGHT.search(t["beat"].get("title", "")))
    if night and not DARK.search(text):
        W("WARN night scene but the prompt never says the windows are dark: add 'Time: night, fully dark outside, "
          "windows black, warm lamps on inside' (models paint daylight in the windows otherwise)")
    if night and DAYLIGHT.search(re.sub(r"no daylight", "", scene_txt, flags=re.I)):
        W("WARN night scene but the prompt also asks for daylight: pick one")
    # ---- duration
    mk = prices.model_key(t["model"]) if t["model"] else None
    m = prices.KIE_VIDEO.get(mk) if mk else None
    try:
        dur = float(t["duration"]) if t["duration"] not in (None, "") else None
    except (TypeError, ValueError):
        dur = None
    if m and dur is not None:
        if dur > m["max_s"]:
            W(f"WARN {dur:g}s is over {mk}'s max of {m['max_s']}s: split the beat into two takes (cut on a reaction)")
        elif dur < m["min_s"]:
            W(f"WARN {dur:g}s is under {mk}'s minimum of {m['min_s']}s")
    lines = re.findall(r"\bsays:?\s*[\"“]([^\"”]+)[\"”]", text)
    secs = sum(_line_secs(x) for x in lines)
    if lines and dur is not None and secs > dur + 1:
        W(f"WARN the {len(lines)} line(s) need ~{secs:.0f}s but the take is {dur:g}s: raise duration or split the beat")
    if lines and m and secs > m["max_s"]:
        W(f"WARN the lines need ~{secs:.0f}s, more than {mk}'s max {m['max_s']}s: split into two takes")
    return out or ["ok"]


def _audio_secs(f):
    """Length of a local .wav (stdlib wave); None for URLs, other formats or unreadable files."""
    import wave
    p = pathlib.Path(str(f or ""))
    if re.match(r"^https?://", str(f or "")) or p.suffix.lower() != ".wav" or not p.is_file():
        return None
    try:
        with wave.open(str(p)) as w:
            return w.getnframes() / float(w.getframerate() or 1)
    except (wave.Error, OSError, EOFError):
        return None


def take_mood(t):
    """'payoff' / 'glad' / None: the script beat's tags or title, the Mood line, or the scene text outside the quoted
    lines say this take is the payoff or a happy, relieved moment."""
    text = QUOTE.sub('""', t["prompt"])
    beat = t.get("beat") or {}
    tags = " ".join(beat.get("tags") or []) + " " + str(beat.get("title") or "")
    if PAYOFF.search(tags) or re.search(r"\[(?:payoff|happy|end)\]", t.get("beat_text") or "", re.I):
        return "payoff"
    mood = NEGATED.sub(" ", " ".join(MOOD.findall(text)))
    if mood and GLAD.search(mood) and not DISTRESS_TEXT.search(mood.rsplit(" then ", 1)[-1]):
        return "glad"
    body = "\n".join(v for k, v in t["blocks"].items() if k in ("SCENE", "SHOTS", "PACE", ""))
    body = QUOTE.sub('""', "\n".join(l for l in body.splitlines() if not BIND.search(l)))
    body = NEGATED.sub(" ", body)   # "NOT sad, NOT teary, no tears" is a happy note, not a sad one
    if PAYOFF.search(body):
        return "payoff"
    if len({m.lower() for m in GLAD.findall(body)}) >= 2 and not DISTRESS_TEXT.search(body):
        return "glad"
    return None


def ref_state(text):
    """'distressed' / 'upbeat' / None from a ref's file name or binding words (nina_face_start.png, mark_rested.png)."""
    d, u = bool(DISTRESS.search(text or "")), bool(UPBEAT.search(text or ""))
    return "distressed" if d and not u else "upbeat" if u and not d else None


def _state_lines(W, t, proj, face_for, binds):
    mood = take_mood(t)
    t["mood"] = mood
    if not mood:
        return
    imgs = (proj or {}).get("images", [])
    word = "payoff" if mood == "payoff" else "happy / relieved"
    lines = {}
    for l in t["blocks"].get("SCENE", "").splitlines():
        m = SCENE_NAME.match(l)
        if m:
            lines[canon(m.group(1), t["cast"])] = NEGATED.sub(" ", l)
    for n, i in sorted(face_for.items()):
        if lines:   # per-character SCENE notes: only the ones written as happy / relieved here
            ln = lines.get(n, "")
            if not GLAD.search(ln) or DISTRESS_TEXT.search(ln.rsplit(" then ", 1)[-1]):
                continue
        if i > len(t["Image"]) or _is_placeholder(t["Image"][i - 1]):
            continue
        f, role = t["Image"][i - 1], binds.get(("Image", i), "")
        stem = _base(f).rsplit(".", 1)[0].replace("-", "_")
        st = ref_state(stem) or ref_state(role)
        if st == "distressed":
            W(f"WARN {n}'s face ref @Image{i} ({_base(f)}) is a low-moment state, but this is a {word} beat: the model "
              "copies the ref's expression (teary red eyes, trembling lips) into the take. Bind "
              f"{n}'s end-state ref (build_character_prompt states=[...] makes one from the face lock) and say the "
              "emotion in SCENE")
        elif st is None:
            key = n.split()[-1]
            others = [p for p in imgs if _has_name(p, key) and _base(p) != _base(f)
                      and ref_state(_base(p).rsplit(".", 1)[0].replace("-", "_")) == "upbeat"]
            if others:
                W(f"note {n}: this {word} beat binds {_base(f)}, but {_base(others[0])} looks like {n}'s end-state "
                  "ref: is this the right one?")
            else:
                W(f"{'WARN' if lines else 'note'} {n} has one face ref ({_base(f)}) and this is a {word} beat: if that "
                  "ref was made in the story's low moment (sad, tired, teary), the payoff inherits that face. Make an end-state ref "
                  "(build_character_prompt states=['end: ...']), save it as <name>_face_end.png and bind it here")
