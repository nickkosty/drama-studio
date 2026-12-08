# Drama ads: the method (start here)

research (competitor ads, breakdowns, stories, digest, idea cards the member picks) -> setup -> concept -> script -> STOP 1 budget -> refs (faces, rooms) -> pilot -> STOP 2 -> render -> edit -> review
-> captions -> final check -> STOP 3

You build your OWN ad: this server teaches the method and gives you the tools to go from research to a finished,
captioned cut. Bring your brand facts, write your story, render your footage.

Three stops for the member. Everything between stops runs without asking, inside one approved budget.

## Hard rules
- Ask the member one decision per question (button choices if your client has them).
- Brand, product, offer and proof come only from the member's FACTS (template: `drama://templates/facts`). Claim nothing else.
- Keys: your Kie key (and optionally an OpenAI key for images): saved once with `drama-studio setup` or set in the
  env (`KIE_API_KEY` / `OPENAI_API_KEY`) when drama-studio runs locally, or the `X-Kie-Key` / `X-OpenAI-Key` headers
  on a hosted server. Never paste them in chat. The server never stores, logs
  or echoes them.
- Models are your choice. The recommended ones (`list_models`) are simply what works well today; pass any model id
  your provider supports. A model that isn't in the price table needs your price (`credits_per_second`, `credits` or
  `usd_per_image`) before a live run, so the budget check stays honest.
- One budget per ad, approved at Stop 1 (`budget action=approve member_confirmed=true`). Paid tools
  (`render_clip`, `make_image` with a paid provider) default to `dry_run=true`, refuse without an approved budget and
  refuse to go over it. Over budget = stop and go back to the member with what and why.
- After every paid step say what it cost and what's left (`budget action=status`).
- Media: running locally, refs can be local file paths (uploaded to Kie's file host automatically when a render needs
  a URL) and the edit tools (`words`, `frames`, `cut`, `sync_check`, `captions`, `review_pack`, `download`) work on your files
  directly.
  On a hosted server media is URL-in / URL-out: refs must be public URLs (`python -m drama_kit upload <file>`) and
  editing runs on your machine with the kit (`local_kit` tool / `drama://kit/*` resources).

## Make it yours
The tools are the workflow. Your `STYLE.md` is your taste: who you sell to, what you may claim, the angles and story
engines you like, your pace and look, your music, and what worked or flopped for YOU. Fill it once at setup
(`my_style`: a short interview), and the tools follow it: `build_video_prompt` takes your pace and look,
`script_check` warns on claims you don't allow, `music` uses your track, `remix_plan` and `find_stories` start from
your angles. They always add one idea outside your usual so you don't get stuck in one groove. After each ad, log the
result (`my_style action=log_result`): the profile grows from your own numbers, not someone else's.

## 0. Setup (free)
1. Make a project folder on your machine: `FACTS.md` at the root, one folder per ad in `ads/<slug>/`
   (`SCRIPT.md`, `refs/`, `voices/`, `clips/`, `edit/`, `qc/`, `out/`).
2. Fill `FACTS.md` from `drama://templates/facts` (brand, product words, offer phrases, where to buy, buyer's own
   words, true proof). Keep real product photos in a folder; always attach them to renders.
3. Fill `STYLE.md` with the member (`my_style action=questions`, one question at a time, then `action=set`).
4. Install ffmpeg (`brew install ffmpeg` on macOS, `winget install ffmpeg` on Windows). Running locally, the edit tools
   are built in; on a hosted server call `local_kit` once and save the files it returns.

## 1. Research + ideas + concept (free; one optional cheap key)
Every member ends up with their OWN story. Guides: `drama://guide/research` (prompt `research`) and
`drama://guide/ideation` (prompt `ideas`). Everything lands in `<project>/research/`. In short:
1. Setup first: `use_pack` when the member has a brand pack, and the STYLE.md interview (`my_style`).
2. `research_product` (product name/URL; then again with pasted reviews, Q&A, comments): verbatim buyer words, pain
   points, objections, gift occasions, buying triggers, angles, and a FACTS draft. Any product works: the category
   (pet, skincare, supplement, kitchen, baby, clothing, jewelry...) is picked up from the reviews.
3. Competitor ads: `competitors` (keywords + brands to watch), then `scrape_ads source=meta` with the member's optional
   ScrapeCreators key (dry run first: show the credit estimate, ~1 credit per 30 ads) or, free, the Meta Ad Library
   URLs it returns -> your browser -> `scrape_ads source=manual pasted=...`. Ranked by proof: days live + copies,
   `new_and_scaling`, long-form bonus, with `why` per ad.
4. Fetch + break down the top 3-5 (`scrape_ads fetch_top=3` locally, or `breakdown_ad` each) and fill each BREAKDOWN.md
   by looking at the frames.
5. `find_stories keywords=... project_dir=...`: real stories from Reddit, ranked by drama score, tagged with engines.
   Inspiration only: keep the emotional engine, invent the rest.
6. `import_results` if the member has run ads before (paste the table from any dashboard), then `research_digest`:
   one cited evidence brief (`research/DIGEST.md`).
7. `generate_ideas` -> write the idea cards -> `save_ideas` (citations, engine spread, originality are checked) ->
   `review_ideas`: the member approves / tweaks / rejects each card with buttons.
8. Concept: take an approved card; `remix_plan` on the closest breakdown gives the beat skeleton with timing. Keep only
   the structure and pacing; change the engine details, characters, setting, evidence object and every line.
Rules: `drama://rules/concept-and-script`, `drama://playbook`.

## 2. Script
Write `ads/<slug>/SCRIPT.md` from the approved idea card (`start_here stage=script` lists them) in the engine format (`drama://templates/script`, worked example in
`drama://examples/script` with its facts in `drama://examples/facts`). Mostly dialogue, lines of 2-8 words, one
buyer. No target length. Never ship the first draft:
1. `originality_check script_text=... reference_path=<reference words.json>` for each reference ad: must read
   `original` (no shared run of 10+ words, under 8% shared 5-word sequences, no shared names).
2. `script_check script_text=... facts_text=... reference_path=...` until no FAIL.
3. One script-doctor pass (rules in `drama://rules/concept-and-script`): quote each weak line, smallest fix.
4. Read it aloud in your head: anything that sounds like AI gets rewritten. Re-run the check.

## 3. STOP 1 (member): every spoken line + one budget
1. `estimate script_text=... slug=<slug>` (no network). It returns `stop1_md` (every spoken line + the table).
2. Show it in chat.
3. Ask once: "Approve these lines and a budget of N credits (~$X)?" -> `Approve N credits` / `Change lines first` /
   `Lower budget (720p->480p / fewer takes)` / `Stop`.
4. Only after "Approve": `budget action=approve slug=<slug> credits=N member_confirmed=true`.

## 4. Refs (cheap)
`build_character_prompt` with `setting` (the character's own place) and `moment` (what they feel and do right now).
The face lock is a candid vertical phone photo, as if a friend took it on an iPhone: the person in a lived-in place
with a few specific details, real window or lamp light, real skin, nothing retouched. Gray-studio portraits come out
looking fake, and the video copies that. Then derive the profile and the headless outfit plate (or the full body)
from the face lock by image-to-image, same person, same place, same light. The optional 3-panel sheet keeps its body
panels headless so no second face ends up in the video. `build_room_prompt` -> one empty master still per room, 3/4 view with
two walls, no sunbeams or stray people; other angles derived from it. Render with `make_image` (dry_run first) and
the generator you prefer:
- `provider=kie` (your Kie key) returns a `task_id`; poll `task_status` for the URL.
- `provider=openai` (your OpenAI key, `quality=low|medium|high`) returns the
  image at once: locally a saved file (`ads/<slug>/refs/` with `project_dir`) plus a Kie file-host URL when your Kie
  key is set; hosted, a public URL valid 48 h. Use it as a reference for the next step or a render.
- `provider=manual` (free) returns the prompt, what to attach and short steps for ChatGPT, Midjourney or any image
  app; then pass the downloaded file's path (locally) or a public URL (hosted, `python -m drama_kit upload <file>`).
- `model=` takes any image model id; the defaults are suggestions.
Real product photos always attached. Every character gets an intention.
Rules: `drama://rules/video-prompting`.

## 5. Pilot = the climax two-hander
`build_video_prompt beat_text=<the payoff beat> characters=[...] room=...` -> edit -> `render_clip slug=<slug>
clip_id=T6 model=seedance-2.5 duration=15 resolution=480p prompt=... image_urls=[...] dry_run=true` -> check the
cost -> same call with `dry_run=false`. It returns a `task_id` at once; poll `task_status task_id=...` until it
returns the video URL (polling never re-bills). Download it (`download` tool locally, or
`python -m drama_kit download URL clips/T6.mp4`).
Then cut each character's voice from the pilot (5-15 s, one speaker, a calm line) into `voices/NAME.wav` (recipe in
`drama://kit/recipes`), upload it, and bind it as an audio reference in the same slot in every later take.
Review the pilot yourself with `drama://guide/review` (prompt `review_video`), same as the final review.

## 6. STOP 2 (member): watch the pilot
Send the clip and the review summary. Ask: `Looks right, render the rest` / `Fix voices` / `Fix faces/look` / `Stop`.
Fixes that need a re-roll use `reroll=true` and must fit the budget.

## 7. Render the rest
Submit all remaining takes (`render_clip dry_run=false`), then poll each `task_status`. Inside the budget, re-roll
takes the review flags as BLOCKER and say what and why. A refusal for over budget goes back to the member.
Model per take is your call. What works well today: Seedance for people talking to each other; Wan for
object/product/hand inserts and the to-camera close with the speaker's voice ref (max ~4 shots per 15 s), and VO takes
(a `[vo NAME]` beat: one Wan 720p take that renders the shots and speaks the narration in NAME's voice from their voice
clip; `build_vo_prompt`, make the voice clip with `voice_clip` first). VO is for backstory and time skips, dialogue for
the fights; narration length is not a rule (long VO held viewers), but one VO take holds faces best up to ~15 s. Optional: with their own ElevenLabs account
(paid plan, Starter or higher) the member can clone a voice (`voice_clone`) for cleaner narration over any footage or
to fix a close's voice (`voiceover provider=elevenlabs`); that bills their ElevenLabs plan, never Kie credits. Any other
Kie video model id works too (`credits_per_second` for its price, `extra_input` for fields it needs).

### The phone order, in her hand (`[phone in-hand]`)
The viewer has to SEE the order, on her own phone, in her own hand. What reads real: Wan 3.0 renders the hand, the
phone and the real screen together from references, so the finger really taps and the screen picks up the room's
light. A green-screen take with the page keyed on top afterwards reads 2D and fake; it is only the fallback.
1. `build_phone_wan slug=<slug> pack=<id> (or brand/product/options) text=<the name> name=<character>
   hand="<her hands: age, sleeve cuff from the wardrobe, nails, rings>" room=<the scene's room> room_ref=<room still>
   face_ref=<face lock>` renders the REAL product page as a flat PNG (`cart=true` adds the cart screen) and returns
   `still.prompt`: a start frame of HER hand holding a phone with a solid green screen in that room (phone ~55-60% of
   the frame, nothing covering the screen).
2. Make that still with `make_image` (`still.make_image` has the arguments; provider hermes, kie, openai or manual)
   and save it to `still.save_to`. Look at it: her sleeve and hand, the whole screen solid green.
3. Call `build_phone_wan` again: it keys the page into the still ("phone in hand product page"), writes `prompt.txt`
   (a PHONE_SCREEN paragraph naming every element on the screen, "Do not invent any other website", one tap,
   silent) + `request.json`, and renders Wan 3.0 reference-to-video with two refs (that still + the flat page) at
   720p, 5 s at most: dry run first, then `dry_run=false`. Same budget and ledger as `render_clip` (~16 credits/s,
   5 s = 80 credits; `estimate` counts a `[phone in-hand]` beat as this take).
4. Check the screen text frame by frame. Garbled? `mode=i2v reroll=true` (the composite becomes the first frame).
Rules: <= 5 s on screen; never AI-upscale the insert (a plain lanczos scale in the cut); never let a model invent a
screen from scratch; no price unless it is real. `[phone]` (full-screen order recording, `phone_insert`) stays free.

## 8. Review: your AI reviews it like a human editor (every raw clip, then the cut)
Step-by-step guide: `drama://guide/review` (prompt `review_video`). No key and no cost. In short:
`review_pack video=<clip-or-cut> script_path=ads/<slug>/SCRIPT.md` -> open every sheet and `shots.jpg`; `frames
cuts=true` on the cut; transcript (`words`) vs the script line by line; `sync_check` (every clip 0.00); size, fps,
duration and loudness -> the AI-video failure checklist -> `qc/REVIEW.md`: a timestamped BLOCKER/MAJOR/MINOR fix
list with the smallest fix each (re-cut, trim, insert, or re-render one take: dry_run first, inside the budget).
With subagents, 2-3 reviewers on separate sheets in parallel, then merge. The AI can't hear the audio: it checks the
words via the transcript and sync/loudness via the tools; voice, tone and music are for the member when they watch.
Do not flag or re-roll for eyelines near the lens.

## 9. Edit (local): your AI edits it; the tools do the precise parts
The agent edits like a human editor: it watches and reads the takes and makes every creative call (which take,
every in/out point, every hold). The tools do the precise parts. Step-by-step guide: `drama://guide/editing`
(prompt `edit_video`). In short:
1. Word times per clip (`words`), review sheets per take (`review_pack`): open the frames and look.
2. Decide every in/out yourself: cut 0.2-0.4 s after the last word, 0.3-0.6 s holds between scenes, keep clear of
   stray frames at take boundaries, nothing slow after the payoff. Check them with `frames edl_path=...`.
3. Write `ads/<slug>/edit/edl.json` (`drama://templates/edl`) with a one-line `reason` per cut.
4. `cut edl_path=ads/<slug>/edit/edl.json` (or `python -m drama_kit cut ...`) -> `edit/clean.mp4` (one ffmpeg
   graph, -14 LUFS, no captions).
5. `sync_check video=ads/<slug>/edit/clean.mp4` (or `python -m drama_kit sync ...`): every clip must read 0.00 before
   anything else.
6. `frames video=ads/<slug>/edit/clean.mp4 cuts=true`: look at the frames at every cut; fix and re-cut.
7. Review the cut yourself with `drama://guide/review` (prompt `review_video`): timestamped BLOCKER/MAJOR/MINOR fix
   list in `qc/REVIEW.md`; fix every BLOCKER/MAJOR and review again until none.
8. Something looks off: make a v2 (`edl-v2.json` -> `clean-v2.mp4`) and say what changed. Effects the tools don't
   cover (speed ramps, inserts, overlays, crossfades, punch-ins): write the ffmpeg yourself from `drama://kit/recipes`.

## 10. Captions + final check (local)
1. Word times: `words video=edit/clean.mp4` (or `python -m drama_kit words edit/clean.mp4`; faster-whisper; time each
   segment separately on cuts with silent inserts), or any transcriber that gives word times.
2. Cues: `caption_cues words=[...] script_text=...` (server, free) or `python -m drama_kit cues`.
3. Burn: `captions video=edit/clean.mp4 out=out/final.mp4 cues=[...]` (or `python -m drama_kit burn edit/clean.mp4
   cues.json out/final.mp4`): 1080 by 1920, plain lanczos resize, no AI upscale by default.
4. Final check: spot-check captions vs heard words at 5+ timestamps; one caption lane (move a caption only off the
   product or a screen being read); review pack on the final; `budget action=status`.

## 11. STOP 3 (member): the final
Send `out/final.mp4`, runtime, total spend vs budget, and one line for the learnings log (what changed vs the
reference, results at 7 and 14 days).

## Reference resources
- `drama://method` (this guide), `drama://guide/research`, `drama://guide/ideation`, `drama://story-engines`, `drama://guide/editing`, `drama://guide/review`, `drama://playbook`
- `drama://rules/concept-and-script`, `drama://rules/video-prompting`, `drama://rules/production`
- `drama://templates/script`, `drama://templates/facts`, `drama://templates/edl`
- `drama://examples/script`, `drama://examples/facts`
- `drama://kit/recipes`, `drama://kit/files`
