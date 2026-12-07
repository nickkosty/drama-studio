"""Phone order insert: a REAL product page on a phone in a hand, so the viewer SEES the order (free, no AI).

Video models draw nonsense on phone screens. When a character orders, keep the phone screen out of the take and cut
to this insert instead:

  1. page    an HTML product page (brand, product name, photo, the personalization typed into a field, optional
             option rows; NO price unless you pass one) -> PNG with headless Chrome / Chromium / Edge (found on
             macOS, Windows, Linux; set CHROME_PATH to override). Typing animation = one screenshot per letter.
  2. plate   your green-screen phone-in-hand still (any image app: "over-the-shoulder, phone screen pure green
             #00FF00, nothing on the screen"): the green screen is found automatically, even with a thumb over a
             corner (or pass its 4 corners), keyed with an ffmpeg green-difference key limited to the screen (green
             clothes elsewhere stay), edge spill pulled to neutral, and the page warped in with ffmpeg perspective.
             No plate = a built-in clean flat phone mock (needs Pillow).
  3. clip    short silent clip (default 3 s) at your cut's canvas size/fps, phone framed above the caption lane,
             slow push-in + gentle handheld drift. Put it in the EDL as its own clip (mute) or as a `cover` over the
             line where she orders, so her voice keeps playing.

page_html(...)            -> HTML text (template + values)
render_page(html, png)    -> PNG via headless Chrome
make(out, ...)            -> the insert clip (+ the PNG screens it used)
"""
import base64, html as _html, json, mimetypes, os, pathlib, platform, shutil, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
from . import media

VIEW_W, VIEW_H, DSF = 390, 844, 3          # iPhone-sized CSS viewport, 3x device pixels
RENDER_PAD = 240                            # extra window height for headless Chrome (cropped off, see render_page)

MORSE = {"A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....", "I": "..",
         "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
         "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-", "Y": "-.--", "Z": "--..",
         "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-", "5": ".....", "6": "-....",
         "7": "--...", "8": "---..", "9": "----.", "&": ".-...", "'": ".----.", "@": ".--.-.", ".": ".-.-.-",
         ",": "--..--", "?": "..--..", "!": "-.-.--", "-": "-....-", "/": "-..-.", "+": ".-.-."}


def morse(text):
    """'Anne' -> '.- -. -. .' (letters split by spaces, words by ' / '; unknown characters dropped)."""
    words = []
    for w in str(text or "").upper().split():
        codes = [MORSE[c] for c in w if c in MORSE]
        if codes:
            words.append(" ".join(codes))
    return " / ".join(words)


def morse_html(text):
    """Morse as bead-like marks: round dot, short bar for a dash, a gap between letters."""
    out = []
    for wi, w in enumerate(str(text or "").upper().split()):
        if wi:
            out.append('<span class="mw"></span>')
        for c in w:
            if c not in MORSE:
                continue
            out.append('<span class="ml">' + "".join('<i class="md"></i>' if s == "." else '<i class="mh"></i>'
                                                     for s in MORSE[c]) + "</span>")
    return "".join(out)


GENERIC_TEMPLATE = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=390">
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{width:390px;font-family:-apple-system,"SF Pro Text","Helvetica Neue",Arial,sans-serif;color:#1d1d1f;background:#fff}
.screen{width:390px;height:844px;overflow:hidden;position:relative;background:#fff}
.sb{height:54px;display:flex;align-items:center;justify-content:space-between;padding:6px 30px 0 44px;background:{{bar_bg}};position:relative;font-weight:600;font-size:17px;color:#000}
.di{position:absolute;left:50%;top:11px;transform:translateX(-50%);width:124px;height:36px;background:#000;border-radius:20px}
.sbr{display:flex;align-items:center;gap:6px}
.bat{width:26px;height:13px;border:1.5px solid #000;border-radius:4px;padding:1.5px;position:relative;opacity:.9}
.bat i{display:block;height:100%;width:72%;background:#000;border-radius:2px}
.bat:after{content:'';position:absolute;right:-4px;top:3.5px;width:2px;height:5px;background:#000;border-radius:1px}
.hdr{height:58px;background:{{bar_bg}};display:flex;align-items:center;justify-content:space-between;padding:0 18px;border-bottom:1px solid #eee}
.brand{font-size:24px;font-weight:600;letter-spacing:.5px;color:{{accent}}}
.brand img{height:32px;display:block}
.ic{width:24px;height:24px;stroke:{{accent}};fill:none;stroke-width:2}
.hero{width:390px;height:300px;object-fit:cover;display:block;background:#f2f2f2}
.pad{padding:16px 20px}
.note{font-size:14px;color:#555}
h1{font-weight:500;font-size:25px;margin:6px 0 8px;line-height:1.15}
.price{font-size:22px;font-weight:600;margin-bottom:4px}
.pill{display:inline-block;background:{{accent}};color:#fff;font-weight:700;font-size:13px;padding:6px 11px;border-radius:14px;margin-bottom:2px}
.opt{display:flex;justify-content:space-between;font-size:15px;padding:9px 0;border-bottom:1px solid #eee}
.opt b{font-weight:600}
.cg{margin-top:12px}.cl{font-size:14px;color:#555;margin-bottom:6px}.cl b{color:#1d1d1f}
.opts{display:flex;gap:8px;flex-wrap:wrap}
.sw{font-size:14px;border:1px solid #ccc;border-radius:16px;padding:6px 13px;color:#333}
.sw.on{border:2px solid {{accent}};font-weight:700}
.qty{display:flex;align-items:center;justify-content:space-between;margin-top:14px;font-size:15px;color:#444}
.qs{display:flex;align-items:center;border:1px solid #ccc;border-radius:10px;height:40px}
.qs span{width:44px;text-align:center;font-size:21px;color:#333;line-height:40px}
.qs b{min-width:30px;text-align:center;font-size:17px}
.lbl{font-size:15px;color:#444;margin:14px 0 7px}
.field{border:2px solid {{accent}};border-radius:10px;height:52px;display:flex;align-items:center;padding:0 16px;font-size:21px}
.field i{display:inline-block;width:2px;height:25px;background:{{accent}};margin-left:2px}
.btn{margin-top:16px;background:{{accent}};color:#fff;font-size:18px;font-weight:600;height:56px;border-radius:12px;display:flex;align-items:center;justify-content:center}
.sub{text-align:center;font-size:13px;color:#555;margin-top:10px}
</style></head><body>
<div class="screen">
 <div class="sb"><span>{{time}}</span><div class="di"></div><div class="sbr">
  <svg width="18" height="12" viewBox="0 0 18 12"><rect x="0" y="8" width="3" height="4" rx="1"/><rect x="5" y="5.5" width="3" height="6.5" rx="1"/><rect x="10" y="3" width="3" height="9" rx="1"/><rect x="15" y="0" width="3" height="12" rx="1"/></svg>
  <div class="bat"><i></i></div></div></div>
 <div class="hdr">
  <svg class="ic" viewBox="0 0 24 24"><path d="M3 6h18M3 12h18M3 18h18"/></svg>
  <div class="brand">{{brand_html}}</div>
  <svg class="ic" viewBox="0 0 24 24"><path d="M5 8h14l-1 12H6z"/><path d="M9 8a3 3 0 016 0"/></svg>
 </div>
 {{photo_html}}
 <div class="pad">
  {{note_html}}
  <h1>{{product}}</h1>
  {{price_html}}{{badge_html}}
  {{choices_html}}
  <div class="lbl">{{field_label}}</div>
  <div class="field" data-tap="field">{{typed}}{{caret}}</div>
  {{qty_html}}
  <div class="btn" data-tap="add">{{button}}</div>
  {{sub_html}}
 </div>
</div>
</body></html>
"""


def _data_uri(path):
    p = pathlib.Path(path)
    mt = mimetypes.guess_type(p.name)[0] or "image/jpeg"
    return f"data:{mt};base64," + base64.b64encode(p.read_bytes()).decode()


def _choices_html(options, choices, e):
    """Option groups: a group with a choices list -> tappable pills (the picked one selected, data-tap=opt-<i>);
    a plain 'Label: value' -> a row."""
    picked = {str(k).strip().lower(): str(v) for k, v in _pairs(options)}
    out, seen = [], set()
    for gi, (g, vals) in enumerate((choices or {}).items()):
        sel = picked.get(str(g).lower(), str(vals[0]) if vals else "")
        seen.add(str(g).lower())
        pills = "".join(f'<span class="sw{" on" if str(v) == sel else ""}" data-tap="opt-{gi}-{vi}">{e(str(v))}</span>'
                        for vi, v in enumerate(vals))
        out.append(f'<div class="cg"><div class="cl">{e(str(g))}: <b>{e(sel)}</b></div><div class="opts">{pills}</div></div>')
    out += [f'<div class="opt"><span>{e(str(k))}</span><b>{e(str(val))}</b></div>' for k, val in _pairs(options)
            if str(k).strip().lower() not in seen]
    return "".join(out)


def picked_photo(options, photos, default=None):
    """The photo for the picked option value (photos = {value: path}), else default."""
    for _, val in _pairs(options):
        for k, p in (photos or {}).items():
            if str(k).strip().lower() == str(val).strip().lower() and p:
                return p
    return default


def page_html(brand="", product="", text="", field_label="Personalize it", options=None, photo=None, price=None,
              badge="", note="", button="Add to Cart", sub="", logo=None, accent="#1d1d1f", bar_bg="#ffffff",
              time="9:41", template=None, caret=True, extra=None, choices=None, qty=None, photos=None):
    """Fill the product page template. `price` / `note` (e.g. a review count) only show when you pass them (never
    invent either). choices {group: [values]} -> pills with the picked `options` value selected; photos {value: path}
    swaps the photo to the picked color; qty -> a quantity stepper. template: an HTML string with {{placeholders}}
    (default: the generic page). extra: more {{key}}: value pairs."""
    e = _html.escape
    photo = picked_photo(options, photos, photo)
    v = {
        "brand": e(brand or ""), "product": e(product or ""), "field_label": e(field_label or ""),
        "typed": e(text or ""), "caret": "<i></i>" if caret else "", "button": e(button or "Add to Cart"),
        "time": e(time or "9:41"), "accent": e(accent or "#1d1d1f"), "bar_bg": e(bar_bg or "#ffffff"),
        "brand_html": f'<img src="{_data_uri(logo)}">' if logo else e(brand or ""),
        "photo_html": f'<img class="hero" src="{_data_uri(photo)}">' if photo else "",
        "photo_src": _data_uri(photo) if photo else "",
        "price_html": f'<div class="price">{e(str(price))}</div>' if price not in (None, "") else "",
        "badge_html": f'<span class="pill">{e(badge)}</span>' if badge else "",
        "note_html": f'<div class="note">{e(note)}</div>' if note else "", "note": e(note or ""),
        "sub_html": f'<div class="sub">{e(sub)}</div>' if sub else "",
        "options_html": "".join(f'<div class="opt"><span>{e(str(k))}</span><b>{e(str(val))}</b></div>'
                                for k, val in _pairs(options)),
        "morse": e(morse(text)), "morse_html": morse_html(text),
        "choices_html": _choices_html(options, choices, e),
        "stars_html": f'<div class="stars">&#9733;&#9733;&#9733;&#9733;&#9733;<span>{e(note)}</span></div>' if note else "",
        "qty": e(str(qty or 1)),
        "qty_html": (f'<div class="qty"><span>Quantity</span><div class="qs"><span data-tap="qty-minus">&minus;</span>'
                     f'<b>{int(qty)}</b><span data-tap="qty-plus">+</span></div></div>') if qty else "",
    }
    for k, val in (extra or {}).items():
        v[k] = e(str(val))
    out = template if template is not None else GENERIC_TEMPLATE
    for k, val in v.items():
        out = out.replace("{{" + k + "}}", val)
    return out


def _pairs(options):
    if not options:
        return []
    if isinstance(options, dict):
        return list(options.items())
    out = []
    for o in options:
        if isinstance(o, dict):
            out.append((o.get("label", o.get("name", "")), o.get("value", "")))
        elif isinstance(o, (list, tuple)) and len(o) == 2:
            out.append((o[0], o[1]))
        else:
            k, _, val = str(o).partition(":")
            out.append((k.strip(), val.strip()))
    return out


# ---------------------------------------------------------------- headless Chrome

def find_chrome():
    env = os.environ.get("CHROME_PATH")
    if env and pathlib.Path(env).is_file():
        return env
    cands = []
    sysname = platform.system()
    if sysname == "Darwin":
        for app in ("Google Chrome", "Chromium", "Microsoft Edge", "Brave Browser", "Google Chrome Canary"):
            cands.append(f"/Applications/{app}.app/Contents/MacOS/{app}")
            cands.append(os.path.expanduser(f"~/Applications/{app}.app/Contents/MacOS/{app}"))
    elif sysname == "Windows":
        for base in (os.environ.get("PROGRAMFILES", r"C:\Program Files"),
                     os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"), os.environ.get("LOCALAPPDATA", "")):
            if base:
                cands += [os.path.join(base, r"Google\Chrome\Application\chrome.exe"),
                          os.path.join(base, r"Microsoft\Edge\Application\msedge.exe"),
                          os.path.join(base, r"Chromium\Application\chrome.exe")]
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge",
                 "chrome", "msedge"):
        w = shutil.which(name)
        if w:
            cands.append(w)
    return next((c for c in cands if c and pathlib.Path(c).is_file()), None)


class NoChrome(RuntimeError):
    pass


def render_page(html_text, png, chrome=None, w=VIEW_W, h=VIEW_H, dsf=DSF):
    """HTML -> PNG (w x h CSS px at dsf). Uses its own throwaway browser profile (never touches yours)."""
    chrome = chrome or find_chrome()
    if not chrome:
        raise NoChrome("no Chrome/Chromium/Edge found for the page screenshot. Install Google Chrome (or set CHROME_PATH), "
                       "or pass screens=[your own screenshot PNG]")
    png = pathlib.Path(png).resolve()
    png.parent.mkdir(parents=True, exist_ok=True)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="ds-page-"))
    try:
        page = tmp / "page.html"
        page.write_text(html_text, encoding="utf-8")
        # Newer headless Chrome makes the viewport shorter than --window-size and fills the rest of the screenshot
        # with a repeat of the page top (a stray second status bar at the bottom). Render taller, keep the top w x h.
        raw = tmp / "raw.png"
        cmd = [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
               "--no-default-browser-check", "--disable-extensions", "--mute-audio", f"--user-data-dir={tmp / 'prof'}",
               f"--window-size={w},{h + RENDER_PAD}", f"--force-device-scale-factor={dsf}", "--virtual-time-budget=300",
               f"--screenshot={raw}", page.as_uri()]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
        if not raw.is_file():
            raise RuntimeError(f"Chrome screenshot failed: {(r.stderr or r.stdout)[-500:]}")
        media.ffmpeg("-i", str(raw), "-vf", f"crop={round(w * dsf)}:{round(h * dsf)}:0:0", "-frames:v", "1", str(png))
        if not png.is_file():
            raise RuntimeError("Chrome screenshot crop failed")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return str(png)


# ---------------------------------------------------------------- plate: green screen quad / built-in mock

def _raw_rgb(img, w, h):
    r = media.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(img), "-frames:v", "1", "-vf",
                   f"scale={w}:{h}:flags=area,format=rgb24", "-f", "rawvideo", "-"])
    if len(r.stdout) != w * h * 3:
        raise media.MediaError(f"could not read image {img}")
    return r.stdout


def _extreme_quad(pts):
    tl = min(pts, key=lambda q: q[0] + q[1])
    br = max(pts, key=lambda q: q[0] + q[1])
    tr = min(pts, key=lambda q: q[1] - q[0])
    bl = max(pts, key=lambda q: q[1] - q[0])
    return [tl, tr, br, bl]


def _hull(pts):
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts
    cr = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])  # noqa: E731
    lo, up = [], []
    for p in pts:
        while len(lo) >= 2 and cr(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(up) >= 2 and cr(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]


def _hull_quad(pts, merge_deg=12.0):
    """Screen corners that survive a thumb over a corner: convex hull -> merge nearly collinear hull edges -> the 4
    longest straight runs are the screen's sides -> their intersections are the corners (an occluded or rounded corner
    is rebuilt from the two sides). None when the shape isn't a clean quad."""
    import math
    hl = _hull(pts)
    n = len(hl)
    if n < 4:
        return None
    edges = []
    for i in range(n):
        a, b = hl[i], hl[(i + 1) % n]
        edges.append((a, b, math.atan2(b[1] - a[1], b[0] - a[0]), math.dist(a, b)))
    groups = []
    for a, b, ang, ln in edges:
        if groups:
            g = groups[-1]
            d = abs((ang - g["ang"] + math.pi) % (2 * math.pi) - math.pi)
            if d < math.radians(merge_deg):
                g["b"], g["len"] = b, g["len"] + ln
                g["ang"] = math.atan2(b[1] - g["a"][1], b[0] - g["a"][0])
                continue
        groups.append({"a": a, "b": b, "ang": ang, "len": ln})
    if len(groups) > 1:
        f, l = groups[0], groups[-1]
        d = abs((f["ang"] - l["ang"] + math.pi) % (2 * math.pi) - math.pi)
        if d < math.radians(merge_deg) and l["b"] == f["a"]:
            f["a"], f["len"] = l["a"], f["len"] + l["len"]
            groups.pop()
    if len(groups) < 4:
        return None
    per = sum(g["len"] for g in groups)
    from itertools import combinations
    cand = sorted(range(len(groups)), key=lambda i: -groups[i]["len"])[:9]

    def ldiff(a, b):  # undirected line angle difference
        return abs((a - b + math.pi / 2) % math.pi - math.pi / 2)
    best = None
    for combo in combinations(sorted(cand), 4):
        sd = [groups[i] for i in combo]
        if min(g["len"] for g in sd) < 0.03 * per:
            continue
        par = max(ldiff(sd[0]["ang"], sd[2]["ang"]), ldiff(sd[1]["ang"], sd[3]["ang"]))
        perp = abs(ldiff(sd[0]["ang"], sd[1]["ang"]) - math.pi / 2)
        if par > math.radians(25) or perp > math.radians(35):
            continue
        sc = sum(g["len"] for g in sd) - per * (par + 0.5 * perp)
        if best is None or sc > best[0]:
            best = (sc, sd)
    if not best:
        return None
    sides = best[1]
    corners = []
    for i in range(4):
        (x1, y1), (x2, y2) = sides[i]["a"], sides[i]["b"]
        (x3, y3), (x4, y4) = sides[(i + 1) % 4]["a"], sides[(i + 1) % 4]["b"]
        den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
        if abs(den) < 1e-6:
            return None
        t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
        corners.append((x1 + t * (x2 - x1), y1 + t * (y2 - y1)))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    W, H = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
    if any(not (min(xs) - 0.25 * W <= x <= max(xs) + 0.25 * W and min(ys) - 0.25 * H <= y <= max(ys) + 0.25 * H)
           for x, y in corners):
        return None
    return _extreme_quad(corners)


def green_quad(img, w, h, aw=None):
    """Find the largest pure-green region of an image already sized w x h. Returns (corners tl,tr,br,bl in w x h px,
    key color hex). Analysed at reduced size (pure Python), then scaled back."""
    aw = aw or min(w, 360)
    ah = max(2, round(h * aw / w))
    raw = _raw_rgb(img, aw, ah)
    mask = bytearray(aw * ah)
    for i in range(aw * ah):
        r, g, b = raw[3 * i], raw[3 * i + 1], raw[3 * i + 2]
        if g > 90 and g > 1.35 * r + 12 and g > 1.35 * b + 12:
            mask[i] = 1
    best, seen = [], bytearray(aw * ah)
    for s in range(aw * ah):                  # largest connected component (4-neighbour flood fill)
        if not mask[s] or seen[s]:
            continue
        comp, stack = [], [s]
        seen[s] = 1
        while stack:
            p = stack.pop()
            comp.append(p)
            x, y = p % aw, p // aw
            for q in ((p - 1) if x else -1, (p + 1) if x < aw - 1 else -1, (p - aw) if y else -1,
                      (p + aw) if y < ah - 1 else -1):
                if q >= 0 and mask[q] and not seen[q]:
                    seen[q] = 1
                    stack.append(q)
        if len(comp) > len(best):
            best = comp
    if len(best) < 0.01 * aw * ah:
        raise ValueError("no green screen found on the plate (the phone screen must be flat pure green); pass corners "
                         "[[x,y] top-left, top-right, bottom-right, bottom-left] in plate pixels, or use no plate")
    comp = set(best)
    edge = [(p % aw, p // aw) for p in best
            if (p - 1) not in comp or (p + 1) not in comp or (p - aw) not in comp or (p + aw) not in comp]
    quad = _hull_quad(edge) or _extreme_quad(edge)
    sx, sy = w / aw, h / ah
    corners = [[round((x + 0.5) * sx, 1), round((y + 0.5) * sy, 1)] for x, y in quad]
    rs = sorted(raw[3 * p] for p in best)
    gs = sorted(raw[3 * p + 1] for p in best)
    bs = sorted(raw[3 * p + 2] for p in best)
    m = len(best) // 2
    return corners, "0x%02X%02X%02X" % (rs[m], gs[m], bs[m])


def mock_plate(path, w, h, bg_photo=None):
    """Built-in clean flat phone: dark body, thin metal edge, pure-green rounded screen, soft shadow, on a warm
    neutral background (or a heavily blurred photo). Returns the screen corners (tl, tr, br, bl)."""
    try:
        from PIL import Image, ImageDraw, ImageFilter
    except Exception:  # noqa: BLE001
        raise RuntimeError("the built-in phone mock needs Pillow (pip install pillow), or pass plate=<green-screen hand still>")
    if bg_photo:
        im = Image.open(bg_photo).convert("RGB")
        s = max(w / im.width, h / im.height)
        im = im.resize((max(w, round(im.width * s)), max(h, round(im.height * s))), Image.Resampling.LANCZOS)
        im = im.crop(((im.width - w) // 2, (im.height - h) // 2, (im.width - w) // 2 + w, (im.height - h) // 2 + h))
        im = im.filter(ImageFilter.GaussianBlur(w / 28))
        im = Image.blend(im, Image.new("RGB", (w, h), (238, 231, 223)), 0.35)
    else:
        im = Image.new("RGB", (w, h))
        top, bot = (241, 235, 228), (218, 208, 197)
        d = ImageDraw.Draw(im)
        for y in range(h):
            u = y / max(h - 1, 1)
            d.line([(0, y), (w, y)], fill=tuple(round(top[i] + (bot[i] - top[i]) * u) for i in range(3)))
    sw = round(w * 0.56)
    sh = round(sw * VIEW_H / VIEW_W)
    if sh > h * 0.74:
        sh = round(h * 0.74)
        sw = round(sh * VIEW_W / VIEW_H)
    bez = round(sw * 0.035)
    bw, bh = sw + 2 * bez, sh + 2 * bez
    x0, y0 = (w - bw) // 2, round(h * 0.42 - bh / 2)
    y0 = max(round(h * 0.04), y0)
    rad = round(bw * 0.14)
    sh_layer = Image.new("L", (w, h), 0)
    ImageDraw.Draw(sh_layer).rounded_rectangle([x0 + bw * 0.02, y0 + bh * 0.025, x0 + bw * 1.02, y0 + bh * 1.02],
                                               rad, fill=120)
    sh_layer = sh_layer.filter(ImageFilter.GaussianBlur(w / 40))
    im.paste((40, 32, 26), (0, 0), sh_layer)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([x0 + bw - 2, y0 + bh * 0.24, x0 + bw + round(bw * 0.012), y0 + bh * 0.33], 3, fill=(52, 52, 56))
    for a, b in ((0.17, 0.21), (0.25, 0.32), (0.34, 0.41)):
        d.rounded_rectangle([x0 - round(bw * 0.012), y0 + bh * a, x0 + 2, y0 + bh * b], 3, fill=(52, 52, 56))
    d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], rad, fill=(58, 58, 62))
    edge = max(2, round(bw * 0.008))
    d.rounded_rectangle([x0 + edge, y0 + edge, x0 + bw - edge, y0 + bh - edge], rad - edge, fill=(14, 14, 16))
    sx0, sy0 = x0 + bez, y0 + bez
    d.rounded_rectangle([sx0, sy0, sx0 + sw, sy0 + sh], max(4, rad - bez), fill=(0, 255, 0))
    im.save(path)
    return [[sx0, sy0], [sx0 + sw, sy0], [sx0 + sw, sy0 + sh], [sx0, sy0 + sh]]


# ---------------------------------------------------------------- the clip

def _typing_states(text, secs, typing, type_speed=0.11, lead=0.35, tail=0.9):
    """[(chars_shown, seconds)] covering `secs`."""
    n = len(text or "")
    if not typing or n == 0:
        return [(n, secs)]
    step = min(type_speed, max(0.04, (secs - lead - tail) / n))
    out = [(0, lead)] + [(k, step) for k in range(1, n)]
    out.append((n, max(0.3, secs - lead - step * (n - 1))))
    return out


def _fmt(x):
    return f"{x:.3f}"


def key_plate(plate_png, quad, key, width, keyed):
    """Green-difference key limited to the screen quad (green elsewhere in the picture stays), edge spill pulled to
    neutral. Writes an RGBA PNG whose screen is transparent; returns its path."""
    kr, kg, kb = int(key[2:4], 16), int(key[4:6], 16), int(key[6:8], 16)
    ek = max(30, kg - max(kr, kb))
    lo, hi = 0.2 * ek, 0.5 * ek
    m = 0.015 * width
    cond = []
    for (px, py), (qx, qy) in zip(quad, quad[1:] + quad[:1]):
        ln = max(1.0, ((qx - px) ** 2 + (qy - py) ** 2) ** 0.5)
        cond.append(f"gte(({qx - px:.2f})*(Y-({py:.2f}))-({qy - py:.2f})*(X-({px:.2f})),{-m * ln:.1f})")
    inq = "*".join(cond)
    E = "(g(X,Y)-max(r(X,Y),b(X,Y)))"
    media.ffmpeg("-i", str(plate_png), "-vf",
                 f"format=rgba,geq=r='r(X,Y)':b='b(X,Y)':"
                 f"g='if({inq}*gt({E},{lo:.1f}),min(g(X,Y),max(r(X,Y),b(X,Y))),g(X,Y))':"
                 f"a='255*(1-{inq}*clip(({E}-{lo:.1f})/{hi - lo:.1f},0,1))'", "-frames:v", "1", str(keyed))
    return keyed


def _stage(work, plate, corners, w, h, fps, secs, push, drift, frame_frac, mock_bg):
    """Plate (or mock) at working size, screen quad, keyed plate PNG and the push-in/drift crop expressions."""
    # 2. plate at the working size (2x canvas, capped at 2160 wide), corners in working px
    S = min(1.6, 1728 / w)
    PW, PH = int(round(w * S / 2) * 2), int(round(h * S / 2) * 2)
    plate_png = work / "plate.png"
    if plate:
        src = pathlib.Path(plate)
        if not src.is_file():
            raise ValueError(f"plate not found: {plate}")
        vi = media.video_info(src)
        media.ffmpeg("-i", str(src), "-frames:v", "1", "-vf",
                     f"scale={PW}:{PH}:force_original_aspect_ratio=increase:flags=lanczos,crop={PW}:{PH}",
                     str(plate_png))
        if corners:
            s = max(PW / vi["w"], PH / vi["h"])
            ox, oy = (vi["w"] * s - PW) / 2, (vi["h"] * s - PH) / 2
            quad = [[float(x) * s - ox, float(y) * s - oy] for x, y in corners]
            _, key = green_quad(plate_png, PW, PH)
        else:
            quad, key = green_quad(plate_png, PW, PH)
        kind = "plate"
        ff = 0.56 if frame_frac is None else float(frame_frac)
    else:
        quad = mock_plate(plate_png, PW, PH, mock_bg)
        key, kind = "0x00FF00", "mock"
        ff = 0.0 if frame_frac is None else float(frame_frac)
    if len(quad) != 4:
        raise ValueError("corners must be 4 points: top-left, top-right, bottom-right, bottom-left")
    # 3. framing: phone screen ~ff of frame height, centred above the caption lane, slow push-in + drift
    qh = ((quad[3][1] - quad[0][1]) + (quad[2][1] - quad[1][1])) / 2
    z0 = max(1.0, ff * PH / max(qh, 1)) if ff else 1.0
    cx = sum(p[0] for p in quad) / 4
    cy = sum(p[1] for p in quad) / 4
    N = max(2, int(round(secs * fps)))
    amp = (0.005 if drift else 0.0) * PW
    u = f"(in/{N - 1})"
    z = f"({z0:.5f}*(1+{push:.4f}*{u}))"
    cxe = f"({cx:.2f}+{amp:.2f}*sin({u}*6.6))" if amp else f"{cx:.2f}"
    cye = f"({cy:.2f}+{amp * 0.7:.2f}*sin({u}*4.4+1))" if amp else f"{cy:.2f}"
    # crop window (source coords) of size PW/z x PH/z, the phone centre at 50% width / 42% height, kept inside
    x0 = f"max(0,min(W-W/{z},{cxe}-0.5*W/{z}))"
    y0 = f"max(0,min(H-H/{z},{cye}-0.42*H/{z}))"
    x1, y1 = f"({x0}+W/{z})", f"({y0}+H/{z})"
    # 4a. key the plate once (green-difference key inside the screen quad, edge spill pulled to neutral),
    #     then one still composite per screen state (warp once, not per frame)
    keyed = key_plate(plate_png, quad, key, PW, work / "keyed.png")
    return {"PW": PW, "PH": PH, "quad": quad, "key": key, "kind": kind, "z0": z0, "N": N, "keyed": keyed,
            "crop": (x0, y0, x1, y1)}


def make(out, *, screens=None, html_text=None, page=None, plate=None, corners=None, w=1080, h=1920, fps=30.0,
         secs=3.0, typing=True, push=0.05, drift=True, frame_frac=None, chrome=None, mock_bg=None, keep_screens=True):
    """Build the insert clip.
    screens: pre-rendered PNG(s) (one per typing state, shown evenly) - skips Chrome.
    page:    dict of page_html() arguments (text = the personalization; typed letter by letter when typing=true).
    html_text: a finished HTML page (no typing animation).
    plate:   green-screen phone-in-hand still; corners = [[x,y] tl, tr, br, bl] in plate pixels (else auto-found).
    """
    out = pathlib.Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    w, h, fps, secs = int(w), int(h), float(fps), float(secs)
    if w % 2 or h % 2:
        raise ValueError("canvas w and h must be even")
    if secs <= 0.5 or secs > 20:
        raise ValueError("secs must be between 0.5 and 20")
    work = pathlib.Path(tempfile.mkdtemp(prefix="ds-phone-"))
    sdir = out.parent / (out.stem + "-screens")
    try:
        # 1. screens
        states, notes = [], []
        if screens:
            files = [str(pathlib.Path(s).resolve()) for s in screens]
            for f in files:
                if not pathlib.Path(f).is_file():
                    raise ValueError(f"screen not found: {f}")
            states = [(f, secs / len(files)) for f in files]
        else:
            if page is None and html_text is None:
                raise ValueError("pass page={...} (brand, product, text, ...), html_text, or screens=[PNG]")
            chrome = chrome or find_chrome()
            if not chrome:
                raise NoChrome("no Chrome/Chromium/Edge found for the page screenshot. Install Google Chrome (or set "
                               "CHROME_PATH), or pass screens=[your own screenshot PNG]")
            jobs = []
            if html_text is not None:
                jobs.append((html_text, secs))
            else:
                text = str(page.get("text", "") or "")
                for k, d in _typing_states(text, secs, typing):
                    jobs.append((page_html(**{**page, "text": text[:k], "caret": k < len(text) or typing}), d))
            sdir.mkdir(parents=True, exist_ok=True)
            pngs = [sdir / f"screen-{i:02d}.png" for i in range(len(jobs))]
            with ThreadPoolExecutor(max_workers=min(3, len(jobs))) as ex:
                list(ex.map(lambda a: render_page(a[0], a[1], chrome), [(j[0], p) for j, p in zip(jobs, pngs)]))
            if html_text is None:
                (sdir / "page.html").write_text(page_html(**page), encoding="utf-8")
            states = [(str(p), j[1]) for p, j in zip(pngs, jobs)]
            notes.append(f"{len(states)} screen(s) rendered with {pathlib.Path(chrome).name}")
        g = _stage(work, plate, corners, w, h, fps, secs, push, drift, frame_frac, mock_bg)
        PW, PH, quad, key, kind, z0, N, keyed = (g[k] for k in ("PW", "PH", "quad", "key", "kind", "z0", "N", "keyed"))
        x0, y0, x1, y1 = g["crop"]
        (tl, tr, br, bl) = quad
        for i, (f, d) in enumerate(states):    # one ffmpeg pass over all states (image sequence in, JPEGs out)
            shutil.copyfile(f, work / f"scr-{i:03d}.png")
        fc = [f"[1:v]scale={PW}:{PH}:flags=lanczos,setsar=1,format=rgba,"
              f"perspective=x0={tl[0]:.1f}:y0={tl[1]:.1f}:x1={tr[0]:.1f}:y1={tr[1]:.1f}:x2={bl[0]:.1f}:"
              f"y2={bl[1]:.1f}:x3={br[0]:.1f}:y3={br[1]:.1f}:sense=destination:interpolation=linear,"
              "colorchannelmixer=rr=0.96:gg=0.96:bb=0.96[warp]",
              "[warp][0:v]overlay=format=auto,format=yuvj444p[v]"]
        media.ffmpeg("-loop", "1", "-i", str(keyed), "-framerate", "1", "-i", str(work / "scr-%03d.png"),
                     "-filter_complex", ";".join(fc), "-map", "[v]", "-frames:v", str(len(states)), "-q:v", "1",
                     "-start_number", "0", str(work / "comp-%03d.jpg"))
        comps = [(work / f"comp-{i:03d}.jpg", d) for i, (f, d) in enumerate(states)]
        missing = [str(c) for c, _ in comps if not c.is_file()]
        if missing:
            raise media.MediaError(f"composite failed for {missing[:2]}")
        # 4b. motion: push-in + drift on the composites, subpixel (perspective, per frame), scaled to the canvas
        args, fc = [], []
        for cp, d in comps:
            args += ["-loop", "1", "-framerate", _fmt(fps), "-t", _fmt(d), "-i", str(cp)]
        cat = "".join(f"[{i}:v]" for i in range(len(comps)))
        fc.append(f"{cat}concat=n={len(comps)}:v=1:a=0,trim=end_frame={N},setpts=N/({_fmt(fps)}*TB),format=yuv444p,"
                  f"perspective=x0='{x0}':y0='{y0}':x1='{x1}':y1='{y0}':x2='{x0}':y2='{y1}':x3='{x1}':y3='{y1}':"
                  f"interpolation=linear:eval=frame,scale={w}:{h}:flags=lanczos,setsar=1,format=yuv420p[v]")
        media.ffmpeg(*args, "-filter_complex", ";".join(fc), "-map", "[v]", "-frames:v", str(N), "-r", _fmt(fps),
                     *media.venc("12M"), "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart", str(out))
        res = {"out": str(out), "duration_s": round(N / fps, 3), "frames": N, "size": f"{w}x{h}", "fps": fps,
               "plate": kind, "corners": [[round(x, 1), round(y, 1)] for x, y in quad], "working_size": f"{PW}x{PH}",
               "key_color": key, "screens": [s for s, _ in states], "zoom": round(z0, 3), "notes": notes}
        if not keep_screens and sdir.is_dir():
            shutil.rmtree(sdir, ignore_errors=True)
            res["screens"] = []
        return res
    finally:
        shutil.rmtree(work, ignore_errors=True)


def place_video(out, screen_video, *, plate=None, corners=None, w=1080, h=1920, fps=30.0, push=0.04, drift=True,
                frame_frac=None, mock_bg=None, full_screen=False):
    """A screen recording (phone_flow.record) on the phone: your green-screen hand still (plate) or the built-in
    mock, warped per frame, slow push-in + drift. full_screen=true: the recording itself, fitted to the canvas."""
    out = pathlib.Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    w, h, fps = int(w), int(h), float(fps)
    secs = media.duration(screen_video)
    N = max(2, int(round(secs * fps)))
    if full_screen:
        media.ffmpeg("-i", str(screen_video), "-vf", f"fps={fps:.3f},scale={w}:{h}:force_original_aspect_ratio=decrease:"
                     f"flags=lanczos,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,format=yuv420p",
                     "-frames:v", str(N), *media.venc("12M"), "-an", "-movflags", "+faststart", str(out))
        return {"out": str(out), "duration_s": round(N / fps, 3), "frames": N, "size": f"{w}x{h}", "fps": fps,
                "plate": "full screen"}
    work = pathlib.Path(tempfile.mkdtemp(prefix="ds-phone-"))
    try:
        g = _stage(work, plate, corners, w, h, fps, secs, push, drift, frame_frac, mock_bg)
        PW, PH, (tl, tr, br, bl) = g["PW"], g["PH"], g["quad"]
        x0, y0, x1, y1 = g["crop"]
        flat = max(abs(tl[1] - tr[1]), abs(bl[1] - br[1]), abs(tl[0] - bl[0]), abs(tr[0] - br[0])) < 1.5
        if flat:     # upright screen (the mock): a plain scale + place is the same picture, much faster
            sw, sh = round(tr[0] - tl[0]), round(bl[1] - tl[1])
            warp = (f"[1:v]fps={fps:.3f},tpad=stop_mode=clone:stop_duration=1,scale={sw}:{sh}:flags=lanczos,setsar=1,"
                    f"colorchannelmixer=rr=0.96:gg=0.96:bb=0.96,pad={PW}:{PH}:{round(tl[0])}:{round(tl[1])}[warp];")
        else:
            warp = (f"[1:v]fps={fps:.3f},tpad=stop_mode=clone:stop_duration=1,scale={PW}:{PH}:flags=lanczos,setsar=1,"
                    f"format=rgba,perspective=x0={tl[0]:.1f}:y0={tl[1]:.1f}:x1={tr[0]:.1f}:y1={tr[1]:.1f}:"
                    f"x2={bl[0]:.1f}:y2={bl[1]:.1f}:x3={br[0]:.1f}:y3={br[1]:.1f}:sense=destination:"
                    "interpolation=linear,colorchannelmixer=rr=0.96:gg=0.96:bb=0.96[warp];")
        fc = (warp + f"[warp][0:v]overlay=format=auto,format=yuv444p,"
              f"perspective=x0='{x0}':y0='{y0}':x1='{x1}':y1='{y0}':x2='{x0}':y2='{y1}':x3='{x1}':y3='{y1}':"
              f"interpolation=linear:eval=frame,scale={w}:{h}:flags=lanczos,setsar=1,format=yuv420p[v]")
        media.ffmpeg("-loop", "1", "-framerate", f"{fps:.3f}", "-i", str(g["keyed"]), "-i", str(screen_video),
                     "-filter_complex", fc, "-map", "[v]", "-frames:v", str(N), "-r", f"{fps:.3f}", *media.venc("12M"),
                     "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart", str(out))
        return {"out": str(out), "duration_s": round(N / fps, 3), "frames": N, "size": f"{w}x{h}", "fps": fps,
                "plate": g["kind"], "corners": [[round(x, 1), round(y, 1)] for x, y in g["quad"]],
                "key_color": g["key"], "zoom": round(g["z0"], 3)}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def pack_page(pack_dir):
    """A brand pack's phone page: (template html, page defaults incl. the photo path). pack.json:
    "phone_page": {"template": "phone_page.html", "photo": "<file in photos/>", "defaults": {...page_html args/extra}}"""
    d = pathlib.Path(pack_dir)
    meta = json.loads((d / "pack.json").read_text(encoding="utf-8")).get("phone_page")
    if not meta:
        raise ValueError(f"pack {d.name} has no phone page")
    tpl = (d / meta["template"]).read_text(encoding="utf-8")
    page = dict(meta.get("defaults") or {})
    if meta.get("photo") and (d / "photos" / meta["photo"]).is_file():
        page["photo"] = str(d / "photos" / meta["photo"])
    if meta.get("choices"):
        page["choices"] = meta["choices"]
    ph = {k: str(d / "photos" / f) for k, f in (meta.get("photos") or {}).items() if (d / "photos" / f).is_file()}
    if ph:
        page["photos"] = ph
    return tpl, page


PAGE_ARGS = ("brand", "product", "text", "field_label", "options", "photo", "price", "badge", "note", "button", "sub",
             "logo", "accent", "bar_bg", "time", "choices", "qty", "photos")


def build_page(pack_dir=None, template=None, **kw):
    """page dict for make(): pack defaults < explicit values (empty values don't override). Unknown keys go to
    the template as extra {{placeholders}}."""
    page, tpl = {}, None
    if pack_dir:
        tpl, page = pack_page(pack_dir)
    if template:
        tpl = pathlib.Path(template).read_text(encoding="utf-8")
    for k, v in kw.items():
        if v not in (None, "", [], {}):
            page[k] = v
    extra = {k: page.pop(k) for k in list(page) if k not in PAGE_ARGS}
    if extra:
        page["extra"] = extra
    if tpl is not None:
        page["template"] = tpl
    return page


def find_pack_dir(pid):
    """Pack folder when the kit runs inside the installed drama-studio package (else None)."""
    d = pathlib.Path(__file__).resolve().parents[2] / "packs" / str(pid)
    return d if (d / "pack.json").is_file() else None


def load_page_json(path):
    """CLI helper: a page.json with page_html() arguments."""
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
