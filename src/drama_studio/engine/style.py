"""STYLE.md: the member's own taste, so the workflow bends to them instead of one creator's style.

The tools are the workflow; STYLE.md is the member's taste. Sections are plain markdown (`## Heading`) with optional
`- Key: value` lines the tools read (pace, target length, cast age, music preset, allowed claims, preferred engines).
Hints in <angle brackets> count as empty. Results the member logs (log_result) append to "Hooks that worked FOR ME"
or "What failed FOR ME", so the profile grows from their own ads.
"""
import datetime, re

from .stories import ENGINES

# key, heading, template body
SECTIONS = [
    ("brand_product", "Brand + product", "- Brand: <brand name>\n- Product: <short product name>\n"
     "- What makes it worth buying: <one plain line>"),
    ("pronunciation", "Pronunciation", "- <word: how it is said out loud, e.g. a brand name and its respelling>"),
    ("audience", "Audience", "- Age: <e.g. 25-45>\n- Gender: <women / men / anyone>\n"
     "- Who buys: <e.g. adult daughters>\n- Who it's for: <e.g. their mom; same person if they buy for themselves>"),
    ("offer_claims", "Offer and allowed claims", "- Offer: <the live offer, exactly as you run it>\n"
     "- Allowed claims: <claims you may make, separated by | , e.g. handmade | ships in 2 days>\n"
     "- Never say: <claims, prices or words you never use>"),
    ("angles", "Angles I run", "- gift\n- relationship\n- self-care / calm\n- cheating / betrayal\n- grief\n"
     "- protective parent\n<edit: keep the ones you run, add your own>"),
    ("engines", "Engines I prefer / avoid", "- Prefer: <engine ids, comma-separated: " + ", ".join(ENGINES) + ">\n"
     "- Avoid: <engine ids you never use>"),
    ("tone", "Tone and taste notes", "- <e.g. quiet and real, no shouting matches; humor ok; never preachy>"),
    ("pacing", "Pacing", "- Default pace: <brisk | heavy>\n- Target length: <seconds, e.g. 45>"),
    ("look", "Visual look", "- Settings: <e.g. lived-in homes, kitchens, cars; or offices, gyms>\n"
     "- Wardrobe: <e.g. everyday casual, muted colors>\n- Cast age range: <e.g. 30-50>"),
    ("music", "Music", "- Preset: <preset id from list_music, or empty>\n- Own file: <path to your own track, or empty>\n"
     "- Level dB: <empty = the bed is measured and set ~18 dB under the voices; or a number, lower = quieter>"),
    ("captions", "Captions style", "- <e.g. 2-4 words, white with black outline, lower third, no emojis>"),
    ("hooks_worked", "Hooks that worked FOR ME", ""),
    ("failed", "What failed FOR ME", ""),
    ("references", "My reference ads", "- <links to ads you like the structure or feel of>"),
    ("volume", "Weekly volume goal", "- <ads per week, e.g. 3>"),
]
KEYS = [k for k, _, _ in SECTIONS]
HEADING = {k: h for k, h, _ in SECTIONS}
_BY_NAME = {re.sub(r"[^a-z0-9]+", " ", h.lower()).strip(): k for k, h, _ in SECTIONS}

QUESTIONS = [
    {"section": "brand_product", "ask": "What do you sell? Brand and product, one line.", "choices": None},
    {"section": "audience", "ask": "Who buys it?", "choices": ["women 18-34", "women 35-54", "women 55+", "men 18-34",
                                                             "men 35-54", "anyone", "other (type it)"]},
    {"section": "audience", "ask": "Do they buy it for themselves or for someone else?",
     "choices": ["for themselves", "as a gift (for whom?)", "for someone they look after (kid, parent, pet)",
                 "both"]},
    {"section": "offer_claims", "ask": "Your live offer, and the claims you are allowed to make (anything else is off "
     "limits).", "choices": None},
    {"section": "angles", "ask": "Which angles do you run? (pick any)", "choices": [
        "gift", "relationship", "self-care / calm", "cheating / betrayal", "grief", "protective parent", "family / in-laws",
        "money / class", "comeback / second chance", "health scare / caring for someone", "other (type it)"]},
    {"section": "engines", "ask": "Any story engines you love or never want? (drama://story-engines)",
     "choices": [f"{k}: {e['name']}" for k, e in ENGINES.items()] + ["no preference"]},
    {"section": "tone", "ask": "Tone?", "choices": ["quiet and real", "heated and dramatic", "warm and hopeful",
                                                   "funny / petty", "mix it up"]},
    {"section": "pacing", "ask": "Default pace and length?", "choices": ["brisk, ~30 s", "brisk, ~45 s",
                                                                        "heavy (slow, held), ~45 s", "heavy, ~60 s"]},
    {"section": "look", "ask": "Where do your ads happen and who is in them (settings, wardrobe, cast age)?",
     "choices": None},
    {"section": "music", "ask": "Music bed?", "choices": ["pick a preset (list_music)", "my own track (path)",
                                                         "no music"]},
    {"section": "captions", "ask": "Captions style?", "choices": ["default (2-4 words, lower third)", "bigger, centered",
                                                                 "no captions", "other (type it)"]},
    {"section": "references", "ask": "Links to 1-3 ads you like (any brand, any niche)?", "choices": None},
    {"section": "volume", "ask": "How many ads a week do you want to make?", "choices": ["1", "2-3", "5+"]},
]

ANGLE_ENGINES = {"repair": ["second_chance"], "estrang": ["second_chance"], "reconcil": ["second_chance"],
                 "coming back together": ["second_chance"],
                 "gift": ["sacrifice_unnoticed", "second_chance"], "relationship": ["second_chance", "betrayal"],
                 "self-care": ["sacrifice_unnoticed", "humiliation_flipped"], "calm": ["sacrifice_unnoticed"],
                 "cheating": ["betrayal", "hidden_secret"], "betrayal": ["betrayal"], "grief": ["grief_loss"],
                 "protective parent": ["protective_parent"], "in-law": ["in_law"], "family": ["in_law",
                                                                                              "inheritance_fight"],
                 "money": ["class_clash"], "class": ["class_clash"], "second chance": ["second_chance"],
                 "comeback": ["second_chance", "humiliation_flipped"], "rival": ["rivalry"], "secret": ["hidden_secret"],
                 "accus": ["wrongful_accusation"], "inherit": ["inheritance_fight"],
                 "memorial": ["grief_loss"], "health": ["grief_loss", "second_chance"],
                 "caring for": ["sacrifice_unnoticed", "grief_loss"]}


def template():
    return render({k: body for k, _, body in SECTIONS})


def render(sections):
    out = ["# My style", "", "<!-- Your taste, read by the drama-studio tools. Edit freely; keep the `- Key: value` "
           "lines so the tools can read them. Hints in <angle brackets> count as empty. -->", ""]
    for k, h, _ in SECTIONS:
        out += [f"## {h}", (sections.get(k) or "").strip(), ""]
    for k, v in sections.items():   # unknown sections the member added are kept
        if k not in HEADING and v.strip():
            out += [f"## {k}", v.strip(), ""]
    return "\n".join(out).rstrip() + "\n"


def section_key(name):
    n = re.sub(r"[^a-z0-9]+", " ", str(name).lower()).strip()
    if n.replace(" ", "_") in HEADING:
        return n.replace(" ", "_")
    if n in _BY_NAME:
        return _BY_NAME[n]
    for full, k in _BY_NAME.items():
        if n and (full.startswith(n) or n in full):
            return k
    return None


def parse(text):
    """{section_key: body text} (unknown headings keep their own name)."""
    secs, cur = {}, None
    for line in (text or "").splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            cur = section_key(m.group(1)) or m.group(1).strip()
            secs.setdefault(cur, "")
            continue
        if cur is not None:
            secs[cur] += line + "\n"
    return {k: v.strip() for k, v in secs.items()}


def _clean(v):
    v = re.sub(r"<[^>]*>", "", str(v or "")).strip()
    return "" if v.lower() in ("", "-", "none", "n/a", "empty") else v


def fields(body):
    """`- Key: value` lines of one section -> {key lower: value} (empty values dropped)."""
    out = {}
    for line in (body or "").splitlines():
        m = re.match(r"^\s*[-*]?\s*([A-Za-z][A-Za-z '/()+-]{0,40}?)\s*:\s*(.*)$", line)
        if m and _clean(m.group(2)):
            out[m.group(1).strip().lower()] = _clean(m.group(2))
    return out


def items(body):
    """Bullet items of a section without `Key:` lines, hints removed."""
    out = []
    for line in (body or "").splitlines():
        m = re.match(r"^\s*[-*]\s+(.*)$", line)
        if m and not re.match(r"^[A-Za-z][A-Za-z '/()+-]{0,40}:\s", m.group(1)):
            v = _clean(m.group(1))
            if v:
                out.append(v)
    return out


def _split(v):
    return [x.strip() for x in re.split(r"[|,;\n]", v or "") if _clean(x)]


_TEMPLATE = {k: body for k, _, body in SECTIONS}
NOT_ASKED = ("hooks_worked", "failed", "pronunciation")   # grow from results / optional: never "still to ask"
_KEY_ONLY = re.compile(r"(?m)^\s*[-*]?\s*[A-Za-z][A-Za-z '/()+-]{0,40}:\s*$")
_TARGET_LINE = re.compile(r"(?mi)^\s*[-*]?\s*target length\s*:.*$")


def section_empty(key, body):
    """Empty = nothing written, only <hints>, or still the untouched template text (the one emptiness check used
    everywhere: summary, start_here, the interview, use_pack)."""
    b = (body or "").strip()
    if not b or b == _TEMPLATE.get(key, "\0").strip():
        return True
    rest = re.sub(r"<[^>]*>", "", b)
    rest = _KEY_ONLY.sub("", rest)   # `- Key:` with no answer
    rest = re.sub(r"(?m)^\s*[-*]\s*$", "", rest)
    return not rest.strip()


def unanswered(key, body):
    """Still to ask the member. Pacing: a target length alone (e.g. from a brand pack) leaves the pace unanswered."""
    if section_empty(key, body):
        return True
    if key == "pacing":
        return section_empty(key, _TARGET_LINE.sub("", body or ""))
    return False


def empty_sections(text):
    """Sections the member still has to answer (the interview asks only these)."""
    s = parse(text or "")
    return [k for k in KEYS if k not in NOT_ASKED and unanswered(k, s.get(k, ""))]


def filled(text):
    s = parse(text)
    return {k: not unanswered(k, s.get(k, "")) for k in KEYS}


_EDIT_LINE = re.compile(r"(?m)^\s*<edit:[^>]*>\s*$\n?")


def strip_edit_hints(body):
    """'<edit: ...>' helper lines are for a hand-edited template; a filled section doesn't keep them."""
    return _EDIT_LINE.sub("", body or "").strip()


def still_to_ask_note(key, text):
    if key == "pacing":
        tl = fields(parse(text).get("pacing", "")).get("target length", "")
        return "default pace still to ask" + (f" (target length {tl} is a suggestion: the member may set their own)"
                                               if tl else "")
    return "still to ask"


def questions_to_ask(text, pack_sections=None):
    """The interview, only for what is still empty (all of it when there is no STYLE.md yet). pack_sections: the
    active brand pack's seed ({key: body}); audience / angles still exactly as the pack set them get a 'confirm or
    change' question."""
    if not (text or "").strip():
        return [dict(q) for q in QUESTIONS]
    todo = set(empty_sections(text))
    secs = parse(text)
    tl = fields(secs.get("pacing", "")).get("target length", "")
    out = []
    for q in QUESTIONS:
        if q["section"] not in todo:
            continue
        q = dict(q)
        if q["section"] == "pacing" and tl:
            q.update(ask=f"Default pace? And the target length: {tl} is set now (from your brand pack or earlier): "
                         "keep it or give your own length.",
                     choices=[f"brisk, keep {tl}", f"heavy (slow, held), keep {tl}", "brisk, my own length (type it)",
                              "heavy, my own length (type it)"], target_length_now=tl)
        out.append(q)
    seen = set()
    ps = pack_sections or {}
    for k in ("audience", "angles"):
        pb = strip_edit_hints(ps.get(k, ""))
        if pb and k not in todo and strip_edit_hints(secs.get(k, "")) == pb and k not in seen:
            seen.add(k)
            menu = ps.get("_angle_menu") if k == "angles" else None
            if menu:
                picked = items(pb)
                out.insert(0, {"section": k, "confirm": True, "multi_select": True, "menu": True,
                               "ask": "Which angles do you want to run? Your brand pack's menu (a starting pick is "
                                      "marked; choose any, add your own):",
                               "choices": list(menu) + ["other (type it)"],
                               "preselected": [a for a in menu if a in picked],
                               "not_preselected": [a for a in menu if a not in picked]})
                continue
            out.insert(0, {"section": k, "confirm": True,
                           "ask": f"Your brand pack set {HEADING[k]} to:\n{pb}\nKeep it, or change it?",
                           "choices": ["keep it", "change it (type yours)", "keep some (say which)"]})
    # target length: a brand pack's length is a suggestion, always asked (even when the pace is already answered)
    ptl = fields(ps.get("pacing", "")).get("target length", "")
    if ptl and "pacing" not in todo and tl == ptl:
        out.append({"section": "pacing", "confirm": True, "target_length_now": tl,
                    "ask": f"Target length: your brand pack suggests {tl}. Keep it or give your own length?",
                    "choices": [f"keep {tl}", "shorter (type it)", "longer (type it)"]})
    return out


def defaults(text):
    """What the tools read from STYLE.md."""
    s = parse(text)
    s = {k: ("" if k in HEADING and section_empty(k, v) else v) for k, v in s.items()}   # untouched template = empty
    f = {k: fields(s.get(k, "")) for k in KEYS}
    pace = (f["pacing"].get("default pace") or f["pacing"].get("pace") or "").lower()
    pace = "heavy" if "heavy" in pace else "brisk" if "brisk" in pace else ""
    m = re.search(r"\d+", f["pacing"].get("target length", ""))
    lvl = re.search(r"-?\d+(?:\.\d+)?", f["music"].get("level db", "") or f["music"].get("level", ""))
    eng = f["engines"]
    prefer = [e for e in re.findall(r"[a-z_]+", eng.get("prefer", "").lower()) if e in ENGINES]
    avoid = [e for e in re.findall(r"[a-z_]+", eng.get("avoid", "").lower()) if e in ENGINES]
    angles = items(s.get("angles", ""))
    from_angles = []
    for a in angles:
        for kw, es in ANGLE_ENGINES.items():
            if kw in a.lower():
                from_angles += [e for e in es if e not in from_angles]
    preset = f["music"].get("preset", "").split()[0].lower() if f["music"].get("preset") else ""
    return {"brand": f["brand_product"].get("brand", ""), "product": f["brand_product"].get("product", ""),
            "brand_pack": f["brand_product"].get("brand pack", ""),
            "pronunciation": pronunciation(s.get("pronunciation", "")),
            "audience": f["audience"], "offer": f["offer_claims"].get("offer", ""),
            "allowed_claims": _split(f["offer_claims"].get("allowed claims", "")),
            "never_say": _split(f["offer_claims"].get("never say", "")),
            "angles": angles, "engines_prefer": prefer, "engines_avoid": avoid,
            "engines_from_angles": [e for e in from_angles if e not in avoid],
            "pace": pace, "target_s": int(m.group(0)) if m else None,
            "settings": f["look"].get("settings", ""), "wardrobe": f["look"].get("wardrobe", ""),
            "cast_age": f["look"].get("cast age range", "") or f["look"].get("cast age", ""),
            "music_preset": preset, "music_file": f["music"].get("own file", ""),
            "music_level_db": float(lvl.group(0)) if lvl else None,
            "tone": items(s.get("tone", "")) + [f"{k}: {v}" for k, v in f["tone"].items()],
            "captions": items(s.get("captions", "")) + [f"{k}: {v}" for k, v in f["captions"].items()],
            "hooks_worked": items(s.get("hooks_worked", "")), "failed": items(s.get("failed", ""))}


def pronunciation(body):
    """`- Word: RESPELLING` lines -> {Word: RESPELLING} (case kept, for build_video_prompt)."""
    out = {}
    for line in (body or "").splitlines():
        m = re.match(r"^\s*[-*]?\s*([^:<>]{1,40}?)\s*:\s*(.+)$", line)
        if m and _clean(m.group(2)) and _clean(m.group(1)):
            out[m.group(1).strip()] = _clean(m.group(2))
    return out


def preferred_engines(d):
    """The member's engines: explicit Prefer list, else engines mapped from their angles."""
    return [e for e in (d["engines_prefer"] or d["engines_from_angles"]) if e not in d["engines_avoid"]]


def summary(text):
    d = defaults(text)
    fl = filled(text)
    keep = {k: v for k, v in d.items() if v not in ("", [], {}, None)}
    keep["preferred_engines"] = preferred_engines(d)
    keep["filled"] = [k for k, v in fl.items() if v]
    keep["empty"] = [k for k, v in fl.items() if not v and k not in NOT_ASKED]
    return keep


def update(text, changes):
    """changes: {section (key or heading): text | {Key: value}}. Text replaces the section; a dict sets/edits
    `- Key: value` lines inside it (others kept)."""
    s = parse(text or template())
    bad = []
    for name, val in (changes or {}).items():
        k = section_key(name)
        if not k:
            bad.append(name)
            continue
        if isinstance(val, dict):
            body = s.get(k, "")
            for fk, fv in val.items():
                fv = ", ".join(map(str, fv)) if isinstance(fv, (list, tuple)) else str(fv)
                rx = re.compile(rf"(?mi)^(\s*[-*]?\s*){re.escape(str(fk))}\s*:.*$")
                if rx.search(body):
                    body = rx.sub(lambda m: f"{m.group(1)}{fk}: {fv}", body, count=1)
                else:
                    body = (body.rstrip() + "\n" if body.strip() else "") + f"- {fk}: {fv}"
            s[k] = body
        elif isinstance(val, (list, tuple)):
            s[k] = "\n".join(f"- {x}" for x in val)
        else:
            s[k] = str(val)
    if bad:
        raise ValueError(f"unknown STYLE section(s) {bad}: use one of {', '.join(KEYS)}")
    return render(s)


FAIL_WORDS = re.compile(r"\b(flop\w*|fail\w*|bad|poor|low|dead|killed|no sales|didn'?t|did not|lost money|worse|"
                        r"meh|weak|bombed|unprofitable)\b", re.I)


def log_result(text, ad="", hook="", result="", worked=None):
    if not (hook or result or ad):
        raise ValueError("pass at least hook and result (what happened)")
    if worked is None:
        worked = not FAIL_WORDS.search(result or "")
    k = "hooks_worked" if worked else "failed"
    s = parse(text or template())
    day = datetime.date.today().isoformat()
    line = f"- {day}" + (f" [{ad}]" if ad else "") + (f" \"{hook}\"" if hook else "") + (f": {result}" if result else "")
    s[k] = (s.get(k, "").rstrip() + "\n" + line).strip()
    return render(s), k, line


# ---------------------------------------------------------------- script vs STYLE

CLAIM = re.compile(r"\b(clinically|proven|guarantee\w*|cures?|heals?|treats?|reduc\w+|improv\w+|boosts?|fix(?:es|ed)?|"
                   r"doctors?|dermatologists?|fda|studies|study|science|scientific\w*|certified|organic|natural|"
                   r"hypoallergenic|waterproof|tarnish\w*|lasts? (?:forever|for years)|never (?:fades?|breaks?)|"
                   r"#1|number one|best[- ]selling|bestseller|sold out|\d+ ?%|\d+(?:,\d{3})+ (?:customers|reviews|"
                   r"sold)|anxiety|sleep better|lose weight|weight loss|pain relief|results? in)\b", re.I)
_STOP = {"the", "a", "an", "and", "or", "it", "is", "to", "of", "in", "for", "my", "your", "with", "on", "that", "this",
         "i", "you", "we", "be", "was", "are", "so", "just", "all", "its", "it's"}


def _words(s):
    return {w for w in re.findall(r"[a-z0-9%#']+", s.lower()) if w not in _STOP and len(w) > 2 or w.isdigit()}


def _covered(line, allowed):
    lw = _words(line)
    hits = CLAIM.findall(line)
    for a in allowed:
        aw = _words(a)
        if not aw:
            continue
        if len(aw & lw) / len(aw) >= 0.5 or any(h.lower() in a.lower() for h in hits):
            return True
    return False


def check_script(script_text, style_text, facts_text=""):
    """Warnings where the script conflicts with STYLE.md: claims outside the allowed list (FACTS Proof / What it is
    count as allowed too), Never-say words, an audience mismatch with the script header, off-tone notes."""
    from .scriptfmt import parse_facts, parse_script
    d = defaults(style_text)
    meta, beats = parse_script(script_text)
    facts = parse_facts(facts_text or "")
    allowed = list(d["allowed_claims"]) + [x for x in (facts.get("proof", ""), facts.get("what it is", ""),
                                                       facts.get("options", "")) if x and x.lower() != "none"]
    never = d["never_say"] + [x for x in re.split(r"[|,;]", facts.get("never say", "")) if x.strip()]
    warns, seen = [], set()
    for b in beats:
        for it in b["items"]:
            if it["kind"] not in ("say", "vo", "card"):
                continue
            t = it["text"]
            if CLAIM.search(t) and t not in seen:
                seen.add(t)
                if not _covered(t, allowed):
                    warns.append(f"STYLE: claim not in your allowed claims ({'; '.join(d['allowed_claims']) or 'none listed'}"
                                 f"): \"{it['raw']}\" - cut it or add it to STYLE.md Offer and allowed claims if true")
            for n in never:
                n = n.strip()
                if n and re.search(rf"\b{re.escape(n)}\b", t, re.I):
                    warns.append(f"STYLE: never-say \"{n}\" in \"{it['raw']}\"")
    aud = d["audience"]
    head = " ".join(str(meta.get(k, "")) for k in ("audience", "buyer", "for")).lower()
    if head.strip() and aud:
        sg = (aud.get("gender") or "").lower()
        for g, other in (("women", "men"), ("men", "women")):
            if re.search(rf"\b{g}\b", sg) and not re.search(r"\bany", sg) and re.search(rf"\b{other}\b", head) \
                    and not re.search(rf"\b{g}\b", head):
                warns.append(f"STYLE: script audience '{head.strip()}' doesn't match your audience ({aud.get('gender')})")
        ar = re.findall(r"\d+", aud.get("age", ""))
        hr = re.findall(r"\b(\d{2})\b", head)
        if len(ar) >= 2 and hr and not any(int(ar[0]) - 5 <= int(x) <= int(ar[1]) + 5 for x in hr):
            warns.append(f"STYLE: script audience age {'/'.join(hr)} is outside your audience ({aud.get('age')})")
    return warns
