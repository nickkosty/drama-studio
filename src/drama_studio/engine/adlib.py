"""Competitor ad research: Meta Ad Library via ScrapeCreators (the member's own key), free fallbacks, ranking, boards.

Sources
  meta     ScrapeCreators Ad Library endpoints with the member's key (~1 credit per page of ~30 ads). Dry run first.
  tiktok   TikTok Creative Center top-ads + TikTok search URLs for the agent's own browser (no scraping).
  manual   the member pastes Ad Library links / URLs / exported JSON / copied Ad Library cards -> normalized.
No key: exact Meta Ad Library URLs for the agent's browser tools, then paste the results back as `manual`.

Search by BRAND (page name) first: a keyword search mostly returns one brand's own ads with 1 copy each, which says
little about what competitors scale. Keyword mode stays available as a secondary probe.

Ranking (Meta hides spend for commercial ads, so proof comes from what is public):
  days live   an ad still running after weeks is paying for itself
  copies      collation_count: how many ads share this creative + text (brands duplicate what scales)
  new and scaling  launched in the last 14 days with many copies: a fresh winner being pushed hard
  long-form   60 s+ video (drama format) gets a big bonus, 3 min+ more; dialogue / story signals in the text add more
  penalties   very short video (< 20 s: `short_promo`), static / sale graphics, sale copy (`% off`, holiday flash
              sales) and snapshots with no media (`no_media`) sink: a drama member learns nothing from them
Video length: the scrape's own fields when present, else the length Meta encodes in the video URL, else 'unknown'
(fetch_top measures it). The top of the board and fetch_top mix advertisers (round-robin across brands).
Every ad carries `why`: the points behind its score, in plain words.
"""
import base64, collections, datetime, hashlib, inspect, json, math, os, pathlib, re, struct, time, urllib.error, \
    urllib.parse, urllib.request

API = "https://api.scrapecreators.com"
EP_COMPANY_ADS = "/v1/facebook/adLibrary/company/ads"
EP_SEARCH_ADS = "/v1/facebook/adLibrary/search/ads"
EP_SEARCH_COMPANIES = "/v1/facebook/adLibrary/search/companies"
CREDITS_PER_PAGE = 1
ADS_PER_PAGE = 30
MAX_PAGES_CAP = 20          # hard cap per query, whatever max_pages says
DEFAULT_PAGES = 2
NEW_DAYS, NEW_COPIES = 14, 5
LONG_FORM_S = 60
VERY_LONG_S = 180
EPISODE_S = 600             # 10 min+: a full story episode
SHORT_PROMO_S = 20
MIX_TOP = 10                # the first N board rows mix advertisers
SOURCES = ("meta", "tiktok", "manual")
MODES = ("brand", "page_id", "keyword")   # brand (page/brand name) is the default
DEFAULT_MODE = "brand"
FORMATS = ("drama", "all")                 # drama (default): story/drama video ads only on the board
DEFAULT_FORMAT = "drama"
DRAMA_MIN_S = 60


class NoKey(Exception):
    pass


def slug(s):
    s = re.sub(r"[^a-z0-9]+", "-", str(s or "").lower()).strip("-")
    return s[:60] or "ads"


def _today(today=None):
    return today or datetime.date.today()


def _date(v):
    if isinstance(v, (int, float)) and v > 0:
        return datetime.date.fromtimestamp(v)
    if isinstance(v, str) and v.strip():
        s = re.sub(r"\s+", " ", v.strip().replace(".", "")).strip()
        if s.isdigit():
            return _date(int(s))
        try:
            return datetime.date.fromisoformat(s[:10])
        except ValueError:
            pass
        s2 = s.replace(",", "")
        for fmt in ("%b %d %Y", "%B %d %Y", "%d %b %Y", "%d %B %Y", "%m/%d/%Y"):
            try:
                return datetime.datetime.strptime(s2, fmt).date()
            except ValueError:
                continue
    return None


def ad_library_link(ad_id):
    return f"https://www.facebook.com/ads/library/?id={ad_id}"


# ---------------------------------------------------------------- free URLs (no key)

def meta_urls(query="", mode=DEFAULT_MODE, country="US", media_type="video", active=True):
    """Exact Meta Ad Library URLs for the agent's own browser tools."""
    q = str(query or "").strip()
    base = "https://www.facebook.com/ads/library/?"
    common = {"active_status": "active" if active else "all", "ad_type": "all", "country": (country or "US").upper()}
    if media_type and media_type.lower() != "all":
        common["media_type"] = media_type.lower()
    if mode == "page_id":
        p = {**common, "view_all_page_id": q, "search_type": "page"}
        return [{"what": f"every live ad of page {q}", "url": base + urllib.parse.urlencode(p)}]
    if mode == "brand":
        p = {**common, "q": q, "search_type": "keyword_exact_phrase"}
        return [{"what": f"ads mentioning \"{q}\" (exact phrase). Click the advertiser's name, then 'See all ads' for "
                         "their page", "url": base + urllib.parse.urlencode(p)}]
    p = {**common, "q": q, "search_type": "keyword_unordered", "sort_data[direction]": "desc",
         "sort_data[mode]": "relevancy_monthly_grouped"}
    return [{"what": f"live video ads for '{q}'", "url": base + urllib.parse.urlencode(p)}]


def tiktok_urls(query="", country="US"):
    q = urllib.parse.quote(str(query or "").strip())
    region = (country or "US").upper()
    return [
        {"what": "TikTok Creative Center top ads (sort by CTR / likes; filter by industry and region)",
         "url": f"https://ads.tiktok.com/business/creativecenter/inspiration/topads/pc/en?period=30&region={region}"
                + (f"&keyword={q}" if q else "")},
        {"what": "TikTok search (organic videos and Spark ads)", "url": f"https://www.tiktok.com/search/video?q={q}"},
        {"what": "TikTok search, story format", "url": f"https://www.tiktok.com/search/video?q={q}%20storytime"},
        {"what": "TikTok Ad Library (ads shown in the EU; search the advertiser or keyword)",
         "url": f"https://library.tiktok.com/ads?region=all&adv_name={q}&sort_type=last_shown_date,desc"},
    ]


def fallback(queries, mode=DEFAULT_MODE, country="US", media_type="video"):
    urls = [u for q in queries for u in (meta_urls(q.get("q"), q.get("mode") or mode, country, media_type)
                                         if isinstance(q, dict) else meta_urls(q, mode, country, media_type))]
    return {"urls": urls, "how": [
        "Open each url with your own browser tool (the member's logged-in browser works best).",
        "For each promising video ad copy: the ad's Library ID or 'See ad details' link, the advertiser, the "
        "'Started running on <date>' line, the 'N ads use this creative and text' line, and the ad text.",
        "Paste it all back: scrape_ads source=manual pasted=<what you copied> (links, card text or JSON all work). "
        "It is normalized and ranked the same way as the paid source."]}


# ---------------------------------------------------------------- ScrapeCreators (paid, member's key)

def plan(queries, mode=DEFAULT_MODE, country="US", pages=DEFAULT_PAGES, max_pages=DEFAULT_PAGES, media_type="VIDEO",
         active=True):
    """One request per query (a query may be {"q", "mode"} to override the mode, e.g. a saved page_id).
    Cost = pages x queries. brand mode = the Ad Library keyword search for the brand name (every page that runs the
    brand's ads, persona pages too), filtered to the brand afterwards (brand_filter)."""
    pages = max(1, min(int(pages or 1), int(max_pages or 1), MAX_PAGES_CAP))
    reqs = []
    for q in queries:
        md = mode
        if isinstance(q, dict):
            q, md = q.get("q"), (q.get("mode") or mode)
        if md == "page_id":
            ep, p = EP_COMPANY_ADS, {"pageId": q}
        elif md == "brand":
            # brands run story ads from persona pages: search every ad that mentions the brand, then keep the ones
            # that land on the brand's own domain / page (brand_filter); the page ids found are saved for later
            ep, p = EP_SEARCH_ADS, {"query": q}
        else:
            ep, p = EP_SEARCH_ADS, {"query": q, "search_type": "keyword_unordered"}
        p.update(country=(country or "US").upper(), status="ACTIVE" if active else "ALL")
        if media_type and media_type.upper() != "ALL":
            p["media_type"] = media_type.upper()
        reqs.append({"endpoint": ep, "params": p, "pages": pages, "mode": md})
    n = sum(r["pages"] for r in reqs)
    return {"requests": reqs, "max_requests": n, "est_credits": n * CREDITS_PER_PAGE, "est_ads": n * ADS_PER_PAGE,
            "pricing": f"~{CREDITS_PER_PAGE} ScrapeCreators credit per page of ~{ADS_PER_PAGE} ads (stops early when "
                       "a query runs out of ads)",
            "pages_per_query": pages, "cap": MAX_PAGES_CAP}


def _http_get(key, path, params, timeout=120):
    if os.environ.get("DRAMA_STUDIO_OFFLINE") == "1":
        raise RuntimeError("offline mode (DRAMA_STUDIO_OFFLINE=1): no network")
    u = API + path + "?" + urllib.parse.urlencode(params)
    r = urllib.request.Request(u, headers={"x-api-key": key, "User-Agent": "drama-studio"})
    try:
        return json.loads(urllib.request.urlopen(r, timeout=timeout).read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"ScrapeCreators HTTP {e.code} on {path}") from None


def pull(key, pl, raw_dir=None, fetch=None, pause=0.8):
    """Run a plan. fetch(key, path, params) -> dict (injectable for tests). Raw pages saved to raw_dir."""
    if not str(key or "").strip():
        raise NoKey("no ScrapeCreators key")
    fetch = fetch or _http_get
    out, calls, charged, errors = [], 0, 0, []
    raw = pathlib.Path(raw_dir) if raw_dir else None
    if raw:
        raw.mkdir(parents=True, exist_ok=True)
    for qi, r in enumerate(pl["requests"]):
        cursor = None
        for pg in range(r["pages"]):
            p = dict(r["params"])
            if cursor:
                p["cursor"] = cursor
            try:
                d = fetch(key, r["endpoint"], p)
            except Exception as e:  # noqa: BLE001 - one bad query never kills the rest
                errors.append(f"{r['params'].get('query') or r['params'].get('pageId') or r['params'].get('companyName')}"
                              f" page {pg}: {str(e).replace(key, '***')[:200]}")
                break
            calls += 1
            charged += int(d.get("credits_charged") or CREDITS_PER_PAGE)
            if raw:
                (raw / f"q{qi}_page{pg}.json").write_text(json.dumps(d))
            res = d.get("results") or d.get("searchResults") or []
            label = r["params"].get("query") or r["params"].get("pageId") or r["params"].get("companyName") or ""
            out += [{**a, "_query": label} for a in res if isinstance(a, dict)]
            cursor = d.get("cursor")
            if not cursor or not res:
                break
            if pause:
                time.sleep(pause)
    return {"raw": out, "calls": calls, "credits_charged": charged, "errors": errors}


# ---------------------------------------------------------------- normalize

def _txt(x):
    return (x or {}).get("text", "") if isinstance(x, dict) else (x or "")


_VID_KEYS = ("video_hd_url", "video_sd_url", "watermarked_video_hd_url", "watermarked_video_sd_url", "video_url")
_DUR_KEYS = ("duration_s", "video_duration", "video_length", "duration", "length", "length_s")


def _vid_url(v):
    return next((v.get(k) for k in _VID_KEYS if isinstance(v, dict) and v.get(k)), None)


def duration_from_url(url):
    """Meta video URLs carry an `_nc_vs` blob (base64 thrift) whose 0x17-tagged field is the length as a big-endian
    double. Best effort: None when absent or implausible."""
    try:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(str(url or "")).query)
        v = (q.get("_nc_vs") or [None])[0]
        if not v:
            return None
        b = base64.urlsafe_b64decode(v + "=" * (-len(v) % 4))
    except (ValueError, TypeError):
        return None
    for m in re.finditer(rb"\x17", b):
        chunk = b[m.end():m.end() + 8]
        if len(chunk) == 8:
            d = struct.unpack(">d", chunk)[0]
            if 0.5 <= d <= 4 * 3600:
                return round(d, 2)
    return None


def _num(v):
    try:
        f = float(v)
        return f if f > 0 else None
    except (TypeError, ValueError):
        return None


def normalize_one(a, today=None, source="meta", query=""):
    """One ScrapeCreators / Ad Library ad (snapshot shape) -> flat row."""
    s = a.get("snapshot") or {}
    cards = s.get("cards") or []
    vids = [v for v in (s.get("videos") or []) if _vid_url(v)] + [c for c in cards if _vid_url(c)] + \
        [v for v in (s.get("extra_videos") or []) if _vid_url(v)]
    imgs = s.get("images") or [c for c in cards if c.get("original_image_url") or c.get("resized_image_url")] or \
        [x for x in (s.get("extra_images") or []) if isinstance(x, dict) and (x.get("original_image_url") or
                                                                              x.get("resized_image_url"))]
    v = vids[0] if vids else {}
    vurl = _vid_url(v) or a.get("video_url")
    aid = str(a.get("ad_archive_id") or a.get("id") or "")
    sd = _date(a.get("start_date"))
    ed = _date(a.get("end_date"))
    t = _today(today)
    active = a.get("is_active")
    last = t if active is not False or not ed else min(ed, t)
    plats = a.get("publisher_platform") or a.get("publisher_platforms") or []
    if isinstance(plats, str):
        plats = [plats]
    body = _txt(s.get("body")) or (cards[0].get("body") if cards else "") or ""
    link = s.get("link_url") or (cards[0].get("link_url") if cards else "") or ""
    fmt = str(s.get("display_format") or "").lower()
    media = "video" if vurl else ("image" if imgs else fmt or None)
    no_media = not vurl and not imgs
    dur, dsrc = None, None
    for src_d in (a, v, s):
        for k in _DUR_KEYS:
            if isinstance(src_d, dict) and _num(src_d.get(k)):
                dur, dsrc = _num(src_d.get(k)), "scrape"
                break
        if dur:
            break
    if not dur and vurl:
        dur = duration_from_url(vurl)
        dsrc = "video url" if dur else None
    row = {"id": aid, "source": source, "query": query,
           "page": a.get("page_name") or s.get("page_name") or "", "page_id": str(a.get("page_id") or s.get("page_id") or ""),
           "start": sd.isoformat() if sd else None, "days_live": (last - sd).days if sd else None,
           "active": active if isinstance(active, bool) else None,
           "copies": int(a.get("collation_count") or 1), "collation_id": str(a.get("collation_id") or "") or None,
           "platforms": [str(p).lower() for p in plats], "media": media, "display_format": s.get("display_format"),
           "video_url": vurl,
           "thumbnail": (v.get("video_preview_image_url") if v else None) or
                        ((imgs[0].get("original_image_url") or imgs[0].get("resized_image_url")) if imgs else None),
           "duration_s": dur, "duration_source": dsrc,
           "title": s.get("title") or (cards[0].get("title") if cards else "") or "",
           "body": body.strip(), "cta": s.get("cta_text") or (cards[0].get("cta_text") if cards else "") or "",
           "landing_url": link, "ad_library_url": ad_library_link(aid) if aid.isdigit() else a.get("url"),
           "cards": len(cards)}
    if no_media:
        row["no_media"] = True
    return row


def normalize(raw, today=None, source="meta", query=""):
    rows, seen = [], set()
    for a in raw or []:
        r = normalize_one(a, today, source, a.get("_query", query))
        if not r["id"] or r["id"] in seen:
            continue
        seen.add(r["id"])
        rows.append(r)
    return rows


def _host(u):
    h = (urllib.parse.urlparse(str(u or "")).hostname or "").lower().removeprefix("www.")
    parts = h.split(".")
    return ".".join(parts[-3:]) if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in ("co", "com") else \
        ".".join(parts[-2:])


def _key(s):
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower().replace("\u2019", "'").replace("'s", "s"))


def parse_brand(b):
    """'Avera (avera-paris.com)' / {"name", "domain"|"domains", "page_ids"} -> (name, [domains], [page_ids])."""
    if isinstance(b, dict):
        doms = b.get("domains") or ([b["domain"]] if b.get("domain") else [])
        pids = b.get("page_ids") or ([b["page_id"]] if b.get("page_id") else [])
        return str(b.get("name") or "").strip(), [_host("https://" + d) for d in doms if d], [str(x) for x in pids if x]
    m = re.match(r"^\s*(.+?)\s*\(([^)]+\.[a-z]{2,})\)\s*$", str(b or ""))
    if m:
        return m.group(1).strip(), [_host("https://" + m.group(2).strip())], []
    return str(b or "").strip(), [], []


def brand_filter(rows, brand, domains=None, page_ids=None):
    """Rows of a brand-name search -> only the brand's own ads: the page name is the brand, the ad lands on the
    brand's domain (given, or learned: the busiest landing domain whose name contains the brand), or the page id is
    known. Returns (kept, {"page_ids", "domains", "pages"})."""
    k = _key(brand)
    doms = {d for d in (domains or []) if d}
    pids = {str(x) for x in page_ids or []}
    if not doms and k:
        c = collections.Counter(_host(r.get("landing_url")) for r in rows
                                if k in _key(_host(r.get("landing_url")).split(".")[0]))
        c.pop("", None)
        if c:
            top = c.most_common(1)[0][1]
            doms = {d for d, n in c.items() if n >= max(1, top / 4)}
    own_pages = {str(r.get("page_id")) for r in rows if _host(r.get("landing_url")) in doms or
                 (k and _key(r.get("page")) == k)}
    own_pages.discard("")
    kept = []
    for r in rows:
        pk, host = _key(r.get("page")), _host(r.get("landing_url"))
        if host in doms or str(r.get("page_id")) in pids | own_pages or (k and not doms and pk.startswith(k)):
            kept.append(r)
    pages = collections.Counter((r.get("page") or "", str(r.get("page_id") or "")) for r in kept)
    return kept, {"page_ids": [p for (_, p), _ in pages.most_common() if p], "domains": sorted(doms),
                  "pages": [{"page": n, "page_id": p, "ads": c} for (n, p), c in pages.most_common(10)]}


def brand_alternates(name, domains=()):
    """Other spellings worth trying when a brand search finds no pages: no apostrophe / possessive, joined words,
    the domain's name."""
    n = str(name or "").strip()
    alts = [n.replace("'", "").replace("\u2019", ""), re.sub(r"['\u2019]s\b", "", n), re.sub(r"\s+", "", n),
            re.sub(r"[^A-Za-z0-9 ]+", " ", n).strip()]
    alts += [d.split(".")[0].replace("-", " ") for d in domains or []]
    seen = {n.lower()}
    out = []
    for x in alts:
        x = re.sub(r"\s+", " ", x).strip()
        if x and x.lower() not in seen:
            seen.add(x.lower())
            out.append(x)
    return out[:4]


def brand_hint(name, ads_returned=0, domains=()):
    alts = brand_alternates(name, domains)
    return (f"no pages found for '{name}' ({ads_returned} ads came back, none on the brand's own pages/domain). Try: "
            + (f"alternate spellings ({', '.join(repr(a) for a in alts)}); " if alts else "")
            + "its Facebook page id (competitors action=save brands=[{name, page_id}] or scrape_ads mode=page_id "
            "query=<id>); or paste Ad Library links of its ads (scrape_ads source=manual pasted=...).")


def story_signals(text):
    return len(STORY.findall(text or "")) + len(EPISODE.findall(text or ""))


def pitch_signals(text):
    """Sales-pitch / health-benefit phrases ('Looking to...', 'take control of', 'support healthy blood sugar')."""
    return len(PITCH.findall(text or ""))


def is_pitch_copy(text):
    """Pitch-only copy: pitch phrases and no (or far fewer) story signals."""
    st, pt = story_signals(text), pitch_signals(text)
    return bool(pt) and (st == 0 or pt >= 3 and pt > 2 * st)


def drama_class(r):
    """-> (class, reason). class: drama (a story/drama video ad: long enough AND story signals), candidate (maybe:
    fetch_top measures + reads the transcript), advertorial (long, but the copy is a pitch: 'Looking to...', health
    benefits, no dialogue / narrative), promo (short promo, sale graphic, static, no media: filtered out in
    format=drama). Length alone never makes a drama ad."""
    fc = r.get("format_checked")
    if isinstance(fc, dict) and fc.get("class"):
        return fc["class"], fc.get("reason", "")
    if r.get("no_media"):
        return "promo", "no video in the scrape"
    if r.get("media") not in ("video", None):
        return "promo", f"static {r.get('media')} ad"
    dur = _dur(r)
    text = f"{r.get('title') or ''}\n{r.get('body') or ''}"
    st, pitch = story_signals(text), is_pitch_copy(text)
    if dur is not None and dur < DRAMA_MIN_S:
        return "promo", f"short video ({dur:.0f} s): a promo, not a story"
    ln = f"{dur:.0f} s" if dur is not None else "length unknown"
    if pitch:
        return "advertorial", (f"{ln}, but the copy is a pitch (" + ", ".join(sorted({m.group(0).lower() for m in
                               PITCH.finditer(text)})[:3]) + "), no story in the text: fetch_top reads the transcript "
                               "only if slots are left")
    if st:
        return ("drama", f"{ln} with story signals in the text") if dur is not None else (
            "candidate", "length unknown (story signals in the text): fetch_top measures it")
    return "candidate", (f"{ln}, no story signals in the text: fetch_top checks the transcript" if dur is not None
                         else "length unknown: fetch_top measures it and reads the transcript")


CLASS_ORDER = {"drama": 0, "candidate": 1, "advertorial": 2, "promo": 3}


def _tier(r):
    d = _dur(r)
    return 3 if d and d >= EPISODE_S else 2 if d and d >= VERY_LONG_S else 1 if d and d >= DRAMA_MIN_S else 0


def verify_drama(res, row=None):
    """After fetch_top measured + transcribed an ad: (is_drama, reason). Too short = not drama; with a transcript,
    narrative / dialogue signals are needed; without one, length decides (marked unverified)."""
    st = (res or {}).get("stats") or {}
    dur = st.get("total_s") or st.get("duration_s")
    if dur and dur < DRAMA_MIN_S:
        return False, f"measured {dur:.0f} s: too short for a drama ad"
    text = (res or {}).get("transcript_text") or ""
    if text.strip():
        v = transcript_kind(text)
        if v["kind"] == "story":
            return True, f"measured {dur or '?'} s; {v['why']}"
        return False, f"measured {dur or '?'} s; {v['why']}"
    return True, f"measured {dur or '?'} s (no transcript: length only, unverified)"


NARRATIVE = re.compile(r"\b(?:i|we|he|she|they)\s+(?:was|were|had|did|found|told|said|asked|walked|came|went|saw|"
                       r"looked|knew|thought|felt|left|got|took|met|called|turned|stood|sat|married|lost|kept)\b|"
                       r"\b(?:my|his|her|our) (?:husband|wife|mom|mother|dad|father|daughter|son|sister|brother|"
                       r"boyfriend|girlfriend|ex|boss|neighbou?r|best friend|grandma|grandmother|fianc[eé]e?|"
                       r"mother-in-law|family)\b|\b(?:years ago|that night|that day|the next morning|when i was|"
                       r"i remember|let me back up|my name is)\b", re.I)


def transcript_kind(text):
    """Narrative / dialogue vs single-speaker pitch, from a transcript -> {kind: story|pitch|unclear, why, ...}.
    Story: people act and talk (past-tense narrative, he/she, relationships, back-and-forth questions). Pitch: one
    voice selling to 'you' (benefits, 'Looking to', 'order now')."""
    t = text or ""
    words = max(len(t.split()), 1)
    narr = len(NARRATIVE.findall(t)) + story_signals(t)
    third = len(re.findall(r"\b(?:he|she|his|him|her|they|them)\b", t, re.I))
    you = len(re.findall(r"\b(?:you|your|yours)\b", t, re.I))
    q = t.count("?")
    pitch = pitch_signals(t)
    story_pts = narr + third / 15 + q / 3
    pitch_pts = 2 * pitch + you / 12
    out = {"words": words, "narrative": narr, "third_person": third, "you": you, "questions": q, "pitch": pitch}
    if words < 80:
        return {**out, "kind": "unclear", "why": f"only {words} words in the transcript: too little to tell"}
    if story_pts >= 4 and story_pts >= 1.5 * pitch_pts:
        return {**out, "kind": "story", "why": f"narrative / dialogue in the transcript ({narr} narrative markers, "
                f"{third} he/she, {q} questions vs {pitch} pitch phrases)"}
    return {**out, "kind": "pitch", "why": f"the transcript reads like a single-speaker pitch ({pitch} pitch "
            f"phrases, {you} you/your vs {narr} narrative markers): advertorial, not a drama ad"}


# ---------------------------------------------------------------- manual paste

_URL = re.compile(r"https?://[^\s<>\"')\]|,]+")
_STARTED = re.compile(r"started running on\s+([A-Z][a-z]{2,8}\.? \d{1,2},? \d{4}|\d{1,2} [A-Z][a-z]{2,8} \d{4}|"
                      r"\d{4}-\d{2}-\d{2})", re.I)
_COPIES = re.compile(r"(\d+)\s+ads?\s+use\s+this\s+creative|(\d+)\s*(?:copies|variants|versions|ads)\b", re.I)
_DAYS = re.compile(r"(\d+)\s*(?:d\b|days?\b)", re.I)
_LIBID = re.compile(r"(?:library id|ad id)[:#\s]+(\d{3,20})", re.I)
_DUR = re.compile(r"(\d+(?::\d{2})?)\s*(?:s\b|sec|seconds|min\b)", re.I)


def _manual_row(chunk, today=None):
    t = _today(today)
    urls = _URL.findall(chunk)
    aid = None
    for u in urls:
        m = re.search(r"[?&]id=(\d{3,20})", u)
        if m:
            aid = m.group(1)
            break
    if not aid:
        m = _LIBID.search(chunk)
        aid = m.group(1) if m else None
    other = [u for u in urls if "facebook.com/ads/library" not in u]
    video = next((u for u in other if re.search(r"\.(mp4|mov|webm)(\?|$)|tiktok\.com|youtu|instagram\.com|"
                                                 r"facebook\.com/.*/videos|fb\.watch", u)), None)
    landing = next((u for u in other if u != video), "")
    if not aid and not video and not urls:
        return None
    rid = aid or ("u" + hashlib.sha1((video or urls[0]).encode()).hexdigest()[:10])
    sd = None
    m = _STARTED.search(chunk)
    if m:
        sd = _date(m.group(1))
    days = (t - sd).days if sd else None
    if days is None:
        md = _DAYS.search(_URL.sub(" ", chunk))
        days = int(md.group(1)) if md else None
    mc = _COPIES.search(_URL.sub(" ", chunk))
    copies = int(mc.group(1) or mc.group(2)) if mc else 1
    dur = None
    mdur = _DUR.search(_URL.sub(" ", chunk))
    if mdur:
        v = mdur.group(1)
        dur = (int(v.split(":")[0]) * 60 + int(v.split(":")[1])) if ":" in v else int(v) * (
            60 if "min" in mdur.group(0).lower() else 1)
    keep = [ln for ln in _URL.sub(" ", chunk).splitlines()
            if not re.match(r"^\s*(library id|ad id|page|advertiser|brand)\s*[:=]", ln, re.I)
            and not re.search(r"ads? use this creative|started running on", ln, re.I)]
    text = re.sub(r"\s+", " ", " ".join(keep)).strip(" |-:")
    page = ""
    mp = re.search(r"(?:page|advertiser|brand)\s*[:=]\s*([^|\n]{2,60})", chunk, re.I)
    if mp:
        page = mp.group(1).strip()
    return {"id": rid, "source": "manual", "query": "", "page": page, "page_id": "",
            "start": sd.isoformat() if sd else None, "days_live": days, "active": None, "copies": copies,
            "collation_id": None, "platforms": [], "media": "video" if video else None, "display_format": None,
            "video_url": video, "thumbnail": None, "duration_s": dur, "title": "", "body": text[:600], "cta": "",
            "landing_url": landing, "ad_library_url": ad_library_link(aid) if aid else (video or urls[0] if urls else None),
            "cards": 0}


def _flat_row(d, today=None):
    """A row someone already flattened (our own ads.json, a spreadsheet export)."""
    g = lambda *ks: next((d[k] for k in ks if d.get(k) not in (None, "")), None)  # noqa: E731
    aid = str(g("id", "ad_id", "ad_archive_id", "library_id") or "")
    url = g("ad_library_url", "link", "url")
    if not aid and url:
        m = re.search(r"[?&]id=(\d{3,20})", str(url))
        aid = m.group(1) if m else "u" + hashlib.sha1(str(url).encode()).hexdigest()[:10]
    if not aid:
        return None
    sd = _date(g("start", "start_date", "started"))
    days = g("days_live", "days", "days_active")
    if days is None and sd:
        days = (_today(today) - sd).days
    vid = g("video_url", "video", "video_hd")
    return {"id": aid, "source": d.get("source") or "manual", "query": d.get("query", ""), "page": g("page", "page_name",
            "brand", "advertiser") or "", "page_id": str(g("page_id") or ""), "start": sd.isoformat() if sd else None,
            "days_live": int(float(days)) if days is not None else None, "active": d.get("active"),
            "copies": int(float(g("copies", "collation_count", "variants") or 1)), "collation_id": g("collation_id"),
            "platforms": d.get("platforms") or [], "media": g("media") or ("video" if vid else None),
            "display_format": d.get("display_format"), "video_url": vid, "thumbnail": g("thumbnail", "thumb", "preview"),
            "duration_s": g("duration_s", "duration", "dur"), "title": g("title") or "", "body": g("body", "text") or "",
            "cta": g("cta") or "", "landing_url": g("landing_url", "link_url") or "",
            "ad_library_url": url if url else (ad_library_link(aid) if aid.isdigit() else None), "cards": d.get("cards", 0)}


def parse_manual(pasted, today=None):
    """Ad Library links, copied Ad Library cards, URLs, or JSON (ScrapeCreators shape, a list, or our ads.json)."""
    if isinstance(pasted, (list, dict)):
        data = pasted
    else:
        s = str(pasted or "").strip()
        if not s:
            raise ValueError("pasted is empty: paste Ad Library links, copied ad cards, video URLs or exported JSON")
        try:
            data = json.loads(s)
        except ValueError:
            data = None
    if data is not None:
        if isinstance(data, dict):
            items = data.get("results") or data.get("searchResults") or data.get("ads") or (
                [data] if ("snapshot" in data or "ad_archive_id" in data) else [])
        else:
            items = data
        rows = []
        for it in items if isinstance(items, list) else []:
            if not isinstance(it, dict):
                continue
            if "snapshot" in it or "ad_archive_id" in it:
                r = normalize_one(it, today, "manual")
            else:
                r = _flat_row(it, today)
            if r:
                r["source"] = "manual"
                rows.append(r)
        return _dedupe_ids(rows)
    # text: one ad per blank-line block, or one per line when every line has a URL
    s = str(pasted)
    lines = [x for x in s.splitlines() if x.strip()]
    if lines and all(_URL.search(x) for x in lines):
        chunks = lines
    else:
        chunks = [c for c in re.split(r"(?m)\n\s*\n|^-{3,}\s*$", s) if c.strip()]
    return _dedupe_ids([r for r in (_manual_row(c, today) for c in chunks) if r])


def _dedupe_ids(rows):
    seen, out = set(), []
    for r in rows:
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        out.append(r)
    return out


# ---------------------------------------------------------------- rank

PROMO = re.compile(r"\b(?:\d{1,2}\s?%\s*off|\d{1,2}\s?%|half off|flash sale|sale|black friday|cyber monday|"
                   r"st\.?\s*patrick'?s|st\.?\s*paddy'?s|prime day|labor day|memorial day sale|limited[- ]time offer|"
                   r"final warning|last day|ends (?:tonight|today|at midnight)|lock it in|instead of \$|coupon|promo code|"
                   r"discount)\b", re.I)
STORY = re.compile(r"(?:[\"“][^\"”]{3,120}[\"”]|\b(?:i|he|she|they) (?:said|told|asked|whispered|screamed|yelled|"
                   r"admitted|confessed)\b|\bmy (?:husband|wife|mom|mother|dad|father|daughter|son|sister|brother|"
                   r"boyfriend|girlfriend|mother-in-law|ex|boss|neighbor|best friend|grandma|grandmother)\b|"
                   r"\b(?:years ago|that night|the day (?:i|he|she)|when i was|i never told|i found out|dear friends?|"
                   r"i came home|i was \d+|i remember|i'll never forget)\b)", re.I)


EPISODE = re.compile(r"\b(?:part \d+|episode \d+|ep\.? ?\d+|pt\.? ?\d+|chapter \d+|to be continued)\b", re.I)
PITCH = re.compile(r"\b(?:looking to|looking for (?:a|an) (?:natural|easy|simple)|take control of|introducing|"
                   r"experience the power|discover (?:the|how)|support(?:s|ing)? (?:healthy|your|natural|normal)|"
                   r"feeling (?:bloated|puffy|tired|sluggish|run-down|stressed)|blood sugar|blood pressure|"
                   r"heart health|cholesterol|circulation|immune (?:system|support|health)|inflammation|bloat(?:ed|ing)?|"
                   r"metabolism|metabolic|detox\w*|lymphatic|weight loss|lose weight|energy levels|gut health|"
                   r"digestion|softgels?|capsules?|gummies|supplements?|formula(?:ted)?|clinically|"
                   r"doctor[- ](?:formulated|recommended)|key ingredients?|powered by|order (?:now|today|yours)|"
                   r"shop now|get yours|try it (?:today|risk[- ]free)|money[- ]back guarantee|risk[- ]free|"
                   r"waking up with|stiff joints?|joint (?:pain|relief)|low energy|aches and pains|"
                   r"feels? (?:ten|\d+) years (?:older|younger)|science[- ]backed|fast[- ]acting|"
                   r"naturally\b(?=[?!]))\b", re.I)


def _dur(ad):
    try:
        d = ad.get("duration_s")
        if d not in (None, "") and float(d) > 0:
            return float(d)
    except (TypeError, ValueError):
        pass
    return duration_from_url(ad.get("video_url")) if ad.get("video_url") else None


def score(ad, drama=True):
    """Transparent proof score. Returns (score, why[], flags[]). For drama research (drama=True) the FORMAT counts
    too: long story videos rise, short promos / sale graphics / media-less snapshots sink."""
    why, flags, pts = [], [], 0.0
    d = ad.get("days_live")
    c = max(int(ad.get("copies") or 1), 1)
    if d is not None:
        dp = round(min(d, 180) / 3, 1)
        pts += dp
        why.append(f"live {d} days: +{dp:g} (1 pt per 3 days, max 60)")
    else:
        why.append("start date unknown: +0 for days live")
    cp = round(min(20 * math.log2(c), 80), 1)
    pts += cp
    why.append(f"{c} {'copy' if c == 1 else 'copies'} of this creative: +{cp:g} (20 pts per doubling, max 80)"
               + (" - the brand duplicated it into more ad sets, a scaling signal" if c >= 3 else ""))
    if d is not None and d <= NEW_DAYS and c >= NEW_COPIES:
        pts += 25
        flags.append("new_and_scaling")
        why.append(f"NEW AND SCALING: launched {d} days ago and already {c} copies: +25")
    dur = _dur(ad)
    media = ad.get("media")
    text = f"{ad.get('title') or ''}\n{ad.get('body') or ''}"
    if drama:
        if ad.get("no_media"):
            pts -= 40
            flags.append("no_media")
            why.append("no video or image in the scrape (text-only snapshot): -40, can't be fetched; open the Ad "
                       "Library link to see it")
        elif media not in ("video", None):
            pts -= 30
            flags.append("static")
            why.append(f"{media} ad (static, not video): -30 (drama needs video)")
        if media in ("video", None) and not ad.get("no_media"):
            if dur is not None and dur < SHORT_PROMO_S:
                pts -= 40
                flags.append("short_promo")
                why.append(f"very short video ({dur:.0f} s): -40, a promo clip, not a story")
            elif dur is not None and dur >= EPISODE_S:
                pts += 55
                flags.append("long_form")
                why.append(f"full story-episode length ({dur:.0f} s, 10 min+): +55 (drama format)")
            elif dur is not None and dur >= VERY_LONG_S:
                pts += 45
                flags.append("long_form")
                why.append(f"long-form story length ({dur:.0f} s, 3 min+): +45 (drama format)")
            elif dur is not None and dur >= LONG_FORM_S:
                pts += 25
                flags.append("long_form")
                why.append(f"long-form video ({dur:.0f} s, 60 s+): +25 (drama format)")
            elif dur is not None and dur >= 45:
                pts += 10
                why.append(f"mid-length video ({dur:.0f} s): +10")
            elif dur is None and media == "video":
                flags.append("length_unknown")
                why.append("video length unknown: fetch_top measures it (+25 at 60 s, +45 at 3 min; -40 under 20 s)")
        promo = sorted({m.group(0).lower() for m in PROMO.finditer(text)})
        if promo:
            pts -= 15
            flags.append("promo_copy")
            why.append(f"sale / promo copy ({', '.join(promo[:3])}): -15")
        if is_pitch_copy(text):
            pts -= 15
            flags.append("pitch_copy")
            why.append("pitch / health-benefit copy with no story in the text: -15 (an advertorial, not a drama "
                       "ad, unless the transcript shows a story)")
        story = len(STORY.findall(text))
        if story:
            sp = min(story * 4, 20)
            pts += sp
            flags.append("story_signals")
            why.append(f"dialogue / story signals in the text ({story}): +{sp}")
    elif media not in ("video", None):
        why.append(f"{media} ad (not video): kept, but drama needs video")
    if d is not None and d >= 60 and media == "video" and "short_promo" not in flags and not ad.get("no_media"):
        flags.append("proven_long_runner")
    return round(pts, 1), why, flags


def _brand(r):
    """The BRAND an ad belongs to (brands run ads from many persona pages): the tagged brand, else the page."""
    return _norm(r.get("brand") or r.get("page") or r.get("page_id") or r.get("query") or "?")


def brand_map(competitors_doc):
    """research/competitors.json -> {"page_ids": {page_id: brand}, "domains": {domain: brand}, "names": {norm: brand}}."""
    m = {"page_ids": {}, "domains": {}, "names": {}}
    for b in (competitors_doc or {}).get("brands", []) if isinstance(competitors_doc, dict) else []:
        name, doms, pids = parse_brand(b)
        if not name:
            continue
        m["names"][_norm(name)] = name
        for p in pids + ([str(b["page_id"])] if isinstance(b, dict) and b.get("page_id") else []):
            m["page_ids"][str(p)] = name
        for d in doms:
            m["domains"][d] = name
    return m


def tag_brands(rows, competitors_doc=None, mode=""):
    """Set r["brand"] on every row: competitors.json page id / landing domain first, then the brand query the row came
    from (brand mode), then the page name. Grouping by brand keeps one brand's persona pages from filling the mix."""
    m = brand_map(competitors_doc)
    out = []
    for r in rows:
        b = (m["page_ids"].get(str(r.get("page_id") or "")) or m["domains"].get(_host(r.get("landing_url")))
             or m["names"].get(_norm(r.get("brand")))
             or (r.get("brand") if r.get("brand") else None)
             or (m["names"].get(_norm(r.get("query"))) or (r.get("query") if mode == "brand" and r.get("query") else None))
             or r.get("page"))
        out.append({**r, "brand": b} if b else r)
    return out


def mix_brands(rows, n=MIX_TOP):
    """The first n rows mix advertisers round-robin (each brand's best, then each brand's second best...), brands in
    the order of their best row. One brand: unchanged order."""
    brands = list(dict.fromkeys(_brand(r) for r in rows))
    if len(brands) < 2 or n <= 0:
        return list(rows)
    queues = {b: [r for r in rows if _brand(r) == b] for b in brands}
    top = []
    while len(top) < n and any(queues.values()):
        for b in brands:
            if queues[b] and len(top) < n:
                top.append(queues[b].pop(0))
    ids = {id(r) for r in top}
    return top + [r for r in rows if id(r) not in ids]


def rank(rows, drama=True, video_only=False, mix_top=MIX_TOP, fmt="all"):
    """Score, collapse copies of the same creative (collation_id) to the best row, sort high to low, mix advertisers
    in the top rows. fmt=drama: drama ads first (3 min+ first), then candidates (length unknown), promos last."""
    best = {}
    for r in rows:
        if video_only and r.get("media") not in ("video", None):
            continue
        if not r.get("duration_s") and r.get("video_url") and duration_from_url(r["video_url"]):
            r = {**r, "duration_s": duration_from_url(r["video_url"]), "duration_source": "video url"}  # older boards
        sc, why, flags = score(r, drama)
        r = {**r, "score": sc, "why": why, "flags": flags}
        r["format_class"], r["format_reason"] = drama_class(r)
        k = r.get("collation_id") or r["id"]
        if k not in best or sc > best[k]["score"]:
            r["variants_seen"] = (best[k].get("variants_seen", 1) + 1) if k in best else 1
            best[k] = r
        else:
            best[k]["variants_seen"] = best[k].get("variants_seen", 1) + 1
    if fmt == "drama":
        out = []
        for cl in ("drama", "candidate", "advertorial", "promo"):
            part = sorted((r for r in best.values() if r["format_class"] == cl),
                          key=lambda r: (-_tier(r) if cl in ("drama", "advertorial") else 0, -r["score"], -(r.get("days_live") or 0)))
            out += mix_brands(part, mix_top) if cl != "promo" else part
    else:
        out = sorted(best.values(), key=lambda r: (-r["score"], -(r.get("days_live") or 0)))
        out = mix_brands(out, mix_top)
    for i, r in enumerate(out, 1):
        r["rank"] = i
    return out


# ---------------------------------------------------------------- save + board

def save(rows, research_dir, source, name, meta=None, top=15, fmt=None):
    """Merge into research/ads/<source>/<slug>/ads.json (every row kept, each with format_class) + board.md.
    fmt=drama: the board lists drama ads first, then candidates, and only counts the promos it filtered out."""
    d = pathlib.Path(research_dir) / "ads" / source / slug(name)
    d.mkdir(parents=True, exist_ok=True)
    prev = []
    f = d / "ads.json"
    if f.is_file():
        try:
            prev = json.loads(f.read_text()).get("ads", [])
        except ValueError:
            prev = []
    if fmt is None:
        try:
            fmt = json.loads(f.read_text()).get("format") or "all"
        except (OSError, ValueError):
            fmt = "all"
    merged = {r["id"]: r for r in prev}
    for r in rows:
        merged[r["id"]] = {**merged.get(r["id"], {}), **r}
    ranked = rank(list(merged.values()), fmt=fmt)
    counts = dict(collections.Counter(r["format_class"] for r in ranked))
    doc = {"source": source, "name": name, "updated": datetime.date.today().isoformat(), "count": len(ranked),
           "format": fmt, "format_counts": counts, "meta": meta or {}, "ads": ranked}
    f.write_text(json.dumps(doc, indent=1))
    (d / "board.md").write_text(board_md(ranked, f"{source}: {name}", top, fmt), encoding="utf-8")
    (pathlib.Path(research_dir) / "ads" / "last_board.json").write_text(json.dumps(
        {"source": source, "name": name, "slug": slug(name), "ads_json": str(f)}))
    return {"dir": str(d), "ads_json": str(f), "board_md": str(d / "board.md"), "count": len(ranked)}


def shown(rows, fmt):
    """Rows the board shows: format=drama hides promos."""
    return [r for r in rows if fmt != "drama" or r.get("format_class", drama_class(r)[0]) != "promo"]


def last_board(research_dir, source=""):
    """The board saved most recently (any source, or `source`): its ads.json path, or None."""
    root = pathlib.Path(research_dir) / "ads"
    try:
        lb = json.loads((root / "last_board.json").read_text())
        f = root / lb["source"] / lb["slug"] / "ads.json"
        if f.is_file() and (not source or lb["source"] == source):
            return f
    except (OSError, ValueError, KeyError):
        pass
    cands = sorted((f for f in root.glob(f"{source or '*'}/*/ads.json")), key=lambda f: f.stat().st_mtime)
    return cands[-1] if cands else None


def board_md(rows, title, top=15, fmt="all"):
    lines = [f"# Ad board: {title}", ""]
    if fmt == "drama":
        c = collections.Counter(r.get("format_class") or drama_class(r)[0] for r in rows)
        lines += [f"Drama ads first: {c['drama']} drama ads, {c['candidate']} candidates (length or story not known "
                  f"yet: fetch_top measures and reads them), {c['advertorial']} advertorials (long, but pitch copy: "
                  f"listed last, fetched only if slots are left), {c['promo']} promos filtered out (short promos, "
                  "sale / static graphics, no media; scrape_ads format=all shows them).", ""]
    lines += [f"{len(rows)} ads, ranked by proof (days live + copies; new-and-scaling, long-form and story bonuses; "
              f"short promos, static/sale graphics and media-less snapshots sink; the top {MIX_TOP} mix advertisers). "
              "Structure and pacing only: never copy a story, line or person.", ""]
    for r in shown(rows, fmt)[:top]:
        flags = (" `" + "` `".join(r.get("flags") or []) + "`") if r.get("flags") else ""
        br = f" [brand: {r['brand']}]" if r.get("brand") and _norm(r["brand"]) != _norm(r.get("page")) else ""
        lines.append(f"## {r['rank']}. {r.get('page') or 'unknown advertiser'}{br}  (score {r['score']}){flags}")
        if r.get("thumbnail"):
            lines.append(f"![thumb]({r['thumbnail']})")
        facts = [f"id `{r['id']}`", f"{r['days_live']} days live" if r.get("days_live") is not None else "start unknown",
                 f"{r.get('copies', 1)} copies", r.get("media") or "media ?"]
        if r.get("duration_s"):
            facts.append(f"{float(r['duration_s']):.0f} s")
        elif r.get("no_media"):
            facts.append("no media in the scrape")
        if r.get("platforms"):
            facts.append("/".join(r["platforms"]))
        lines.append("- " + " | ".join(facts))
        links = [f"[Ad Library]({r['ad_library_url']})" if r.get("ad_library_url") else "",
                 f"[video]({r['video_url']})" if r.get("video_url") and str(r["video_url"]).startswith("http") else "",
                 f"[landing]({r['landing_url']})" if r.get("landing_url") else ""]
        if any(links):
            lines.append("- " + " ".join(x for x in links if x))
        if r.get("body"):
            lines.append(f"- Text: {r['body'][:220]}" + ("..." if len(r["body"]) > 220 else ""))
        if r.get("cta"):
            lines.append(f"- CTA: {r['cta']}")
        if r.get("format_class"):
            lines.append(f"- Format: {r['format_class']} ({r.get('format_reason', '')})")
        if r.get("breakdown"):
            lines.append(f"- Breakdown: {r['breakdown']}")
        lines.append("- Why: " + "; ".join(r.get("why") or []))
        lines.append("")
    return "\n".join(lines)


def load_all(research_dir):
    """Every saved ads.json under research/ads/: [(path, doc)]."""
    root = pathlib.Path(research_dir) / "ads"
    out = []
    if root.is_dir():
        for f in sorted(root.glob("*/*/ads.json")):
            try:
                out.append((f, json.loads(f.read_text())))
            except ValueError:
                continue
    return out


def page_counts(research_dir):
    """Advertisers that show up most across saved results (for competitor suggestions)."""
    c, best = collections.Counter(), {}
    for f, doc in load_all(research_dir):
        for a in doc.get("ads", []):
            p = (a.get("page") or "").strip()
            if p:
                c[p] += 1
                if a.get("page_id"):
                    best[p] = a["page_id"]
    return [{"page": p, "ads_seen": n, "page_id": best.get(p, "")} for p, n in c.most_common(15)]


# ---------------------------------------------------------------- competitor brands (brand-first default)

def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def is_own(page, own):
    """True when an advertiser/page name is the member's own brand (whole-word match, case-insensitive)."""
    p = f" {_norm(page)} "
    return any(o and f" {o} " in p for o in (_norm(x) for x in (own or [])))


def exclude_own(rows, own):
    return [r for r in rows if not is_own(r.get("page") or r.get("query"), own)]


def brands_from_style(style_text):
    """STYLE.md 'My reference ads' -> 'Competitors to watch: A, B, C' line -> [A, B, C]."""
    for line in (style_text or "").splitlines():
        m = re.match(r"^\s*[-*]?\s*competitors to watch\s*:\s*(.+)$", line, re.I)
        if m:
            return [x.strip() for x in re.split(r"[,;]", re.sub(r"<[^>]*>", "", m.group(1))) if x.strip()]
    return []


def default_brands(saved=None, pack_brands=None, style_text="", own=None, pack_domains=None):
    """Competitor brands for a no-query scrape: saved competitors.json, else the active pack, else the STYLE.md line.
    -> ([{"q", "mode", "name", "domains", "page_ids"}], from). The member's own brand is never in the list. A saved
    brand with a hand-entered page_id (and no resolved domains) is scraped by page id; everything else by brand name
    (search + brand_filter, with the domains / page ids learned last time)."""
    pd = {_norm(k): v for k, v in (pack_domains or {}).items()}

    def cand(b, from_pack=False):
        name, doms, pids = parse_brand(b)
        if not name:
            return None
        if from_pack and not doms and pd.get(_norm(name)):
            doms = [_host("https://" + d) for d in ([pd[_norm(name)]] if isinstance(pd[_norm(name)], str)
                                                    else pd[_norm(name)])]
        if isinstance(b, dict) and b.get("page_id") and not b.get("domains") and not b.get("resolved"):
            return {"q": b["page_id"], "mode": "page_id", "name": name}
        return {"q": name, "mode": "brand", "name": name, "domains": doms, "page_ids": pids}
    cands = [c for c in (cand(b) for b in ((saved or {}).get("brands", []) if isinstance(saved, dict) else [])) if c]
    src = "research/competitors.json"
    if not cands:
        cands, src = [c for c in (cand(b, True) for b in pack_brands or [] if str(b).strip()) if c], "brand pack"
    if not cands:
        cands, src = [c for c in (cand(b) for b in brands_from_style(style_text)) if c], "STYLE.md"
    out, seen = [], set()
    for c in cands:
        k = _norm(c["name"])
        if k and k not in seen and not is_own(c["name"], own):
            seen.add(k)
            out.append(c)
    return out, (src if out else "")


# ---------------------------------------------------------------- fetch_top: download + breakdown

def proof(r):
    """Proof that an ad works: copies (20 pts per doubling, max 80) + days live (1 pt per 3 days, max 60). No format
    or newness bonuses: among drama ads the one that has run longest at the most copies goes first."""
    c = max(int(r.get("copies") or 1), 1)
    d = r.get("days_live") or 0
    return round(min(20 * math.log2(c), 80) + min(d, 180) / 3, 1)


def _round_robin(rows, n, cap):
    brands = list(dict.fromkeys(_brand(r) for r in rows))
    queues = collections.OrderedDict((b, [r for r in rows if _brand(r) == b]) for b in brands)
    picked, per = [], collections.Counter()
    while len(picked) < n and any(queues.values()):
        moved = False
        for b, q in queues.items():
            if q and per[b] < cap and len(picked) < n:
                picked.append(q.pop(0))
                per[b] += 1
                moved = True
        if not moved:
            break
    return picked


def pick_for_fetch(rows, n, fmt="all"):
    """Top n fetchable video ads. format=drama: drama ads first, ranked by PROOF (copies + days live), round-robin
    across BRANDS (r["brand"], see tag_brands: one brand's persona pages count as one advertiser; max 1 per brand when
    there are at least n brands, else 2); then candidates the same way; then the remaining drama ads by proof; then
    advertorials (pitch copy) last. Never no_media / short promos / static. format=all: by board rank, brands mixed,
    short promos / static only when nothing else is left."""
    n = max(0, int(n))
    ok = [r for r in rows if r.get("video_url") and not r.get("no_media")]
    if fmt == "drama":
        cls = lambda r: r.get("format_class") or drama_class(r)[0]  # noqa: E731
        by = lambda c: sorted((r for r in ok if cls(r) == c), key=lambda r: (-proof(r), -(r.get("score") or 0)))  # noqa: E731
        drama, cand = by("drama"), by("candidate")
        # advertorials (pitch copy): the longest first (an episode-length video is the likeliest hidden story), then proof
        adv = sorted(by("advertorial"), key=lambda r: (-_tier(r), -proof(r)))
        picked = []
        for i, part in enumerate((drama, cand, None, adv)):
            if part is None:   # remaining drama ads + candidates by proof before any advertorial
                part = [r for r in drama + cand if r not in picked]
            else:
                part = [r for r in part if r not in picked]
            left = n - len(picked)
            if left <= 0:
                break
            nb = len({_brand(r) for r in part})
            cap = left if nb <= 1 or i == 2 else (1 if nb >= left else 2)
            picked += _round_robin(part, left, cap)
        for r in drama + cand + adv:   # still short: the rest by proof, advertorials last
            if len(picked) >= n:
                break
            if r not in picked:
                picked.append(r)
        return picked[:n]
    good = [r for r in ok if not {"short_promo", "static"} & set(r.get("flags") or [])]
    weak = [r for r in ok if r not in good]
    brands = list(dict.fromkeys(_brand(r) for r in good + weak))
    if len(brands) <= 1:
        return (good + weak)[:n]
    picked = _round_robin(good, n, 1 if len(brands) >= n else 2)
    for r in good + weak:   # still short (few brands or few good ads): fill by rank
        if len(picked) >= n:
            break
        if r not in picked:
            picked.append(r)
    return picked


def ad_meta(r):
    """What a breakdown keeps about the board ad it came from."""
    return {k: r.get(k) for k in ("id", "page", "brand", "days_live", "copies", "ad_library_url", "start",
                                  "duration_s", "landing_url", "score") if r.get(k) not in (None, "")}


def fetch_top(rows, n, project_dir, runner, research_dir=None, source="", name="", fmt="all", verify=None,
              keep_video=False):
    """Run the breakdown pipeline on the top n video ads (pick_for_fetch: drama ads by proof, brands mixed).
    runner(source, project_dir, slug, out_dir[, ad=<board row meta>][, keep_video=...]) -> dict. fmt=drama: each
    result is checked with verify (default verify_drama: measured length + transcript: narrative / dialogue vs a
    single-speaker pitch) and non-drama ones are relabelled (advertorial / promo), dropped and replaced by the next
    pick (at most 2n downloads). A failed breakdown's download is deleted (no 300 MB leftovers); disk use is
    reported."""
    n = max(0, int(n))
    if fmt == "drama":
        verify = verify or verify_drama
    pool = pick_for_fetch(rows, len(rows), fmt)
    first = pick_for_fetch(rows, n, fmt)
    picked = first + [r for r in pool if r not in first]
    limit = 2 * n if verify else n
    done = []
    bdir = pathlib.Path(research_dir or pathlib.Path(project_dir) / "research") / "breakdowns"
    try:
        params = inspect.signature(runner).parameters
    except (TypeError, ValueError):
        params = {}
    kept = 0
    for r in picked:
        if kept >= n or len(done) >= limit:
            break
        s = slug(f"ad-{r['id']}")
        try:
            kw = {"ad": ad_meta(r)} if "ad" in params else {}
            if "keep_video" in params:
                kw["keep_video"] = keep_video
            res = runner(r["video_url"], project_dir, s, bdir / s, **kw)
            dur = (res.get("stats") or {}).get("total_s") or (res.get("stats") or {}).get("duration_s")
            item = {"id": r["id"], "page": r.get("page"), "brand": r.get("brand") or r.get("page"), "ok": True,
                    "breakdown_json": res.get("breakdown_json"), "breakdown_md": res.get("breakdown_md"),
                    "shots_sheet": res.get("shots_sheet"), "hook_strip": res.get("hook_strip"), "duration_s": dur,
                    "transcript_mode": res.get("transcript_mode"), "proof": proof(r),
                    "copies": r.get("copies"), "days_live": r.get("days_live")}
            for k in ("transcription_failed", "transcript_note", "video_deleted", "disk_mb"):
                if res.get(k):
                    item[k] = res[k]
            if verify:
                is_d, why = verify(res, r)
                pitch = "pitch" in why or "advertorial" in why
                item["format_checked"] = {"class": "drama" if is_d else ("advertorial" if pitch else "promo"),
                                          "reason": why}
                if not is_d:
                    item["dropped"] = f"not a drama ad after measuring: {why}"
            kept += 0 if item.get("dropped") else 1
            done.append(item)
        except Exception as e:  # noqa: BLE001 - expired URLs etc.: report and keep going
            from .breakdown import delete_downloads, _video_files
            got = [p for p in _video_files(bdir / s)] if (bdir / s).is_dir() else []
            freed = delete_downloads(bdir / s) if got and not keep_video else 0.0
            if not got:
                fix = ("media URLs expire after a few days: scrape again (or fetch_top again soon after a scrape), or "
                       "download it yourself and run breakdown_ad with the file path")
            elif keep_video:
                fix = (f"the video downloaded fine ({got[0]}); the breakdown step failed after the download: run "
                       f"breakdown_ad source={got[0]} and report the error if it repeats")
            else:
                fix = (f"the video downloaded fine but the breakdown failed; the download ({freed} MB) was deleted to "
                       f"save disk. Retry with breakdown_ad source={r['id']} (it re-downloads; keep_video=true keeps "
                       "the file), and report the error if it repeats")
            done.append({"id": r["id"], "page": r.get("page"), "brand": r.get("brand") or r.get("page"), "ok": False,
                         "error": str(e)[:300], "fix": fix, "downloaded": bool(got),
                         **({"download_deleted": True, "download_deleted_mb": freed} if got and not keep_video
                            else {})})
    disk = 0.0
    if bdir.is_dir():
        disk = round(sum(p.stat().st_size for p in bdir.rglob("*") if p.is_file()) / 1e6, 1)
    return {"fetched": done, "ok": sum(1 for d in done if d["ok"] and not d.get("dropped")), "asked": n,
            "tried": len(done), "dropped_after_measure": [d["id"] for d in done if d.get("dropped")],
            "brands": list(dict.fromkeys(d.get("brand") or "?" for d in done if d["ok"] and not d.get("dropped"))),
            "disk_mb": {"breakdowns_total": disk, "this_run": round(sum(d.get("disk_mb") or 0 for d in done), 1)},
            "videos": ("kept (keep_video=true)" if keep_video else "deleted after each breakdown (frames, sheets and "
                       "transcripts stay; keep_video=true keeps them)")}
