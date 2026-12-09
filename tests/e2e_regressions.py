"""Regression tests for the bugs found in the 0.7.2 end-to-end member test (drama-studio 0.8.0). Offline: real
ScrapeCreators results, reviews and Reddit posts saved from that run (tests/fixtures/, media URLs stripped, no keys),
plus synthetic videos. Imported and run by tests/research_test.py.
"""
import datetime, json, pathlib, re, subprocess

from drama_studio.engine import adlib, breakdown as bd, estimate as estimate_mod, ideas, packs, product, stories, style
from drama_studio.kit.drama_kit import review_pack

FX = pathlib.Path(__file__).resolve().parent / "fixtures"
TODAY = datetime.date(2026, 12, 1)
STORY_AD = "1577882110767547"          # Lymphoria, 632 s story ad
RYZE_SHORT = ("805652625486075", "1361156862438044")   # 10 s / 6 s promos, live 243 days
SALE_AD = "2322479575193817"           # Resilia 28 s "final warning" sale clip


def _rows():
    raw = json.loads((FX / "e2e_competitor_ads.json").read_text())["results"]
    return adlib.normalize(raw, today=TODAY)


def _vid(path, dur, size="720x1280", scenes=1):
    """Synthetic video; scenes>1 alternates two sources so scene detection finds cuts."""
    parts = []
    for i in range(scenes):
        src = "testsrc2" if i % 2 == 0 else "color=c=0x%02x4060" % (40 + i * 7 % 200)
        src = (f"{src}=s={size}:r=24:d={dur / scenes:.3f}" if src.startswith("testsrc2")
               else f"{src}:s={size}:r=24:d={dur / scenes:.3f}")
        p = path.with_name(f"{path.stem}-p{i}.mp4")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", src, "-f", "lavfi", "-i",
                        f"sine=f=330:d={dur / scenes:.3f}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-shortest", str(p)], check=True)
        parts.append(p)
    lst = path.with_suffix(".txt")
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(path)], check=True)
    return path


def run(ok, tmp):
    test_ranking(ok)
    test_brand_lookup(ok)
    test_boards_and_fetch(ok, tmp)
    test_breakdown_media(ok, tmp)
    test_no_media(ok)
    test_product(ok)
    test_digest(ok, tmp)
    test_stories(ok)
    test_style_pack(ok)
    test_cards(ok, tmp)
    test_transcribe_and_plan(ok)


# 1) ranking for drama research ------------------------------------------------------------------------------------
def test_ranking(ok):
    rows = _rows()
    by = {r["id"]: r for r in rows}
    ok(abs(by[STORY_AD]["duration_s"] - 632.3) < 1 and by[STORY_AD]["duration_source"] == "video url",
       "e2e ranking_duration_from_url: video length read from the Meta URL blob (632 s story ad)",
       str(by[STORY_AD]["duration_s"]))
    dk = adlib.rank(rows, fmt="drama")
    # 0.8.1: its ad copy is a pure pitch ("Feeling bloated... Introducing..."), so by copy it is an advertorial (length
    # alone never makes a drama ad); it still leads the board, and fetch_top's transcript check relabels it
    ok(dk[0]["id"] == STORY_AD and dk[0]["format_class"] == "advertorial", "e2e ranking_story_ad_first: the 632 s ad "
       "leads a format=drama board (labelled advertorial by its pitch copy until the transcript shows a story)",
       str([(r["page"], r["id"], r["duration_s"], r["format_class"]) for r in dk[:3]]))
    al = adlib.rank(rows)
    ok(STORY_AD in [r["id"] for r in al[:3]], "e2e ranking_story_ad_top3_all: still top 3 with format=all",
       str([(r["page"], r["duration_s"]) for r in al[:3]]))
    rk = {r["id"]: r for r in al}
    for sid in RYZE_SHORT:
        r = rk.get(sid) or next(x for x in al if x.get("collation_id") == by[sid]["collation_id"])
        ok("short_promo" in r["flags"] and "proven_long_runner" not in r["flags"] and r["format_class"] == "promo",
           f"e2e ranking_short_promo_penalty: {sid} (live 243 days, {by[sid]['duration_s']:.0f} s) flagged short_promo,"
           " not a proven long runner", str(r["flags"]))
    sale = rk[SALE_AD]
    ok("promo_copy" in sale["flags"] and sale["format_class"] == "promo", "e2e ranking_sale_copy: sale / % off copy "
       "flagged promo_copy", str(sale["why"][-2:]))
    top4 = [r["page"] for r in dk[:4]]
    ok(len(set(top4)) == 4, "e2e ranking_brand_mix: the top 4 rows are 4 different advertisers (round-robin)",
       str(top4))
    s1, _, f1 = adlib.score({"days_live": 30, "copies": 2, "media": "video", "duration_s": 200,
                             "body": 'My husband said "you\'ll never wear it". I found the receipt.'})
    s2, _, f2 = adlib.score({"days_live": 30, "copies": 2, "media": "video", "duration_s": 200,
                             "body": "St Paddy's flash sale: 40% off today only"})
    s3, _, f3 = adlib.score({"days_live": 30, "copies": 2, "media": "image", "body": "x"})
    ok(s1 > s2 > s3 and "story_signals" in f1 and "promo_copy" in f2 and "static" in f3,
       "e2e ranking_signals: dialogue/story text > sale copy > static graphic", f"{s1} {s2} {s3}")
    c, why = adlib.drama_class({"media": "video", "duration_s": None, "body": "x"})
    ok(c == "candidate" and "fetch_top measures" in why, "e2e ranking_unknown_length: unknown length = candidate, "
       "measured by fetch_top")


# brand lookup (persona pages, landing domain) -------------------------------------------------------------------
def test_brand_lookup(ok):
    mk = lambda i, page, pid, url: {"id": str(i), "page": page, "page_id": pid, "landing_url": url}  # noqa: E731
    rows = [mk(1, "Lymphoria", "11", "https://lymphoria.co/p"), mk(2, "Her Wellness Daily", "22",
            "https://lymphoria.co/x"), mk(3, "Lymphatic Wellness Explained", "33", "https://lymphoria.co/y"),
            mk(4, "Lymphatic Wellness Explained", "33", "https://ly.other.com/z"), mk(5, "Random Shop", "44",
            "https://random.com/lymphoria-review")]
    kept, info = adlib.brand_filter(rows, "Lymphoria")
    ok([r["id"] for r in kept] == ["1", "2", "3", "4"] and info["domains"] == ["lymphoria.co"]
       and set(info["page_ids"]) == {"11", "22", "33"}, "e2e brand_lookup_persona_pages: brand search keeps the "
       "brand's persona pages (landing domain), drops other advertisers, learns page ids", str(info))
    av = [mk(1, "Avera", "1", "https://avera-paris.com/a")] * 3 + [mk(2, "Avera Health Plans", "2",
                                                                       "https://www.averahealthplans.com/")]
    kept, info = adlib.brand_filter(av, "Avera", ["avera-paris.com"])
    ok(all(r["page_id"] == "1" for r in kept) and kept, "e2e brand_lookup_namesake: a namesake page (Avera Health "
       "Plans) is not the brand", str(info["pages"]))
    ok(adlib.parse_brand("Avera (avera-paris.com)") == ("Avera", ["avera-paris.com"], []),
       "e2e brand_lookup_parse: 'Name (domain)' brand syntax")
    q, _ = adlib.default_brands(None, packs.meta("tulas")["competitor_brands"], "", ["Tulas"],
                                packs.meta("tulas")["competitor_domains"])
    ok(next(x for x in q if x["name"] == "Avera")["domains"] == ["avera-paris.com"]
       and all(x["mode"] == "brand" for x in q), "e2e brand_lookup_pack_domains: pack brands carry their domains")


# 2) boards: default board for fetch_top, fetch picks ------------------------------------------------------------
def test_boards_and_fetch(ok, tmp):
    rd = tmp / "e2e-ws" / "research"
    rows = _rows()
    adlib.save(rows[:5], rd, "manual", "pasted")
    sv = adlib.save(rows, rd, "meta", "competitors", fmt="drama")
    ok(adlib.last_board(rd) == pathlib.Path(sv["ads_json"]), "e2e fetch_default_board: the board saved last is the "
       "default for fetch_top")
    doc = json.loads(pathlib.Path(sv["ads_json"]).read_text())
    board = pathlib.Path(sv["board_md"]).read_text()
    ok(doc["format"] == "drama" and doc["format_counts"]["promo"] >= 40 and "promos filtered out" in board
       and SALE_AD not in board and STORY_AD in board.split("## 2.")[0], "e2e board_drama_first: board lists drama "
       "ads first and only counts filtered promos", str(doc["format_counts"]))
    pick = adlib.pick_for_fetch(doc["ads"], 3, "drama")
    ok(len({r["page"] for r in pick}) == 3 and pick[0]["id"] == STORY_AD and not any(r.get("no_media") for r in pick),
       "e2e fetch_round_robin: fetch_top picks drama ads across 3 brands, never a no-media ad",
       str([(r["page"], r["id"]) for r in pick]))
    # verify after measuring: a short / pitch result is dropped and replaced
    calls = []

    def runner(src, proj, slug, out_dir, ad=None):
        calls.append(ad["id"])
        long_story = ad["id"] == STORY_AD
        return {"stats": {"total_s": 632.0 if long_story else 30.0},
                "transcript_text": ("I came home and my husband said she was nobody. I found the shoes. " * 12)
                if long_story else "buy now"}
    f = adlib.fetch_top(doc["ads"], 2, str(tmp), runner, research_dir=rd, fmt="drama")
    ok(f["ok"] == 1 and f["dropped_after_measure"] and calls[0] == STORY_AD and len(calls) == 4,
       "e2e fetch_verify_drama: measured non-drama results are dropped, next picks tried (max 2n)", str(f)[:200])
    # failure after a good download: no 'URLs expire' hint
    out = rd / "breakdowns" / "ad-x1"
    out.mkdir(parents=True)

    def bad(src, proj, slug, out_dir):
        (pathlib.Path(out_dir) / "source.mp4").write_bytes(b"x")
        raise RuntimeError("ffmpeg failed: encoder")
    r = adlib.fetch_top([{"id": "x1", "video_url": "https://video.example.com/a.mp4", "page": "A"}], 1, str(tmp), bad,
                        research_dir=rd)["fetched"][0]
    ok(not r["ok"] and r["downloaded"] and "downloaded fine" in r["fix"] and "expire" not in r["fix"],
       "e2e fetch_error_hint: a breakdown that fails after a good download says so (no 'URLs expire')", r["fix"][:80])
    ok(r.get("download_deleted") and not (out / "source.mp4").exists(), "0.8.1 fetch_failed_cleanup: the downloaded "
       "source.mp4 of a failed breakdown is deleted (keep_video=false default)", str(list(out.iterdir())))


# 3) + 5) breakdown media fixes ----------------------------------------------------------------------------------
def test_breakdown_media(ok, tmp):
    v = _vid(tmp / "e2e-720.mp4", 10.15)       # 720x1280, 10.15 s: the last 5 s window is a 0.15 s sliver
    meta = {"id": "805652625486075", "page": "Example Superfoods", "days_live": 243, "copies": 1,
            "ad_library_url": "https://www.facebook.com/ads/library/?id=805652625486075"}
    r = bd.run(str(v), str(tmp / "e2e-proj"), "ad-805652625486075", transcribe="none", ad=meta)
    md = pathlib.Path(r["breakdown_md"]).read_text()
    ok(len(r["pack_sheets"]) == 2 and pathlib.Path(r["shots_sheet"]).is_file(), "e2e breakdown_mjpeg_sliver: a "
       "720x1280 10.15 s video no longer fails the mjpeg encoder (tail sliver merged)", str(r["pack_sheets"]))
    ok(md.startswith("# Breakdown: Example Superfoods, ad 805652625486075") and "Ad Library: https://www.facebook.com"
       in md and "243 days live" in md and json.loads(pathlib.Path(r["breakdown_json"]).read_text())["ad"]["id"]
       == meta["id"], "e2e breakdown_board_meta: titled by brand + ad id, linked to the Ad Library, days live, copies")
    # long video: shots sheet pages + sampled contact sheets
    fd = tmp / "e2e-frames"
    fd.mkdir()
    one = tmp / "e2e-one.png"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=360x640:d=1",
                    "-frames:v", "1", str(one)], check=True)
    for i in range(1, 131):
        (fd / f"shot{i:03d}.png").write_bytes(one.read_bytes())
    pages = bd.shots_sheets(fd, 130, tmp / "e2e-frames")
    from PIL import Image
    hs = [Image.open(p).size[1] for p in pages]
    ok(len(pages) == 3 and max(hs) <= 4000, "e2e breakdown_long_sheets: 130 shots -> 3 sheet pages, each <= 4000 px",
       str(hs))
    lv = _vid(tmp / "e2e-long.mp4", 40.0, "360x640")
    pk = review_pack.build(str(lv), str(tmp / "e2e-pack"), 4.0, 5.0, max_windows=4)
    ok(pk["windows"] == 4 and pk["sampled"] and abs(pk["window_s"] - 10.0) < 0.3, "e2e breakdown_long_contact_sheets: long "
       "videos sampled into max_windows contact sheets", str(pk["windows"]))


# 6) snapshot media fields --------------------------------------------------------------------------------------
def test_no_media(ok):
    rows = _rows()
    vera = [r for r in rows if r["page"].startswith("Vera") and not r["video_url"]]
    ok(len(vera) == 28 and all(r.get("no_media") for r in vera), "e2e no_media_flag: text-only snapshots flagged "
       "no_media", str(len(vera)))
    ok(all("no_media" in r["flags"] for r in adlib.rank(vera)), "e2e no_media_rank_flag")
    a = {"ad_archive_id": "9", "snapshot": {"cards": [{"video_sd_url": "https://v.example.com/c.mp4"}], "videos": []}}
    b = {"ad_archive_id": "8", "snapshot": {"extra_videos": [{"video_hd_url": "https://v.example.com/e.mp4"}]}}
    ok(adlib.normalize_one(a)["video_url"].endswith("c.mp4") and adlib.normalize_one(b)["video_url"].endswith("e.mp4"),
       "e2e no_media_other_fields: cards[].video_sd_url / extra_videos are read")


# 7) research_product --------------------------------------------------------------------------------------------
def test_product(ok):
    txt = (FX / "e2e_reviews.txt").read_text()
    angles = ["gift giving and relationships", "a private message only she can read (calm, just for her)"]
    a = product.analyze(txt, "Morse code necklace", angles)
    ok(a["negative_reviews"] == 5 and a["star_counts"] == {"2": 1, "3": 4, "4": 37, "5": 80},
       "e2e product_negative_count: 1-3 star reviews counted from '3 stars' lines (was 1)", str(a["star_counts"]))
    ok(not any(re.search(r"\bstars?\b", p) for p in a["proof_claims"]) and not any(
        re.search(r"\bstars?\b", p["phrase"]) for p in a["frequent_phrases"]), "e2e product_rating_tokens: rating "
       "tokens never become proof claims or frequent phrases", str(a["proof_claims"][:2]))
    ok(a["angles"][0]["engine"] == "hidden_secret" and len(a["secret_message"]) >= 3,
       "e2e product_secret_angle: 'only I know / secret message' + STYLE angles -> hidden_secret first",
       str([x["engine"] for x in a["angles"]]))
    for t, n in (("★★☆☆☆ Broke in a week.", 2), ("Rated 2 out of 5 Meh", 2), ("1 star Never came", 1),
                 ("3 stars Fine", 3), ("Lovely, 1,700 five-star reviews can't lie", None)):
        ok(product._stars(t) == n, f"e2e product_star_patterns: {t[:24]!r} -> {n}")
    b = product.analyze("5 stars When I'm anxious it calms me down.\n\n5 stars I wear it every day, it reminds me "
                        "I can do it.\n\n2 stars The clasp is hard to open, a real problem.\n\nOver 1,700 five-star "
                        "reviews and a lifetime warranty.", "x")
    ok(any("calms me down" in d for d in b["desires_outcomes"]) and not any("calms" in p for p in b["pain_points"])
       and any("clasp" in p for p in b["pain_points"]), "e2e product_sentiment: positive benefit quotes are desires, "
       "not pain points", str(b["pain_points"]))
    ok(b["proof_claims"] == ["Over 1,700 five-star reviews and a lifetime warranty."], "e2e product_proof_factual: "
       "proof claims are product facts only", str(b["proof_claims"]))
    from drama_studio.engine.scriptfmt import parse_facts
    md = product.facts_md(a, "", "", parse_facts(packs.texts("tulas")["facts"]), "tulas")
    f = parse_facts(md)
    ok(f.get("brand") == "Tulas" and "Buy 2" in f.get("offer", "") and "none in the pack" not in md,
       "e2e product_facts_from_pack: FACTS draft prefilled from the active pack (brand, offer)")
    js = json.dumps({"reviews": [{"rating": 1, "title": "No", "body": "It broke after two days, so sad."},
                                 {"rating": 5, "content": "My mom cried when she read it"}]})
    j = product.analyze(js, "x")
    ok(j["from_json"] and j["negative_reviews"] == 1, "e2e product_review_json: pasted review-app JSON is read")


# 8) digest ---------------------------------------------------------------------------------------------------------
def test_digest(ok, tmp):
    rd = tmp / "e2e-dg" / "research"
    rows = _rows()
    adlib.save(rows, rd, "meta", "competitors", fmt="drama")
    b = rd / "breakdowns" / f"ad-{STORY_AD}"
    b.mkdir(parents=True)
    (b / "breakdown.json").write_text(json.dumps({
        "source": "https://video-lga3-2.xx.fbcdn.net/o1/v/x.mp4?oe=6B15665B", "pacing": {"total_s": 632.5,
        "shots": 340, "shots_per_min": 32.3}, "transcript": {"lines": [{"s": 0, "e": 3, "text": "I came home."}]}}))
    (rd / "breakdowns" / "ad-805652625486075").mkdir()        # a fetch that failed: no breakdown.json
    sj = rd / "stories" / "stories.json"
    sj.parent.mkdir()
    post = json.loads((FX / "e2e_reddit_posts.json").read_text())
    boru = next(p for p in post if p["selftext"].startswith("**I am NOT OOP"))
    sj.write_text(json.dumps({"stories": [{"title": boru["title"], "url": "https://reddit.com/x", "drama_score": 80,
                                           "excerpt": boru["selftext"][:600]}]}))
    facts = (FX / "e2e_pack_FACTS.md").read_text()
    dg = ideas.build_digest(rd, "", facts, "FACTS.md")
    md = ideas.digest_md(dg)
    b1 = next(e for e in dg["evidence"] if e["eid"] == "B1")
    ok(b1["drama"] and b1["cite"]["url"].endswith(f"?id={STORY_AD}") and "fbcdn" not in md.split("## Top")[0],
       "e2e digest_bd_cite_ad_library: drama breakdown first (B1), cited by its Ad Library link, not the media URL",
       str(b1["cite"]))
    ok(not any(PLACE.search(e.get("summary", "")) for e in dg["evidence"]), "e2e digest_no_placeholder_quotes: pack "
       "placeholder text ('none in the pack', 'never invent') never becomes a buyer quote")
    ads = [e for e in dg["evidence"] if e["kind"] == "ad"]
    bodies = [e["text"] for e in ads]
    ok(len(bodies) == len(set(bodies)) and not any(e["id"] in RYZE_SHORT for e in ads) and ads[0]["id"] == STORY_AD,
       "e2e digest_dedupe_and_drop: identical copy shown once, promos + failed breakdowns dropped, drama ad first",
       str([(e["id"], e["format"]) for e in ads]))
    s1 = next(e for e in dg["evidence"] if e["kind"] == "story")
    ok("NOT OOP" not in s1["text"] and "Originally posted" not in s1["text"] and len(s1["text"]) > 80,
       "e2e digest_story_excerpt: BestofRedditorUpdates boilerplate skipped, the story text kept", s1["text"][:70])


PLACE = re.compile(r"none in the pack|never invent", re.I)


# 9) find_stories ------------------------------------------------------------------------------------------------
def test_stories(ok):
    t = stories.tag_engines("My husband cheated with my best friend. I caught them.", 2, 2)
    ok([x["engine"] for x in t] == ["betrayal"], "e2e stories_two_signals: an engine needs 2+ signals", str(t))
    ok(not any(x["engine"] == "protective_parent" for x in stories.tag_engines(
        "The teacher said I should protect my custody papers", 1)), "e2e stories_parent_role: protective_parent needs a "
       "parent-child role")
    ok(any(x["engine"] == "protective_parent" for x in stories.tag_engines("My son was bullied by a teacher", 2)),
       "e2e stories_parent_role_ok: 'my son ... bullied ... teacher' is protective_parent")
    many = stories.tag_engines("cheated affair secret found out dna rich money poor mil mother in law funeral died", 2, 2)
    ok(len(many) == 2, "e2e stories_cap_two: at most 2 engines per story")
    ok(stories._q("husband secret necklace, other woman name, betrayal") ==
       '(husband secret necklace) OR (other woman name) OR betrayal', "e2e stories_keywords_and_or: spaces = AND, "
       "commas = OR groups")
    ok(stories._kw_hits("her husband kept a secret necklace", "husband secret necklace, affair") ==
       ["husband secret necklace"] and stories._kw_hits("a secret necklace", "husband secret necklace") == [],
       "e2e stories_keywords_match: a group matches only when all its terms appear")


# 10) setup / style -------------------------------------------------------------------------------------------------
def test_style_pack(ok):
    seed = packs.texts("tulas")["style_seed"]
    fresh, filled, _ = packs.merge_style("", seed, "tulas")
    ok("<edit:" not in fresh and "secrets and betrayal" in fresh, "e2e style_no_edit_lines: '<edit: ...>' hints removed "
       "when the pack fills a section")
    q = style.questions_to_ask(fresh, packs.seed_sections("tulas"))
    conf = {x["section"] for x in q if x.get("confirm")}
    pq = next(x for x in q if x["section"] == "pacing")
    ok({"audience", "angles"} <= conf and any("my own length" in c for c in pq["choices"]),
       "e2e style_confirm_and_own_length: pack audience/angles asked 'keep or change'; target length is the member's "
       "call", str(pq["choices"]))
    ok(style.still_to_ask_note("pacing", fresh).startswith("default pace still to ask"), "e2e style_partly_filled_note")


# buy proof + claims (save_ideas) -----------------------------------------------------------------------------------
def test_cards(ok, tmp):
    dg = {"evidence": [{"eid": "B1", "kind": "breakdown", "drama": True, "id": "ad-1", "cite": {"path": "x"}},
                       {"eid": "Q1", "kind": "buyer_quote", "id": "Q1", "cite": {"path": "y"}}]}
    base = {"title": "T", "engine": "betrayal", "logline": "A wife finds a second receipt", "hooks": [{"line": "You KEPT her receipt?!", "action": "she throws the receipt at him"}, "He slams the door on the way out", "Who is she?"],
            "why": [{"point": "p", "cite": ["B1"]}], "product_role": "the answer", "cast": "wife 50s",
            "setting": "kitchen", "length_s": 120, "risk": "-", "buyer": "women 40-60 buying for their sisters",
            "purchase_trigger": "she gives her sisters matching ones", "who_it_is_for": "gift: sisters",
            "product_is_plot": True}
    v = ideas.validate([base], dg, (), ())
    ok(v["ok"] and not v["warnings"], "e2e cards_full_valid: a full card passes", str(v))
    mini = {"title": "Who is Sam", "logline": "A wife finds a name engraved on the gift",
            "hooks": ["WHO IS SAM?! she throws the box at him"]}
    v = ideas.validate([mini], dg, (), ())
    ok(v["ok"] and not v["warnings"], "0.8.2 cards_minimal_pass: title + logline + hooks is enough (no buyer, no "
       "citations, no engine)", str(v))
    v = ideas.validate([{"title": "x", "hooks": "not a list"}], dg, (), ())
    ok(not v["ok"] and "logline" in json.dumps(v["errors"]) and "hooks must be" in json.dumps(v["errors"]),
       "0.8.2 cards_shape_rejected: missing logline / hooks not a list rejected", str(v))
    calm = {**mini, "hooks": ["Close on an envelope on a counter"]}
    ok(ideas.validate([calm, calm, calm], dg, (), ("betrayal",))["ok"], "0.8.2 no_word_gates: a calm hook, the same "
       "engine 3x and no cards outside usual engines are not rejected")
    cw = ideas.claim_warnings([{**mini, "logline": "She says it's a 100% guaranteed miracle cure"}], "",
                              [("GUARANTEED", re.compile(r"guaranteed", re.I))])
    ok(any("never say guaranteed" in x for x in cw), "0.8.2 banned_claim_warns: a never-say hit warns", str(cw))
    est = estimate_mod.estimate("Title: t\nBEAT 1: Kitchen\nANA: Who is Sam?\nBEN: Nobody!\n"
                                "BEAT 2: Insert, phone screen [phone]\nShe types the name.\n"
                                "BEAT 3: Insert, phone screen\nThe order goes through.\n")
    ph = [t for t in est["takes"] if t["beat"] in ("BEAT 2", "BEAT 3")]
    ok(len(ph) == 2 and all(t["credits"] == 0 and t["model"] == "phone_insert" for t in ph)
       and est["clip_credits"] == est["takes"][0]["credits"], "0.8.2 phone_beat_free: [phone] / 'Insert, phone "
       "screen' beats cost 0 credits (phone_insert)", str(ph))
    md = ideas.card_md({**base, "id": "I1"})
    ok("- Buyer: women 40-60 buying for their sisters (gift: sisters)" in md and "Purchase trigger:" in md,
       "e2e cards_md_shows_buy: card text shows buyer + trigger")
    facts = (FX / "e2e_pack_FACTS.md").read_text()
    cw = ideas.claim_warnings([{**base, "logline": "She buys a gold bracelet, $36, gift box included"}], facts,
                              packs.never_say(packs.texts("tulas")["rules"]))
    j = " ".join(cw)
    ok("'bracelet' is not in FACTS" in j and "gift box" in j.lower() and "dollar" in j.lower(),
       "e2e cards_claims_vs_facts: product types not in FACTS + never-say hits warned", j[:200])


# 12) + 13) transcription hint, review JSON plan ----------------------------------------------------------------------
def test_transcribe_and_plan(ok):
    root = pathlib.Path(__file__).resolve().parent.parent
    pj = (root / "pyproject.toml").read_text()
    setup = (root / "SETUP_FOR_AI.md").read_text()
    deps = pj.split("dependencies = [", 1)[1].split("]", 1)[0]
    ok("transcribe = [" in pj and '"faster-whisper' in deps and "drama-studio[transcribe]" in setup
       and "150 MB" in setup and "faster-whisper" in bd.WHISPER_HINT and "150 MB" in bd.WHISPER_HINT,
       "e2e transcribe_extra: faster-whisper in default deps, [transcribe] alias kept + setup note + clear install hint")
    p = product.plan("Morse code necklace", "https://shop.example.com/products/morse-code-necklace")
    rj = p.get("reviews_json") or {}
    ok({"Judge.me", "Loox", "Okendo", "Yotpo", "Stamped"} <= set(rj.get("apps", {})) and ".js" in rj["find_product_id"]
       and "text=" in rj["how"], "e2e product_plan_reviews_json: Shopify stores get the reviews-app JSON hint")
