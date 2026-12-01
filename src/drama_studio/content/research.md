# Research guide: find your own story

Goal: an ad that is YOURS. Real buyer words, a real human story as inspiration, the structure of ads that work, and
a story, people, setting and lines nobody else has. Everything here is free and needs no keys.

research_product -> buyer words -> find 10 stories -> pick an engine -> 3 reference ads -> breakdown_ad each ->
remix_plan -> write the script -> originality_check -> script_check

Ask the member one decision at a time: which story, which engine, which direction.

## 1. Product research (research_product)
1. `research_product product="<name>" url="<product page>"` with no text returns a plan: exact URLs (Amazon critical
   and recent reviews, Reddit, TikTok, YouTube). Open them with your own browser or web tool.
2. Copy 30-100 reviews, Q&A and comments as plain text, one per paragraph, star rating at the start when you can
   ("2 stars ..."). At least 10 critical ones: objections make the best story conflict.
3. `research_product product=... text="<everything you copied>" project_dir=<project>` returns buyer phrases (verbatim),
   pain points, objections, desires, gift occasions, proof claims (only if they are in the text) and angles mapped to
   engines, and writes a FACTS draft (`FACTS.md`, or `FACTS.draft.md` if you already have one).
4. Fill the `<...>` lines with the member (brand, offer, where to buy). Proof stays "none" until there is a real
   number with a source.

Never invent reviews or quotes. Only paste what you actually read.

## 2. Buyer words
Pick 3-5 quotes for `Buyer's own words`. Characters should talk like these buyers: their words, their worries,
their occasions. The top objection is a ready-made conflict ("it looked cheap" -> a class clash; "it arrived wrong"
-> a wrongful accusation).

## 3. Find 10 stories (find_stories)
`find_stories keywords="<occasion, relationship, theme words from step 1>"` searches real Reddit stories across
drama-rich communities and ranks them by a drama score (conflict, family roles, a reveal, a heated thread) and fit.
- Try 2-3 keyword sets (the gift occasion, the relationship, the objection) and `timeframe=all` for classics.
- `engines=["in_law", "grief_loss"]` filters by engine; `subs=[...]` uses other communities.
- Reddit often blocks scripts. Then it searches a free public Reddit archive (PullPush) for the same communities and
  says so (`source`, `archive_note`: scores there are snapshots, open the url for the live thread). If both fail it
  returns the exact URLs: open them with your own browser/web tool and pass the raw JSON back as `reddit_json`.
  Nothing is made up: you only get posts that were really fetched.
- Read the best 3-5 in full. Keep 10 candidates with at least 4 different engines.

Stories are inspiration only. Keep the emotional engine; change names, ages, details, setting and the evidence
object. Never copy text from a post or quote it in the ad.

## 4. Pick an engine
Read `drama://story-engines` (12 generic engines: core conflict, who wants what, typical turn, how a product can drive
the plot, hook idea types). Pick the engine where the product can do a real job in the story: be the evidence, the
gift that turns the room, the answer to the objection. Prefer an engine your competitors are not already using.

## 5. Find 3 reference ads
Look for drama ads that are clearly running (several weeks live, many variations, many comments):
- Meta Ad Library: https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=US&q=<keywords>&search_type=keyword_unordered&media_type=video
- TikTok search: https://www.tiktok.com/search/video?q=<keywords>%20storytime
- TikTok Creative Center top ads: https://ads.tiktok.com/business/creativecenter/inspiration/topads/pc/en
- YouTube Shorts: https://www.youtube.com/results?search_query=<keywords>+short+film
Use keywords for the category and the engine ("gift", "mother in law", "inheritance"), not one brand. Pick 3 ads
from 3 different advertisers, ideally with 3 different engines: you learn structure, not one ad.

## 6. Break each one down (breakdown_ad)
`breakdown_ad source="<ad URL or local file>" project_dir=<project>` (local mode) downloads it into
`research/<slug>/`, measures it (length, shots, shots per minute, average shot, first cut), saves one frame per shot,
a shots sheet, a hook strip of the first 3 s, contact sheets and a transcript (word times when faster-whisper is
installed, else speech spans: then transcribe it yourself). If a URL won't download (private, login-only), save it
yourself and pass the file path.
Then OPEN `shots.jpg`, `hook-0-3s.jpg` and the pack sheets, read the transcript and fill every `<...>` in
`BREAKDOWN.md`: hook (first 3 s), setup, the turn, product entry (timestamp + how), payoff, close/CTA, who/where,
evidence object, engine. Optionally write the beat times into `breakdown.json` (`beats`, `engine`) so remix_plan uses
them. Describe it in neutral, generic terms.

## 7. Remix plan (remix_plan)
`remix_plan breakdown_path=research/<slug>/breakdown.json facts_path=FACTS.md` returns:
- a skeleton: hook, setup, turn, product entry, payoff, close with timing proportions (scaled to `target_s`),
- pacing targets (shots per minute, average shot, hook length),
- the rules: keep ONLY structure and pacing; change engine details, characters, setting, evidence object, dialogue,
- 3 directions on 3 different engines, chosen from your FACTS (two members get different directions).
Pitch the 3 directions to the member in one paragraph each and let them pick one. Compare the 3 breakdowns: what
they share is the structure worth keeping.

## 8. Write the script
Write `ads/<slug>/SCRIPT.md` on the skeleton in the engine format (`drama://templates/script`, rules in
`drama://rules/concept-and-script`). Your people, your setting, your evidence object, your lines, your buyer's words.

## 9. originality_check
`originality_check script_text=... reference_path=research/<slug>/words.json` (or `reference_text=` with the
transcript; `other_paths=[...]` for the other references). Too close = over 8% of your 5-word sequences appear in the
reference, or any shared run of 10+ words. It lists the lines to rewrite and any shared character names. Rewrite in
your own words until every reference reads `original`.

## 10. script_check
`script_check script_text=... facts_text=... reference_path=...` until no FAIL (a too-close script is a FAIL), one
script-doctor pass, then Stop 1 (`estimate`).
