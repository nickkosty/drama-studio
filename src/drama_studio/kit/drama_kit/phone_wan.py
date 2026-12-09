"""Phone order insert rendered on Wan 3.0: the character's own hand, the phone and the REAL screen rendered together.

Why: a green-screen take with the screen keyed in afterwards (phone_composite) ships 2D pixels over 3D footage, and
it reads fake (the screen never picks up the room light, the finger never really touches it). What works: give Wan
the real screen as references so it renders hand + phone + screen in one take, and tell it to copy them exactly.

  1. screens   the real product page (a brand pack's page or the generic one) as a flat PNG via headless Chrome:
               the final state (option picked, name typed, no caret). Optional cart screen for a product -> cart take.
  2. prompt    DEFAULT (r2v, no green screen): Wan 3.0 reference-to-video with the SCENE reference (a frame of the
               neighbouring take, or the room ref: her sleeve, the room, the light) + the flat screen PNG(s), a
               PHONE_SCREEN paragraph naming every UI element on the screen, "Do not invent any other website", ONE
               tap, silent, 720p, <= 5 s. Wan renders the screen and its text well when the screen refs are sharp and
               flat; no green-screen still, no keying (the member asked for exactly this: it reads real).
  Any screen (screen_flow): a social post with comments popping in, a text thread, a notification: pass the flat
  screens in order (screen 1 -> screen 2 -> ...) and Wan changes the screen from one reference to the next.
  Fallback only (when r2v garbles the text twice): a start-frame still of her hand holding a solid-green phone
  (still_prompt), the flat screen keyed into it (composite_still), then i2v with that composite as the first frame.

Rules: <= 5 s on screen; never AI-upscale the insert (splice it with a plain lanczos scale); never let a model invent
a screen from scratch; no price unless the page has a real one.

product_screen(page, png)  cart_screen(page, png)  screen_elements(page)  still_prompt(...)
composite_still(green, screen, out)  wan_prompt(...)  request(...)
"""
import json, pathlib, shutil, tempfile
from . import media
from . import phone_insert as pi

KIE_MODEL = "wan/3-0-video"
MODEL = "wan-3.0"
RESOLUTION = "720p"
MAX_SECS = 5                 # a phone order stays on screen 5 s at most
REF_IN_HAND = "phone in hand product page"
REF_SCREEN = "phone screen product page"
REF_CART = "phone screen cart"
REF_SCENE = "the scene (room, light, her sleeve and hands)"
MODES = ("r2v", "i2v")


# ---------------------------------------------------------------- 1. screens (flat PNGs, real pages)

def final_page(page):
    """The product page in its final state: the option picked, the text fully typed, no caret, no animation."""
    p = dict(page or {})
    p["caret"] = False
    return p


def product_screen(page, png, chrome=None):
    """Flat product page PNG (390x844 CSS px at 3x) of the final state. Raises pi.NoChrome without a browser."""
    return pi.render_page(pi.page_html(**final_page(page)), png, chrome)


def _cart_info(page, qty):
    e = page.get("extra") or {}
    photo = pi.picked_photo(page.get("options"), page.get("photos"), page.get("photo"))
    return {"accent": page.get("accent") or "#1d1d1f", "brand": page.get("brand") or "", "logo": page.get("logo"),
            "product": page.get("product") or "", "badge": page.get("badge") or "", "price": page.get("price"),
            "field_label": page.get("cart_label") or e.get("cart_label") or "Name", "text": page.get("text") or "",
            "qty": max(1, int(qty or page.get("qty") or 1)), "opts": list(pi._pairs(page.get("options"))),
            "photo": photo, "ship_note": page.get("sub") or ""}


def cart_html(page, qty=None):
    """Full-screen cart (status bar + the cart drawer at phone size), same accent as the page."""
    from . import phone_flow as pf
    s = _cart_info(page, qty)
    return pf.drawer_html(s, pi.VIEW_W, pi.VIEW_H - 54).replace(
        "<body>", "<body>" + pf._status_bar(), 1)


def cart_screen(page, png, qty=None, chrome=None):
    return pi.render_page(cart_html(page, qty), png, chrome)


# ---------------------------------------------------------------- the screen, in words (for the prompt)

def _q(s):
    return "'" + str(s).replace("'", "\u2019") + "'"


def screen_elements(page, qty=None):
    """Every UI element on the product page, top to bottom, as short phrases the prompt names one by one. Built
    from the same values the page was rendered from, so the words match the pixels."""
    p = page or {}
    tpl = p.get("template") or pi.GENERIC_TEMPLATE
    out = ["the iOS status bar at the top"]
    brand = str(p.get("brand") or "").strip()
    if p.get("logo"):
        out.append(f"the {brand + ' ' if brand else ''}logo in the header")
    elif brand:
        out.append(f"the brand name {_q(brand)} in the header")
    photo = pi.picked_photo(p.get("options"), p.get("photos"), p.get("photo"))
    if photo and ("{{photo_html}}" in tpl or "{{photo_src}}" in tpl):
        out.append("the product photo from the references")
    if p.get("note") and ("{{note_html}}" in tpl or "{{stars_html}}" in tpl or "{{note}}" in tpl):
        out.append(("five stars and " if "{{stars_html}}" in tpl else "") + _q(p["note"]))
    if p.get("product"):
        out.append(f"the product name {_q(p['product'])}")
    if p.get("price") not in (None, ""):
        out.append(f"the price {_q(p['price'])}")
    if p.get("badge"):
        out.append(f"a {_q(p['badge'])} pill")
    choices = p.get("choices") or {}
    picked = {str(k).strip().lower(): str(v) for k, v in pi._pairs(p.get("options"))}
    for g, vals in choices.items():
        sel = picked.get(str(g).lower(), str(vals[0]) if vals else "")
        if sel:
            out.append(f"{_q(str(g) + ': ' + sel)} with the {_q(sel)} option selected"
                       + (f" among {', '.join(_q(v) for v in vals)}" if len(vals) > 1 else ""))
    seen = {str(g).lower() for g in choices}
    for k, v in pi._pairs(p.get("options")):
        if str(k).strip().lower() not in seen:
            out.append(f"the row {_q(str(k) + ': ' + str(v))}")
    text = str(p.get("text") or "")
    label = str(p.get("field_label") or "").strip()
    if text:
        out.append((f"the {_q(label)} field" if label else "the text field") + f" reading {_q(text)}")
    if text and "{{morse" in tpl and pi.morse(text):
        out.append(f"the Morse code line for {_q(text)} under it ({pi.morse(text)})")
    q = int(qty or p.get("qty") or 0)
    if q > 1 and "{{qty_html}}" in tpl:
        out.append(f"Quantity {q}")
    out.append(f"the {_q(p.get('button') or 'Add to Cart')} button")
    if p.get("sub"):
        out.append(f"{_q(p['sub'])} under the button")
    return out


def cart_elements(page, qty=None):
    s = _cart_info(page, qty)
    out = [f"{_q('Your cart (' + str(s['qty']) + ')')} at the top", f"one row: the product photo, {_q(s['product'])}"]
    out += [_q(f"{k}: {v}") for k, v in s["opts"]]
    if s["text"]:
        out.append(_q(f"{s['field_label']}: {s['text']}"))
    if s.get("price"):
        out.append(f"the price {_q(s['price'])}")
    out.append(_q("\u00d7 " + str(s["qty"])))
    if s["badge"]:
        out.append(f"the green {_q(s['badge'])} bar")
    if s["ship_note"]:
        out.append(_q(s["ship_note"]))
    out.append(f"the {_q('Checkout')} button at the bottom")
    return out


# ---------------------------------------------------------------- 2. the start-frame still prompt

def hand_desc(name="", hand="", wardrobe=""):
    """'a 40-year-old woman's hands, oatmeal cardigan cuff, short unpainted nails, thin gold band' (the member's), or
    a fallback from the name + wardrobe."""
    if str(hand or "").strip():
        return str(hand).strip()
    who = f"{name}'s" if str(name or "").strip() else "her"
    return f"{who} own hands" + (f", the sleeve cuff of her {str(wardrobe).strip()}" if str(wardrobe or "").strip()
                                  else "") + ", natural nails"


def still_prompt(name="", hand="", wardrobe="", room="", room_ref=False, face_ref=False, time_of_day=""):
    """Prompt for the green-screen start frame (an image, not a video). ref1 = the room still, ref2 = the face lock."""
    who = hand_desc(name, hand, wardrobe)
    refs = []
    if room_ref:
        refs.append("the room")
    if face_ref:
        refs.append(f"{name or 'the character'} (same skin tone, sleeve and jewelry)")
    reftxt = ("References: " + "; ".join(f"ref{i + 1} = {r}" for i, r in enumerate(refs)) + ". ") if refs else ""
    if face_ref:
        who += f" (this is {name or 'the character'}: same skin and sleeve as ref{len(refs)}; her face is NOT in frame)"
    where = (f"the room from ref1{' (' + room.strip() + ')' if str(room or '').strip() else ''}" if room_ref else
             (str(room).strip() if str(room or "").strip() else "her own lived-in room"))
    ctx = f"{room} {time_of_day}".lower()
    night = any(w in ctx for w in ("night", "evening", "after dark"))
    light = ("its warm lamps on (windows dark), their light" if night else
             "its own practical light" if any(w in ctx for w in ("lamp", "dark", "dim")) else "its real light")
    return (reftxt + "Vertical 9:16 photorealistic iPhone photo, over-the-shoulder close-up from just behind and "
            f"above her shoulder on {who}: the left hand holds a modern black iPhone at chest height, the right index "
            "finger hovering just above the lower half of the screen. The phone is large in frame, filling roughly the "
            "middle 55-60% of the image, held almost flat-on to the camera with a very slight natural tilt. The phone "
            "SCREEN is a perfectly uniform flat pure green (#00FF00) with no reflections, no glare, no UI, edge to edge "
            "inside a thin black bezel; no finger, thumb or object covers any part of the screen. Background: "
            f"{where}, softly out of focus (same walls, furniture and practical lights), {light} falling on the hands "
            "and the phone's edge. Natural skin texture, real knuckle creases, unposed grip, slightly imperfect "
            "handheld framing; looks like a frame from a real phone video, not a stock photo or an ad.")


# ---------------------------------------------------------------- 3. composite the screen into the still

def composite_still(green, screen, out, corners=None):
    """Key the still's green screen (found automatically, or corners [[x,y] tl, tr, br, bl] in still pixels) and warp
    the flat screen PNG into it at the still's own size (plain lanczos, no AI). Returns {out, corners, size, key}."""
    src = pathlib.Path(green)
    if not src.is_file():
        raise ValueError(f"green still not found: {green}")
    out = pathlib.Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    vi = media.video_info(src)
    W, H = int(vi["w"]) // 2 * 2, int(vi["h"]) // 2 * 2
    work = pathlib.Path(tempfile.mkdtemp(prefix="ds-wan-"))
    try:
        plate = work / "plate.png"
        media.ffmpeg("-i", str(src), "-frames:v", "1", "-vf", f"crop={W}:{H}:0:0,format=rgb24", str(plate))
        if corners:
            if len(corners) != 4:
                raise ValueError("corners must be 4 points: top-left, top-right, bottom-right, bottom-left")
            quad = [[float(x), float(y)] for x, y in corners]
            _, key = pi.green_quad(plate, W, H)
        else:
            quad, key = pi.green_quad(plate, W, H)
        keyed = pi.key_plate(plate, quad, key, W, work / "keyed.png")
        (tl, tr, br, bl) = quad
        fc = (f"[1:v]scale={W}:{H}:flags=lanczos,setsar=1,format=rgba,"
              f"perspective=x0={tl[0]:.1f}:y0={tl[1]:.1f}:x1={tr[0]:.1f}:y1={tr[1]:.1f}:x2={bl[0]:.1f}:"
              f"y2={bl[1]:.1f}:x3={br[0]:.1f}:y3={br[1]:.1f}:sense=destination:interpolation=linear,"
              "colorchannelmixer=rr=0.96:gg=0.96:bb=0.96[warp];[warp][0:v]overlay=format=auto,format=rgb24[v]")
        media.ffmpeg("-i", str(keyed), "-i", str(screen), "-filter_complex", fc, "-map", "[v]", "-frames:v", "1",
                     str(out))
        if not out.is_file():
            raise media.MediaError("composite failed")
        return {"out": str(out), "corners": [[round(x, 1), round(y, 1)] for x, y in quad], "size": f"{W}x{H}",
                "key_color": key}
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------- 4. the Wan prompt + request

def default_action(name, button, secs, cart):
    who = f"{name}'s" if str(name or "").strip() else "her"
    t = secs * (0.55 if cart else 0.6)
    a = (f"the screen holds still for a moment so every word on it reads, then at about {t:.1f}s {who} right index "
         f"finger taps the {_q(button or 'Add to Cart')} button once")
    return a + (" and the screen switches to the cart exactly like the 'phone screen cart' reference." if cart else
                "; the finger lifts and the page stays exactly the same.")


def wan_prompt(*, secs, elements, hand, mode="r2v", ref_names=None, cart_elements_=None, price=None, action="",
               room="", name="", button="Add to Cart"):
    """The Wan 3.0 prompt: references, PHONE_SCREEN (every UI element + 'Do not invent any other website'), ONE
    continuous shot with one tap, silent."""
    if mode not in MODES:
        raise ValueError(f"mode must be {' | '.join(MODES)}")
    ref_names = ref_names or [REF_SCENE, REF_SCREEN]
    cart = bool(cart_elements_)
    frame_ref = REF_IN_HAND if REF_IN_HAND in ref_names else REF_SCENE
    if mode == "r2v":
        keep = (f"Keep the hand, sleeve, phone and room identical to the '{REF_IN_HAND}' reference" if frame_ref ==
                REF_IN_HAND else f"Keep the room, the light, her sleeve and skin from the '{REF_SCENE}' reference")
        refs = (f"REFERENCES: {'; '.join(f'Image{i + 1} = {n}' for i, n in enumerate(ref_names))}. {keep}; the "
                f"phone screen shows the '{REF_SCREEN}' reference, copied letter for letter (it is a flat screenshot: "
                "put it on the phone's screen, sharp and readable).")
        like = f"exactly like the '{REF_SCREEN}' reference"
    else:
        refs = (f"FIRST FRAME: the '{REF_IN_HAND}' still. Keep the hand, sleeve, phone, screen and room exactly as in "
                "the first frame.")
        like = "exactly like the first frame"
    screen = f"the real product page {like}: " + ", ".join(elements)
    if cart:
        screen += "; after the tap it changes to the cart exactly like the 'phone screen cart' reference: " + \
                  ", ".join(cart_elements_)
    prices = (f"The only price is {_q(price)}, exactly as on the reference." if price not in (None, "") else
              "No prices anywhere.")
    act = (action or default_action(name, button, secs, cart)).strip()
    where = (str(room).strip() if str(room or "").strip() else "the room from the reference") + ", softly blurred"
    return (f"{int(secs)}-second vertical 9:16 photorealistic video. iPhone UGC style, a real moment filmed on a phone, "
            "natural practical light, not an advertisement.\n\n"
            f"{refs}\n\n"
            "PHONE_SCREEN: Do not add any captions, subtitles or floating on-screen text. The phone screen is SHARP, "
            f"bright and clearly visible the whole shot and shows {screen}. {prices} "
            "Do not invent any other website, app, text or layout. No other phones or screens appear.\n\n"
            f"SHOTS: ONE continuous over-the-shoulder close-up "
            f"{('framed like the ' + repr(frame_ref) + ' reference') if mode == 'r2v' else 'framed exactly like the first frame'}"
            f", on {hand}: the left hand holds the phone at chest "
            f"height, large in frame, almost flat-on to the camera; {act} Slight natural handheld movement, {where}, "
            "the room's light on the fingers and the phone's edge.\n"
            "EDITING: one single continuous shot, no cuts, no dissolves, no zooms, no camera orbiting; the phone never "
            "leaves the frame and stays the same size.\n\n"
            "AUDIO: Silent shot: no speech at all, only soft room sound and a faint tap.")


def request(*, secs, mode, refs=None, first_frame=None):
    """The Kie createTask body (local paths; render_clip uploads them at the live run). Silent, 720P, 9:16."""
    inp = {"prompt": "<prompt.txt>", "duration": int(secs), "aspect_ratio": "9:16", "resolution": "720P",
           "audio": False}
    if mode == "r2v":
        inp["reference_image_urls"] = [str(p) for p in (refs or [])]
    else:
        inp["first_frame_url"] = str(first_frame)
    return {"model": KIE_MODEL, "input": inp}


def check_secs(secs, min_s=2):
    s = int(secs)
    if s > MAX_SECS:
        raise ValueError(f"secs {s}: a phone order stays <= {MAX_SECS} s on screen (one tap, trim in the edit)")
    if s < min_s:
        raise ValueError(f"secs {s}: Wan 3.0 takes are at least {min_s} s")
    return s


def build(outdir, page, *, name="", hand="", wardrobe="", room="", room_ref="", face_ref="", time_of_day="",
          green=None, corners=None, screen=None, cart_screen_png=None, cart=False, qty=None, secs=MAX_SECS,
          mode="r2v", action="", elements=None, chrome=None, scene=""):
    """Everything local (free): screens, still prompt, composite (when the green still exists), prompt.txt +
    request.json. Returns a dict; the render is render_clip's job (budget, ledger, upload)."""
    secs = check_secs(secs)
    if mode not in MODES:
        raise ValueError(f"mode must be {' | '.join(MODES)}")
    d = pathlib.Path(outdir).expanduser().resolve()
    d.mkdir(parents=True, exist_ok=True)
    page = final_page(page)
    notes = []
    scr = d / "screen-product.png"
    if screen:
        if not pathlib.Path(screen).is_file():
            raise ValueError(f"screen not found: {screen}")
        if pathlib.Path(screen).resolve() != scr:
            shutil.copyfile(screen, scr)
        notes.append("product screen: your PNG")
    else:
        product_screen(page, scr, chrome)
        (d / "screen-product.html").write_text(pi.page_html(**page), encoding="utf-8")
        notes.append("product screen rendered with headless Chrome from the real page")
    cart_png = None
    if cart:
        cart_png = d / "screen-cart.png"
        if cart_screen_png:
            shutil.copyfile(cart_screen_png, cart_png)
        else:
            cart_screen(page, cart_png, qty, chrome)
    els = list(elements) if elements else screen_elements(page, qty)
    cels = cart_elements(page, qty) if cart else None
    hand_txt = hand_desc(name, hand, wardrobe)
    sp = still_prompt(name, hand, wardrobe, room, bool(room_ref), bool(face_ref), time_of_day)
    (d / "still_prompt.txt").write_text(sp, encoding="utf-8")
    green_p = pathlib.Path(green).expanduser().resolve() if green else d / "hand-green.png"
    in_hand = d / "in-hand-product.png"
    comp = None
    if green_p.is_file() and (green or mode == "i2v"):
        comp = composite_still(green_p, scr, in_hand, corners)
    if mode == "r2v":
        if comp:   # the member passed a green still: keep the old two-ref path
            refs = [(in_hand, REF_IN_HAND), (scr, REF_SCREEN)]
        else:      # default: the scene ref + the flat screen; Wan renders the screen (no green screen, no keying)
            refs = ([(scene or room_ref, REF_SCENE)] if (scene or room_ref) else []) + [(scr, REF_SCREEN)]
            notes.append("r2v with the scene ref + the flat screen (no green-screen still needed)")
            if not (scene or room_ref):
                notes.append("no scene ref: pass scene=<a frame of the neighbouring take> (or room_ref) so her "
                             "sleeve, the room and the light match the cut")
        refs += [(cart_png, REF_CART)] if cart else []
        if face_ref:
            refs.append((face_ref, name or "the character"))
    else:
        refs = []
        if not comp:
            notes.append("mode=i2v needs the green still (still_prompt -> make_image -> green=...): it is the "
                         "fallback when r2v garbles the screen text")
    prompt = wan_prompt(secs=secs, elements=els, hand=hand_txt, mode=mode, ref_names=[n for _, n in refs] or None,
                        cart_elements_=cels, price=page.get("price"), action=action, room=room, name=name,
                        button=page.get("button") or "Add to Cart")
    (d / "prompt.txt").write_text(prompt, encoding="utf-8")
    req = request(secs=secs, mode=mode, refs=[p for p, _ in refs], first_frame=in_hand)
    (d / "request.json").write_text(json.dumps(req, indent=1), encoding="utf-8")
    return {"dir": str(d), "screen": str(scr), "cart_screen": str(cart_png) if cart_png else None,
            "ready": mode == "r2v" or bool(comp),
            "screen_elements": els, "cart_elements": cels, "hand": hand_txt, "still_prompt": sp,
            "green_still": str(green_p), "green_found": green_p.is_file(), "composite": comp,
            "in_hand": str(in_hand) if comp else None, "mode": mode, "secs": secs,
            "refs": [{"path": str(p), "name": n} for p, n in refs], "first_frame": str(in_hand) if mode == "i2v" else None,
            "prompt": prompt, "prompt_path": str(d / "prompt.txt"), "request": req,
            "request_path": str(d / "request.json"), "notes": notes}



# ---------------------------------------------------------------- any screen: a post, comments, texts, a notification

def screen_flow_prompt(*, secs, screens, hand, action="", room="", name="", scene=True, face=False):
    """Wan r2v prompt for a phone showing ANY real screen that changes through flat reference states in order
    (e.g. a post, then 2 comments, then 4). screens: [{name, elements: [...]}] in order."""
    n0 = 2 if scene else 1
    names = ([REF_SCENE] if scene else []) + [s_["name"] for s_ in screens] + ([name or "the character"] if face else [])
    refs = "; ".join(f"Image{i + 1} = {n}" for i, n in enumerate(names))
    t = float(secs)
    k = len(screens)
    steps = []
    for i, s_ in enumerate(screens):
        el = ", ".join(s_.get("elements") or []) or "exactly the reference"
        if i == 0:
            steps.append(f"from the start the screen shows Image{n0} ({s_['name']}): {el}")
        else:
            at = t * (0.25 + 0.6 * (i - 1) / max(1, k - 1)) if k > 1 else t * 0.5
            steps.append(f"at about {at:.1f}s it updates to Image{n0 + i} ({s_['name']}): {el}")
    who = f"{name}'s" if str(name or "").strip() else "her"
    act = (action or f"{who} thumb rests still at the screen's lower edge while she reads; the screen updates in "
           "place as new items pop in (the earlier items stay where they are)").strip()
    where = (str(room).strip() if str(room or "").strip() else "the room from the scene reference") + ", softly blurred"
    keep = (f"Keep the room, the light, her sleeve and skin from the '{REF_SCENE}' reference; " if scene else "")
    return (f"{int(secs)}-second vertical 9:16 photorealistic video. iPhone UGC style, a real moment filmed on a "
            "phone, natural practical light, not an advertisement.\n\n"
            f"REFERENCES: {refs}. {keep}the phone screen copies the screen references letter for letter (they are "
            "flat screenshots: put each one on the phone's screen, sharp and readable).\n\n"
            "PHONE_SCREEN: Do not add any captions, subtitles or floating on-screen text. The phone screen is SHARP, "
            "bright and clearly readable the whole shot; " + "; ".join(steps) + ". Every word, name, photo and icon "
            "exactly as on the references. Do not invent any other app, text, comment or layout. No other phones or "
            "screens appear.\n\n"
            f"SHOTS: ONE continuous over-the-shoulder close-up on {hand}: the phone held at chest height, large in "
            f"frame (about 55-60%), almost flat-on to the camera; {act}. Slight natural handheld movement, {where}, "
            "the room's light on the fingers and the phone's edge.\n"
            "EDITING: one single continuous shot, no cuts, no dissolves, no zooms; the phone never leaves the frame "
            "and stays the same size.\n\n"
            "AUDIO: Silent shot: no speech at all, only soft room sound.")


def screen_flow(outdir, screens, *, elements=None, names=None, html=None, scene="", face_ref="", name="", hand="",
                wardrobe="", room="", secs=MAX_SECS, action="", chrome=None):
    """ANY phone screen as a Wan r2v take: the flat screens (PNGs, or html rendered with headless Chrome) in order +
    the scene ref. elements: per screen, the UI text Wan must copy. Returns refs/prompt/request like build()."""
    secs = check_secs(secs)
    d = pathlib.Path(outdir).expanduser().resolve()
    d.mkdir(parents=True, exist_ok=True)
    pngs = []
    for i, h in enumerate(html or [], 1):
        png = d / f"screen_{i}.png"
        pi.render_page(h, png, chrome)
        (d / f"screen_{i}.html").write_text(h, encoding="utf-8")
        pngs.append(png)
    for i, sp in enumerate(screens or [], len(pngs) + 1):
        src = pathlib.Path(sp).expanduser()
        if not src.is_file():
            raise ValueError(f"screen not found: {sp}")
        pngs.append(src.resolve())
    if not pngs:
        raise ValueError("pass screens=[flat PNG per screen state, in order] (or screen_html=[...]): the real screen "
                         "is always a reference, never invented")
    if len(pngs) > 4:
        raise ValueError("at most 4 screen states in one <= 5 s take")
    els = list(elements or [])
    names = list(names or [])
    sts = []
    for i, p_ in enumerate(pngs):
        e = els[i] if i < len(els) else []
        e = [e] if isinstance(e, str) else list(e or [])
        sts.append({"path": str(p_), "name": names[i] if i < len(names) else f"phone screen {i + 1}", "elements": e})
    notes = []
    if not any(s_["elements"] for s_ in sts):
        notes.append("screen_elements: name the text on each screen (the post line, each new comment): Wan copies "
                     "text it was told about far more reliably")
    if not scene:
        notes.append("no scene ref: pass scene=<a frame of the neighbouring take> so her sleeve, the room and the "
                     "light match the cut")
    hand_txt = hand_desc(name, hand, wardrobe)
    prompt = screen_flow_prompt(secs=secs, screens=sts, hand=hand_txt, action=action, room=room, name=name,
                                scene=bool(scene), face=bool(face_ref))
    refs = ([{"path": str(scene), "name": REF_SCENE}] if scene else []) + \
        [{"path": s_["path"], "name": s_["name"]} for s_ in sts] + \
        ([{"path": str(face_ref), "name": name or "the character"}] if face_ref else [])
    if len(refs) > 5:
        raise ValueError("Wan takes up to 5 reference images: drop the face ref or a screen state")
    (d / "prompt.txt").write_text(prompt, encoding="utf-8")
    req = request(secs=secs, mode="r2v", refs=[r["path"] for r in refs])
    (d / "request.json").write_text(json.dumps(req, indent=1), encoding="utf-8")
    return {"dir": str(d), "mode": "r2v", "secs": secs, "screens": sts, "refs": refs, "prompt": prompt,
            "prompt_path": str(d / "prompt.txt"), "request": req, "request_path": str(d / "request.json"),
            "hand": hand_txt, "notes": notes, "ready": True}
