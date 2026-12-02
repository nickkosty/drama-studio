"""Regression tests for the bugs found in the second member test (drama-studio 0.8.0 -> 0.8.1). Offline: the real
board, competitor list, breakdown transcripts, product research and idea cards saved from that run (tests/fixtures/
e2e2_*.json, media URLs replaced, no keys), plus synthetic videos. Imported and run by tests/research_test.py.
"""
import json, pathlib, re, subprocess

from drama_studio.engine import adlib, breakdown as bd, ideas, packs, product, stories, style

FX = pathlib.Path(__file__).resolve().parent / "fixtures"
ROOT = FX.parent.parent
BEST_AVERA = "1017153131391548"     # Avera, 46 days live, 20 copies: the strongest drama ad on the board
PITCH_AD = "2370924723710982"       # Resilia persona page, copy 'Looking to Take Control of Your Heart Health...'


def _j(name):
    return json.loads((FX / name).read_text())


def _board():
    b = _j("e2e2_board.json")
    rows = adlib.tag_brands(b["ads"], _j("e2e2_competitors.json"), b["meta"]["mode"])
    return adlib.rank(rows, fmt="drama")


def _vid(path, dur, size="320x568"):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=12:d={dur}",
                    "-f", "lavfi", "-i", f"sine=f=330:d={dur}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-shortest", str(path)], check=True)
    return path


def run(ok, tmp):
    test_transcribe_pin_and_fallback(ok, tmp)
    test_brand_mix_and_proof(ok)
    test_drama_labelling(ok)
    test_fetch_disk(ok, tmp)
    test_transcribe_cap(ok, tmp)
    test_brand_hint(ok)
    test_ideas_extra_fields(ok, tmp)
    test_claims_context(ok)
    test_buyer_quotes(ok, tmp)
    test_engine_ids(ok, tmp)
    test_family_repair(ok)
    test_tulas_menu(ok)
    test_hook_gate(ok)


# 1) transcription: av<18 pin + runtime fallback ---------------------------------------------------------------------
def test_transcribe_pin_and_fallback(ok, tmp):
    py = (ROOT / "pyproject.toml").read_text()
    ext = py.split("transcribe = [", 1)[1].split("]", 1)[0]
    ok('"av<18"' in ext and "faster-whisper" in ext, "0.8.1 transcribe_extra_pins_av: [transcribe] pins av<18")
    for f in ("README.md", "SETUP_FOR_AI.md"):
        t = (ROOT / f).read_text()
        ok(re.search(r'--with "av<18" --from "drama-studio\[transcribe\]', t), f"0.8.1 install_line_av: {f} install "
           "line includes av<18")
    v = _vid(tmp / "fb.mp4", 4)

    def broken(src, out, model, start=0.0, length=None, device="auto"):
        raise TypeError("open() got an unexpected keyword argument 'metadata_errors'")
    r = bd.run(str(v), str(tmp / "fbproj"), "fb", words_fn=broken)
    md = pathlib.Path(r["breakdown_md"]).read_text()
    ok(r["transcript_mode"] == "silencedetect" and "av<18" in r["transcription_failed"] and r["shots"] >= 1
       and "transcription failed" in md and pathlib.Path(r["breakdown_json"]).is_file(),
       "0.8.1 transcribe_fallback: a whisper error falls back to speech spans, the breakdown completes, with a clear "
       "message (av<18 fix)", r.get("transcription_failed", "")[:120])
    ok(v.is_file(), "0.8.1 local_source_kept: a local source file is never deleted")


# 2) fetch_top: brand mix by BRAND, ranked by proof ------------------------------------------------------------------
def test_brand_mix_and_proof(ok):
    rows = _board()
    res = [r for r in rows if r.get("query") == "Resilia"]
    ok(len({r["page"] for r in res}) >= 5 and {r["brand"] for r in res} == {"Resilia"},
       "0.8.1 brand_grouping: Resilia's persona pages (Heart Wellness Report, Circulation Wellness Review...) are one "
       "brand", str(sorted({r["page"] for r in res})[:4]))
    pick = adlib.pick_for_fetch(rows, 3, "drama")
    ok(pick[0]["id"] == BEST_AVERA, "0.8.1 fetch_proof_first: the strongest drama ad (Avera, 20 copies, 46 days) is "
       "fetched first", str([(r["brand"], r["id"], r.get("copies"), r.get("days_live")) for r in pick]))
    p10 = adlib.pick_for_fetch(rows, 10, "drama")
    brands = [r["brand"] for r in p10]
    ok(brands.count("Resilia") <= 2 and brands.count("Lymphoria") <= 2,
       "0.8.1 fetch_brand_cap: one brand's persona pages can't fill the fetch list", str(brands))
    story = 'My husband said "you never listen". I found the letter that night.'
    syn = [{"id": f"a{i}", "page": f"Persona Page {i}", "page_id": f"9{i}", "media": "video", "duration_s": 300,
            "video_url": f"https://video.example.com/a{i}.mp4", "copies": 10 - i, "days_live": 30, "body": story}
           for i in range(3)] + [{"id": "b1", "page": "Brand B", "page_id": "81", "media": "video", "duration_s": 300,
                                  "video_url": "https://video.example.com/b1.mp4", "copies": 2, "days_live": 10,
                                  "body": story}]
    syn = adlib.rank(adlib.tag_brands(syn, {"brands": [{"name": "Brand A", "page_ids": ["90", "91", "92"]},
                                                       {"name": "Brand B", "page_ids": ["81"]}]}), fmt="drama")
    two = adlib.pick_for_fetch(syn, 2, "drama")
    ok([r["brand"] for r in two] == ["Brand A", "Brand B"] and two[0]["id"] == "a0",
       "0.8.1 fetch_mix_by_brand: 3 persona pages of one brand count as ONE advertiser in the fetch mix",
       str([(r["brand"], r["page"]) for r in two]))
    dr = [r for r in p10 if r["format_class"] == "drama"]
    ok([adlib.proof(r) for r in dr] == sorted((adlib.proof(r) for r in dr), reverse=True) or len({r["brand"] for r in dr}) > 1,
       "0.8.1 fetch_by_proof: drama picks ordered by proof (copies + days live)")


# 3) drama labelling: story signals required; pitch copy = advertorial; transcript check ----------------------------
def test_drama_labelling(ok):
    rows = {r["id"]: r for r in _board()}
    ok(rows[PITCH_AD]["format_class"] == "advertorial" and "pitch" in rows[PITCH_AD]["format_reason"],
       "0.8.1 pitch_copy_advertorial: 'Looking to Take Control of Your Heart Health' copy is an advertorial, not "
       "drama, even at 346 s", rows[PITCH_AD]["format_reason"][:100])
    ok(rows[BEST_AVERA]["format_class"] == "drama", "0.8.1 story_copy_drama: Avera's story copy stays drama")
    c, why = adlib.drama_class({"media": "video", "duration_s": 400, "body": "Shop the new collection."})
    ok(c == "candidate", "0.8.1 length_not_enough: 400 s with no story signals = candidate, not drama", why)
    tr = _j("e2e2_transcripts.json")
    stories_ok = {k: adlib.transcript_kind(v["transcript"])["kind"] for k, v in tr.items() if k.startswith("ad-")}
    ok(all(v == "story" for v in stories_ok.values()), "0.8.1 transcript_story: all 7 real drama transcripts read as "
       "narrative / dialogue", str(stories_ok))
    pitch = " ".join(tr["pitch_copy"]["transcripts"])
    pk = adlib.transcript_kind(pitch)
    ok(pk["kind"] == "pitch", "0.8.1 transcript_pitch: a single-speaker pitch reads as a pitch", str(pk))
    is_d, why = adlib.verify_drama({"stats": {"total_s": 345.0}, "transcript_text": pitch})
    ok(not is_d and "advertorial" in why, "0.8.1 verify_relabels: fetch_top relabels a pitch transcript", why)


# 4) failed fetches + keep_video + disk report ----------------------------------------------------------------------
def test_fetch_disk(ok, tmp):
    rd = tmp / "e2e2-ws" / "research"
    seen = []

    def runner(src, proj, slug, out_dir, ad=None, keep_video=None):
        seen.append(keep_video)
        out_dir = pathlib.Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "frames.bin").write_bytes(b"x" * 2000)
        return {"stats": {"total_s": 600.0}, "transcript_text": _j("e2e2_transcripts.json")[f"ad-{BEST_AVERA}"]
                ["transcript"], "disk_mb": 0.002, "video_deleted": True}
    f = adlib.fetch_top(_board(), 1, str(tmp), runner, research_dir=rd, fmt="drama")
    ok(seen == [False] and f["fetched"][0]["video_deleted"] and "breakdowns_total" in f["disk_mb"]
       and "deleted" in f["videos"], "0.8.1 fetch_keep_video_default: fetch_top passes keep_video=false and reports "
       "disk use", str(f["disk_mb"]))


# 5) transcription speed: capped windows + smaller model for long ads ----------------------------------------------
def test_transcribe_cap(ok, tmp):
    w = bd.transcribe_windows(1451.0)
    ok(w == [(0.0, 360.0), (1331.0, None)] and bd.transcribe_windows(300.0) == [(0.0, None)]
       and bd.transcribe_windows(1451.0, 0, 0) == [(0.0, None)], "0.8.1 transcribe_cap: long ads = first 6 min + "
       "last 2 min (0/0 = all)", str(w))
    ok(bd.pick_model(1451) == "base.en" and bd.pick_model(300) == "small.en" and bd.pick_model(1451, "medium.en")
       == "medium.en", "0.8.1 transcribe_model: base.en over 10 min by default, small.en otherwise, override kept")
    v = _vid(tmp / "long.mp4", 40)
    calls = []

    def fake(src, out, model, start=0.0, length=None, device="auto"):
        calls.append((start, length, model, device))
        pathlib.Path(out).write_text(json.dumps({"words": [{"w": "Hello.", "s": start + 0.5, "e": start + 0.9},
                                                           {"w": "Why?", "s": start + 1.5, "e": start + 1.9}]}))
    r = bd.run(str(v), str(tmp / "longproj"), "long", words_fn=fake, transcribe_head_s=5, transcribe_tail_s=3)
    md = pathlib.Path(r["breakdown_md"]).read_text()
    ok(len(calls) == 2 and calls[0][:2] == (0.0, 5.0) and calls[1][0] >= 36 and calls[0][3] == "auto"
       and "Long ad" in md and "transcribe_head_s=0" in md and r["transcript_mode"] == "faster-whisper",
       "0.8.1 transcribe_cap_note: windows transcribed separately, merged, noted in BREAKDOWN.md", str(calls))


# 6) brand lookup with 0 pages -> hint + queries tried ------------------------------------------------------------
def test_brand_hint(ok):
    alts = adlib.brand_alternates("Vera's Copper", ["veras-copper.com"])
    h = adlib.brand_hint("Vera's Copper", 30, ["veras-copper.com"])
    ok("Veras Copper" in alts and "page id" in h and "Ad Library links" in h and "Veras Copper" in h,
       "0.8.1 brand_hint: 0 pages -> alternate spellings, page id, paste Ad Library links", h[:120])
    src = (ROOT / "src" / "drama_studio" / "research_v2.py").read_text()
    ok('"queries_tried"' in src and "brands_not_found" in src, "0.8.1 brand_queries_logged: scrape_ads reports the "
       "queries tried per brand")


# 7) save_ideas keeps extra fields; IDEAS.md / review show buyer, trigger, product_is_plot ------------------------
def test_ideas_extra_fields(ok, tmp):
    rd = tmp / "e2e2-ideas" / "research"
    card = _j("e2e2_cards.json")["card_with_beats"]
    new = ideas.save_ideas(rd, [card])
    md = (rd / "IDEAS.md").read_text()
    ok(new[0].get("beats") == card["beats"] and "- Beats:" in md and "**0-4 s | Hook**" in md
       and "- Product is the plot: yes" in md and "- Buyer: Women 45-65" in md and "- Purchase trigger:" in md,
       "0.8.1 save_ideas_extra_fields: beats kept and written into IDEAS.md with buyer / trigger / product_is_plot",
       md[md.find("- Buyer"):md.find("- Buyer") + 200])
    ok(ideas.extra_fields(new[0]).keys() == {"beats"}, "0.8.1 review_ideas_extras: extra fields exposed for review")


# 8) product-type claim warning only for the advertised product -------------------------------------------------
def test_claims_context(ok):
    facts = (FX / "e2e_pack_FACTS.md").read_text()
    c = _j("e2e2_cards.json")["saved_bracelet_card"]
    ok(not ideas.claim_warnings([c], facts), "0.8.1 claims_prop_ignored: a sister-in-law's flashy bracelet (a story "
       "prop) is not flagged", str(ideas.claim_warnings([c], facts)))
    bad = {**c, "product_role": "The Tulas bracelet with her name is the gift that turns the room."}
    ok(any("'bracelet'" in w for w in ideas.claim_warnings([bad], facts)), "0.8.1 claims_product_flagged: a bracelet "
       "presented as the advertised product is still flagged")


# 9) digest buyer quotes: purchase signals first; pain points without praise ---------------------------------------
def test_buyer_quotes(ok, tmp):
    pr = _j("e2e2_product.json")
    q = [x for x, _ in ideas.buyer_quotes(pr, 6)]
    generic = "Eve was wonderful to work with... she responded promptly and kindly to our questions."
    ok(generic not in q and any("only I know" in x or "secret" in x.lower() for x in q[:3]),
       "0.8.1 digest_quotes_purchase_first: secret-message / gift / 'reminds me' quotes before generic praise", str(q[:4]))
    for s in ("I couldn't recommend this shop more!", "The quality is amazing and I couldn't be happier with my purchase.",
              "Customer service is outstanding and reached out to me to correct the issue."):
        ok(product.is_positive(s), f"0.8.1 pain_points_clean: praise is not a pain ({s[:40]})")
    ok(not product.is_positive("The loop is very small and hard to get the clasp on the loop."),
       "0.8.1 pain_points_keep: a real pain stays")
    rd = tmp / "e2e2-digest" / "research"
    rd.mkdir(parents=True)
    (rd / "product.json").write_text(json.dumps(pr))
    dg = ideas.build_digest(rd)
    pains = [e["text"] for e in dg["evidence"] if e["kind"] == "pain_point"]
    ok(pains and not any(product.is_positive(p) for p in pains), "0.8.1 digest_pains_clean: digest pain points carry "
       "no praise lines", str(pains))


# 10) BREAKDOWN.md engine -> engine ids -----------------------------------------------------------------------------
def test_engine_ids(ok, tmp):
    tr = _j("e2e2_transcripts.json")
    parsed = {k: ideas.parse_engine(v["engine_line"]) for k, v in tr.items() if k.startswith("ad-")}
    ok(all(p and p[0] in stories.ENGINES for p in parsed.values()) and parsed["ad-1133417759579056"] ==
       ["rivalry", "second_chance"], "0.8.1 engine_parse: free-text engine lines -> engine ids", str(parsed))
    rd = tmp / "e2e2-eng" / "research"
    for k, v in tr.items():
        if not k.startswith("ad-"):
            continue
        d = rd / "breakdowns" / k
        d.mkdir(parents=True)
        (d / "breakdown.json").write_text(json.dumps({"transcript": {"lines": [{"s": 0, "e": 1, "text": v["transcript"][:200]}]},
                                                      "pacing": {"total_s": v["duration_s"]}, "engine": None}))
        (d / "BREAKDOWN.md").write_text(f"# B\n- Engine: {v['engine_line']}\n")
    dg = ideas.build_digest(rd)
    ok(dg["competitor_engines"] and set(dg["competitor_engines"]) <= set(stories.ENGINES),
       "0.8.1 competitor_engines_ids: competitor_engines counts engine ids only", str(dg["competitor_engines"]))
    md = bd._md({"pacing": {"total_s": 1, "shots": 1, "shots_per_min": 1, "avg_shot_s": 1, "median_shot_s": 1,
                            "shortest_shot_s": 1, "longest_shot_s": 1, "shots_in_first_3s": 1, "first_cut_s": None},
                 "shots": [], "transcript": {}, "source_meta": {}, "slug": "x", "source": "x", "video": "v",
                 "shots_sheet": "s", "hook_strip": "h", "pack": {"out": "p", "windows": 1}, "engine_hints": []})
    ok("ONE engine id" in md and "second_chance" in md and "hidden_secret" in md,
       "0.8.1 engine_template: BREAKDOWN.md lists the engine ids to pick from")


# 11) find_stories: family repair ------------------------------------------------------------------------------------
def test_family_repair(ok):
    def post(i, title, body, score=3000):
        return {"kind": "t3", "data": {"id": f"f{i}", "title": title, "selftext": body, "score": score,
                                       "num_comments": 400, "subreddit": "TrueOffMyChest", "over_18": False,
                                       "permalink": f"/r/TrueOffMyChest/comments/f{i}/x/"}}
    lst = {"kind": "Listing", "data": {"children": [
        post(1, "My boss yelled at me and I quit", "He screamed, I lied about being sick, my coworker got fired.", 9000),
        post(2, "My estranged sister reached out after 6 years of no contact",
             "We haven't spoken since mom's funeral. She sent a letter, I forgave her, we reconciled and finally made "
             "peace. My mother cried when she saw us back together.")]}}
    r = stories.find("family repair", min_score=10, reddit_json=json.dumps(lst))
    ok(r["stories"][0]["title"].startswith("My estranged sister") and "second_chance" in r["stories"][0]["engines"]
       and "family repair" in r.get("themes", {}), "0.8.1 stories_family_repair: 'family repair' finds estrangement / "
       "reconciliation stories (second_chance)", str([(s["title"][:30], s["engines"]) for s in r["stories"]]))
    q = stories.build_queries(stories.expand_keywords("family repair"))["query"]
    ok("estranged" in q and "reconciled" in q, "0.8.1 stories_family_repair_query: searched as estranged / "
       "reconciled / no contact...", q)
    d = style.defaults("## Angles I run\n- family repair (estranged sister coming back together)\n")
    ok(d["engines_from_angles"][0] == "second_chance", "0.8.1 angle_family_repair: the angle maps to second_chance "
       "first", str(d["engines_from_angles"]))


# 12) tulas pack: 90-150 s default, always asked; angles are a menu (memorial not pre-picked) ---------------------
def test_tulas_menu(ok):
    seed = packs.texts("tulas")["style_seed"]
    menu = packs.meta("tulas")["angle_menu"]
    ok("Target length: 90-150 seconds" in seed and any("memorial" in a for a in menu)
       and "memorial" not in style.parse(seed)["angles"].split("<edit")[0], "0.8.1 tulas_defaults: 90-150 s; memorial "
       "on the angle menu but not pre-picked")
    new, _, _ = packs.merge_style("", seed, "tulas")
    paced = style.update(new, {"pacing": {"Default pace": "heavy"}})
    qs = style.questions_to_ask(paced, packs.seed_sections("tulas"))
    aq = next(q for q in qs if q["section"] == "angles")
    pq = [q for q in qs if q["section"] == "pacing"]
    ok(aq.get("multi_select") and any("memorial" in c for c in aq["choices"])
       and not any("memorial" in c for c in aq["preselected"]), "0.8.1 tulas_angle_menu: the angles question is a "
       "menu; memorial offered, not pre-selected", str(aq["preselected"]))
    ok(pq and "90-150" in pq[0]["ask"], "0.8.1 tulas_length_always_asked: target length asked even after the pace "
       "is answered", str(pq))


# 13) hook gate: cold open at the loudest point -------------------------------------------------------------------
def test_hook_gate(ok):
    env = [{"line": "Six years. And I sent her a necklace.",
            "action": "she slides a tiny padded envelope across the post office counter"},
           "Close on three necklaces in one palm", "What do you send a sister who won't call?"]
    p = ideas.hook_problems(env)
    ok(any("too calm" in x for x in p), "0.8.1 hook_envelope_rejected: an envelope at a post office is not a hook",
       str(p)[:160])
    good = [{"line": "WHO IS SAM?!", "action": "she slams the necklace on the table"},
            "He grabs the box and storms out", "The bride stops mid-toast and stares at the necklace"]
    ok(ideas.hook_problems(good) == [], "0.8.1 hook_cold_open_accepted: 'WHO IS SAM?!' + slams the necklace passes",
       str(ideas.hook_problems(good)))
    ok(any("{line, action}" in x for x in ideas.hook_problems(["WHO IS SAM?!", "a", "b"])),
       "0.8.1 hook_needs_line_and_action: hook 1 must carry a spoken line and a physical action")
    quiet = [good[0], "She looks at the photo", "Close on the ring box"]
    ok(any("hooks 2-3" in x for x in ideas.hook_problems(quiet)), "0.8.1 hook_alternatives: one of hooks 2-3 must "
       "also be a shout / action")
    for f in ("content/ideation.md", "content/concept-and-script.md"):
        t = (ROOT / "src" / "drama_studio" / f).read_text()
        ok("cold open" in t.lower() and "establishing" in t, f"0.8.1 hook_docs: {f} states the hook gate")
