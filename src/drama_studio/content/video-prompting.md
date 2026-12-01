# Video prompting rules (any video model; examples use Seedance / Wan via Kie)

`build_video_prompt`, `build_character_prompt` and `build_room_prompt` apply these rules; read them anyway.

## Takes
- One scene = one take. 4-15 s holds identity best; 30 s is the ceiling.
- Dialogue takes rush by default. Budget ~2.8 s per spoken line and write the pauses into every shot of an emotional
  scene ("a silent beat on her face before she answers"), plus a slow pace line.
- Multi-shot takes: max ~4 shots per 15 s; 7-8 shots in 15 s feels rushed.
- Each character: name, look (from the ref sheet), wardrobe, position in the room, and an intention for the take.
- Bind each character's voice ref (cut from the pilot) in the same audio slot in every take.
- Night scenes: write "fully dark outside, windows black" in every night prompt or the model renders daylight.
- Keep seating/positions consistent across takes of one scene; say who sits where in every prompt.

## Model choice
Models are your choice; these are just what works well today (`list_models`). Any model id your provider supports
works: pass its price (`credits_per_second`) and, for request fields a new model needs, `extra_input`.
- Seedance (2.5): several people talking to each other.
- Wan (3.0): objects, product and hand inserts (cut product close-ups at ~3 s before details start to clump),
  and the to-camera close with the speaker's voice ref.
- A selfie-style close renders a phone in her hand unless the prompt says the camera IS the phone.
  Never crop to hide it; re-prompt.
- Clone the close voice from a calm line, not a crying one.

## Known failure modes (check in review)
- People fading in or out of furniture in the first seconds.
- Stray 1-3 frames from another shot at take boundaries; trims can land on them. Step through every cut.
- AI phone screens show nonsense: never let one be read. When a character orders, cut to a real screen insert
  (a mockup page screenshot composited over a hand still) so the viewer SEES the order.
- Small text/details on the product are unreadable in AI video: show a close insert built from real product photos.
- Eyelines near the lens are normal off-center eyelines. Don't flag or re-roll for them.

## Refs
- Face lock first (gray background, flat light, real skin), then full body, then a 3-panel sheet with headless body
  panels (the face stays sharp). Fresh faces per ad beat reusing old images.
- Rooms: one empty master still per room, 3/4 view with two walls, no sunbeams, no stray people; derive other angles.
- Always attach real product photos. Beauty over literal product detail.
