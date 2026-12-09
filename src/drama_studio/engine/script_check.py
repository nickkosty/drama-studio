"""Free script lint for drama ads (no network).

Only a mechanical problem FAILs (the script can't be parsed into beats). Creative rules (hook framing, structure,
the close, narration length) are advice: WARN lines for the script-doctor pass, NOTE lines for information. They
are patterns, not laws: a hook or structure that breaks one can still win, so the member decides.
  runtime      spoken words at ~2.4 words/s + ~1.5 s per action line (reported only, no target length)
  talk run     > 6 dialogue lines in a row with no real action between them = static talking heads (WARN)
  non-event    action lines that are only looks/pauses/silence don't count as action (WARN)
  long line    a spoken line over 14 words (keep lines short) (WARN)
  narration    VO lines before the close, their length, VO in the first beat (NOTE only: a retention study found no
               effect of narration length, and story ads held viewers through 33-59 s of VO)
  VO take      a beat with `[vo NAME]` lines: narration at ~2.3-2.6 words/s must fit the take ([Ns] tag) (WARN:
               mechanical, the take would cut it off); over ~15 s is a NOTE; no dialogue in the same beat (WARN)
  beat length  a beat over ~30 s can't be one video take: split it (WARN)
  ad hook      the first spoken line names the brand/product/offer = may sound like an ad (WARN)
  close        last beat says the brand + the offer + where to buy (link/below/tap) (FAIL each: an ad must sell);
               no reason to buy now (WARN)
  hard words   4+ syllable words in dialogue (WARN): characters talk like the buyer, not smarter
  unseen       a line that points at something the viewer never saw or can't picture ("nobody filmed the part where
               I kept trying", "what you didn't see", "after everything") (WARN): a cold viewer hears it once, so
               name the concrete thing (what she tried, what changed) or show it in an earlier beat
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
# lines that lean on an off-screen event or a vague "the part / everything" instead of a concrete thing
UNSEEN = re.compile(
    r"\b(?:the|that) (?:part|bit|side) (?:where|when|of)\b|"
    r"\b(?:nobody|no one|no-one|none of you|you) (?:ever )?(?:saw|sees|see|filmed|films|recorded|posted|showed|knew|"
    r"knows|heard)\b(?! (?:me|him|her|them|us|it|this|that|the|my|his|our)\b)|"
    r"\bwhat (?:you|they|nobody|no one) (?:didn'?t|did not|never|don'?t|won'?t) (?:see|saw|film|know|show)\b|"
    r"\b(?:nobody|no one) (?:filmed|recorded|posted|showed) (?:the|that|what)\b|"
    r"\b(?:kept|keep|was|were) (?:trying|going|fighting|pushing)[.!?,]?$|"
    r"\b(?:after|through|despite) (?:everything|all (?:of )?(?:it|that|this))\b|"
    r"\bbehind the scenes\b|\bthe rest of the story\b", re.I)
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
    fails, warns, notes, total, vo = [], [], [], 0.0, []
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
                        warns.append(f"talk run: {run} lines with no action in {b['name']}, from \"{run_start}\"")
                    run, run_start = 0, None
                else:
                    warns.append(f"non-event (doesn't count as action) in {b['name']}: \"{it['text']}\"")
            else:
                secs += 1.5
        if run > 6:
            warns.append(f"talk run: {run} lines with no action in {b['name']}, from \"{run_start}\"")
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
                notes.append(f"{b['name']} narration needs ~{need:.0f}s: one VO take holds faces best up to ~15 s, so "
                             "it may split into two VO beats (length alone isn't a problem: long narration held viewers)")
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
            warns.append(f"ad hook: the first line names the brand/product/offer, so it may read as an ad before the "
                         f"story lands: \"{said[0]['raw']}\"")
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
    for it in said + [{"text": t, "raw": t} for _, t in vo]:
        m = UNSEEN.search(it["text"].strip())
        if m:
            warns.append(f"unseen / vague: \"{it['raw']}\" points at something the viewer never saw or can't "
                         f"picture (\"{m.group(0)}\"). A cold viewer hears it once: name the concrete thing (what was "
                         "tried, what changed, what's on screen) or show it in an earlier beat")
    vo_story = [v for v in vo if v[0] != len(beats) - 1]
    if len(vo_story) > 2:
        notes.append(f"narration: {len(vo_story)} VO lines before the close (info only: narration length showed no "
                     "effect on retention; keep the fights in dialogue where you can)")
    for bi, t in vo_story:
        if len(t.split()) > 25:
            notes.append(f"narration line over 25 words (info only): \"{t[:80]}...\"")
        if bi == 0:
            notes.append(f"narration in the first beat (info only; make sure the opening still shows the conflict): "
                         f"\"{t[:80]}\"")
    return {"ok": not fails, "title": meta.get("title", ""), "runtime_s": round(total),
            "beats": [{"name": b["name"], "title": b["title"], "secs": b["secs"]} for b in beats],
            "spoken_lines": len(said), "fails": fails, "warns": warns, "notes": notes,
            "advisory": "WARN and NOTE lines are advice from patterns, not rules; only a mechanical problem FAILs"}


def render_text(path, r):
    head = f"{path}: {len(r['beats'])} beats, ~{r['runtime_s']}s  (" + ", ".join(
        f"{b['name'].split()[-1]}={b['secs']:.0f}s" for b in r["beats"]) + ")"
    lines = [head] + ["FAIL " + f for f in r["fails"]] + ["WARN " + w for w in r["warns"]] + \
        ["NOTE " + n for n in r.get("notes", [])]
    if not r["fails"] and not r["warns"] and not r.get("notes"):
        lines.append("clean")
    return "\n".join(lines)
