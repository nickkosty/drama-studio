# Editing guide (for the AI doing the edit)

You are the editor. You watch and read the material and make every creative decision: which take, where each clip
starts and ends, how long a reaction holds, what gets cut. The tools are helpers that do the precise parts (word
times, frame grabs, a sync-safe cut, a lip-sync check, caption burn). Never hand the decisions to a tool, and never
judge a cut you haven't looked at.

Tool names below are the local MCP tools; on a hosted server the same steps run with the kit
(`python -m drama_kit words|speech|frames|pack|cut|sync|cues|burn|phone|phone-wan|deflash|voice|roomtone|check`). Every tool returns absolute file paths: open
the images and look at them.

Folder: `ads/<slug>/` with `SCRIPT.md`, `clips/`, `edit/`, `qc/`, `out/`.

## 1. Gather the takes
1. List `clips/` and match every file to its beat in `SCRIPT.md` (T1 = beat 1, re-rolls as T3b, T3c...).
2. For each beat pick the take to use. If there are several, look at the review sheets of each (step 3) and pick on
   faces, hands, sync and performance, not on the first one you find.
3. Note anything missing (a beat with no usable take): that is a re-roll inside the budget or a cut-around, decided
   now, not after the edit.

## Voice refs (at the pilot, before the other takes)
Every character keeps ONE voice across the ad only if every take gets the same voice reference in the same slot.
Cut it from the pilot take: `voice_clip video=clips/T6.mp4 out=voices/MAYA.wav words_path=clips/T6.words.json
text="<her lines from the script>"` (kit: `python -m drama_kit voice clips/T6.mp4 voices/MAYA.wav --words
clips/T6.words.json --text "..."`).
- It picks 6-9 s of contiguous CALM lines (loudness spread and level checked): a shouted or crying line clones as a
  shouting or crying voice on every later line, including the close.
- One speaker only: pass `text` (their lines) or `within=[[s, e]]` (where they talk) on a two-hander.
- Cut on word boundaries, RAW audio (never denoise generated dialogue: it made the hiss worse in A/B tests, and a
  clone made from a cleaned copy carries the artifacts), loudness-normalised mono wav. Listen once.
- Bind it as the same audio ref slot in every take of that character (always the first audio ref, for example).
  Under 6 s still works (it warns); a calm line from another take is better than a short one.

## Narration (VO takes and ElevenLabs)
- A VO take already has the narration in the character's voice: cut it like any take (its shots are separate hard
  cuts inside it).
- Lift the narration onto other footage: give a clip `"audio": {"src": "../clips/T3.mp4", "in": 1.0}` in the EDL; that
  clip shows its own picture and plays T3's sound from 1.0 s for the same length. sync_check skips its audio.
- ElevenLabs narration (optional, `voiceover provider=elevenlabs`): add it to the EDL's top-level list
  `"vo": [{"src": "../vo/DANA-xxxx.mp3", "at": 7.5, "duck_db": -17}]` (`at` = seconds in the cut). The takes' own
  sound drops 14 dB while it plays; run `music` after the cut and the bed ducks under the narration too.
- A to-camera close that came out in a different voice: `voiceover provider=elevenlabs name=<who> take=clips/T9.mp4`
  (speech to speech) gives the same take with the cloned voice; same timing, so lip sync holds. Use the new file in
  the EDL.
- Keep narration short. Viewers leave when it runs long; dialogue holds them.

## 2. Word timings per clip
`words video=clips/T1.mp4` for every take you use.
- With faster-whisper installed you get word times `[{w, s, e}]`. Without it you get speech spans and silences from
  ffmpeg silencedetect: enough to place cuts, not enough for captions.
- Time each clip separately. Whole-cut times drift after silent inserts.
- Write down per clip: first word start, last word end, and any line that is clipped, doubled or mumbled.

## 3. Review sheets: LOOK at the frames
`review_pack video=clips/T1.mp4 script_path=ads/<slug>/SCRIPT.md` per take. Open every sheet it returns
(`sheets`, `shots_sheet`) and read `REVIEWER.md`.
- Mark defects with times: hands, faces morphing, props popping, the wrong mouth moving, people fading into
  furniture, daylight in a night window, garbled screens.
- A defect inside a line you need = re-roll or cover it with an insert. A defect before the first word or after the
  last = trim it out.
- Split the sheets across reviewer subagents if you have them (<= 8 sheets each), then merge. The full review
  procedure (what to check, fix list format) is `drama://guide/review`.

## 4. Decide in and out points per clip
For every clip decide `in` and `out` yourself, with a reason:
- `in`: just before the action or first word that matters. Drop dead air and the model's settling frames at the head
  (often the first 0.2-0.5 s).
- `out`: ~0.2-0.4 s after the last word, unless you hold a reaction on purpose. A reaction is held because it
  lands the beat, not because the take is long. `cut` moves an out that lands inside a word (or right on its end) to
  the word's end from the take's own audio. If the take itself ends on the word (`tail_short`), NEVER pad it with a
  frozen frame over silence (it reads as a stall; final_check FAILs frozen picture >= 0.5 s): start the next clip
  under the word's end, cover with a cutaway, or re-render the take with a beat after the line.
- Between scenes: a natural hold of 0.3-0.6 s. Nothing slow after the payoff; the close follows fast.
- Inside one scene, a line and its answer stay tight. A silent reaction insert between them usually kills the beat.
- Take boundaries: generated takes often end on a flash, a morph or a frame from another shot. Keep `out` at least a
  few frames clear of the end of the take.
- Check your choices before cutting: `frames edl_path=ads/<slug>/edit/edl.json` exports the `in` and `out` frame of
  every clip from the source takes. Open them. No half-blinks, no frozen mid-gesture, no stray shot.
- Step through each boundary with `frames video=clips/T2.mp4 times=[7.9, 8.0, 8.1, 8.2]` when unsure.

## 5. Write the EDL
`ads/<slug>/edit/edl.json` (template `drama://templates/edl`). Write it yourself, one entry per clip, in story order,
with a one-line `reason` per cut:

```json
{"canvas": {"w": 480, "h": 854, "fps": 24}, "loudness": -14,
 "main": [
  {"id": "T1", "src": "../clips/T1.mp4", "in": 0.3, "out": 9.6, "reason": "drop settling frames; out 0.3 s after 'again'"},
  {"id": "T2", "src": "../clips/T2b.mp4", "in": 0.4, "out": 8.2, "reason": "re-roll b: hands clean; hold on her face 0.4 s"},
  {"id": "T3", "src": "../clips/T3.mp4", "in": 0.0, "out": 3.0, "mute": true, "reason": "product insert, 3 s max"}
 ]}
```

Options per clip: `mute` (inserts without dialogue), `zoom` + `focus` (punch-in, e.g. `1.2`, `[0.5, 0.4]`),
`cover` (an insert's picture over this clip while its audio keeps playing:
`"cover": [{"src": "../inserts/phone.mp4", "at": 1.2, "dur": 3.0}]`, `at` = seconds after the clip's `in`).
`src` paths are relative to the EDL. Canvas = the takes' own size and fps; the final is scaled at caption time.

## 5b. Phone order insert (when a character orders)
Never let the video model show a phone screen (AI screens are nonsense, and a phone hidden below frame reads as
nothing). In the take she holds the phone low or the camera stays on her face; then cut to a REAL screen:
`phone_insert out=ads/<slug>/inserts/phone.mp4 pack=tulas text="Margaret" options=["Color: Gold"] qty=2
edl_path=ads/<slug>/edit/edl.json` (or brand=... product=... photo=...; kit: `python -m drama_kit phone ... --qty 2`).
- Script tag `[phone]` = this flow, free: one screen recording of the whole order (pick the option, type the name,
  quantity, Add to cart, cart, Checkout, Place order, Order confirmed) with touch dots, ~7-8 s, silent. Headless
  Chrome renders it (no Chrome = `mode=page screens=[your screenshot]`). No price or review count unless real.
- On a clean built-in phone mock, your green-screen hand still (`plate=`, screen found or `corners`), or
  `full_screen=true`.
- `[phone in-hand]` = her own hand on her phone, and any other phone screen (a post with comments popping in, a text
  thread): `build_phone_wan` (the default). Wan 3.0 renders the hand, the phone and the REAL screen together from
  refs: a frame of the neighbouring take (`scene=`) + SHARP FLAT screenshots of the screen, one per state in order
  (`screens=[...]` / `screen_html=[...]`, `screen_elements` naming the words on each). No green screen, no keying.
  Silent, 720p, <= 5 s, ~80 cr in the estimate. Splice it with a plain lanczos scale, never an AI upscale; check the
  screen text frame by frame (garbled twice: the green-still `mode=i2v` fallback).
- Fallback (`[phone in-hand green]`, reads more 2D): `build_phone_hold_prompt` -> `render_clip` ->
  `phone_composite take=<that take> screen=<the flow's -screen.mp4>` keys the green screen and lays the order in.
- In the EDL: its own `mute` clip, or a `cover` on the clip where she says she's ordering (her line keeps playing).
  Open frames: name spelled right, right color and quantity.

## 6. Cut
`cut edl_path=ads/<slug>/edit/edl.json` -> `edit/clean.mp4` + `clean.mp4.log.json`. One ffmpeg graph: every clip's
video and audio are trimmed together, so lip sync stays as generated; -14 LUFS.
Never cut by rendering segments separately and joining them (picture drifts off the voices after ~20 s).
Two clean-ups run after the cut (on by default; each only changes the file when it finds something; the result says
what it fixed):
- `deflash`: generated takes leave 1-3 stray frames (a third shot, a blend, a flash) at their internal cuts, and your
  trims can land on them. Frames at a cut that match neither the shot before nor after are replaced by the neighbour
  frame; same length, audio untouched. Standalone on any file: `deflash video=...` (`report_only=true` lists them).
- `roomtone`: muted inserts and silent clips leave dead digital silence, which sounds like the audio cutting out. The
  gaps get low room tone built from the takes' own quietest steady stretch (phase-randomised, so no creak or knock
  repeats). Standalone: `roomtone video=...`; `tone_only_secs=10` writes a room-tone wav for your own mixes.
Turn either off with `deflash=false` / `roomtone=false` (kit: `--no-deflash`, `--no-roomtone`).

## 7. Sync check
`sync_check video=ads/<slug>/edit/clean.mp4`: every clip must read 0.00. Static shots can read +-1 frame as match
noise; look at those. Anything else off: fix the EDL and re-cut. Nothing else happens until sync is clean.

## 8. Look at every cut
`frames video=ads/<slug>/edit/clean.mp4 cuts=true` -> per cut the last frame before, the first frame after and a
strip of the frames around it. Open every one.
- A frame from another shot in the strip, a flash, a black frame, a jump inside a shot: move that `in`/`out` by a few
  frames and re-cut.
- Listen around each cut too: a word clipped mid-syllable or a breath cut in half means the `out` is too tight.
- Then watch the whole cut start to finish (or read `review_pack` sheets of it) for pacing: does every beat land,
  is any hold too long, does the close come fast?

## 9. Music (optional)
Mix music on `clean.mp4` BEFORE captions. Dialogue always wins. Pick a preset (free, the default), bring your own
track, or make a bed for this ad (below).

Presets ship with drama-studio: `list_music` shows each one's id, mood, best_for, length, recommended `start_at` and
its swells (where the track gets louder). Pick by the ad's feeling, not by habit:
- `story-ill-tell`: slow build, near-silent first minute, big swells: confession, backstory, slow reveal, long ads.
- `storytelling`: even and steady, never jumps: dialogue-heavy ads, setup scenes, any length.
- `sad`: melancholic, lifts at 36 s: grief, apology, the low point before the turn.
- `a-close-friend`: warm and tender, fades out from ~44 s: warm close, reconciliation, gift moment.
- `letter-to-my-younger-self`: reflective, bittersweet, quiet middle: growth, self-care, letter-style moments.
- `je-te-laisserai-des-mots`: romantic and rising, strong swell at 30 s: love story, reunion, heartfelt reveal.

`music video=edit/clean.mp4 preset=sad out=edit/clean-music.mp4` (kit: `python -m drama_kit music edit/clean.mp4
edit/clean-music.mp4 --preset sad`; `python -m drama_kit music --list`). Your own track: `music_path=<song>` (kit:
`python -m drama_kit music <video> <song> <out>`). With neither, the Music line of the member's STYLE.md is used.
- `payoff_at=<seconds in the video>`: the song starts where its swell lands on your payoff (the reveal, the hug, the
  product moment). Works on your own track too (the swells are measured). If the swell can't land (it comes earlier
  than the payoff), the result says so and how to let the music enter later with `sections`.
- Level: by default the bed is measured and set ~18 dB under the dialogue (after the duck, corrected in up to two
  more passes). 10 dB under was far too loud in real ads. A quiet scored bed under the whole story is fine; it does
  not need to drop out under dialogue. `level_db=<n>` (or the member's STYLE.md Level dB) sets it by hand instead.
  `duck=true` pulls it a little further under every line.
- `fade_in=1.5`, `fade_out=1.5` soft start and end; `start_at` = seconds into the song to begin (default: the
  preset's).
- Short songs loop, long ones are trimmed to the video; the video stream is copied; the final mix is -14 LUFS.
- `sections=[[2, 9], [21, 27]]` keeps music only in montage stretches (each fades in and out).
- Check the returned `loudness.music_under_dialogue_db` (~18 is right; 10 is too loud) and listen to a few lines:
  every word must stay clear.
- One cue per story section beats one flat bed: hook, backstory, fight, build into the reveal, (silence on the
  reveal), grief, coming together, close. Make each cue (or preset stretch) and lay them with `sections`.

Bring your own: royalty-free sources are the YouTube Audio Library, Pixabay Music, the TikTok and Meta commercial
sound libraries, or your own licensed or generated track. Match the mood: for emotional family dramas a soft piano or
strings bed; no lyrics under dialogue.

### A bed made for this ad (optional, paid)
The presets are free and always work. When the member wants music written for this story, and the Stop 1 budget has
it (`estimate custom_music=true`), make one with `make_music` on their own Kie key: about 12 credits for 2 takes.
1. Describe the SOUND, not the feeling: 1-2 instruments + a low support instrument, key, bpm, dynamics and what it
   does in this part of the story (e.g. "felt piano + low cello, minor key, 66 bpm, very quiet, intimate family drama
   TV underscore, no drums"). Never "dramatic", "epic", "cinematic", "powerful", "intense" or "amplify the emotion":
   Suno turns those into a pirate/action orchestra (the tool removes them and says so in `style_notes`). No artist or
   song names. Or pass `section=hook|backstory|fight|build|grief|together|cta` for a tested template (`list_music`
   shows them all). Best: one cue per story section, with silence on the reveal. The tool adds the bed rules (no
   vocals, no drums, very quiet, one soft swell near `payoff_at`) and the default negative tags (drums, percussion,
   vocals, choir, guitar, brass, horns, epic, heroic, adventure, action, orchestral hits, pirate, battle, trailer,
   uplifting pop, corporate, electronic), and asks for a track a bit longer than the cut.
2. `make_music slug=<ad> style="..." video=edit/clean.mp4 payoff_at=<s>` dry run first, then `dry_run=false`. Same
   budget rules as a render: it refuses without an approved budget or over it, and sending the same take again never
   bills twice (`reroll=true` makes a new one, billed again).
3. Poll with `make_music slug=<ad> task_id=<id> video=edit/clean.mp4 payoff_at=<s>` every ~20 s. When it is done,
   both takes are saved to `ads/<slug>/music/`, measured the same way as the presets (swells, loudness, loudest
   second), and the take whose swell lands best on the payoff is picked, with the `start_at` that lands it.
4. Mix it like any track: `music video=edit/clean.mp4 music_path=<picked take> start_at=<start_at>`. Listen to both
   takes when you can; use the other one if it suits the story better.
Kit (hosted): download both takes, then `python -m drama_kit takes <take1> <take2> --payoff-at <s> --video-s <len>`.

### Sound effects (optional, paid)
A few short effects on key actions (a door slam, glass breaking, a phone buzz) make a scene feel real. Keep them to
the moments that matter, two to four per ad; count them at Stop 1 (`estimate sfx=<n>`, 3 credits each).
1. `make_sfx slug=<ad> sfx_id=door-slam prompt="a heavy wooden door slams shut in a small hallway"` (dry run first,
   then `dry_run=false`; one ledger line per `sfx_id`, a resubmit never bills twice). Poll with `task_id=<id>`: the
   effect is saved to `ads/<slug>/sfx/`. Your own effect files work too.
2. Place them at the second the action happens on screen (find it with `frames`): in the same pass as the music,
   `music ... sfx=[{"path": "ads/<slug>/sfx/door-slam.mp3", "at": 12.4}]`, or alone with `sfx video=... sfx=[...]`
   (kit: `python -m drama_kit sfx <video> <out> --sfx <file> <seconds>`).
3. Each effect sits just under the voices (`level_db`, default -3) and is pulled further down while someone talks,
   so a slam never covers a line; the music ducks under it too. Listen around every effect: if a word gets covered,
   move the effect a little or lower its `level_db`.

Then caption the music version (`captions video=edit/clean-music.mp4 ...`).

## 10. Captions
1. Word times on the cut: `words video=edit/clean.mp4` (faster-whisper), or per segment and offset by each clip's
   `start` in `clean.mp4.log.json` when the cut has silent inserts.
2. Cues: `caption_cues words=[...] script_text=<SCRIPT.md>`: spelling from the script, timing from the words, 2-4
   words per cue, never two speakers in one cue. A cue is on while its words are spoken (+~0.1 s) and off in the
   pauses: no minimum length and no merging of short cues (a short line gets a short cue). Fix any cue that reads
   wrong before burning.
3. Burn on the music version, timed on the cut before music: `captions video=edit/clean-music.mp4
   out=out/final.mp4 cues=[...] align_audio=edit/clean.mp4` (1080 by 1920, one lane, lanczos scale). Kit:
   `python -m drama_kit burn edit/clean-music.mp4 edit/cues.json out/final.mp4 --align-audio edit/clean.mp4`.
4. Timing: the transcriber's word times run 0.1-0.4 s early or late, and a caption that shows up before the line is
   said looks wrong. So before burning, each caption's own words are lined up with the audio (its neighbours'
   words help, so it can't grab the next line) and it starts on the exact frame its first word starts, stays up
   and ends ~0.1 s after its last word (never over the next one), so it is off in the pauses. The music is left out of the timing audio so it can't blur
   where words begin. This needs the aligner installed once (`pip install 'drama-studio[align]'`; first use
   downloads a ~1.2 GB speech model). Without it the captions still burn, on the transcriber's times, and
   `timing.note` says so. `report=true` (kit `--report`) lists how far each caption moved; a cue the aligner can't
   match (a hum, a gasp) keeps its old time and is listed under `kept`: look at those frames yourself. The captions
   actually burned are saved as `out/final.cues.json`: pass that file to `final_check`.
5. `frames video=out/final.mp4 times=[...]` at 5+ caption times: the words match what is heard, nothing covers the
   product or a screen being read (move only those cues, `y=`).
6. Several hook versions of one ad? `hook_check videos=[out/hook-a.mp4, out/hook-b.mp4, ...]` (kit:
   `python -m drama_kit hook a.mp4 b.mp4 ...`). Ad platforms can group ads that open on the same picture and serve
   them as one, so each version must open on a visibly different first frame (another angle, who is in frame, the
   setting, the first action). It compares the frames at 0.3, 1.0 and 2.0 s and flags TOO SIMILAR pairs: change
   the opening of one of them and check again.

## 11. Final check list
Run `final_check video=out/final.mp4 cues_path=out/final.cues.json caption_y=0.72 edit=edit/clean.mp4` (kit:
`python -m drama_kit check out/final.mp4 --cues out/final.cues.json --caption-y 0.72 --edit edit/clean.mp4`): size, 9:16,
fps, duration, loudness (-14 LUFS) and true peak, black and frozen frames, flash frames left at cuts, audio dropouts,
captions (none too short or past the end, lane inside the safe zone) and the sync summary, as PASS/WARN/FAIL lines.
Fix every FAIL, look at every WARN. Then by eye:
- [ ] `sync_check` clean on the cut (every clip 0.00).
- [ ] Every cut inspected (`frames cuts=true`): no stray, black or flash frames.
- [ ] Resolution 1080x1920: `ffprobe -v error -show_entries stream=width,height -of csv=p=0 out/final.mp4`.
- [ ] Loudness about -14 LUFS: `ffmpeg -nostdin -i out/final.mp4 -af loudnorm=print_format=summary -f null -`
      (Input Integrated).
- [ ] Captions match the heard words, appear on the frame each line starts, and never cover the product.
- [ ] Hook versions of one ad open on visibly different frames (`hook_check` PASS).
- [ ] The hook's first 3 s are clean (no one fading into furniture); the close says brand + offer + where to buy.
- [ ] Final reviewed with `drama://guide/review` (prompt `review_video`): no BLOCKER or MAJOR left in `qc/REVIEW.md`.

## 12. Iterate
Review the cut with `drama://guide/review` and work its fix list. When anything looks off, fix it and make a v2: `edit/edl-v2.json` -> `edit/clean-v2.mp4` -> `out/final-v2.mp4`.
Keep v1. Tell the member in one or two lines what changed and why ("v2: T4 out 0.3 s earlier, a frame of T5 was
flashing at 21.4 s; held the reaction after 'you kept it?' 0.4 s longer").

## Beyond the tools: write your own ffmpeg
When the tools don't cover something (speed ramps, inserts over dialogue, overlays, crossfades, punch-ins, freeze
frames, a screen recording inside a phone), write the ffmpeg command yourself from the recipes in
`drama://kit/recipes`. Rules:
- Always `-nostdin` (without it a background ffmpeg can stall at 0% CPU).
- Use the hardware H.264 encoder when ffmpeg has one (`ffmpeg -hide_banner -encoders | grep h264_`:
  `h264_videotoolbox` on macOS, `h264_nvenc` / `h264_qsv` / `h264_amf` on PCs), else `libx264 -crf 18`.
- Work on `clean.mp4` or on a single clip, never re-encode dialogue segments separately and join them.
- Keep picture and sound changes in the same filter graph so sync holds; run `frames` on the result and look.
