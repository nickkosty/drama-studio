"""Story research: a library of generic drama engines + a free Reddit story finder (public JSON, no keys).

ENGINES          ~12 generic drama engines (core conflict, who wants what, typical turn, how a product can drive the
                 plot, hook types, tagging keywords). Generic only.
tag_engines()    which engines a text touches (keyword map) -> [{engine, hits}]
drama_score()    0-100 heuristic: conflict words, family/relationship roles, reveal/twist markers, comments/score
                 ratio, popularity
find()           search Reddit's public JSON across drama-rich subs (or the member's), rank the posts it actually
                 fetched. Reddit blocked / rate-limited -> the free PullPush Reddit archive (api.pullpush.io, no key)
                 for the same subs + keywords. Both unavailable / offline -> a clear message + ready-made queries and
                 URLs the member's agent can open with its own browser, then pass the raw JSON back as reddit_json.
Results are cached 24 h in <data dir>/cache. Nothing is ever invented: only fetched (or pasted) posts are returned.
"""
import hashlib, json, math, os, pathlib, re, time, urllib.error, urllib.parse, urllib.request

USER_AGENT = "drama-studio/0.3 (story research for ad scripts; +https://github.com/nickkosty/drama-studio)"
DEFAULT_SUBS = ["AmItheAsshole", "AITAH", "TrueOffMyChest", "relationship_advice", "BestofRedditorUpdates",
                "raisedbynarcissists", "JUSTNOMIL", "entitledparents", "weddingshaming", "offmychest", "confession",
                "tifu", "MaliciousCompliance", "pettyrevenge"]
TIMEFRAMES = ("hour", "day", "week", "month", "year", "all")
SPAN_S = {"hour": 3600, "day": 86400, "week": 7 * 86400, "month": 31 * 86400, "year": 366 * 86400}
PULLPUSH = "https://api.pullpush.io/reddit/search/submission/"
CACHE_TTL = 24 * 3600
INSPIRATION = ("Stories are inspiration, not scripts: keep only the emotional engine. Change names, ages, details, "
               "setting and the evidence object; never copy text or quote the post in the ad.")

ENGINES = {
    "betrayal": {
        "name": "Betrayal",
        "core_conflict": "Someone trusted acts behind the main character's back.",
        "who_wants_what": "The betrayed wants the truth and respect; the betrayer wants to keep the benefit and hide it.",
        "typical_turn": "Proof surfaces in public or at the worst moment; the betrayed stops pleading and acts.",
        "product_role": "The product is the honest thing in the story: the real gift, the thing that actually "
                        "worked, the record that proves who cared, or the replacement for what was taken.",
        "hook_types": ["the discovery moment", "a calm line that hides a storm", "a question that accuses"],
        "keywords": ["cheat", "cheated", "affair", "behind my back", "lied", "betray", "stole", "secretly",
                     "best friend", "texts", "caught"],
    },
    "hidden_secret": {
        "name": "Hidden secret revealed",
        "core_conflict": "A secret has shaped everyone's choices; it comes out.",
        "who_wants_what": "The keeper wants it buried; the one in the dark wants to understand what really happened.",
        "typical_turn": "An object, message or slip reveals it; the meaning of earlier moments flips.",
        "product_role": "The product carries or uncovers the secret (a message on it, a note inside, a label, a "
                        "result nobody can explain), or is the thing the keeper was quietly doing all along.",
        "hook_types": ["the object nobody explains", "\"you were never supposed to see this\"", "a mid-reveal freeze"],
        "keywords": ["secret", "found out", "turns out", "dna", "adopted", "real father", "never told", "the truth",
                     "hidden", "revealed", "years later"],
    },
    "class_clash": {
        "name": "Class / money clash",
        "core_conflict": "Someone is judged for having less (or flaunting more).",
        "who_wants_what": "The judged wants dignity; the judge wants status and to be seen as better.",
        "typical_turn": "The cheap-looking thing proves to mean more, or the judge's status is exposed as hollow.",
        "product_role": "The product is the humble choice that carries real meaning and wins the room.",
        "hook_types": ["a sneer at a gift", "a price tag comment", "being seated at the wrong table"],
        "keywords": ["cheap", "poor", "rich", "money", "broke", "expensive", "wealthy", "afford", "gold digger",
                     "designer", "salary"],
    },
    "in_law": {
        "name": "In-law conflict",
        "core_conflict": "A partner's family won't accept the main character.",
        "who_wants_what": "The outsider wants a place in the family; the in-law wants control and to keep them out.",
        "typical_turn": "The partner finally picks a side, or the in-law is won over by a gesture they can't dismiss.",
        "product_role": "The product is the gesture that earns respect, or the line in the sand the partner draws.",
        "hook_types": ["a backhanded welcome", "a seat or name left out", "a toast that stings"],
        "keywords": ["mil", "mother in law", "mother-in-law", "father in law", "fil", "in-laws", "in laws",
                     "sister in law", "sil", "his mom", "her mom", "his family"],
    },
    "humiliation_flipped": {
        "name": "Public humiliation, flipped",
        "core_conflict": "Someone is mocked in front of others.",
        "who_wants_what": "The target wants to keep their head up; the mocker wants an audience laughing.",
        "typical_turn": "The room turns: the target's quiet answer or proof lands and the mocker is the one exposed.",
        "product_role": "The product is the reveal that flips the room (what was in the box, who it was really for).",
        "hook_types": ["laughter at someone's expense", "\"that's it?\"", "a phone held up to film"],
        "keywords": ["humiliated", "embarrassed", "laughed at", "mocked", "in front of everyone", "made fun",
                     "speech", "toast", "public", "wedding"],
    },
    "wrongful_accusation": {
        "name": "Wrongful accusation",
        "core_conflict": "Someone is blamed for something they didn't do.",
        "who_wants_what": "The accused wants to be believed; the accuser wants someone to blame (or to hide their own part).",
        "typical_turn": "Evidence clears the accused; the accuser has to face it.",
        "product_role": "The product is the evidence, or what the accused was really doing while blamed.",
        "hook_types": ["\"where were you?\"", "a pointed finger", "the thing found in a bag"],
        "keywords": ["accused", "blamed", "thief", "stole", "didn't do", "framed", "lying about me", "accusing",
                     "missing", "police"],
    },
    "sacrifice_unnoticed": {
        "name": "Sacrifice unnoticed",
        "core_conflict": "Someone gives a lot and nobody sees it.",
        "who_wants_what": "The giver wants to be seen (or wants nothing); the others take it for granted.",
        "typical_turn": "The sacrifice is revealed and the room goes quiet.",
        "product_role": "The product makes the invisible effort visible (the care nobody noticed), or is the "
                        "thank-you that finally lands.",
        "hook_types": ["\"you never do anything\"", "tired hands, no thanks", "a forgotten birthday"],
        "keywords": ["never thanked", "take for granted", "worked two jobs", "sacrificed", "gave up", "single mom",
                     "single dad", "unappreciated", "always there", "paid for"],
    },
    "rivalry": {
        "name": "Rivalry",
        "core_conflict": "Two people compete for the same love, title or approval.",
        "who_wants_what": "Each wants to win; one plays dirty.",
        "typical_turn": "The one who played fair wins in a way the other can't argue with.",
        "product_role": "The product is the choice that wins honestly (the better gift, the thoughtful one, the fix "
                        "that actually worked).",
        "hook_types": ["\"mine's better\"", "a side-by-side comparison", "two gifts on one table"],
        "keywords": ["golden child", "favorite", "favourite", "jealous", "compete", "sibling", "outdo", "upstage",
                     "show off", "one-up"],
    },
    "second_chance": {
        "name": "Second chance",
        "core_conflict": "A broken relationship gets one more try.",
        "who_wants_what": "One side wants to make it right; the other is guarded after being hurt.",
        "typical_turn": "A sincere gesture breaks the guard, or the past repeats and closes the door.",
        "product_role": "The product is the gesture that proves the change is real.",
        "hook_types": ["a knock after years", "\"why are you here?\"", "an apology nobody expects"],
        "keywords": ["reconnect", "reconnected", "estranged", "estrangement", "apologized", "apology", "forgive",
                     "forgave", "years later", "came back", "ex", "no contact", "reconcile", "reconciled",
                     "reconciliation", "make it right", "made peace", "back in touch", "haven't spoken",
                     "hadn't spoken", "first time in years", "reached out", "olive branch", "made up",
                     "family repair", "back together"],
    },
    "protective_parent": {
        "name": "Protective parent",
        "core_conflict": "A parent defends their child against someone who hurts or dismisses them.",
        "who_wants_what": "The parent wants the child safe and respected; the other side wants to be right.",
        "typical_turn": "The parent draws a line the other side didn't expect.",
        "product_role": "The product is what the parent gives the child to restore what was taken.",
        "hook_types": ["a child's face falling", "\"say that again\"", "a parent standing up"],
        "keywords": ["my son", "my daughter", "my kid", "my child", "stepdaughter", "stepson", "bullied", "teacher",
                     "protect", "custody"],
    },
    "inheritance_fight": {
        "name": "Inheritance fight",
        "core_conflict": "Family fights over what someone left behind.",
        "who_wants_what": "One wants the money or the house; one wants the memory and fairness.",
        "typical_turn": "The will, a letter or a small item shows what the person really valued.",
        "product_role": "The product preserves the memory that matters more than the money.",
        "hook_types": ["a will being read", "\"she left it to who?\"", "boxes being divided"],
        "keywords": ["inheritance", "the will", "her will", "his will", "estate", "inherit", "left me", "lawyer", "grandma's house",
                     "heirloom", "executor", "passed away"],
    },
    "grief_loss": {
        "name": "Grief / loss",
        "core_conflict": "Someone lives with a loss others want them to move past.",
        "who_wants_what": "The grieving wants to keep the person close; others want things back to normal.",
        "typical_turn": "A small object or ritual lets the grief be shared instead of hidden.",
        "product_role": "The product keeps the person present (a keepsake, a name, a voice, a photo), or keeps the "
                        "one still here (an aging parent, an old dog) well for longer.",
        "hook_types": ["an empty chair", "a voicemail kept", "\"it's been a year, move on\""],
        "keywords": ["died", "passed away", "funeral", "grief", "lost my", "memorial", "cancer", "ashes",
                     "anniversary of", "miss her", "miss him"],
    },
}

CONFLICT = ["refused", "yelled", "screamed", "lied", "cheated", "betrayed", "kicked out", "cut off", "ruined",
            "blamed", "accused", "fight", "argued", "furious", "disowned", "humiliated", "ignored", "excluded",
            "uninvited", "stole", "threatened", "ultimatum", "demanded", "insulted", "mocked", "slapped",
            "storm out", "stormed", "banned", "no contact", "called me", "how dare"]
ROLES = ["mom", "mother", "dad", "father", "sister", "brother", "husband", "wife", "boyfriend", "girlfriend",
         "fiance", "fiancé", "fiancee", "mil", "fil", "sil", "in-law", "in law", "stepmom", "stepdad", "grandma",
         "grandmother", "grandpa", "aunt", "uncle", "cousin", "best friend", "boss", "coworker", "roommate",
         "neighbor", "neighbour", "daughter", "son", "ex", "bride", "groom", "parents"]
REVEAL = ["turns out", "found out", "update", "the truth", "secret", "behind my back", "plot twist",
          "edit:", "realized", "realised", "confessed", "admitted", "revealed", "little did", "the real reason"]


class Blocked(RuntimeError):
    pass


def _count(text, words):
    t = f" {text.lower()} "
    hits = {}
    for w in words:
        n = len(re.findall(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", t))
        if n:
            hits[w] = n
    return hits


PARENT_CHILD = re.compile(r"\b(?:my|our|his|her|their)\s+(?:\d+\s*(?:yo|y/o|year[- ]old)\s+)?(?:son|daughter|kid|"
                          r"kids|child|children|stepson|stepdaughter|boy|girl|baby|toddler|teen)\b|\bi'?m a (?:single )?"
                          r"(?:mom|dad|mother|father|parent)\b|\bas a (?:mom|dad|mother|father|parent)\b", re.I)


def tag_engines(text, min_hits=1, max_engines=None):
    """[{engine, name, hits:[keywords]}] for engines whose keywords appear in text, most hits first. protective_parent
    needs a parent-child role in the text (my son, our daughter, as a mom...). max_engines caps the list."""
    out = []
    has_parent = bool(PARENT_CHILD.search(text or ""))
    for k, e in ENGINES.items():
        if k == "protective_parent" and not has_parent:
            continue
        h = _count(text, e["keywords"])
        if sum(h.values()) >= min_hits:
            out.append({"engine": k, "name": e["name"], "hits": sorted(h, key=lambda w: -h[w]),
                        "_n": sum(h.values())})
    out.sort(key=lambda x: -x["_n"])
    for x in out:
        x.pop("_n")
    return out[:max_engines] if max_engines else out


def drama_score(title, body="", score=0, comments=0):
    """0-100 heuristic + its parts. Higher = more conflict, more relationship roles, a reveal, a heated thread."""
    text = f"{title}\n{body}"
    c = _count(text, CONFLICT)
    r = _count(text, ROLES)
    v = _count(text, REVEAL)
    ratio = comments / max(score, 1)
    parts = {"conflict": round(min(sum(c.values()), 6) / 6 * 30, 1),
             "roles": round(min(len(r), 4) / 4 * 20, 1),
             "reveal": round(min(sum(v.values()), 3) / 3 * 20, 1),
             "heat": round(min(ratio / 0.5, 1.0) * 15, 1),
             "reach": round(min(math.log10(max(score, 1)) / 4, 1.0) * 15, 1)}
    return {"score": round(sum(parts.values())), "parts": parts, "conflict_words": sorted(c), "roles": sorted(r),
            "reveal_markers": sorted(v), "comments_per_upvote": round(ratio, 3)}


# ---------------------------------------------------------------- Reddit

THEMES = {   # member words -> what such stories actually say (Reddit posts rarely say "family repair")
    "family repair": ["estranged", "reconciled", "no contact", "back in touch", "haven't spoken", "made peace",
                      "reached out", "forgave"],
    "estrangement": ["estranged", "no contact", "haven't spoken", "cut off", "disowned", "reached out"],
    "reconciliation": ["reconciled", "made peace", "back in touch", "forgave", "apologized", "reconnected"],
}
THEME_ENGINES = {"family repair": ["second_chance"], "estrangement": ["second_chance"],
                 "reconciliation": ["second_chance"]}
_THEME_RX = {"family repair": re.compile(r"\b(?:family|sister|brother|mother|mom|dad|father|daughter|son)\w* "
                                         r"(?:repair|reconcil\w*|reunion|healing|back together)\b|\brepair\w*\b", re.I),
             "estrangement": re.compile(r"\bestrang\w*|\bno contact\b|\bcut (?:me |us |her |him )?off\b", re.I),
             "reconciliation": re.compile(r"\breconcil\w*|\bmake up\b|\bmade up\b|\bmaking amends\b|"
                                          r"\bforgiv\w*", re.I)}


def themes_in(keywords):
    """Themes (family repair, estrangement, reconciliation) named in the member's keywords."""
    t = " ".join(keywords) if isinstance(keywords, (list, tuple)) else str(keywords or "")
    return [k for k, rx in _THEME_RX.items() if rx.search(t)]


def expand_keywords(keywords):
    """'family repair' -> its OR terms (estranged, reconciled, no contact...) added as extra groups."""
    th = themes_in(keywords)
    if not th:
        return keywords
    gs = [" ".join(_term(t) for t in g) for g in keyword_groups(keywords)]
    extra = [x for k in th for x in THEMES[k]]
    return ", ".join(dict.fromkeys([g for g in gs if not any(_THEME_RX[k].fullmatch(g) or
                                                              _THEME_RX[k].search(g) for k in th)] +
                                   [f'"{x}"' if " " in x else x for x in extra]))


def keyword_groups(keywords):
    """'husband secret necklace, other woman' -> [["husband", "secret", "necklace"], ["other", "woman"]]: commas
    (or new lines) separate OR groups, spaces inside a group are AND. A "quoted phrase" stays one exact term."""
    if isinstance(keywords, str):
        keywords = re.split(r"[,\n]", keywords)
    out = []
    for g in keywords or []:
        g = str(g).strip()
        if not g:
            continue
        terms = re.findall(r'"([^"]+)"|(\S+)', g)
        out.append([a or b for a, b in terms if (a or b).strip()])
    return [g for g in out if g]


def _term(t):
    return f'"{t}"' if " " in t else t


def _q(keywords):
    """Reddit search syntax: OR between groups, AND (space) inside a group: (husband secret necklace) OR affair."""
    gs = keyword_groups(keywords)
    parts = [(" ".join(_term(t) for t in g) if len(g) == 1 else "(" + " ".join(_term(t) for t in g) + ")") for g in gs]
    return " OR ".join(parts)


def _kw_hits(text, keywords):
    """Groups whose every term appears in text -> their labels."""
    t = f" {text.lower()} "
    hits = []
    for g in keyword_groups(keywords):
        if all(re.search(r"(?<![a-z])" + re.escape(x.lower()) + r"(?![a-z])", t) for x in g):
            hits.append(" ".join(g))
    return sorted(hits)


def build_queries(keywords="", engines=None, subs=None, timeframe="year", limit=25):
    """The Reddit JSON URLs (one multi-sub search per batch of 7 subs) + human search URLs for a browser."""
    subs = [s.strip().removeprefix("r/") for s in (subs or DEFAULT_SUBS) if str(s).strip()]
    q = _q(keywords)
    if not q and engines:
        kws = []
        for e in engines:
            kws += ENGINES.get(e, {}).get("keywords", [])[:3]
        q = _q(kws)
    t = timeframe if timeframe in TIMEFRAMES else "year"
    n = max(1, min(int(limit or 25), 100))
    batches = [subs[i:i + 7] for i in range(0, len(subs), 7)]
    json_urls, web_urls = [], []
    for b in batches:
        multi = "+".join(b)
        if q:
            qs = urllib.parse.urlencode({"q": q, "restrict_sr": 1, "sort": "top", "t": t, "limit": n})
            json_urls.append(f"https://www.reddit.com/r/{multi}/search.json?{qs}")
            web_urls.append(f"https://www.reddit.com/r/{multi}/search/?" +
                            urllib.parse.urlencode({"q": q, "restrict_sr": 1, "sort": "top", "t": t}))
        else:
            json_urls.append(f"https://www.reddit.com/r/{multi}/top.json?" + urllib.parse.urlencode({"t": t, "limit": n}))
            web_urls.append(f"https://www.reddit.com/r/{multi}/top/?t={t}")
    if q:
        web_urls.append("https://www.google.com/search?" + urllib.parse.urlencode({"q": f"site:reddit.com {q} story"}))
    return {"query": q, "subs": subs, "timeframe": t, "json_urls": json_urls, "web_urls": web_urls}


def _cache_dir(base):
    d = pathlib.Path(base) / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def fetch_json(url, cache_base=None, use_cache=True, timeout=20):
    """GET a Reddit JSON URL with a descriptive User-Agent. Raises Blocked on 403/429/HTML/offline/network errors."""
    key = hashlib.sha1(url.encode()).hexdigest()[:20]
    cf = _cache_dir(cache_base) / f"reddit-{key}.json" if cache_base else None
    if cf and use_cache and cf.is_file():
        try:
            c = json.loads(cf.read_text())
            if time.time() - c["at"] < CACHE_TTL:
                return c["data"], True
        except (OSError, ValueError, KeyError):
            pass
    if os.environ.get("DRAMA_STUDIO_OFFLINE") == "1":
        raise Blocked("offline mode (DRAMA_STUDIO_OFFLINE=1): no network")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        host = urllib.parse.urlparse(url).hostname or "the server"
        why = {403: f"{host} blocked the request (403; Reddit does this on many cloud/VPN IPs or without a login)",
               429: f"{host} rate-limited the request (429; wait a few minutes)"}.get(e.code, f"{host}: HTTP {e.code}")
        raise Blocked(why) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise Blocked(f"network error: {getattr(e, 'reason', e)}") from None
    try:
        data = json.loads(raw)
    except ValueError:
        raise Blocked("got a web page instead of JSON (blocked or login wall)") from None
    if cf:
        cf.write_text(json.dumps({"at": time.time(), "url": url, "data": data}))
    return data, False


def archive_urls(keywords="", engines=None, subs=None, timeframe="year", per_sub=25, max_terms=2):
    """PullPush (free Reddit archive) URLs: one subreddit and one term per query (its OR syntax is unreliable). The
    fetch is capped and sequential (fetch_archive), so the first subs in the list matter most."""
    plan = build_queries(keywords, engines, subs, timeframe)
    terms = ([" ".join(g) for g in keyword_groups(keywords)][:max_terms] if keywords else
             [x.strip('"()') for x in plan["query"].split(" OR ") if x.strip()][:max_terms]) if plan["query"] else [""]
    span = SPAN_S.get(plan["timeframe"])
    out = []
    for sub in plan["subs"]:
        for term in terms:
            prm = {"subreddit": sub, "size": max(5, min(int(per_sub), 100)), "sort": "desc", "sort_type": "score"}
            if term:
                prm["q"] = term
            if span:
                prm["after"] = int(time.time() // 86400 * 86400) - span  # day-aligned so the 24 h cache hits
            out.append(PULLPUSH + "?" + urllib.parse.urlencode(prm))
    return out


def fetch_archive(urls, cache_base=None, use_cache=True, max_requests=10, pause=1.0):
    """Polite: sequential, at most max_requests network calls (cache hits are free), stop at the first 403/429."""
    posts, hits, errs, calls = [], 0, [], 0
    for u in urls:
        if calls >= max_requests:
            break
        try:
            data, hit = fetch_json(u, cache_base, use_cache, timeout=20)
        except Blocked as e:
            errs.append(str(e))
            if any(c in str(e) for c in ("403", "429", "offline")):
                break
            continue
        if not hit:
            calls += 1
            if pause and calls < max_requests:
                time.sleep(pause)
        hits += hit
        posts += posts_from_listing(data.get("data", []) if isinstance(data, dict) else data)
    return posts, hits, errs


def posts_from_listing(data):
    """Reddit Listing JSON (or a list of listings / post dicts) -> plain post dicts. Only real fields."""
    if isinstance(data, str):
        data = json.loads(data)
    items = []
    stack = data if isinstance(data, list) else [data]
    for d in stack:
        if not isinstance(d, dict):
            continue
        if d.get("kind") == "Listing" or "children" in d.get("data", {}):
            items += [c.get("data", {}) for c in d.get("data", {}).get("children", []) if c.get("kind", "t3") == "t3"]
        elif d.get("kind") == "t3":
            items.append(d.get("data", {}))
        elif "title" in d:
            items.append(d)
    out = []
    for p in items:
        if not p.get("title"):
            continue
        perma = p.get("permalink") or ""
        out.append({"id": p.get("id") or perma, "title": p["title"], "sub": p.get("subreddit") or "",
                    "score": int(p.get("score") or p.get("ups") or 0),
                    "comments": int(p.get("num_comments") or 0),
                    "url": ("https://www.reddit.com" + perma) if perma.startswith("/") else (perma or p.get("url", "")),
                    "body": p.get("selftext") or "", "over_18": bool(p.get("over_18")),
                    "created_utc": p.get("created_utc")})
    return out


BOILER = re.compile(
    r"^\W*(?:i am not (?:the )?o+p\b.*|i'?m not (?:the )?o+p\b.*|not (?:the )?o+p\b.*|o+p is u/.*|originally posted (?:to|in|by)"
    r".*|original posts? by.*|editor'?s note.*|mod note.*|reminder:? .*(?:not oop|do not comment|don'?t comment).*|"
    r"(?:trigger warnings?|tw|cw|content warnings?)\s*:.*|mood spoilers?\s*:.*|marking this concluded.*|"
    r"thanks to u/.*|status:? (?:concluded|ongoing).*|(?:\*\*)?original post(?:\*\*)?\s*[-:]?\s*\**[a-z]+ \d.*|"
    r"&nbsp;|-{3,}|\*{3,}|update\s*#?\d*\s*[-:]?\s*\**[a-z]+ \d{1,2}(?:st|nd|rd|th)?,? \d{4}\**\s*)\W*$", re.I)


def story_text(body):
    """The actual story: BestofRedditorUpdates-style boilerplate lines ('I am NOT OOP', 'Originally posted to',
    'Mod note', trigger warnings, '&nbsp;', dividers) removed."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", body or "").replace("&amp;", "&").replace("&gt;", ">")
    keep = []
    for ln in re.split(r"\n+", text):
        bits = [b for b in re.split(r"(?<=\*\*)\s+(?=\*\*)|(?<=[.!?])\s+(?=\*\*)", ln)]
        for b in bits:
            c = b.strip()
            if not c or (len(c) < 200 and BOILER.match(c)) or re.fullmatch(r"[\W_]*", c):
                continue
            keep.append(c)
    # leading header lines that only repeat bold titles are not story either
    while keep and re.fullmatch(r"\*\*[^*]{0,200}\*\*", keep[0]) and len(keep) > 1:
        keep.pop(0)
    t = re.sub(r"\s+", " ", " ".join(keep)).strip()
    for _ in range(12):   # one-line excerpts (already collapsed): peel the boilerplate off the front
        new = LEAD.sub("", t, count=1).lstrip(" -,:;*")
        if new == t:
            break
        t = new
    t = re.sub(r"(?:>!|&gt;!)(.*?)(?:!<|!&lt;)", r"\1", t)
    return t.replace("**", "").replace("&nbsp;", " ").strip()


LEAD = re.compile(
    r"^\s*\**\s*(?:"
    r"(?:i\s+)?(?:am\s+|'m\s+)?not\s+(?:the\s+)?o+p\b[^*.]*(?:\*\*|\.|$)"
    r"|(?:that is|oop is|op is)\s+u/\S+(?:\s+who posted (?:to|in) r/\S+)?[^*.]*?(?:\*\*|\.|(?=\s)|$)"
    r"|original(?:ly)?\s+(?:posts?|posted)(?:\s+posted)?\s+(?:by|to|in)\b[^*]*?(?:\*\*|(?=\s(?:tw|cw|trigger|mood|content|"
    r"original)\b)|\.\s|$)"
    r"|(?:tw|cw|trigger warnings?|content warnings?|mood spoilers?)\s*:\s*\**\s*(?:(?:>!|&gt;!).*?(?:!<|!&lt;)[,\s]*)+"
    r"|(?:tw|cw|trigger warnings?|content warnings?|mood spoilers?)\s*:[^.]*?(?=\s(?:original|mood|trigger|&nbsp;|---)"
    r"|\.)"
    r"|\(?\s*(?:special\s+)?thanks to u/[^)]*\)?"
    r"|(?:(?:and\s+)?r/\w+,?\s+)+(?=trigger|tw\b|mood|content)"
    r"|\\?\[deleted\\?\]\s*(?:\**\s*in\s*\**\s*r/\S+)?[^.]*\."
    r"|&nbsp;|-{3,}|\*{3,}"
    r"|(?:editor'?s note|mod note|reminder)\b[^*]*?(?:\*\*|\.\s)"
    r"|\*?this one is[^*]*\*"
    r"|original post\**\s*(?:\**\s*[a-z]+ \d{1,2}(?:st|nd|rd|th)?,? \d{4}\s*\**)?"
    r"|thanks to u/\S+[^*]*?(?:\*\*|\.\s)"
    r"|marking this concluded[^.]*\."
    r")", re.I)


def _excerpt(body, title, n=300):
    s = story_text(body) or re.sub(r"\s+", " ", body or "").strip() or title
    return s if len(s) <= n else s[:n - 1].rsplit(" ", 1)[0] + "…"


def rank(posts, keywords="", engines=None, min_score=0, limit=10, allow_nsfw=False, prefer=(), prefer_words=()):
    """prefer: the member's engines (STYLE.md), boosted; prefer_words: their angles, a small boost. At least one story
    outside the preferred engines is always kept in the results (when one was fetched) so it stays broad."""
    kws = [k.strip().lower() for k in (re.split(r"[,\n]", keywords) if isinstance(keywords, str) else keywords or [])
           if str(k).strip()]
    want = [e for e in (engines or []) if e in ENGINES]
    seen, out = set(), []
    for p in posts:
        if p["id"] in seen or p["score"] < min_score or (p["over_18"] and not allow_nsfw):
            continue
        if p["body"] in ("[removed]", "[deleted]") and len(p["title"]) < 40:
            continue
        seen.add(p["id"])
        text = f"{p['title']}\n{p['body']}"
        tags = tag_engines(text, 2, 2)   # 2+ signals per engine, at most 2 engines per story
        if want and not any(t["engine"] in want for t in tags):
            continue
        ds = drama_score(p["title"], p["body"], p["score"], p["comments"])
        kw_hits = _kw_hits(text, keywords) if kws else []
        fit = ds["score"] + 6 * len(kw_hits) + (8 if want else 0)
        pw = sorted(_count(text, [w.lower() for w in prefer_words])) if prefer_words else []
        mine = bool(prefer) and any(t["engine"] in prefer for t in tags)
        fit += (20 if mine else 0) + 3 * len(pw)
        why = []
        if tags:
            why.append("engines: " + ", ".join(f"{t['name']} ({', '.join(t['hits'][:3])})" for t in tags[:3]))
        if kw_hits:
            why.append("mentions your theme: " + ", ".join(kw_hits[:5]))
        if ds["roles"]:
            why.append("people: " + ", ".join(ds["roles"][:5]))
        if ds["reveal_markers"]:
            why.append("has a turn: " + ", ".join(ds["reveal_markers"][:3]))
        out.append({"title": p["title"], "sub": p["sub"], "score": p["score"], "comments": p["comments"],
                    "url": p["url"], "excerpt": _excerpt(p["body"], p["title"]),
                    "engines": [t["engine"] for t in tags], "why_it_fits": "; ".join(why) or "general drama",
                    "drama_score": ds["score"], "drama_parts": ds["parts"], "_fit": fit})
        if prefer:
            out[-1]["your_style"] = mine
    out.sort(key=lambda x: -x["_fit"])
    for x in out:
        x.pop("_fit")
    n = max(1, int(limit or 10))
    res = out[:n]
    if prefer and res and all(x["your_style"] for x in res):
        extra = next((x for x in out[n:] if not x["your_style"]), None)
        if extra:
            res = res[:-1] + [extra] if len(res) >= n else res + [extra]
    for x in res:
        if prefer and not x["your_style"]:
            x["outside_your_style"] = "outside your preferred engines on purpose, to keep your ads broad"
    return res


def find(keywords="", engines=None, subs=None, min_score=50, limit=10, timeframe="year", cache_base=None,
         use_cache=True, reddit_json=None, allow_nsfw=False, prefer=(), prefer_words=()):
    bad = [e for e in (engines or []) if e not in ENGINES]
    if bad:
        raise ValueError(f"unknown engine(s) {bad}: pick from {', '.join(ENGINES)}")
    th = themes_in(keywords)
    if th:   # 'family repair' etc.: search the words such stories use, and prefer their engine (second_chance)
        keywords = expand_keywords(keywords)
        prefer = list(dict.fromkeys([e for k in th for e in THEME_ENGINES[k]] + list(prefer or ())))
    plan = build_queries(keywords, engines, subs, timeframe, limit=max(25, min(100, int(limit or 10) * 4)))
    base = {"query": plan["query"] or "(top posts)", "subs": plan["subs"], "timeframe": plan["timeframe"],
            "note": INSPIRATION}
    if th:
        base["themes"] = {k: {"searched_as": THEMES[k], "engines": THEME_ENGINES[k]} for k in th}
    if reddit_json:
        posts = posts_from_listing(reddit_json)
        res = rank(posts, keywords, engines, min_score, limit, allow_nsfw, prefer, prefer_words)
        return {**base, "source": "pasted reddit_json", "fetched": len(posts), "count": len(res), "stories": res,
                "next": "pick 2-3 stories with different engines; keep the engine, invent the rest (drama://guide/research)"}
    posts, errors, cached, source = [], [], 0, "reddit public JSON"
    for u in plan["json_urls"]:
        try:
            data, hit = fetch_json(u, cache_base, use_cache)
            cached += hit
            posts += posts_from_listing(data)
        except Blocked as e:
            errors.append(str(e))
            if "403" in str(e) or "offline" in str(e) or "429" in str(e):
                break
    if not posts and not any("offline" in e for e in errors):
        aposts, ahit, aerr = fetch_archive(archive_urls(keywords, engines, subs, timeframe,
                                                        max(10, min(25, int(limit or 10) * 2))), cache_base, use_cache)
        if aposts:
            posts, cached, source = aposts, cached + ahit, "PullPush Reddit archive (api.pullpush.io)"
            base["archive_note"] = ("Reddit itself blocked the request, so these come from a public Reddit archive: "
                                    "score/comments are archive snapshots (often lower than live). Open each url for "
                                    "the live thread before you pick.")
        errors += aerr[:2]
    if not posts:
        return {**base, "blocked": True, "count": 0, "stories": [],
                "reason": " | ".join(dict.fromkeys(errors[:3])) if errors else "no posts matched",
                "fallback": {"json_urls": plan["json_urls"], "web_urls": plan["web_urls"],
                             "search_terms": [plan["query"]] + [f"{plan['query']} {w}".strip() for w in
                                                                ("update", "family", "wedding", "found out")],
                             "how": ("Open each json_url with your own browser or web tool (they are public pages), "
                                     "copy the raw JSON, and call find_stories again with the same keywords and "
                                     "reddit_json=<that JSON>: it ranks exactly those posts. Or open the web_urls and "
                                     "read the top threads yourself.")},
                "next": "use the fallback: nothing was fetched, so there are no stories to show yet"}
    res = rank(posts, keywords, engines, min_score, limit, allow_nsfw, prefer, prefer_words)
    out = {**base, "source": source, "fetched": len(posts), "from_cache": bool(cached),
           "count": len(res), "stories": res,
           "next": "open the best 3-5 urls and read them in full; pick stories with DIFFERENT engines; keep the engine, "
                   "invent the rest (drama://guide/research)"}
    if errors:
        out["partial"] = errors
    if not res:
        out["hint"] = "nothing passed the filters: lower min_score, widen timeframe to 'all', or drop the engine filter"
    return out


def engines_md():
    lines = ["# Story engines", "",
             "Generic drama engines to build an ad story on. Pick ONE engine per ad, then invent your own people, "
             "setting and evidence object. Two members on the same engine should still end up with different stories.",
             ""]
    for k, e in ENGINES.items():
        lines += [f"## {e['name']} (`{k}`)", f"- Core conflict: {e['core_conflict']}",
                  f"- Who wants what: {e['who_wants_what']}", f"- Typical turn: {e['typical_turn']}",
                  f"- How the product can drive the plot: {e['product_role']}",
                  f"- Hook idea types: {'; '.join(e['hook_types'])}",
                  f"- Signals in a story: {', '.join(e['keywords'][:8])}", ""]
    return "\n".join(lines)
