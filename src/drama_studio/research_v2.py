"""Research v2 tools: competitor ads (scrape_ads, competitors), the research workspace (research_digest), results
import (import_results) and the ideas loop (generate_ideas, save_ideas, review_ideas).

Registered on the same MCP server (imported at the end of server.py). Everything lands under <project>/research/
locally, or in the member's own data folder when hosted. Paid calls (ScrapeCreators) use the member's own key, show
the credit estimate first (dry_run=true by default) and never print the key.
"""
import json, pathlib, re
from typing import Any

from mcp.server.mcpserver import Context

from . import db
from . import server as S
from .engine import adlib, ideas as ideas_mod, results as res_mod
from .engine import packs as packs_mod, style as style_mod
from .engine.scriptfmt import parse_script
from .engine.stories import ENGINES

mcp = S.mcp
SC_HEADER = "x-scrapecreators-key"


# ---------------------------------------------------------------- workspace

def research_dir(member, project_dir="", create=True):
    """Local: <project_dir>/research (project_dir remembered). Hosted: the member's own data folder."""
    if not S.is_local():
        if str(project_dir or "").strip():
            raise ValueError("project_dir only works locally (stdio); hosted research lives in your member data")
        d = S._style_file(member).parent / "research"
    elif str(project_dir or "").strip():
        p = pathlib.Path(project_dir).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        (db.data_dir() / "style_project.txt").write_text(str(p))
        d = p / "research"
    else:
        try:
            p = pathlib.Path((db.data_dir() / "style_project.txt").read_text().strip())
        except OSError:
            p = None
        if not p or not p.is_dir():
            raise ValueError("pass project_dir (the member's project folder; research/ is created inside it)")
        d = p / "research"
    if create:
        d.mkdir(parents=True, exist_ok=True)
    return d


def _project_root(rdir):
    return rdir.parent


def _where(p):
    return str(p) if S.is_local() else f"your member data: research/{pathlib.Path(p).relative_to(_anchor(p))}"


def _anchor(p):
    p = pathlib.Path(p)
    for q in [p, *p.parents]:
        if q.name == "research":
            return q
    return p.parent


def _facts(rdir):
    for n in ("FACTS.md", "FACTS.pack.md"):
        f = _project_root(rdir) / n
        if S.is_local() and f.is_file():
            return f.read_text(encoding="utf-8"), str(f)
    return "", ""


def _style_info(member, project_dir):
    st = S._style(member, project_dir if S.is_local() else "")
    d = style_mod.defaults(st) if st else None
    return st, d, (style_mod.preferred_engines(d) if d else [])


def save_stories(member, project_dir, out, keywords=""):
    """find_stories -> research/stories/stories.json (merged by url). Never raises into find_stories."""
    try:
        if S.is_local() and not str(project_dir or "").strip():
            return None
        rdir = research_dir(member, project_dir)
        f = rdir / "stories" / "stories.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        prev = (ideas_mod._load(f) or {}).get("stories", [])
        by = {s.get("url"): s for s in prev}
        for s in out.get("stories", []):
            by[s.get("url")] = {**s, "keywords": keywords}
        f.write_text(json.dumps({"stories": list(by.values())}, indent=1))
        return _where(f)
    except Exception:  # noqa: BLE001
        return None


def save_product(member, analysis):
    """Hosted research_product: keep product.json in the member's research folder for the digest."""
    try:
        rdir = research_dir(member)
        (rdir / "product.json").write_text(json.dumps(analysis, indent=1))
        return True
    except Exception:  # noqa: BLE001
        return False


def approved_for_script(member, project_dir=""):
    try:
        rdir = research_dir(member, project_dir, create=False)
    except ValueError:
        return []
    return [{k: c.get(k) for k in ("id", "title", "engine", "logline", "hooks", "product_role", "cast", "setting",
                                   "length_s", "note", "cites")} for c in ideas_mod.approved(rdir)]


# ---------------------------------------------------------------- scrape_ads

def _bd_runner(source, project_dir, slug, out_dir):
    from .engine import breakdown as bd_mod
    return bd_mod.run(source, project_dir, slug, out_dir=out_dir)


def _summ(rows, n):
    return [{k: r.get(k) for k in ("rank", "id", "page", "score", "flags", "days_live", "copies", "media",
                                   "duration_s", "ad_library_url", "video_url", "thumbnail", "why")}
            | {"text": (r.get("body") or "")[:160]} for r in rows[:n]]


def _do_fetch(rdir, saved_path, n, project_dir):
    doc = json.loads(pathlib.Path(saved_path).read_text())
    rows = doc["ads"]
    res = adlib.fetch_top(rows, n, str(_project_root(rdir)), _bd_runner, research_dir=rdir)
    by = {f["id"]: f for f in res["fetched"] if f["ok"]}
    for r in rows:
        f = by.get(r["id"])
        if f:
            if f.get("duration_s"):
                r["duration_s"] = f["duration_s"]
            r["breakdown"] = f.get("breakdown_md")
    out = adlib.save(rows, rdir, doc["source"], doc["name"], doc.get("meta"))
    res["board_md"] = out["board_md"]
    res["next"] = ("OPEN each shots_sheet + hook_strip and fill every <...> in each BREAKDOWN.md (hook, turn, product "
                   "entry, engine), then find_stories, then research_digest")
    return res


def _own_and_pack(member, project_dir):
    """(STYLE text, own brand names, active pack meta) for brand-first scraping."""
    st, d, _ = _style_info(member, project_dir)
    pid = packs_mod.active(st) if st else None
    try:
        pm = packs_mod.meta(pid) if pid else {}
    except ValueError:
        pm = {}
    own = [x for x in ((d or {}).get("brand", ""), pm.get("brand", ""),
                       ((pm.get("phone_page") or {}).get("defaults") or {}).get("brand", ""), pm.get("name", "")) if x]
    return st, list(dict.fromkeys(own)), pm


ASK_BRANDS = ("Which brands are your real competitors? Give me 3-6 competitor brand names (their Facebook page "
              "names). Not sure? Run `competitors` (action=suggest) for ideas, then save them with competitors "
              "action=save brands=[...]; scrape_ads uses that list by default. Brand search beats keyword search: a "
              "keyword search mostly returns one brand's own ads with 1 copy each.")


@mcp.tool(description="Find competitor ads that are WORKING and save a ranked board (research). Best results: scrape "
          "your competitors by BRAND name (the default), and plug in your own inspo (paste links to ads you love: "
          "source=manual, or breakdown_ad). source: 'meta' = Meta Ad Library via ScrapeCreators with the member's OWN "
          "key (optional, cheap: ~1 credit per page of ~30 ads; local: `drama-studio setup`, hosted: "
          "X-ScrapeCreators-Key header). mode: brand (default: page/brand name; one query per brand) | page_id | "
          "keyword (secondary: keyword search mostly returns one brand's own ads with 1 copy each). brands=[...] = "
          "one query per brand; cost = pages x brands. No query/brands: uses the saved competitor list "
          "(competitors action=save), else the brand pack's competitor brands, else STYLE.md 'Competitors to watch'; "
          "with none it asks the member for 3-6 competitor brand names (no keyword fallback). The member's own brand "
          "is left out of results (include_own=true, or query=<own brand> explicitly, to see it). Filters: country, "
          "active only, media_type video. dry_run=true (default) shows the credit estimate and makes no call; "
          "max_pages caps pages per query (hard cap 20). No key: returns the exact Meta Ad Library URLs for your own "
          "browser; paste what you find back with source='manual'. 'tiktok' = TikTok Creative Center top-ads + "
          "TikTok search URLs (no scraping). 'manual' = pasted Ad Library links, copied ad cards ('Started running on "
          "...', 'N ads use this creative'), video URLs or exported JSON. Every ad is normalized (id, page, start, "
          "days live, copies, platforms, media, video/thumbnail, text, CTA, landing, Ad Library link) and ranked by a "
          "transparent proof score (days live + copies, a 'new_and_scaling' flag for ads launched in the last 14 "
          "days with 5+ copies, a long-form bonus for 45 s+ video) with `why` per ad. Saved to "
          "research/ads/<source>/<slug>/ads.json + board.md. fetch_top=N (local): downloads the top N videos and "
          "runs breakdown_ad on each (research/breakdowns/ad-<id>/) for a swipe board. Learn structure only; never "
          "copy an ad's story.")
async def scrape_ads(ctx: Context, source: str = "meta", query: str = "", queries: list[str] | None = None,
                     brands: list[str] | None = None, mode: str = "brand", country: str = "US", pages: int = 2,
                     max_pages: int = 3, media_type: str = "video", active_only: bool = True, dry_run: bool = True,
                     include_own: bool = False, pasted: str = "", name: str = "", top: int = 15, fetch_top: int = 0,
                     project_dir: str = "") -> dict[str, Any]:
    def fn(member, h):
        src = (source or "meta").strip().lower()
        if src not in adlib.SOURCES:
            raise ValueError(f"source must be one of {', '.join(adlib.SOURCES)}")
        md = (mode or adlib.DEFAULT_MODE).strip().lower()
        if md not in adlib.MODES:
            raise ValueError(f"mode must be one of {', '.join(adlib.MODES)}")
        bl = [str(b).strip() for b in (brands or []) if str(b or "").strip()]
        qs = [q.strip() for q in ([query] if query else []) + list(queries or []) + bl if str(q or "").strip()]
        qs = list(dict.fromkeys(qs))
        rdir = research_dir(member, project_dir)
        label = name or (("competitors" if len(bl) > 1 else "") or (qs[0] if qs else "")) or (
            "pasted" if src == "manual" else src)
        # fetch on an already-saved board
        if fetch_top and not qs and not pasted and src != "tiktok":
            saved = rdir / "ads" / src / adlib.slug(label) / "ads.json"
            if not saved.is_file():
                raise ValueError(f"no saved board {src}/{adlib.slug(label)}: scrape first (or pass name=<board>)")
            if not S.is_local():
                return {"local_only": True, "plan": "fetch_top downloads and cuts video on your machine: run it in "
                        "local mode, or breakdown_ad each video URL from the board yourself"}
            return _do_fetch(rdir, saved, fetch_top, project_dir)
        if src == "tiktok":
            urls = [u for q in (qs or [""]) for u in adlib.tiktok_urls(q, country)]
            return {"source": "tiktok", "urls": urls, "credits": 0,
                    "how": ["Open the urls with your own browser tool (no scraping here).",
                            "Creative Center: sort by CTR or likes, open the top video ads, copy the video URL, the "
                            "advertiser and how long it has run.",
                            "Paste them back: scrape_ads source=manual pasted=<urls + notes> name=tiktok-<keyword>; "
                            "then breakdown_ad on the best 3-5."]}
        if src == "manual":
            if not str(pasted or "").strip():
                fb = adlib.fallback(qs or ["<your keyword>"], md, country, media_type)
                raise ValueError("pass pasted=<Ad Library links / copied ad cards / video URLs / exported JSON>. "
                                 f"Find them here: {fb['urls'][0]['url']}")
            rows = adlib.parse_manual(pasted)
            if not rows:
                raise ValueError("nothing usable in pasted: include an Ad Library link (…/ads/library/?id=…), a video "
                                 "URL, or JSON rows")
            saved = adlib.save(rows, rdir, "manual", label, {"pasted_items": len(rows)}, top)
            doc = json.loads(pathlib.Path(saved["ads_json"]).read_text())
            out = {"source": "manual", "saved": {k: _where(v) if k != "count" else v for k, v in saved.items()},
                   "count": saved["count"], "top": _summ(doc["ads"], top),
                   "missing_info": [r["id"] for r in doc["ads"] if r.get("days_live") is None][:20],
                   "next": ("fetch_top on the best 3-5 (scrape_ads source=manual name=" + label + " fetch_top=3, local) "
                            "or breakdown_ad each video; ads missing a start date score lower: add 'Started running "
                            "on <date>' lines and paste again")}
            if fetch_top and S.is_local():
                out["fetch"] = _do_fetch(rdir, saved["ads_json"], fetch_top, project_dir)
            return out
        # meta: brand-first
        st, own, pm = _own_and_pack(member, project_dir)
        defaulted, from_ = False, ""
        if qs:
            plan_qs = qs
            inc = include_own or any(adlib.is_own(q, own) for q in qs)   # asking for your own brand = allowed
        else:
            plan_qs, from_ = adlib.default_brands(ideas_mod._load(rdir / "competitors.json"),
                                                  pm.get("competitor_brands", []), st or "", own)
            if not plan_qs:
                return {"needs_competitors": True, "source": "meta", "credits": 0, "message": ASK_BRANDS,
                        "own_brand": own[:1], "next": ["competitors action=suggest", "competitors action=save "
                                                       "brands=[...]", "scrape_ads (uses the saved brands)"],
                        "inspo": "Have ads you love? Paste their links: scrape_ads source=manual pasted=... "
                                 "(or breakdown_ad <link>)."}
            defaulted, inc, md = True, include_own, "brand"
            label = name or "competitors"
        mt = "ALL" if str(media_type or "").lower() in ("", "all") else str(media_type).upper()
        pl = adlib.plan(plan_qs, md, country, pages, max_pages, mt, active_only)
        key = (h.get(SC_HEADER) or "").strip()
        fb = adlib.fallback(plan_qs, md, country, media_type)
        names = [q["name"] if isinstance(q, dict) else q for q in plan_qs]
        scope = {"mode": md, "queries": names, "own_brand_excluded": [] if inc else own[:1]}
        if defaulted:
            scope["brands_from"] = from_
        if md == "keyword":
            scope["tip"] = ("keyword search mostly returns one brand's own ads with 1 copy each; scrape competitors by "
                            "brand name for proof (mode=brand, brands=[...])")
        unit = ("query" if len(plan_qs) == 1 else "queries") if md == "keyword" else (
            ("brand" if len(plan_qs) == 1 else "brands") if md == "brand" else ("page" if len(plan_qs) == 1 else "pages"))
        if S._dry(dry_run):
            out = {"dry_run": True, "source": "meta", "plan": pl, "key_present": bool(key), "_provider": "scrapecreators",
                   **scope,
                   "note": (f"No call made. Live run: ~{pl['est_credits']} ScrapeCreators credits ({pl['pages_per_query']}"
                            f" pages x {len(plan_qs)} {unit}) for up to ~{pl['est_ads']} ads. Show this to the member, "
                            "then dry_run=false.")}
            if not key:
                out["no_key"] = ("no ScrapeCreators key: free path below (your own browser + paste), or the member adds "
                                 "the optional key (" + (f"run once: {__import__('drama_studio.keys', fromlist=['x']).SETUP_CMD}"
                                                         if S.is_local() else "X-ScrapeCreators-Key header") + ")")
                out["fallback"] = fb
            return out
        if not key:
            return {"error": "refused", "reason": S._missing("scrapecreators") + " Or use the free path in `fallback`.",
                    "fallback": fb, "plan": pl, "_provider": "scrapecreators", **scope}
        raw_dir = rdir / "ads" / "meta" / adlib.slug(label) / "raw"
        got = adlib.pull(key, pl, raw_dir)
        rows = adlib.normalize(got["raw"])
        dropped = 0
        if not inc and own:
            kept = adlib.exclude_own(rows, own)
            dropped, rows = len(rows) - len(kept), kept
        saved = adlib.save(rows, rdir, "meta", label, {"queries": names, "mode": md, "country": country,
                                                       "credits_charged": got["credits_charged"], "calls": got["calls"],
                                                       "own_brand_excluded": scope["own_brand_excluded"]},
                           top)
        doc = json.loads(pathlib.Path(saved["ads_json"]).read_text())
        out = {"source": "meta", "calls": got["calls"], "credits_charged": got["credits_charged"],
               "errors": [S._scrub(e, h) for e in got["errors"]], "count": saved["count"], **scope,
               "own_ads_dropped": dropped,
               "saved": {k: _where(v) if k != "count" else v for k, v in saved.items()}, "top": _summ(doc["ads"], top),
               "new_and_scaling": [r["id"] for r in doc["ads"] if "new_and_scaling" in r.get("flags", [])][:10],
               "_provider": "scrapecreators",
               "next": ("show the member the top of board.md; fetch_top=3-5 (local) breaks the best videos down; "
                        "media URLs expire in a few days, so fetch soon. Plug in their own inspo too: scrape_ads "
                        "source=manual pasted=<links to ads they love>")}
        if fetch_top:
            out["fetch"] = (_do_fetch(rdir, saved["ads_json"], fetch_top, project_dir) if S.is_local() else
                            {"local_only": True, "plan": "breakdown_ad each video_url in local mode"})
        return out
    return await S._call(ctx, "scrape_ads", fn)


# ---------------------------------------------------------------- competitors

GENERIC_MODS = ["gift", "gift for her", "gift for mom", "personalized", "review", "unboxing", "story"]


def _keywords(product, category, extra, pack_kw, occasions):
    base = [x.strip().lower() for x in (product, category) if str(x or "").strip()]
    out = list(dict.fromkeys([k.strip().lower() for k in (extra or []) + (pack_kw or []) if str(k).strip()]))
    for b in base:
        out.append(b)
        out += [f"{b} {m}" for m in GENERIC_MODS[:4]]
        out += [f"{b} {o} gift" for o in occasions[:3]]
    return list(dict.fromkeys(out))[:16]


@mcp.tool(description="Competitor list helper (research). action=suggest: returns competitor BRANDS to scrape first "
          "(the brand pack's competitor brands, then your saved list, then the advertisers that show up most in ads "
          "you already saved), plus secondary search keywords (product + category + buyer modifiers + occasions from "
          "research_product + a pack's competitor keywords). action=save: brands=[names or {name, page_id}] + "
          "keywords -> research/competitors.json and a 'Competitors to watch' line in STYLE.md (My reference ads); "
          "scrape_ads with no query then scrapes exactly these brands. Best results: scrape competitors by brand "
          "name, and plug in your own inspo (scrape_ads source=manual / breakdown_ad). Free.")
async def competitors(ctx: Context, action: str = "suggest", product: str = "", category: str = "",
                      brands: list[Any] | None = None, keywords: list[str] | None = None,
                      project_dir: str = "") -> dict[str, Any]:
    def fn(member, h):
        a = (action or "suggest").strip().lower()
        rdir = research_dir(member, project_dir)
        st, d, _ = _style_info(member, project_dir)
        _, own_l, pm = _own_and_pack(member, project_dir)
        own = {x.lower() for x in own_l}
        pack_kw = pm.get("competitor_keywords", [])
        pack_br = [b for b in pm.get("competitor_brands", []) if not adlib.is_own(b, own_l)]
        cf = rdir / "competitors.json"
        if a == "suggest":
            pr = ideas_mod._load(rdir / "product.json") or {}
            occ = [o["occasion"] for o in pr.get("gift_occasions", [])]
            prod = product or (d or {}).get("product", "") or pr.get("product", "")
            kws = _keywords(prod, category, keywords, pack_kw, occ)
            saved = ideas_mod._load(cf)
            pages = [p for p in adlib.page_counts(rdir) if p["page"].lower() not in own
                     and not adlib.is_own(p["page"], own_l)]
            br = list(dict.fromkeys(pack_br + [x["name"] for x in (saved or {}).get("brands", [])
                                               if not adlib.is_own(x["name"], own_l)]))
            if not kws and not br:
                raise ValueError("pass product and/or category (or keywords), or name 3-6 competitor brands and save "
                                 "them: competitors action=save brands=[...]")
            how = ["Scrape by BRAND first: scrape_ads brands=[...] (dry_run first; or the free URLs + source=manual). "
                   "Brand search shows what each competitor keeps running and copies; keyword search mostly returns "
                   "one brand's own ads with 1 copy each.",
                   "Save the real competitors: competitors action=save brands=[...]; scrape_ads with no query then "
                   "uses that list.",
                   "Plug in your own inspo too: paste links to ads you love (scrape_ads source=manual pasted=..., or "
                   "breakdown_ad <link>). The tool learns structure from them, you keep your own story."]
            if not br:
                how.insert(0, "No competitor brands yet: ask the member for 3-6 competitor brand names (or run 1-2 "
                              "keyword searches, mode=keyword, and pick real brands from advertisers_seen).")
            return {"brands": br, "from_pack": {"brands": pack_br, "keywords": pack_kw}, "keywords": kws,
                    "advertisers_seen": pages, "saved": saved, "how": how,
                    "free_urls": [u for b in br[:4] for u in adlib.meta_urls(b, "brand")] or
                                 [u for k in kws[:4] for u in adlib.meta_urls(k, "keyword")]}
        if a == "save":
            bl = []
            for b in brands or []:
                if isinstance(b, dict) and b.get("name"):
                    bl.append({"name": str(b["name"]).strip(), "page_id": str(b.get("page_id") or "").strip()})
                elif str(b or "").strip():
                    bl.append({"name": str(b).strip(), "page_id": ""})
            if not bl and not keywords:
                raise ValueError("save needs brands=[...] and/or keywords=[...]")
            prev = ideas_mod._load(cf) or {}
            merged = {x["name"].lower(): x for x in prev.get("brands", [])}
            merged.update({x["name"].lower(): x for x in bl})
            doc = {"brands": list(merged.values()),
                   "keywords": list(dict.fromkeys(prev.get("keywords", []) + list(keywords or []))),
                   "product": product or prev.get("product", ""), "category": category or prev.get("category", "")}
            cf.write_text(json.dumps(doc, indent=1))
            fields = {}
            if doc["brands"]:
                fields["Competitors to watch"] = ", ".join(x["name"] for x in doc["brands"])
            if doc["keywords"]:
                fields["Competitor search keywords"] = ", ".join(doc["keywords"][:12])
            new = style_mod.update(st or style_mod.template(), {"references": fields})
            S._style_save(member, project_dir if S.is_local() else "", new)
            return {"ok": True, "saved": _where(cf), "competitors": doc, "style": "My reference ads: Competitors to "
                    "watch + search keywords", "scrape_default": "scrape_ads with no query now scrapes these brands",
                    "next": [f"scrape_ads mode={'page_id' if x['page_id'] else 'brand'} "
                                                        f"query='{x['page_id'] or x['name']}' (dry_run first)"
                                                        for x in doc["brands"][:6]]}
        raise ValueError("action must be suggest | save")
    return await S._call(ctx, "competitors", fn)


# ---------------------------------------------------------------- digest

@mcp.tool(description="Compile the research workspace into ONE compact evidence brief (free): top competitor ads with "
          "their proof scores + breakdown hooks/beats/engine, reference breakdowns, top real stories, buyer phrases / "
          "objections / pain points (research_product, FACTS), and the member's own results (import_results, "
          "STYLE.md worked/failed). Every item has an id (A=ad, B=breakdown, S=story, Q=buyer words, R=result) and a "
          "citation (file path / URL). Writes research/DIGEST.md + digest.json; lists gaps to fill. Idea cards cite "
          "these ids (generate_ideas).")
async def research_digest(ctx: Context, project_dir: str = "", top_ads: int = 8, top_stories: int = 8,
                          top_quotes: int = 10) -> dict[str, Any]:
    def fn(member, h):
        rdir = research_dir(member, project_dir)
        st, d, _ = _style_info(member, project_dir)
        ft, fp = _facts(rdir)
        dg = ideas_mod.build_digest(rdir, st, ft, fp, str(S._style_file(member, project_dir if S.is_local() else ""))
                                    if st else "", top_ads, top_stories, top_quotes)
        paths = ideas_mod.save_digest(rdir, dg)
        return {"counts": dg["counts"], "gaps": dg["gaps"], "digest_md": ideas_mod.digest_md(dg),
                "saved": {k: _where(v) for k, v in paths.items()}, "evidence_ids": [e["eid"] for e in dg["evidence"]],
                "next": ("fill the gaps that matter, then generate_ideas" if dg["gaps"] else "generate_ideas")}
    return await S._call(ctx, "research_digest", fn)


# ---------------------------------------------------------------- results

def _candidates(member, rdir):
    out = []
    root = _project_root(rdir)
    if S.is_local() and (root / "ads").is_dir():
        for sd in sorted(p for p in (root / "ads").iterdir() if p.is_dir()):
            title = ""
            sc = sd / "SCRIPT.md"
            if sc.is_file():
                try:
                    title = parse_script(sc.read_text(encoding="utf-8"))[0].get("title", "")
                except Exception:  # noqa: BLE001
                    title = ""
            out.append({"slug": sd.name, "title": title, "kind": "ad folder"})
    for c in ideas_mod.load_ideas(rdir)["ideas"]:
        out.append({"slug": db.slugify(c.get("title")), "title": c.get("title"), "id": c["id"], "kind": "idea",
                    "hook": (c.get("hooks") or [""])[0]})
    try:
        for a in db.budget_status(member).get("ads", []):
            if not any(x["slug"] == a["slug"] for x in out):
                out.append({"slug": a["slug"], "title": "", "kind": "budget ledger"})
    except Exception:  # noqa: BLE001
        pass
    return out


@mcp.tool(description="Import the member's ad RESULTS from any platform (free): paste a table (CSV, tab-separated "
          "from a spreadsheet, a markdown table) or JSON rows from Meta Ads Manager, TikTok, a creator/affiliate "
          "dashboard, anything. Columns are mapped flexibly: ad name, spend, impressions, views, clicks, CTR, "
          "orders/purchases, GMV/revenue, ROAS, earnings/commission, date (column_map={field: header} overrides). Rows "
          "of the same ad are summed; per ad: CTR, CPC, CPM, CPA, ROAS, AOV, revenue per 1k views, a rank and a "
          "verdict (worked / failed vs target_roas, or top/bottom third). Rows are linked to ads made here (ads/<slug>, "
          "idea titles, budget slugs) by fuzzy match. Saves research/results/results.json + results.md. Returns "
          "`log_offer`: ask the member, then pass log_to_style=[ad names] or ['all'] to write them to STYLE.md "
          "(what worked / failed) via log_result. No login automation: the member opens their dashboard and pastes "
          "or exports the table.")
async def import_results(ctx: Context, pasted: str, source: str = "", target_roas: float = 1.5,
                         column_map: dict[str, str] | None = None, log_to_style: list[str] | None = None,
                         project_dir: str = "") -> dict[str, Any]:
    def fn(member, h):
        rdir = research_dir(member, project_dir)
        r = res_mod.import_rows(pasted, source, _candidates(member, rdir), float(target_roas or 1.5), column_map)
        f = rdir / "results" / "results.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        doc = res_mod.merge(ideas_mod._load(f), r)
        f.write_text(json.dumps(doc, indent=1))
        m = r["rank_by"]
        md = [f"# Results ({r['source']}, imported {r['imported']})", "", f"Ranked by {m or 'nothing comparable'}.", "",
              "| rank | ad | verdict | numbers | linked to |", "|---|---|---|---|---|"]
        for a in r["ads"]:
            ln = a.get("linked") or {}
            md.append(f"| {a['rank']} | {a['ad']} | {a['verdict']} | {res_mod.summary_line(a, None)} | "
                      f"{ln.get('slug') or ''} |")
        (f.parent / "results.md").write_text("\n".join(md) + "\n", encoding="utf-8")
        cands = {c.get("slug"): c for c in _candidates(member, rdir)}
        offer = []
        for a in r["ads"]:
            if a["verdict"] not in ("worked", "failed"):
                continue
            ln = a.get("linked") or {}
            offer.append({"ad": a["ad"], "hook": (cands.get(ln.get("slug")) or {}).get("hook", ""),
                          "result": res_mod.summary_line(a, m), "worked": a["verdict"] == "worked"})
        out = {"source": r["source"], "columns": r["columns"], "unmapped_headers": r["unmapped_headers"],
               "rank_by": m, "ads": r["ads"], "saved": _where(f), "log_offer": offer}
        if log_to_style:
            want = {x.lower() for x in log_to_style}
            st = S._style(member, project_dir if S.is_local() else "") or style_mod.template()
            logged = []
            for o in offer:
                if "all" in want or o["ad"].lower() in want:
                    st, sec, line = style_mod.log_result(st, o["ad"], o["hook"], o["result"], o["worked"])
                    logged.append({"section": style_mod.HEADING[sec], "line": line})
            if logged:
                S._style_save(member, project_dir if S.is_local() else "", st)
            out["logged"] = logged
            out["next"] = "research_digest picks these up; generate_ideas leans on what worked"
        else:
            out["next"] = ("show the member the ranking; ask which to log to STYLE.md (buttons: all / pick / none), "
                           "then import_results again with log_to_style=[...] (same pasted table) or my_style "
                           "action=log_result per ad")
        return out
    return await S._call(ctx, "import_results", fn)


# ---------------------------------------------------------------- ideas loop

def _compact(dg):
    out = []
    for e in dg["evidence"]:
        x = {"id": e["eid"], "kind": e["kind"], "summary": e["summary"]}
        b = e.get("breakdown")
        if b:
            x["breakdown"] = {k: b.get(k) for k in ("engine", "hook_line", "pacing", "beats_filled") if b.get(k)}
        if e.get("text") and e["kind"] in ("ad", "story"):
            x["text"] = e["text"][:160]
        if e.get("verdict"):
            x["verdict"] = e["verdict"]
        out.append(x)
    return out


@mcp.tool(description="Ideas loop, step 1 (free): builds the evidence pack (research_digest, refreshed) + the member's "
          "STYLE.md + brand pack, and returns the idea-card schema and STRICT instructions for YOU to write n cards "
          "(default 10): title, engine, logline, 3 hook options, why it should work with cited evidence ids, product "
          "role, cast + setting, est. length, risk/notes. Rules: at most 2 cards per engine, at least 2 cards outside "
          "the member's usual engines, every card cites evidence, no card reuses a reference ad's or post's story "
          "(structure only). Then save_ideas cards=[...] validates and saves them.")
async def generate_ideas(ctx: Context, n: int = 10, project_dir: str = "") -> dict[str, Any]:
    def fn(member, h):
        n_ = max(3, min(int(n or 10), 20))
        rdir = research_dir(member, project_dir)
        st, d, usual = _style_info(member, project_dir)
        ft, fp = _facts(rdir)
        dg = ideas_mod.build_digest(rdir, st, ft, fp)
        ideas_mod.save_digest(rdir, dg)
        pid = packs_mod.active(st) if st else None
        out = {"n": n_, "evidence": _compact(dg), "gaps": dg["gaps"], "schema": ideas_mod.schema(),
               "rules": ideas_mod.rules(n_, usual), "usual_engines": usual,
               "engines": {k: {"name": e["name"], "product_role": e["product_role"], "hook_types": e["hook_types"]}
                           for k, e in ENGINES.items()},
               "competitor_engines": dg["competitor_engines"],
               "member": {k: (d or {}).get(k) for k in ("brand", "product", "audience", "offer", "angles", "tone",
                                                        "target_s", "allowed_claims", "never_say")} if d else {},
               "instructions": [
                   f"Write exactly {n_} cards as JSON objects in `schema` (all fields).",
                   "Ground every card in the evidence: cite ids (A1, S2, Q3, R1...) in why[].cite. Lean on what the "
                   "member's results say worked (R items) and on proof patterns in top ads (A items: hook type, "
                   "length, structure).",
                   "Use competitor_engines to find gaps: engines competitors are NOT using are good outside picks.",
                   "Your own people, settings, evidence objects and lines; buyer quotes shape how characters talk.",
                   "Then call save_ideas cards=[...]. If it returns errors, fix exactly those cards and save again.",
                   "Do not show the member the cards until save_ideas accepts them; then review_ideas."]}
        if pid:
            out["brand_pack"] = {"id": pid, "rules_md": packs_mod.texts(pid)["rules"][:2500]}
        if dg["gaps"]:
            out["warning"] = "thin evidence: " + "; ".join(dg["gaps"][:3])
        return out
    return await S._call(ctx, "generate_ideas", fn)


@mcp.tool(description="Ideas loop, step 2 (free): validate and save idea cards from generate_ideas. Checks every card "
          "against the schema, that every citation exists in the research digest, engine diversity (max 2 per "
          "engine), at least 2 cards outside the member's usual engines, and originality_check against every "
          "reference transcript (breakdowns) and saved competitor ad copy in research/. All cards must pass: nothing "
          "is saved until they do (errors say exactly what to fix). Saved to research/IDEAS.md + ideas.json with ids "
          "(I1, I2...). Then review_ideas.")
async def save_ideas(ctx: Context, cards: list[dict[str, Any]], n: int = 0, project_dir: str = "") -> dict[str, Any]:
    def fn(member, h):
        rdir = research_dir(member, project_dir)
        st, d, usual = _style_info(member, project_dir)
        dg = ideas_mod._load(rdir / "digest.json")
        if not dg:
            ft, fp = _facts(rdir)
            dg = ideas_mod.build_digest(rdir, st, ft, fp)
            ideas_mod.save_digest(rdir, dg)
        refs = ideas_mod.reference_texts(rdir)
        v = ideas_mod.validate(cards, dg, refs, usual, n or None)
        if not v["ok"]:
            return {"error": "cards rejected", "problems": v["errors"], "warnings": v["warnings"],
                    "checked_against": len(refs), "next": "fix exactly these problems and call save_ideas again"}
        new = ideas_mod.save_ideas(rdir, cards)
        return {"ok": True, "saved": [{"id": c["id"], "title": c["title"], "engine": c["engine"]} for c in new],
                "ideas_md": _where(rdir / "IDEAS.md"), "warnings": v["warnings"], "originality_refs": len(refs),
                "next": "review_ideas action=show, then let the member approve / tweak / reject each card"}
    return await S._call(ctx, "save_ideas", fn)


@mcp.tool(description="Ideas loop, step 3: the member picks. action=show returns the saved cards (new + to-tweak, or "
          "ids=[...]) formatted to read, plus `ask`: one question per card with choices approve / tweak / reject, "
          "and a 'pick your top 3' shortcut. Use your clarify/ask tool with buttons (one card at a time, or the "
          "shortcut), never decide for the member. action=decide records decisions=[{id, decision: approve|tweak|"
          "reject, note}] into IDEAS.md. Approved ideas feed the script stage (start_here stage=script shows them). "
          "Free.")
async def review_ideas(ctx: Context, action: str = "show", decisions: list[dict[str, Any]] | None = None,
                       ids: list[str] | None = None, project_dir: str = "") -> dict[str, Any]:
    def fn(member, h):
        a = (action or "show").strip().lower()
        rdir = research_dir(member, project_dir)
        doc = ideas_mod.load_ideas(rdir)
        if a == "show":
            want = {x.upper() for x in ids or []}
            cards = [c for c in doc["ideas"] if (c["id"] in want) if want] or \
                [c for c in doc["ideas"] if c.get("status") in ("new", "tweak")]
            if not cards:
                return {"cards": [], "approved": [c["id"] for c in doc["ideas"] if c.get("status") == "approved"],
                        "next": "no cards waiting: generate_ideas -> save_ideas first" if not doc["ideas"] else
                        "everything is decided: start_here stage=script"}
            return {"cards_md": "\n\n".join(ideas_mod.card_md(c) for c in cards),
                    "cards": [{k: c.get(k) for k in ("id", "title", "engine", "logline", "hooks", "length_s", "status")}
                              for c in cards],
                    "ask": [{"id": c["id"], "question": f"{c['id']}. {c['title']}: approve, tweak or reject?",
                             "choices": ["approve", "tweak (say what to change)", "reject"]} for c in cards],
                    "shortcut": {"question": "Or pick your top 3 (the rest are rejected)",
                                 "choices": [f"{c['id']}. {c['title']}" for c in cards], "multi_select": True, "max": 3},
                    "how": ("Show cards_md, then ask with your clarify/ask tool (buttons). One card at a time, or the "
                            "shortcut. Write the member's own words as the note. Then review_ideas action=decide "
                            "decisions=[{id, decision, note}]. Never decide for the member.")}
        if a == "decide":
            if not decisions:
                raise ValueError("decide needs decisions=[{id, decision: approve|tweak|reject, note}]")
            r = ideas_mod.decide(rdir, decisions)
            if r["problems"] and not r["recorded"]:
                return {"error": "nothing recorded", "problems": r["problems"]}
            nxt = ("start_here stage=script: write SCRIPT.md from the approved idea (its engine, hooks and cited "
                   "evidence), then originality_check + script_check" if r["approved"] else
                   "no approved idea yet: rewrite the tweak cards (save_ideas) or generate_ideas again")
            return {"recorded": r["recorded"], "problems": r["problems"],
                    "approved": [{"id": c["id"], "title": c["title"], "engine": c["engine"]} for c in r["approved"]],
                    "to_tweak": [{"id": c["id"], "note": c.get("note")} for c in r["to_tweak"]],
                    "ideas_md": _where(rdir / "IDEAS.md"), "next": nxt}
        raise ValueError("action must be show | decide")
    return await S._call(ctx, "review_ideas", fn)


# ---------------------------------------------------------------- doc, prompt, resource

S._register_resource("drama://guide/ideation", "ideation.md",
                     "Ideation guide: research workspace -> digest -> idea cards with cited evidence -> member review "
                     "-> script")


@mcp.prompt(name="ideas", description="Turn your research into idea cards with cited evidence, then let me pick")
def prompt_ideas(n: str = "10", project_dir: str = "") -> str:
    return (f"Run the ideas loop with the drama-studio tools{(' for ' + project_dir) if project_dir else ''}: "
            f"research_digest, then generate_ideas n={n}, write the cards exactly as the schema and rules say, "
            "save_ideas (fix every problem it returns), then review_ideas action=show and ask me about each card with "
            "buttons (approve / tweak / reject, or pick my top 3). Record my decisions with review_ideas "
            "action=decide. Never copy a reference ad's story.\n\n" + S._read(S.CONTENT / "ideation.md"))
