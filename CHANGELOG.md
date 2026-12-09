# Changelog

Newest first. The top entry is shown as "What's new" in start_here.

## 0.9.5
Lessons from a full ad made start to finish with drama-studio, plus three promised features.
- Amazon reviews: Amazon only shows full reviews to signed-in shoppers, so your AI now asks you to sign in FIRST. New `amazon_reviews` tool: it opens a real Chrome window on your computer at Amazon's sign-in page, you sign in yourself (it never sees your password), then it reads every star level into `research/amazon_reviews.json`. `research_product reviews_path=` reads that file. No more made-up scrapers or invisible browser tabs.
- Faces per story moment: a take copies the face in its reference photo, so one sad face made the happy ending look teary. `build_character_prompt` now makes a calm "end" version of any face shot in a low moment (or any states you list, like "indoor, no hat"), `build_video_prompt` takes each character's `emotion` for the beat, and `preflight` warns when a happy beat uses a sad face.
- Higgsfield Soul for faces (optional): save your Higgsfield key in `drama-studio setup` and face photos are made with Soul, which looks the most like a real person. Bodies, outfits and sheets stay on ChatGPT. `make_image provider=auto` picks for you. It bills your Higgsfield account and asks you first.
- Phone screens without green screen: Wan now renders the phone, her hand and the real screen together from sharp flat screenshots (one per moment, e.g. the post, then the comments popping in). Works for any screen, not only product pages. The green-screen method is only a backup now.
- Lines cut off at the end of a clip: `cut` moves the cut point to the end of the word using the take's own sound. If the take itself ends on the word, it tells you, and it never pads with a frozen frame over silence. `final_check` now catches a frozen frame of half a second or more and lines that end right on a cut. Video prompts now leave about a second after the last line.
- Short voice samples: Kie rejects voice clips under 2 seconds. `voice_clip` now pads short ones with the room's own sound, and `render_clip` stops before sending one that's too short. Two speakers who share words no longer leak into each other's voice clip.
- Doors: video models break door swings. Prompts with a door now say to start with it already open, you get a warning, and the review guide checks doors frame by frame.
- Script check flags lines that point at things the viewer never saw ("Nobody filmed the part where I kept trying") so they get fixed before rendering.
- preflight understands "Use @Image2 for NINA's face", names like Officer Diaz (`OFFICER_DIAZ.wav` or `DIAZ.wav`), silent hands-only phone shots, and dark-window wording it used to miss.
- The final check gives the full path of your video and a command to show it in Finder, and reminds your AI to copy it to iCloud or AirDrop if you work from another computer.
- "Make it 1080p" is now explained in plain steps: the final is already 1080x1920; sharper footage means re-rendering at a higher resolution (with the cost shown first); AI upscaling is only on request.

## 0.9.4
- Transcription (faster-whisper) and frame-accurate captions (the aligner: torch + torchaudio) now come with the standard install, so breakdowns see the words and captions land on the exact frame without any extra setup. First use downloads the speech models (~150 MB and ~1.2 GB).
- Needs Python 3.12 or 3.13 (the aligner's torch has no 3.14 build); `uvx` picks or downloads one by itself. The first install after this update takes a few minutes longer.
- Older install lines with `drama-studio[transcribe]` / `[transcribe,align]` keep working. The hosted server uses CPU-only torch.

## 0.9.3
- Kie outage fix: when *.kie.ai stops resolving (registrar issue), calls fall back to Kie's published edge IP automatically. TLS still checks the real hostname. `KIE_IP` overrides it, `KIE_IP=off` turns it off.
- Voiceover: delivery tags like [quietly]/[softly]/[hurt] are stripped by default (they made voices raspy and low); [pause] is kept; `keep_tags` opts out.
- final_check `lead_air`: flags quiet before the first word of the ad (a loud open or a hold is fine).
- story_check also asks about unexplained jumps, physically impossible actions and lines with no job.

## 0.9.2
- Close still must say the brand, the offer and where to buy (FAIL): an ad has to sell.
- Music that sits under a story: `make_music` strips the words that turn Suno into a pirate/action orchestra
  ("dramatic", "epic", "cinematic", "powerful", "intense", "amplify the emotion", "orchestral") and says so in
  `style_notes`; describe instruments + key + bpm + dynamics instead. New default negative tags block drums,
  percussion, beat, vocals, choir, guitar, brass, horns, epic/heroic/adventure/action, orchestral hits, pirate, battle,
  trailer, uplifting pop, corporate and electronic. `section=hook|backstory|fight|build|grief|together|cta` uses a
  tested prompt; `list_music` shows them all (one cue per story section, silence on the reveal).
- Music level: the bed is now measured and set ~18 dB under the voices (after the duck); 10 dB under was far too loud.
  A quiet bed under the whole story is fine. `level_db=<n>` still sets it by hand.
- Captions: a cue is on while its words are spoken (+0.1 s) and off in the pauses. No minimum length and no merging of
  short cues (a single pass, so split/merge rules can never loop). Still never two speakers in one cue.
- Raw dialogue: `voice_clip` no longer denoises (denoising generated dialogue made the hiss worse, and a clone copies
  the artifacts); clone voices from the raw scene audio. `denoise=true` is still there if you want it.
- The cut levels each clip's speech toward the other lines (max +-6 dB, `"level": false` or per clip `gain_db` to
  override), and the background ducks -17 dB under narration instead of being filtered.
- `final_check` catches more of what a viewer hears: a short voice blip at a cut (FAIL), hiss-floor jumps between
  clips, lines at different loudness, captions that start before or after the words (FAIL > 250 ms, WARN > 120 ms),
  frozen picture from 0.8 s (FAIL in a cut unless the clip is a planned still), and a brand that isn't heard as often as
  the script says it (`brand=`, default your STYLE.md brand). No minimum caption length any more. Looking at the lens is
  never a defect.
- `script_check` only FAILs on mechanical problems. Hook framing, talk runs and the close are WARN advice; narration
  length and count are NOTE lines (info only: long narration held viewers).
- New `story_check` (free, prompt only): a cold-viewer read of the script that your own AI runs, listing every spot a
  stranger would think "wait, what?", with a fix per line. Notes only.
- Upscale: still off by default; `estimate upscale=true` now warns that upscalers garble product and screen text, and
  that only variations of a proven ad should be upscaled.

## 0.9.1

- Phone orders look real: `[phone in-hand]` is now one Wan 3.0 take where her own hand, the phone and the real
  product page are rendered together from references, and her thumb taps Add to cart (`build_phone_wan`, 720p, 5 s,
  about 80 credits inside your budget). The old green-screen composite stays as `[phone in-hand green]`.
- Voiceover: a `[vo NAME]` line becomes a VO take: Wan renders the shots and speaks the narration in that character's
  own voice from their voice clip (`build_vo_prompt`). The edit can lay a take's narration over other footage.
- Optional ElevenLabs (your own account and key, saved in `drama-studio setup`): `voice_clone` a character from their
  calm lines, `voiceover provider=elevenlabs` for clean narration, and a voice swap that puts the cloned voice on a
  take with the timing unchanged. Billed on your ElevenLabs plan, never your Kie budget.
- Captions land on the frame the word starts (forced alignment with the optional `[align]` extra; falls back to the
  old timing with a note).
- `preflight` (free) checks every take before you pay: refs in the right order, the same voice clip per character in
  every take, faces and product photos attached, dark windows at night, takes not too long. Every dry run shows it.
- `final_check` now flags words cut off at an edit, dead air after a hard cut, script lines missing from the
  captions and lines not heard.
- `hook_check` flags hook variations that open on near-identical frames (ad platforms can serve those as one ad).
- Fix: page screenshots no longer show a stray second status bar at the bottom.

## 0.9.0

- Works for any product now, not only jewelry. `research_product` spots the category (pet, skincare, supplement,
  kitchen/home, baby, clothing, jewelry or general) and pulls the complaints, buying triggers (aging pet, vet visit,
  itchy skin, tried others first...) and outcomes buyers actually write about. New `buying_triggers` field, also in the
  FACTS draft. Complaints hidden inside good reviews are caught; praise like "no upset stomach" isn't read as a complaint.
- Idea cards and the claim check follow the product's category, and warn on claims FACTS doesn't back (clinically
  proven, vet recommended, cures).
- Character faces look real: the face lock is a candid phone photo of the character in their own place (new `setting`
  and `moment` inputs), not a gray studio portrait. Profile, outfit and full body come from it in the same light.
- Custom music: `make_music` makes a bed just for your ad (2 takes, your Kie key, inside the Stop 1 budget) and picks
  the take whose swell lands on the payoff. `make_sfx` makes sound effects and `sfx` / `music sfx=` place them in the
  mix. The bundled presets stay free. `estimate custom_music=true sfx=N` adds them to the budget.

## 0.8.4

- `[phone in-hand]` tested on a real rendered take (Leah, wan-3.0 480p) and fixed: her thumb now stays solid in
  front of the screen (it was see-through) and there's no black ring round the screen (the old key ate the phone's
  black edge). The key now reads the take's own green, so a dim AI green keys as cleanly as #00FF00.
- The screen sits in the shot: brightness matched to the take, scaled down cleanly (no shimmering text), green
  fringe on the thumb edge turned skin-toned with no dark outline.
- Steadier tracking: a corner bent by the thumb is put back, samples land on real frames, short clips no longer
  crash.
- phone_insert in_hand with a take: the order is timed to the take's length on its own.
- No test tone ever: the composite keeps the take's own sound, or adds a silent track.
- build_phone_hold_prompt: upright phone, only the thumb on the screen, taps never change the green.

## 0.8.3

- Phone order is now the whole order: `[phone]` makes one screen recording (pick the color you asked for, type the
  name on the keyboard, set the quantity, Add to cart, cart, Checkout, Place order, Order confirmed) with touch dots.
  Free, ~7-8 s. No price or review count unless you ask.
- `[phone in-hand]`: the order on her own phone. build_phone_hold_prompt gives one green-screen take (paid, in the
  estimate); the new free phone_composite keys the green screen and lays the order in.
- Estimate shows the approved budget next to a new estimate when they differ.
- Video prompts: one shot per speaker, a silent reaction shot for actions after the last line, no "two-shot" for one
  person, no gesture ban that fights the action, start positions that allow standing up, packaging described when
  the script mentions a pouch or box, a split point when a beat is too long for the model.
- render_clip: pad_ref auto/true/false, uploads retry on SSL errors, a re-submit says "already submitted" with the
  task id; failed tool calls are marked as errors. task_status shows Kie's state and time since submit.
- Character prompts drop role words (wife, Mark's mother) and "flat stomach / not pregnant" (a long loose top
  instead).
- Tulas pack: clean necklace and pouch photos, labeled photos never used as refs, pouch description.
- Captions: never two speakers in one cue, no cue under 0.7 s, plain-list cues files work, posting-size encode.
  sync_check passes at 1 frame. voice_clip goes down to 1 s and can join short lines. words drops whisper's
  invented "Thank you" on silence. script_check honors [Ns] tags.

## 0.8.2

- Ideas: one short brief instead of long rule lists. A good idea = a stranger gets the hook in 2 seconds, the product
  causes the turn, a viewer wants one for herself or someone she loves.
- save_ideas only rejects a broken card (title, logline, hooks) or one too close to a competitor ad. Buyer, citations,
  engines, beats are optional and still shown. Never-say / claim warnings stay.
- Estimate: phone screen beats ([phone] or "Insert, phone screen") are free (made by phone_insert, 0 credits).

## 0.8.1
- Transcription fixed: the `[transcribe]` extra now pins `av<18` (newer PyAV broke faster-whisper, so every fetch_top breakdown failed). If transcription still fails, the breakdown finishes anyway with speech spans and a clear note.
- Faster on long ads: very long ads are transcribed for the first 6 min + the last 2 min (configurable, noted in BREAKDOWN.md), with the smaller base.en model over 10 min; device=auto uses a GPU when there is one.
- Disk: downloaded videos are deleted after each breakdown (keep_video=true keeps them; frames, sheets and transcripts stay), a failed breakdown's download is deleted too, and fetch_top reports disk use.
- fetch_top mixes ads by BRAND (one brand's persona pages count as one advertiser, using research/competitors.json) and fetches the drama ads with the most proof first (copies + days live).
- Drama labels need story signals, not just length: pitch copy ("Looking to...", "take control of", health benefits, no dialogue) is labelled advertorial and listed after drama ads and candidates. After a fetch, the transcript decides: narrative / dialogue = drama, a single-speaker pitch = advertorial.
- Brand lookup that finds no pages now says which searches it tried and what to do next (other spellings, the page id, or pasting Ad Library links).
- Idea hooks must hit hard: hook 1 is a cold open in the middle of the conflict at its loudest, with a spoken line AND a physical action (a shout, an accusation, something slammed, thrown or grabbed, someone storming in), on screen with people. save_ideas rejects calm or establishing hooks (an envelope at a counter is not a hook); one of hooks 2-3 must also be a shout or action.
- save_ideas keeps extra card fields (beats, outlines) and writes them into IDEAS.md; IDEAS.md and review_ideas show the buyer, the purchase trigger and whether the product is the plot.
- The "product type not in FACTS" warning only fires when the item is presented as your product, not for props other characters own.
- Research digest: buyer quotes with purchase signals come first (a secret message only she knows, gift reactions, "reminds me", "never take it off") ahead of generic praise; praise is kept out of pain points.
- BREAKDOWN.md asks for one engine id from the list, and the digest reads engine ids from it (competitor_engines lists ids).
- find_stories understands "family repair" / estrangement / reconciliation and finds second-chance stories for it.
- Tulas pack: target length 90-150 s, always asked in the style interview; angles are a menu you pick from (memorial is on it, not pre-picked).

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
