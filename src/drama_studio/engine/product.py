"""Product research from text the member collected (reviews, Q&A, comments). Pure local text processing: keyword
maps, phrase frequency and sentence scoring. No LLM, no network. Every quote returned is verbatim from the input.

analyze(text)        -> buyer phrases, pain points, objections, desires/outcomes, gift occasions, proof claims (only
                        if present), frequent phrases, suggested angles mapped to story engines
facts_md(...)        -> a FACTS.md draft (template keys; unknowns left as <fill in> so script_check ignores them)
plan(product, url)   -> exact search URLs to collect that text when none was pasted
"""
import collections, re, urllib.parse

from .stories import ENGINES, tag_engines

STOP = set("""a an the and or but if of to in on at for with from by as is are was were be been being it its this that
these those i me my we our you your he him his she her they them their what which who whom so than too very can will
just do does did have has had not no yes all any some more most such only own same then there here when where why how
also into about over after before again out up down off once each few both other am get got would could should really
one two im ive dont didnt its it's i'm i've don't didn't thats that's""".split())
NEG = re.compile(r"\b(disappoint\w*|broke|broken|cheap(?:ly)?|flimsy|returned|return(?:ing)?|refund\w*|waste|"
                 r"terrible|awful|poor(?:ly)?|worst|fell apart|stopped working|tarnish\w*|faded|smaller than|"
                 r"not worth|overpriced|too expensive|never arrived|late|wrong|misleading|scam|meh|"
                 r"doesn'?t|didn'?t|won'?t|wouldn'?t|not as|not what)\b", re.I)
POS = re.compile(r"\b(love[ds]?|loving|perfect|beautiful|amazing|obsessed|favorite|favourite|cried|tears|"
                 r"so happy|thrilled|best|gorgeous|stunning|worth|recommend|meaningful|thoughtful)\b", re.I)
PAIN = re.compile(r"\b(struggl\w*|hard to|tired of|sick of|frustrat\w*|worried|anxious|couldn'?t|can'?t find|"
                  r"never know|always (?:end up|forget)|hate when|problem|issue|nothing (?:works|worked)|"
                  r"no idea what|impossible|stress\w*|last minute)\b", re.I)
DESIRE = re.compile(r"\b(so (?:i|she|he|we|they) can|now (?:i|she|he|we|they)|finally|makes? (?:me|her|him|them) "
                    r"feel|feel(?:s)? (?:like|so)|cried|tears|lit up|face when|remind\w* (?:me|her|him|them)|"
                    r"every day|wears? it|keeps? it|treasure\w*|means? (?:so much|the world)|never takes? it off)\b",
                    re.I)
PROOF = re.compile(r"(\b\d[\d,.]*\s?(?:%|percent|x|times|customers|reviews|stars?|years?|days?|hours?|sold|units|"
                   r"people)\b|\bclinically\b|\bdermatologist\b|\bcertified\b|\btested\b|\baward\w*\b|\bpatent\w*\b|"
                   r"\bguarantee\w*\b|\bwarranty\b)", re.I)
OCCASIONS = {"birthday": r"birthday|bday", "christmas": r"christmas|xmas|stocking", "holidays": r"holiday",
             "anniversary": r"anniversary", "mother's day": r"mother'?s day|mothers day",
             "father's day": r"father'?s day|fathers day", "valentine's day": r"valentine",
             "wedding": r"wedding|bridesmaid|bride|groom", "graduation": r"graduat\w*",
             "new baby": r"baby shower|new baby|newborn|push present", "retirement": r"retire\w*",
             "memorial": r"memorial|in memory|passed away|lost (?:my|her|his)|sympathy",
             "engagement": r"engage\w*|proposal|proposed", "just because": r"just because|for no reason",
             "long distance": r"long distance|deployed|deployment|moved away"}
OBJECTIONS = {"price": r"price|expensive|overpriced|cost|pricey|not worth",
              "quality": r"cheap|flimsy|broke|broken|fell apart|quality|tarnish\w*|faded|peel\w*|scratch\w*",
              "size / fit": r"too (?:small|big|large|short|long|tight|loose)|smaller than|bigger than|size|fit",
              "shipping / delivery": r"shipping|arrived|delivery|late|took (?:forever|weeks)|never came|lost in",
              "looks different from photos": r"look(?:s|ed)? (?:different|nothing like)|not as pictured|photo|color|colour",
              "personalization errors": r"misspell\w*|typo|wrong name|engrav\w* (?:was )?wrong|spelled wrong",
              "customer service": r"customer service|support|no response|never (?:replied|responded)|refund",
              "durability": r"stopped working|after (?:a|one|two|\d+) (?:week|month|day)s?|lasted|wore off|broke",
              "smell / taste / feel": r"smell\w*|taste\w*|itch\w*|rash|sticky|greasy|scratchy"}
ANGLE_HINTS = {"memorial": ["grief_loss", "inheritance_fight"], "anniversary": ["second_chance", "betrayal"],
               "wedding": ["in_law", "humiliation_flipped"], "mother's day": ["sacrifice_unnoticed", "protective_parent"],
               "father's day": ["sacrifice_unnoticed", "second_chance"], "birthday": ["sacrifice_unnoticed", "rivalry"],
               "christmas": ["class_clash", "in_law"], "holidays": ["class_clash", "in_law"],
               "long distance": ["second_chance", "grief_loss"], "graduation": ["protective_parent", "sacrifice_unnoticed"],
               "new baby": ["in_law", "protective_parent"], "retirement": ["sacrifice_unnoticed", "class_clash"],
               "valentine's day": ["betrayal", "second_chance"], "engagement": ["in_law", "class_clash"],
               "just because": ["sacrifice_unnoticed", "second_chance"]}


def _clean(t):
    return re.sub(r"\s+", " ", t).strip()


def units(text):
    """Split pasted text into sentences (reviews are split on blank lines and line breaks first)."""
    out = []
    for block in re.split(r"\n\s*\n|\n", text or ""):
        block = _clean(block)
        if not block:
            continue
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", block):
            s = _clean(s).strip("-•*> ")
            if 3 <= len(s.split()) <= 60:
                out.append(s)
    return out


def _words(s):
    return re.findall(r"[a-z']+", s.lower())


def _stars(block):
    m = re.search(r"([1-5])(?:\.0)?\s*(?:out of 5|/5|stars?|★)", block, re.I) or re.search(r"(★+)", block)
    if not m:
        return None
    g = m.group(1)
    return len(g) if g.startswith("★") else int(g)


def negative_blocks(text):
    """Review blocks rated 1-2 stars, else blocks that read negative."""
    out = []
    for b in re.split(r"\n\s*\n", text or ""):
        b = _clean(b)
        if not b:
            continue
        st = _stars(b)
        if (st is not None and st <= 2) or (st is None and len(NEG.findall(b)) > len(POS.findall(b))):
            out.append(b)
    return out


def _score_quote(s):
    w = _words(s)
    n = len(w)
    sc = 0.0
    sc += 2 * bool(re.search(r"\b(i|my|me|she|her|he|his|mom|dad|wife|husband|daughter|son)\b", s, re.I))
    sc += 1.5 * len(POS.findall(s)) + 1.5 * len(DESIRE.findall(s)) + 1.0 * len(PAIN.findall(s))
    sc += 1.0 * any(re.search(p, s, re.I) for p in OCCASIONS.values())
    sc -= 0.15 * abs(n - 12)
    sc -= 2 * bool(re.search(r"https?://|\bseller\b|\bshipping\b|\bstars?\b", s, re.I))
    return sc


def phrases(us, n=(2, 3), top=15):
    c = collections.Counter()
    for s in us:
        w = [x for x in _words(s)]
        for k in n:
            for i in range(len(w) - k + 1):
                g = w[i:i + k]
                if g[0] in STOP or g[-1] in STOP or sum(x in STOP for x in g) > k // 2:
                    continue
                c[" ".join(g)] += 1
    return [{"phrase": p, "count": k} for p, k in c.most_common(top * 3) if k >= 2][:top]


def analyze(text, product=""):
    us = units(text)
    if not us:
        raise ValueError("no usable sentences in text: paste reviews, Q&A or comments (one per line or paragraph)")
    neg = negative_blocks(text)
    neg_units = units("\n".join(neg))
    ranked = sorted(set(us), key=lambda s: -_score_quote(s))
    buyer = [s for s in ranked if 4 <= len(s.split()) <= 22 and not NEG.search(s)][:12]
    pains = [s for s in us if PAIN.search(s)][:10]
    desires = [s for s in sorted(set(us), key=lambda s: -len(DESIRE.findall(s) + POS.findall(s)))
               if DESIRE.search(s)][:10]
    obj = {}
    for s in neg_units or [s for s in us if NEG.search(s)]:
        for k, rx in OBJECTIONS.items():
            if re.search(rx, s, re.I):
                obj.setdefault(k, []).append(s)
    objections = [{"objection": k, "mentions": len(v), "quotes": v[:3]} for k, v in
                  sorted(obj.items(), key=lambda kv: -len(kv[1]))]
    occ = collections.Counter()
    occ_q = {}
    for s in us:
        for k, rx in OCCASIONS.items():
            if re.search(r"\b(?:" + rx + r")\b", s, re.I):
                occ[k] += 1
                occ_q.setdefault(k, s)
    occasions = [{"occasion": k, "mentions": n, "example": occ_q[k]} for k, n in occ.most_common()]
    proof = [s for s in us if PROOF.search(s)][:8]
    eng = collections.Counter()
    why = collections.defaultdict(list)
    for t in tag_engines(text):
        eng[t["engine"]] += 2 * len(t["hits"])
        why[t["engine"]].append("buyers mention " + ", ".join(t["hits"][:3]))
    for o in occasions:
        for e in ANGLE_HINTS.get(o["occasion"], []):
            eng[e] += o["mentions"]
            why[e].append(f"{o['occasion']} gifts ({o['mentions']}x)")
    if obj:
        top_obj = objections[0]["objection"]
        eng["wrongful_accusation" if top_obj in ("quality", "looks different from photos") else "class_clash"] += 1
        why["wrongful_accusation" if top_obj in ("quality", "looks different from photos") else "class_clash"].append(
            f"answer the '{top_obj}' doubt inside the story")
    angles = []
    for e, _ in eng.most_common(5):
        en = ENGINES[e]
        angles.append({"engine": e, "name": en["name"], "why": "; ".join(dict.fromkeys(why[e]))[:240],
                       "product_role": en["product_role"], "turn": en["typical_turn"]})
    return {"product": product, "sentences": len(us), "negative_reviews": len(neg), "buyer_phrases": buyer,
            "pain_points": pains, "objections": objections, "desires_outcomes": desires, "gift_occasions": occasions,
            "proof_claims": proof, "proof_note": ("verbatim from the pasted text: verify each one (source + date) "
                                                  "before it goes in FACTS 'Proof'") if proof else
            "no proof claims in the text: keep FACTS 'Proof: none' until the member gives a real number",
            "frequent_phrases": phrases(us), "angles": angles}


def facts_md(a, product="", url=""):
    q = lambda xs: " | ".join(f'"{x}"' for x in xs)  # noqa: E731
    who = ", ".join(o["occasion"] for o in a["gift_occasions"][:3])
    lines = ["# Facts (DRAFT from research_product: check every line, fill the <...> ones)",
             "<!-- Generated from pasted reviews/comments. Quotes are verbatim. Claim nothing that is not true. -->",
             "- Brand: <brand name exactly as it should be said and shown>",
             "- Brand pronunciation: <how it is said out loud, if it's not obvious>",
             f"- Product: {product}" if product else "- Product: <short product name>",
             "- Product words: <comma-separated words that would make a hook sound like an ad>",
             "- What it is: <one plain sentence>",
             "- Options: <colours / sizes / materials you are allowed to mention>",
             "- Offer: <the live offer, exactly as the brand runs it>",
             "- Offer phrases: <ways the offer may be said, separated by |>",
             "- Where to buy: <link below / tap below / link in bio>",
             "- Extras that cost more: <e.g. gift box>",
             f"- Buyer: <who buys it and for whom>{(' (reviews mention: ' + who + ')') if who else ''}",
             f"- Buyer's own words: {q(a['buyer_phrases'][:5])}" if a["buyer_phrases"] else
             "- Buyer's own words: <3-5 short quotes from real reviews or comments>",
             "- Proof: none",
             "- Product photos: <folder with real product photos>",
             "- Never say: <prices, delivery dates, claims the brand doesn't allow>", "",
             "## Research notes (not read by script_check)", ""]
    if url:
        lines += [f"Collected from {url}", ""]
    sec = [("Pain points (before the product)", a["pain_points"]), ("Desires / outcomes", a["desires_outcomes"]),
           ("Proof claims found (verify each: source + date)", a["proof_claims"])]
    for title, xs in sec:
        if xs:
            lines += [f"### {title}"] + [f"- \"{x}\"" for x in xs[:8]] + [""]
    if a["objections"]:
        lines += ["### Objections (from negative reviews: answer one inside the story)"]
        lines += [f"- {o['objection']} ({o['mentions']}x): \"{o['quotes'][0]}\"" for o in a["objections"][:6]] + [""]
    if a["gift_occasions"]:
        lines += ["### Gift occasions"] + [f"- {o['occasion']} ({o['mentions']}x)" for o in a["gift_occasions"][:8]] + [""]
    if a["frequent_phrases"]:
        lines += ["### Words buyers repeat"] + [", ".join(f"{p['phrase']} ({p['count']})"
                                                         for p in a["frequent_phrases"][:12])] + [""]
    if a["angles"]:
        lines += ["### Story angles (engines: drama://story-engines)"]
        lines += [f"- {x['name']} (`{x['engine']}`): {x['why']}" for x in a["angles"]] + [""]
    return "\n".join(lines)


def _asin(url):
    m = re.search(r"/(?:dp|gp/product|product-reviews)/([A-Z0-9]{10})", url or "")
    return m.group(1) if m else None


def plan(product, url=""):
    q = (product or "").strip()
    if not q and not url:
        raise ValueError("pass product (a name) or url")
    enc = urllib.parse.quote_plus
    urls = []
    asin = _asin(url)
    if asin:
        base = f"https://www.amazon.com/product-reviews/{asin}/"
        urls += [{"what": "Amazon critical reviews, newest first (objections)",
                  "url": base + "?filterByStar=critical&sortBy=recent"},
                 {"what": "Amazon reviews, newest first (buyer words)", "url": base + "?sortBy=recent"},
                 {"what": "Amazon 5-star reviews (desires, gift stories)", "url": base + "?filterByStar=five_star"}]
    if url:
        urls.append({"what": "The product page itself (reviews, Q&A, what it is)", "url": url})
    if q:
        urls += [{"what": "Amazon search (similar products' reviews)", "url": f"https://www.amazon.com/s?k={enc(q)}"},
                 {"what": "Reddit threads", "url": f"https://www.reddit.com/search/?q={enc(q)}&sort=top&t=all"},
                 {"what": "Reddit JSON (same search, raw)",
                  "url": f"https://www.reddit.com/search.json?q={enc(q)}&sort=top&t=all&limit=50"},
                 {"what": "TikTok videos + comments", "url": f"https://www.tiktok.com/search?q={enc(q + ' review')}"},
                 {"what": "YouTube reviews (read the comments)",
                  "url": f"https://www.youtube.com/results?search_query={enc(q + ' review')}"},
                 {"what": "Web: honest reviews", "url": f"https://www.google.com/search?q={enc(q + ' review reddit')}"},
                 {"what": "Gift stories", "url": f"https://www.google.com/search?q={enc(q + ' gift reaction')}"}]
    return {"needs_text": True, "product": q, "urls": urls,
            "steps": ["Open each url with your own browser/web tool.",
                      "Copy review text, Q&A and comments as plain text (one review per paragraph; keep the star "
                      "rating like '2 stars' at the start when you can). Aim for 30-100 reviews, at least 10 critical.",
                      "Call research_product again with the same product and text=<everything you copied> "
                      "(and project_dir to write the FACTS draft).",
                      "Never invent reviews: only paste what you actually read."]}
