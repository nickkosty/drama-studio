# Research guide: find your own story

Goal: an ad that is YOURS. Real buyer words, a real human story as inspiration, the structure of ads that work, and
a story, people, setting and lines nobody else has. Everything here is free; one optional cheap key (ScrapeCreators)
pulls competitor ads for you instead of copying them from the browser.

**It finds the drama ads your competitors are running and breaks them down for inspo.** `scrape_ads` keeps the
story/drama video ads (format=drama, the default), `fetch_top` breaks the best ones down across brands, and every idea
card stands on at least one of those breakdowns.

setup/pack -> research_product -> competitor ads (scrape_ads, or paste) -> fetch + break down the top 3-5 ->
find_stories -> research_digest -> generate_ideas -> member reviews (review_ideas) -> script -> originality_check +
script_check -> Stop 1

Everything lands in `<project>/research/` (ads, breakdowns, stories, product, results, DIGEST.md, IDEAS.md). The
ideas part is its own guide: `drama://guide/ideation`.

Best results: scrape your competitors by brand name, and plug in your own inspo (paste links to ads you love; breakdown_ad / scrape_ads source=manual). The tool learns structure from them, you keep your own story.

## 0. Setup first (start_here: setup -> research)
Brand pack if there is one (`use_pack`), then the STYLE.md interview (`my_style`): only what is still empty or partly
filled, plus "keep or change?" for the audience and angles the pack set. The research reads both.

Ask the member one decision at a time: which story, which engine, which direction.

## 1. Product research (research_product)
1. `research_product product="<name>" url="<product page>"` with no text returns a plan: exact URLs (Amazon critical
   and recent reviews, Reddit, TikTok, YouTube). Open them with your own browser or web tool.
2. Copy 30-100 reviews, Q&A and comments as plain text, one per paragraph, star rating at the start when you can
   ("2 stars ...", "★★☆☆☆", "Rated 2 out of 5"). At least 10 critical ones (1-3 stars): objections make the best
   story conflict. Shopify-style stores: the plan's `reviews_json` shows how to grab the reviews app's JSON (Judge.me,
   Loox, Okendo, Yotpo, Stamped...): paste that JSON as `text`, it is read directly.
3. `research_product product=... text="<everything you copied>" project_dir=<project>` returns buyer phrases (verbatim),
   pain points, objections, desires, gift occasions, buying triggers, proof claims (only if they are in the text) and
   angles mapped to engines (your STYLE.md angles first; "only I know what it says" / secret-message reviews point to
   hidden_secret). It works for any product: it reads the category from the reviews (pet, skincare, supplement,
   kitchen, baby, clothing, jewelry, or general) and looks for that category's complaints ("my dog won't eat it",
   "it broke me out", "hard to clean") and buying triggers (an aging dog, a breakout, a move). Objections also come
   from the complaint inside a good review ("love it, but the pump leaks"). It also
   writes a FACTS draft (`FACTS.md`, or `FACTS.draft.md` if you already have one), prefilled from the active brand
   pack (brand, offer, rules). Rating tokens never count as buyer words; positive benefits ("it calms me down") are
   desires, not pain points.
4. Fill the `<...>` lines with the member (brand, offer, where to buy). Proof stays "none" until there is a real
   number with a source.

Never invent reviews or quotes. Only paste what you actually read.

## 2. Buyer words
Pick 3-5 quotes for `Buyer's own words`. Characters should talk like these buyers: their words, their worries,
their occasions or the moment that made them buy. The top objection is a ready-made conflict ("it looked cheap" -> a
class clash; "it arrived wrong" -> a wrongful accusation; "my dog won't touch it" -> a rivalry with the brand that
failed; "it did nothing" -> the doubter proven wrong). A buying trigger is a ready-made setup: the old dog who can't
do the stairs any more, the breakout before the wedding, the in-laws coming to a new home.

## 3. Find 10 stories (find_stories)
`find_stories keywords="<occasion or trigger, relationship, theme words from step 1>"` searches real Reddit stories across
drama-rich communities and ranks them by a drama score (conflict, family roles, a reveal, a heated thread) and fit.
- Try 2-3 keyword sets (the gift occasion or buying trigger, the relationship, the objection) and `timeframe=all`
  for classics. For a pet product, stories about the dog (`dog, vet, in-laws`) work; add `subs=["dogs", "DogAdvice"]`
  next to the default drama subs if you want owner stories.
  Commas separate OR groups; words inside a group are AND: `husband secret necklace, affair` = (husband AND secret AND
  necklace) OR affair. Quote a "fixed phrase".
- Engine tags need 2+ signals each (max 2 per story); protective_parent needs a parent-child role.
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

## 5. Competitor DRAMA ads that are working (competitors + scrape_ads)
1. **Scrape by brand, not keyword.** A keyword search mostly returns one brand's own ads with 1 copy each, which says
   little. `competitors` (action=suggest) lists competitor brands first (a brand pack's competitor brands, your saved
   list, the advertisers seen in boards you already saved) plus secondary keywords. No brands yet? Ask the member for
   3-6 competitor brand names. Save them with `competitors action=save brands=[...]`: `scrape_ads` with no query then
   scrapes exactly those brands (one query per brand; cost = pages x brands). Your own brand is left out of the
   results (`include_own=true`, or query your own brand explicitly, to see it).
2. **With the optional ScrapeCreators key** (`drama-studio setup` locally, `X-ScrapeCreators-Key` hosted):
   `scrape_ads brands=["<brand>", ...]` (mode=brand is the default; `mode=page_id query=<id>` is exact;
   `mode=keyword query="<keyword>"` is a secondary probe). Brand mode searches every ad that names the brand and keeps
   the ones on the brand's own landing domain / pages: brands run their story ads from persona pages, which a page-name
   lookup misses. The page ids and domains it finds are saved in `research/competitors.json` (`Name (domain.com)` as a
   brand name pins the domain).
   It is a dry run first: show the member the credit estimate (~1 credit per page of ~30 ads; `max_pages` caps it),
   then `dry_run=false`. Active ads, video only, country US by default.
3. **Free path, no key:** the same call returns the exact Meta Ad Library URLs. Open them with your own browser
   tool, copy the promising video ads (the Library ID or ad link, the advertiser, "Started running on <date>",
   "N ads use this creative and text", the ad text) and paste it back with `scrape_ads source=manual pasted=...`.
   Exported JSON works too. The URL shape (keyword search, live video ads):
   https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=US&media_type=video&q=<keywords>&search_type=keyword_unordered
   Other places to look by hand: TikTok Creative Center top ads
   (https://ads.tiktok.com/business/creativecenter/inspiration/topads/pc/en), TikTok search
   (https://www.tiktok.com/search/video?q=<keywords>%20storytime), YouTube Shorts.
4. TikTok: `scrape_ads source=tiktok query=...` returns Creative Center top-ads and TikTok search URLs for your
   browser; paste what you find as `source=manual`.
5. Every ad is ranked by a proof score with the reasons in `why`:
   - **days live** (1 point per 3 days, max 60): an ad still running after weeks is paying for itself,
   - **copies** (20 points per doubling, max 80): brands duplicate the ads that scale,
   - **new_and_scaling** (+25): launched in the last 14 days with 5+ copies, a fresh winner being pushed,
   - **long_form** (+25 at 60 s, +45 at 3 min, +55 at 10 min) and **story_signals** (dialogue, "my husband", "I found
     out"...: up to +20). The length comes from the scrape (Meta encodes it in the video URL) or fetch_top measures it.
   - Sinks: **short_promo** (under 20 s: -40), **static** (image / sale graphic: -30), **promo_copy** (% off, flash
     sale, holiday sale: -15), **no_media** (a text-only snapshot: -40, never fetched). **proven_long_runner** needs a
     real video that is not a short promo.
   `format=drama` (default) puts drama ads first (60 s+ with story signals, 3 min+ preferred), then candidates (length
   unknown: fetch_top measures and reads them), and only counts the promos it filtered out; `format=all` shows every ad.
   The top rows mix advertisers round-robin. The board is `research/ads/<source>/<slug>/board.md`. Show the member the
   top of it.
6. Prefer 3-5 ads from different advertisers, ideally with different engines: you learn structure, not one ad.

## 6. Break the top 3-5 down (scrape_ads fetch_top / breakdown_ad)
`scrape_ads fetch_top=3` (local) downloads the top drama ads of a board (round-robin across brands, max 1-2 per
brand) and breaks each one down into `research/breakdowns/ad-<id>/`; with format=drama it measures each one and reads
the transcript, drops the ones that turn out to be pitches or short promos and tries the next pick. With no query /
brands it uses the board you saved last (or `name=<board>`): no new scrape, no credits. Media URLs expire after a few
days: fetch soon after scraping. `breakdown_ad` with a board ad's id or Ad Library link also lands in
`research/breakdowns/ad-<id>/`, titled with the brand and ad id and linked to the Ad Library. Long videos get shots
sheets in pages of 60 and at most 36 sampled contact sheets. For any other ad:
`breakdown_ad source="<ad URL or local file>" project_dir=<project>` (local mode) downloads it into
`research/<slug>/`, measures it (length, shots, shots per minute, average shot, first cut), saves one frame per shot,
a shots sheet, a hook strip of the first 3 s, contact sheets and a transcript (word times when faster-whisper is
installed, else speech spans: then transcribe it yourself; a failed transcription falls back to speech spans and
says why, never failing the breakdown; very long ads are transcribed for the first 6 min + last 2 min). Downloaded
videos are deleted after the breakdown (keep_video=true keeps them); frames, sheets and the transcript stay. If a URL won't download (private, login-only), save it
yourself and pass the file path.
Then OPEN `shots.jpg`, `hook-0-3s.jpg` and the pack sheets, read the transcript and fill every `<...>` in
`BREAKDOWN.md`: hook (first 3 s), setup, the turn, product entry (timestamp + how), payoff, close/CTA, who/where,
evidence object, engine. Optionally write the beat times into `breakdown.json` (`beats`, `engine`) so remix_plan uses
them. Describe it in neutral, generic terms.

## 7. Digest and ideas
`find_stories ... project_dir=<project>` saves the stories. If the member has run ads before, paste their results
table into `import_results` (any platform). Then `research_digest` compiles one cited evidence brief
(`research/DIGEST.md`), and the ideas loop starts: `generate_ideas` -> write the cards -> `save_ideas` (checks the
citations, the engine spread and originality) -> `review_ideas` (the member approves / tweaks / rejects with buttons).
Full guide: `drama://guide/ideation`.

## 8. Remix plan (remix_plan)
`remix_plan breakdown_path=research/<slug>/breakdown.json facts_path=FACTS.md` returns:
- a skeleton: hook, setup, turn, product entry, payoff, close with timing proportions (scaled to `target_s`),
- pacing targets (shots per minute, average shot, hook length),
- the rules: keep ONLY structure and pacing; change engine details, characters, setting, evidence object, dialogue,
- 3 directions on 3 different engines, chosen from your FACTS (two members get different directions).
With an approved idea card, use the skeleton for its beats and timing. Without one, pitch the 3 directions to the
member in one paragraph each and let them pick one. Compare the breakdowns: what they share is the structure worth
keeping.

## 9. Write the script
Write `ads/<slug>/SCRIPT.md` from the approved idea (`start_here stage=script` lists them) on the skeleton in the engine format (`drama://templates/script`, rules in
`drama://rules/concept-and-script`). Your people, your setting, your evidence object, your lines, your buyer's words.

## 10. originality_check
`originality_check script_text=... reference_path=research/<slug>/words.json` (or `reference_text=` with the
transcript; `other_paths=[...]` for the other references). Too close = over 8% of your 5-word sequences appear in the
reference, or any shared run of 10+ words. It lists the lines to rewrite and any shared character names. Rewrite in
your own words until every reference reads `original`.

## 11. script_check
`script_check script_text=... facts_text=... reference_path=...` until no FAIL (a too-close script is a FAIL), one
script-doctor pass, then Stop 1 (`estimate`).
