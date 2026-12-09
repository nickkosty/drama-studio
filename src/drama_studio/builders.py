"""Prompt builders for reference stills and video takes. Free, no network. They apply the public
video-prompting rules (resource drama://rules/video-prompting); the member edits the text before any paid call."""
import math, re
from .engine import prices
from .engine.script_check import is_event
from .engine.scriptfmt import parse_script

NEG_STILL = "no text, no watermark, no logo, no extra people, no beauty filter, no plastic skin"
WORKS_WITH = ("Each prompt works in any image generator: make_image provider=hermes (your AI app's own image tool, "
              "local), provider=kie ('model' below is a suggestion; any model id works), provider=openai, or "
              "provider=manual to paste it into ChatGPT, Midjourney or any image app. Steps that list image_urls need "
              "those reference images attached.")


def _clean(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


_WOMAN = r"wife|mother|mom|mum|mommy|grandmother|grandma|granny|sister|daughter|girlfriend|fianc[ée]e|aunt|niece|bride|widow|stepmother|stepmom|stepdaughter|stepsister"
_MAN = r"husband|father|dad|daddy|grandfather|grandpa|brother|son|boyfriend|fianc[ée]|uncle|nephew|groom|widower|stepfather|stepdad|stepson|stepbrother"
_OWNER = r"(?:(?:[A-Z][\w-]*'s|his|her|their|my|your|the|a|an)\s+)?(?:(?:older|younger|new|future|ex-?|late|grown|teenage|little|big)\s+)*"
_ROLE = re.compile(rf"\b{_OWNER}(?P<r>{_WOMAN}|{_MAN})(?:-in-law)?\b(?:\s+(?:of|to)\s+[A-Z][\w-]*|\s+(?-i:[A-Z][a-z]+)\b(?!'))?", re.I)


def neutral_person(desc, age=""):
    """Image models paste role words literally ('portrait of Mark's mother'): turn family roles into a neutral
    'a woman' / 'a man' (+ age) and keep the look."""
    d = _clean(desc)
    def rep(m):
        return "a man" if re.fullmatch(_MAN, m.group("r"), re.I) else "a woman"
    out = _ROLE.sub(rep, d)
    out = re.sub(r"\b(a (?:wo)?man)(?:[\s,]+a (?:wo)?man)+\b", r"\1", out)
    out = re.sub(r"\b(an?|the)\s+((?:[a-z-]+\s+){1,3}?)a ((?:wo)?man)\b", r"\1 \2\3", out)
    if out != d and re.match(r"^(?:[a-z-]+\s+){1,3}a (?:wo)?man\b", out):
        out = re.sub(r"^((?:[a-z-]+\s+){1,3})a ((?:wo)?man)\b", r"a \1\2", out)
    if out != d and not re.match(r"^(an? |the )", out, re.I):
        out = re.sub(r"^((?:[\w-]+\s+){0,3}?)(a (?:wo)?man)\b", r"\2, \1", out).strip(" ,")
        out = re.sub(r",\s*,", ",", out)
    out = re.sub(r"\s+,", ",", out)
    if age and not re.search(re.escape(str(age)), out):
        out = re.sub(r"^(an? (?:wo)?man)\b", rf"\1, {_clean(age)}", out) if re.match(r"^an? (?:wo)?man\b", out) \
            else out
    return out


_BUMP = re.compile(r"[,;]?\s*\b(?:(?:with\s+)?(?:a\s+)?flat\s+(?:stomach|belly|tummy)|(?:clearly\s+|visibly\s+)?not\s+"
                   r"(?:visibly\s+)?pregnant|no\s+(?:baby\s+)?bump|no\s+pregnancy|non-?pregnant|(?:is\s+)?pregnant|"
                   r"baby\s+bump)\b", re.I)
LOOSE_TOP = "a long loose top that falls straight past the hips"


def no_bump(text, wardrobe=""):
    """Negated body words ('flat stomach', 'not pregnant') make video models draw exactly that belly. Strip them;
    returns (text, wardrobe, changed) with a positive wardrobe line (long, loose, past the hips) instead."""
    t, w = _clean(text), _clean(wardrobe)
    hit = bool(_BUMP.search(t) or _BUMP.search(w))
    if not hit:
        return t, w, False
    t = _clean(_BUMP.sub("", t)).strip(" ,;")
    w = _clean(_BUMP.sub("", w)).strip(" ,;")
    if w and not re.search(r"past the hips", w, re.I):
        w += ", worn long and loose, falling straight past the hips"
    elif not w:
        w = LOOSE_TOP
    return t, w, True


# ---------------------------------------------------------------- characters

REF_RES = ("Render refs at 2K when the image model offers it: you can test takes at 480p, and sharp 2K refs still "
           "lift the detail the video model keeps.")
FACE_BLEED = ("Any face in any attached ref can bleed into the video: give every visible person their own face ref, and "
              "keep strangers' faces out of room, outfit and product refs.")
NO_TEXT_PROPS = "Props carry no readable text, numbers, labels or logos (AI text turns to gibberish on screen)."
CANDID = ("A face lock is a candid phone photo of the person in their own place, never a gray-studio passport shot: "
          "one-line studio portraits come out fake and the video inherits that look. Pass setting= with the "
          "character's own lived-in place (3-5 concrete details) and moment= with what they feel and do right now.")
NO_POLISH = ("Real skin texture with pores, fine lines and small blemishes, a few flyaway hairs, a little phone-sensor "
             "noise in the shadows, not retouched. Not a studio photo, not a stock photo, no cinematic color grading, "
             "no blurred-out background, no posing.")

# Lived-in places, picked by words in the description when the AI passes no setting. Each one: the place with 3-5
# concrete details, the real light there, and what the person is doing. Generic on purpose (no brands, no text).
PLACES = (
    (r"\bnurse|scrubs|hospital|clinic|paramedic|doctor\b",
     "a cramped hospital break room: a scuffed vending machine, a microwave with a smudged door, a corkboard of pinned "
     "papers too far away to read, a half-eaten sandwich in foil on the table",
     "flat fluorescent overhead light with a slight green cast",
     "sitting on the edge of a plastic chair between shifts, holding a paper cup of coffee in both hands"),
    (r"\bstudent|college|dorm|teen(?:ager)?|high school|campus\b",
     "a small bedroom: an unmade bed with a rumpled duvet, a desk buried in open notebooks and a laptop, string lights "
     "taped crooked above the window, a pile of clothes on the chair",
     "gray daylight from the one window plus a warm desk lamp",
     "sitting cross-legged on the bed with a notebook open on one knee"),
    (r"\bmechanic|garage|construction|contractor|plumber|electrician|carpenter|farmer\b",
     "a cluttered home garage: a pegboard of hand tools, a workbench with coffee cans of screws, a folded ladder against "
     "the wall, a dusty shop rag over a sawhorse",
     "daylight through the half-open garage door plus one bare bulb overhead",
     "leaning against the workbench, wiping her hands on a rag"),
    (r"\bchef|cook|baker|barista|waiter|waitress|server|restaurant|cafe\b",
     "the back counter of a small neighborhood cafe after closing: stacked chairs on tables, a rag on the steel "
     "counter, a tray of cooling mugs, a broom leaning in the corner",
     "the warm light of the pendant lamps over the counter, the street dark outside",
     "leaning on the counter at the end of a long shift, apron still on"),
    (r"\boffice|manager|lawyer|accountant|banker|consultant|ceo|boss|realtor|recruiter\b",
     "a small home office: a desk with a laptop and a cold mug, a stack of folders, a cheap desk lamp, a coat thrown "
     "over the back of the chair",
     "late-afternoon window light from the side plus the desk lamp",
     "leaning back in the desk chair, pushing her hair off her forehead"),
    (r"\bgrandma|grandpa|grandmother|grandfather|granny|retired|widow(?:er)?|[67]0s|[78]\d\b",
     "a lived-in living room: a worn armchair with a crocheted blanket, framed family photos on a side table, a "
     "reading lamp, a cup of tea on a coaster",
     "soft daylight through lace curtains plus the warm reading lamp",
     "sitting in the armchair with the blanket over her knees, hands folded in her lap"),
    (r"\bmom|mum|mother|dad|father|parent|kids?|children|baby|toddler|son|daughter|dog|puppy|cat\b",
     "a busy family kitchen: a fridge door covered in kids' crayon drawings and magnets, a dish rack with mismatched "
     "mugs, a fruit bowl with two browning bananas, school shoes kicked off by the back door",
     "the overhead kitchen light plus gray daylight from the window over the sink",
     "leaning against the kitchen counter with a mug of coffee going cold in one hand"),
)
DEFAULT_PLACE = ("a lived-in small apartment living room: a couch with a throw blanket bunched in one corner, a coffee "
                 "table with a half-drunk glass of water and a phone charger, a houseplant that needs watering, laundry "
                 "folded in a basket on the floor",
                 "daylight from the window to one side plus a floor lamp left on",
                 "sitting on the arm of the couch, half turned toward the camera")
PETS = ((r"\bdogs?|pupp(?:y|ies)\b", "a worn dog bed with a chewed toy and a water bowl on the floor"),
        (r"\bcats?|kittens?\b", "a scratched-up cat tree in the corner and a food bowl on the floor"))
FEELINGS = (
    (r"\btired|exhausted|worn[- ]out|drained|sleepless\b", "worn out but holding it together, too tired to fake a smile"),
    (r"\bworried|anxious|scared|nervous|afraid\b", "worried, chewing on something she hasn't said out loud yet"),
    (r"\bangry|furious|mad|fed up|frustrated|annoyed\b", "fed up and trying to keep her voice level"),
    (r"\bsad|grieving|heartbroken|lonely|upset\b", "sad, trying to stay steady for everyone else"),
    (r"\bhappy|excited|proud|relieved|thrilled\b", "quietly happy, a small real smile she doesn't know is showing"),
    (r"\bsuspicious|jealous|skeptical|doubt\b", "suspicious, watching and weighing what she just heard"),
)


def _pron(nd, desc):
    """she/he/they from the first gendered word (so 'a man and his daughter' stays he)."""
    t = f"{nd} {desc}".lower()
    f = re.search(rf"\b(?:woman|she|her|girl|lady|{_WOMAN})\b", t)
    m = re.search(rf"\b(?:man|he|his|him|guy|boy|{_MAN})\b", t)
    if f and (not m or f.start() < m.start()):
        return "she", "her"
    if m:
        return "he", "his"
    return "they", "their"


def _gender(text, she, her):
    if she == "she":
        return text
    if she == "he":
        return re.sub(r"\bher\b", "his", re.sub(r"\bshe\b", "he", text))
    return re.sub(r"\bher\b", "their", re.sub(r"\bshe\b", "they", re.sub(r"\bshe hasn't\b", "they haven't", text)))


def character_scene(description, setting=""):
    """(place, light, doing, guessed): the character's own lived-in place. A given setting wins; else one is picked
    from words in the description (job, age, family, pets), with a pet detail added when the description has one."""
    desc, setting = _clean(description), _clean(setting).rstrip(".")
    pet = next((d for rx, d in PETS if re.search(rx, desc, re.I)), "")
    if setting:
        return setting, "", "", False
    place, light, doing = next(((pl, li, do) for rx, pl, li, do in PLACES if re.search(rx, desc, re.I)), DEFAULT_PLACE)
    if pet:
        place = re.sub(r", ([^,]+)$", rf", {pet}", place) if place.count(",") >= 3 else f"{place}, {pet}"
    return place, light, doing, True


LOW_MOMENT = re.compile(r"\b(sad|teary|tears|crying|cries|hurt|miserable|upset|exhausted|worn[- ]out|tired|angry|"
                        r"scared|worried|anxious|stressed|grieving|heartbroken|ashamed|humiliated|desperate|defeated|"
                        r"lonely|frustrated|fed up|drained|sleepless)\b", re.I)
END_STATE = ("calm and quietly relieved, rested face, dry clear eyes (no redness, no tears), a small real closed-mouth "
             "smile, shoulders relaxed")


def _state_slug(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")[:24] or "state"


def parse_states(states):
    """['start: worn out, hurt', {'name': 'end', 'moment': 'calm'}] -> [(slug, moment)]."""
    out = []
    for st in states or []:
        if isinstance(st, dict):
            nm, mo = st.get("name") or st.get("state") or "", st.get("moment") or st.get("emotion") or ""
        else:
            nm, _, mo = str(st).partition(":")
            if not mo:
                nm, mo = "", nm
        mo = _clean(mo).rstrip(".")
        if mo:
            out.append((_state_slug(nm or mo.split(",")[0]), mo))
    return out


def state_prompt(name, she, her, moment, wear="", setting=""):
    """Image-to-image from the face lock: the SAME person, a different story state (expression, energy)."""
    She = she.capitalize()
    where = (f"in {setting}" if setting else "in the same place and light as the reference image")
    return (f"The SAME person as the reference image ({name}): identical face, bone structure, skin, hair and age; "
            f"only {her} expression and energy change. Right now: {moment}. {She} {'is' if she != 'they' else 'are'} "
            f"{where}, candid vertical 9:16 iPhone photo at eye level, head and shoulders, face sharp and turned mostly "
            f"toward the camera. {wear}The expression is the point of this image: it must read at a glance, with "
            f"nothing left over from the reference's mood (no leftover redness, tears or strain unless written "
            f"above). {NO_POLISH} {NEG_STILL}.")


def character_prompts(name, description, wardrobe="", age="", kind="all", extra="", setting="", moment="",
                      states=None):
    name, desc, ward = _clean(name), _clean(description), _clean(wardrobe)
    if not name or not desc:
        raise ValueError("name and description are required")
    desc, ward, bump = no_bump(desc, ward)
    nd = neutral_person(desc, age)
    who = nd + (f", {age}" if age and str(age) not in nd else "")
    she, her = _pron(nd, desc)
    She, obj = she.capitalize(), {"she": "her", "he": "him"}.get(she, "them")
    wear = ("Wearing " + ward + ". ") if ward else ""
    place, light, doing, guessed = character_scene(desc, setting)
    moment = _clean(moment).rstrip(".")
    feel = next((f for rx, f in FEELINGS if re.search(rx, desc, re.I)), "")
    if moment:
        p1 = f"A candid photo of {who}. Right now: {moment}."
        p2 = ""
    else:
        p1 = (f"A candid photo of {who}. Right now {she} {'is' if she != 'they' else 'are'} "
              f"{_gender(feel, she, her) if feel else 'caught between things, with something on ' + her + ' mind'}"
              f", not posing, not performing for anyone.")
        p2 = (f"{She} {'is' if she != 'they' else 'are'} {_gender(doing, she, her)}, mid-moment, as if a friend "
              f"just said {her} name and snapped the photo." if doing else
              f"{She} {'is' if she != 'they' else 'are'} in the middle of something ordinary, as if a friend just "
              f"said {her} name and snapped the photo.")
    p3 = (f"Vertical 9:16 photo, shot on an iPhone by a friend standing a few feet away, phone-camera perspective at "
          f"about eye level. Head and shoulders to upper body in frame; {her} face clearly visible, sharp and in focus, "
          f"turned mostly toward the camera.")
    p4 = f"The place: {place}." + (" Ordinary and lived-in, nothing staged." if guessed else "")
    p5 = (f"Light: only the light that is really there{': ' + light if light else ' (window, lamp or overhead light)'}"
          f". {NO_POLISH}")
    tail = (f"{wear}{_clean(extra) + '. ' if extra else ''}No readable text, numbers, labels or logos anywhere in "
            f"the frame. {NEG_STILL.capitalize()}.")
    face = "\n\n".join(x for x in (p1, p2, p3, p4, p5, tail) if x)
    same_place = ("in the same place and the same real light as the reference image (same room, same props, same "
                  "time of day), phone-camera look")
    out = {}
    if kind in ("face_lock", "all"):
        out["face_lock"] = {
            "step": 1, "model": "nano-banana", "aspect_ratio": "9:16", "ref_resolution": "2K",
            "image_urls": "none (text to image)", "prompt": face,
            "why": "the face lock is the identity anchor every later image and take references (face_ref); a candid "
                   "phone photo in the character's own place reads as a real person"}
    if kind in ("profile", "all"):
        out["profile"] = {
            "step": 2, "model": "nano-banana-edit", "aspect_ratio": "9:16", "ref_resolution": "2K", "image_urls": ["<face lock URL>"],
            "prompt": (f"The SAME person as the reference image ({name}): identical face, bone structure, skin, hair and "
                       f"age. {She} {'has' if she != 'they' else 'have'} turned to the side (facing left), head and "
                       f"shoulders in frame, {same_place}, as if a friend snapped it a second later. {wear}{NO_POLISH} "
                       f"{NEG_STILL}."),
            "why": "image-to-image from the face lock keeps it one person; the profile helps the model hold the face in "
                   "side angles and over-the-shoulder shots"}
    if kind in ("outfit", "all"):
        out["outfit"] = {
            "step": 3, "model": "nano-banana-edit", "aspect_ratio": "9:16", "ref_resolution": "2K", "image_urls": ["<face lock URL>"],
            "prompt": (f"Headless outfit plate for {name}: the body of the same person as the reference image from the "
                       f"neck down, standing relaxed, front view, cropped below the chin so no face is visible, "
                       f"{same_place}. {wear or 'Everyday clothes for this character. '}Real fabric texture with "
                       f"wrinkles, natural proportions. No readable text or logos on the clothes. {NEG_STILL}."),
            "why": "a headless plate locks wardrobe without adding a second face that can bleed into the video (outfit_ref)"}
    if kind in ("full_body", "sheet"):
        out[kind] = {
            "step": 4, "model": "nano-banana-edit", "aspect_ratio": "9:16" if kind == "full_body" else "16:9",
            "ref_resolution": "2K", "image_urls": ["<face lock URL>"] + (["<outfit plate URL>"] if kind == "sheet" else []),
            "prompt": ((f"Full-body vertical phone photo of the same person as the reference image ({name}), identical "
                        f"face, hair and skin, {same_place}. The friend stepped back to fit {obj} in: head to shoes in "
                        f"frame, standing relaxed. {wear}Real fabric texture, natural proportions. {NO_POLISH} "
                        f"{NEG_STILL}.") if kind == "full_body" else
                       (f"Character reference sheet of the same person ({name}) as the reference images, three panels, "
                        f"each {same_place}: (1) a sharp close-up of the face, front view; (2) the body from the neck "
                        f"down, front view, headless; (3) the body from the neck down, side view, headless. {wear}"
                        f"Identical wardrobe in every panel; the only face on the sheet is panel 1, no other people. "
                        f"{NEG_STILL}.")),
            "why": ("image-to-image from the face lock: same person, same place, same light" if kind == "full_body" else
                    "optional: one combined image when your model takes few refs; body panels stay headless so no "
                    "extra face can bleed into the video")}
    # story-state variants: the take copies the face ref's expression, so a payoff needs its own end-state ref
    st_list = parse_states(states)
    low = bool(LOW_MOMENT.search(moment or ""))   # the moment the member chose for the face lock, not the looks
    auto_end = not st_list and low and kind in ("face_lock", "all", "states")
    if auto_end:
        st_list = [("end", END_STATE)]
    if st_list and kind in ("face_lock", "all", "states"):
        slug = _state_slug(name)
        out["states"] = {
            sn: {"step": 2, "model": "nano-banana-edit", "aspect_ratio": "9:16", "ref_resolution": "2K",
                 "image_urls": ["<face lock URL>"], "moment": mo,
                 "prompt": state_prompt(name, she, her, mo, wear),
                 "save_as": f"refs/{slug}_face_{sn}.png",
                 "why": "image-to-image from the face lock: the same person in another story state. Bind it as the "
                        "face ref in the beats where the character feels this (the take copies the ref's expression)"}
            for sn, mo in st_list}
        out["face_lock"]["save_as"] = f"refs/{slug}_face_start.png" if (low or st_list) and "face_lock" in out \
            else f"refs/{slug}_face.png"
    elif "face_lock" in out:
        out["face_lock"]["save_as"] = f"refs/{_state_slug(name)}_face.png"
    if kind == "states" and not st_list:
        raise ValueError("kind=states needs states=['end: calm, relieved, dry eyes', ...]")
    if not out:
        raise ValueError("kind must be face_lock | profile | outfit | full_body | sheet | states | all")
    notes = []
    if auto_end:
        notes.append(f"the face lock shows {name} in a low moment ({moment}): a take copies its face ref's "
                     "expression, so the happy end would come out teary. An 'end' state ref was added (states.end): "
                     "make it from the face lock and bind it in the payoff / happy beats. Pass states=[...] for "
                     "others (e.g. 'angry: jaw tight, glaring')")
    if nd != desc:
        notes.append(f"role words made neutral for the image model: '{desc}' -> '{nd}'")
    if bump:
        notes.append("'flat stomach / not pregnant' removed (models draw what they read); wardrobe says it positively: "
                     + ward)
    if guessed and "face_lock" in out:
        notes.append("no setting given: the place was guessed from the description; pass setting= with the "
                     "character's own place (3-5 concrete details) for a more believable face")
    return {"character": name, "setting": place, "setting_source": "guessed from the description" if guessed else "given",
            "prompts": out, **({"notes": notes} if notes else {}),
            "state_plan": ({"bind": {sn: f"refs/{_state_slug(name)}_face_{sn}.png" for sn, _ in st_list},
                            "how": "start-state face lock for the conflict beats, each state ref only in the beats "
                                   "where the character feels it (preflight warns when a payoff / happy beat binds a "
                                   "low-moment ref); in build_video_prompt give each character emotion=<this beat's "
                                   "feeling>"} if st_list else None),
            "rules": [CANDID,
                      "Story states: the take copies the face ref's expression (one sad face lock made a happy payoff "
                      "look teary). Make one ref per story state from the face lock (states=[...]) and bind the one "
                      "that matches each beat.",
                      "Face lock first, then the profile and the headless outfit plate (or the full body), all "
                      "image-to-image from the face lock of the SAME person in the same place and light (never a "
                      "fresh text-to-image face).",
                      REF_RES, FACE_BLEED,
                      "Fresh faces per ad; never reuse old ads' people.",
                      "In build_video_prompt pass face_ref (face lock) and outfit_ref (outfit plate) per character so "
                      "each ref gets one scoped job.",
                      "make_image renders a still (dry_run first) with provider hermes, kie or openai; provider=manual "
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
                      "make_image renders a still (dry_run first) with provider hermes, kie, openai or manual."],
            "works_with": WORKS_WITH}


# ---------------------------------------------------------------- phone in hand (green screen take)

PHONE_VIEWS = {
    "over_shoulder": "over-the-shoulder from behind {who}, the shoulder and the side of the head soft in the "
                     "foreground, the phone screen facing the camera and filling the middle of the frame",
    "pov": "first-person view: {who}'s own hands hold the phone in front of the camera at chest height, the screen "
           "facing the camera and filling the middle of the frame",
    "front": "{who} faces the camera holding the phone up at chest height, the screen turned toward the camera",
}


def phone_hold_prompt(name, view="over_shoulder", face_ref=None, outfit_ref=None, room="", room_ref=None,
                      duration=5, model="wan-3.0", wardrobe="", time_of_day="", hand="right"):
    """A take of the character holding a phone with a flat bright-green screen, for phone_composite to key."""
    who = _clean(name).upper() or "SHE"
    v = str(view or "over_shoulder").strip().lower().replace("-", "_").replace(" ", "_")
    if v not in PHONE_VIEWS:
        raise ValueError(f"view must be {' | '.join(PHONE_VIEWS)}")
    chars = [{"name": who, **({"face_ref": face_ref} if face_ref else {}), **({"outfit_ref": outfit_ref} if outfit_ref
                                                                            else {})}]
    lines, attach = _references(chars, room_ref, None, None, room)
    night = bool(re.search(r"\bnight\b|\bevening\b|after dark", f"{room} {time_of_day}", re.I))
    _, ward, _ = no_bump("", wardrobe)
    blocks = [
        "REFERENCES:\n" + ("\n".join("- " + x for x in lines) if lines else "- none attached."),
        "STYLE:\nVertical 9:16, realistic phone-shot video: natural light, flat contrast, a little grain, everything "
        "in focus. One locked shot, no cuts.",
        "SCENE:\n" + f"{who}: look as in the refs" + (f"; wearing {ward}" if ward else "") + ".\n"
        + (f"Where: {_clean(room)}.\n" if room else "")
        + ("Time: night, fully dark outside, windows black, warm lamps on inside." if night else
           "Time: daytime, soft natural daylight."),
        f"SHOTS:\nSHOT 1 (0-{int(duration)}s), {PHONE_VIEWS[v].format(who=who)}. {who} holds a plain modern "
        f"smartphone upright (portrait) in the {hand} hand, thin black bezel, the screen turned squarely toward the "
        "camera and about a third of the frame wide. She holds it steady; her thumb rests on the lower edge of the "
        "screen and gently taps the lower third now and then. The phone barely moves.",
        "RULES:\nThe phone screen is ONE flat, matte, evenly lit, solid bright chroma-key green (#00FF00) from edge "
        "to edge, like a green-screen sticker: no text, no icons, no apps, no keyboard, no notch graphics, no "
        "reflections, no glare, no gradient, no shadows on it. Taps change nothing: the green stays solid the whole "
        "take. The whole screen stays visible with all four corners in frame; only the thumb may overlap its lower "
        "edge, no other fingers on the screen. No talking, no subtitles, no on-screen text, no music. The face and "
        "identity stay the same.",
        "CONTINUITY:\nThe phone keeps its exact shape, size and angle; the camera stays put (a little natural "
        "handheld only). No costume changes.",
    ]
    warns = [] if face_ref else ["no face_ref: pass the character's face lock so it's her hand and hair in frame"]
    return {"character": who, "view": v, "model": model, "duration": int(duration), "kind": "phone_hold",
            "prompt": "\n\n".join(blocks), "references": lines, "attach": attach, "warnings": warns,
            "next": ["render_clip with this prompt + attach (dry_run first; it is one paid take inside your budget)",
                     "download the take, then phone_composite take=<take.mp4> (screen = the phone_insert flow, made "
                     "for you when you pass the page fields) -> the order on her phone"]}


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
              "or move by themselves. Props are held or resting on a surface, never floating.")
GESTURES = (("pointing", r"\bpoint"), ("counting on fingers", r"\bcount"))   # forbidden unless the action has them
MOVES = re.compile(r"\b(stands?|stood|gets? up|rises|walks?|steps?|storms?|leaves|exits?|enters?|comes? in|crosses|"
                   r"sits? down|turns? away|rushes|runs?|paces|moves?|follows?|backs? away|kneels?|lunges?)\b", re.I)
PACKAGING = re.compile(r"\b(pouch|box|package|packaging|gift bag|envelope|wrapping)\b", re.I)
TAIL_S = 1   # seconds held after the last spoken word (the edit needs a breath there; a line on the last frame
#              sounds cut off and a frozen frame over silence is never the fix)
TAIL_RULE = ("After the last line, hold the shot about one more second on the speaker or the listener's reaction "
             "(no words) before the take ends; never end a take on a word.")
DOOR = re.compile(r"\b(?:opens?|opening|swings?\s+open|pulls?\s+open|pushes?\s+open|closes?|closing|shuts?|slams?)\s+"
                  r"(?:the\s+|her\s+|his\s+|their\s+|a\s+)?(?:\w+\s+)?(?:door|gate)s?\b|"
                  r"\b(?:door|gate)\s+(?:opens|swings|closes|slams)\b", re.I)
DOOR_RULE = ("Doors and gates: start the shot with the door already open (or closed) and keep it still; if one must "
             "move, it swings once on its hinges as one solid rigid panel, never bending, sliding or passing through "
             "anyone.")
PACE = {
    "brisk": "Brisk: a real back-and-forth with no dead air; each answer comes right after the last line; after the "
             "final line, about one second of reaction before the take ends.",
    "heavy": "Heavy: open every shot with a silent beat on a face, about one second of silence before each line; "
             "nobody answers right away; let the reactions land.",
    "close": "Natural talking speed, a small breath between lines, no long pauses; after the last line, about one "
             "second of a held look before the take ends.",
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
            emo = _clean(c.get("emotion") or c.get("state") or "")
            add("image", _ref_url(c["face_ref"], f"<{n} face ref URL>"),
                f"Use {{ref}} only for {n}'s face and hair"
                + (" (who they are, not their expression: the expression is in SCENE)" if emo else "")
                + "; ignore its background and clothes.")
        if c.get("outfit_ref"):
            add("image", _ref_url(c["outfit_ref"], f"<{n} outfit plate URL>"),
                f"Use {{ref}} only for {n}'s clothes; ignore its background.")
    for i, pr in enumerate(product_refs or [], 1):
        url, job = (pr.get("url"), pr.get("job")) if isinstance(pr, dict) else (pr, None)
        job = re.sub(r"[:,;.]?\s*(?:its\s+)?exact shape,? colou?r,? (?:and )?finish\.?$", "", _clean(job), flags=re.I)
        add("image", _ref_url(url, f"<product photo {i} URL>"),
            f"Use {{ref}} only for {job or 'the product'}: its exact shape, color and finish.")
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
                 pronunciation=None, mood="", payoff=False, style=None, packaging=""):
    """style: defaults from the member's STYLE.md ({wardrobe, cast_age, settings}) used only where not given.
    packaging: what the product comes in (a brand pack sets it); added when the beat mentions a pouch/box."""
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
    if any(it["kind"] == "vo" and it.get("narrator") for it in items):
        warns.append("this beat has [vo NAME] narration: it is a VO take, build it with build_vo_prompt (Wan speaks the "
                     "narration from the narrator's voice clip, nobody on screen talks)")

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
    if secs > lim["max_s"] or secs > 15:
        cap = min(lim["max_s"], 15)
        acc, cut_at = 0.0, None
        for it in items:
            acc += _line_secs(it["text"]) if it["kind"] == "say" else (1.0 if it["kind"] == "act" and is_event(it["text"]) else 0)
            if acc > cap and it["kind"] == "say":
                cut_at = it
                break
        where = f" before {cut_at['speaker']}: \"{cut_at['text'][:50]}\"" if cut_at else " between two lines"
        warns.append(f"this beat needs ~{secs:.0f}s but {mkey} takes max {lim['max_s']}s (4-15 s holds identity "
                     f"best): split it into {math.ceil(secs / cap)} takes, e.g.{where} (cut on a reaction)")
    elif secs > dur + 1:
        warns.append(f"the lines need ~{secs:.0f}s but the take is {dur}s: raise duration or cut a line")
    max_shots = max(1, math.ceil(dur / 15 * 4))
    if shots and int(shots) > max_shots:
        warns.append(f"{int(shots)} shots in {dur}s is rushed: max ~4 shots per 15 s")

    place = _clean(room or title)
    night = bool(re.search(r"\bnight\b|\bevening\b|after dark", f"{place} {time_of_day} {title}", re.I))
    chars = [dict(c) for c in (characters or [])]
    for c in chars:
        look, ward, bumped = no_bump(c.get("look", ""), c.get("wardrobe", ""))
        if bumped:
            c["look"], c["wardrobe"] = look, ward
            warns.append(f"{_clean(c.get('name')).upper()}: 'flat stomach / not pregnant' removed (models draw what "
                         f"they read); wardrobe now: {ward}")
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
    if (payoff or set(b["tags"]) & {"payoff", "happy", "end"}) and face_chars and \
            not any(c.get("emotion") or c.get("state") for c in chars):
        warns.append("payoff beat: give each character emotion=<what they feel now> and bind their end-state face ref "
                     "(build_character_prompt states=[...]); a face ref made in the story's low moment makes the "
                     "payoff look sad")
    if insert and not (product_refs or attach["image_urls"]):
        warns.append("insert without real product photos: pass product_refs (AI can't render small product text)")

    blocks = []
    blocks.append("REFERENCES:\n" + ("\n".join("- " + x for x in ref_lines) if ref_lines else "- none attached."))

    # STYLE
    style = STYLE_INSERT if insert else (STYLE_CLOSE if is_close else STYLE_TALK)
    if style is STYLE_TALK and len(present) <= 1:   # one person: no two-shot, no reverses
        style = style.replace("establish on a two-shot or medium wide, then tight singles, then reverses. People talk "
                              "to each other, not to the lens.", "a medium single, then closer. Talking to someone "
                              "off screen, not to the lens.")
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
        emo = _clean(c.get("emotion") or c.get("state") or "")
        if emo:
            bits.append(f"in this beat {n} feels: {emo.rstrip('.')} (it shows on the face the whole take)")
        scene.append("; ".join(bits) + ".")
    beat_txt = " ".join(it["text"] for it in items) + " " + title
    if PACKAGING.search(beat_txt):
        if _clean(packaging):
            scene.append(f"Packaging: {_clean(packaging).rstrip('.')} (exactly this, whatever the lines call it).")
        else:
            warns.append("the beat mentions packaging (pouch/box): pass packaging='what it really looks like' or a "
                         "product_ref of it, or the model invents one")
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
        # one shot per speaker turn: consecutive lines of one speaker share a shot, two speakers never do
        groups = []
        for i, u in enumerate(units):
            who = u["line"].get("speaker") or "VO"
            if groups and groups[-1][0] == who:
                groups[-1][1].append(i)
            else:
                groups.append((who, [i]))
        tail = list(units[-1]["after"])            # actions after the last line: their own silent reaction shot
        if len(groups) + bool(tail) > max_shots:
            warns.append(f"{len(groups)} speaker turns{' + a reaction' if tail else ''} in {dur}s is more than ~4 "
                         "shots per 15 s: split the beat into two takes")
        weights = [sum(_line_secs(units[i]["line"]["text"]) + (1 if heavy else 0) +
                       sum(1 for a in units[i]["acts"] if is_event(a)) for i in g) for _, g in groups]
        if tail:
            weights.append(max(1.5, 1.2 * len(tail)))
        elif weights:
            weights[-1] += TAIL_S   # the last line's shot keeps ~1 s after the words (TAIL_RULE)
        times = _timings(weights, dur)
        others = lambda who: [n for n in present if n != who]  # noqa: E731
        solo = len(present) <= 1
        for si, ((first, g), (t0, t1)) in enumerate(zip(groups, times), 1):
            first = None if first == "VO" else first
            lis = next((o for o in others(first) if o in named), (others(first) or [None])[0])
            if solo:
                frame = f"tight single on {first}" if si == len(groups) and si > 1 else f"medium single on {first or 'the speaker'}"
            elif si == len(groups) and si > 1:
                frame = f"tight single on {first}" if first else "tight single on the listener"
            elif si == 1 and len(groups) > 1:
                frame = ((f"medium wide, all {len(present)} in frame" if len(present) >= 3 else "two-shot")
                         + (f", {first} speaks" if first else ""))
            elif si == 1:
                frame = f"medium shot on {first}" + (f", {lis} in frame listening" if lis else "")
            else:
                frame = (f"single on {first} over {lis}'s shoulder" if lis else f"single on {first}") if first \
                    else "reaction single"
            parts = []
            if heavy:
                parts.append(f"Open on a silent beat on {first + chr(39) + 's' if first else 'the listener' + chr(39) + 's'} face.")
            for j, i in enumerate(g):
                u = units[i]
                lead = " ".join(_clean(a) for a in u["acts"])
                if heavy and j:
                    lead = (lead + " " if lead else "") + "A beat of silence."
                parts.append((lead + " " if lead else "") + _say(u["line"], pronunciation))
            shot_lines.append(f"SHOT {si} ({t0}-{t1}s), {frame}: " + " ".join(parts))
        if tail:
            t0, t1 = times[-1]
            txt = " ".join(_clean(a) for a in tail)
            actors = [n for n in present if re.search(rf"\b{re.escape(n)}\b", txt, re.I)]
            last = units[-1]["line"].get("speaker")
            who = " and ".join(actors) or next((o for o in others(last) if o), None) or last or "the listener"
            shot_lines.append(f"SHOT {len(groups) + 1} ({t0}-{t1}s), silent reaction on {who}: {txt} Nobody speaks.")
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
    if not insert:
        rules += " " + TAIL_RULE
        if any(c.get("emotion") or c.get("state") for c in chars):
            rules += (" Facial expressions follow the SCENE notes for this beat, never the mood of the reference "
                      "photos.")
    blocks.append("RULES:\n" + rules)

    # CONTINUITY
    cont = CONTINUITY
    act_txt = " ".join(a["text"] for a in acts)
    if DOOR.search(act_txt + " " + title):
        cont += " " + DOOR_RULE
        warns.append("a door opens or closes in this beat: AI video breaks door swings (the panel bends, slides or "
                     "opens through people). Best: start the shot with the door already open and cut on the action; "
                     "the prompt now says so (CONTINUITY). In review, step through it frame by frame")
    banned = [g for g, rx in GESTURES if not re.search(rx, act_txt, re.I)]
    if not insert:
        cont += " Hands stay calm: one small gesture per shot" + (", no " + ", no ".join(banned) if banned else "") + "."
        seats = "; ".join(f"{_clean(c.get('name')).upper()} {_clean(c['position'])}" for c in chars if c.get("position"))
        if MOVES.search(act_txt):
            cont += (" Everyone starts in these positions" + (f" ({seats})" if seats else "") +
                     " and only moves when the action says so; otherwise they stay put.")
        else:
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
            "next": ("edit the prompt if needed, then render_clip with dry_run=true to see the final prompt, the cost "
                     "and the preflight warnings (ref order, voices, faces, product, night windows)")}


# ---------------------------------------------------------------- VO takes
# A VO take = ONE Wan 3.0 take (720p, ~15 s, up to ~27 s worked) that renders the b-roll shots AND speaks the narration
# in the narrator's own voice from their voice clip (Audio1). Format of the takes that shipped: header, REFERENCES
# (Image1 room, ImageN character sheets, product; Audio1 voice), timed SHOTS, NARRATION, AUDIO + hard-cut rules.

VO_MAX_SHOTS = 5
VO_SOFT_MAX = 15      # holds identity best; longer worked up to ~27 s
VO_HARD_MAX = 27
VO_MOUTHS = "nobody on screen speaks and no visible mouth moves (faces in profile, turned away, or listening with lips closed)"
VO_TAIL = ("Do not add any captions, subtitles or floating on-screen text. HARD CUTS only between the numbered shots, "
           "each shot one steady handheld framing.")


def _vo_shots(acts, dur, max_shots):
    """One shot per action line, timed evenly over the take; extra lines fold into the last shot."""
    acts = [_clean(a).rstrip() for a in acts if _clean(a)]
    folded = False
    if len(acts) > max_shots:
        acts = acts[:max_shots - 1] + [" Then ".join(acts[max_shots - 1:])]
        folded = True
    times = _timings([1] * len(acts), dur)
    return [f"Shot {i} ({t0}-{t1}s): {a if a.endswith('.') else a + '.'}"
            for i, (a, (t0, t1)) in enumerate(zip(acts, times), 1)], folded


def vo_prompt(beat_text, characters=None, narrator="", room="", room_ref=None, product_refs=None, time_of_day="",
              moment="", duration=None, flashback=False, model=None, provider="wan", sound="", extra="",
              voice_ref=None):
    """Prompt for a VO take from ONE script beat with `[vo NAME]` lines (or VO: lines + narrator=).
    provider=wan (default): Wan speaks the narration from the narrator's voice clip (Audio1).
    provider=elevenlabs: the same b-roll take renders with room tone only; ElevenLabs reads the lines in the edit."""
    from .engine.scriptfmt import VO_WPS, VO_WPS_MAX, vo_lines, vo_seconds
    prov = str(provider or "wan").strip().lower()
    if prov not in ("wan", "elevenlabs"):
        raise ValueError("provider must be wan (default: the take speaks the narration) or elevenlabs")
    text = beat_text if re.search(r"^\s*(#+\s*)?BEAT\b", beat_text or "", re.I | re.M) else "BEAT 1: \n" + (beat_text or "")
    _, beats = parse_script(text)
    if not beats or not beats[0]["items"]:
        raise ValueError("beat_text has no lines: paste one BEAT block with `[vo NAME] line` narration")
    b = beats[0]
    named = vo_lines(b)
    lines = named or [it for it in b["items"] if it["kind"] == "vo"]
    if not lines:
        raise ValueError("no narration in this beat: write it as `[vo NAME] the line` (NAME narrates off screen)")
    who = _clean(narrator).upper() or next((it["narrator"] for it in named), "")
    if not who:
        raise ValueError("whose voice? write `[vo NAME] line` or pass narrator=NAME")
    others = sorted({it["narrator"] for it in named} - {who})
    warns = []
    if others:
        warns.append(f"one narrator per VO take ({who}); lines by {', '.join(others)} need their own VO take")
        lines = [it for it in lines if it.get("narrator", who) == who]
    if any(it["kind"] == "say" for it in b["items"]):
        warns.append("this beat also has dialogue: a VO take has nobody speaking on screen; put dialogue in its own "
                     "take (build_video_prompt)")
    said = " ".join(_clean(it["text"]) for it in lines)
    words = len(said.split())
    need = vo_seconds(words)
    mkey = (prices.model_key(model) or str(model).strip()) if model else "wan-3.0"
    lim = prices.KIE_VIDEO.get(mkey, {"min_s": 2, "max_s": 30})
    cap = min(lim["max_s"], VO_HARD_MAX)
    forced = next((int(t[:-1]) for t in b["tags"] if t.endswith("s") and t[:-1].isdigit()), None)
    dur = int(duration or forced or min(cap, max(4, lim["min_s"], math.ceil(need))))
    if dur > lim["max_s"]:
        raise ValueError(f"{mkey} takes max {lim['max_s']} s: split the narration into two VO beats")
    if need > cap:
        warns.append(f"the narration ({words} words) needs ~{need:.0f}s at {VO_WPS} words/s: more than one take "
                     f"(max ~{cap}s). Split it into two VO beats at a sentence end, or cut words")
    elif words > dur * VO_WPS_MAX:
        warns.append(f"the narration is {words} words: at {VO_WPS}-{VO_WPS_MAX} words/s it needs ~{need:.0f}s but the "
                     f"take is {dur}s, so it would be rushed: raise duration to {math.ceil(need)} or cut words")
    if dur > VO_SOFT_MAX:
        warns.append(f"{dur}s VO take: ~{VO_SOFT_MAX} s holds faces best (up to ~{VO_HARD_MAX} s worked); split it if "
                     "faces drift (narration length itself is fine: long VO held viewers)")

    chars = [dict(c) for c in (characters or [])]
    for c in chars:
        c["_n"] = _clean(c.get("name")).upper()
    narr = next((c for c in chars if c["_n"] == who), {})
    she, her = _pron(who, f"{narr.get('look', '')} {narr.get('description', '')}")

    # REFERENCES (attach order = the numbers)
    imgs, auds, refs = [], [], []
    if room_ref:
        imgs.append(_ref_url(room_ref, "<room plate URL>"))
        refs.append(f"Image{len(imgs)} = {_clean(room) or 'the room'} (keep it exactly).")
    elif room:
        warns.append("no room_ref: pass the room master/plate (build_room_prompt) so the place holds across shots")
    for c in chars:
        sheet = c.get("sheet_ref") or c.get("face_ref")
        bits = ", ".join(x for x in (_clean(c.get("age")), _clean(c.get("look")), _clean(c.get("wardrobe"))) if x)
        cs, ch = _pron(c["_n"], f"{c.get('look', '')} {c.get('description', '')}")
        if sheet:
            imgs.append(_ref_url(sheet, f"<{c['_n']} character sheet URL>"))
            refs.append(f"Image{len(imgs)} = {c['_n']}{f' ({bits})' if bits else ''}; keep {ch} face, hair and clothes "
                        "identical.")
        else:
            warns.append(f"no sheet/face ref for {c['_n']}: any face in any ref can bleed onto them; pass sheet_ref "
                         "(or face_ref)")
        if c.get("outfit_ref"):
            imgs.append(_ref_url(c["outfit_ref"], f"<{c['_n']} outfit plate URL>"))
            refs.append(f"Image{len(imgs)} = {c['_n']}'s clothes (exactly these).")
    for i, pr in enumerate(product_refs or [], 1):
        url, job = (pr.get("url"), pr.get("job")) if isinstance(pr, dict) else (pr, None)
        imgs.append(_ref_url(url, f"<product photo {i} URL>"))
        refs.append(f"Image{len(imgs)} = {_clean(job) or 'the product'} (exact detail).")
    ready = True
    if prov == "wan":
        vref = voice_ref or narr.get("voice_ref")
        if not vref:
            ready = False
            warns.append(f"NO VOICE CLIP for {who}: a VO take speaks in {who}'s voice only from a clean voice clip. "
                         f"Make one first with voice_clip from a dialogue take of {who} (6-9 s of calm lines, not "
                         f"crying), then pass it as voice_ref. Without it Wan invents a voice that won't match "
                         f"{who} on screen")
        auds.append(_ref_url(vref, f"<{who} voice clip (6-9 s, calm) from voice_clip>"))
        refs.append(f"Audio{len(auds)} = {who.title()}'s voice for the narration.")

    acts = [it["text"] for it in b["items"] if it["kind"] == "act"]
    for it in b["items"]:
        if it["kind"] == "card":
            warns.append(f'text card "{it["text"]}": add it in the edit, never ask the video model for text')
    max_shots = min(VO_MAX_SHOTS, max(1, math.ceil(dur / 15 * 4)))
    if not acts:
        acts = [f"{who} in {_clean(room) or 'the room'}, seen from the side, quiet and still, mouth closed"]
        warns.append("no action lines: write 2-4 visual moments that illustrate the narration (one per shot)")
    shot_lines, folded = _vo_shots(acts, dur, max_shots)
    if folded:
        warns.append(f"more than {max_shots} action lines in {dur}s: the extra ones were folded into the last shot "
                     "(max ~4-5 shots per take); trim them or split the beat")

    when = _clean(time_of_day)
    hdr = (f"A {dur}-second vertical 9:16 photorealistic video, iPhone drama footage"
           + (f", {when}" if when else "") + (f", {_clean(moment)}" if moment else "")
           + ", a real moment, not an advertisement.")
    if flashback:
        hdr += " A memory: slightly softer and warmer, still photorealistic."
    blocks = [hdr, "REFERENCES: " + (" ".join(refs) if refs else "none attached."), "SHOTS:\n" + "\n".join(shot_lines)]
    bed = _clean(sound).rstrip(".") or "quiet room tone"
    if prov == "wan":
        blocks.append(f"NARRATION, {who} (voiceover narration, calm, quiet, not on screen); {VO_MOUTHS}:\n\"{said}\"")
        blocks.append(f"AUDIO: {bed}, {her} narration only, no music. {VO_TAIL}")
    else:
        blocks.append(f"Nobody speaks: no voices, no narration; {VO_MOUTHS}.")
        blocks.append(f"AUDIO: {bed} only, no voices, no music. {VO_TAIL}")
    if extra:
        blocks.append(_clean(extra))
    prompt = "\n\n".join(blocks)
    silent = "\n\n".join(blocks[:3] + [f"Nobody speaks: no voices, no narration; {VO_MOUTHS}.",
                                       f"AUDIO: {bed} only, no voices, no music. {VO_TAIL}"])
    s_imgs = list(imgs)
    attach = {"image_urls": imgs, "audio_urls": auds, "video_urls": []}
    rc = {"model": mkey, "duration": dur, "resolution": "720p", "image_urls": imgs, "audio_urls": auds,
          "pad_ref_video": False}
    nxt = ("render_clip with these args and dry_run=true (check the plan and cost), then live inside the Stop 1 budget"
           if ready else f"make {who}'s voice clip first (voice_clip from a dialogue take), pass voice_ref, rebuild")
    if prov == "elevenlabs":
        nxt = (f"render_clip the b-roll (dry_run first), then voiceover provider=elevenlabs name={who} "
               f"text=<the narration> (voice_clone {who} once first), and lay it in the EDL `vo` track")
    return {"beat": b["name"], "kind": "vo", "provider": prov, "narrator": who, "model": mkey, "resolution": "720p",
            "duration": dur, "words": words, "narration": said, "est_narration_s": round(words / VO_WPS, 1),
            "timing": f"{VO_WPS}-{VO_WPS_MAX} words/s + ~{1.5} s breathing room", "prompt": prompt,
            "references": refs, "attach": attach, "render_clip": rc, "ready": ready, "warnings": warns,
            "silent_companion": {"prompt": silent, "render_clip": {**rc, "image_urls": s_imgs, "audio_urls": [],
                                                                    "audio": False},
                                 "use": ("same shots with no words and no sound (audio off): for shots that must "
                                         "play without narration, or to lay the VO take's narration over in the edit")},
            "attach_note": ("pass attach.image_urls / audio_urls to render_clip in exactly this order so Image1/Audio1 "
                            "match the REFERENCES line"),
            "next": nxt}
