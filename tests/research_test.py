"""Research tools, offline: story scoring/ranking on fixture Reddit JSON, blocked fallback, product text extraction,
originality, scene-time parsing, breakdown_ad on a synthetic video with scene changes, the URL path with a mocked
downloader, remix_plan. No network (DRAMA_STUDIO_OFFLINE=1).

  uv run python tests/research_test.py
"""
import json, os, pathlib, re, shutil, subprocess, sys, tempfile

os.environ["DRAMA_STUDIO_OFFLINE"] = "1"
from drama_studio.engine import breakdown as bd, originality as orig, packs, product, stories, style  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
BRANDS = ("tulas", "carol", "morse", "0xroas", "aur\u00e9", "aure ")

TMP = pathlib.Path(tempfile.mkdtemp(prefix="drama-studio-research-"))


def ok(cond, label, extra=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
    if not cond:
        raise SystemExit(1)


def post(i, title, body, score, comments, sub="AITAH", nsfw=False):
    return {"kind": "t3", "data": {"id": f"p{i}", "title": title, "selftext": body, "score": score,
                                   "num_comments": comments, "subreddit": sub, "over_18": nsfw,
                                   "permalink": f"/r/{sub}/comments/p{i}/x/"}}


LISTING = {"kind": "Listing", "data": {"children": [
    post(1, "AITA for refusing to let my MIL wear white at my wedding?",
         "My mother in law announced she'd wear a white gown. My husband refused to back me. At the rehearsal she "
         "humiliated me in front of everyone during her toast. Turns out she had planned it with my SIL for months. "
         "Update: my husband finally saw the texts.", 12000, 4200),
    post(2, "My grandma left me her ring and my aunt is furious",
         "When grandma passed away the will left me her ring. My aunt accused me of stealing it and screamed at the "
         "funeral. I found out grandma wrote a letter explaining why.", 8000, 900, "TrueOffMyChest"),
    post(3, "Nice weather today", "Went for a walk. It was sunny.", 5000, 20, "offmychest"),
    post(4, "Low score drama", "My sister lied and cheated and betrayed me", 3, 2),
    post(5, "NSFW story", "my husband cheated", 9000, 3000, nsfw=True),
    post(1, "duplicate", "dup", 99999, 1),
]}}


def test_stories():
    ds = stories.drama_score("My MIL lied", "she screamed and refused. Turns out it was a secret", 1000, 600)
    ok(ds["score"] > 40 and "mil" in ds["roles"] and "turns out" in ds["reveal_markers"], "drama_score parts", ds["parts"])
    calm = stories.drama_score("Nice weather today", "Went for a walk.", 5000, 20)
    ok(calm["score"] < ds["score"], "calm post scores lower", f"{calm['score']} < {ds['score']}")
    tags = [t["engine"] for t in stories.tag_engines("my mother in law wore white at the wedding")]
    ok("in_law" in tags, "tag_engines: in-law", str(tags))
    ok(len(stories.ENGINES) == 12 and all(len(e["hook_types"]) >= 2 and e["product_role"] for e in stories.ENGINES.values()),
       "12 engines, each with product role + hook types")
    posts = stories.posts_from_listing(json.dumps(LISTING))
    ok(len(posts) == 6 and posts[0]["url"].startswith("https://www.reddit.com/r/AITAH/comments/"), "posts_from_listing")
    r = stories.find("wedding, ring", min_score=50, limit=10, reddit_json=json.dumps(LISTING))
    titles = [s["title"] for s in r["stories"]]
    print("  ranked:", [(s["title"][:30], s["drama_score"], s["engines"]) for s in r["stories"]])
    ok(r["source"] == "pasted reddit_json" and titles[0].startswith("AITA for refusing") and len(titles) == 3,
       "rank: drama first, low-score + nsfw + duplicate dropped", str(len(titles)))
    s0 = r["stories"][0]
    ok(len(s0["excerpt"]) <= 300 and "in_law" in s0["engines"] and "wedding" in s0["why_it_fits"]
       and s0["comments"] == 4200, "story fields: excerpt <= 300, engines, why, counts")
    ok("never copy" in r["note"], "inspiration note")
    r = stories.find("", engines=["inheritance_fight"], reddit_json=LISTING)
    ok([s["title"][:12] for s in r["stories"]] == ["My grandma l"], "engine filter", str([s["title"] for s in r["stories"]]))
    # blocked (offline) -> fallback with real URLs, no stories invented
    r = stories.find("gift, grandma", cache_base=TMP, use_cache=False)
    fb = r.get("fallback", {})
    ok(r["blocked"] and r["stories"] == [] and "offline" in r["reason"] and fb["json_urls"]
       and all("search.json" in u and "restrict_sr=1" in u and "sort=top" in u for u in fb["json_urls"])
       and "reddit_json" in fb["how"], "blocked/offline: clear reason + URLs for the agent, no stories",
       fb["json_urls"][0][:90])
    q = stories.build_queries("wedding", subs=["AITAH", "r/JUSTNOMIL"], timeframe="all", limit=10)
    ok(q["json_urls"] == ["https://www.reddit.com/r/AITAH+JUSTNOMIL/search.json?q=wedding&restrict_sr=1&sort=top&t=all"
                          "&limit=10"], "build_queries: multi-sub search URL", q["json_urls"][0])
    # cache: a cached response is served offline
    url = stories.build_queries("cached", limit=40)["json_urls"][0]
    import hashlib, time
    cf = TMP / "cache" / f"reddit-{hashlib.sha1(url.encode()).hexdigest()[:20]}.json"
    cf.parent.mkdir(exist_ok=True)
    cf.write_text(json.dumps({"at": time.time(), "url": url, "data": LISTING}))
    r = stories.find("cached", cache_base=TMP, min_score=0)
    ok(r.get("from_cache") and r["count"] >= 3, "24 h cache served without network", f"{r.get('count')} stories")
    # Reddit 403 -> free archive fallback (mocked: no network)
    au = stories.archive_urls("wedding, ring, gift", subs=["AITAH", "JUSTNOMIL"], timeframe="year")
    ok(len(au) == 4 and all("api.pullpush.io" in u and "sort_type=score" in u and "after=" in u for u in au),
       "archive_urls: one sub x one term (max 2 terms), sorted by score", au[0][-90:])
    real = stories.fetch_json

    def fake(url, cache_base=None, use_cache=True, timeout=20):
        if "reddit.com" in url:
            raise stories.Blocked("www.reddit.com blocked the request (403)")
        return {"data": [c["data"] for c in LISTING["data"]["children"]]}, False
    stories.fetch_json = fake
    try:
        r = stories.find("wedding", subs=["AITAH"], min_score=50)
    finally:
        stories.fetch_json = real
    ok(r["source"].startswith("PullPush") and r["count"] == 3 and "archive" in r["archive_note"],
       "Reddit 403 -> PullPush archive results, labelled as archive snapshots", r["source"])
    ok("Story engines" in stories.engines_md() and "In-law conflict" in stories.engines_md(), "engines_md resource")


REVIEWS = """5 stars. I bought this for my mom's birthday and she cried when she opened it. She never takes it off.

5 stars. Perfect gift for my wife on our anniversary. The engraving was beautiful and she said it means the world to her.

4 stars. I always struggle to find gifts for my dad. Finally something he actually wears every day.

1 star. Looked cheap and the chain broke after two weeks. Not worth the price.

2 stars. Shipping took forever and arrived late for Christmas. The engraving was spelled wrong.

1 star. Smaller than the photos. Customer service never responded to my refund request.

5 stars. Got it in memory of my grandmother who passed away. Now I keep her close every day.

5 stars. Over 10,000 customers can't be wrong, my sister said. Bought it for her graduation and she loved it."""


def test_product():
    a = product.analyze(REVIEWS, "engraved necklace")
    occ = [o["occasion"] for o in a["gift_occasions"]]
    objs = [o["objection"] for o in a["objections"]]
    print("  occasions:", occ, "objections:", objs, "angles:", [x["engine"] for x in a["angles"]])
    ok(a["negative_reviews"] == 3, "negative reviews from star ratings", str(a["negative_reviews"]))
    ok({"birthday", "anniversary", "christmas", "memorial", "graduation"} <= set(occ), "gift occasions")
    ok({"quality", "shipping / delivery", "personalization errors", "customer service"} <= set(objs),
       "objections from negative reviews")
    ok(all(q in REVIEWS for q in a["buyer_phrases"]) and a["buyer_phrases"], "buyer phrases are verbatim",
       a["buyer_phrases"][0])
    ok(any("struggle" in p for p in a["pain_points"]), "pain points")
    ok(any("cried" in d or "never takes it off" in d for d in a["desires_outcomes"]), "desires / outcomes")
    ok(len(a["proof_claims"]) == 1 and "10,000" in a["proof_claims"][0] and "verify" in a["proof_note"],
       "proof claims only what's in the text", a["proof_claims"][0])
    ok("grief_loss" in [x["engine"] for x in a["angles"]], "angles mapped to engines")
    a2 = product.analyze("I love it. My daughter wears it every day. Great gift for her birthday.", "x")
    ok(a2["proof_claims"] == [] and "none" in a2["proof_note"], "no proof in text -> none")
    md = product.facts_md(a, "engraved necklace", "https://www.amazon.com/dp/B0ABCDEFGH")
    from drama_studio.engine.scriptfmt import parse_facts
    f = parse_facts(md)
    ok(f.get("product") == "engraved necklace" and "brand" not in f and f.get("proof") == "none"
       and f"- Buyer's own words: \"{a['buyer_phrases'][0]}\"" in md and "Proof claims found" in md,
       "FACTS draft: product + buyer words filled, brand left to fill, proof none until verified")
    p = product.plan("engraved necklace", "https://www.amazon.com/dp/B0ABCDEFGH/ref=x")
    us = [u["url"] for u in p["urls"]]
    ok(any("product-reviews/B0ABCDEFGH/?filterByStar=critical&sortBy=recent" in u for u in us)
       and any("tiktok.com/search" in u for u in us) and any("reddit.com/search" in u for u in us)
       and any("youtube.com/results" in u for u in us), "research plan: exact URLs", f"{len(us)} urls")


REF = """You came to my wedding in white. Everyone saw it. I told you a hundred times this was my day and you
smiled like you had already won. Margaret, you planned this with Diane for months and I have the texts to prove it."""
SCRIPT_CLOSE = """BEAT 1: Hall, night
MAGGIE: You came to my wedding in white.
MAGGIE: I told you a hundred times this was my day and you smiled like you had already won.
"""
SCRIPT_OWN = """BEAT 1: Garage, morning
TOM: Dad, why is your old toolbox in the trash?
LEO: It's junk now. Nobody uses it.
Tom opens the lid and finds a folded drawing he made at six.
TOM: You kept this the whole time.
"""


def test_originality():
    r = orig.check(SCRIPT_CLOSE, REF)
    print("  close:", r["overlap_pct"], r["longest_shared_words"], r["reasons"])
    ok(r["verdict"] == "too_close" and r["longest_shared_words"] >= 10 and len(r["lines_to_rewrite"]) == 2,
       "copied lines -> too_close with lines to rewrite", r["longest_shared_phrase"][:60])
    r = orig.check(SCRIPT_OWN, REF)
    ok(r["verdict"] == "original" and r["overlap_pct"] == 0 and not r["lines_to_rewrite"], "own script -> original")
    r = orig.check("BEAT 1: Room\nMARGARET: Hand me the keys before Diane gets home tonight.\n", REF)
    ok(r["verdict"] == "original" and set(r["shared_names"]) == {"Margaret", "Diane"} and r["warnings"],
       "shared character names flagged", str(r["shared_names"]))
    words = json.dumps({"words": [{"w": w, "s": i * 0.3, "e": i * 0.3 + 0.2} for i, w in enumerate(REF.split())]})
    r = orig.check(SCRIPT_CLOSE, words)
    ok(r["verdict"] == "too_close", "reference as words.json works")
    m = orig.check_many(SCRIPT_OWN, [("a", REF), ("b", SCRIPT_CLOSE)])
    ok(m["verdict"] == "original" and len(m["results"]) == 2, "check_many over several references")
    # threshold edge: ~one shared 6-word phrase in a longer script stays original
    long_own = SCRIPT_OWN + "LEO: Fine. I told you a hundred times, son. Put it in the truck and drive.\n"
    r = orig.check(long_own, REF)
    ok(r["longest_shared_words"] < 10, "short shared phrase measured", f"{r['overlap_pct']}% run {r['longest_shared_words']}")


SHOWINFO = """[Parsed_showinfo_1 @ 0x1] n:   0 pts:  24576 pts_time:2.00000 duration: 512 fmt:yuv420p
[Parsed_showinfo_1 @ 0x1] n:   1 pts:  24600 pts_time:2.05000 duration: 512
[Parsed_showinfo_1 @ 0x1] n:   2 pts:  49152 pts_time:4.0 duration: 512
frame=  2 fps=0.0 q=-0.0 Lsize=N/A time=00:00:06.00
[Parsed_showinfo_1 @ 0x1] n:   3 pts:  10 pts_time:0.04 duration: 512
"""


def make_synthetic(path):
    """3 visually different shots (testsrc 2 s, red 1.5 s, testsrc2 2.5 s) with a tone in the middle."""
    parts = []
    for i, (src, d) in enumerate((("testsrc=s=360x640:r=24", 2), ("color=c=red:s=360x640:r=24", 1.5),
                                  ("testsrc2=s=360x640:r=24", 2.5))):
        p = TMP / f"part{i}.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"{src}:d={d}", "-f", "lavfi",
                        "-i", f"sine=f=440:d={d}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar",
                        "44100", "-shortest", str(p)], check=True)
        parts.append(p)
    lst = TMP / "parts.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(path)], check=True)
    return path


def test_breakdown():
    ok(bd.parse_scene_times(SHOWINFO) == [2.0, 4.0], "parse_scene_times: drops near-zero + too-close repeats")
    sh = bd.shots_from_cuts([2.0, 3.5, 3.6], 6.0)
    ok([(s["start"], s["end"]) for s in sh] == [(0.0, 2.0), (2.0, 3.6), (3.6, 6.0)], "shots_from_cuts merges tiny shots",
       str([(s["start"], s["end"]) for s in sh]))
    ok(bd.slug_for("https://www.tiktok.com/@someone/video/7312345678901234567") == "tiktok-7312345678901234567"
       and bd.slug_for("/x/My Ad.mp4") == "my-ad", "slug_for URL + file")
    vid = make_synthetic(TMP / "ref ad.mp4")
    proj = TMP / "project"
    r = bd.run(str(vid), str(proj), transcribe="silence")
    print("  stats:", r["stats"])
    shots = json.loads(pathlib.Path(r["breakdown_json"]).read_text())["shots"]
    print("  shots:", [(s["start"], s["end"]) for s in shots])
    ok(r["shots"] == 3 and abs(shots[1]["start"] - 2.0) < 0.1 and abs(shots[2]["start"] - 3.5) < 0.1,
       "breakdown_ad: 3 shots found at ~2.0 s and ~3.5 s")
    ok(r["dir"] == str((proj / "research" / "ref-ad").resolve()) and all(pathlib.Path(f).is_file() for f in r["frames"])
       and pathlib.Path(r["shots_sheet"]).is_file() and pathlib.Path(r["hook_strip"]).is_file() and r["pack_sheets"],
       "breakdown_ad: research/<slug>/ with frames, shots sheet, hook strip, contact sheets")
    st = r["stats"]
    ok(abs(st["total_s"] - 6.0) < 0.15 and st["shots_per_min"] == round(3 / st["total_s"] * 60, 1)
       and st["shots_in_first_3s"] == 2 and "speech_share" in st, "pacing stats", f"{st['shots_per_min']}/min")
    md = pathlib.Path(r["breakdown_md"]).read_text()
    ok(all(k in md for k in ("Hook (0-3 s)", "The turn", "Product entry", "Payoff", "Close / CTA", "Engine:",
                             "shots/min", "| 3 |")) and r["transcript_mode"] == "silencedetect"
       and "transcribe" in md, "BREAKDOWN.md template + transcript todo")
    # URL path with a mocked downloader (no network)
    def fake_dl(url, dest):
        p = pathlib.Path(dest) / "source.mp4"
        shutil.copy(vid, p)
        return p, {"title": "fixture ad", "webpage_url": url}
    r2 = bd.run("https://www.tiktok.com/@x/video/7300000000000000001", str(proj), downloader=fake_dl,
                transcribe="none")
    ok(r2["dir"].endswith("research/tiktok-7300000000000000001") and r2["video_deleted"] and r2["video"] is None
       and not (pathlib.Path(r2["dir"]) / "source.mp4").exists() and pathlib.Path(r2["shots_sheet"]).is_file()
       and r2["shots"] == 3 and r2["source_meta"]["title"] == "fixture ad" and r2["disk_mb"] >= 0,
       "URL path (mocked download) -> same pipeline; the downloaded video is deleted after (keep_video=false)")
    r3 = bd.run("https://www.tiktok.com/@x/video/7300000000000000001", str(proj), downloader=fake_dl,
                transcribe="none", keep_video=True)
    ok(r3["video"].endswith("source.mp4") and pathlib.Path(r3["video"]).is_file(), "keep_video=true keeps the download")
    ok(vid.is_file(), "a local source file is never deleted")
    try:
        bd.download_video("https://example.com/a.mp4", TMP / "dl")
        ok(False, "offline download must raise")
    except RuntimeError as e:
        ok("offline" in str(e), "real downloader refuses offline with a clear error")
    # remix
    b = json.loads(pathlib.Path(r["breakdown_json"]).read_text())
    facts = "- Brand: Lumen\n- Product: engraved necklace\n- Buyer: adult kids buying for mom, memorial gifts\n"
    rp = bd.remix(b, facts, target_s=30)
    names = [x["beat"] for x in rp["skeleton"]]
    engines = [d["engine"] for d in rp["directions"]]
    print("  remix:", [(x["beat"], x["target_s"]) for x in rp["skeleton"]], engines)
    ok(names == ["hook", "setup", "turn", "product_entry", "payoff", "close"]
       and abs(sum(x["share"] for x in rp["skeleton"]) - 1) < 0.02 and len(set(engines)) == 3,
       "remix_plan: 6 beats summing to 100%, 3 different engines")
    ok("grief_loss" in engines and "engraved necklace" in rp["directions"][0]["product_drives_plot"] + json.dumps(rp),
       "directions fitted to FACTS")
    b["engine"] = engines[0]
    b["beats"] = {"hook": [0, 1.5], "setup": [1.5, 2], "turn": [2, 3.5], "product_entry": [3.5, 4.5],
                  "payoff": [4.5, 5.5], "close": [5.5, 6.0]}
    rp2 = bd.remix(b, facts)
    ok(engines[0] not in [d["engine"] for d in rp2["directions"]] and rp2["skeleton"][0]["source"] == "marked"
       and rp2["skeleton"][0]["end_s"] == 1.5, "marked beats used; reference engine excluded from directions")
    other = bd.remix(b, "- Brand: Northpaw\n- Product: dog bed\n- Buyer: new puppy owners, christmas\n")
    ok([d["engine"] for d in other["directions"]] != [d["engine"] for d in rp2["directions"]],
       "different FACTS -> different directions")


def test_style_prefs():
    posts = [{"id": f"p{i}", "title": t, "body": b, "score": 500, "comments": 200, "sub": "AITAH", "over_18": False,
              "url": f"https://reddit.com/{i}"} for i, (t, b) in enumerate([
        ("My grandma passed away and I found her letters", "We buried her last week. The funeral was hard."),
        ("My late dad left a voicemail I never heard", "He passed away in May; grief hits at night."),
        ("My husband cheated with my best friend", "Found texts, the affair went on for a year."),
        ("My MIL ruined our wedding", "My mother in law wore white at the wedding.")])]
    r = stories.rank(posts, "", None, 0, 2, prefer=["grief_loss"])
    ok(len(r) == 2 and r[0]["your_style"] and any(not x["your_style"] and x.get("outside_your_style") for x in r),
       "find_stories ranking: preferred engine first, one story outside it kept", str([x["engines"][:1] for x in r]))
    b = {"slug": "ref", "duration": 30, "shots": [{"start": 0}, {"start": 10}, {"start": 20}], "pacing": {}}
    rp = bd.remix(b, "- Product: blanket\n", prefer=["grief_loss", "second_chance", "betrayal"], avoid=["in_law"])
    es = [d["engine"] for d in rp["directions"]]
    ok(len(set(es)) == 3 and sum(e in ("grief_loss", "second_chance", "betrayal") for e in es) == 2 and "in_law" not in es,
       "remix: 2 preferred + 1 outside, avoided engine skipped", str(es))
    t = style.update(style.template(), {"pacing": {"Default pace": "brisk"}})
    ok(style.defaults(t)["pace"] == "brisk" and style.section_key("Hooks that worked FOR ME") == "hooks_worked",
       "style: update + section names")


def test_presets_and_wheel():
    mdir = ROOT / "src" / "drama_studio" / "music"
    data = json.loads((mdir / "presets.json").read_text())
    need = {"id", "title", "file", "duration", "mood", "best_for", "start_at", "level_db", "fade_in", "fade_out",
            "loop_ok", "swells", "quiet_intro", "lufs"}
    ps = data["presets"]
    ok(len(ps) == 6 and all(need <= set(p) for p in ps) and len({p["id"] for p in ps}) == 6
       and all((mdir / p["file"]).is_file() and 0 <= p["start_at"] < p["duration"] for p in ps)
       and all(s["at"] < p["duration"] for p in ps for s in p["swells"]), "presets.json valid, every file present")
    blob = json.dumps(data).lower()
    ok(not any(b in blob for b in BRANDS), "presets.json has no brand names")
    uv = shutil.which("uv") or str(pathlib.Path.home() / ".hermes" / "bin" / "uv")
    out = TMP / "wheel"
    r = subprocess.run([uv, "build", "--wheel", "--out-dir", str(out), str(ROOT)], capture_output=True, text=True,
                       timeout=300)
    ok(r.returncode == 0, "uv build --wheel", (r.stderr or "")[-300:])
    import zipfile
    whl = next(out.glob("drama_studio-*.whl"))
    names = set(zipfile.ZipFile(whl).namelist())
    missing = [p["file"] for p in ps if f"drama_studio/music/{p['file']}" not in names]
    ok(not missing and "drama_studio/music/presets.json" in names and "drama_studio/engine/style.py" in names,
       "every preset file is in the built wheel", f"{whl.name} {whl.stat().st_size / 1e6:.1f} MB")
    need = [f"drama_studio/packs/tulas/{n}" for n in ("pack.json", "FACTS.md", "STYLE.seed.md", "RULES.md")] + [
        f"drama_studio/packs/tulas/photos/{p['file']}" for p in packs.meta("tulas")["photos"]]
    ok(all(n in names for n in need) and "drama_studio/engine/packs.py" in names,
       "tulas pack (texts + every photo) is in the built wheel", str([n for n in need if n not in names]))


def test_packs():
    ok("tulas" in packs.ids() and any(p["id"] == "tulas" and p["name"] == "Tulas" and p["summary"]
                                      for p in packs.list_packs()), "packs: tulas loads (id, name, summary)")
    m = packs.meta("tulas")
    ok({"id", "name", "product", "summary", "version", "photos"} <= set(m) and m["id"] == "tulas",
       "pack.json has id, name, product, summary, version, photos")
    t = packs.texts("tulas")
    ok(all(t[k].strip() for k in ("facts", "style_seed", "rules")), "FACTS.md, STYLE.seed.md, RULES.md present")
    ph = packs.photos("tulas")
    size = sum(p["path"].stat().st_size for p in ph)
    ok(len(ph) == 6 and all(p["shows"] and p["path"].suffix == ".jpg" for p in ph) and size < 3e6,
       "6 described JPEG photos, total under 3 MB", f"{size / 1e6:.2f} MB")
    from PIL import Image
    ok(all(max(Image.open(p["path"]).size) <= 1600 and not Image.open(p["path"]).getexif() for p in ph),
       "photos max 1600 px, no EXIF metadata")
    pdir = packs.PACKS_DIR
    blob = " ".join(f.read_text(errors="ignore") for f in pdir.rglob("*") if f.is_file() and f.suffix in (".md", ".json"))
    names = " ".join(str(f.relative_to(pdir)) for f in pdir.rglob("*"))
    ok("carol" not in (blob + names).lower(), "no 'Carol' anywhere in packs")
    ok(m.get("competitor_brands") == ["Resilia", "Lymphoria", "Avera", "Ryze", "Vera's Copper"]
       and len(m.get("competitor_keywords", [])) == 4 and m["competitor_domains"]["Avera"] == "avera-paris.com",
       "tulas pack: 5 competitor brands (+ their domains) + 4 keywords (secondary)")
    claim = re.compile(r"\b14\s?k(?:t|arat)?\b|\bgold[- ]filled\b", re.I)
    tdir = pdir / "tulas"
    rules = (tdir / "RULES.md").read_text()
    never = rules[rules.index("## Never say"):]
    rest = rules[:rules.index("## Never say")] + " ".join(
        f.read_text(errors="ignore") for f in tdir.rglob("*") if f.is_file() and f.suffix in (".md", ".json", ".html")
        and f.name != "RULES.md")
    ok(not claim.search(rest) and re.search(r"gold\[- \]filled", never) and "14" in never,
       "tulas pack: no '14K' / 'gold filled' claim outside the RULES never-say list", str(claim.findall(rest)))
    ok("TOO-lus" in t["style_seed"] and "$" not in t["facts"] and "Brand pack: tulas" in t["style_seed"],
       "tulas: pronunciation in the seed, no dollar price in the facts")
    d = style.defaults(t["style_seed"])
    ok(d["pronunciation"] == {"Tulas": "TOO-lus"} and d["brand_pack"] == "tulas" and d["brand"] == "Tulas",
       "STYLE.seed parses: pronunciation + brand pack")
    # merge keeps the member's answers, fills empty sections only
    mine = style.update(style.template(), {"audience": {"Age": "25-40", "Gender": "men"}, "tone": "funny / petty",
                                            "angles": ["cheating / betrayal"]})
    new, filled, kept = packs.merge_style(mine, t["style_seed"], "tulas")
    nd = style.defaults(new)
    ok(nd["audience"]["age"] == "25-40" and nd["angles"] == ["cheating / betrayal"] and "funny / petty" in new
       and {"audience", "angles"} <= set(kept) and {"brand_product", "offer_claims", "pronunciation"} <= set(filled)
       and nd["brand"] == "Tulas" and packs.active(new) == "tulas" and nd["pronunciation"] == {"Tulas": "TOO-lus"},
       "STYLE merge keeps existing answers, fills empty sections, records the pack", f"filled={filled} kept={kept}")
    new2, f2, _ = packs.merge_style(new, t["style_seed"], "tulas")
    ok(new2 == new and not f2, "STYLE merge is idempotent")
    fresh, f3, k3 = packs.merge_style("", t["style_seed"], "tulas")
    ok("angles" in f3 and not k3 and "secrets and betrayal" in fresh, "STYLE merge into an empty STYLE.md takes the seed")
    # untouched template placeholders count as EMPTY everywhere (summary, defaults, interview, use_pack)
    tpl = style.template()
    sm = style.summary(tpl)
    ok(not sm["filled"] and "angles" in sm["empty"] and "pacing" in sm["empty"] and not sm.get("angles")
       and not sm.get("preferred_engines") and len(style.questions_to_ask(tpl)) == len(style.QUESTIONS),
       "untouched template: nothing filled, no angles/engines read, interview asks everything", str(sm))
    ok(style.empty_sections(tpl) == packs.empty_sections(tpl) and packs.section_empty is style.section_empty,
       "one emptiness check shared by style + packs")
    part = style.update(tpl, {"tone": "quiet and real", "angles": ["grief"]})
    sp = style.summary(part)
    asked = {q["section"] for q in style.questions_to_ask(part)}
    ok({"tone", "angles"} <= set(sp["filled"]) and "look" in sp["empty"] and not {"tone", "angles"} & asked
       and "look" in asked and sp["angles"] == ["grief"], "partly filled: only untouched sections still to ask", str(sp))
    # tulas seed: pace stays unanswered so the interview asks it; target length kept
    sd = style.defaults(fresh)
    pq = [q for q in style.questions_to_ask(fresh) if q["section"] == "pacing"]
    ok("pacing" in packs.empty_sections(fresh) and "pacing" in style.summary(fresh)["empty"] and sd["pace"] == ""
       and sd["target_s"] == 90 and pq and "90-150" in pq[0]["ask"] and "Target length: 90-150" in fresh,
       "tulas seed: target length kept, default pace still asked", str(pq))
    paced = style.update(fresh, {"pacing": {"Default pace": "heavy"}})
    ok("pacing" not in packs.empty_sections(paced) and style.defaults(paced)["pace"] == "heavy"
       and "Target length: 90-150" in paced, "answering pace clears it from the interview, keeps target length")
    # never-say rules
    bad = ("BEAT 1: Kitchen\nANNA: It was $36 and the gift box included.\nANNA: Over 5,000 happy customers, 900 reviews."
           "\nOn screen: up to 12 letters, solid gold\nBEAT 2: Car\nANNA: Tulas, buy 2 get 1 free, links below.")
    w = packs.check_rules(bad, "tulas")
    for lab in ("dollar", "gift box", "customer", "invented reviews", "letter", "materials"):
        ok(any(lab in x.lower() for x in w), f"pack rules warn: {lab}")
    good = ("BEAT 1: Kitchen\nANNA: It has over 1,700 five-star reviews, 4.97 stars, and it's mine.\n"
            "Mom opens the gift box.\nBEAT 2: Car\nANNA: Tulas Morse code necklace, buy 2 get 1 free, free shipping, "
            "links below.")
    ok(not packs.check_rules(good, "tulas"), "pack rules: allowed proof + showing the gift box are clean",
       str(packs.check_rules(good, "tulas")))
    try:
        packs.meta("../music")
        ok(False, "bad pack id refused")
    except ValueError:
        ok(True, "bad pack id refused")
    ok(packs.photo_path("tulas", "pack.json") is None and packs.photo_path("..", "x.jpg") is None,
       "photo_path only returns listed photos")


# ---------------------------------------------------------------- Research v2 (offline: fixtures, fake fetchers)

def test_adlib():
    import research_v2_fixtures as fx
    from drama_studio.engine import adlib
    # cost plan + caps
    pl = adlib.plan(["gift necklace", "memorial gift"], "keyword", "us", pages=50, max_pages=3)
    ok(pl["est_credits"] == 6 and pl["pages_per_query"] == 3 and pl["requests"][0]["params"]["media_type"] == "VIDEO"
       and pl["requests"][0]["params"]["status"] == "ACTIVE" and pl["requests"][0]["params"]["country"] == "US"
       and pl["requests"][0]["endpoint"].endswith("/search/ads"), "plan: pages capped by max_pages, credits = pages",
       str(pl["est_credits"]))
    ok(adlib.plan(["x"], pages=99, max_pages=99)["pages_per_query"] == adlib.MAX_PAGES_CAP, "plan: hard cap 20 pages")
    ok(adlib.DEFAULT_MODE == "brand" and adlib.plan(["Some Brand"])["requests"][0]["params"].get("query")
       == "Some Brand", "plan: brand is the default mode (search every ad naming the brand, filtered after)")
    plb = adlib.plan(["A", "B", "C", "D"], pages=2, max_pages=3)
    ok(plb["est_credits"] == 8 and len(plb["requests"]) == 4, "plan: brands list -> one query per brand, cost = pages x "
       "brands", str(plb["est_credits"]))
    # brand-first defaults: saved list > pack > STYLE line; own brand never in it; none -> []
    tb = packs.meta("tulas")["competitor_brands"]
    q, src = adlib.default_brands(None, tb + ["Tulas"], "", ["Tulas"])
    ok([x["q"] for x in q] == tb and src == "brand pack", "default brands: pack brands, own brand dropped")
    q, src = adlib.default_brands({"brands": [{"name": "X Shop", "page_id": "77"}]}, tb, "", ["Tulas"])
    ok(q == [{"q": "77", "mode": "page_id", "name": "X Shop"}] and src == "research/competitors.json",
       "default brands: the saved competitor list wins (page_id kept)")
    q, src = adlib.default_brands({}, [], "## My reference ads\n- Competitors to watch: Alpha, Beta; Tulas\n", ["tulas"])
    ok([x["q"] for x in q] == ["Alpha", "Beta"] and src == "STYLE.md", "default brands: STYLE.md 'Competitors to watch'")
    ok(adlib.default_brands(None, [], "", ["Tulas"]) == ([], ""), "default brands: none -> empty (tool asks the member)")
    rows = [{"id": "1", "page": "Tulas Jewelry"}, {"id": "2", "page": "Resilia"}, {"id": "3", "page": "Tulasi Shop"}]
    ok([r["id"] for r in adlib.exclude_own(rows, ["Tulas"])] == ["2", "3"], "own brand excluded from results (whole word)")
    pb = adlib.plan(["Some Brand"], "brand")["requests"][0]
    pp = adlib.plan(["12345"], "page_id")["requests"][0]
    ok(pb["params"].get("query") == "Some Brand" and pp["params"].get("pageId") == "12345"
       and pb["endpoint"].endswith("/search/ads") and pp["endpoint"].endswith("/company/ads"),
       "plan: brand -> ad search by name (brand_filter after), page_id -> company ads by pageId")
    # no key -> refused before any call
    calls = []
    try:
        adlib.pull("", pl, fetch=lambda *a: calls.append(a))
        ok(False, "pull without key refused")
    except adlib.NoKey:
        ok(not calls, "pull without key refused, no call made")
    # fake fetcher: pagination with cursor, raw pages saved
    pages = {None: fx.COMPANY_PAGE_1, "CUR2": fx.COMPANY_PAGE_2}
    seen = []

    def fake(key, path, params):
        seen.append((path, dict(params)))
        assert key == "test-sc-key"
        return pages[params.get("cursor")]
    got = adlib.pull("test-sc-key", adlib.plan(["111"], "page_id", pages=5, max_pages=5), TMP / "raw", fetch=fake,
                     pause=0)
    ok(got["calls"] == 2 and got["credits_charged"] == 2 and len(got["raw"]) == 6 and seen[1][1].get("cursor") == "CUR2"
       and len(list((TMP / "raw").glob("*.json"))) == 2, "pull: follows the cursor, stops at the end, saves raw pages")
    rows = adlib.normalize(got["raw"])
    r1 = next(r for r in rows if r["id"] == "1001")
    ok(len(rows) == 5 and r1["page"] == "Generic Jewelry Co" and r1["days_live"] in (119, 120, 121)
       and r1["copies"] == 1 and r1["platforms"] == ["facebook", "instagram"] and r1["media"] == "video"
       and r1["video_url"].endswith("1001.mp4") and r1["thumbnail"].endswith("1001_n.jpg") and r1["cta"] == "Shop Now"
       and r1["landing_url"].endswith("/products/1001") and r1["ad_library_url"].endswith("?id=1001")
       and "could not speak" in r1["body"], "normalize: every field from the ScrapeCreators shape", str(r1)[:120])
    ok(next(r for r in rows if r["id"] == "1005")["media"] == "image", "normalize: image ads typed as image")
    # rank
    rk = adlib.rank(rows)
    ids = [r["id"] for r in rk]
    new = next(r for r in rk if r["id"] == "1002")
    ok("new_and_scaling" in new["flags"] and any("NEW AND SCALING" in w for w in new["why"]),
       "rank: launched 8 days ago with 12 copies -> new_and_scaling + reason", str(new["why"]))
    ok("1004" not in ids and next(r for r in rk if r["id"] == "1003")["variants_seen"] == 2,
       "rank: copies of one creative (collation_id) collapse to the best row", str(ids))
    old = next(r for r in rk if r["id"] == "1001")
    ok(old["days_live"] in (119, 120, 121) and old["score"] == round(old["days_live"] / 3, 1)
       and any(f"live {old['days_live']} days: +" in w for w in old["why"]) and "proven_long_runner" in old["flags"],
       "rank: days live points explained (~120 days -> ~+40)", str(old["why"][:2]))
    ok(ids[0] == "1002" and rk[0]["rank"] == 1, "rank: new + scaling beats an old single-copy ad", str(ids))
    s_long, why_long, fl = adlib.score({"days_live": 30, "copies": 2, "media": "video", "duration_s": 80})
    s_short, _, _ = adlib.score({"days_live": 30, "copies": 2, "media": "video", "duration_s": 20})
    ok("long_form" in fl and s_long == s_short + 25, "rank: long-form video bonus (+25 at 60 s+)", str(why_long))
    # search shape + save + board
    srows = adlib.normalize(fx.SEARCH_PAGE["searchResults"], query="gift")
    saved = adlib.save(srows, TMP / "research", "meta", "gift necklace")
    doc = json.loads(pathlib.Path(saved["ads_json"]).read_text())
    board = pathlib.Path(saved["board_md"]).read_text()
    ok(saved["ads_json"].endswith("research/ads/meta/gift-necklace/ads.json") and doc["count"] == 3
       and "![thumb](" in board and "Ad Library](https://www.facebook.com/ads/library/?id=2001)" in board
       and "Why:" in board and "new_and_scaling" in board, "save: ads.json + board.md with thumbnails, links, reasons")
    # free fallback URLs
    fb = adlib.fallback(["mother in law gift"])
    u = fb["urls"][0]["url"]
    ok(u.startswith("https://www.facebook.com/ads/library/?") and "active_status=active" in u and "media_type=video" in u
       and "q=mother+in+law+gift" in u and "country=US" in u and "manual" in " ".join(fb["how"]),
       "fallback: exact Meta Ad Library URL (active, video, keyword) + paste-back steps", u[:100])
    ok("view_all_page_id=987" in adlib.meta_urls("987", "page_id")[0]["url"], "fallback: page id URL")
    tt = adlib.tiktok_urls("gift")
    ok(any("creativecenter" in x["url"] for x in tt) and any("tiktok.com/search" in x["url"] for x in tt),
       "tiktok: Creative Center + search URLs")
    # manual paste: copied Ad Library cards + a TikTok line
    mr = adlib.parse_manual(fx.PASTED_CARDS)
    m1 = next(r for r in mr if r["id"] == "3001")
    m2 = next(r for r in mr if r["id"] == "3002")
    m3 = next(r for r in mr if r["id"].startswith("u"))
    ok(len(mr) == 3 and m1["days_live"] == 50 and m1["copies"] == 12 and m1["page"] == "Example Necklace Brand"
       and m1["ad_library_url"].endswith("?id=3001") and "family went silent" in m1["body"],
       "manual: Ad Library card -> start date, days live, copies, page, link, text", str(m1)[:120])
    ok(m2["days_live"] == 6 and m2["copies"] == 8 and m2["duration_s"] == 82, "manual: second card + length")
    ok(m3["days_live"] == 45 and m3["copies"] == 3 and "tiktok.com" in m3["video_url"], "manual: URL line with notes")
    mrk = adlib.rank(mr)
    ok("new_and_scaling" in next(r for r in mrk if r["id"] == "3002")["flags"], "manual: ranked the same way")
    js = adlib.parse_manual(json.dumps(fx.SEARCH_PAGE))
    ok(len(js) == 3 and js[0]["source"] == "manual" and js[0]["copies"] == 30, "manual: pasted ScrapeCreators JSON")
    flat = adlib.parse_manual(json.dumps([{"url": "https://www.facebook.com/ads/library/?id=4001", "page": "X",
                                           "days": 33, "copies": 2}]))
    ok(flat[0]["id"] == "4001" and flat[0]["days_live"] == 33, "manual: pasted flat JSON rows")
    try:
        adlib.parse_manual("")
        ok(False, "manual: empty refused")
    except ValueError:
        ok(True, "manual: empty paste refused")
    # fetch_top: fake runner + the real breakdown pipeline on a local synthetic video
    calls = []

    def runner(src, proj, slug, out_dir):
        calls.append((src, slug, str(out_dir)))
        if "2002" in src:
            raise RuntimeError("HTTP 403 expired")
        return {"breakdown_json": str(out_dir / "breakdown.json"), "stats": {"total_s": 75.0}}
    rk2 = adlib.rank(srows)
    f = adlib.fetch_top(rk2, 2, str(TMP), runner, research_dir=TMP / "research")
    ok(f["asked"] == 2 and f["ok"] == 1 and calls[0][1].startswith("ad-") and "/research/breakdowns/ad-" in calls[0][2]
       and any(not x["ok"] and "expire" in x["fix"] for x in f["fetched"]),
       "fetch_top: runs the pipeline per ad into research/breakdowns/, reports expired URLs")
    vid = TMP / "fetch-src.mp4"
    make_synthetic(vid)
    real = adlib.fetch_top([{"id": "5001", "video_url": str(vid)}], 1, str(TMP / "proj"),
                           lambda s_, p_, sl, od: bd.run(s_, p_, sl, transcribe="none", out_dir=od),
                           research_dir=TMP / "proj" / "research")
    bdj = TMP / "proj" / "research" / "breakdowns" / "ad-5001" / "breakdown.json"
    ok(real["ok"] == 1 and bdj.is_file() and (bdj.parent / "BREAKDOWN.md").is_file(),
       "fetch_top: real breakdown_ad pipeline writes research/breakdowns/ad-<id>/", str(real["fetched"][0])[:120])


def test_results():
    import research_v2_fixtures as fx
    from drama_studio.engine import results as rs
    cands = [{"slug": "the-toast", "title": "The Toast at Dinner", "kind": "ad folder"},
             {"slug": "grandmas-last-letter", "title": "Grandma's Last Letter", "kind": "idea"}]
    r = rs.import_rows(fx.CREATOR_TABLE, "creator dashboard", cands)
    c = r["columns"]
    ok(c["ad"] == "Video" and c["views"] == "Views" and c["revenue"] == "GMV" and c["orders"] == "Orders"
       and c["earnings"] == "Est. commission" and c["date"] == "Posted", "results: creator-dashboard columns mapped",
       str(c))
    top = r["ads"][0]
    ok(r["rank_by"] == "revenue" and top["ad"] == "The Toast at Dinner" and top["revenue"] == 1640.5
       and top["orders"] == 41 and top["rows"] == 2 and top["views"] == 150000 and r["rows_skipped"] == 1,
       "results: rows of one ad summed, Total row skipped, ranked by GMV", str(top)[:140])
    g = next(a for a in r["ads"] if a["ad"].startswith("Grandma"))
    ok(g["views"] == 45500 and top["linked"]["slug"] == "the-toast" and g["linked"]["slug"] == "grandmas-last-letter",
       "results: 45.5K parsed; rows linked to drama-studio ads by fuzzy match")
    ok(top["verdict"] == "worked" and r["ads"][-1]["verdict"] == "failed", "results: top/bottom third verdicts")
    m = rs.import_rows(fx.ADS_MANAGER_CSV, "ads manager", cands, target_roas=1.5)
    mc = m["columns"]
    ok(mc["ad"] == "Ad name" and mc["spend"] == "Amount spent (USD)" and mc["clicks"] == "Link clicks"
       and mc["ctr"].startswith("CTR") and mc["orders"] == "Purchases" and mc["revenue"] == "Purchases conversion value"
       and mc["roas"].startswith("Purchase ROAS") and mc["date"] == "Reporting starts",
       "results: ads-manager columns mapped", str(mc))
    t = m["ads"][0]
    ok(m["rank_by"] == "roas" and t["ad"] == "the-toast hook A" and t["spend"] == 150 and t["roas"] == 2.67
       and t["ctr_pct"] == 1.83 and t["cpa"] == 15.0 and t["linked"]["slug"] == "the-toast" and t["verdict"] == "worked",
       "results: ROAS / CTR / CPA computed from sums, linked by slug", str(t)[:160])
    ok(next(a for a in m["ads"] if a["ad"] == "inheritance letter")["verdict"] == "failed"
       and any(a["ad"] == "calm, private message" for a in m["ads"]), "results: ROAS below target = failed; quoted CSV")
    md = rs.import_rows("| Ad | Spend | Revenue |\n|---|---|---|\n| one | $10 | $30 |\n| two | 10 | 5 |", "md")
    ok(md["ads"][0]["ad"] == "one" and md["ads"][0]["roas"] == 3.0, "results: markdown table")
    js = rs.import_rows(json.dumps([{"creative": "a", "cost": 5, "sales": 20}]), "json")
    ok(js["ads"][0]["roas"] == 4.0, "results: JSON rows")
    try:
        rs.import_rows("foo,bar\n1,2", "x")
        ok(False, "no ad column refused")
    except ValueError as e:
        ok("column_map" in str(e), "results: no ad-name column -> clear error")
    ok(rs.import_rows("foo,bar\nx,2", "x", column_map={"ad": "foo", "orders": "bar"})["ads"][0]["orders"] == 2,
       "results: column_map override")


def _ideas_ws():
    """A research workspace with ads, a breakdown with a transcript, stories, product words and results."""
    import research_v2_fixtures as fx
    from drama_studio.engine import adlib, results as rs
    rd = TMP / "ws" / "research"
    rows = adlib.normalize(fx.SEARCH_PAGE["searchResults"])
    adlib.save(rows, rd, "meta", "gift")
    b = rd / "breakdowns" / "ad-2001"
    b.mkdir(parents=True)
    line = ("You bought me a cheap chain for our anniversary and laughed about it in front of my whole family at "
            "the restaurant last night")
    (b / "breakdown.json").write_text(json.dumps({"source": "https://video.example.com/2001.mp4", "engine": "humiliation_flipped",
        "transcript": {"mode": "faster-whisper", "lines": [{"s": 0.0, "e": 3.0, "text": line},
                                                           {"s": 3.0, "e": 6.0, "text": "Then she read it."}]},
        "pacing": {"total_s": 71.0, "shots": 30, "shots_per_min": 25.4}, "beats": {}}))
    (b / "BREAKDOWN.md").write_text("- Hook (0-3 s): a calm accusation at dinner\n- The turn: <timestamp>\n")
    (rd / "stories").mkdir(parents=True)
    (rd / "stories" / "stories.json").write_text(json.dumps({"stories": [
        {"title": "My aunt called my gift cheap", "url": "https://www.reddit.com/r/x/comments/1/", "drama_score": 70,
         "engines": ["class_clash"], "excerpt": "..."}]}))
    (rd / "product.json").write_text(json.dumps({"buyer_phrases": ["she never takes it off", "I cried when I read it"],
                                                 "objections": [{"objection": "price", "quotes": ["too pricey"]}],
                                                 "pain_points": []}))
    r = rs.import_rows(fx.ADS_MANAGER_CSV, "ads manager")
    (rd / "results").mkdir(parents=True)
    (rd / "results" / "results.json").write_text(json.dumps(rs.merge(None, r)))
    return rd


def good_cards():
    base = {"product_role": "the proof in the turn", "cast": "two sisters, 30s", "setting": "a garage sale",
            "length_s": 60, "risk": "keep claims to FACTS", "buyer": "daughters 30-45 buying for their mom",
            "purchase_trigger": "mom reads the message and goes quiet", "who_it_is_for": "gift: mom",
            "product_is_plot": True}
    specs = [("second_chance", "A1"), ("second_chance", "S1"), ("grief_loss", "Q1"), ("class_clash", "R1"),
             ("protective_parent", "A2")]
    return [{**base, "title": f"Idea {i}", "engine": e,
             "logline": f"Unique plot number {i} where a neighbor finds a box of letters under the stairs {i}",
             "hooks": [{"line": f"Get out of my garage{i}!", "action": f"he throws the toolbox {i} across the floor"}, f"Hook b{i}: she slams the stairs door", f"Hook c{i} question?"],
             "why": [{"point": "proof", "cite": [c]}, {"point": "drama-ad structure", "cite": ["B1"]}]}
            for i, (e, c) in enumerate(specs, 1)]


def test_digest_and_ideas():
    from drama_studio.engine import ideas
    rd = _ideas_ws()
    style_txt = style.update(style.template(), {"engines": {"Prefer": "second_chance, grief_loss"},
                                                "hooks_worked": "- 2026-11-01 [the-toast] \"calm line\": ROAS 3"})
    dg = ideas.build_digest(rd, style_txt, "- Buyer's own words: \"worth every penny\", \"my mom loved it\"",
                            str(rd.parent / "FACTS.md"), str(rd.parent / "STYLE.md"))
    kinds = {e["kind"] for e in dg["evidence"]}
    ok({"ad", "story", "buyer_quote", "objection", "result"} <= kinds, "digest: ads, stories, buyer words, results",
       str(dg["counts"]))
    ok(all(e["cite"].get("path") or e["cite"].get("url") for e in dg["evidence"]), "digest: every item has a citation")
    a1 = next(e for e in dg["evidence"] if e["eid"] == "A1")
    ok(a1["id"] == "2001" and a1["breakdown"]["engine"] == "humiliation_flipped" and "cheap chain" in a1["breakdown"]
       ["hook_line"] and a1["breakdown"]["beats_filled"].get("hook") == "a calm accusation at dinner"
       and a1["cite"]["url"].endswith("?id=2001") and a1["cite"]["breakdown"].endswith("breakdown.json"),
       "digest: top ad carries its breakdown hook, engine, filled beats + citations")
    ok(any(e["kind"] == "result" and e["cite"].get("section") == "Hooks that worked FOR ME" for e in dg["evidence"])
       and any(e["kind"] == "buyer_quote" and e["cite"]["field"] == "Buyer's own words" for e in dg["evidence"]),
       "digest: STYLE results + FACTS buyer words cited")
    paths = ideas.save_digest(rd, dg)
    md = pathlib.Path(paths["digest_md"]).read_text()
    ok("**A1**" in md and "source: path:" in md and "Your results" in md, "digest: DIGEST.md written with sources")
    refs = ideas.reference_texts(rd)
    usual = ["second_chance", "grief_loss"]
    v = ideas.validate(good_cards(), dg, refs, usual)
    ok(v["ok"], "ideas: a valid set passes", str(v["errors"]))
    bad = good_cards()
    bad[3]["engine"] = bad[4]["engine"] = "second_chance"
    v = ideas.validate(bad, dg, refs, usual)
    msgs = json.dumps(v["errors"])
    ok(not v["ok"] and "engine diversity" in msgs and "second_chance used 4 times" in msgs and "outside your usual" in msgs,
       "ideas: engine diversity + outside-usual failures", msgs[:160])
    bad = good_cards()
    bad[0]["why"] = []
    bad[1]["why"] = [{"point": "x", "cite": ["A99"]}]
    v = ideas.validate(bad, dg, refs, usual)
    msgs = json.dumps(v["errors"])
    ok(not v["ok"] and "missing citation" in msgs and "not in the digest: A99" in msgs,
       "ideas: missing citation + unknown citation failures", msgs[:160])
    bad = good_cards()
    bad[2]["hooks"][0] = ("You bought me a cheap chain for our anniversary and laughed about it in front of my whole "
                          "family at the restaurant")
    v = ideas.validate(bad, dg, refs, usual)
    msgs = json.dumps(v["errors"])
    ok(not v["ok"] and "originality: too close to breakdown ad-2001" in msgs, "ideas: originality failure vs a "
       "reference transcript", msgs[:160])
    bad = good_cards()
    bad[0]["hooks"] = ["only one"]
    bad[1]["engine"] = "made_up"
    msgs = json.dumps(ideas.validate(bad, dg, refs, usual)["errors"])
    ok("exactly 3" in msgs and "unknown engine" in msgs, "ideas: schema failures (hooks, engine)")
    # save + review decisions persisted
    new = ideas.save_ideas(rd, good_cards())
    ok([c["id"] for c in new] == ["I1", "I2", "I3", "I4", "I5"] and (rd / "IDEAS.md").is_file(), "ideas: saved with ids")
    r = ideas.decide(rd, [{"id": "I1", "decision": "approve", "note": "love the garage"},
                          {"id": "i2", "decision": "tweak", "note": "older cast"}, {"id": "I3", "decision": "reject"},
                          {"id": "I9", "decision": "approve"}, {"id": "I4", "decision": "maybe"}])
    ok(len(r["recorded"]) == 3 and len(r["problems"]) == 2 and [c["id"] for c in r["approved"]] == ["I1"],
       "review: approve / tweak / reject recorded, bad ids and decisions reported")
    again = ideas.load_ideas(rd)
    md = (rd / "IDEAS.md").read_text()
    ok(next(c for c in again["ideas"] if c["id"] == "I1")["note"] == "love the garage" and "Decision: **approve**" in md
       and "## Approved" in md and "Decision: **tweak**: older cast" in md and ideas.approved(rd)[0]["id"] == "I1",
       "review: decisions + notes persisted in ideas.json and IDEAS.md")
    more = ideas.save_ideas(rd, good_cards()[:1])
    ok(more[0]["id"] == "I6", "ideas: later batches continue the ids")


def test_v2_generic():
    files = [ROOT / "src" / "drama_studio" / p for p in ("engine/adlib.py", "engine/results.py", "engine/ideas.py",
                                                         "research_v2.py", "content/ideation.md", "content/research.md",
                                                         "content/method.md")]
    blob = " ".join(f.read_text().lower() for f in files)
    ok(not any(b in blob for b in BRANDS), "research v2 code + docs have no brand / creator names")
    ok(packs.meta("tulas").get("competitor_keywords") == ["morse code necklace", "name necklace", "memorial necklace",
                                                          "personalized necklace"],
       "tulas pack: competitor search keywords (no brand names)")


def test_e2e_regressions():
    """0.8.0: the bugs found in the end-to-end member test, on real saved data (tests/fixtures)."""
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import e2e_regressions
    e2e_regressions.run(ok, TMP)


def test_e2e_regressions_081():
    """0.8.1: the bugs found in the second member test, on real saved data (tests/fixtures/e2e2_*)."""
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import e2e_regressions_081
    e2e_regressions_081.run(ok, TMP)


if __name__ == "__main__":
    test_e2e_regressions_081()
    test_e2e_regressions()
    test_adlib()
    test_results()
    test_digest_and_ideas()
    test_v2_generic()
    test_style_prefs()
    test_packs()
    test_presets_and_wheel()
    test_stories()
    test_product()
    test_originality()
    test_breakdown()
    print(f"\nALL RESEARCH TESTS PASSED (offline; temp dir {TMP})")
    sys.exit(0)
