"""Phone order FLOW: one continuous screen recording of a real order, free, no AI.

product page -> tap the option (color) -> tap the field, keyboard up, type the name -> quantity + -> Add to cart ->
cart drawer slides in -> Checkout -> checkout summary -> Place order -> Order confirmed. Every tap shows a touch dot
and a ripple (like iOS screen recording with touches on). No price and no review count unless you pass them.

The product page is your template (a brand pack's page or the generic one, via phone_insert.page_html); the cart
drawer, checkout, confirmation and keyboard are built here in the page's accent color. Headless Chrome renders each
state once; Pillow animates scroll, keyboard, drawer, push and fade between them, ffmpeg encodes.

record(out, page, ...) -> the screen recording mp4 (screen pixels, e.g. 780x1688) + timeline
"""
import html as _html, json, pathlib, re, shutil, subprocess, tempfile, zlib
from concurrent.futures import ThreadPoolExecutor
from . import media
from . import phone_insert as pi

VW, VH = pi.VIEW_W, pi.VIEW_H
KB_H = 291                       # iOS keyboard height in CSS px (iPhone 14/15)
DUR = {"intro": 0.4, "scroll": 0.5, "option": 0.55, "kb_up": 0.3, "letter": 0.14, "type_hold": 0.25,
       "kb_down": 0.3, "qty": 0.3, "add": 0.4, "drawer": 0.45, "drawer_hold": 0.45, "checkout_tap": 0.35,
       "push": 0.35, "checkout_hold": 0.55, "place_tap": 0.4, "confirm_fade": 0.2, "confirm_hold": 1.0}

MEASURE_JS = """<script>(function(){function r(e){var b=e.getBoundingClientRect();return [b.left,b.top+scrollY,b.width,
b.height]}var o={taps:{},h:Math.max(document.documentElement.scrollHeight,document.body.scrollHeight)};
document.querySelectorAll('[data-tap]').forEach(function(e){o.taps[e.getAttribute('data-tap')]=r(e)});
['field','btn','hdr','sb','opts','cg','qty','morse'].forEach(function(c){var e=document.querySelector('.'+c);if(e)o[c]=r(e)});
var p=document.createElement('pre');p.id='__ds_rects';p.textContent=JSON.stringify(o);document.body.appendChild(p)})();
</script>"""


def _ease(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def _ease_out(u):
    u = min(1.0, max(0.0, u))
    return 1 - (1 - u) ** 3


# ---------------------------------------------------------------- chrome helpers

def _chrome_run(chrome, html_text, w, h, dsf, png=None, dump=False):
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="ds-flow-"))
    try:
        page = tmp / "p.html"
        page.write_text(html_text, encoding="utf-8")
        cmd = [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
               "--no-default-browser-check", "--disable-extensions", "--mute-audio", f"--user-data-dir={tmp / 'prof'}",
               f"--window-size={w},{h}", f"--force-device-scale-factor={dsf}", "--virtual-time-budget=400"]
        cmd += ["--dump-dom", page.as_uri()] if dump else [f"--screenshot={png}", page.as_uri()]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
        if dump:
            m = re.search(r'<pre id="__ds_rects">(.*?)</pre>', r.stdout or "", re.S)
            if not m:
                raise RuntimeError(f"Chrome could not measure the page: {(r.stderr or '')[-300:]}")
            return json.loads(_html.unescape(m.group(1)))
        if not pathlib.Path(png).is_file():
            raise RuntimeError(f"Chrome screenshot failed: {(r.stderr or r.stdout)[-400:]}")
        return png
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _measure(chrome, html_text):
    return _chrome_run(chrome, html_text.replace("</body>", MEASURE_JS + "</body>"), VW, VH, 1, dump=True)


# ---------------------------------------------------------------- the other screens (drawer, checkout, done, keys)

BASE_CSS = """*{box-sizing:border-box;margin:0;padding:0}body{font-family:-apple-system,"SF Pro Text","Helvetica Neue",
Arial,sans-serif;color:#1d1d1f;background:#fff;overflow:hidden}"""


def _item_html(s, thumb=58):
    e = _html.escape
    img = (f'<img src="{pi._data_uri(s["photo"])}" style="width:{thumb}px;height:{thumb}px;object-fit:cover;'
           f'border-radius:8px;flex:none">' if s.get("photo") else
           f'<div style="width:{thumb}px;height:{thumb}px;border-radius:8px;background:#eee;flex:none"></div>')
    opts = "".join(f'<div class="m">{e(str(k))}: {e(str(v))}</div>' for k, v in s["opts"])
    name = f'<div class="m">{e(s["field_label"])}: <b>{e(s["text"])}</b></div>' if s["text"] else ""
    price = f'<div class="pr">{e(str(s["price"]))}</div>' if s.get("price") else ""
    return (f'<div class="it">{img}<div style="flex:1;min-width:0"><div class="pn">{e(s["product"])}</div>{opts}{name}'
            f'</div><div style="text-align:right">{price}<div class="q">&times; {s["qty"]}</div></div></div>')


def _status_bar(bg="#fff"):
    return (f'<div style="height:54px;display:flex;align-items:center;justify-content:space-between;padding:6px 30px 0 '
            f'44px;font-weight:600;font-size:17px;background:{bg};position:relative"><span>9:41</span><div style='
            '"position:absolute;left:50%;top:11px;transform:translateX(-50%);width:124px;height:36px;background:#000;'
            'border-radius:20px"></div><div style="display:flex;align-items:center;gap:6px"><svg width="18" height="12" '
            'viewBox="0 0 18 12"><rect x="0" y="8" width="3" height="4" rx="1"/><rect x="5" y="5.5" width="3" '
            'height="6.5" rx="1"/><rect x="10" y="3" width="3" height="9" rx="1"/><rect x="15" y="0" width="3" '
            'height="12" rx="1"/></svg><div style="width:26px;height:13px;border:1.5px solid #000;border-radius:4px;'
            'padding:1.5px"><i style="display:block;height:100%;width:72%;background:#000;border-radius:2px"></i></div>'
            '</div></div>')


def drawer_html(s, w, h):
    e, a = _html.escape, s["accent"]
    offer = f'<div class="of">{e(s["badge"])}</div>' if s.get("badge") else ""
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{BASE_CSS}
.d{{width:{w}px;height:{h}px;background:#fff;position:relative;box-shadow:0 0 0 1px #e8e8e8}}
.h{{display:flex;justify-content:space-between;align-items:center;padding:18px 18px 14px;border-bottom:1px solid #eee}}
.h b{{font-size:19px;font-weight:600}}.x{{font-size:24px;color:#555}}
.it{{display:flex;gap:12px;padding:16px 18px;border-bottom:1px solid #f0f0f0}}.pn{{font-size:16px;font-weight:600;margin-bottom:3px}}
.m{{font-size:13px;color:#666;margin-top:2px}}.q{{font-size:15px;color:#333;margin-top:2px}}.pr{{font-size:15px;font-weight:600}}
.of{{margin:14px 18px 0;background:#eef7ef;color:#11702a;font-weight:700;font-size:13px;padding:9px 12px;border-radius:8px}}
.ft{{position:absolute;left:0;right:0;bottom:0;padding:14px 18px 34px;border-top:1px solid #eee;background:#fff}}
.sh{{font-size:13px;color:#666;text-align:center;margin-bottom:10px}}
.co{{background:{a};color:#fff;height:54px;border-radius:12px;display:flex;align-items:center;justify-content:center;
font-size:18px;font-weight:600}}</style></head><body><div class="d"><div class="h"><b>Your cart ({s['qty']})</b>
<span class="x">&times;</span></div>{_item_html(s)}{offer}<div class="ft"><div class="sh">{e(s.get('ship_note') or '')}
</div><div class="co">Checkout</div></div></div></body></html>"""


def checkout_html(s):
    e, a = _html.escape, s["accent"]
    brand = (f'<img src="{pi._data_uri(s["logo"])}" style="height:30px">' if s.get("logo") else
             f'<span style="font-family:{s["brand_font"]};font-size:26px;letter-spacing:1.5px;color:{a}">'
             f'{e(s["brand"])}</span>')
    ship = e(s.get("ship_value") or "Standard")
    offer = (f'<div class="row"><span>Offer</span><b style="color:#11702a">{e(s["badge"])}</b></div>'
             if s.get("badge") else "")
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{BASE_CSS}
.s{{width:{VW}px;height:{VH}px;background:#f6f6f6;position:relative}}
.top{{background:#fff;text-align:center;padding:10px 0 12px;border-bottom:1px solid #e6e6e6}}
.t{{font-size:13px;color:#777;margin-top:4px;letter-spacing:.3px}}
.card{{background:#fff;margin:12px 14px 0;border-radius:12px;padding:4px 0}}
.ct{{font-size:13px;color:#777;padding:12px 16px 0;text-transform:uppercase;letter-spacing:.6px}}
.it{{display:flex;gap:12px;padding:12px 16px}}.pn{{font-size:16px;font-weight:600;margin-bottom:3px}}
.m{{font-size:13px;color:#666;margin-top:2px}}.q{{font-size:15px;color:#333}}.pr{{font-size:15px;font-weight:600}}
.row{{display:flex;justify-content:space-between;padding:13px 16px;font-size:15px;border-top:1px solid #f0f0f0}}
.row span{{color:#666}}.ft{{position:absolute;left:0;right:0;bottom:0;background:#fff;padding:14px 18px 34px;
border-top:1px solid #e6e6e6}}.po{{background:{a};color:#fff;height:56px;border-radius:12px;display:flex;
align-items:center;justify-content:center;font-size:18px;font-weight:600}}.lk{{text-align:center;font-size:12px;
color:#888;margin-top:9px}}</style></head><body><div class="s">{_status_bar()}<div class="top">{brand}
<div class="t">CHECKOUT</div></div><div class="card"><div class="ct">Order summary</div>{_item_html(s, 64)}</div>
<div class="card"><div class="row" style="border-top:0"><span>Delivery</span><b>{ship}</b></div>{offer}
<div class="row"><span>Payment</span><b>Apple Pay</b></div></div><div class="ft"><div class="po">Place order</div>
<div class="lk">&#128274; Secure checkout</div></div></div></body></html>"""


def confirm_html(s):
    e, a = _html.escape, s["accent"]
    num = 1000 + zlib.crc32(f"{s['text']}{s['qty']}".encode()) % 9000
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{BASE_CSS}
.s{{width:{VW}px;height:{VH}px;background:#fff;position:relative;text-align:center}}
.ck{{width:84px;height:84px;border-radius:50%;background:{a};margin:120px auto 22px;display:flex;align-items:center;
justify-content:center}}h1{{font-size:28px;font-weight:700;margin-bottom:8px}}.sub{{font-size:16px;color:#555;
padding:0 40px;line-height:1.35}}.no{{font-size:14px;color:#888;margin-top:10px}}.card{{text-align:left;
margin:28px 20px 0;border:1px solid #eee;border-radius:12px}}.it{{display:flex;gap:12px;padding:14px 16px}}
.pn{{font-size:16px;font-weight:600;margin-bottom:3px}}.m{{font-size:13px;color:#666;margin-top:2px}}.q{{font-size:15px}}
.pr{{font-size:15px;font-weight:600}}</style></head><body><div class="s">{_status_bar()}<div class="ck"><svg width="44"
height="44" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round"
stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></div><h1>Order confirmed</h1><div class="sub">Thank
you! We'll let you know when it ships.</div><div class="no">Order #{num}</div><div class="card">{_item_html(s, 64)}
</div></div></body></html>"""


KEY_ROWS = ("QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM")


def keyboard_html():
    """iOS-style light keyboard with absolute key positions (key centres are computed in Python, see key_xy)."""
    keys = []
    for ch, (x, y, w, h) in _key_boxes().items():
        lab = {"shift": "&#8679;", "back": "&#9003;", "123": "123", " ": "space", "ret": "return"}.get(ch, ch)
        dark = ch in ("shift", "back", "123", "ret")
        fs = 15 if len(ch) > 1 or ch == " " else 22
        keys.append(f'<div style="position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;border-radius:5px;'
                    f'background:{"#abb0ba" if dark else "#fff"};box-shadow:0 1px 0 #898a8d;display:flex;align-items:'
                    f'center;justify-content:center;font-size:{fs}px">{lab}</div>')
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>{BASE_CSS}</style></head><body><div style="width:'
            f'{VW}px;height:{KB_H}px;background:#d1d4db;position:relative">{"".join(keys)}<div style="position:absolute;'
            f'left:128px;bottom:8px;width:134px;height:5px;border-radius:3px;background:#000"></div></div></body></html>')


def _key_boxes():
    kw, kh, gx, top, rh = 32, 42, 6, 8, 54
    out = {}
    for r, row in enumerate(KEY_ROWS):
        n = len(row)
        x0 = (VW - (n * kw + (n - 1) * gx)) / 2
        for i, ch in enumerate(row):
            out[ch] = (round(x0 + i * (kw + gx), 1), top + r * rh, kw, kh)
    out["shift"] = (3, top + 2 * rh, 42, kh)
    out["back"] = (VW - 45, top + 2 * rh, 42, kh)
    out["123"] = (3, top + 3 * rh, 88, kh)
    out[" "] = (97, top + 3 * rh, 196, kh)
    out["ret"] = (299, top + 3 * rh, 88, kh)
    return out


def key_xy(ch):
    b = _key_boxes().get(ch.upper() if ch.strip() else " ")
    return None if not b else (b[0] + b[2] / 2, b[1] + b[3] / 2)


# ---------------------------------------------------------------- touch dot

def _dot_sprites(scale):
    from PIL import Image, ImageDraw
    ss = 4
    R = round(23 * scale)

    def circle(r, fill, ring=None, ring_w=0):
        im = Image.new("RGBA", ((2 * R + 4) * ss, (2 * R + 4) * ss), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        c = (R + 2) * ss
        d.ellipse([c - r * ss, c - r * ss, c + r * ss, c + r * ss], fill=fill, outline=ring, width=ring_w * ss)
        return im.resize((2 * R + 4, 2 * R + 4), Image.Resampling.LANCZOS)
    dot = circle(R * 0.62, (120, 120, 128, 150), (255, 255, 255, 210), max(1, round(1.5 * scale)))
    return dot, R


def _paste_dot(frame, x, y, alpha, sprite, press=1.0):
    from PIL import Image
    if alpha <= 0.01:
        return
    sp = sprite
    if press != 1.0:
        s = max(2, round(sp.width * press))
        sp = sp.resize((s, s), Image.Resampling.BILINEAR)
    if alpha < 0.999:
        a = sp.getchannel("A").point(lambda v: int(v * alpha))
        sp = sp.copy()
        sp.putalpha(a)
    frame.alpha_composite(sp, (round(x - sp.width / 2), round(y - sp.height / 2)))


def _ripple(frame, x, y, u, scale, color):
    """Expanding ring 0..1 after the finger lands."""
    from PIL import ImageDraw
    if not 0 <= u <= 1:
        return
    r = (16 + 30 * _ease_out(u)) * scale
    a = int(110 * (1 - u))
    if a <= 0:
        return
    d = ImageDraw.Draw(frame)
    d.ellipse([x - r, y - r, x + r, y + r], outline=color + (a,), width=max(2, round(2.5 * scale)))


# ---------------------------------------------------------------- the recording

def _state_list(page, choices, picked, text, qty):
    """Product page states in flow order: (key, options, typed, qty)."""
    g = next(iter(choices), None) if choices else None
    default = [f"{g}: {choices[g][0]}"] if g and choices[g] else []
    other = [o for o in page.get("options") or [] if not (g and str(o).lower().startswith(str(g).lower() + ":"))]
    chosen = ([f"{g}: {picked}"] if g and picked else default) + other
    st = [("s0", default + other, "", 1), ("s1", chosen, "", 1)]
    st += [(f"t{k}", chosen, text[:k], 1) for k in range(1, len(text) + 1)]
    st += [(f"q{q}", chosen, text, q) for q in range(2, qty + 1)]
    return st


def record(out, page, *, qty=1, fps=30.0, screen_w=780, durations=None, secs=None, chrome=None, keep_screens=True):
    """page: page_html() kwargs (text = the name typed, options e.g. ['Color: Gold'], choices {group: [values]},
    photos {value: path}). Returns {out, duration_s, frames, size, timeline, screens}."""
    from PIL import Image
    out = pathlib.Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    chrome = chrome or pi.find_chrome()
    if not chrome:
        raise pi.NoChrome("no Chrome/Chromium/Edge found to render the order flow. Install Google Chrome (or set "
                          "CHROME_PATH), or use mode=page with screens=[your PNG]")
    qty = max(1, min(int(qty or 1), 9))
    fps = float(fps)
    d = {**DUR, **{k: float(v) for k, v in (durations or {}).items() if k in DUR}}
    text = str(page.get("text") or "")
    choices = page.get("choices") or {}
    g = next(iter(choices), None)
    picked = None
    for k, v in pi._pairs(page.get("options")):
        if g and str(k).strip().lower() == str(g).lower():
            picked = next((c for c in choices[g] if str(c).lower() == str(v).strip().lower()), str(v).strip())
    if g and picked and picked not in choices[g]:
        choices = {**choices, g: list(choices[g]) + [picked]}
    base = {k: v for k, v in page.items() if k not in ("text", "options", "qty", "caret", "choices")}
    base["choices"] = choices
    states = _state_list(page, choices, picked, text, qty)
    dsf = screen_w / VW
    sdir = out.parent / (out.stem + "-screens")
    sdir.mkdir(parents=True, exist_ok=True)

    def html_for(opts, typed, q, caret=True):   # the page scrolls: let it grow past one screen
        return pi.page_html(**{**base, "options": opts, "text": typed, "qty": q, "caret": caret}).replace(
            "</head>", "<style>.screen{height:auto!important;min-height:844px;overflow:visible!important}</style></head>", 1)
    final_html = html_for(states[-1][1], text, qty)
    m = _measure(chrome, final_html)
    doc_h = max(VH, int(m["h"]))
    hdr = m.get("hdr") or [0, 0, 0, 0]
    sb = m.get("sb") or [0, 0, 0, 0]
    chrome_h = max(hdr[1] + hdr[3], sb[1] + sb[3]) if (hdr[3] or sb[3]) else 0
    taps = m.get("taps", {})
    field = taps.get("field") or m.get("field")
    add = taps.get("add") or m.get("btn")
    if not field or not add:
        raise ValueError("the page template needs a text field and a button (data-tap=\"field\" / data-tap=\"add\", "
                         "or classes .field / .btn)")
    gi = 0
    opt_key = None
    if g and picked:
        vi = [str(c) for c in choices[g]].index(str(picked))
        opt_key = f"opt-{gi}-{vi}"
    s_info = {"accent": base.get("accent") or "#1d1d1f", "brand": base.get("brand") or "", "logo": base.get("logo"),
              "product": base.get("product") or "", "badge": base.get("badge") or "", "price": base.get("price"),
              "field_label": page.get("cart_label") or (base.get("extra") or {}).get("cart_label") or "Name",
              "text": text, "qty": qty,
              "opts": [(k, v) for k, v in pi._pairs(states[-1][1])],
              "photo": pi.picked_photo(states[-1][1], base.get("photos"), base.get("photo")),
              "ship_note": base.get("sub") or "", "brand_font": base.get("brand_font") or
              'Didot,"Bodoni 72",Georgia,serif',
              "ship_value": "Free" if re.search(r"free\s+(worldwide\s+)?shipping", base.get("sub") or "", re.I)
              else "Standard"}
    dw, dh = round(VW * 0.86), VH - 54
    render_h = doc_h + KB_H          # white room below the page: it scrolls up above the keyboard like a phone
    jobs = [(html_for(o, t, q), sdir / f"{k}.png", VW, render_h) for k, o, t, q in states]
    jobs += [(drawer_html(s_info, dw, dh), sdir / "drawer.png", dw, dh),
             (checkout_html(s_info), sdir / "checkout.png", VW, VH),
             (confirm_html(s_info), sdir / "confirm.png", VW, VH),
             (keyboard_html(), sdir / "keyboard.png", VW, KB_H)]
    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(lambda j: _chrome_run(chrome, j[0], j[2], j[3], dsf, png=j[1]), jobs))
    (sdir / "page.html").write_text(final_html, encoding="utf-8")

    W, H = screen_w, round(VH * dsf / 2) * 2
    k = W / VW
    load = lambda p: Image.open(p).convert("RGBA")  # noqa: E731
    imgs = {s[0]: load(sdir / f"{s[0]}.png") for s in states}
    for n in ("drawer", "checkout", "confirm", "keyboard"):
        imgs[n] = load(sdir / f"{n}.png")
    imgs["checkout"] = imgs["checkout"].resize((W, H))
    imgs["confirm"] = imgs["confirm"].resize((W, H))
    ch = round(chrome_h * k)
    head = imgs["s0"].crop((0, 0, W, ch)) if ch else None
    max_scroll = max(0, doc_h - VH)
    clamp = lambda y, extra=0: max(0, min(max_scroll + extra, y))  # noqa: E731
    first_opt = (taps.get(opt_key) if opt_key else None) or m.get("cg") or m.get("opts") or field
    y_opt = clamp(first_opt[1] - chrome_h - 24)
    mo = m.get("morse")      # a live preview under the field (Tulas beads) stays in view while she types
    fb = max(field[1] + field[3], mo[1] + mo[3]) if mo and mo[1] - (field[1] + field[3]) < 60 else field[1] + field[3]
    y_type = clamp(max(y_opt, fb + 20 - (VH - KB_H)), KB_H)
    if y_type > field[1] - chrome_h - 8:
        y_type = clamp(field[1] - chrome_h - 8, KB_H)
    y_buy = clamp(add[1] + add[3] + 28 - VH)
    dot, _ = _dot_sprites(k)
    accent = tuple(int(s_info["accent"].lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)) \
        if re.match(r"^#[0-9a-fA-F]{6}$", s_info["accent"]) else (40, 40, 40)

    def page_frame(key, scroll, kb=0.0):
        im = imgs[key]
        top = round((chrome_h + scroll) * k)
        f = Image.new("RGBA", (W, H), (255, 255, 255, 255))
        f.paste(im.crop((0, top, W, top + H - ch)), (0, ch))
        if head:
            f.paste(head, (0, 0))
        if kb > 0:
            kbi = imgs["keyboard"]
            f.alpha_composite(kbi, (0, H - round(kbi.height * kb)))
        return f

    def page_xy(rect, scroll):
        return (rect[0] + rect[2] / 2) * k, (rect[1] + rect[3] / 2 - scroll) * k

    segs = []   # (dur, fn(u, dur) -> frame)

    def add_seg(dur, fn, label):
        segs.append((dur, fn, label))

    def tap_layer(f, xy, u, dur, land=0.12):
        """Dot fades in, presses at `land` s, ripple, fades out at the end."""
        x, y = xy
        a = min(1.0, u / 0.06) * min(1.0, max(0.0, (dur - u) / 0.08))
        press = 0.88 if land <= u <= land + 0.12 else 1.0
        _paste_dot(f, x, y, a, dot, press)
        _ripple(f, x, y, (u - land) / 0.4, k, accent)
        return f

    add_seg(d["intro"], lambda u, D: page_frame("s0", 0), "page")
    add_seg(d["scroll"], lambda u, D: page_frame("s0", y_opt * _ease(u / D)), "scroll")
    if opt_key and taps.get(opt_key):
        r = taps[opt_key]
        add_seg(d["option"], lambda u, D: tap_layer(page_frame("s0" if u < 0.2 else "s1", y_opt), page_xy(r, y_opt),
                                                     u, D), f"tap {picked}")
    else:
        add_seg(d["option"] * 0.4, lambda u, D: page_frame("s1", y_opt), "page")
    fxy = lambda y: page_xy(field, y)  # noqa: E731
    add_seg(d["kb_up"], lambda u, D: tap_layer(page_frame("s1", y_opt + (y_type - y_opt) * _ease(u / D), _ease(u / D)),
                                               fxy(y_opt + (y_type - y_opt) * _ease(min(1, u / 0.08))), u, D, 0.05),
            "tap field, keyboard up")
    kb_top = H - imgs["keyboard"].height
    for i, c in enumerate(text, 1):
        kxy = key_xy(c)
        key = f"t{i}"

        def fn(u, D, key=key, kxy=kxy, prev=f"t{i - 1}" if i > 1 else "s1"):
            f = page_frame(key if u >= 0.04 else prev, y_type, 1.0)
            return tap_layer(f, (kxy[0] * k, kb_top + kxy[1] * k), u, D, 0.03) if kxy else f
        add_seg(d["letter"], fn, f"type {c}")
    last_t = f"t{len(text)}" if text else "s1"
    add_seg(d["type_hold"], lambda u, D: page_frame(last_t, y_type, 1.0), "typed")
    add_seg(d["kb_down"], lambda u, D: page_frame(last_t, y_type + (y_buy - y_type) * _ease(u / D), 1 - _ease(u / D)),
            "keyboard down")
    plus = taps.get("qty-plus")
    for q in range(2, qty + 1):
        def fn(u, D, q=q):
            f = page_frame(f"q{q}" if u >= 0.12 else (f"q{q - 1}" if q > 2 else last_t), y_buy)
            return tap_layer(f, page_xy(plus, y_buy), u, D, 0.08) if plus else f
        add_seg(d["qty"], fn, f"qty {q}")
    last_q = f"q{qty}" if qty > 1 else last_t
    add_seg(d["add"], lambda u, D: tap_layer(page_frame(last_q, y_buy), page_xy(add, y_buy), u, D), "tap add to cart")
    basef = page_frame(last_q, y_buy)
    drw = imgs["drawer"]
    dxe = lambda p: W - round(drw.width * p)  # noqa: E731

    def drawer_frame(p):
        f = basef.copy()
        f.alpha_composite(Image.new("RGBA", (W, H - ch), (0, 0, 0, round(100 * p))), (0, ch))
        f.alpha_composite(drw, (dxe(p), round(54 * k)))
        return f
    add_seg(d["drawer"], lambda u, D: drawer_frame(_ease_out(u / D)), "cart drawer")
    co_xy = (W - drw.width + drw.width / 2, round(54 * k) + drw.height - round((34 + 27) * k))
    open_drawer = drawer_frame(1.0)
    add_seg(d["drawer_hold"], lambda u, D: open_drawer, "cart")
    add_seg(d["checkout_tap"], lambda u, D: tap_layer(open_drawer.copy(), co_xy, u, D), "tap checkout")
    chk = imgs["checkout"]

    def push(u, D):
        p = _ease(u / D)
        f = Image.new("RGBA", (W, H), (255, 255, 255, 255))
        f.paste(open_drawer, (-round(W * 0.3 * p), 0))
        f.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, round(40 * p))))
        f.paste(chk, (W - round(W * p), 0))
        return f
    add_seg(d["push"], push, "checkout")
    add_seg(d["checkout_hold"], lambda u, D: chk, "checkout summary")
    po_xy = (W / 2, H - round((34 + 28 + 14 + 9 + 14) * k))
    add_seg(d["place_tap"], lambda u, D: tap_layer(chk.copy(), po_xy, u, D), "tap place order")
    add_seg(d["confirm_fade"], lambda u, D: Image.blend(chk, imgs["confirm"], _ease(u / D)), "confirm")
    add_seg(d["confirm_hold"], lambda u, D: imgs["confirm"], "order confirmed")

    total = sum(s[0] for s in segs)
    scale = (float(secs) / total) if secs else 1.0
    timeline, t = [], 0.0
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r",
           f"{fps:.3f}", "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", str(out)]
    if "libx264" not in media.encoders():
        cmd[cmd.index("libx264") - 1:cmd.index("16") + 1] = media.venc("16M")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    n = 0
    try:
        for dur, fn, label in segs:
            D = dur * scale
            timeline.append({"at": round(t, 3), "dur": round(D, 3), "what": label})
            t1 = t + D
            while (n + 0.5) / fps < t1:
                u = (n + 0.5) / fps - t
                proc.stdin.write(fn(min(u, D), D).convert("RGB").tobytes())
                n += 1
            t = t1
        proc.stdin.close()
        err = proc.stderr.read().decode("utf-8", "replace")
        if proc.wait():
            raise media.MediaError(f"encoding the flow failed: {err[-400:]}")
    except BrokenPipeError:
        raise media.MediaError(f"ffmpeg stopped: {proc.stderr.read().decode('utf-8', 'replace')[-400:]}") from None
    res = {"out": str(out), "duration_s": round(n / fps, 3), "frames": n, "size": f"{W}x{H}", "fps": fps,
           "timeline": timeline, "screens": sorted(str(p) for p in sdir.glob("*.png"))}
    if not keep_screens:
        shutil.rmtree(sdir, ignore_errors=True)
        res["screens"] = []
    return res
