# Production rules (edit, sync, audio, captions, spend)

## Reference stills
- Faces: a candid phone photo of the person in their own place (real light, real skin, a few concrete details), never
  a gray-studio portrait. Every other still of that person comes from it by image-to-image, same place and light.
- Character sheets keep body panels headless; the only face is the face panel.

## Phone order inserts
- `[phone in-hand]` (her own hand on the phone): Wan 3.0 renders the hand, the phone and the REAL screen together
  from references (`build_phone_wan`): a green-screen start frame of her hand in the scene's room with the real page
  keyed in + the flat page PNG, a prompt that names every element on the screen and says "Do not invent any other
  website", one tap, silent, 720p. A green-screen take with the page composited on as the final pixels reads fake:
  fallback only (`[phone in-hand green]`, `build_phone_hold_prompt` + `phone_composite`).
- At most 5 s on screen. Never let a model invent a screen from scratch. No price unless it is real.
- Never AI-upscale the insert; splice it with a plain lanczos scale. Check the screen text frame by frame; if Wan
  garbles it, re-render with `mode=i2v` (the composite as the first frame).
- `[phone]` (the whole order as a full-screen recording, `phone_insert`) is free, no AI.

## Cut
- The kit's `cut` cuts in one ffmpeg graph with each clip's video and audio trimmed together. Rendering segments
  separately and joining them drifts picture 0.1-0.25 s off the voices after ~20 s.
- Trims snap to the source frame grid; mixed 24/30 fps sources drift lips otherwise.
- Verify with the kit's `sync`: every clip must read 0.00. Static shots can read +-1 frame as match noise; eyeball them.
- Never splice processed audio over part of a line (filters clip words).
- Cut whole takes at natural pace; cut 0.2-0.4 s after the last word unless holding a reaction on purpose;
  0.3-0.6 s holds between scenes. A silent reaction insert between a line and its answer usually kills the beat.

## Audio
- Final loudness -14 LUFS (the cut does it).
- Music: optional low bed ~12-20 dB under the voice, ducked under lines (sidechain), or music only in montage
  stretches. Mix it on clean.mp4 before captions.

## Captions
- Word times from faster-whisper (whisper.cpp drifts up to ~1 s). On cuts with silent inserts, time each segment
  separately: whole-file times drift seconds after an insert.
- Script text aligned to word times, 2-4 words per cue, none under 0.7 s.
- TikTok default look: white, thin dark outline, soft shadow, no box, one bottom lane. Move a caption only off the
  product or a screen being read, never for hands or props (lane jumps look random).
- Draw captions at 1080 wide. Burned at 480p the stroke floor makes text fat and blurry.

## Resolution / encoding
- No AI upscale by default: it looks unnatural. The final is the 480p cut lanczos-scaled to 1080 by 1920 while the
  captions burn. Offer a cloud upscale only if the member asks, and put it in the Stop 1 budget (`estimate upscale=true`).
  Never AI-upscale phone/screen inserts (it garbles UI text); a chunk seam inside a shot jumps sharpness.
- Hardware encoder when available (VideoToolbox on macOS), libx264 otherwise. The kit picks it.
- Every background ffmpeg needs `-nostdin` or it can stall at 0% CPU (the kit adds it).
- Kie renders: `render_clip` submits and returns a `task_id`; poll `task_status` (never re-bills).

## Spend
- One budget per ad, approved at Stop 1, with re-roll room (default +25%).
- Kie bills reference-video seconds + output seconds at the lower with-video rate when a reference clip is attached;
  the server attaches a 2 s neutral pad clip for that on models where it is cheaper (`pad_ref_video=false` to disable).
- Failed Kie tasks are not billed; mark them failed (the renderer does) so the ledger matches.
- Say the cost and what's left after each paid step. Over budget = stop and ask.
- Prices live in the server's price table (`estimate` shows the source): verify at https://kie.ai/pricing.
