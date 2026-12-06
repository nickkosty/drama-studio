"""Regression tests for drama-studio research + ideation on ANY product (not only jewelry / personalized gifts).

Fixture tests/fixtures/pet_supplement_reviews.txt: real buyer text for a dog-supplement brand on Amazon (fish oil,
multivitamin, probiotic, milk thistle, heart and joint products): Amazon "customers say" review snippets (no star
ratings, mixed praise and complaints), one 1-star Amazon review, and 5-star reviews from the brand's own store
(Stamped review widget). Sources: tests/fixtures/pet_supplement_reviews.SOURCES.md. The jewelry fixture
(e2e_reviews.txt) checks the old behaviour still holds. Offline, zero paid calls.

  uv run python tests/regressions_090_agnostic_test.py
"""
import asyncio, json, os, pathlib, re, shutil, sys, tempfile

TMP = pathlib.Path(tempfile.mkdtemp(prefix="ds-090-"))
os.environ.update({"DRAMA_STUDIO_HOME": str(TMP / "home"), "DRAMA_STUDIO_OFFLINE": "1",
                   "KIE_API_KEY": "test-fake-kie-key-0900"})
os.environ.pop("OPENAI_API_KEY", None)

from mcp import Client  # noqa: E402
from drama_studio import research_v2, server  # noqa: E402
from drama_studio.engine import categories, ideas, packs, product  # noqa: E402

FX = pathlib.Path(__file__).parent / "fixtures"
PET = (FX / "pet_supplement_reviews.txt").read_text()
JEWEL = (FX / "e2e_reviews.txt").read_text()
N = {"pass": 0}


def ok(cond, label, extra=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        sys.stdout.flush()
        os._exit(1)
    N["pass"] += 1


def res(r):
    if getattr(r, "structured_content", None):
        d = r.structured_content
        return d.get("result", d) if isinstance(d, dict) and set(d) == {"result"} else d
    return json.loads(r.content[0].text)


def _norm(s):
    return re.sub(r"\s+", " ", s.replace("\u2019", "'"))


# ------------------------------------------------------------------------------------------------ pet supplement
def test_pet():
    a = product.analyze(PET, "dog fish oil supplement")
    src = _norm(PET)
    ok(a["category"]["id"] == "pet", "0.9.0 category: a dog supplement is detected as a pet product (not supplement)",
       str(a["category"]))
    objs = {o["objection"]: o for o in a["objections"]}
    need = {"pet won't eat / take it", "doesn't work / no difference", "smell / taste / feel", "packaging / leaks",
            "side effects / reaction"}
    ok(need <= set(objs), "0.9.0 pet objections: won't eat it, no difference, smell, leaks, side effects",
       str(list(objs)))
    ok(all(o["mentions"] >= 3 for k, o in objs.items() if k in need),
       "0.9.0 pet objections: each one backed by 3+ buyer sentences", str({k: o["mentions"] for k, o in objs.items()}))
    allq = [q for o in a["objections"] for q in o["quotes"]]
    ok(all(_norm(q) in src for q in allq), "0.9.0 objection quotes are verbatim")
    ok(not any("keeps their itching down" in q for q in allq),
       "0.9.0 praise is not a complaint: 'keeps their itching down' (a symptom getting better) is no objection")
    ok(not any("Haven't seen any negative side effects" in q for q in objs["side effects / reaction"]["quotes"]),
       "0.9.0 negated side effects ('no tummyache, diarrhea') are not a side-effect complaint")
    ok(any("leak" in q.lower() for q in objs["packaging / leaks"]["quotes"])
       and any(re.search(r"stink|smell", q, re.I) for q in objs["smell / taste / feel"]["quotes"]),
       "0.9.0 objection quotes are about their own objection (leak quotes under leaks, smell under smell)")
    ok(not any(o["occasion"] == "graduation" for o in a["gift_occasions"]),
       "0.9.0 'a graduated measuring cup' is not a graduation gift", str(a["gift_occasions"]))
    trig = {t["trigger"]: t for t in a["buying_triggers"]}
    ok({"aging / senior pet", "joint stiffness / limping", "itchy skin / allergies", "tummy trouble",
        "vet visit / vet advice", "shedding / dull coat"} <= set(trig),
       "0.9.0 buying triggers: senior pet, joints, itchy skin, tummy, vet, shedding", str(list(trig)))
    ok(all(_norm(t["example"]) in src and t["engines"] for t in a["buying_triggers"]),
       "0.9.0 every trigger has a verbatim example and story engines")
    eng = [x["engine"] for x in a["angles"]]
    ok("hidden_secret" not in eng and "grief_loss" in eng and any("bought for:" in x["why"] for x in a["angles"]),
       "0.9.0 pet angles come from buying triggers (aging pet -> grief_loss), not stray words ('adopted')", str(eng))
    ok(a["buyer_phrases"] and all(_norm(q) in src for q in a["buyer_phrases"]), "0.9.0 pet buyer phrases verbatim")
    ok(not any(product.GENERIC_PRAISE.search(q) and len(q.split()) <= 14 for q in a["buyer_phrases"][:3]),
       "0.9.0 buyer phrases: specific outcomes rank above 'great product, my dog loves it'", str(a["buyer_phrases"][:3]))
    ok(any(re.search(r"no longer|shiny|soft|healthier", d, re.I) for d in a["desires_outcomes"][:5]),
       "0.9.0 desires: the change buyers saw (shiny coat, no longer limping)", str(a["desires_outcomes"][:5]))
    ok(not any(re.search(r"leak|pump", p, re.I) for p in a["pain_points"][:3]),
       "0.9.0 pain points: the problem before the product first, product complaints after", str(a["pain_points"][:3]))
    md = product.facts_md(a, "dog fish oil")
    ok("### Buying triggers" in md and re.search(r"- Buyer: .*reviews mention: .*(senior|coat|joint|tummy)", md)
       and "flavours" in md, "0.9.0 FACTS draft: buying triggers section + triggers on the Buyer line", md[:600])
    q = [x for x, _ in ideas.buyer_quotes(a, 5)]
    ok(q and not any(product.GENERIC_PRAISE.search(x) and len(x.split()) <= 10 for x in q[:3]),
       "0.9.0 digest buyer quotes: purchase signals first for a pet product too", str(q[:3]))
    return a


def test_other_categories():
    skin = ("5 stars I had cystic acne for years and nothing worked. My skin cleared in a month.\n\n"
            "2 stars It broke me out around my chin and the serum felt greasy.\n\n"
            "1 star Made my sensitive skin burn. Did not help my dark spots at all.")
    a = product.analyze(skin, "niacinamide serum")
    objs = [o["objection"] for o in a["objections"]]
    ok(a["category"]["id"] == "skincare" and "breakouts / irritation" in objs
       and any(t["trigger"] == "acne / breakouts" for t in a["buying_triggers"]),
       "0.9.0 skincare: category, 'broke me out' objection, acne trigger", f"{a['category']} {objs}")
    kitchen = ("5 stars We just moved into a new apartment with a tiny kitchen and this air fryer is a game changer.\n\n"
               "2 stars Hard to clean, the basket coating started chipping after a month.\n\n"
               "1 star Way too bulky, takes up half my counter space.")
    a = product.analyze(kitchen, "air fryer")
    objs = [o["objection"] for o in a["objections"]]
    ok(a["category"]["id"] == "kitchen_home" and {"hard to clean", "too big / takes space"} <= set(objs),
       "0.9.0 kitchen: category, hard to clean + takes space objections", f"{a['category']} {objs}")
    a = product.analyze("5 stars Works as described. Arrived on time.\n\n2 stars Stopped working after a week.", "")
    ok(a["category"]["id"] == "general" and a["objections"], "0.9.0 unknown product: general category still works",
       str(a["category"]))
    occ = [o["occasion"] for o in product.analyze("Bought it as a graduation gift for my son.", "")["gift_occasions"]]
    ok("graduation" in occ, "0.9.0 a real graduation gift is still an occasion")


# ------------------------------------------------------------------------------------------------ jewelry unchanged
def test_jewelry():
    a = product.analyze(JEWEL, "Morse code necklace")
    ok(a["category"]["id"] == "jewelry", "0.9.0 jewelry text is detected as jewelry", str(a["category"]))
    ok(a["angles"][0]["engine"] == "hidden_secret" and len(a["secret_message"]) >= 3,
       "0.9.0 jewelry: secret-message angle still first", str([x["engine"] for x in a["angles"]]))
    occ = [o["occasion"] for o in a["gift_occasions"]]
    ok(occ[:3] == ["memorial", "birthday", "christmas"], "0.9.0 jewelry: gift occasions unchanged", str(occ))
    ok({"grief_loss", "class_clash", "in_law"} <= {x["engine"] for x in a["angles"]},
       "0.9.0 jewelry: memorial / christmas / wedding angles kept")
    ok(not any(t["trigger"] in categories.CATEGORIES["pet"]["triggers"] for t in a["buying_triggers"]),
       "0.9.0 jewelry: no pet triggers leak in", str(a["buying_triggers"]))
    objs = [o["objection"] for o in a["objections"]]
    ok({"shipping / delivery", "quality"} <= set(objs), "0.9.0 jewelry: shipping + quality objections kept", str(objs))
    ok(any(re.search(r"wear it|never takes it off|remind me", d, re.I) for d in a["desires_outcomes"]),
       "0.9.0 jewelry: 'I wear it every day' style desires kept")
    p = product.plan("engraved necklace")
    ok(any(u["what"] == "Gift stories" for u in p["urls"]), "0.9.0 plan: gift stories for a giftable product")
    p = product.plan("dog fish oil")
    ok(any(u["what"].startswith("Before / after") for u in p["urls"]) and not any(u["what"] == "Gift stories"
                                                                                for u in p["urls"]),
       "0.9.0 plan: before/after stories (not gift reactions) for a dog supplement")
    kw = research_v2._keywords("morse code necklace", "", [], [], ["birthday"])
    ok("morse code necklace gift for her" in kw and "morse code necklace birthday gift" in kw,
       "0.9.0 competitor keywords: jewelry keeps the gift modifiers", str(kw))
    kw = research_v2._keywords("dog fish oil", "", [], [], ["graduation"], ["aging / senior pet"])
    ok(not any("gift" in k for k in kw) and "dog fish oil before and after" in kw and "dog fish oil aging" in kw,
       "0.9.0 competitor keywords: a dog supplement gets before/after + trigger words, no gift words", str(kw))


# ------------------------------------------------------------------------------------------------ idea-card checks
PET_FACTS = """# Facts
- Brand: Pawtest
- Product: salmon fish oil for dogs
- Product words: fish oil, salmon oil, pump
- What it is: a liquid fish oil you pump onto your dog's food (salmon, cod and krill oil).
- Proof: none
"""


def test_claims():
    base = {"title": "The stairs", "logline": "x", "hooks": ["Why can't he do the stairs any more?"]}
    cw = ideas.claim_warnings([{**base, "product_role": "Pawtest chews in the jar are the fix."}], PET_FACTS)
    ok(any("'chews'" in w for w in cw), "0.9.0 pet claims: a card that calls a liquid 'chews' is warned", str(cw))
    cw = ideas.claim_warnings([{**base, "logline": "She pumps the salmon oil on his food and he runs again."}],
                              PET_FACTS)
    ok(not cw, "0.9.0 pet claims: what FACTS says (salmon oil, pump) is not warned", str(cw))
    cw = ideas.claim_warnings([{**base, "logline": "The vet-recommended Pawtest oil, clinically proven."}], PET_FACTS)
    ok(any("vet-recommended" in w for w in cw) and any("clinically proven" in w for w in cw),
       "0.9.0 claims: 'vet-recommended' / 'clinically proven' not in FACTS are warned for any product", str(cw))
    cw = ideas.claim_warnings([{**base, "product_role": "Pawtest glucosamine is the fix."}], PET_FACTS)
    ok(any("'glucosamine'" in w for w in cw), "0.9.0 pet claims: an ingredient FACTS doesn't list is warned", str(cw))
    jf = (FX / "e2e_pack_FACTS.md").read_text()
    cw = ideas.claim_warnings([{**base, "logline": "She buys a gold bracelet, links below"}], jf,
                              packs.never_say(packs.texts("tulas")["rules"]))
    ok(any("'bracelet'" in w for w in cw), "0.9.0 jewelry claims: a bracelet for a necklace brand still warned")
    ok("for someone she" in ideas.BRIEF and "pet" in ideas.BRIEF, "0.9.0 brief: not only 'someone she loves' gifts")


# ------------------------------------------------------------------------------------------------ MCP tool, end to end
async def test_tool():
    server.enable_local_mode()
    proj = TMP / "pet-proj"
    async with Client(server.mcp) as c:
        d = res(await c.call_tool("research_product", {"product": "dog fish oil", "text": PET,
                                                       "project_dir": str(proj)}))
    ok(d["category"]["id"] == "pet" and d["buying_triggers"] and "facts_path" in d,
       "0.9.0 research_product tool: category + buying triggers returned, FACTS written", str(list(d))[:300])
    pj = json.loads((proj / "research" / "product.json").read_text())
    ok(pj.get("buying_triggers") and "### Buying triggers" in pathlib.Path(d["facts_path"]).read_text(),
       "0.9.0 product.json keeps buying triggers for the digest; FACTS draft lists them")
    dg = ideas.build_digest(proj / "research")
    ok(any(e["kind"] == "objection" for e in dg["evidence"]) and any(e["kind"] == "buyer_quote"
                                                                     for e in dg["evidence"]),
       "0.9.0 digest: pet objections + buyer quotes become evidence")


def main():
    test_pet()
    test_other_categories()
    test_jewelry()
    test_claims()
    asyncio.run(test_tool())
    print(f"ALL PASS ({N['pass']} checks)")
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
