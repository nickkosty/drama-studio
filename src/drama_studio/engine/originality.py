"""Originality check: is the member's script its own story, or too close to a reference ad's transcript?

check(script, reference)  word 5-gram overlap % (share of the script's 5-grams found in the reference), the longest
                          shared word run, shared character names, shared distinctive words, and the script lines to
                          rewrite. Verdict: too_close when overlap > 8% or any shared run of 10+ words.
Inputs are plain text; engine-format scripts (`BEAT n:`, `NAME: line`) and words.json transcripts both work.
"""
import json, re
from difflib import SequenceMatcher

N = 5
MAX_OVERLAP_PCT = 8.0
MAX_RUN = 10
COMMON = set("""a an the and or but if of to in on at for with from by as is are was were be been being it its this that
these those i me my we our you your he him his she her they them their what which who whom so than too very can will
just do does did have has had not no yes all any some more most such only own same then there here when where why how
also into about over after before again out up down off once each few both other am get got would could should really
one two im ive dont didnt thats youre theyre cant wont isnt know like want need think look looks said says tell told
come came going gonna okay yeah right well now never always every time thing things little good great love back way
make made give gave take took see saw let mean just still even much many something nothing everything anything
someone everyone people today tonight year years day days mom dad""".split())
TITLECASE_SKIP = {"I", "The", "A", "An", "And", "But", "So", "Oh", "No", "Yes", "Okay", "Mom", "Dad", "What", "Why",
                  "How", "You", "We", "He", "She", "They", "It", "This", "That", "My", "Your", "Is", "Are", "Do",
                  "Don't", "Did", "Not", "Just", "Then", "When", "If", "Hey", "Well", "BEAT", "VO", "On"}


def load_text(raw):
    """Plain text, or a words.json ({"words": [{"w"...}]}) / speech json, or a list of word dicts."""
    if isinstance(raw, (list, dict)):
        d = raw
    else:
        s = (raw or "").strip()
        if not s.startswith(("{", "[")):
            return s
        try:
            d = json.loads(s)
        except ValueError:
            return s
    ws = d.get("words", []) if isinstance(d, dict) else d
    if isinstance(ws, list) and ws and isinstance(ws[0], dict):
        return " ".join(str(w.get("w", "")) for w in ws)
    if isinstance(d, dict) and isinstance(d.get("text"), str):
        return d["text"]
    return json.dumps(d)


def script_lines(text):
    """Lines of real content: BEAT headers and markdown junk dropped, `NAME:` labels kept apart."""
    out = []
    for raw in (text or "").splitlines():
        line = raw.strip().strip("*").strip()
        if not line or line.startswith(("#", "<!--", "---", ">")) or re.match(r"^BEAT\s*[\w.-]+", line, re.I):
            continue
        m = re.match(r"^([A-Z][\w .'-]{0,30}?)(?:\s*\(.*?\))?:\s*(.+)$", line)
        out.append({"raw": line, "speaker": m.group(1).strip() if m else None, "text": m.group(2) if m else line})
    return out


def tokens(text):
    return re.findall(r"[a-z0-9']+", (text or "").lower().replace("’", "'"))


def grams(tok, n=N):
    return {tuple(tok[i:i + n]) for i in range(len(tok) - n + 1)}


def longest_run(a, b):
    if not a or not b:
        return []
    m = SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b))
    return a[m.a:m.a + m.size]


def names(text, speakers=()):
    """Speaker labels + capitalized words that never appear in lower case in the text (likely names)."""
    found = set(s.strip().title() for s in speakers if s and s.strip().upper() not in ("VO", "NARRATOR", "ON SCREEN"))
    lower = set(re.findall(r"\b[a-z][a-z']+\b", text or ""))
    for w in set(re.findall(r"\b[A-Z][a-z]{2,}\b", text or "")):
        if w not in TITLECASE_SKIP and w.lower() not in lower and w.lower() not in COMMON:
            found.add(w)
    return found


def distinctive(tok):
    return {w for w in tok if len(w) >= 4 and w not in COMMON and not w.isdigit()}


def check(script_text, reference_text, label="reference", ignore=()):
    """ignore: words to leave out of the name/word overlap (brand, product words from FACTS)."""
    ref = load_text(reference_text)
    lines = script_lines(script_text)
    body = "\n".join(x["text"] for x in lines)
    st, rt = tokens(body), tokens(ref)
    if len(st) < N:
        raise ValueError("script_text is too short to compare (needs at least 5 words)")
    if len(rt) < N:
        raise ValueError(f"{label} is too short to compare (needs at least 5 words)")
    sg, rg = grams(st), grams(rt)
    shared = sg & rg
    pct = round(100.0 * len(shared) / max(len(sg), 1), 1)
    run = longest_run(st, rt)
    ig = {w.lower() for x in ignore for w in tokens(x)}
    sn = names(body, [x["speaker"] for x in lines if x["speaker"]])
    rn = names(ref)
    shared_names = sorted(n for n in sn & rn if n.lower() not in ig)
    shared_words = sorted((distinctive(st) & distinctive(rt)) - ig - {n.lower() for n in shared_names})
    rewrite = []
    for x in lines:
        lt = tokens(x["text"])
        hits = grams(lt) & rg
        lr = longest_run(lt, rt)
        if hits or len(lr) >= 6:
            rewrite.append({"line": x["raw"], "shared_5grams": len(hits), "longest_shared": " ".join(lr)})
    too_close = pct > MAX_OVERLAP_PCT or len(run) >= MAX_RUN
    reasons = []
    if pct > MAX_OVERLAP_PCT:
        reasons.append(f"{pct}% of your 5-word sequences appear in the {label} (limit {MAX_OVERLAP_PCT}%)")
    if len(run) >= MAX_RUN:
        reasons.append(f"a {len(run)}-word run is copied (limit {MAX_RUN - 1})")
    warns = []
    if shared_names:
        warns.append(f"same character names as the {label}: {', '.join(shared_names)}: rename them")
    if len(shared_words) >= 12:
        warns.append(f"{len(shared_words)} distinctive words shared: check the setting/evidence object is your own")
    return {"label": label, "verdict": "too_close" if too_close else "original", "overlap_pct": pct,
            "shared_5grams": len(shared), "script_5grams": len(sg), "longest_shared_words": len(run),
            "longest_shared_phrase": " ".join(run), "shared_names": shared_names,
            "shared_distinctive_words": shared_words[:30], "lines_to_rewrite": rewrite[:25], "reasons": reasons,
            "warnings": warns,
            "next": ("rewrite every line in lines_to_rewrite in your own words (new situation, new evidence object, "
                     "new names), then run originality_check again" if too_close else
                     ("rename the shared characters, then script_check" if shared_names else
                      "original: keep going (script_check)"))}


def check_many(script_text, refs, ignore=()):
    """refs: [(label, text)]. Worst verdict wins."""
    res = [check(script_text, t, label, ignore) for label, t in refs]
    worst = max(res, key=lambda r: (r["verdict"] == "too_close", r["overlap_pct"], r["longest_shared_words"]))
    return {"verdict": "too_close" if any(r["verdict"] == "too_close" for r in res) else "original",
            "thresholds": {"max_overlap_pct": MAX_OVERLAP_PCT, "max_shared_run_words": MAX_RUN - 1},
            "worst": worst["label"], "results": res, "next": worst["next"]}
