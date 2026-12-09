# Video prompting rules (any video model; examples use Seedance / Wan via Kie)

`build_video_prompt`, `build_character_prompt` and `build_room_prompt` apply these rules; read them anyway, then
edit the generated text before any paid call.

## The prompt template: seven labeled blocks, always in this order
A video model reads a long flat paragraph as one blurred wish. Labeled blocks keep each instruction in its lane.

1. **REFERENCES**: one line per attached file, each with exactly one job. Kie Seedance names refs by type and
   attach order: `@Image1..N` (image_urls order), `@Audio1..N` (audio_urls), `@Video1..N` (video_urls). An
   unscoped ref leaks: a room photo with a person in it adds a stranger, a face ref copies its sweater.
2. **STYLE**: the look and the editing grammar (see below).
3. **SCENE**: who is in the room (look + wardrobe in words, where each one sits or stands, what each one wants),
   where, when, the mood.
4. **SHOTS**: timed shots that cover the whole take, one physical action before each line.
5. **RULES**: who speaks what, and what must never appear.
6. **CONTINUITY**: objects, clothes, props and positions that must not drift.
7. **PACE**: brisk or heavy.

Fictional example (the example script, BEAT 4, 15 s, refs attached in this order):

```
REFERENCES:
- Use @Image1 only for the room (dining room): layout, furniture and light; ignore any people in it.
- Use @Image2 only for MAYA's face and hair; ignore its background and clothes.
- Use @Image3 only for RENEE's face and hair; ignore its background and clothes.
- Use @Image4 only for DAD's face and hair; ignore its background and clothes.
- Use @Audio1 only for MAYA's voice.
- Use @Audio2 only for RENEE's voice.

STYLE:
Vertical 9:16, realistic phone-shot drama: natural light, flat contrast, a little grain, slight handheld movement,
everything in focus. Built from separate shots joined by clean hard cuts: establish on a two-shot or medium wide,
then tight singles, then reverses. People talk to each other, not to the lens.

SCENE:
MAYA: early 30s, shoulder-length dark hair; wearing a gray knit sweater; standing at the end of the table.
RENEE: late 30s, sharp bob; wearing a black blouse; seated left of Dad.
DAD: 60, gray beard, reading glasses; wearing a blue button-down shirt; seated at the head of the table.
Where: dining room. Time: night, fully dark outside, windows black, warm lamps on inside.
Mood: quiet and held back, the room very still.

SHOTS:
SHOT 1 (0-6s), medium wide, all three in frame: Open on a silent beat on RENEE's face. Renee stands and raises
her glass. RENEE says: "To Dad. And to the one who showed up." ...
SHOT 4 (13-15s), tight single on RENEE: Open on a silent beat on RENEE's face. Renee opens the box and puts her
glass down. RENEE says: "I'm sorry, Maya."

RULES:
Each line is spoken once, in the written order, only by the named speaker. Listeners keep their mouths closed ...

CONTINUITY:
Objects keep their exact shape all take. Clothes, props, phones and furniture never change, merge, appear or move
by themselves ...

PACE:
Heavy: open every shot with a silent beat on a face, about one second of silence before each line ...
```

`render_clip` adds one more line itself when it attaches the 2 s pad clip (the cheap-rate placeholder):
`Ignore the reference video @VideoN entirely (it is only a technical placeholder).` N is the pad's position among
reference videos: `@Video1` normally, `@Video2` if you attached one video of your own. Every video you attach
yourself needs its own scoped line ("Use @Video1 only for the camera move"). The dry run prints the final prompt and
warns about any attached ref the prompt never names.

## STYLE: what to write, what never to write
- Write: realistic phone-shot drama, natural light, flat contrast, a little grain, slight handheld movement,
  everything in focus; separate shots joined by clean hard cuts; people talk to each other, not to the lens (the
  close and selfie takes are the exception).
- Never write: "cinematic", "bokeh", "shallow depth of field", "moody grade", "color grade", "film look",
  "flawless skin". They push the model toward a glossy ad look that viewers scroll past as fake.

## SHOTS
- Budget ~2.8 s per spoken line (long lines: words / 2.4 + 0.5 s). 4-15 s per take holds identity best; 30 s is
  the ceiling. A beat that needs more becomes two takes, cut on a reaction.
- 1-2 lines per shot, max ~4 shots per 15 s. 7-8 shots in 15 s feels rushed.
- Open on a two-shot or medium wide, then singles over the listener's shoulder, then reverses.
- The LAST line of a take gets its own tight single on the speaker: models often give the final line to the wrong
  mouth when two faces are in frame.
- Put one motivating physical action before a line when the beat gives one ("Dad lifts the bracelet to the light").
- Write emotion as body language, never as a named feeling: not "she is heartbroken" but "her chin drops, she
  sets the fork down without a sound".
- Never put a spoken line on a far wide: mouths are too small to sync and the voice drifts to the wrong person.

## RULES block (dialogue takes)
Each line once, in the written order, only by the named speaker; listeners keep their mouths closed; no extra or
improvised lines, no laughter unless written; accurate lip sync; no subtitles, captions, on-screen text or music;
faces and identities stay the same the whole take. Pass `pronunciation={"Hollis": "HOLL-iss"}` for names the model
gets wrong.

## CONTINUITY block
Objects keep their exact shape; clothes, props, phones and furniture never change, merge, appear or move by
themselves; props are held or resting on a surface, never floating; hands calm, one small gesture per shot, no
pointing or counting on fingers; seats and positions stay the same; no costume changes inside a take.

## PACE
- `pace=auto` (default): heavy for the payoff, confession or emotional beat (tag the beat `[pilot]` or `[heavy]`, or
  pass `payoff=true` for the last non-close beat); brisk for everything else. Tag `[brisk]` to force brisk.
- Brisk: real back-and-forth, no dead air, the last line ends near the end of the take.
- Heavy: open every shot with a silent beat on a face, about one second of silence before each line, nobody answers
  right away. Dialogue takes rush by default, so heavy beats need this written in.

## Take types
- **Dialogue** (Seedance 2.5 today): several people talking to each other. Full template.
- **Close** (`is_close=true`, a "to camera" or "selfie" beat): one speaker to the lens, their voice ref attached.
  Selfie: the camera IS the phone (arm's-length framing, no phone visible), or the model renders a phone in her hand.
  Never crop to hide it; re-prompt. Clone the close voice from a calm line, not a crying one.
- **Insert** (Wan 3.0 today, no dialogue): short prompt, hands and object only, real product photos attached as
  refs, ~3 s (product details start to clump after that).
- **VO take** (Wan 3.0 at 720p, a `[vo NAME]` beat, `build_vo_prompt`): one take renders 2-5 b-roll shots AND speaks
  the narration in NAME's own voice from their voice clip (Audio1). Nobody on screen talks: faces in profile, turned
  away, or listening with lips closed. See "Voiceover (VO) takes" below.
- Text cards are added in the edit, never asked of the video model.

## Voiceover (VO) takes
Dialogue holds the fights. Narration is for backstory and time skips ("That was last year."). Its length is not a
rule (story ads held viewers through 33-59 s of VO); one VO take holds faces best up to ~15 s, so split long
narration into two VO beats.

How the takes that shipped were made: ONE Wan 3.0 720p take, ~15 s (up to ~27 s worked, faces hold best under 15),
max ~4-5 shots, the narrator's clean voice clip attached as Audio1. The take renders the shots and speaks the lines in
that voice, so the narration matches the person on screen with no extra account.

1. Write the beat: 2-5 action lines (one per shot, things you can see) and the narration as `[vo NAME] line`.
2. Make NAME's voice clip first: `voice_clip` from a dialogue take of NAME (6-9 s, calm lines, never crying).
3. `build_vo_prompt beat_text=<the beat> characters=[{name, age, look, wardrobe, sheet_ref, voice_ref}]
   room=... room_ref=... product_refs=[...]` (`flashback=true` for a memory). It sizes the take from the words
   (~2.3-2.6 words/s plus breathing room) and warns when the words don't fit.
4. `render_clip` with its `render_clip` args (images in REFERENCES order, the voice clip as audio_urls).

The prompt format (the builder writes it):
```
A 12-second vertical 9:16 photorealistic video, iPhone drama footage, winter night, a real moment, not an advertisement.

REFERENCES: Image1 = the front porch at night (keep it exactly). Image2 = DANA (34, wavy brown hair, rust-red
sweater); keep her face, hair and clothes identical. Image3 = the product (exact detail). Audio1 = Dana's voice for
the narration.

SHOTS:
Shot 1 (0-4s): inside a parked car at night, seen from the passenger seat: Dana sits behind the wheel in profile.
Shot 2 (4-7s): close on her hand turning the small box over, then letting it rest.
Shot 3 (7-12s): from the walkway, Dana walks up the porch steps, seen from behind.

NARRATION, DANA (voiceover narration, calm, quiet, not on screen); nobody on screen speaks and no visible mouth moves
(faces in profile, turned away, or listening with lips closed):
"Last year I sat out here for an hour. This year I brought something."

AUDIO: quiet night air, her narration only, no music. Do not add any captions, subtitles or floating on-screen text.
HARD CUTS only between the numbered shots, each shot one steady handheld framing.
```
- A silent companion (same shots, `audio=false`) covers shots that must play without words; in the edit you can lay
  the VO take's narration over other footage (EDL per-clip `audio`, drama://guide/editing).
- Optional, the member's own ElevenLabs account: `build_vo_prompt provider=elevenlabs` renders the same b-roll with
  room tone only, and `voiceover provider=elevenlabs` reads the narration in the cloned voice (cleaner audio, works
  over any footage). Same tool with `take=` converts a to-camera close that came out in a different voice into the
  cloned voice (speech to speech: same timing, lip sync holds).

## Known failure modes (check in review)
- Wides with 4+ people can duplicate a cast member. Keep wides to 3 people or crop tighter.
- Wides reseat people between takes. When a scene is assembled from several takes, open it on a medium and drop any
  wide whose seating contradicts the other takes.
- Last line misattributed to the other person in frame: give it its own single (the builder does this).
- Phones and screens: never let the video model INVENT a screen (made-up screens are nonsense). In dialogue takes
  keep the phone low or off the screen, then cut to a real screen: `[phone]` = `phone_insert` (the whole order as a
  screen recording, free); `[phone in-hand]` or any phone screen (a post with comments popping in, texts) =
  `build_phone_wan`: Wan reference-to-video renders her hand + phone + the screen together from SHARP FLAT screen
  references (a frame of the neighbouring take as the scene ref + one flat screenshot per screen state, in order).
  No green screen and no keying by default: Wan does screens and on-screen text well when the refs are good.
- Wan phone prompt: name every ref, a PHONE_SCREEN paragraph listing every word on each screen in order (the post,
  each new comment; or brand, photo, product name, the picked option, the typed name, the button), "No prices
  anywhere" (or the one real price), "Do not invent any other website, app, text or layout", one continuous shot,
  silent, 720p, <= 5 s. Text garbled twice -> fallback: a green-screen still + `mode=i2v`. Never AI-upscale it.
- Doors and gates: AI video breaks door swings (the panel bends, slides or opens through people). Start the shot with
  the door already open (or the person already in the doorway) and cut on the action; if it must move, one swing on
  its hinges as one rigid panel. Step through every door frame by frame in review.
- Expressions follow the face ref: a face ref made in the story's low moment makes the happy payoff look teary. Make
  a face ref per story state (build_character_prompt states=[...]) and give each character `emotion` for the beat.
- Never end a take on the last word: leave about a second of reaction after it, so the edit has room. A line clipped
  at a cut is fixed by moving the out to the word's end from the take's own audio, never by a frozen frame over
  silence.
- No costume changes inside a take; a change of clothes means a new take with a new outfit ref.
- Voices: the same voice ref in the same audio slot for each character in every take; cut 6-9 s of clean speech
  (no music, no overlap) for each voice sample.
- A word that comes out slurred twice: rewrite the line around it, don't re-roll a third time.
- People fading in or out of furniture in the first seconds.
- Stray 1-3 frames from another shot at take boundaries; trims can land on them. Step through every cut.
- Small product text is unreadable in AI video: show a close insert built from real product photos.
- Glances into the lens are normal and not a defect. Don't flag or re-roll for them.

## Refs
- Render refs at 2K when the image model allows it. Test takes at 480p: sharp 2K refs still lift the detail.
- Character: face lock first, as a candid 9:16 phone photo a friend could have taken: who they are and what they feel,
  what they're doing, head and shoulders sharp, their own lived-in place with 3-5 specific details, the real light
  there, real unretouched skin. No gray studio backdrops: they read as AI. Then a side profile and a headless outfit
  plate (neck down), or a full body, by image-to-image of the SAME person in the same place and light, so wardrobe
  locks without a second face.
- Rooms: one empty master still per room (3/4 view, two walls, no sunbeams, no people), then every other angle by
  image-to-image from the master.
- Remove readable text and numbers from props, posters, mugs and screens in every ref.
- Any face in any ref can bleed into the video: give every visible person their own face ref, or keep other faces
  out of the refs entirely.
- Always attach real product photos for inserts. Beauty over literal product detail.

## Model choice
Models are your choice; these are just what works well today (`list_models`). Any model id your provider supports
works: pass its price (`credits_per_second`) and, for request fields a new model needs, `extra_input`.
