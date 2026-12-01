"""Prompt builders for reference stills and video takes. Free, no network. They apply the public
video-prompting rules (resource drama://rules/video-prompting); the member edits the text before any paid call."""
import math, re
from .engine import prices
from .engine.script_check import is_event
from .engine.scriptfmt import parse_script

NEG_STILL = "no text, no watermark, no logo, no extra people, no beauty filter, no plastic skin"
WORKS_WITH = ("Each prompt works in any image generator: make_image provider=kie ('model' below is a suggestion; any "
              "model id works), "
              "provider=openai, or provider=manual to paste it into ChatGPT, Midjourney or any image "
              "app. Steps that list image_urls need those reference images attached.")


def _clean(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


# ---------------------------------------------------------------- characters

REF_RES = ("Render refs at 2K when the image model offers it: you can test takes at 480p, and sharp 2K refs still "
           "lift the detail the video model keeps.")
FACE_BLEED = ("Any face in any attached ref can bleed into the video: give every visible person their own face ref, and "
              "keep strangers' faces out of room, outfit and product refs.")
NO_TEXT_PROPS = "Props carry no readable text, numbers, labels or logos (AI text turns to gibberish on screen)."


def character_prompts(name, description, wardrobe="", age="", kind="all", extra=""):
    name, desc, ward = _clean(name), _clean(description), _clean(wardrobe)
    if not name or not desc:
        raise ValueError("name and description are required")
    who = f"{desc}" + (f", {age}" if age else "")
    wear = ("Wearing " + ward + ". ") if ward else ""
    out = {}
    if kind in ("face_lock", "all"):
        out["face_lock"] = {
            "step": 1, "model": "nano-banana", "aspect_ratio": "3:4", "ref_resolution": "2K", "image_urls": "none (text to image)",
            "prompt": (f"Head-and-shoulders portrait photo of {who}. Plain neutral gray studio background, flat soft even "
                       f"light, no dramatic shadows. Real skin texture with pores and small imperfections, natural hair, "
                       f"relaxed neutral expression, looking at the camera. Shot on a 50mm lens, sharp focus on the eyes. "
                       f"{wear}{_clean(extra) + '. ' if extra else ''}{NEG_STILL}.") ,
            "why": "the face lock is the identity anchor every later image and take references (face_ref)"}
    if kind in ("profile", "all"):
        out["profile"] = {
            "step": 2, "model": "nano-banana-edit", "aspect_ratio": "3:4", "ref_resolution": "2K", "image_urls": ["<face lock URL>"],
            "prompt": (f"The SAME person as the reference image ({name}): identical face, bone structure, skin, hair and "
                       f"age. Head-and-shoulders side profile, facing left, plain neutral gray background, same flat even "
                       f"light. {wear}Real skin texture. {NEG_STILL}."),
            "why": "image-to-image from the face lock keeps it one person; the profile helps the model hold the face in "
                   "side angles and over-the-shoulder shots"}
    if kind in ("outfit", "all"):
        out["outfit"] = {
            "step": 3, "model": "nano-banana-edit", "aspect_ratio": "9:16", "ref_resolution": "2K", "image_urls": ["<face lock URL>"],
            "prompt": (f"Headless outfit plate for {name}: the body of the same person as the reference image from the "
                       f"neck down, standing relaxed, front view, cropped below the chin so no face is visible. "
                       f"{wear or 'Everyday clothes for this character. '}Plain neutral gray background, flat even light, "
                       f"real fabric texture, natural proportions. No readable text or logos on the clothes. {NEG_STILL}."),
            "why": "a headless plate locks wardrobe without adding a second face that can bleed into the video (outfit_ref)"}
    if kind in ("full_body", "sheet"):
        out[kind] = {
            "step": 4, "model": "nano-banana-edit", "aspect_ratio": "9:16" if kind == "full_body" else "16:9",
            "ref_resolution": "2K", "image_urls": ["<face lock URL>"] + (["<outfit plate URL>"] if kind == "sheet" else []),
            "prompt": ((f"Full-body photo of the same person as the reference image ({name}), identical face, hair and "
                        f"skin. Standing relaxed, head to shoes in frame, plain neutral gray background, flat even light. "
                        f"{wear}Real fabric texture, natural proportions. {NEG_STILL}.") if kind == "full_body" else
                       (f"Character reference sheet of the same person ({name}) as the reference images, three panels "
                        f"on a plain gray background: (1) a sharp close-up of the face, front view; (2) the body from the "
                        f"neck down, front view, headless; (3) the body from the neck down, side view, headless. {wear}"
                        f"Identical wardrobe in every panel, flat even light. {NEG_STILL}.")),
            "why": "optional: one combined image when your model takes few refs"}
    if not out:
        raise ValueError("kind must be face_lock | profile | outfit | full_body | sheet | all")
    return {"character": name, "prompts": out,
            "rules": ["Face lock first, then the profile and the headless outfit plate, both image-to-image from the "
                      "face lock of the SAME person (never a fresh text-to-image face).",
                      REF_RES, FACE_BLEED,
                      "Fresh faces per ad; never reuse old ads' people.",
                      "In build_video_prompt pass face_ref (face lock) and outfit_ref (outfit plate) per character so "
                      "each ref gets one scoped job.",
                      "make_image renders a still (dry_run first) with provider kie or openai; provider=manual "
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
              f"No readable text, numbers or labels on any prop. Realistic, slightly imperfect, phone-camera look. No people, no text, no watermark.")
    out = {"master": {"model": "nano-banana", "aspect_ratio": "9:16", "ref_resolution": "2K", "image_urls": "none (text to image)", "prompt": master}}
    for a in angles or ():
        a = _clean(a)
        if a:
            out[a] = {"model": "nano-banana-edit", "aspect_ratio": "9:16", "ref_resolution": "2K", "image_urls": ["<master URL>"],
                      "prompt": (f"The same {room} as the reference image, identical furniture, colors, props and light, "
                                 f"seen from a {a} angle. {light} Still empty, no people, no text.")}
    return {"room": room, "night": night, "prompts": out,
            "rules": ["One empty master still per room first; derive every other angle from it by image-to-image.",
                      REF_RES, NO_TEXT_PROPS, FACE_BLEED,
                      "No sunbeams and no stray people in room stills.",
                      "Night rooms: say 'fully dark outside, windows black' in every image AND every take prompt.",
                      "make_image renders a still (dry_run first) with provider kie, openai or manual."],
            "works_with": WORKS_WITH}


# ---------------------------------------------------------------- video takes
# Block template (drama://rules/video-prompting): REFERENCES, STYLE, SCENE, SHOTS, RULES, CONTINUITY, PACE.
# Kie Seedance names attached refs by type + 1-based attach order: @Image1.., @Audio1.., @Video1..

STYLE_TALK = ("Vertical 9:16, realistic phone-shot drama: natural light, flat contrast, a little grain, slight handheld "
              "movement, everything in focus. Built from separate shots joined by clean hard cuts: establish on a "
              "two-shot or medium wide, then tight singles, then reverses. People talk to each other, not to the lens.")
STYLE_CLOSE = ("Vertical 9:16, realistic phone-shot video: natural light, flat contrast, a little grain, slight "
               "handheld movement, everything in focus. One person talks straight to the lens, like a video message.")
STYLE_INSERT = ("Vertical 9:16, realistic phone-shot close-up: natural light, flat contrast, a little grain, slight "
                "handheld movement, everything in focus. Hands and objects only.")
RULES_TALK = ("Each line is spoken once, in the written order, only by the named speaker. Listeners keep their mouths "
              "closed while someone else talks. No extra or improvised lines, no laughter unless written. Accurate lip "
              "sync. No subtitles, captions, on-screen text or music. Faces and identities stay the same the whole take.")
CONTINUITY = ("Objects keep their exact shape all take. Clothes, props, phones and furniture never change, merge, appear "
              "or move by themselves. Props are held or resting on a surface, never floating. Hands stay calm: one small "
              "gesture per shot, no pointing, no counting on fingers.")
PACE = {
    "brisk": "Brisk: a real back-and-forth with no dead air; each answer comes right after the last line; the final "
             "line ends near the end of the take.",
    "heavy": "Heavy: open every shot with a silent beat on a face, about one second of silence before each line; "
             "nobody answers right away; let the reactions land.",
    "close": "Natural talking speed, a small breath between lines, no long pauses; the last line ends near the end "
             "of the take.",
}
HEAVY_TAGS = ("pilot", "heavy", "payoff", "confession")
GLOSSY = ("cinematic", "bokeh", "shallow depth of field", "moody grade", "flawless skin", "color grade", "film look")


def _model_for(items, is_close):
    say = [it for it in items if it["kind"] == "say"]
    speakers = {it["speaker"] for it in say}
    if not say and not any(it["kind"] == "vo" for it in items):
        return "wan-3.0", "no dialogue: object/product/hand insert"
    if is_close and len(speakers) <= 1:
        return "wan-3.0", "one speaker to camera (the close): bind the speaker's voice ref"
    return "seedance-2.5", "people talking to each other"


def _ref_url(v, placeholder):
    """A ref field may be a URL/path string or just true (the member attaches it later)."""
    if isinstance(v, str) and v.strip() and v.strip().lower() not in ("true", "yes"):
        return v.strip()
    return placeholder


def _references(chars, room_ref=None, product_refs=None, refs=None, room=""):
    """Number every attached ref in attach order and give each exactly one job."""
    imgs, auds, vids, lines = [], [], [], []

    def add(kind, url, job):
        bucket = {"image": imgs, "audio": auds, "video": vids}[kind]
        bucket.append(url)
        tag = f"@{kind.title()}{len(bucket)}"
        lines.append(job.replace("{ref}", tag))
        return tag

    if room_ref:
        add("image", _ref_url(room_ref, "<room master or angle URL>"),
            f"Use {{ref}} only for the room{(' (' + _clean(room) + ')') if room else ''}: layout, furniture and light; "
            "ignore any people in it.")
    for c in chars:
        n = _clean(c.get("name")).upper()
        if c.get("face_ref"):
            add("image", _ref_url(c["face_ref"], f"<{n} face ref URL>"),
                f"Use {{ref}} only for {n}'s face and hair; ignore its background and clothes.")
        if c.get("outfit_ref"):
            add("image", _ref_url(c["outfit_ref"], f"<{n} outfit plate URL>"),
                f"Use {{ref}} only for {n}'s clothes; ignore its background.")
    for i, pr in enumerate(product_refs or [], 1):
        url, job = (pr.get("url"), pr.get("job")) if isinstance(pr, dict) else (pr, None)
        add("image", _ref_url(url, f"<product photo {i} URL>"),
            f"Use {{ref}} only for {_clean(job) or 'the product'}: its exact shape, color and finish.")
    for c in chars:
        n = _clean(c.get("name")).upper()
        if c.get("voice_ref"):
            add("audio", _ref_url(c["voice_ref"], f"<{n} voice clip URL (6-9 s, clean)>"), f"Use {{ref}} only for {n}'s voice.")
    for r in refs or []:
        kind = str(r.get("type") or "image").lower()
        if kind not in ("image", "audio", "video"):
            raise ValueError(f"refs[].type must be image | audio | video, got {kind}")
        job = _clean(r.get("job")) or "(say what this ref is for)"
        add(kind, _ref_url(r.get("url"), f"<{kind} ref URL>"), f"Use {{ref}} only for {job}.")
    return lines, {"image_urls": imgs, "audio_urls": auds, "video_urls": vids}


def _line_secs(text):
    return max(2.8, len(text.split()) / 2.4 + 0.5)


def _units(items):
    """Group the beat into spoken units: the action(s) that motivate a line + the line. Trailing actions join the last."""
    units, pending = [], []
    for it in items:
        if it["kind"] in ("say", "vo"):
            units.append({"acts": pending, "line": it, "after": []})
            pending = []
        elif it["kind"] == "act":
            pending.append(it["text"])
    if pending and units:
        units[-1]["after"] = pending
    return units


def _split_shots(units, max_shots, heavy):
    """Group 1-2 lines per shot, last line alone in the final shot. Returns lists of unit indices."""
    n = len(units)
    if n == 1:
        return [[0]]
    rest = n - 1
    room = max(1, max_shots - 1)
    want = rest if heavy else math.ceil(rest / 2)
    k = max(1, min(room, max(want, math.ceil(rest / 2))))
    k = min(k, rest)
    groups, start = [], 0
    for g in range(k):
        size = rest // k + (1 if g < rest % k else 0)
        groups.append(list(range(start, start + size)))
        start += size
    return groups + [[n - 1]]


def _timings(weights, dur):
    tot = sum(weights) or 1
    edges, acc = [0], 0.0
    for w in weights[:-1]:
        acc += w
        edges.append(max(edges[-1] + 1, round(acc / tot * dur)))
    edges.append(dur)
    for i in range(len(edges) - 2, 0, -1):  # keep at least 1 s per shot at the end
        edges[i] = min(edges[i], edges[i + 1] - 1)
    return list(zip(edges[:-1], edges[1:]))


def _say(it, pron):
    text = it["text"]
    if it["kind"] == "vo":
        return f'Voiceover (off screen, no lips move): "{text}"'
    return f'{it["speaker"]} says: "{text}"'


def video_prompt(beat_text, characters=None, room="", time_of_day="", is_close=False, model=None, duration=None,
                 shots=None, selfie=False, extra="", pace="auto", room_ref=None, product_refs=None, refs=None,
                 pronunciation=None, mood="", payoff=False, style=None):
    """style: defaults from the member's STYLE.md ({wardrobe, cast_age, settings}) used only where not given."""
    sd = style or {}
    text = beat_text if re.search(r"^\s*(#+\s*)?BEAT\b", beat_text or "", re.I | re.M) else "BEAT 1: \n" + (beat_text or "")
    _, beats = parse_script(text)
    if not beats or not beats[0]["items"]:
        raise ValueError("beat_text has no lines: paste one BEAT block from the script")
    b = beats[0]
    items = b["items"]
    say = [it for it in items if it["kind"] == "say"]
    vo = [it for it in items if it["kind"] == "vo"]
    acts = [it for it in items if it["kind"] == "act"]
    title = _clean(b["title"])
    is_close = bool(is_close or selfie or re.search(r"\bselfie\b|\bto camera\b", title, re.I))
    selfie = bool(selfie or re.search(r"\bselfie\b", title, re.I))
    tag_model = next((t.split(":", 1)[1].strip() if t.lower().startswith("model:") else t for t in b["tags"]
                      if t.lower().startswith("model:") or prices.model_key(t)), None)
    mkey, why = ((prices.model_key(model) or model.strip(), "chosen by you") if model else
                 ((prices.model_key(tag_model) or tag_model, "from the beat tag") if tag_model
                  else _model_for(items, is_close)))
    if not model and not tag_model:
        why += " (recommended today; pass model= with any id your provider supports)"
    insert = not say and not vo
    lim = prices.KIE_VIDEO.get(mkey, {"min_s": 2, "max_s": 30})
    warns = []

    # pace
    p = str(pace or "auto").strip().lower()
    if p not in ("auto", "brisk", "heavy"):
        raise ValueError("pace must be brisk | heavy | auto")
    if p == "auto":
        tags = set(b["tags"])
        p = "heavy" if (payoff or tags & set(HEAVY_TAGS)) and "brisk" not in tags else "brisk"
    heavy = p == "heavy"

    secs = sum(_line_secs(it["text"]) for it in say) + sum(len(it["text"].split()) for it in vo) / 2.4 \
        + sum(1.0 for it in acts if is_event(it["text"])) + (len(say) * 1.0 if heavy else 0)
    if insert:
        dur = int(duration) if duration else max(lim["min_s"], 3)
    else:
        dur = int(duration) if duration else min(lim["max_s"], 15, max(lim["min_s"], math.ceil(max(4, secs))))
    if secs > 15:
        warns.append(f"this beat needs ~{secs:.0f}s: 4-15 s holds identity best; split it into two takes "
                     "(cut between lines on a reaction)")
    elif secs > dur + 1:
        warns.append(f"the lines need ~{secs:.0f}s but the take is {dur}s: raise duration or cut a line")
    max_shots = max(1, math.ceil(dur / 15 * 4))
    if shots and int(shots) > max_shots:
        warns.append(f"{int(shots)} shots in {dur}s is rushed: max ~4 shots per 15 s")

    place = _clean(room or title)
    night = bool(re.search(r"\bnight\b|\bevening\b|after dark", f"{place} {time_of_day} {title}", re.I))
    chars = [dict(c) for c in (characters or [])]
    style_used = []
    if sd.get("wardrobe") and any(not c.get("wardrobe") for c in chars):
        for c in chars:
            if not c.get("wardrobe"):
                c["wardrobe"] = sd["wardrobe"]
        style_used.append("wardrobe")
    named = {it["speaker"] for it in say}
    known = {_clean(c.get("name")).upper() for c in chars}
    missing = sorted(n for n in named if n not in known)
    if missing:
        warns.append("no character notes for: " + ", ".join(missing) + " (add look, wardrobe, position, intention)")
    for it in items:
        if it["kind"] == "card":
            warns.append(f'text card "{it["text"]}": add it in the edit, never ask the video model for text')
    present = [_clean(c.get("name")).upper() for c in chars] + [n for n in sorted(named) if n not in known]
    if len(present) >= 4 and not is_close:
        warns.append(f"{len(present)} people in one take: wides with 4+ people can duplicate someone; keep wides to "
                     "3 people or frame tighter")

    # REFERENCES
    ref_lines, attach = _references(chars, room_ref, product_refs, refs, room)
    face_chars = [c for c in chars if c.get("face_ref")]
    if face_chars and len(face_chars) < len(present) and not insert:
        nofa = [n for n in present if n not in {_clean(c.get("name")).upper() for c in face_chars}]
        warns.append("no face ref for: " + ", ".join(nofa) + ". Any face in any ref can bleed onto them: give every "
                     "visible person their own face ref")
    if not ref_lines and not insert:
        warns.append("no refs attached: pass face_ref / voice_ref per character and room_ref so identity holds")
    if insert and not (product_refs or attach["image_urls"]):
        warns.append("insert without real product photos: pass product_refs (AI can't render small product text)")

    blocks = []
    blocks.append("REFERENCES:\n" + ("\n".join("- " + x for x in ref_lines) if ref_lines else "- none attached."))

    # STYLE
    style = STYLE_INSERT if insert else (STYLE_CLOSE if is_close else STYLE_TALK)
    if selfie:
        style += (" The camera IS the phone: selfie framing at arm's length, slight arm sway; no phone is visible "
                  "in the frame or in any hand.")
    blocks.append("STYLE:\n" + style)

    # SCENE
    scene = []
    for c in chars:
        n = _clean(c.get("name")).upper()
        bits = [f"{n}: {_clean(c.get('look')) or 'look as in the refs'}"]
        if c.get("wardrobe"):
            bits.append(f"wearing {_clean(c['wardrobe'])}")
        if c.get("position"):
            bits.append(_clean(c["position"]))
        if c.get("intention"):
            bits.append(f"wants to {_clean(c['intention'])}" if not _clean(c["intention"]).lower().startswith(("to ", "wants"))
                        else _clean(c["intention"]))
        scene.append("; ".join(bits) + ".")
    scene.append(f"Where: {place}.")
    if sd.get("settings") and not room and not room_ref:
        scene.append(f"Setting style: {_clean(sd['settings'])}.")
        style_used.append("settings")
    if sd.get("cast_age") and not insert and (not chars or any(not re.search(r"\d", str(c.get("look") or ""))
                                                                    for c in chars)):
        scene.append(f"Cast ages: {_clean(sd['cast_age'])} unless a character note says otherwise.")
        style_used.append("cast_age")
    when = _clean(time_of_day)
    if night or not insert:
        scene.append("Time: night, fully dark outside, windows black, warm lamps on inside." if night
                     else (f"Time: {when}, soft natural daylight." if when else "Time: daytime, soft natural daylight."))
    if not insert:
        dm = ("calm, direct, sincere" if is_close else
              "quiet and held back, the room very still" if heavy else "tense, quick, everyday")
        scene.append(f"Mood: {_clean(mood) or dm}.")
    blocks.append("SCENE:\n" + "\n".join(scene))

    # SHOTS
    shot_lines = []
    units = _units(items)
    if insert or not units:
        acts_txt = " ".join(_clean(a["text"]) for a in acts) or "the object on the surface"
        shot_lines.append(f"SHOT 1 (0-{dur}s), close-up on hands and object: {acts_txt} Steady, no faces, no text.")
        if dur > 3:
            warns.append("product close-ups: cut at ~3 s before details start to clump")
    elif is_close:
        speaker = next(iter(named), "")
        body = " ".join(_say(u["line"], pronunciation) for u in units)
        lead = " ".join(" ".join(u["acts"]) for u in units if u["acts"])
        shot_lines.append(f"SHOT 1 (0-{dur}s), single to camera on {speaker or 'the speaker'}: "
                          f"{(lead + ' ') if lead else ''}{body}")
    else:
        groups = _split_shots(units, int(shots) if shots else max_shots, heavy)
        if len(units) - 1 > 2 * (len(groups) - 1) and len(groups) > 1:
            warns.append(f"{len(units)} lines in {len(groups)} shots crowds them: split the beat into two takes")
        weights = [sum(_line_secs(units[i]["line"]["text"]) + (1 if heavy else 0) +
                       sum(1 for a in units[i]["acts"] if is_event(a)) for i in g) for g in groups]
        times = _timings(weights, dur)
        others = lambda who: [n for n in present if n != who]  # noqa: E731
        for si, (g, (t0, t1)) in enumerate(zip(groups, times), 1):
            spk = [units[i]["line"].get("speaker") for i in g if units[i]["line"]["kind"] == "say"]
            first = spk[0] if spk else None
            if si == len(groups) and si > 1:
                frame = f"tight single on {first}" if first else "tight single on the listener"
            elif si == 1:
                frame = ("medium wide, all three in frame" if len(present) == 3 else
                         "two-shot" if len(present) <= 2 else "medium two-shot of the speakers")
            elif len(set(spk)) > 1:
                frame = f"two-shot of {spk[0]} and {spk[1]}"
            else:
                lis = next((o for o in others(first) if o in named), (others(first) or ["the listener"])[0])
                frame = f"single on {first} over {lis}'s shoulder" if first else "reaction single"
            parts = []
            if heavy:
                parts.append(f"Open on a silent beat on {first + chr(39) + 's' if first else 'the listener' + chr(39) + 's'} face.")
            for j, i in enumerate(g):
                u = units[i]
                lead = " ".join(_clean(a) for a in u["acts"])
                if heavy and j:
                    lead = (lead + " " if lead else "") + "A beat of silence."
                parts.append((lead + " " if lead else "") + _say(u["line"], pronunciation))
                if u["after"]:
                    parts.append(" ".join(_clean(a) for a in u["after"]))
            shot_lines.append(f"SHOT {si} ({t0}-{t1}s), {frame}: " + " ".join(parts))
    blocks.append("SHOTS:\n" + "\n".join(shot_lines))

    # RULES
    if insert:
        rules = ("No people's faces. No subtitles, captions, on-screen text, logos or music. The product keeps its "
                 "exact shape and color.")
    else:
        rules = RULES_TALK
        if is_close:
            rules += " The speaker looks into the lens; nobody else talks."
    if pronunciation:
        rules += " Pronounce: " + "; ".join(f"'{w}' as '{r}'" for w, r in pronunciation.items()) + "."
    blocks.append("RULES:\n" + rules)

    # CONTINUITY
    cont = CONTINUITY
    if not insert:
        seats = "; ".join(f"{_clean(c.get('name')).upper()} {_clean(c['position'])}" for c in chars if c.get("position"))
        cont += " Everyone keeps the same seat and position all take" + (f" ({seats})." if seats else ".")
        cont += " No costume changes."
    blocks.append("CONTINUITY:\n" + cont)

    # PACE
    if not insert:
        blocks.append("PACE:\n" + (PACE["close"] if is_close and not heavy else PACE["heavy"] if heavy else PACE["brisk"]))
    if extra:
        blocks.append("NOTES:\n" + _clean(extra))
    prompt = "\n\n".join(blocks)
    hit = [w for w in GLOSSY if re.search(rf"\b{re.escape(w)}\b", prompt, re.I)]
    if hit:
        warns.append("avoid glossy-film words (they push a fake look): " + ", ".join(hit))
    if not prices.model_key(mkey):
        warns.append(f"'{mkey}' is not in the price table: pass credits_per_second to render_clip (dry_run works "
                     "without it); check the model's duration limits on your provider")
    return {"beat": b["name"], "model": mkey, "why_model": why, "duration": dur, "est_spoken_s": round(secs, 1),
            "pace": None if insert else p, "kind": "insert" if insert else ("close" if is_close else "dialogue"),
            "prompt": prompt, "references": ref_lines, "attach": attach, "warnings": warns, "style_used": style_used,
            "attach_note": ("pass attach.image_urls / audio_urls / video_urls to render_clip in exactly this order so "
                            "@Image/@Audio/@Video numbers match. render_clip adds the 'ignore the pad reference video' "
                            "line itself when it attaches the 2 s pad clip."),
            "next": "edit the prompt if needed, then render_clip with dry_run=true to see the final prompt and cost"}
