# Review guide (for the AI reviewing the cut)

You review the video the way a senior human editor would before it runs as a paid ad, then you fix it. Same as the
edit: you look and decide; the tools do the precise parts (frame sheets, frame grabs, word times, the sync check).
Never sign off on anything you haven't opened and looked at. No API key is needed: every tool here is free.

Use this guide for the pilot (before Stop 2), for every raw take you plan to use, and for the cut (`edit/clean.mp4`)
and the final (`out/final.mp4`). Tool names are the local MCP tools; on a hosted server run the same steps with the
kit (`python -m drama_kit pack|frames|words|sync`).

What you can and can't check: you can't hear the audio directly. You check the words through the transcript (`words`),
timing and lip sync through `sync_check` and the frames, and loudness through ffmpeg. Voice quality, tone, emotion and
music are judged by the member when they watch: list what they should listen for.

## 1. Build the review pack and OPEN it
`review_pack video=<video> script_path=ads/<slug>/SCRIPT.md facts_path=FACTS.md words_path=<words.json if you have it>`
- It writes one contact sheet per 5 s window (`w01.jpg`, `w02.jpg`... 20 frames each at 4 fps, reading order),
  `shots.jpg` (one frame per shot, for continuity), `manifest.json` (each window's time range, cuts inside it, words
  spoken) and `REVIEWER.md` (checklist + output format).
- Open every sheet. Frame k of a window is at window start + (k + 0.5) / 4 s. Compare each frame with the one before.
- Open `shots.jpg` on its own: same person, same face, same wardrobe, same room, same light from shot to shot.

## 2. Frames at every cut
`frames video=<cut> cuts=true` -> per cut the last frame before, the first frame after and a strip around it. Open
every one. Looking for: a frame from another shot, a flash, a black or frozen frame, a jump inside a shot, a
half-blink or a mid-gesture freeze at the in or out. Unsure? `frames video=<cut> times=[t-0.08, t-0.04, t, t+0.04]`.
Physical actions get their own pass, frame by frame through the action (`frames video=<take> times=[...]` every
~0.1 s): doors and gates (the panel bends, slides, opens through a person, or the knob floats), hands on objects
(extra fingers, a bottle that melts), anything poured, thrown or caught. A broken action is a BLOCKER: trim to after
it (start with the door already open) or re-roll with the action off-screen.
Expressions vs the beat: a happy / payoff beat where someone looks teary or worn out is a MAJOR (the face ref of
the wrong story state was bound: re-roll with the end-state ref and `emotion`).

## 3. Words: transcript vs script, line by line
`words video=<cut>` (faster-whisper word times). Then walk the script line by line against the transcript:
- Missing line or word, garbled word, extra words the model invented, a line said twice, a line in the wrong order.
- Wrong speaker: the mouth moving in the frame at that time belongs to the person whose line it is.
- Rushed lines (several lines crammed with no breath) and dead air (gaps over ~0.6 s that aren't a held reaction).
- Product name, offer and where to buy said exactly as in FACTS.
- Without faster-whisper you only get speech spans: say so in the report and ask the member to check the words.

## 4. Sync, size, loudness
- `sync_check video=edit/clean.mp4`: every clip must read 0.00 (static shots may read +-1 frame: look at those).
- Size, fps, duration:
  `ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate -show_entries format=duration -of json <video>`
  Final = 1080x1920, the takes' fps, the runtime you expect.
- Lines ending on a cut: the last word of a clip needs ~0.2 s after it; `final_check edit=...` WARNs "ends on the cut".
  Never fix one with a frozen frame over silence.
- Loudness about -14 LUFS, true peak under -1 dB:
  `ffmpeg -nostdin -hide_banner -i <video> -af loudnorm=print_format=summary -f null -` (Input Integrated, Input True Peak).
- `final_check video=<cut> edit=edit/clean.mp4 script_path=ads/<slug>/SCRIPT.md` (add `cues_path=` once captions
  exist; kit: `python -m drama_kit check <cut> --edit clean.mp4 --script SCRIPT.md --cues cues.json`). It does the
  number checks for you and gives a time for each problem:
  - a word cut off at a clip's in or out (needs each take's `words.json` from the `words` tool),
  - dead air: a line ends, hard cut, then 1.4 s or more of near-silence with nothing under it (mark a planned silent
    beat with `"hold": true` on that clip in the EDL),
  - script lines missing from the captions, lines or words not heard, and a runtime far off what the lines need.
  Go to each time it gives and look/listen yourself: a flag is a place to check, not a verdict.

## 4b. Before a re-render: preflight
A re-render costs money; a wrong ref costs it twice. `render_clip ... dry_run=true` shows `preflight` lines for the
take (and `preflight slug=<slug>` checks every take at once). Fix what it warns about before `dry_run=false`: refs
attached in a different order than the prompt numbers them, a speaker whose voice isn't bound (or sits in another
@Audio slot or file than in the other takes), someone on screen with no face ref, a product shot without the real
product photo, a night scene that doesn't say the windows are dark, a take longer than the model allows.

## 5. AI-video failure checklist
Go through it on the sheets, `shots.jpg` and the cut frames. Each hit gets a timestamp.
- Faces drifting: the same character looks like a different person between takes or within one.
- People appearing, vanishing or fading into furniture (check the hook's first 3 s twice).
- Stray frames at take boundaries: a flash, a morph, a frame of another shot at the start or end of a clip.
- Unreadable AI text: signs, labels, phone or laptop screens with nonsense (cover with a real screen insert or cut away).
- Product detail wrong: shape, color, label, size or parts that don't match FACTS and the real product photos.
- Hands: extra or missing fingers, fused hands, hands melting into objects, objects passing through hands.
- Eyelines: two people talking who don't look at each other, a look to the wrong side after a cut. Eyelines near the
  lens are normal: don't flag them.
- Lighting jumps: the light, time of day or color changes between shots of one scene; daylight in a night window.
- Wardrobe, hair, props changing inside a scene; a finished action undone.
- Captions covering the product, a face or a screen being read; captions that don't match the words; a caption that
  shows up before its words are spoken (final_check caption_sync) or stays up through a pause.
- Sound: a word clipped at a cut, a short stray syllable/blip at a cut, hiss or static on one clip only, lines at
  different loudness, two characters sharing one voice, the brand name said wrong (final_check flags most of these;
  listen at the times it gives). Never fix hiss by denoising: swap or re-level the take.
- Crying: at most one person tears up per ad, at the payoff; no bloodshot eyes.
- Dead air, late cuts, rushed lines, anything slow after the payoff; the close not in the speaker's own voice.
- Story on mute: would a stranger follow it from the pictures and captions alone?

## 6. Write the fix list
`ads/<slug>/qc/REVIEW.md` (or `REVIEW-v2.md` on the next pass), worst first, one line per problem:

```
mm:ss.s | BLOCKER | what exactly is wrong | smallest fix
00:03.2 | BLOCKER | the mom fades into the sofa in frames 9-12 of w01 | trim T1 in to 3.6 s
00:11.8 | MAJOR   | "kept it" missing from Dana's line (transcript vs script) | swap to T3b, same in/out
00:19.4 | MINOR   | caption sits on the bottle label | move cue 14 up (y=0.62)
```

- BLOCKER: a viewer would notice on first watch (hand horror, wrong person talking, an object teleporting, a missing
  line, sync off, a face that changes). Must be fixed.
- MAJOR: hurts the ad (dead air, a rushed line, a lighting jump, wrong product detail, a caption on the product). Fix.
- MINOR: polish. Fix if it's cheap.
- The smallest fix wins, in this order: re-cut (move an in/out a few frames), trim, cut around it, insert (a product or
  reaction insert over the problem), and only then re-render ONE take: `render_clip ... reroll=true dry_run=true`
  first, check the cost fits what's left of the budget (`budget action=status`), then `dry_run=false`. Over budget:
  stop and ask the member.
- End with: an overall score /10, the 3 changes that matter most, and what the member should listen for when they
  watch (voices, tone, music level, any line you couldn't verify).

## 7. Parallel reviewers (if your client has subagents)
Run 2-3 reviewers at once, each on separate material, each given `REVIEWER.md` and the script:
- Reviewer A: the window sheets `w01`...`w08` (frame-by-frame defects).
- Reviewer B: the rest of the window sheets, plus the cut frames from step 2.
- Reviewer C: `shots.jpg` (continuity) + the transcript vs the script + the captions.
Merge their lists into one `qc/REVIEW.md`: dedupe by timestamp, keep the higher severity, then check each BLOCKER
yourself on the frames before acting on it. No subagents: do the same passes yourself, one after another.

## 8. Fix, v2, review again
Fix every BLOCKER and MAJOR (editing steps in `drama://guide/editing`): new `edit/edl-v2.json` -> `cut` ->
`sync_check` -> `frames cuts=true` -> review again with this guide until no BLOCKER or MAJOR is left. Keep v1.
Tell the member in one or two lines what changed in v2 and why.

## Pilot review (Stop 2)
Same steps on the pilot clip: review pack, transcript vs the beat's lines, faces and hands, product detail, the
failure checklist. Send the member the clip, the fix list and what to listen for (the voices: these become the voice
references for every later take), then ask the Stop 2 question.
