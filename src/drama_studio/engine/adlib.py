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
  long-form   45 s+ video (drama format) gets a small bonus once the length is known (fetch_top measures it)
Every ad carries `why`: the points behind its score, in plain words.
"""
import collections, datetime, hashlib, json, math, os, pathlib, re, time, urllib.error, urllib.parse, urllib.request

API = "https://api.scrapecreators.com"
EP_COMPANY_ADS = "/v1/facebook/adLibrary/company/ads"
EP_SEARCH_ADS = "/v1/facebook/adLibrary/search/ads"
EP_SEARCH_COMPANIES = "/v1/facebook/adLibrary/search/companies"
CREDITS_PER_PAGE = 1
ADS_PER_PAGE = 30
MAX_PAGES_CAP = 20          # hard cap per query, whatever max_pages says
DEFAULT_PAGES = 2
NEW_DAYS, NEW_COPIES = 14, 5
LONG_FORM_S = 45
SOURCES = ("meta", "tiktok", "manual")
MODES = ("brand", "page_id", "keyword")   # brand (page/brand name) is the default
DEFAULT_MODE = "brand"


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
    Cost = pages x queries."""
    pages = max(1, min(int(pages or 1), int(max_pages or 1), MAX_PAGES_CAP))
    reqs = []
    for q in queries:
        md = mode
        if isinstance(q, dict):
            q, md = q.get("q"), (q.get("mode") or mode)
        if md == "page_id":
            ep, p = EP_COMPANY_ADS, {"pageId": q}
        elif md == "brand":
            ep, p = EP_COMPANY_ADS, {"companyName": q}
        else:
            ep, p = EP_SEARCH_ADS, {"query": q, "search_type": "keyword_unordered"}
        p.update(country=(country or "US").upper(), status="ACTIVE" if active else "ALL")
        if media_type and media_type.upper() != "ALL":
            p["media_type"] = media_type.upper()
        reqs.append({"endpoint": ep, "params": p, "pages": pages})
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


def normalize_one(a, today=None, source="meta", query=""):
    """One ScrapeCreators / Ad Library ad (snapshot shape) -> flat row."""
    s = a.get("snapshot") or {}
    cards = s.get("cards") or []
    vids = s.get("videos") or [c for c in cards if c.get("video_hd_url") or c.get("video_sd_url")]
    imgs = s.get("images") or [c for c in cards if c.get("original_image_url") or c.get("resized_image_url")]
    v = vids[0] if vids else {}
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
    media = "video" if vids else ("image" if imgs else str(s.get("display_format") or "").lower() or None)
    return {"id": aid, "source": source, "query": query,
            "page": a.get("page_name") or s.get("page_name") or "", "page_id": str(a.get("page_id") or s.get("page_id") or ""),
            "start": sd.isoformat() if sd else None, "days_live": (last - sd).days if sd else None,
            "active": active if isinstance(active, bool) else None,
            "copies": int(a.get("collation_count") or 1), "collation_id": str(a.get("collation_id") or "") or None,
            "platforms": [str(p).lower() for p in plats], "media": media, "display_format": s.get("display_format"),
            "video_url": (v.get("video_hd_url") or v.get("video_sd_url")) if v else None,
            "thumbnail": (v.get("video_preview_image_url") if v else None) or
                         ((imgs[0].get("original_image_url") or imgs[0].get("resized_image_url")) if imgs else None),
            "duration_s": a.get("duration_s"),
            "title": s.get("title") or (cards[0].get("title") if cards else "") or "",
            "body": body.strip(), "cta": s.get("cta_text") or (cards[0].get("cta_text") if cards else "") or "",
            "landing_url": link, "ad_library_url": ad_library_link(aid) if aid.isdigit() else a.get("url"),
            "cards": len(cards)}


def normalize(raw, today=None, source="meta", query=""):
    rows, seen = [], set()
    for a in raw or []:
        r = normalize_one(a, today, source, a.get("_query", query))
        if not r["id"] or r["id"] in seen:
            continue
        seen.add(r["id"])
        rows.append(r)
    return rows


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

def score(ad, drama=True):
    """Transparent proof score. Returns (score, why[], flags[])."""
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
    dur = ad.get("duration_s")
    try:
        dur = float(dur) if dur not in (None, "") else None
    except (TypeError, ValueError):
        dur = None
    if drama and dur and dur >= LONG_FORM_S and (ad.get("media") in ("video", None)):
        pts += 10
        flags.append("long_form")
        why.append(f"long-form video ({dur:.0f} s): +10 (drama format)")
    elif drama and ad.get("media") == "video" and dur is None:
        why.append("video length unknown: fetch_top measures it (+10 when 45 s or longer)")
    if ad.get("media") not in ("video", None):
        why.append(f"{ad.get('media')} ad (not video): kept, but drama needs video")
    if d is not None and d >= 60:
        flags.append("proven_long_runner")
    return round(pts, 1), why, flags


def rank(rows, drama=True, video_only=False):
    """Score, collapse copies of the same creative (collation_id) to the best row, sort high to low."""
    best = {}
    for r in rows:
        if video_only and r.get("media") not in ("video", None):
            continue
        sc, why, flags = score(r, drama)
        r = {**r, "score": sc, "why": why, "flags": flags}
        k = r.get("collation_id") or r["id"]
        if k not in best or sc > best[k]["score"]:
            r["variants_seen"] = (best[k].get("variants_seen", 1) + 1) if k in best else 1
            best[k] = r
        else:
            best[k]["variants_seen"] = best[k].get("variants_seen", 1) + 1
    out = sorted(best.values(), key=lambda r: (-r["score"], -(r.get("days_live") or 0)))
    for i, r in enumerate(out, 1):
        r["rank"] = i
    return out


# ---------------------------------------------------------------- save + board

def save(rows, research_dir, source, name, meta=None, top=15):
    d = pathlib.Path(research_dir) / "ads" / source / slug(name)
    d.mkdir(parents=True, exist_ok=True)
    prev = []
    f = d / "ads.json"
    if f.is_file():
        try:
            prev = json.loads(f.read_text()).get("ads", [])
        except ValueError:
            prev = []
    merged = {r["id"]: r for r in prev}
    for r in rows:
        merged[r["id"]] = {**merged.get(r["id"], {}), **r}
    ranked = rank(list(merged.values()))
    doc = {"source": source, "name": name, "updated": datetime.date.today().isoformat(), "count": len(ranked),
           "meta": meta or {}, "ads": ranked}
    f.write_text(json.dumps(doc, indent=1))
    (d / "board.md").write_text(board_md(ranked, f"{source}: {name}", top), encoding="utf-8")
    return {"dir": str(d), "ads_json": str(f), "board_md": str(d / "board.md"), "count": len(ranked)}


def board_md(rows, title, top=15):
    lines = [f"# Ad board: {title}", "", f"{len(rows)} ads, ranked by proof (days live + copies; new-and-scaling and "
             "long-form bonuses). Structure and pacing only: never copy a story, line or person.", ""]
    for r in rows[:top]:
        flags = (" `" + "` `".join(r.get("flags") or []) + "`") if r.get("flags") else ""
        lines.append(f"## {r['rank']}. {r.get('page') or 'unknown advertiser'}  (score {r['score']}){flags}")
        if r.get("thumbnail"):
            lines.append(f"![thumb]({r['thumbnail']})")
        facts = [f"id `{r['id']}`", f"{r['days_live']} days live" if r.get("days_live") is not None else "start unknown",
                 f"{r.get('copies', 1)} copies", r.get("media") or "media ?"]
        if r.get("duration_s"):
            facts.append(f"{float(r['duration_s']):.0f} s")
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


def default_brands(saved=None, pack_brands=None, style_text="", own=None):
    """Competitor brands for a no-query scrape: saved competitors.json, else the active pack, else the STYLE.md line.
    -> ([{"q", "mode"}], from). The member's own brand is never in the list."""
    cands = []
    for b in (saved or {}).get("brands", []) if isinstance(saved, dict) else []:
        if isinstance(b, dict) and b.get("name"):
            cands.append(({"q": b["page_id"], "mode": "page_id", "name": b["name"]} if b.get("page_id") else
                          {"q": b["name"], "mode": "brand", "name": b["name"]}))
    src = "research/competitors.json"
    if not cands:
        cands, src = [{"q": b, "mode": "brand", "name": b} for b in pack_brands or [] if str(b).strip()], "brand pack"
    if not cands:
        cands, src = [{"q": b, "mode": "brand", "name": b} for b in brands_from_style(style_text)], "STYLE.md"
    out, seen = [], set()
    for c in cands:
        k = _norm(c["name"])
        if k and k not in seen and not is_own(c["name"], own):
            seen.add(k)
            out.append(c)
    return out, (src if out else "")


# ---------------------------------------------------------------- fetch_top: download + breakdown

def fetch_top(rows, n, project_dir, runner, research_dir=None, source="", name=""):
    """Run the breakdown pipeline on the top n video ads. runner(source, project_dir, slug, out_dir) -> dict."""
    picked = [r for r in rows if r.get("video_url")][:max(0, int(n))]
    done = []
    bdir = pathlib.Path(research_dir or pathlib.Path(project_dir) / "research") / "breakdowns"
    for r in picked:
        s = slug(f"ad-{r['id']}")
        try:
            res = runner(r["video_url"], project_dir, s, bdir / s)
            dur = (res.get("stats") or {}).get("total_s") or (res.get("stats") or {}).get("duration_s")
            done.append({"id": r["id"], "ok": True, "breakdown_json": res.get("breakdown_json"),
                         "breakdown_md": res.get("breakdown_md"), "shots_sheet": res.get("shots_sheet"),
                         "hook_strip": res.get("hook_strip"), "duration_s": dur,
                         "transcript_mode": res.get("transcript_mode")})
        except Exception as e:  # noqa: BLE001 - expired URLs etc.: report and keep going
            done.append({"id": r["id"], "ok": False, "error": str(e)[:300],
                         "fix": "media URLs expire after a few days: scrape again, or download it yourself and run "
                                "breakdown_ad with the file path"})
    return {"fetched": done, "ok": sum(1 for d in done if d["ok"]), "asked": len(picked)}
