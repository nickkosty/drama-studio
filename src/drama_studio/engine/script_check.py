"""Free script lint for drama ads (no network).

Checks (FAIL blocks Stop 1, WARN is for the script-doctor pass):
  runtime      spoken words at ~2.4 words/s + ~1.5 s per action line (reported only, no target length)
  talk run     > 6 dialogue lines in a row with no real action between them = static talking heads (FAIL)
  non-event    action lines that are only looks/pauses/silence don't count as action (WARN)
  long line    a spoken line over 14 words (keep lines short) (WARN)
  narration    max 2 VO lines before the close, each <= 25 words, never in the first beat (FAIL)
  VO take      a beat with `[vo NAME]` lines: narration at ~2.3-2.6 words/s must fit the take ([Ns] tag) and should
               stay under ~15 s (narration bleeds viewers when it runs long) (WARN); no dialogue in the same beat
  beat length  a beat over ~30 s can't be one video take: split it (WARN)
  ad hook      the first spoken line names the brand/product/offer = sounds like an ad (FAIL)
  close        last beat must say the brand + the offer + where to buy (link/below/tap) (FAIL);
               no reason to buy now (WARN)
  hard words   4+ syllable words in dialogue (WARN): characters talk like the buyer, not smarter
Brand, product words and offer phrases come from the member's FACTS.md.
"""
import re
from .scriptfmt import VO_WPS, VO_WPS_MAX, contains_phrase, parse_facts, parse_script, split_list, vo_lines, vo_seconds

WPS, ACTION_S = 2.4, 1.5
NON_EVENT = re.compile(
    r"^(?:\w+\s)?(?:(?:does ?n[o']t|did ?n[o']t|won'?t|never)\s+(?:look|speak|answer|say|move|react)\w*|"
    r"looks?( out| away| down| up| at)?|stares?|glances?|watches|pauses?|sighs?|waits?|is silent|says nothing|"
    r"silence|beat|a beat|(?:she|he|they) (?:is|are) crying)\b", re.I)
GENERIC_AD = re.compile(r"\b(free shipping|% off|discount|sale|promo code|link below|shop now)\b", re.I)
GENERIC_OFFER = re.compile(r"\b(buy (?:2|two),? get (?:1|one)|b2g1|bogo|second one(?:'s| is) free|"
                           r"\d+ ?% off|free shipping|half off)\b", re.I)
WHERE = re.compile(r"\b(link|below|tap|bio|shop)\b", re.I)
URGENT = re.compile(r"\b(today|tonight|before|in time|christmas|holiday|while|still|last|now|this week)\b", re.I)
EASY = {"everything", "everybody", "anniversary", "actually", "especially", "usually", "beautiful", "funeral",
        "family", "every", "anybody", "anymore", "already", "probably", "really", "literally", "definitely",
        "everyone", "anyone", "everywhere", "anything"}


def sentences(s):
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+", s) if x.strip()]


def is_event(line):
    """An action line counts if at least one sentence is a real physical event, not a look/pause."""
    return any(not NON_EVENT.match(x) for x in sentences(line))


def syllables(w):
    return len(re.findall(r"[aeiouy]+", w.lower().rstrip("e")))


def check(script_text, facts_text=""):
    meta, beats = parse_script(script_text)
    if not beats:
        return {"ok": False, "fails": ["no BEAT headers found (format: `BEAT 1: place [tags]`)"], "warns": [],
                "beats": [], "runtime_s": 0}
    facts = parse_facts(facts_text)
    brand = facts.get("brand", "")
    product_words = split_list(facts.get("product words", "")) + ([facts["product"]] if len(facts.get("product", "")) < 40 and facts.get("product") else [])
    offer_phrases = split_list(facts.get("offer phrases", ""))
    fails, warns, total, vo = [], [], 0.0, []
    if not brand:
        warns.append("no brand in facts_text: fill in the FACTS template (resource drama://templates/facts) and pass it as facts_text so the close check can verify the brand")
    for bi, b in enumerate(beats):
        secs, run, run_start = 0.0, 0, None
        for it in b["items"]:
            k = it["kind"]
            if k in ("say", "vo"):
                n = len(it["text"].split())
                secs += n / WPS + 0.3
                if k == "vo":
                    vo.append((bi, it["text"]))
                    continue
                run += 1
                run_start = run_start or it["raw"]
                if n > 14:
                    warns.append(f"long line ({n} words) in {b['name']}: \"{it['raw']}\"")
            elif k == "act":
                secs += ACTION_S
                if is_event(it["text"]):
                    if run > 6:
                        fails.append(f"talk run: {run} lines with no action in {b['name']}, from \"{run_start}\"")
                    run, run_start = 0, None
                else:
                    warns.append(f"non-event (doesn't count as action) in {b['name']}: \"{it['text']}\"")
            else:
                secs += 1.5
        if run > 6:
            fails.append(f"talk run: {run} lines with no action in {b['name']}, from \"{run_start}\"")
        forced = next((int(t[:-1]) for t in b["tags"] if t.endswith("s") and t[:-1].isdigit()), None)
        named = vo_lines(b)
        if named:   # a VO take: the narration sets its length
            words = sum(len(it["text"].split()) for it in named)
            need = vo_seconds(words)
            secs = max(secs, need)
            if forced and words > forced * VO_WPS_MAX:
                warns.append(f"{b['name']} narration is {words} words: at {VO_WPS}-{VO_WPS_MAX} words/s it needs "
                             f"~{need:.0f}s but the take is [{forced}s]: cut words or raise the tag")
            elif not forced and need > 15:
                warns.append(f"{b['name']} narration needs ~{need:.0f}s: VO takes hold best up to ~15 s and narration "
                             "bleeds viewers when it runs long; cut words or split it into two VO beats")
            if any(it["kind"] == "say" for it in b["items"]):
                warns.append(f"{b['name']} mixes [vo] narration and dialogue: put the narration in its own beat (a VO "
                             "take has nobody speaking on screen)")
        if forced:   # [Ns] on the BEAT header = the take length the writer chose
            if secs > forced + 2 and not named:
                warns.append(f"{b['name']} is tagged [{forced}s] but its lines need ~{secs:.0f}s: raise the tag or cut")
            secs = float(forced)
        if secs > 30:
            warns.append(f"{b['name']} is ~{secs:.0f}s: more than one 30s take, split it")
        total += secs
        b["secs"] = round(secs, 1)
    said = [it for b in beats for it in b["items"] if it["kind"] == "say"]
    if said:
        first = said[0]["text"]
        hit = [w for w in ([brand] + product_words + offer_phrases) if w and contains_phrase(first, w)]
        if hit or GENERIC_AD.search(first):
            fails.append(f"ad hook: the first line names the brand/product/offer: \"{said[0]['raw']}\"")
    close = " ".join(it["text"] for it in beats[-1]["items"])
    if brand and not contains_phrase(close, brand):
        fails.append(f"close: last beat never says the brand ({brand})")
    if offer_phrases:
        if not any(contains_phrase(close, p) for p in offer_phrases):
            fails.append("close: last beat never says the offer (" + " / ".join(offer_phrases) + ")")
    elif not GENERIC_OFFER.search(close):
        fails.append("close: last beat never states an offer (add `Offer phrases:` to FACTS.md)")
    if not WHERE.search(close):
        fails.append("close: last beat never says where to buy (link/below/tap)")
    if not URGENT.search(close):
        warns.append("close: no reason to buy now (true only: the offer, a dateless holiday nudge; never a calendar date)")
    for it in said:
        for w in re.findall(r"[A-Za-z']+", it["text"]):
            if w.lower() not in EASY and syllables(w) >= 4 and not (brand and w.lower() in brand.lower()):
                warns.append(f"hard word \"{w}\": \"{it['raw']}\"")
    vo_story = [v for v in vo if v[0] != len(beats) - 1]
    if len(vo_story) > 2:
        fails.append(f"narration: {len(vo_story)} VO lines before the close (max 2; dialogue holds, narration bleeds)")
    for bi, t in vo_story:
        if len(t.split()) > 25:
            fails.append(f"narration over 25 words: \"{t[:80]}...\"")
        if bi == 0:
            fails.append(f"narration in the first beat: \"{t[:80]}\"")
    return {"ok": not fails, "title": meta.get("title", ""), "runtime_s": round(total),
            "beats": [{"name": b["name"], "title": b["title"], "secs": b["secs"]} for b in beats],
            "spoken_lines": len(said), "fails": fails, "warns": warns}


def render_text(path, r):
    head = f"{path}: {len(r['beats'])} beats, ~{r['runtime_s']}s  (" + ", ".join(
        f"{b['name'].split()[-1]}={b['secs']:.0f}s" for b in r["beats"]) + ")"
    lines = [head] + ["FAIL " + f for f in r["fails"]] + ["WARN " + w for w in r["warns"]]
    if not r["fails"] and not r["warns"]:
        lines.append("clean")
    return "\n".join(lines)
