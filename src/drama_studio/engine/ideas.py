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

from . import adlib, categories as cat_mod, originality as orig_mod, product as product_mod
from .stories import ENGINES, story_text

DECISIONS = ("approve", "tweak", "reject")
BRIEF = ("Good idea = a stranger gets the hook in 2 seconds (someone shouting, accusing, throwing or storming in, with "
         "the reason in the line); the product causes the turn; a viewer wants it for herself or for someone she "
         "looks after (a partner, a parent, a kid, a pet). Learn structure from the competitor drama ads; never copy "
         "their story.")
REQUIRED = ("title", "logline", "hooks")
CARD_FIELDS = {
    "title": "short working title",
    "logline": "one or two sentences: who wants what, how it turns",
    "hooks": "hook options: strings or {line, action}",
    "engine": "optional: an engine id from drama://story-engines",
    "why": "optional: list of {point, cite} with evidence ids from the digest",
    "product_role": "optional", "cast": "optional", "setting": "optional", "length_s": "optional",
    "risk": "optional", "buyer": "optional", "purchase_trigger": "optional", "who_it_is_for": "optional",
    "product_is_plot": "optional",
}
RESERVED = ("id", "status", "decision", "note", "batch", "cites", "decided")
PLACEHOLDER = re.compile(r"none in the pack|<[^>]*>|never invent|fill in|collect real ones", re.I)
# product forms / materials per category live in categories.py; these two stay for older imports (jewelry lists)
PRODUCT_TYPES = cat_mod.CATEGORIES["jewelry"]["forms"]
MATERIALS = cat_mod.CATEGORIES["jewelry"]["materials"]
# claims that need FACTS behind them, for any product (warned when a card makes one FACTS doesn't)
CLAIMS = re.compile(r"\b(?:vet[- ](?:approved|recommended)|doctor[- ](?:approved|recommended)|dermatologist[- ]"
                    r"(?:approved|recommended|tested)|clinically (?:proven|tested|shown)|fda[- ](?:approved|cleared)|"
                    r"cures?|miracle|guaranteed results|100% natural|all[- ]natural|no side effects|lab[- ]tested|"
                    r"made in (?:the )?usa|organic|grain[- ]free|hypoallergenic|money[- ]back guarantee)\b", re.I)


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


def parse_engine(text):
    """Free text from BREAKDOWN.md ('rivalry resolving into second_chance', 'Betrayal + humiliation flipped') ->
    [engine ids] in the order they appear (ids, or engine names, spaces / hyphens allowed)."""
    t = str(text or "").lower()
    found = []
    for k, e in ENGINES.items():
        pats = [re.escape(k).replace("_", "[ _-]"), re.escape(e["name"].lower()).replace("\\ ", "[ _-]")]
        if "/" in e["name"]:
            pats += [re.escape(x.strip().lower()) for x in e["name"].split("/") if len(x.strip()) > 3]
        m = [x.start() for p in pats for x in re.finditer(r"(?<![a-z])" + p + r"(?![a-z])", t)]
        if m:
            found.append((min(m), k))
    return [k for _, k in sorted(found)]


def bd_summary(f, d):
    tr = d.get("transcript") or {}
    lines = tr.get("lines") or []
    hook = " ".join(x["text"] for x in lines if x.get("s", 99) < 3.5) or (lines[0]["text"] if lines else "")
    p = d.get("pacing") or {}
    filled = _bd_md_fields(f)
    ad = d.get("ad") or {}
    ids = parse_engine(d.get("engine")) or parse_engine(filled.get("engine"))
    engine = ids[0] if ids else (d.get("engine_hints") or [None])[0]
    return {"path": str(f), "source": d.get("source"), "ad": ad, "engine": engine, "engines": ids or
            ([engine] if engine else []), "engine_note": filled.get("engine") or d.get("engine") or "",
            "engine_source": "breakdown" if ids else ("transcript hint" if engine else ""),
            "hook_line": hook[:200], "beats_filled": filled,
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
    """Real buyer quotes from FACTS 'Buyer's own words' (pack placeholders like 'none in the pack' are skipped)."""
    out = []
    for line in (facts_text or "").splitlines():
        m = re.match(r"^\s*-\s*Buyer'?s own words\s*:\s*(.+)$", line, re.I)
        if m and not PLACEHOLDER.search(m.group(1)):
            out += [q.strip(" \"'“”") for q in re.split(r"\"\s*[,;|]\s*\"|\s\|\s|;\s", m.group(1)) if q.strip(" \"'“”")]
    return [q for q in out if not PLACEHOLDER.search(q) and len(q.split()) >= 2]


def _style_lines(style_text, heading):
    m = re.search(rf"(?ms)^##\s*{re.escape(heading)}\s*$(.*?)(?=^##\s|\Z)", style_text or "")
    return [x.strip()[2:].strip() for x in (m.group(1) if m else "").splitlines()
            if x.strip().startswith("- ") and "<" not in x]


# ---------------------------------------------------------------- digest

def _board_rows(root):
    rows = {}
    for f, doc in adlib.load_all(root):
        for a in doc.get("ads", []):
            rows.setdefault(str(a.get("id")), (a, f, doc.get("format") or "all"))
    return rows


def _bd_is_drama(d, row=None):
    fc = (row or {}).get("format_checked") or {}
    if fc.get("class"):
        return fc["class"] == "drama"
    tot = (d.get("pacing") or {}).get("total_s") or (d.get("info") or {}).get("duration") or 0
    return float(tot or 0) >= adlib.DRAMA_MIN_S


def _body_key(a):
    return re.sub(r"[^a-z0-9]+", " ", (a.get("body") or "").lower()).strip()[:200]


def build_digest(research_dir, style_text="", facts_text="", facts_path="", style_path="", top_ads=8, top_stories=8,
                 top_quotes=10):
    """Breakdowns of competitor DRAMA ads come first (B items: the primary inspo), then the board's top ads (A; promos
    filtered, copies of one creative / identical copy shown once, failed fetches dropped), stories, buyer words,
    results."""
    root = pathlib.Path(research_dir)
    ev, gaps = [], []
    bds = breakdowns(root)
    board = _board_rows(root)
    by_ad = {}
    # breakdowns (B): drama ones first, then the rest; cited by Ad Library link, never an expiring media URL
    items = []
    for f, d in bds:
        aid = str((d.get("ad") or {}).get("id") or "") or (f.parent.name[3:] if f.parent.name.startswith("ad-") else "")
        row = board.get(aid, (None,))[0] if aid else None
        if not d.get("ad") and row:
            d = {**d, "ad": adlib.ad_meta(row)}
        items.append((not _bd_is_drama(d, row), -float((d.get("pacing") or {}).get("total_s") or 0), f, d, aid, row))
    items.sort(key=lambda x: (x[0], x[1]))
    for nd, _, f, d, aid, row in items:
        s = bd_summary(f, d)
        ad = s.get("ad") or {}
        drama = not nd
        url = ad.get("ad_library_url") or (None if _expiring(d.get("source")) else d.get("source"))
        who = f"{ad.get('page') or 'reference'} ad {ad.get('id')}" if ad.get("id") else f"reference {f.parent.name}"
        proof = ", ".join(x for x in (f"{ad['days_live']} days live" if ad.get("days_live") is not None else "",
                                      f"{ad.get('copies')} copies" if ad.get("copies") else "") if x)
        e = {"eid": f"B{len([x for x in ev if x['kind'] == 'breakdown']) + 1}", "kind": "breakdown",
             "id": f.parent.name, "drama": drama,
             "summary": f"{who}: {'DRAMA ad' if drama else 'not a drama ad'}, engine {s['engine'] or '?'}, "
                        f"{s['pacing'].get('total_s', '?')} s, {s['pacing'].get('shots_per_min', '?')} shots/min"
                        + (f" ({proof})" if proof else ""),
             "breakdown": s, "cite": {"path": str(f), "url": url}}
        ev.append(e)
        by_ad[f.parent.name] = e
    if not bds:
        gaps.append("no breakdowns yet: scrape_ads fetch_top=3 (local; picks the top drama ads across brands) or "
                    "breakdown_ad on 3-5 reference drama ads")
    elif not any(e.get("drama") for e in ev if e["kind"] == "breakdown"):
        gaps.append("no DRAMA-ad breakdown yet (every one is under 60 s or a promo): fetch_top=3 on a format=drama "
                    "board, or breakdown_ad a story ad you love")
    # ads (A)
    ads = [(a, f, fmt) for a, f, fmt in board.values()]
    has_story = any((a.get("format_class") or adlib.drama_class(a)[0]) != "promo" for a, _, _ in ads)
    ads.sort(key=lambda x: (adlib.CLASS_ORDER.get(x[0].get("format_class") or adlib.drama_class(x[0])[0], 1)
                            if has_story else 0, x[0].get("rank") or 10 ** 6, -(x[0].get("score") or 0)))
    seen, filtered = set(), collections.Counter()
    for a, f, fmt in ads:
        if len([e for e in ev if e["kind"] == "ad"]) >= top_ads:
            break
        cls = a.get("format_class") or adlib.drama_class(a)[0]
        key = adlib.slug(f"ad-{a['id']}")
        if has_story and cls == "promo":
            filtered["promo"] += 1
            continue
        if a.get("breakdown_failed") or ((root / "breakdowns" / key).is_dir() and key not in by_ad):
            filtered["breakdown failed"] += 1
            continue
        dk = [k for k in (a.get("collation_id"), _body_key(a) and "b:" + _body_key(a)) if k]
        if a["id"] in seen or any(k in seen for k in dk):
            filtered["duplicate"] += 1
            continue
        seen.update([a["id"], *dk])
        e = {"eid": f"A{len([x for x in ev if x['kind'] == 'ad']) + 1}", "kind": "ad", "id": a["id"],
             "format": cls,
             "summary": f"{a.get('page') or 'advertiser ?'}: {cls} ad, {a.get('days_live')} days live, "
                        f"{a.get('copies', 1)} copies" + (f", {float(a['duration_s']):.0f} s" if a.get("duration_s")
                                                          else "") + f", score {a.get('score')}"
                        + (" (new and scaling)" if "new_and_scaling" in (a.get("flags") or []) else ""),
             "score": a.get("score"), "why": a.get("why"), "flags": a.get("flags") or [],
             "text": (a.get("body") or "")[:240], "cite": {"path": str(f), "url": a.get("ad_library_url")}}
        if key in by_ad:
            b = by_ad[key]
            e["breakdown"] = b["breakdown"]
            e["breakdown_id"] = b["eid"]
            e["drama"] = b.get("drama")
            e["cite"]["breakdown"] = b["cite"]["path"]
        ev.append(e)
    if not board:
        gaps.append("no competitor ads saved yet: scrape_ads (source=meta with a key, or the free URLs + "
                    "source=manual)")
    # stories
    sj = root / "stories" / "stories.json"
    st = (_load(sj) or {}).get("stories", [])
    st = sorted(st, key=lambda s: -(s.get("drama_score") or 0))[:top_stories]
    for i, s in enumerate(st, 1):
        ev.append({"eid": f"S{i}", "kind": "story", "id": s.get("url"), "summary": s.get("title", "")[:160],
                   "engines": s.get("engines", []), "drama_score": s.get("drama_score"),
                   "text": story_text(s.get("excerpt") or "")[:240] or (s.get("excerpt") or "")[:240],
                   "cite": {"path": str(sj), "url": s.get("url")}})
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
    for q, field in buyer_quotes(pr, top_quotes):
        addq("buyer_quote", q, str(pj), field)
    for o in pr.get("objections", [])[:4]:
        for q in o.get("quotes", [])[:2]:
            addq("objection", f"[{o.get('objection')}] {q}", str(pj), "objections")
    for q in [x for x in pr.get("pain_points", []) if not product_mod.is_positive(x)][:4]:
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
    nd = sum(1 for e in ev if e["kind"] == "breakdown" and e.get("drama"))
    if nd:
        counts["drama_breakdown"] = nd
    eng = collections.Counter()
    for e in ev:
        if e.get("breakdown") and e["breakdown"].get("engine"):
            eng[e["breakdown"]["engine"]] += 1
    return {"built": datetime.datetime.now().isoformat(timespec="seconds"), "research_dir": str(root),
            "counts": dict(counts), "evidence": ev, "gaps": gaps, "ads_filtered": dict(filtered),
            "competitor_engines": dict(eng), "rule": "every idea cites evidence ids from here (A=ad, B=breakdown, "
            "S=story, Q=buyer words, R=result)"}


def buyer_quotes(pr, n=10):
    """research_product quotes, purchase signals first (a secret message only she knows, gift reactions, 'never take
    it off', 'no longer limps', 'the vet noticed'), generic praise (quality, shipping, service) last ->
    [(quote, field)]."""
    pool = []
    for field in ("secret_message", "desires_outcomes", "buyer_phrases"):
        for q in pr.get(field) or []:
            if isinstance(q, str) and q.strip():
                pool.append((q.strip(), field))
    for o in pr.get("gift_occasions") or []:
        if isinstance(o, dict) and o.get("example"):
            pool.append((o["example"].strip(), "gift_occasions"))
    for t in pr.get("buying_triggers") or []:
        if isinstance(t, dict) and t.get("example"):
            pool.append((t["example"].strip(), "buying_triggers"))
    seen, ranked = set(), []
    for i, (q, field) in enumerate(pool):
        k = re.sub(r"[^a-z0-9]+", " ", q.lower()).strip()
        if k in seen or product_mod.is_negative(q):
            continue
        seen.add(k)
        ranked.append((-product_mod.purchase_score(q), i, q, field))
    ranked.sort()
    return [(q, f) for _, _, q, f in ranked[:n]]


def _expiring(u):
    return bool(re.search(r"fbcdn\.net|cdninstagram|tiktokcdn|[?&](?:oe|expires?|x-expires)=", str(u or "")))


def digest_md(dg):
    L = ["# Research digest", "", f"Built {dg['built']}. Every item has a citation (file path / URL). Idea cards cite "
         "these ids.", ""]
    titles = {"breakdown": "Drama-ad breakdowns (primary inspo)",
              "ad": "Top competitor ads (proof = days live + copies; drama first, promos filtered)",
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
    if dg.get("ads_filtered"):
        L += ["Left out of the ads list: " + ", ".join(f"{v} {k}" for k, v in dg["ads_filtered"].items()), ""]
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

def rules(n, usual=()):
    return [BRIEF, f"Write {n} cards. Only title, logline and hooks are required; add anything else that helps."]


def schema():
    return {"type": "object", "required": list(REQUIRED), "fields": CARD_FIELDS,
            "example": {"title": "<your title>", "logline": "<who wants what, the turn>",
                        "hooks": [{"line": "<the shouted line, with the reason in it>", "action": "<what she does>"}],
                        "beats": ["<optional extra fields are kept and shown in IDEAS.md>"]}}


def hook_text(h):
    """A hook as plain text: a string, or {line, action} -> 'line / action'."""
    if isinstance(h, dict):
        return " / ".join(str(h.get(k) or "").strip() for k in ("line", "action") if str(h.get(k) or "").strip())
    return str(h or "")


def _cites(card):
    out = []
    for w in card.get("why") or []:
        c = w.get("cite") if isinstance(w, dict) else None
        if isinstance(c, str):
            c = [x.strip() for x in re.split(r"[,\s]+", c) if x.strip()]
        out += list(c or [])
    return out


def _card_text(c):
    return "\n".join(str(x) for x in [c.get("title"), c.get("logline"), *map(hook_text, c.get("hooks") or []),
                                      c.get("setting"), c.get("cast")] if x)


def validate(cards, digest=None, refs=(), usual=(), n=None):
    """Basic shape (title, logline, hooks list) + originality vs reference transcripts. Returns {ok, errors, warnings};
    nothing is saved unless ok. Everything else on a card is optional."""
    errors, warns = [], []
    if not isinstance(cards, list) or not cards:
        return {"ok": False, "errors": [{"card": None, "problems": ["cards must be a non-empty list"]}], "warnings": []}
    if n and len(cards) != n:
        warns.append(f"asked for {n} cards, got {len(cards)}")
    for i, c in enumerate(cards, 1):
        if not isinstance(c, dict):
            errors.append({"card": i, "problems": ["card must be an object"]})
            continue
        p = []
        miss = [k for k in ("title", "logline") if not str(c.get(k) or "").strip()]
        if miss:
            p.append(f"missing fields: {', '.join(miss)}")
        hooks = c.get("hooks")
        if not isinstance(hooks, list) or not any(hook_text(h).strip() for h in hooks):
            p.append("hooks must be a non-empty list")
        for label, ref in refs:
            try:
                r = orig_mod.check(_card_text(c), ref, label)
            except ValueError:
                continue
            if r["verdict"] == "too_close":
                p.append(f"originality: too close to {label} ({'; '.join(r['reasons'])}); rewrite in your own words: "
                         f"\"{r['longest_shared_phrase'][:80]}\"")
                break
        if p:
            errors.append({"card": i, "title": c.get("title"), "problems": p})
    return {"ok": not errors, "errors": errors, "warnings": warns}


OFFER_ANCHOR = re.compile(r"\b(?:buys?|bought|buying|purchas\w*|buy (?:2|two|one|it|them|a set)|get (?:1|one) free|free shipping|links? below|"
                          r"half off|order(?:s|ed|ing)?|offer|close|cta|add to cart|for sale|engraved with|spells?|"
                          r"personali[sz]ed|subscri\w*|autoship|reorder\w*)\b", re.I)
POSSESSED = re.compile(r"(?:\b\w+(?:'s|\u2019s)|\b(?:his|their|her (?:old|late|own old))|\b(?:brings?|brought|"
                       r"shows? off|flaunts?) (?:a|an|her|his|their))\s+(?:[a-z-]+\s+){0,2}$", re.I)


def _anchors(facts_text):
    """Words that mark the ADVERTISED product in card text: brand, product words from FACTS."""
    out = []
    for line in (facts_text or "").splitlines():
        m = re.match(r"^\s*-\s*(Brand|Product|Product words)\s*:\s*(.+)$", line, re.I)
        if m:
            out += [x.strip().lower() for x in re.split(r"[,|;]", re.sub(r"\(.*?\)", "", m.group(2))) if x.strip()]
    return [a for a in dict.fromkeys(out) if len(a) >= 3]


def claim_warnings(cards, facts_text="", never_say=()):
    """Warnings (never errors) for card text that claims a product type / material not in FACTS (the lists come from
    the product category FACTS points to: jewelry forms, pet-supplement forms, skincare...; unknown category = all
    lists), makes a claim FACTS doesn't back (vet-recommended, clinically proven, cures...), or hits the brand
    pack's never-say list. A product type / material only counts when it is presented AS the advertised product: in
    the same sentence as the brand / product words / the offer or close (or in product_role / purchase_trigger), and
    not owned by another character (a sister-in-law's bracelet is a story prop). never_say: [(label, regex)]."""
    facts = (facts_text or "").lower()
    anchors = _anchors(facts_text)
    types, mats = cat_mod.forms_materials(cat_mod.detect(facts_text or "")["id"]) if facts.strip() else ((), ())
    out = []
    for i, c in enumerate(cards or [], 1):
        if not isinstance(c, dict):
            continue
        fields = [(k, str(c.get(k) or "")) for k in ("title", "logline", "product_role", "purchase_trigger",
                                                     "who_it_is_for", "setting", "cast")]
        fields += [("hook", hook_text(h)) for h in c.get("hooks") or []]
        txt = " ".join(v for _, v in fields)
        if facts.strip():
            for w in types + mats:
                if re.search(rf"\b{re.escape(w)}", facts):
                    continue
                rx = re.compile(rf"\b{re.escape(w)}s?\b", re.I)
                hit = False
                for k, v in fields:
                    for sent in re.split(r"(?<=[.!?;])\s+", v):
                        for m in rx.finditer(sent):
                            before = sent[:m.start()]
                            if POSSESSED.search(before):
                                continue   # someone else's item: a story prop
                            low = sent.lower()
                            if k in ("product_role", "purchase_trigger") or OFFER_ANCHOR.search(sent) or \
                                    any(a in low for a in anchors):
                                hit = True
                                break
                        if hit:
                            break
                    if hit:
                        break
                if hit:
                    kind = "product type" if w in types else "material"
                    out.append(f"card {i} ({c.get('title')}): {kind} '{w}' is not in FACTS (presented as the "
                               "product): claim only what FACTS says the product is")
            for m in dict.fromkeys(x.group(0).lower() for x in CLAIMS.finditer(txt)):
                if not re.search(re.escape(m).replace(r"\ ", "[ -]").replace(r"\-", "[ -]"), facts):
                    out.append(f"card {i} ({c.get('title')}): claim '{m}' is not in FACTS: only claim what FACTS "
                               "backs")
        for label, rx in never_say or ():
            m = rx.search(txt)
            if m:
                out.append(f"card {i} ({c.get('title')}): never say {label.lower()} (\"{m.group(0)}\")")
    return list(dict.fromkeys(out))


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
        extra = {k: v for k, v in c.items() if k not in CARD_FIELDS and k not in RESERVED and v not in (None, "", [])}
        card = {"id": f"I{nxt + i}", **{k: c[k] for k in CARD_FIELDS if c.get(k) not in (None, "", [])}, **extra, "status": "new", "decision": None,
                "note": "", "batch": batch}
        card["cites"] = _cites(c)
        new.append(card)
    doc["ideas"] += new
    _write(root, doc)
    return new


def _write(root, doc):
    (root / "ideas.json").write_text(json.dumps(doc, indent=1))
    (root / "IDEAS.md").write_text(ideas_md(doc), encoding="utf-8")


def extra_fields(c):
    """Fields a card carries beyond the schema (beats, outline...), kept by save_ideas."""
    return {k: v for k, v in c.items() if k not in CARD_FIELDS and k not in RESERVED and v not in (None, "", [])}


def _md_value(v, indent="  "):
    """An extra field (list of beats, dict, text) as markdown lines."""
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, dict):
                head = " | ".join(str(x[k]) for k in ("t", "time", "beat", "name") if x.get(k))
                rest = [(k, x[k]) for k in x if k not in ("t", "time", "beat", "name") and x[k] not in (None, "", [])]
                body = "; ".join(f"{k}: {' / '.join(map(str, val)) if isinstance(val, list) else val}"
                                 for k, val in rest)
                out.append(f"{indent}- " + (f"**{head}**: " if head else "") + body)
            else:
                out.append(f"{indent}- {x}")
        return out
    if isinstance(v, dict):
        return [f"{indent}- {k}: {val}" for k, val in v.items()]
    return [f"{indent}{v}"]


def _pip(c):
    v = c.get("product_is_plot")
    return v in (True, "true", "yes", "True", 1)


def card_md(c, short=False):
    eng = ENGINES.get(c.get("engine"), {}).get("name", c.get("engine"))
    tag = ", ".join(x for x in (str(eng or ""), f"~{c['length_s']} s" if c.get("length_s") else "") if x)
    L = [f"### {c['id']}. {c.get('title')}" + (f"  ({tag})" if tag else "") +
         (f"  [{c['status'].upper()}]" if c.get("status") and c["status"] != "new" else ""),
         f"{c.get('logline')}"]
    for i, h in enumerate(c.get("hooks") or [], 1):
        if isinstance(h, dict):
            L.append(f"- Hook {i}: \"{h.get('line', '')}\" ({h.get('action', '')})")
        else:
            L.append(f"- Hook {i}: {h}")
    if c.get("buyer") or c.get("who_it_is_for"):
        L.append(f"- Buyer: {c.get('buyer') or ''}" + (f" ({c['who_it_is_for']})" if c.get("who_it_is_for") else ""))
    if c.get("purchase_trigger"):
        L.append(f"- Purchase trigger: {c['purchase_trigger']}")
    if c.get("product_is_plot") is not None:
        L.append(f"- Product is the plot: {'yes' if _pip(c) else 'no'}")
    if not short:
        for w in c.get("why") or []:
            if isinstance(w, dict):
                cite = w.get("cite")
                L.append(f"- Why: {w.get('point')} [{', '.join(cite) if isinstance(cite, list) else cite}]")
        for k, label in (("product_role", "Product role"), ("cast", "Cast"), ("setting", "Setting"),
                         ("risk", "Risk / notes")):
            if c.get(k):
                L.append(f"- {label}: {c[k]}")
        for k, v in extra_fields(c).items():
            L.append(f"- {k.replace('_', ' ').capitalize()}:")
            L += _md_value(v)
    elif c.get("cites"):
        L.append(f"- Evidence: {', '.join(c['cites'])}")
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
        L += ["## Approved", ""] + [f"- {c['id']}. {c.get('title')}" + (f" ({c['engine']})" if c.get("engine") else "") + (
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
