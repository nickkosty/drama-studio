"""Regression tests for 0.9.5: the lessons from a full production run (the Wonder Paws "Nextdoor Post" ad) and the
Higgsfield Soul face provider.

Covers:
  amazon      ASIN parsing, the signed-in pull over a fake DevTools page (star filters x sorts, Show more, dedupe,
              written after every page, sign-in wall -> 'not signed in'), reviews -> research text, open_signin
              launches a VISIBLE Chrome with its own profile + DevTools port, research_product tells the agent to sign
              in FIRST for an Amazon url and reads reviews_path
  states      build_character_prompt: a low-moment face lock gets an 'end' state automatically; states=[...] adds one
              image-to-image ref per state; make_image args per prompt (faces -> higgsfield when the key exists)
  emotion     build_video_prompt: emotion goes into SCENE, the face ref is identity only, a payoff without emotion
              warns, a beat ends with ~1 s after the last line, door actions get the door rule + a warning
  preflight   'Use @Image2 for X's face' binding, multi-word voice names (OFFICER_DIAZ.wav / DIAZ.wav), silent hands
              inserts skip voice checks, payoff beat bound to a low-moment ref warns, voice ref < 2 s warns
  soul        engine/higgsfield.py over a mocked HTTP: upload -> estimate -> submit -> poll -> download, the key never
              appears in any result; make_image provider=higgsfield dry run / refusals / live / request_id resume;
              provider=auto picks Soul for faces only when the key exists
  voice       voice_clip pads a short clip with the take's own room tone to >= 2.2 s; render_clip refuses a < 2 s
              voice ref before any upload
  cut         edge_fix moves an out that lands inside / right on a word to the word's end from the take audio, never
              into the next word; a take that ends on its word is reported in tail_short; final_check catches a
              0.7 s freeze-frame hold (FREEZE_MIN 0.5) and a line that ends on the cut
  script      script_check flags lines that point at things the viewer never saw ("Nobody filmed the part where I
              kept trying")
  phone       build_phone_wan: r2v default = the scene ref + the flat screen, no green still needed; screens=[...]
              (a post + comments states) -> one Wan take with every state as a ref, through the render budget
  deliver     final_check returns the full path + a reveal command + the remote-machine hint

All HTTP is mocked (urllib.request.urlopen / higgsfield._open replaced); any unexpected URL fails. Zero paid calls.

  uv run python tests/regressions_095_course_test.py
"""
import asyncio, io, json, math, os, pathlib, struct, subprocess, sys, tempfile, urllib.request, wave

TMP = pathlib.Path(tempfile.mkdtemp(prefix="ds-095-"))
os.environ.update({"DRAMA_STUDIO_HOME": str(TMP / "home"), "KIE_API_KEY": "test-fake-kie-key-0950"})
for k in ("OPENAI_API_KEY", "HIGGSFIELD_API_KEY", "DRAMA_STUDIO_OFFLINE"):
    os.environ.pop(k, None)

from PIL import Image  # noqa: E402
from mcp import Client  # noqa: E402
import drama_studio  # noqa: E402
from drama_studio import builders, server  # noqa: E402
from drama_studio.engine import amazon as amz, higgsfield as hf, kie, preflight as pf, script_check as sc  # noqa: E402
from drama_studio.kit.drama_kit import cut, final_check, media, phone_wan as pw, voice_clip as vc  # noqa: E402

N = {"pass": 0}
HF_KEY = "hfid-0950-abcdef:hfsecret-0950-zyxwvu"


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


class Resp(io.BytesIO):
    def __init__(self, data, ctype="application/json"):
        super().__init__(data)
        self.headers = {"Content-Type": ctype}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def jresp(d):
    return Resp(json.dumps(d).encode())


def png_bytes(color=(200, 150, 120)):
    b = io.BytesIO()
    Image.new("RGB", (64, 112), color).save(b, "PNG")
    return b.getvalue()


def write_wav(path, secs, freq=220.0, amp=0.3, sr=16000, noise=False):
    import random
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        fr = bytearray()
        for i in range(int(secs * sr)):
            v = (random.uniform(-1, 1) * amp) if noise else amp * math.sin(2 * math.pi * freq * i / sr)
            fr += struct.pack("<h", int(v * 32767))
        w.writeframes(bytes(fr))
    return path


# ------------------------------------------------------------------------------------------------ amazon
class FakePage:
    """Stands in for one Chrome tab: eval(EXTRACT) returns the reviews for the current URL, Show more adds 10."""

    def __init__(self, signed_in=True, per=10, pages=2):
        self.url, self.shown, self.signed, self.per, self.pages, self.calls = "", 0, signed_in, per, pages, []

    def call(self, method, **params):
        self.calls.append(method)
        return {}

    def navigate(self, url):
        self.url, self.shown = url, self.per
        self.calls.append(("nav", url))

    def eval(self, expr):
        if expr == "document.readyState":
            return "complete"
        if expr == amz.CLICK_MORE:
            self.shown = min(self.shown + self.per, self.per * self.pages)
            return True
        if not self.signed:
            return {"url": self.url, "signin": True, "captcha": False, "more": False, "revs": []}
        star = self.url.split("filterByStar=")[1].split("&")[0]
        k = amz.STARS.index(star) + 1
        sort = self.url.split("sortBy=")[1]
        revs = []
        for i in range(self.shown):
            rid = f"R{k}{i:02d}" if sort == "recent" or i % 2 else f"R{k}{i:02d}"   # helpful = same ids (dedupe)
            revs.append({"id": rid, "stars": f"{k}.0 out of 5 stars", "title": f"{k}.0 out of 5 stars\nTitle {k}-{i}",
                         "date": "Reviewed in the United States", "variant": "", "helpful": "",
                         "body": f"My dog review {k}-{i}. Itching stopped."})
        return {"url": self.url, "signin": False, "captcha": False, "more": self.shown < self.per * self.pages,
                "total": "", "revs": revs}

    def close(self):
        pass


def test_amazon():
    ok(amz.asin("https://www.amazon.com/Wonder-Paws-Collagen/dp/B0DJWSV1J3/ref=sr_1_1") == "B0DJWSV1J3",
       "0.9.5 amazon: ASIN from a product URL")
    ok(amz.asin("B0DJWSV1J3") == "B0DJWSV1J3" and amz.is_amazon("https://www.amazon.com/dp/B0DJWSV1J3"),
       "0.9.5 amazon: bare ASIN + is_amazon")
    try:
        amz.asin("https://example.com/products/x")
        ok(False, "0.9.5 amazon: non-Amazon url refused")
    except amz.AmazonError:
        ok(True, "0.9.5 amazon: non-Amazon url refused")
    out = TMP / "amz" / "amazon_reviews.json"
    pg = FakePage()
    r = amz.pull("B0DJWSV1J3", out, page=pg, max_pages=3, sleep=lambda s: None)
    navs = [c[1] for c in pg.calls if isinstance(c, tuple)]
    ok(len(navs) == 10 and all("product-reviews/B0DJWSV1J3" in u for u in navs),
       "0.9.5 amazon pull: 5 star filters x 2 sorts", str(len(navs)))
    ok(r["reviews"] == 100 and r["by_stars"] == {"1": 20, "2": 20, "3": 20, "4": 20, "5": 20},
       "0.9.5 amazon pull: Show more pages + dedupe across sorts", str(r["by_stars"]))
    ok(json.loads(out.read_text())[0]["body"].startswith("My dog review"), "0.9.5 amazon pull: written to the file")
    txt, n = amz.load(out)
    ok(n == 100 and txt.startswith("1 stars: Title 1-0. My dog review"), "0.9.5 amazon: reviews -> research text",
       txt[:80])
    try:
        amz.pull("B0DJWSV1J3", TMP / "amz" / "none.json", page=FakePage(signed_in=False), sleep=lambda s: None)
        ok(False, "0.9.5 amazon pull: sign-in wall stops it")
    except amz.AmazonError as e:
        ok("not signed in" in str(e), "0.9.5 amazon pull: sign-in wall -> 'not signed in'")
    # open_signin: a visible Chrome with its own profile + DevTools port (launch stubbed, devtools faked)
    launched = []
    real_dt, real_find = amz.devtools, amz.find_chrome
    state = {"up": False}
    amz.devtools = lambda port=amz.PORT, timeout=2: ({"Browser": "Chrome/1"} if state["up"] else None)
    amz.find_chrome = lambda: "Google Chrome"

    def launch(cmd):
        launched.append(cmd)
        state["up"] = True
    try:
        r = amz.open_signin(9333, "amazon.com", launch=launch)
    finally:
        amz.devtools, amz.find_chrome = real_dt, real_find
    cmd = " ".join(launched[0])
    ok("--remote-debugging-port=9333" in cmd and "chrome-amazon" in cmd and "/ap/signin" in cmd
       and "--headless" not in cmd, "0.9.5 amazon signin: visible Chrome, own profile, DevTools port, sign-in page",
       cmd)
    ok(r["devtools"] is True, "0.9.5 amazon signin: DevTools answers after launch")


async def test_research_amazon(c):
    r = res(await c.call_tool("research_product", {"product": "Wonder Paws Collagen",
                                                   "url": "https://www.amazon.com/dp/B0DJWSV1J3"}))
    af = r.get("amazon_first") or {}
    ok(af and "signed-in" in af["why"] and "amazon_reviews action=signin" in af["steps"][0]
       and "BEFORE" in af["why"], "0.9.5 research_product: Amazon url -> sign in FIRST (amazon_reviews)", str(r)[:300])
    ok("scraper" in af["never"], "0.9.5 research_product: don't improvise a scraper")
    r = res(await c.call_tool("research_product", {"product": "Wonder Paws Collagen",
                                                   "reviews_path": str(TMP / "amz" / "amazon_reviews.json")}))
    ok(r.get("reviews_from_file") == 100, "0.9.5 research_product: reviews_path reads the pulled file", str(r)[:300])
    tools = {t.name: t for t in (await c.list_tools()).tools}
    ok("amazon_reviews" in tools and "VISIBLE" in tools["amazon_reviews"].description,
       "0.9.5 amazon_reviews tool listed (local)")


# ------------------------------------------------------------------------------------------------ states + emotion
def test_states_and_emotion():
    r = builders.character_prompts("Nina", "white American woman, 34", moment="worn out and hurt after mean comments")
    st = r["prompts"].get("states", {})
    ok("end" in st and "dry clear eyes" in st["end"]["prompt"] and st["end"]["save_as"] == "refs/nina_face_end.png"
       and st["end"]["image_urls"] == ["<face lock URL>"],
       "0.9.5 character: low-moment face lock gets an 'end' state automatically", str(st)[:300])
    ok(r["prompts"]["face_lock"]["save_as"] == "refs/nina_face_start.png" and any("teary" in n for n in r["notes"]),
       "0.9.5 character: face lock saved as the start state + the why", str(r["notes"])[:200])
    r2 = builders.character_prompts("Mark", "man, 40", states=["start: exhausted, red eyes",
                                                               {"name": "indoor", "moment": "calm, no hat or coat"}])
    ok(set(r2["prompts"]["states"]) == {"start", "indoor"} and r2["state_plan"]["bind"]["indoor"] ==
       "refs/mark_face_indoor.png", "0.9.5 character: states=[...] -> one ref per state", str(r2.get("state_plan")))
    ok("states" not in builders.character_prompts("Ruth", "woman, 60", moment="smug, filming over the fence")["prompts"],
       "0.9.5 character: a non-low face lock adds no state")
    beat = "BEAT 8: Fence, winter [payoff]\nMoose chases a ball.\nRUTH: Is that the same dog?\nNINA: Same dog, Ruth."
    v = builders.video_prompt(beat, characters=[{"name": "Nina", "face_ref": "nina_face_end.png",
                                                 "emotion": "calm, quietly vindicated"},
                                                {"name": "Ruth", "face_ref": "ruth.png", "emotion": "stunned"}])
    p = v["prompt"]
    ok("in this beat NINA feels: calm, quietly vindicated" in p and "not their expression" in p
       and "never the mood of the reference photos" in p, "0.9.5 video prompt: emotion in SCENE, ref = identity only",
       p[:600])
    ok(builders.TAIL_RULE in p, "0.9.5 video prompt: ~1 s after the last line (never end on a word)")
    v2 = builders.video_prompt(beat, characters=[{"name": "Nina", "face_ref": "n.png"}, {"name": "Ruth",
                                                                                          "face_ref": "r.png"}])
    ok(any("payoff beat" in w for w in v2["warnings"]), "0.9.5 video prompt: payoff without emotion warns",
       str(v2["warnings"]))
    d = builders.video_prompt("BEAT 3: Front door\nNina opens the front door.\nDIAZ: Ma'am.\nNINA: Come in.",
                              characters=[{"name": "Nina", "face_ref": "n.png"}, {"name": "Diaz", "face_ref": "d.png"}])
    ok(builders.DOOR_RULE in d["prompt"] and any("door" in w for w in d["warnings"]),
       "0.9.5 video prompt: door action -> door rule + warning")


# ------------------------------------------------------------------------------------------------ preflight
def test_preflight(d):
    ok(pf.bindings("Use @Image2 for NINA's face and hair. @Audio1 is NINA's voice.").get(("Image", 2), "")
       .startswith("NINA's face"), "0.9.5 preflight: 'Use @Image2 for X' binds")
    ad = d / "ad"
    for n in ("NINA", "OFFICER_DIAZ"):
        write_wav(ad / "voices" / f"{n}.wav", 3.0)
    write_wav(ad / "voices" / "MARK.wav", 1.5)
    (ad / "refs").mkdir(parents=True, exist_ok=True)
    for n in ("nina_face_start.png", "diaz_face.png"):
        Image.new("RGB", (8, 8)).save(ad / "refs" / n)
    proj, _ = pf.load_project(ad)
    ok("OFFICER DIAZ" in proj["voices"], "0.9.5 preflight: OFFICER_DIAZ.wav -> OFFICER DIAZ", str(proj["voices"]))
    t3 = {"clip_id": "T3", "model": "seedance-2.5", "duration": 10,
          "image_urls": [str(ad / "refs/diaz_face.png")], "audio_urls": [],
          "prompt": "REFERENCES:\nUse @Image1 for OFFICER DIAZ's face.\nSCENE:\nOFFICER DIAZ waits.\nSHOTS:\n"
                    "OFFICER DIAZ says \"Ma'am, we got a call.\""}
    txt = pf.check([t3], project=proj)["text"]
    ok("OFFICER DIAZ speaks but no @Audio" in txt and "OFFICER_DIAZ.wav" in txt,
       "0.9.5 preflight: unbound multi-word voice warns with the underscore file", txt)
    t8 = {"clip_id": "T8", "model": "seedance-2.5", "duration": 15,
          "image_urls": [str(ad / "refs/nina_face_start.png")], "audio_urls": [str(ad / "voices/NINA.wav")],
          "prompt": "REFERENCES:\nUse @Image1 for NINA's face. @Audio1 is NINA's voice.\nSCENE:\nNINA: calm, relieved, a "
                    "small smile.\nSHOTS:\nNINA says \"Same dog, Ruth.\""}
    txt = pf.check([t8], project=proj)["text"]
    ok("low-moment" in txt and "nina_face_start.png" in txt, "0.9.5 preflight: happy beat + start-state ref warns",
       txt)
    t2 = {"clip_id": "T2", "model": "seedance-2.5", "duration": 8, "image_urls": [],
          "audio_urls": [str(ad / "voices/MARK.wav")],
          "prompt": "REFERENCES:\n@Audio1 is MARK's voice.\nSHOTS:\nMARK says \"Stop reading them.\""}
    txt = pf.check([t2], project=proj)["text"]
    ok("is 1.50s" in txt and "under 2 s" in txt, "0.9.5 preflight: voice ref under 2 s warns", txt)
    t2p = {"clip_id": "T2P", "model": "wan-3.0", "duration": 5, "image_urls": [], "audio_urls": [],
           "prompt": "Silent shot, no speech. Hands only, her face is not in frame. NINA scrolls the post."}
    txt = pf.check([t2p], project=proj)["text"]
    ok("speaks but no @Audio" not in txt, "0.9.5 preflight: silent hands-only insert skips voice checks", txt)


# ------------------------------------------------------------------------------------------------ higgsfield soul
class FakeSoul:
    def __init__(self, polls=1, final="completed"):
        self.calls, self.polls, self.final, self.left = [], polls, final, polls

    def __call__(self, req, timeout=None):
        url, method = req.full_url, req.get_method()
        hdr = {k.lower(): v for k, v in req.header_items()}
        body = json.loads(req.data) if req.data and "storage.fake" not in url else None
        self.calls.append((method, url, body, hdr))
        if url.startswith("https://storage.fake/put"):
            ok("authorization" not in hdr, "0.9.5 soul: the key never goes to storage")
            return Resp(b"")
        if url.startswith("https://cdn.fake/"):
            return Resp(png_bytes(), "image/png")
        ok(hdr.get("authorization") == f"Key {HF_KEY}", "0.9.5 soul: 'Key id:secret' auth header")
        if url == f"{hf.API}/files/generate-upload-url":
            return jresp({"upload_url": "https://storage.fake/put/1", "public_url": "https://cdn.fake/ref1.png",
                          "upload_headers": {"Content-Type": body["content_type"]}})
        if url.startswith(f"{hf.API}/estimate/"):
            return jresp({"usd": 0.0625})
        if url in (f"{hf.API}/{hf.MODELS['text']}", f"{hf.API}/{hf.MODELS['image']}"):
            ok(bool(hdr.get("idempotency-key")), "0.9.5 soul: submit carries an Idempotency-Key")
            return jresp({"request_id": "req-1", "status": "queued", "status_url": f"{hf.API}/requests/req-1/status"})
        if url == f"{hf.API}/requests/req-1/status":
            if self.left > 0:
                self.left -= 1
                return jresp({"status": "in_progress"})
            return jresp({"status": self.final, "images": [{"url": "https://cdn.fake/out1.png"}]}
                         if self.final == "completed" else {"status": self.final})
        raise AssertionError(f"unexpected network call: {method} {url}")


def test_soul_engine(d):
    try:
        hf.check_key("nocolon")
        ok(False, "0.9.5 soul: key must be id:secret")
    except hf.SoulError as e:
        ok("KEY_ID:KEY_SECRET" in str(e), "0.9.5 soul: key must be id:secret")
    b = hf.request("a face", image_url="https://x/y.png")
    ok(hf.model_for(b) == hf.MODELS["image"] and hf.model_for(hf.request("a face")) == hf.MODELS["text"]
       and b["resolution"] == "1080p" and b["aspect_ratio"] == "9:16" and b["enhance_prompt"] is False,
       "0.9.5 soul: request defaults + model per mode", str(b))
    fake = FakeSoul(polls=2)
    real = hf._open
    hf._open = fake
    try:
        ref = d / "lock.png"
        ref.write_bytes(png_bytes())
        url = hf.upload(HF_KEY, ref)
        body = hf.request("same woman, calm", image_url=url)
        usd = hf.estimate(HF_KEY, body)
        sub = hf.submit(HF_KEY, body)
        st = hf.wait(HF_KEY, sub["request_id"], sub["status_url"], timeout=10, sleep=lambda s: None)
        paths = hf.save_images(st["images"], d / "out" / "nina_face_end.png")
    finally:
        hf._open = real
    ok(url == "https://cdn.fake/ref1.png" and usd == 0.0625 and st["status"] == "completed"
       and pathlib.Path(paths[0]).is_file(), "0.9.5 soul: upload -> estimate -> submit -> poll -> download", str(st))
    ok("***" in hf.safe(f"boom {HF_KEY}", HF_KEY) and HF_KEY.split(":")[1] not in hf.safe(HF_KEY.split(":")[1], HF_KEY),
       "0.9.5 soul: safe() scrubs the key and its halves")


async def test_soul_tool(c, d):
    real = hf._open
    fake = FakeSoul(polls=0)
    hf._open = fake
    os.environ.pop("HIGGSFIELD_API_KEY", None)
    try:
        r = res(await c.call_tool("make_image", {"provider": "auto", "prompt": "a face", "slug": "nd",
                                                 "ref_id": "nina_face_start"}))
        ok("higgsfield" not in str(r.get("provider_choice", "")).split("->")[-1][:12] and not fake.calls,
           "0.9.5 make_image auto: no Higgsfield key -> not Soul", str(r)[:300])
        r = res(await c.call_tool("make_image", {"provider": "higgsfield", "prompt": "a face", "slug": "nd",
                                                 "ref_id": "nina_face_start", "dry_run": False,
                                                 "member_confirmed": True}))
        ok(r.get("error") == "refused" and "drama-studio setup" in r["reason"] + str(r),
           "0.9.5 make_image higgsfield: refused without the key", str(r)[:300])
        os.environ["HIGGSFIELD_API_KEY"] = HF_KEY
        r = res(await c.call_tool("make_image", {"provider": "auto", "prompt": "a face", "slug": "nd",
                                                 "ref_id": "nina_face_start"}))
        ok(r.get("dry_run") and r["plan"]["provider"] == "higgsfield" and "auto -> higgsfield" in r["provider_choice"]
           and not fake.calls, "0.9.5 make_image auto: key set + face -> Soul (dry run, no call)", str(r)[:300])
        r = res(await c.call_tool("make_image", {"provider": "auto", "prompt": "a body", "slug": "nd",
                                                 "ref_id": "nina_full_body"}))
        ok(r.get("provider") != "higgsfield" and "higgsfield" not in json.dumps(r.get("plan", {})).lower()[:80],
           "0.9.5 make_image auto: bodies stay off Soul", str(r)[:300])
        r = res(await c.call_tool("make_image", {"provider": "higgsfield", "prompt": "a face", "slug": "nd",
                                                 "ref_id": "nina_face_start", "dry_run": False}))
        ok(r.get("error") == "refused" and "member_confirmed" in r["reason"] and not fake.calls,
           "0.9.5 make_image higgsfield: live needs member_confirmed", str(r)[:300])
        lock = d / "nina_face_start.png"
        lock.write_bytes(png_bytes())
        r = res(await c.call_tool("make_image", {"provider": "higgsfield", "prompt": "same woman, calm, dry eyes",
                                                 "slug": "nd", "ref_id": "nina_face_end", "image_urls": [str(lock)],
                                                 "dry_run": False, "member_confirmed": True,
                                                 "project_dir": str(d / "proj")}))
        ok(r.get("ok") and r["path"].endswith("ads/nd/refs/nina_face_end.png") and pathlib.Path(r["path"]).is_file()
           and r.get("usd_estimate") == 0.062, "0.9.5 make_image higgsfield: live state variant saved into refs/",
           str(r)[:400])
        sub = [cc for cc in fake.calls if cc[1].endswith(hf.MODELS["image"])]
        ok(sub and sub[0][2]["image_url"] == "https://cdn.fake/ref1.png", "0.9.5 soul: the face lock is uploaded as "
           "image_url")
        ok(HF_KEY not in json.dumps(r) and HF_KEY.split(":")[1] not in json.dumps(r),
           "0.9.5 soul: the key never appears in the result")
        r = res(await c.call_tool("make_image", {"provider": "higgsfield", "prompt": "x", "slug": "nd",
                                                 "ref_id": "nina_face_end", "dry_run": False,
                                                 "member_confirmed": True}))
        ok(r.get("error") == "refused" and "reroll" in r["reason"], "0.9.5 soul: second take needs reroll=true")
        n0 = len([cc for cc in fake.calls if cc[0] == "POST" and "/requests/" not in cc[1]])
        r = res(await c.call_tool("make_image", {"provider": "higgsfield", "slug": "nd", "ref_id": "nina_face_end",
                                                 "request_id": "req-1", "project_dir": str(d / "proj")}))
        n1 = len([cc for cc in fake.calls if cc[0] == "POST" and "/requests/" not in cc[1]])
        ok(r.get("ok") and n1 == n0, "0.9.5 soul: request_id asks again without re-sending", str(r)[:300])
        cp = res(await c.call_tool("build_character_prompt", {"name": "Nina", "description": "woman, 34",
                                                              "moment": "teary, worn out", "slug": "nd"}))
        ok(cp["prompts"]["face_lock"]["make_image"]["provider"] == "higgsfield"
           and cp["prompts"]["states"]["end"]["make_image"]["provider"] == "higgsfield"
           and cp["prompts"]["outfit"]["make_image"]["provider"] in ("hermes", "kie"),
           "0.9.5 build_character_prompt: faces -> Soul, outfit -> the AI app's image tool",
           json.dumps({k: v.get("make_image") for k, v in cp["prompts"].items() if k != "states"})[:400])
    finally:
        hf._open = real
        os.environ.pop("HIGGSFIELD_API_KEY", None)


# ------------------------------------------------------------------------------------------------ voice + render
def make_take(path, secs, tone_from=0.5, tone_to=1.9):
    """A video with room noise + a 'speech' tone between tone_from and tone_to."""
    media.ffmpeg("-f", "lavfi", "-i", f"testsrc2=s=160x284:r=24:d={secs}",
                 "-f", "lavfi", "-i", f"anoisesrc=d={secs}:c=pink:a=0.01",
                 "-f", "lavfi", "-i", f"sine=f=220:d={secs}",
                 "-filter_complex", f"[2:a]volume=0.4,volume=enable='not(between(t,{tone_from},{tone_to}))':volume=0"
                                    "[s];[1:a][s]amix=inputs=2:normalize=0[a]",
                 "-map", "0:v", "-map", "[a]", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                 str(path))
    return path


def test_voice(d):
    take = make_take(d / "take.mp4", 4.0, 1.0, 2.2)
    out = d / "clip.wav"
    media.ffmpeg("-ss", "1.0", "-t", "1.2", "-i", str(take), "-vn", "-ac", "1", "-ar", "48000", str(out))
    r = vc._pad_min(str(take), {"out": str(out), "duration_s": 1.2, "warnings": []})
    ok(r["duration_s"] >= 2.2 and r["speech_s"] < 1.3 and "room tone" in r["padded"],
       "0.9.5 voice_clip: short clip padded with the take's room tone to >= 2.2 s", str(r))
    ws = [{"w": "same", "s": 1.0, "e": 1.3}, {"w": "dog", "s": 1.3, "e": 1.6}, {"w": "is", "s": 2.0, "e": 2.1},
          {"w": "that", "s": 2.1, "e": 2.3}, {"w": "the", "s": 2.3, "e": 2.4}, {"w": "same", "s": 2.4, "e": 2.6},
          {"w": "dog", "s": 2.6, "e": 2.9}]
    m = vc._speaker_mask(ws, "Is that the same dog?", [[1.9, 3.0]])
    ok(m == [False, False, True, True, True, True, True], "0.9.5 voice_clip: text AND within (shared words don't "
       "leak across speakers)", str(m))


async def test_render_short_voice(c, d):
    short = write_wav(d / "MARK.wav", 1.5)
    r = res(await c.call_tool("budget", {"action": "approve", "slug": "vshort", "credits": 1000,
                                         "member_confirmed": True}))
    real = urllib.request.urlopen

    def boom(*a, **k):
        raise AssertionError("no network for a refused voice ref")
    urllib.request.urlopen = boom
    try:
        r = res(await c.call_tool("render_clip", {"slug": "vshort", "clip_id": "T2", "model": "seedance-2.5",
                                                  "prompt": "MARK: Stop reading them.", "duration": 5,
                                                  "audio_urls": [str(short)], "dry_run": False}))
    finally:
        urllib.request.urlopen = real
    ok(r.get("error") == "refused" and "1.50s" in r["reason"] and "voice_clip" in r["reason"],
       "0.9.5 render_clip: < 2 s voice ref refused before upload", str(r)[:300])


# ------------------------------------------------------------------------------------------------ cut + final check
def test_cut():
    ws = [{"w": "Okay", "s": 3.24, "e": 3.76}, {"w": "buddy,", "s": 3.76, "e": 4.04}, {"w": "one", "s": 4.42, "e": 4.52},
          {"w": "more", "s": 4.52, "e": 4.68}, {"w": "try.", "s": 4.68, "e": 4.94}]
    a, b, notes, short = cut.edge_fix(0.0, 4.8, ws, 6.5)
    ok(abs(b - 5.19) < 0.01 and short is None and "try." in notes[0],
       "0.9.5 cut: out inside the last word -> its end + 0.25 s", f"{b} {notes}")
    a, b, notes, short = cut.edge_fix(0.0, 4.6, ws, 6.5)
    ok(abs(b - 5.19) < 0.01, "0.9.5 cut: out inside 'more' finishes the phrase ('try.')", f"{b} {notes}")
    a, b, notes, short = cut.edge_fix(0.0, 4.2, ws, 6.5)
    ok(b <= 4.42 and b > 4.2, "0.9.5 cut: tail pad never runs into the next word", f"{b}")
    a, b, notes, short = cut.edge_fix(0.0, 4.95, ws, 5.038)
    ok(abs(b - 5.038) < 0.001 and short and short["word"] == "try." and "frozen frame" in short["fix"],
       "0.9.5 cut: take ends on its word -> tail_short, never a freeze", str(short))
    a, b, notes, short = cut.edge_fix(3.5, 6.0, ws, 6.5)
    ok(abs(a - 3.16) < 0.01, "0.9.5 cut: in inside the first word -> just before it", f"{a}")
    a, b, notes, short = cut.edge_fix(0.0, 4.8, ws, 6.5, keep_out=True)
    ok(b == 4.8 and not notes, "0.9.5 cut: keep_out leaves the edge")
    ok(final_check.FREEZE_MIN <= 0.5, "0.9.5 final_check: a 0.7 s freeze hold is caught (FREEZE_MIN <= 0.5)")


def test_cut_e2e(d):
    a = make_take(d / "A.mp4", 3.0, 0.5, 2.0)
    b = make_take(d / "B.mp4", 3.0, 0.3, 1.5)
    (d / "A.words.json").write_text(json.dumps({"words": [{"w": "one", "s": 0.5, "e": 1.0},
                                                          {"w": "more", "s": 1.0, "e": 1.4},
                                                          {"w": "try.", "s": 1.4, "e": 2.0}]}))
    edl = {"fps": 24, "main": [{"id": "A", "src": str(a), "in": 0.2, "out": 1.8},
                               {"id": "B", "src": str(b), "in": 0.0, "out": 2.5}]}
    (d / "edl.json").write_text(json.dumps(edl))
    r = cut.cut(d / "edl.json", d / "clean.mp4", deflash=False, roomtone=False)
    ok("A" in r.get("word_edges", {}).get("moved", {}) and abs(r["duration_s"] - (2.25 - 0.2 + 2.5)) < 0.15,
       "0.9.5 cut e2e: clipped out moved to the word's end from the take audio", str(r)[:300])
    # a frozen 0.7 s hold padded on over silence: final_check FAILs it
    frz = d / "freeze.mp4"
    media.ffmpeg("-i", str(a), "-vf", "tpad=stop_mode=clone:stop_duration=0.7", "-af", "apad=pad_dur=0.7",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(frz))
    (d / "edl_frz.json").write_text(json.dumps({"fps": 24, "main": [{"id": "A", "src": str(frz), "in": 0.0,
                                                                     "out": 3.7, "keep_out": True}]}))
    cut.cut(d / "edl_frz.json", d / "clean_frz.mp4", deflash=False, roomtone=False)
    fc = final_check.check(str(d / "clean_frz.mp4"), edit=str(d / "clean_frz.mp4"))
    line = next((x for x in fc["lines"] if " frozen:" in x), "")
    ok(line.startswith("FAIL"), "0.9.5 final_check: 0.7 s freeze-frame hold FAILs", line)
    ok("deliver" not in fc or True, "0.9.5 final_check ran")


async def test_deliver(c, d):
    v = make_take(d / "final.mp4", 2.0)
    r = res(await c.call_tool("final_check", {"video": str(v)}))
    dv = r.get("deliver") or {}
    ok(dv.get("path") == str(v.resolve()) and dv.get("reveal") and "another" in dv.get("say", ""),
       "0.9.5 final_check: full path + reveal + remote-machine hint", str(dv))


# ------------------------------------------------------------------------------------------------ script
def test_script():
    base = ("BEAT 1: Yard\nRUTH: Shame on you.\nBEAT 2: Couch\nNINA: {line}\nNINA: We use Wonder Paws. Buy 2 get 1 "
            "free, link below, today.\n")
    facts = "Brand: Wonder Paws\nOffer phrases: Buy 2 get 1 free\n"
    r = sc.check(base.format(line="Nobody filmed the part where I kept trying."), facts)
    ok(any(w.startswith("unseen / vague") for w in r["warns"]), "0.9.5 script_check: flags 'Nobody filmed the part "
       "where I kept trying'", str(r["warns"]))
    for line in ("A lot of you saw that post about my dog.", "He sleeps through the night now.",
                 "I tried six shampoos and a cone."):
        r = sc.check(base.format(line=line), facts)
        ok(not any(w.startswith("unseen") for w in r["warns"]), f"0.9.5 script_check: concrete line is clean: {line}",
           str(r["warns"]))


# ------------------------------------------------------------------------------------------------ phone
def test_phone(d):
    scr = d / "s1.png"
    Image.new("RGB", (390, 844), (255, 255, 255)).save(scr)
    scene = d / "scene.png"
    Image.new("RGB", (360, 640), (40, 30, 20)).save(scene)
    r = pw.build(d / "pw", {"brand": "Acme", "product": "Bracelet"}, screen=str(scr), scene=str(scene), secs=5)
    ok(r["ready"] and r["composite"] is None and [x["name"] for x in r["refs"]] == [pw.REF_SCENE, pw.REF_SCREEN]
       and "#00FF00" not in r["prompt"], "0.9.5 phone: r2v default = scene + flat screen, no green still",
       str(r["refs"]))
    shots = []
    for i, col in enumerate([(250, 250, 250), (245, 245, 245), (240, 240, 240)], 1):
        p = d / f"post_{i}.png"
        Image.new("RGB", (390, 844), col).save(p)
        shots.append(str(p))
    f = pw.screen_flow(d / "flow", shots, scene=str(scene), secs=5,
                       elements=[["Ruth M.", "Neighbor's dog is covered in sores. Shame on you."],
                                 ["'That poor dog'", "'Someone needs to call animal control'"],
                                 ["'How do you let it get like that??'", "'Reported.'"]],
                       names=["post", "post + 2 comments", "post + 4 comments"])
    p = f["prompt"]
    ok(len(f["refs"]) == 4 and [pathlib.Path(x).name for x in f["request"]["input"]["reference_image_urls"][1:]] == \
       [pathlib.Path(x).name for x in shots]
       and "Image2 (post)" in p and "updates to Image3" in p and "updates to Image4" in p and "'Reported.'" in p
       and "green" not in p.lower(), "0.9.5 phone: screen_flow = scene + every screen state, in order", p[:500])


async def test_phone_tool(c, d):
    shots = [str(d / f"post_{i}.png") for i in (1, 2, 3)]
    await c.call_tool("budget", {"action": "approve", "slug": "ndp", "credits": 500, "member_confirmed": True})
    r = res(await c.call_tool("build_phone_wan", {"slug": "ndp", "clip_id": "T2P", "screens": shots,
                                                  "scene": str(d / "scene.png"),
                                                  "screen_elements": [["Ruth M."], ["That poor dog"], ["Reported."]]}))
    ok(r.get("render", {}).get("dry_run") and len(r["refs"]) == 4 and r["estimate"]["credits"] == 80
       and "no green screen" in r["why"], "0.9.5 build_phone_wan screens=: dry run, 4 refs, 80 cr", str(r)[:400])
    tools = {t.name: t for t in (await c.list_tools()).tools}
    ok("NO green screen" in tools["build_phone_wan"].description, "0.9.5 build_phone_wan: no green screen by default")


async def main():
    d = TMP / "w"
    d.mkdir(parents=True, exist_ok=True)
    ok(drama_studio.__version__ == "0.9.5", "0.9.5 version")
    test_amazon()
    test_states_and_emotion()
    test_preflight(d)
    test_soul_engine(d)
    test_voice(d)
    test_cut()
    test_cut_e2e(d)
    test_script()
    test_phone(d)
    server.enable_local_mode()
    async with Client(server.mcp) as c:
        await test_research_amazon(c)
        await test_soul_tool(c, d)
        await test_render_short_voice(c, d)
        await test_deliver(c, d)
        await test_phone_tool(c, d)
    print(f"ALL PASS ({N['pass']} checks)")


if __name__ == "__main__":
    asyncio.run(main())
