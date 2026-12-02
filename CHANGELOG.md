# Changelog

Newest first. The top entry is shown as "What's new" in start_here.

## 0.8.0
- It finds the drama ads your competitors are running and breaks them down for inspo. scrape_ads has format=drama (the default): story/drama video ads first (60 s+, 3 min+ preferred, dialogue and story signals), then candidates whose length isn't known yet; short promos, sale graphics, image ads and text-only snapshots are counted, not shown (format=all shows every ad).
- Better ranking for drama: long-form bonuses (60 s / 3 min / 10 min), story-signal bonus, penalties for very short promos, static graphics and sale copy. The video length is read from the scrape (Meta puts it in the video URL), so long story ads rank on top before anything is downloaded. The top of the board mixes advertisers.
- Brand lookup finds a brand's persona pages too: it searches every ad naming the brand and keeps the ones on the brand's own site, then saves the page ids and domains in research/competitors.json.
- fetch_top picks the top drama ads across brands (1-2 per brand), measures each one, reads the transcript and skips the ones that turn out to be a pitch. With no search it uses the board you saved last: no new scrape, no credits.
- breakdown_ad on a board ad (its id or Ad Library link) saves to research/breakdowns/ad-<id>/ with the brand, days live, copies and Ad Library link. Fixed a breakdown crash on short videos (a sliver at the end of the contact sheets). Long videos get shots sheets in pages and at most 36 contact sheets.
- Idea cards must prove the BUY: who buys after watching, the moment that makes her want it, self or gift, and whether the product is the plot. Each card cites a competitor drama-ad breakdown, and cards are ranked by buy strength first. save_ideas also warns about product types or materials not in your FACTS and your brand pack's never-say list. review_ideas shows the buyer and trigger on every card.
- research_product: counts 1-3 star reviews correctly, reads review-app JSON (Judge.me, Loox, Okendo, Yotpo, Stamped), keeps rating tokens out of quotes and proof, sorts happy benefits into desires (not pain points), spots the "only I know what it says" angle, uses your STYLE.md angles, and prefills the FACTS draft from your brand pack.
- Research digest: drama-ad breakdowns come first (cited by the Ad Library link), duplicates and failed fetches are left out, pack placeholder text is never a buyer quote, and Reddit excerpts skip the "I am not OOP" headers.
- find_stories: commas = OR, spaces = AND in keywords; engine tags need 2+ signals (max 2 per story).
- Setup comes first in start_here; use_pack reports partly filled sections; my_style accepts action=show and asks you to keep or change the pack's audience and angles; your own target length is welcome.
- Optional transcription: install with the drama-studio[transcribe] extra (start_here tells you when it's missing).
- Tulas pack: competitor brands Resilia, Lymphoria, Avera, Ryze and Vera's Copper, with their sites.

## 0.7.2
- Competitor research is brand-first: scrape_ads searches by brand name by default (keyword search mostly returned one brand's own ads with 1 copy each). Pass brands=[...] for one search per brand; the cost estimate is pages x brands.
- scrape_ads with no search uses your saved competitor list (competitors action=save), or your brand pack's competitor brands; with none it asks you for 3-6 competitor brand names. Your own brand is left out of the results unless you ask for it.
- competitors suggests brands first (a brand pack's brands on top); keywords are secondary.
- Tulas pack: adds 4 competitor brands to scrape.
- Best results: scrape your competitors by brand name, and plug in your own inspo (paste links to ads you love; breakdown_ad / scrape_ads source=manual). The tool learns structure from them, you keep your own story.

## 0.7.1
- voice_clip keeps the clip inside the speaker's time range (within=), so no other voice leaks in at the edges.

## 0.7.0
- Research v2: find competitor ads that are working. scrape_ads pulls live video ads from the Meta Ad Library with your own optional ScrapeCreators key (cheap, ~1 credit per 30 ads, always shows the cost first), or gives your AI the free Ad Library and TikTok links to paste back. Every ad is ranked by days live and copies, with a "new and scaling" flag and the reason for each score.
- scrape_ads fetch_top breaks the best ads down for you (shots, frames, transcript). competitors suggests search words and the brands to watch.
- Everything lands in your project's research/ folder. research_digest puts it on one page with a source for every item.
- import_results: paste a results table from any dashboard; it ranks your ads, links them to the ads you made and can log what worked to STYLE.md.
- Ideas loop: generate_ideas, save_ideas and review_ideas. Your AI writes idea cards backed by proof, they are checked (sources, story variety, originality), and you approve, tweak or reject each one with buttons. The idea you approve becomes the script.
- drama-studio setup asks for the optional ScrapeCreators key (hosted: X-ScrapeCreators-Key header).

## 0.6.0
- Phone order insert (phone_insert, free): when a character orders, cut to a REAL product page on a phone instead of an AI screen. The name is typed in letter by letter, no invented price, on your own green-screen hand photo or a clean built-in phone. With the Tulas pack you get the Tulas page with the name and its Morse code beads.
- Cleaner cuts automatically: cut now removes the 1-3 stray flash frames generated takes leave at cuts, and fills dead silence (muted inserts) with the room's own sound. Also as separate tools: deflash, roomtone.
- `cover` in the EDL lays an insert over a line while the voice keeps playing.
- voice_clip: cuts a clean, calm 6-9 s voice sample for one character from a take, so every take keeps the same voice.
- final_check: one check before posting (size, loudness, flash/black/frozen frames, sound dropouts, captions, sync) as PASS/WARN/FAIL.

## 0.5.1
- Fix: STYLE.md sections still holding the template's <hint> text now count as empty everywhere (my_style, start_here and the style interview), so nothing unanswered looks filled.
- my_style action=questions (and get) now lists only the questions still to ask.
- Tulas pack: your default pace (brisk or heavy) is left for you to pick, so the interview still asks it; the pack's target length stays.

## 0.5.0
- Brand packs: make ads for Tulas? Say "Set me up with the Tulas pack". It loads the product facts, offer, brand rules and real product photos into your project. You still pick your own story.
- New tools list_packs and use_pack, and a brand_pack prompt. Your own FACTS.md, photos and STYLE.md answers are never overwritten.
- With a pack active, script_check also warns on the brand's never-say list, and video prompts use the brand's pronunciation.

## 0.4.2
- Make character and room images with your AI app's own image tool (make_image provider=hermes), e.g. on your ChatGPT plan in Hermes: no key, no per-image cost.
- Setup guide now covers installing Hermes, connecting Claude or ChatGPT, and ChatGPT images.

## 0.4.1
- Updates reach you automatically: restart your app and it pulls the newest version.
- start_here tells you when a newer version is out and shows what's new.

## 0.4.0
- Structured video prompts with scoped references and timed shots.
- Six bundled music presets (list_music) with a payoff moment.
- STYLE.md: your own taste profile that the tools follow and that learns from your results.

## 0.3.0
- Free research tools: research_product, find_stories, breakdown_ad, remix_plan, originality_check.

## 0.2.0
- Keys saved once with `drama-studio setup` (hidden prompt, stays on your computer); `drama-studio keys` checks them.
- Simple quick start for Hermes and other apps.
