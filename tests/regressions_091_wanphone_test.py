"""Regression tests for the Wan phone insert (the default [phone in-hand] path): her hand + phone + the REAL screen
rendered together on Wan 3.0 from two refs ('phone in hand product page' composite + flat 'phone screen product page').

Covers: the estimate ([phone in-hand] = Wan 720p <= 5 s, [phone] free, [phone in-hand green] = the old fallback), the
prompt (every screen UI element named, 'Do not invent any other website', no price unless real, one tap, silent), the
composite on a SYNTHETIC green-screen still (key limited to the screen, green clothes kept, thumb kept), the tool flow
(still prompt first, then composite + Wan request), the 5 s cap, the budget (refuse without / over it), the Kie request
(wan/3-0-video, 720P, audio false, reference_image_urls) and the i2v fallback (first_frame_url).

All HTTP is mocked (urllib.request.urlopen replaced; uploads stubbed); any unexpected URL fails. Zero paid calls.

  uv run python tests/regressions_091_wanphone_test.py
"""
import asyncio, io, json, os, pathlib, shutil, sys, tempfile, urllib.request

TMP = pathlib.Path(tempfile.mkdtemp(prefix="ds-091-"))
os.environ.update({"DRAMA_STUDIO_HOME": str(TMP / "home"), "KIE_API_KEY": "test-fake-kie-key-0910"})
os.environ.pop("OPENAI_API_KEY", None)
os.environ.pop("DRAMA_STUDIO_OFFLINE", None)   # the mock below is the only network; it refuses unknown URLs

from PIL import Image, ImageDraw  # noqa: E402
from mcp import Client  # noqa: E402
from drama_studio import server  # noqa: E402
from drama_studio.engine import estimate as est, kie  # noqa: E402
from drama_studio.kit.drama_kit import phone_insert as pi, phone_wan as pw  # noqa: E402

N = {"pass": 0}
HAND = "a 40-year-old woman's hands, oatmeal cardigan cuff, short unpainted nails, thin gold band"
PAGE = {"brand": "Acme", "product": "Name Bracelet", "text": "Margaret", "field_label": "Engraving",
        "options": ["Color: Gold"], "badge": "BUY 2, GET 1 FREE", "sub": "Free shipping", "button": "Add to Cart"}


def ok(cond, label, extra=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        sys.stdout.flush()
        os._exit(1)
    N["pass"] += 1


def res(r):
    if getattr(r, "structured_content", None):
        d = r.structured_content
        return d.get("result", d) if isinstance(d, dict) and set(d) == {"result"} else d
    return json.loads(r.content[0].text)


# ------------------------------------------------------------------------------------------------ synthetic media
QUAD = [(185, 268), (545, 286), (530, 1052), (166, 1034)]


def green_still(path):
    """720x1280 'photo': warm wall, a GREEN sweater below (must survive the key), a dark tilted phone body with a
    pure-green screen, and a skin-coloured thumb over the lower screen edge."""
    im = Image.new("RGB", (720, 1280), (150, 120, 90))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 1100, 720, 1280], fill=(60, 140, 60))
    d.polygon([(170, 250), (560, 270), (545, 1070), (150, 1050)], fill=(20, 20, 20))
    d.polygon(QUAD, fill=(0, 255, 0))
    d.ellipse([300, 990, 400, 1090], fill=(210, 170, 140))
    im.save(path)
    return path


def flat_screen(path):
    """A 1170x2532 'screenshot': white page, dark header and button bars (stands in for the Chrome render)."""
    im = Image.new("RGB", (1170, 2532), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 1170, 330], fill=(24, 52, 63))
    d.rectangle([60, 2100, 1110, 2270], fill=(24, 52, 63))
    im.save(path)
    return path


def inside(x, y):
    """Point inside the screen quad, shrunk a bit (edges are antialiased)."""
    cx, cy = sum(p[0] for p in QUAD) / 4, sum(p[1] for p in QUAD) / 4
    q = [(cx + (px - cx) * 0.9, cy + (py - cy) * 0.9) for px, py in QUAD]
    s = 0
    for (ax, ay), (bx, by) in zip(q, q[1:] + q[:1]):
        c = (bx - ax) * (y - ay) - (by - ay) * (x - ax)
        if c != 0:
            if s == 0:
                s = 1 if c > 0 else -1
            elif (c > 0) != (s > 0):
                return False
    return True


# ------------------------------------------------------------------------------------------------ mocked Kie HTTP
class FakeKie:
    def __init__(self):
        self.calls, self.n = [], 0

    def __call__(self, req, timeout=None):
        url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
        method = req.get_method() if isinstance(req, urllib.request.Request) else "GET"
        body = json.loads(req.data) if isinstance(req, urllib.request.Request) and req.data else None
        self.calls.append((method, url, body))
        if url == f"{kie.API}/api/v1/jobs/createTask" and method == "POST":
            self.n += 1
            return self._json({"code": 200, "msg": "success", "data": {"taskId": f"task-wan-{self.n}"}})
        raise AssertionError(f"unexpected network call: {method} {url}")

    def posts(self):
        return [c for c in self.calls if c[0] == "POST"]

    @staticmethod
    def _json(d):
        class R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.close()
        return R(json.dumps(d).encode())


# ------------------------------------------------------------------------------------------------ engine
def test_estimate():
    e = est.estimate("BEAT 1: Kitchen\nLEAH: Who is Sam?\nMARK: Nobody.\nBEAT 2: Insert [phone]\nShe orders.\n"
                     "BEAT 3: Bed [phone in-hand]\nShe orders.\nBEAT 4: Bed [phone in-hand, 9s]\nShe orders.\n"
                     "BEAT 5: Bed [phone in-hand green]\nShe orders.\n")
    t = e["takes"]
    ok(t[1]["credits"] == 0 and t[1]["model"] == "phone_insert", "0.9.1 estimate: [phone] full-screen flow stays free")
    ok(t[2]["model"] == "wan-3.0" and t[2]["resolution"] == "720p" and t[2]["seconds"] == 5 and t[2]["credits"] == 80
       and "build_phone_wan" in t[2]["billing"], "0.9.1 estimate: [phone in-hand] = one Wan 720p 5 s take, 80 cr",
       str(t[2]))
    ok(t[3]["seconds"] == 5 and t[3]["credits"] == 80, "0.9.1 estimate: a 9s tag is capped at 5 s on screen", str(t[3]))
    ok(t[4]["resolution"] == "480p" and t[4]["credits"] == 40 and "fallback" in t[4]["billing"]
       and "phone_composite" in t[4]["billing"], "0.9.1 estimate: [phone in-hand green] = the old fallback", str(t[4]))


def test_prompt():
    els = pw.screen_elements(pi.build_page(None, None, **PAGE))
    p = pw.wan_prompt(secs=5, elements=els, hand=HAND, name="June", button="Add to Cart",
                      ref_names=[pw.REF_IN_HAND, pw.REF_SCREEN])   # the green-still path (0.9.5: the fallback)
    p0 = pw.wan_prompt(secs=5, elements=els, hand=HAND, name="June")
    ok("Image1 = the scene" in p0 and "Image2 = phone screen product page" in p0 and "phone in hand" not in p0,
       "0.9.5 wan_prompt default: the scene ref + the flat screen (no green-screen composite)", p0[:300])
    for want in ("'Acme'", "'Name Bracelet'", "'Engraving' field reading 'Margaret'", "'BUY 2, GET 1 FREE' pill",
                 "'Color: Gold'", "'Add to Cart' button", "'Free shipping'", "iOS status bar",
                 "Do not invent any other website", "No prices anywhere", "Image1 = phone in hand product page",
                 "Image2 = phone screen product page", "taps the 'Add to Cart' button once", "Silent shot",
                 "5-second vertical 9:16", HAND):
        ok(want in p, f"0.9.1 wan_prompt names {want!r}", p[:400])
    ok(p.count(" taps ") == 1, "0.9.1 wan_prompt: one tap action")
    ok("PHONE_SCREEN:" in p and p.index("PHONE_SCREEN:") < p.index("SHOTS:"), "0.9.1 wan_prompt: phone_screen block")
    pp = pw.wan_prompt(secs=5, elements=pw.screen_elements(pi.build_page(None, None, **PAGE, price="$39")), hand=HAND,
                       price="$39")
    ok("The only price is '$39'" in pp and "No prices anywhere" not in pp, "0.9.1 wan_prompt: a real price only")
    i2v = pw.wan_prompt(secs=4, elements=els, hand=HAND, mode="i2v")
    ok("FIRST FRAME" in i2v and "Image1" not in i2v and "Do not invent any other website" in i2v,
       "0.9.1 wan_prompt i2v: first frame instead of refs")
    sp = pw.still_prompt("June", HAND, room="a dark guest bedroom", room_ref=True, face_ref=True)
    ok("#00FF00" in sp and "55-60%" in sp and "no finger, thumb or object covers any part of the screen" in sp
       and "ref1 = the room" in sp and "ref2 = June" in sp and HAND in sp,
       "0.9.1 still prompt: her own hand, green screen, phone 55-60%, room + face refs")
    for bad in (6, 9):
        try:
            pw.check_secs(bad)
            ok(False, f"0.9.1 check_secs({bad})")
        except ValueError as e:
            ok("<= 5 s" in str(e), f"0.9.1 5 s cap: secs={bad} refused")


def test_composite():
    d = TMP / "comp"
    d.mkdir(parents=True, exist_ok=True)
    g, scr = green_still(d / "green.png"), flat_screen(d / "screen.png")
    r = pw.composite_still(g, scr, d / "in-hand.png")
    im = Image.open(r["out"]).convert("RGB")
    ok(im.size == (720, 1280) and r["key_color"] == "0x00FF00", "0.9.1 composite_still: native size, key found", str(r))
    dev = max(abs(a - b) for c, q in zip(r["corners"], QUAD) for a, b in zip(c, q))
    ok(dev < 6, f"0.9.1 composite_still: screen corners within {dev:.1f} px")
    px = im.load()
    green = sum(1 for y in range(0, 1280, 4) for x in range(0, 720, 4)
                if inside(x, y) and px[x, y][1] > 150 and px[x, y][1] > px[x, y][0] + 60 and px[x, y][1] > px[x, y][2] + 60)
    ok(green == 0, "0.9.1 composite_still: no green left on the screen", f"green={green}")
    ok(min(px[360, 650]) > 200, "0.9.1 composite_still: the page shows on the screen", str(px[360, 650]))
    ok(px[360, 300][2] > px[360, 300][0] and max(px[360, 300]) < 120, "0.9.1 composite_still: page header in place",
       str(px[360, 300]))
    ok(px[60, 1200][1] > 120 and px[60, 1200][0] < 90, "0.9.1 composite_still: green sweater outside the phone kept",
       str(px[60, 1200]))
    ok(px[350, 1060][0] > 180, "0.9.1 composite_still: thumb over the screen edge kept", str(px[350, 1060]))
    return g, scr


# ------------------------------------------------------------------------------------------------ the tool
async def test_tool(green, screen):
    fake = FakeKie()
    real, real_up = urllib.request.urlopen, kie.upload_file
    uploads = []

    def up(key, path):
        uploads.append(str(path))
        return f"https://files.test/{len(uploads)}-{pathlib.Path(path).name}"
    urllib.request.urlopen, kie.upload_file = fake, up
    proj = TMP / "proj"
    try:
        server.enable_local_mode()
        async with Client(server.mcp) as c:
            call = lambda n, a: c.call_tool(n, a)  # noqa: E731
            tools = {t.name for t in (await c.list_tools()).tools}
            ok("build_phone_wan" in tools, "0.9.1 build_phone_wan registered (local)")
            st = res(await call("start_here", {"stage": "render"}))
            ok("build_phone_wan" in st["current"]["tools"] and "Wan" in st["current"]["do"],
               "0.9.1 start_here render: Wan phone insert is the [phone in-hand] default")
            base = {"slug": "sam", "project_dir": str(proj), "name": "June", "hand": HAND, "room": "dark guest bedroom",
                    "screen": str(screen), **PAGE}
            # 1. no green still: 0.9.5 default = r2v on the flat screen (+ scene ref), ready, nothing sent; the
            #    green-still prompt is still offered for the fallback
            r1 = res(await call("build_phone_wan", base))
            ok(r1["ready"] is True and r1["dry_run"] and "#00FF00" in r1["still"]["prompt"] and not fake.posts()
               and [pathlib.Path(x["path"]).name for x in r1["refs"]] == ["screen-product.png"]
               and r1["estimate"]["credits"] == 80, "0.9.5 build_phone_wan: r2v without a green still, 80 cr estimate",
               json.dumps(r1)[:400])
            ok("Do not invent any other website" in r1["prompt"] and "'Margaret'" in r1["prompt"]
               and pathlib.Path(r1["prompt_path"]).is_file() and pathlib.Path(r1["request_path"]).is_file(),
               "0.9.1 build_phone_wan: prompt.txt + request.json written")
            r1b = await call("build_phone_wan", {**base, "dry_run": False})
            ok(r1b.is_error and "no approved budget" in res(r1b)["reason"] and not fake.posts(),
               "0.9.5 build_phone_wan: live goes to the budget check (no green still needed)", json.dumps(res(r1b))[:300])
            # 2. 5 s cap through the tool
            r6 = await call("build_phone_wan", {**base, "secs": 6})
            ok(r6.is_error and "<= 5 s" in res(r6)["error"], "0.9.1 build_phone_wan: secs=6 refused")
            # 3. with the green still: composite + dry run through render_clip
            args = {**base, "green_still": str(green)}
            dry = res(await call("build_phone_wan", args))
            plan = dry["render"]["plan"]
            ok(dry["ready"] and pathlib.Path(dry["in_hand"]).is_file() and dry["dry_run"] and not fake.posts()
               and plan["kie_model"] == "wan/3-0-video" and plan["resolution"] == "720p" and plan["duration"] == 5
               and plan["credits"] == 80 and plan["pad_ref_video"] is False and plan["extra_input"] == {"audio": False}
               and [pathlib.Path(x).name for x in plan["image_urls"]] == ["in-hand-product.png", "screen-product.png"],
               "0.9.1 build_phone_wan dry run: composite + 2 refs, Wan 720p 5 s, 80 cr, silent", json.dumps(plan)[:500])
            req = json.loads(pathlib.Path(dry["request_path"]).read_text())
            ok(req["model"] == "wan/3-0-video" and req["input"]["resolution"] == "720P" and req["input"]["audio"] is False
               and len(req["input"]["reference_image_urls"]) == 2, "0.9.1 request.json: r2v body")
            # 4. budget: none -> refused; too small -> refused; enough -> one createTask
            r = await call("build_phone_wan", {**args, "dry_run": False})
            ok(r.is_error and "no approved budget" in res(r)["reason"] and not fake.posts(),
               "0.9.1 build_phone_wan: refused without an approved budget, nothing sent")
            await call("budget", {"action": "approve", "slug": "sam", "credits": 50, "member_confirmed": True})
            r = await call("build_phone_wan", {**args, "dry_run": False})
            ok(r.is_error and not fake.posts(), "0.9.1 build_phone_wan: refused over budget (80 > 50)",
               json.dumps(res(r))[:300])
            await call("budget", {"action": "approve", "slug": "sam", "credits": 200, "member_confirmed": True})
            live = res(await call("build_phone_wan", {**args, "dry_run": False}))
            posts = fake.posts()
            ok(live["render"]["ok"] and len(posts) == 1, "0.9.1 build_phone_wan live: one createTask", json.dumps(live)[:300])
            body = posts[0][2]
            inp = body["input"]
            ok(body["model"] == "wan/3-0-video" and inp["resolution"] == "720P" and inp["audio"] is False
               and inp["duration"] == 5 and inp["aspect_ratio"] == "9:16" and "first_frame_url" not in inp
               and inp["reference_image_urls"][0].startswith("https://files.test/")
               and inp["reference_image_urls"][0].endswith("in-hand-product.png")
               and inp["reference_image_urls"][1].endswith("screen-product.png")
               and "Do not invent any other website" in inp["prompt"] and "'Margaret'" in inp["prompt"],
               "0.9.1 Kie body: wan/3-0-video r2v, 720P, silent, uploaded refs, the screen prompt", json.dumps(body)[:500])
            bs = res(await call("budget", {"slug": "sam"}))
            ok(bs["spent_credits"] == 80, "0.9.1 ledger: 80 cr reserved for the Wan take", str(bs))
            again = res(await call("build_phone_wan", {**args, "dry_run": False}))
            ok(again["render"].get("already_submitted") and len(fake.posts()) == 1,
               "0.9.1 resubmit without reroll: nothing new sent")
            # 5. i2v fallback: the composite as first_frame_url
            i2 = res(await call("build_phone_wan", {**args, "mode": "i2v", "dry_run": False, "reroll": True,
                                                    "secs": 4}))
            body = fake.posts()[-1][2]
            ok(i2["render"]["ok"] and len(fake.posts()) == 2 and body["input"]["first_frame_url"].endswith(
                "in-hand-product.png") and "reference_image_urls" not in body["input"] and body["input"]["duration"] == 4
               and "FIRST FRAME" in body["input"]["prompt"],
               "0.9.1 i2v fallback: first_frame_url = the composite, no refs", json.dumps(body)[:400])
            ok(not any("test-fake" in json.dumps(x[2] or {}) for x in fake.calls), "0.9.1 the key never goes in a body")
            # 6. the old green-screen path is still there, as the fallback
            hp = res(await call("build_phone_hold_prompt", {"name": "June", "face_ref": str(green)}))
            ok("#00FF00" in hp["prompt"], "0.9.1 fallback: build_phone_hold_prompt still works")
            ih = res(await call("phone_insert", {"out": str(proj / "ih.mp4"), "screens": [str(screen)], "w": 480,
                                                 "h": 854, "fps": 24, "secs": 1}))
            ok(pathlib.Path(ih["out"]).is_file(), "0.9.1 phone_insert page mode unchanged")
            # 7. real Chrome path with a brand pack (skipped without Chrome)
            if pi.find_chrome():
                rc = res(await call("build_phone_wan", {"slug": "sam", "out_dir": str(TMP / "chrome"), "pack": "tulas",
                                                        "text": "June", "options": ["Color: Gold"], "hand": HAND,
                                                        "green_still": str(green), "cart": True}))
                im = Image.open(rc["screen"])
                ok(im.size == (1170, 2532) and pathlib.Path(rc["cart_screen"]).is_file()
                   and "'Morse Code Necklace'" in rc["prompt"] and "'June'" in rc["prompt"]
                   and "Image3 = phone screen cart" in rc["prompt"] and len(rc["render"]["plan"]["image_urls"]) == 3,
                   "0.9.1 pack page via Chrome: product + cart screens, 3 refs", json.dumps(rc)[:300])
                top = im.crop((0, 0, 1170, 160)).convert("L").resize((1, 1)).getpixel((0, 0))
                bot = im.crop((0, 2532 - 120, 1170, 2532)).convert("L").resize((1, 1)).getpixel((0, 0))
                ok(bot > 235 and abs(bot - top) > 3, "0.9.1 render_page: no stray status bar at the bottom",
                   f"top={top} bottom={bot}")
            else:
                print("SKIP pack page via Chrome (no Chrome on this machine)")
    finally:
        urllib.request.urlopen, kie.upload_file = real, real_up


def main():
    test_estimate()
    test_prompt()
    g, scr = test_composite()
    asyncio.run(test_tool(g, scr))
    print(f"ALL PASS ({N['pass']} checks)")
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
