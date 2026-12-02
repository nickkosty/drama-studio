"""Research workspace digest + the ideas loop (evidence -> idea cards -> member review -> script).

research/
  ads/<source>/<slug>/ads.json + board.md     scrape_ads
  breakdowns/ad-<id>/ (and <slug>/)            fetch_top / breakdown_ad
  stories/stories.json                         find_stories
  product.json                                 research_product
  results/results.json                         import_results
  competitors.json                             competitors
  DIGEST.md + digest.json                      research_digest (every item carries a citation)
  IDEAS.md + ideas.json                        save_ideas / review_ideas
"""
import collections, datetime, json, pathlib, re

from . import adlib, originality as orig_mod
from .stories import ENGINES

MAX_PER_ENGINE = 2
MIN_OUTSIDE = 2
DECISIONS = ("approve", "tweak", "reject")
CARD_FIELDS = {
    "title": "short working title (your own words)",
    "engine": "one engine id from drama://story-engines",
    "logline": "one or two sentences: who wants what, what's in the way, how it turns",
    "hooks": "exactly 3 hook options (first line or first image, each under ~15 words)",
    "why": "list of {point, cite}: why it should work; cite = evidence ids from the digest (A1, S2, Q3, R1...), "
           "at least one per card",
    "product_role": "the job the product does in the story (evidence, gift that turns the room, the answer...)",
    "cast": "who is in it (roles, ages; your own people)",
    "setting": "where it happens (your own places)",
    "length_s": "estimated length in seconds",
    "risk": "risks / notes (claims to check, hard shots, what could make it fall flat)",
}


# ---------------------------------------------------------------- loaders

def _load(p):
    try:
        return json.loads(pathlib.Path(p).read_text())
    except (OSError, ValueError):
        return None


def breakdowns(research_dir):
    """Every breakdown.json under research/ (breakdowns/<slug>/ and the older research/<slug>/)."""
    root = pathlib.Path(research_dir)
    out = []
    for f in sorted(list(root.glob("breakdowns/*/breakdown.json")) + list(root.glob("*/breakdown.json"))):
        d = _load(f)
        if d:
            out.append((f, d))
    return out


def _bd_text(d):
    tr = d.get("transcript") or {}
    if tr.get("lines"):
        return " ".join(x.get("text", "") for x in tr["lines"])
    p = tr.get("path")
    if p and str(p).endswith("words.json"):
        w = _load(p) or {}
        return " ".join(x.get("w", "") for x in w.get("words", []))
    return ""


def _bd_md_fields(f):
    md = pathlib.Path(f).with_name("BREAKDOWN.md")
    out = {}
    if md.is_file():
        for line in md.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = re.match(r"^- (Hook|Setup|The turn|Product entry|Payoff|Close / CTA|People|Places|Evidence object|"
                         r"Engine)[^:]*:\s*(.+)$", line)
            if m and "<" not in m.group(2):
                out[m.group(1).lower()] = m.group(2).strip()
    return out


def bd_summary(f, d):
    tr = d.get("transcript") or {}
    lines = tr.get("lines") or []
    hook = " ".join(x["text"] for x in lines if x.get("s", 99) < 3.5) or (lines[0]["text"] if lines else "")
    p = d.get("pacing") or {}
    filled = _bd_md_fields(f)
    return {"path": str(f), "source": d.get("source"), "engine": d.get("engine") or filled.get("engine") or
            (d.get("engine_hints") or [None])[0], "hook_line": hook[:200], "beats_filled": filled,
            "beats": {k: v for k, v in (d.get("beats") or {}).items() if v},
            "pacing": {k: p.get(k) for k in ("total_s", "shots", "shots_per_min", "avg_shot_s", "first_cut_s",
                                             "words_per_min") if p.get(k) is not None}}


def reference_texts(research_dir, min_words=12):
    """Texts no idea or script may reuse: breakdown transcripts + saved competitor ad copy."""
    refs = []
    for f, d in breakdowns(research_dir):
        t = _bd_text(d)
        if len(t.split()) >= min_words:
            refs.append((f"breakdown {f.parent.name}", t))
    for f, doc in adlib.load_all(research_dir):
        for a in doc.get("ads", [])[:40]:
            t = " ".join(x for x in (a.get("title"), a.get("body")) if x)
            if len(t.split()) >= min_words:
                refs.append((f"ad {a['id']}", t))
    return refs


def _facts_quotes(facts_text):
    out = []
    for line in (facts_text or "").splitlines():
        m = re.match(r"^\s*-\s*Buyer'?s own words\s*:\s*(.+)$", line, re.I)
        if m and "<" not in m.group(1):
            out += [q.strip(" \"'“”") for q in re.split(r"\"\s*[,;|]\s*\"|\s\|\s|;\s", m.group(1)) if q.strip(" \"'“”")]
    return out


def _style_lines(style_text, heading):
    m = re.search(rf"(?ms)^##\s*{re.escape(heading)}\s*$(.*?)(?=^##\s|\Z)", style_text or "")
    return [x.strip()[2:].strip() for x in (m.group(1) if m else "").splitlines()
            if x.strip().startswith("- ") and "<" not in x]


# ---------------------------------------------------------------- digest

def build_digest(research_dir, style_text="", facts_text="", facts_path="", style_path="", top_ads=8, top_stories=8,
                 top_quotes=10):
    root = pathlib.Path(research_dir)
    ev, gaps = [], []
    bds = breakdowns(root)
    by_ad = {f.parent.name: (f, d) for f, d in bds}
    used_bd = set()
    # ads
    ads = []
    for f, doc in adlib.load_all(root):
        for a in doc.get("ads", []):
            ads.append((a, f))
    ads.sort(key=lambda x: -(x[0].get("score") or 0))
    seen = set()
    for a, f in ads:
        if a["id"] in seen or len([e for e in ev if e["kind"] == "ad"]) >= top_ads:
            continue
        seen.add(a["id"])
        e = {"eid": f"A{len([x for x in ev if x['kind'] == 'ad']) + 1}", "kind": "ad", "id": a["id"],
             "summary": f"{a.get('page') or 'advertiser ?'}: {a.get('days_live')} days live, {a.get('copies', 1)} "
                        f"copies, score {a.get('score')}" + (" (new and scaling)" if "new_and_scaling" in
                                                             (a.get("flags") or []) else ""),
             "score": a.get("score"), "why": a.get("why"), "flags": a.get("flags") or [],
             "text": (a.get("body") or "")[:240], "cite": {"path": str(f), "url": a.get("ad_library_url")}}
        key = adlib.slug(f"ad-{a['id']}")
        if key in by_ad:
            bf, bd = by_ad[key]
            e["breakdown"] = bd_summary(bf, bd)
            e["cite"]["breakdown"] = str(bf)
            used_bd.add(str(bf))
        ev.append(e)
    if not ads:
        gaps.append("no competitor ads saved yet: scrape_ads (source=meta with a key, or the free URLs + "
                    "source=manual)")
    # standalone breakdowns (breakdown_ad on any reference)
    for f, d in bds:
        if str(f) in used_bd:
            continue
        s = bd_summary(f, d)
        ev.append({"eid": f"B{len([x for x in ev if x['kind'] == 'breakdown']) + 1}", "kind": "breakdown",
                   "id": f.parent.name, "summary": f"reference {f.parent.name}: engine {s['engine'] or '?'}, "
                   f"{s['pacing'].get('total_s', '?')} s, {s['pacing'].get('shots_per_min', '?')} shots/min",
                   "breakdown": s, "cite": {"path": str(f), "url": d.get("source")}})
    if not bds:
        gaps.append("no breakdowns yet: scrape_ads fetch_top=3 (local) or breakdown_ad on 3-5 reference ads")
    # stories
    sj = root / "stories" / "stories.json"
    st = (_load(sj) or {}).get("stories", [])
    st = sorted(st, key=lambda s: -(s.get("drama_score") or 0))[:top_stories]
    for i, s in enumerate(st, 1):
        ev.append({"eid": f"S{i}", "kind": "story", "id": s.get("url"), "summary": s.get("title", "")[:160],
                   "engines": s.get("engines", []), "drama_score": s.get("drama_score"),
                   "text": (s.get("excerpt") or "")[:240], "cite": {"path": str(sj), "url": s.get("url")}})
    if not st:
        gaps.append("no stories saved yet: find_stories (pass project_dir so they are saved)")
    # buyer words
    pj = root / "product.json"
    pr = _load(pj) or {}
    qn = 0

    def addq(kind, text, path, field):
        nonlocal qn
        if qn >= top_quotes * 2 or not text:
            return
        qn += 1
        ev.append({"eid": f"Q{qn}", "kind": kind, "id": f"Q{qn}", "summary": text[:200], "text": text[:240],
                   "cite": {"path": path, "field": field}})
    for q in pr.get("buyer_phrases", [])[:top_quotes]:
        addq("buyer_quote", q, str(pj), "buyer_phrases")
    for o in pr.get("objections", [])[:4]:
        for q in o.get("quotes", [])[:2]:
            addq("objection", f"[{o.get('objection')}] {q}", str(pj), "objections")
    for q in pr.get("pain_points", [])[:4]:
        addq("pain_point", q, str(pj), "pain_points")
    for q in _facts_quotes(facts_text):
        addq("buyer_quote", q, facts_path or "FACTS.md", "Buyer's own words")
    if not qn:
        gaps.append("no buyer words yet: research_product with pasted reviews (project_dir saves product.json)")
    # results
    rj = root / "results" / "results.json"
    rs = ((_load(rj) or {}).get("latest") or {})
    ra = rs.get("ads", [])
    rn = 0
    picks = ra[:5] + [a for a in ra[5:] if a.get("verdict") == "failed"][-3:]
    for a in picks:
        rn += 1
        ev.append({"eid": f"R{rn}", "kind": "result", "id": a.get("ad"), "verdict": a.get("verdict"),
                   "summary": f"{a.get('ad')}: {a.get('verdict')} ({a.get('verdict_why')})",
                   "linked": a.get("linked"), "cite": {"path": str(rj), "row": a.get("ad")}})
    for heading, verdict in (("Hooks that worked FOR ME", "worked"), ("What failed FOR ME", "failed")):
        for line in _style_lines(style_text, heading)[-5:]:
            rn += 1
            ev.append({"eid": f"R{rn}", "kind": "result", "id": f"style:{rn}", "verdict": verdict, "summary": line,
                       "cite": {"path": style_path or "STYLE.md", "section": heading}})
    if not rn:
        gaps.append("no results yet: import_results with a pasted table from your ads/creator dashboard")
    counts = collections.Counter(e["kind"] for e in ev)
    eng = collections.Counter()
    for e in ev:
        if e.get("breakdown") and e["breakdown"].get("engine"):
            eng[e["breakdown"]["engine"]] += 1
    return {"built": datetime.datetime.now().isoformat(timespec="seconds"), "research_dir": str(root),
            "counts": dict(counts), "evidence": ev, "gaps": gaps,
            "competitor_engines": dict(eng), "rule": "every idea cites evidence ids from here (A=ad, B=breakdown, "
            "S=story, Q=buyer words, R=result)"}


def digest_md(dg):
    L = ["# Research digest", "", f"Built {dg['built']}. Every item has a citation (file path / URL). Idea cards cite "
         "these ids.", ""]
    titles = {"ad": "Top competitor ads (proof = days live + copies)", "breakdown": "Reference breakdowns",
              "story": "Top real stories (inspiration only)", "buyer_quote": "Buyer words",
              "objection": "Objections", "pain_point": "Pain points", "result": "Your results"}
    for kind, t in titles.items():
        items = [e for e in dg["evidence"] if e["kind"] == kind]
        if not items:
            continue
        L += [f"## {t}", ""]
        for e in items:
            c = e["cite"]
            src = " | ".join(f"{k}: {v}" for k, v in c.items() if v)
            L.append(f"- **{e['eid']}** {e['summary']}")
            b = e.get("breakdown")
            if b:
                bits = [f"engine {b['engine']}" if b.get("engine") else "", f"hook: \"{b['hook_line']}\"" if
                        b.get("hook_line") else "", ", ".join(f"{k} {v}" for k, v in b.get("pacing", {}).items())]
                L.append("  - breakdown: " + "; ".join(x for x in bits if x))
                for k, v in (b.get("beats_filled") or {}).items():
                    L.append(f"  - {k}: {v}")
            if e.get("text") and kind in ("ad", "story"):
                L.append(f"  - text: {e['text'][:200]}")
            L.append(f"  - source: {src}")
        L.append("")
    if dg["gaps"]:
        L += ["## Gaps (fill these for better ideas)", ""] + [f"- {g}" for g in dg["gaps"]] + [""]
    return "\n".join(L)


def save_digest(research_dir, dg):
    root = pathlib.Path(research_dir)
    root.mkdir(parents=True, exist_ok=True)
    (root / "digest.json").write_text(json.dumps(dg, indent=1))
    (root / "DIGEST.md").write_text(digest_md(dg), encoding="utf-8")
    return {"digest_md": str(root / "DIGEST.md"), "digest_json": str(root / "digest.json")}


# ---------------------------------------------------------------- ideas

def rules(n, usual):
    return [f"Write exactly {n} idea cards in the schema (every field).",
            f"Distinct engines: at most {MAX_PER_ENGINE} cards per engine; spread across as many engines as fit.",
            f"At least {MIN_OUTSIDE} cards on engines OUTSIDE the member's usual ones"
            + (f" ({', '.join(usual)})" if usual else " (no usual engines recorded: any engine counts)") + ".",
            "Every card cites at least one evidence id from the digest in `why` (ad / breakdown / story / buyer "
            "words / result). No evidence, no card.",
            "Never reuse a reference ad's or a post's story, people, setting, evidence object or lines: take "
            "structure, pacing and proof patterns only. save_ideas runs originality_check against every reference "
            "transcript and ad copy in research/.",
            "Claims only from FACTS / the brand pack. Characters talk like the buyer quotes, not like an ad.",
            "Hooks: 3 different kinds per card (a line, an image, a question/accusation...)."]


def schema():
    return {"type": "object", "required": list(CARD_FIELDS), "fields": CARD_FIELDS,
            "example": {"title": "<your title>", "engine": "second_chance", "logline": "<who wants what, the turn>",
                        "hooks": ["<hook 1>", "<hook 2>", "<hook 3>"],
                        "why": [{"point": "<what the evidence shows>", "cite": ["A1", "Q2"]}],
                        "product_role": "<the job the product does>", "cast": "<roles, ages>",
                        "setting": "<places>", "length_s": 60, "risk": "<what could go wrong>"}}


def _cites(card):
    out = []
    for w in card.get("why") or []:
        c = w.get("cite") if isinstance(w, dict) else None
        if isinstance(c, str):
            c = [x.strip() for x in re.split(r"[,\s]+", c) if x.strip()]
        out += list(c or [])
    return out


def _card_text(c):
    return "\n".join(str(x) for x in [c.get("title"), c.get("logline"), *(c.get("hooks") or []), c.get("setting"),
                                      c.get("cast")] if x)


def validate(cards, digest, refs=(), usual=(), n=None):
    """Returns {ok, errors: [{card, problems}], warnings}. Nothing is saved unless ok."""
    errors, warns = [], []
    if not isinstance(cards, list) or not cards:
        return {"ok": False, "errors": [{"card": None, "problems": ["cards must be a non-empty list"]}], "warnings": []}
    if n and len(cards) != n:
        warns.append(f"asked for {n} cards, got {len(cards)}")
    ev = digest.get("evidence", []) if digest else []
    known = {e["eid"] for e in ev}
    raw = {str(e.get("id")): e["eid"] for e in ev if e.get("id")}
    raw.update({str(e["cite"].get("url")): e["eid"] for e in ev if e.get("cite", {}).get("url")})
    per_engine = collections.Counter()
    for i, c in enumerate(cards, 1):
        p = []
        if not isinstance(c, dict):
            errors.append({"card": i, "problems": ["card must be an object"]})
            continue
        miss = [k for k in CARD_FIELDS if c.get(k) in (None, "", [])]
        if miss:
            p.append(f"missing fields: {', '.join(miss)}")
        if c.get("engine") and c["engine"] not in ENGINES:
            p.append(f"unknown engine '{c['engine']}' (pick from {', '.join(ENGINES)})")
        hooks = c.get("hooks")
        if not isinstance(hooks, list) or len([h for h in hooks if str(h).strip()]) != 3:
            p.append("hooks must be exactly 3 options")
        try:
            float(c.get("length_s"))
        except (TypeError, ValueError):
            p.append("length_s must be a number of seconds")
        cs = _cites(c)
        if not cs:
            p.append("missing citation: `why` needs at least one {point, cite} with evidence ids from the digest")
        bad = [x for x in cs if x not in known and x not in raw]
        if bad:
            p.append(f"citation not in the digest: {', '.join(map(str, bad[:5]))} (use ids like "
                     f"{', '.join(sorted(known)[:6]) or 'A1/S1/Q1 - run research_digest first'})")
        if c.get("engine"):
            per_engine[c["engine"]] += 1
        txt = _card_text(c)
        for label, ref in refs:
            try:
                r = orig_mod.check(txt, ref, label)
            except ValueError:
                continue
            if r["verdict"] == "too_close":
                p.append(f"originality: too close to {label} ({'; '.join(r['reasons'])}); rewrite in your own words: "
                         f"\"{r['longest_shared_phrase'][:80]}\"")
                break
        if p:
            errors.append({"card": i, "title": c.get("title"), "problems": p})
    over = {e: k for e, k in per_engine.items() if k > MAX_PER_ENGINE}
    if over:
        errors.append({"card": None, "problems": [f"engine diversity: {e} used {k} times (max {MAX_PER_ENGINE})"
                                                  for e, k in over.items()]})
    outside = [c for c in cards if isinstance(c, dict) and c.get("engine") and c["engine"] not in set(usual)]
    need = min(MIN_OUTSIDE, len(cards))
    if len(outside) < need:
        errors.append({"card": None, "problems": [f"only {len(outside)} card(s) outside your usual engines "
                                                  f"({', '.join(usual)}): need at least {need}"]})
    return {"ok": not errors, "errors": errors, "warnings": warns}


def load_ideas(research_dir):
    return _load(pathlib.Path(research_dir) / "ideas.json") or {"ideas": []}


def save_ideas(research_dir, cards, batch_note=""):
    root = pathlib.Path(research_dir)
    root.mkdir(parents=True, exist_ok=True)
    doc = load_ideas(root)
    nxt = max([int(re.sub(r"\D", "", x["id"]) or 0) for x in doc["ideas"]] + [0]) + 1
    batch = datetime.datetime.now().isoformat(timespec="seconds")
    new = []
    for i, c in enumerate(cards):
        card = {"id": f"I{nxt + i}", **{k: c.get(k) for k in CARD_FIELDS}, "status": "new", "decision": None,
                "note": "", "batch": batch}
        card["cites"] = _cites(c)
        new.append(card)
    doc["ideas"] += new
    _write(root, doc)
    return new


def _write(root, doc):
    (root / "ideas.json").write_text(json.dumps(doc, indent=1))
    (root / "IDEAS.md").write_text(ideas_md(doc), encoding="utf-8")


def card_md(c, short=False):
    eng = ENGINES.get(c.get("engine"), {}).get("name", c.get("engine"))
    L = [f"### {c['id']}. {c.get('title')}  ({eng}, ~{c.get('length_s')} s)" +
         (f"  [{c['status'].upper()}]" if c.get("status") and c["status"] != "new" else ""),
         f"{c.get('logline')}"]
    L += [f"- Hook {i}: {h}" for i, h in enumerate(c.get("hooks") or [], 1)]
    if not short:
        for w in c.get("why") or []:
            if isinstance(w, dict):
                cite = w.get("cite")
                L.append(f"- Why: {w.get('point')} [{', '.join(cite) if isinstance(cite, list) else cite}]")
        L += [f"- Product role: {c.get('product_role')}", f"- Cast: {c.get('cast')}", f"- Setting: {c.get('setting')}",
              f"- Risk / notes: {c.get('risk')}"]
    else:
        L.append(f"- Evidence: {', '.join(c.get('cites') or [])}")
    if c.get("decision"):
        L.append(f"- Decision: **{c['decision']}**" + (f": {c['note']}" if c.get("note") else "")
                 + (f" ({c.get('decided')})" if c.get("decided") else ""))
    return "\n".join(L)


def ideas_md(doc):
    ideas = doc.get("ideas", [])
    L = ["# Ideas", "", "Idea cards built from research/DIGEST.md (ids in [brackets] = evidence). Decisions from "
         "review_ideas. Approved ideas feed the script stage.", ""]
    appr = [c for c in ideas if c.get("status") == "approved"]
    if appr:
        L += ["## Approved", ""] + [f"- {c['id']}. {c.get('title')} ({c.get('engine')})" + (
            f": {c['note']}" if c.get("note") else "") for c in appr] + [""]
    L += ["## Cards", ""]
    for c in ideas:
        L += [card_md(c), ""]
    return "\n".join(L)


def decide(research_dir, decisions):
    root = pathlib.Path(research_dir)
    doc = load_ideas(root)
    by = {c["id"]: c for c in doc["ideas"]}
    done, bad = [], []
    day = datetime.date.today().isoformat()
    for d in decisions or []:
        iid = str(d.get("id") or "").strip().upper()
        dec = str(d.get("decision") or "").strip().lower()
        dec = {"approved": "approve", "yes": "approve", "rejected": "reject", "no": "reject", "edit": "tweak"}.get(dec,
                                                                                                               dec)
        if iid not in by:
            bad.append(f"no idea {iid}")
            continue
        if dec not in DECISIONS:
            bad.append(f"{iid}: decision must be approve | tweak | reject")
            continue
        c = by[iid]
        c["decision"], c["note"], c["decided"] = dec, str(d.get("note") or ""), day
        c["status"] = {"approve": "approved", "tweak": "tweak", "reject": "rejected"}[dec]
        done.append({"id": iid, "decision": dec, "note": c["note"]})
    if done:
        _write(root, doc)
    return {"recorded": done, "problems": bad, "approved": [c for c in doc["ideas"] if c.get("status") == "approved"],
            "to_tweak": [c for c in doc["ideas"] if c.get("status") == "tweak"]}


def approved(research_dir):
    return [c for c in load_ideas(research_dir)["ideas"] if c.get("status") == "approved"]
