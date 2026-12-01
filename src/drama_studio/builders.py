"""Prompt builders for reference stills and video takes. Free, no network. They apply the public
video-prompting rules (resource drama://rules/video-prompting); the member edits the text before any paid call."""
import math, re
from .engine import prices
from .engine.script_check import is_event
from .engine.scriptfmt import parse_script

NEG_STILL = "no text, no watermark, no logo, no extra people, no beauty filter, no plastic skin"
WORKS_WITH = ("Each prompt works in any image generator: make_image provider=kie ('model' below is a suggestion; any "
              "model id works), "
              "provider=gemini, provider=openai, or provider=manual to paste it into ChatGPT, Midjourney or any image "
              "app. Steps that list image_urls need those reference images attached.")


def _clean(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


# ---------------------------------------------------------------- characters

def character_prompts(name, description, wardrobe="", age="", kind="all", extra=""):
    name, desc, ward = _clean(name), _clean(description), _clean(wardrobe)
    if not name or not desc:
        raise ValueError("name and description are required")
    who = f"{desc}" + (f", {age}" if age else "")
    out = {}
    if kind in ("face_lock", "all"):
        out["face_lock"] = {
            "step": 1, "model": "nano-banana", "aspect_ratio": "3:4", "image_urls": "none (text to image)",
            "prompt": (f"Head-and-shoulders portrait photo of {who}. Plain neutral gray studio background, flat soft even "
                       f"light, no dramatic shadows. Real skin texture with pores and small imperfections, natural hair, "
                       f"relaxed neutral expression, looking at the camera. Shot on a 50mm lens, sharp focus on the eyes. "
                       f"{('Wearing ' + ward + '. ') if ward else ''}{_clean(extra) + '. ' if extra else ''}{NEG_STILL}."),
            "why": "the face lock is the identity anchor every later image and take references"}
    if kind in ("full_body", "all"):
        out["full_body"] = {
            "step": 2, "model": "nano-banana-edit", "aspect_ratio": "9:16", "image_urls": ["<face lock URL>"],
            "prompt": (f"Full-body photo of the same person as the reference image ({name}), identical face, hair and skin. "
                       f"Standing relaxed, whole body head to shoes in frame, plain neutral gray background, flat even light. "
                       f"{('Wearing ' + ward + '. ') if ward else ''}Real fabric texture, natural proportions. {NEG_STILL}."),
            "why": "locks body shape and wardrobe for the takes"}
    if kind in ("sheet", "all"):
        out["sheet"] = {
            "step": 3, "model": "nano-banana-edit", "aspect_ratio": "16:9", "image_urls": ["<face lock URL>", "<full body URL>"],
            "prompt": (f"Character reference sheet of the same person ({name}) as the reference images, three panels side by "
                       f"side on a plain gray background: (1) a sharp close-up of the face, front view; (2) the body from the "
                       f"neck down, front view, headless crop; (3) the body from the neck down, side view, headless crop. "
                       f"{('Wearing ' + ward + '. ') if ward else ''}Identical wardrobe in every panel, flat even light. {NEG_STILL}."),
            "why": "headless body panels keep the face panel sharp; attach the sheet to every take with this character"}
    if not out:
        raise ValueError("kind must be face_lock | full_body | sheet | all")
    return {"character": name, "prompts": out,
            "rules": ["Face lock first, then full body, then the sheet; each step references the previous image URL.",
                      "Fresh faces per ad beat reusing old images.",
                      "In every take prompt give this character a name, look, wardrobe, position in the room and an intention.",
                      "make_image renders a still (dry_run first) with provider kie, gemini or openai; provider=manual "
                      "gives you the prompt + steps for ChatGPT, Midjourney or any image app."],
            "works_with": WORKS_WITH}


# ---------------------------------------------------------------- rooms

def room_prompts(room, time_of_day="day", details="", angles=("reverse",)):
    room, details = _clean(room), _clean(details)
    if not room:
        raise ValueError("room is required")
    night = str(time_of_day).lower() in ("night", "evening", "late night", "after dark")
    light = ("Night: fully dark outside, windows black, warm practical lamps on inside."
             if night else "Soft natural daylight, no sunbeams, no light rays, no lens flare.")
    master = (f"Photo of an empty {room}, nobody in it. Wide 3/4 view showing two walls and the floor, eye-level camera, "
              f"a lived-in real home with ordinary furniture. {details + '. ' if details else ''}{light} "
              f"Realistic, slightly imperfect, phone-camera look. No people, no text, no watermark.")
    out = {"master": {"model": "nano-banana", "aspect_ratio": "9:16", "image_urls": "none (text to image)", "prompt": master}}
    for a in angles or ():
        a = _clean(a)
        if a:
            out[a] = {"model": "nano-banana-edit", "aspect_ratio": "9:16", "image_urls": ["<master URL>"],
                      "prompt": (f"The same {room} as the reference image, identical furniture, colors, props and light, "
                                 f"seen from a {a} angle. {light} Still empty, no people, no text.")}
    return {"room": room, "night": night, "prompts": out,
            "rules": ["One empty master still per room; derive every other angle from it.",
                      "No sunbeams and no stray people in room stills.",
                      "Night rooms: say 'fully dark outside, windows black' in every image AND every take prompt.",
                      "make_image renders a still (dry_run first) with provider kie, gemini, openai or manual."],
            "works_with": WORKS_WITH}


# ---------------------------------------------------------------- video takes

def _model_for(items, is_close):
    say = [it for it in items if it["kind"] == "say"]
    speakers = {it["speaker"] for it in say}
    if not say and not any(it["kind"] == "vo" for it in items):
        return "wan-3.0", "no dialogue: object/product/hand insert"
    if is_close and len(speakers) <= 1:
        return "wan-3.0", "one speaker to camera (the close): bind the speaker's voice ref"
    return "seedance-2.5", "people talking to each other"


def video_prompt(beat_text, characters=None, room="", time_of_day="", is_close=False, model=None, duration=None,
                 shots=None, selfie=False, extra=""):
    text = beat_text if re.search(r"^\s*(#+\s*)?BEAT\b", beat_text or "", re.I | re.M) else "BEAT 1: \n" + (beat_text or "")
    _, beats = parse_script(text)
    if not beats or not beats[0]["items"]:
        raise ValueError("beat_text has no lines: paste one BEAT block from the script")
    b = beats[0]
    items = b["items"]
    say = [it for it in items if it["kind"] == "say"]
    vo = [it for it in items if it["kind"] == "vo"]
    acts = [it for it in items if it["kind"] == "act"]
    tag_model = next((t.split(":", 1)[1].strip() if t.lower().startswith("model:") else t for t in b["tags"]
                      if t.lower().startswith("model:") or prices.model_key(t)), None)
    mkey, why = ((prices.model_key(model) or model.strip(), "chosen by you") if model else
                 ((prices.model_key(tag_model) or tag_model, "from the beat tag") if tag_model
                  else _model_for(items, is_close)))
    if not model and not tag_model:
        why += " (recommended today; pass model= with any id your provider supports)"
    secs = sum(max(2.8, len(it["text"].split()) / 2.4 + 0.5) for it in say) + sum(len(it["text"].split()) for it in vo) / 2.4 \
        + sum(1.0 for it in acts if is_event(it["text"]))
    lim = prices.KIE_VIDEO.get(mkey, {"min_s": 2, "max_s": 30})
    dur = int(duration) if duration else min(lim["max_s"], max(lim["min_s"], math.ceil(max(4, secs))))
    warns = []
    if secs > 15:
        warns.append(f"this beat needs ~{secs:.0f}s: 4-15 s holds identity best; split it into two takes")
    n_shots = int(shots) if shots else None
    if n_shots and n_shots > math.ceil(dur / 15 * 4):
        warns.append(f"{n_shots} shots in {dur}s is rushed: max ~4 shots per 15 s")
    place = _clean(room or b["title"])
    night = bool(re.search(r"\bnight\b|\bevening\b", f"{place} {time_of_day}", re.I))
    chars = characters or []
    named = {it["speaker"] for it in say}
    known = {_clean(c.get("name")).upper() for c in chars}
    missing = sorted(n for n in named if n not in known)
    if missing:
        warns.append("no character notes for: " + ", ".join(missing) + " (add look, wardrobe, position, intention)")
    lines = [f"Vertical 9:16 realistic drama scene, handheld phone-camera look, natural light and real skin. {place}."]
    if night:
        lines.append("Night: fully dark outside, windows black.")
    for i, c in enumerate(chars, 1):
        parts = [f"{_clean(c.get('name'))}: {_clean(c.get('look'))}" + (f", wearing {_clean(c.get('wardrobe'))}" if c.get("wardrobe") else "")]
        if c.get("position"):
            parts.append(f"position: {_clean(c['position'])}")
        if c.get("intention"):
            parts.append(f"wants: {_clean(c['intention'])}")
        if c.get("voice_ref"):
            parts.append(f"voice: reference audio {i} (same slot in every take)")
        lines.append("; ".join(parts) + ".")
    if selfie:
        lines.append("The camera IS the phone: selfie framing at arm's length, no phone visible in her hand.")
    lines.append("Action and dialogue, in order:")
    for it in items:
        if it["kind"] == "say":
            lines.append(f'{it["speaker"].title()} says: "{it["text"]}"')
        elif it["kind"] == "vo":
            lines.append(f'Voiceover: "{it["text"]}"')
        elif it["kind"] == "card":
            warns.append(f'text card "{it["text"]}": add it in the edit, never ask the video model for text')
        else:
            lines.append(it["text"])
    if len(say) >= 2:
        lines.append("Slow, natural pace. A silent beat on each listener's face before they answer; nobody rushes their line.")
    if extra:
        lines.append(_clean(extra))
    lines.append("Keep everyone's seat and position the same for the whole take. No on-screen text, no subtitles, no music.")
    refs = ["character sheet URL for each person on screen (images)", "room master or angle URL (images)"]
    if any(c.get("voice_ref") for c in chars):
        refs.append("each character's voice clip URL in the same audio slot as every other take (audio_urls)")
    if not prices.model_key(mkey):
        warns.append(f"'{mkey}' is not in the price table: pass credits_per_second to render_clip (dry_run works "
                     "without it); check the model's duration limits on your provider")
    if mkey.startswith("wan") and not say:
        refs.append("real product photo URLs (images): AI can't render small product text")
        warns.append("product close-ups: cut at ~3 s before details start to clump")
    return {"beat": b["name"], "model": mkey, "why_model": why, "duration": dur, "est_spoken_s": round(secs, 1),
            "prompt": "\n".join(lines), "attach": refs, "warnings": warns,
            "next": "edit the prompt if needed, then render_clip with dry_run=true to see the cost"}
