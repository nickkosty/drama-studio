"""Research tools, offline: story scoring/ranking on fixture Reddit JSON, blocked fallback, product text extraction,
originality, scene-time parsing, breakdown_ad on a synthetic video with scene changes, the URL path with a mocked
downloader, remix_plan. No network (DRAMA_STUDIO_OFFLINE=1).

  uv run python tests/research_test.py
"""
import json, os, pathlib, shutil, subprocess, sys, tempfile

os.environ["DRAMA_STUDIO_OFFLINE"] = "1"
from drama_studio.engine import breakdown as bd, originality as orig, product, stories, style  # noqa: E402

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
    ok(r2["dir"].endswith("research/tiktok-7300000000000000001") and r2["video"].endswith("source.mp4")
       and r2["shots"] == 3 and r2["source_meta"]["title"] == "fixture ad", "URL path (mocked download) -> same pipeline")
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


if __name__ == "__main__":
    test_style_prefs()
    test_presets_and_wheel()
    test_stories()
    test_product()
    test_originality()
    test_breakdown()
    print(f"\nALL RESEARCH TESTS PASSED (offline; temp dir {TMP})")
    sys.exit(0)
