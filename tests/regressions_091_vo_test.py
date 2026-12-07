"""Regression tests for voiceover (VO) takes and the optional ElevenLabs route.

Default route: a `[vo NAME]` beat = ONE Wan 3.0 720p take that renders the b-roll shots AND speaks the narration in
NAME's voice from their voice clip (reference_audio_urls). Optional route: the member's own ElevenLabs account
(voice_clone -> voiceover text to speech / speech to speech), billed on their plan, never in the Kie budget.

All HTTP is mocked (urllib.request.urlopen is replaced; any unexpected URL fails the test). Zero paid calls.

  uv run python tests/regressions_091_vo_test.py
"""
import asyncio, io, json, os, pathlib, shutil, subprocess, sys, tempfile, urllib.error, urllib.request

TMP = pathlib.Path(tempfile.mkdtemp(prefix="ds-091-"))
os.environ.update({"DRAMA_STUDIO_HOME": str(TMP / "home"), "KIE_API_KEY": "test-fake-kie-key-0910",
                   "ELEVENLABS_API_KEY": "test-fake-xi-key-0910"})
for k in ("OPENAI_API_KEY", "DRAMA_STUDIO_OFFLINE", "XI_API_KEY"):
    os.environ.pop(k, None)

from mcp import Client  # noqa: E402
from drama_studio import builders, keys, server  # noqa: E402
from drama_studio.engine import elevenlabs as el, estimate as est, kie, script_check as sc  # noqa: E402
from drama_studio.engine.scriptfmt import parse_script  # noqa: E402
from drama_studio.kit.drama_kit import media, sync_check  # noqa: E402

N = {"pass": 0}
VO_BEAT = """BEAT 3: Parked car outside the house, night
Inside a parked car at night, seen from the passenger seat: Dana sits behind the wheel in profile, looking at the lit house.
Close on her hand turning the small gift box over, then letting it rest on her knee.
From the walkway, Dana walks up the porch steps toward the front door, seen from behind.
[vo DANA] Last year I sat out here for an hour. This year I brought something that says what I never could.
"""
SCRIPT = ("Title: Porch Light\nBEAT 1: Kitchen\nMAYA: You kept it?\nLEO: Every year.\nShe slams the drawer.\nBEAT 2: Hall\n"
          "MAYA: Then why do you never go?\nLEO: Because she never asked.\nHe grabs his coat.\n" + VO_BEAT +
          "BEAT 4: Porch, to camera\nDANA: The Lumen box, link below, 20% off today.\n")
DANA = {"name": "Dana", "age": "34", "look": "a woman, wavy shoulder-length brown hair",
        "wardrobe": "rust-red knit sweater under an open dark wool coat"}


def ok(cond, label, extra=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        sys.stdout.flush()
        os._exit(1)
    N["pass"] += 1


def ff(*a):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, a)], check=True)


def res(r):
    if getattr(r, "structured_content", None):
        d = r.structured_content
        return d.get("result", d) if isinstance(d, dict) and set(d) == {"result"} else d
    return json.loads(r.content[0].text)


def clip(path, secs, color="gray", seed=3, freq=None):
    """A test take: solid picture + seeded noise bursts (stands in for speech)."""
    ff("-f", "lavfi", "-i", f"color=c={color}:s=160x284:r=24:d={secs}",
       "-f", "lavfi", "-i", f"anoisesrc=d={secs}:c=pink:r=48000:a=0.3:seed={seed}",
       "-filter_complex", "[1:a]volume='if(lt(mod(t,3),1.5),1,0.05)':eval=frame,lowpass=f=3500[a]",
       "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", path)
    return path


def audio(path, secs, seed=9):
    ff("-f", "lavfi", "-i", f"anoisesrc=d={secs}:c=pink:r=44100:a=0.4:seed={seed}", "-ac", "1", path)
    return path


# ------------------------------------------------------------------------------------------------ mocked HTTP
class Fake:
    """Stands in for api.kie.ai and api.elevenlabs.io. Records every request; unknown URLs raise (no real network)."""

    def __init__(self, tts_bytes, sts_bytes):
        self.calls, self.n, self.tts, self.sts, self.sts_404 = [], 0, tts_bytes, sts_bytes, False

    def __call__(self, req, timeout=None):
        url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
        method = req.get_method() if isinstance(req, urllib.request.Request) else "GET"
        hdrs = {k.lower(): v for k, v in req.header_items()} if isinstance(req, urllib.request.Request) else {}
        data = req.data if isinstance(req, urllib.request.Request) else None
        self.calls.append({"method": method, "url": url, "headers": hdrs, "data": data})
        if url == f"{kie.API}/api/v1/jobs/createTask" and method == "POST":
            self.n += 1
            return self._b(json.dumps({"code": 200, "msg": "success", "data": {"taskId": f"task-vo-{self.n}"}}).encode())
        if url == f"{el.API}/v1/voices/add" and method == "POST":
            return self._b(json.dumps({"voice_id": "voice-dana-123", "requires_verification": False}).encode())
        if url.startswith(f"{el.API}/v1/text-to-speech/") and method == "POST":
            return self._b(self.tts)
        if url.startswith(f"{el.API}/v1/speech-to-speech/") and method == "POST":
            if self.sts_404:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b'{"detail":"not found"}'))
            return self._b(self.sts)
        if url.startswith(f"{el.API}/v1/voice-changer/") and method == "POST":
            return self._b(self.sts)
        raise AssertionError(f"unexpected network call: {method} {url}")

    def kie_bodies(self):
        return [json.loads(c["data"]) for c in self.calls if c["url"].endswith("/createTask")]

    def el_calls(self):
        return [c for c in self.calls if c["url"].startswith(el.API)]

    @staticmethod
    def _b(b):
        class R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.close()
        return R(b)


# ------------------------------------------------------------------------------------------------ engine (no network)
def test_engine():
    _, beats = parse_script(SCRIPT)
    vo = [it for it in beats[2]["items"] if it["kind"] == "vo"]
    ok(len(vo) == 1 and vo[0]["narrator"] == "DANA" and vo[0]["raw"].startswith("DANA (VO): Last year")
       and "speaker" not in vo[0], "0.9.1 parse: `[vo NAME] line` = named narration (not a spoken line)")
    ok(parse_script("BEAT 1: x\n[VO Dana]: Hi there.\n")[1][0]["items"][0].get("narrator") == "DANA",
       "0.9.1 parse: [VO Name]: line (case + colon) works too")
    e = est.estimate(SCRIPT)
    t = next(x for x in e["takes"] if x["beat"] == "BEAT 3")
    words = 20
    ok(t["model"] == "wan-3.0" and t["resolution"] == "720p" and t["seconds"] == 11 and t["credits"] == 16 * 11
       and t.get("vo") and t["narrator"] == ["DANA"], "0.9.1 estimate: VO beat = one Wan 720p take, words/2.3 + 1.5 s "
       f"({words} words -> 11 s, 16 cr/s)", json.dumps(t))
    txt = est.render_text(e)
    ok("VO take: DANA narrates from the voice clip" in txt and "VO takes: Wan speaks the narration" in txt,
       "0.9.1 estimate: Stop 1 table shows the VO take + the VO line", txt)
    e2 = est.estimate(SCRIPT, vo_provider="elevenlabs")
    ok(e2["kie_credits"] == e["kie_credits"] and e2["voiceover"]["elevenlabs_characters"] == len(vo[0]["text"])
       and "characters on YOUR ElevenLabs plan" in est.render_text(e2) and "not in this budget" in est.render_text(e2),
       "0.9.1 estimate: vo_provider=elevenlabs adds a separate character line, Kie budget unchanged")
    long_vo = "BEAT 1: Hall\nShe waits.\n[vo DANA] " + " ".join(["word"] * 70) + "\n"
    e3 = est.estimate(long_vo)
    ok(len(e3["takes"]) == 2 and all(x["seconds"] <= 27 for x in e3["takes"]),
       "0.9.1 estimate: narration over ~27 s splits into two VO takes", json.dumps(e3["takes"]))
    try:
        est.estimate(SCRIPT, vo_provider="tts")
        ok(False, "bad vo_provider")
    except ValueError as x:
        ok("vo_provider" in str(x), "0.9.1 estimate: unknown vo_provider -> clear error")
    r = sc.check("BEAT 1: Kitchen\nMAYA: Hi.\nLEO: Hey.\nBEAT 2: Car [8s]\nShe drives.\n[vo MAYA] "
                 + " ".join(["word"] * 30) + "\n")
    ok(any("narration is 30 words" in w and "[8s]" in w for w in r["warns"]),
       "0.9.1 script_check: narration words over the [Ns] take -> WARN", json.dumps(r["warns"]))


def test_builder():
    b = builders.vo_prompt(VO_BEAT, [{**DANA, "sheet_ref": "https://x.test/dana.png", "voice_ref":
                                      "https://x.test/dana.wav"}], room="the front porch at night with warm porch lights",
                           room_ref="https://x.test/porch.png", product_refs=["https://x.test/product.jpg"],
                           time_of_day="winter night")
    p = b["prompt"]
    ok(p.startswith("A 11-second vertical 9:16 photorealistic video, iPhone drama footage, winter night, a real moment, "
                    "not an advertisement."), "0.9.1 vo_prompt: header", p[:200])
    ok("REFERENCES: Image1 = the front porch at night with warm porch lights (keep it exactly). Image2 = DANA (34, "
       in p and "keep her face, hair and clothes identical. Image3 = the product (exact detail). Audio1 = Dana's voice "
       "for the narration." in p, "0.9.1 vo_prompt: REFERENCES numbered room, sheet, product, voice", p)
    ok(b["attach"]["image_urls"] == ["https://x.test/porch.png", "https://x.test/dana.png", "https://x.test/product.jpg"]
       and b["attach"]["audio_urls"] == ["https://x.test/dana.wav"], "0.9.1 vo_prompt: attach order = REFERENCES order")
    ok("Shot 1 (0-4s): Inside a parked car" in p and "Shot 3 (7-11s): From the walkway" in p,
       "0.9.1 vo_prompt: SHOTS with second ranges from the action lines", p)
    ok('NARRATION, DANA (voiceover narration, calm, quiet, not on screen); nobody on screen speaks and no visible mouth '
       'moves (faces in profile, turned away, or listening with lips closed):\n"Last year I sat out here' in p,
       "0.9.1 vo_prompt: NARRATION block + no-mouth rule")
    ok("AUDIO: quiet room tone, her narration only, no music. Do not add any captions, subtitles or floating "
       "on-screen text. HARD CUTS only between the numbered shots, each shot one steady handheld framing." in p,
       "0.9.1 vo_prompt: AUDIO + no captions + hard cuts")
    ok(b["ready"] and not b["warnings"] and b["render_clip"]["model"] == "wan-3.0"
       and b["render_clip"]["resolution"] == "720p" and b["render_clip"]["duration"] == 11,
       "0.9.1 vo_prompt: ready, render_clip args (wan-3.0, 720p, 11 s)", json.dumps(b["warnings"]))
    sc_ = b["silent_companion"]
    ok(sc_["render_clip"]["audio"] is False and sc_["render_clip"]["audio_urls"] == [] and "NARRATION" not in
       sc_["prompt"] and "no voices" in sc_["prompt"], "0.9.1 vo_prompt: silent companion (audio off, no narration)")
    fb = builders.vo_prompt(VO_BEAT, [DANA], flashback=True)
    ok("A memory: slightly softer and warmer, still photorealistic." in fb["prompt"] and not fb["ready"]
       and any("NO VOICE CLIP for DANA" in w and "voice_clip" in w for w in fb["warnings"])
       and fb["attach"]["audio_urls"][0].startswith("<DANA voice clip"),
       "0.9.1 vo_prompt: flashback line; missing voice clip -> clear warning + not ready", json.dumps(fb["warnings"]))
    short = builders.vo_prompt(VO_BEAT, [{**DANA, "voice_ref": "v.wav"}], duration=5)
    ok(any("rushed" in w and "20 words" in w for w in short["warnings"]),
       "0.9.1 vo_prompt: narration words over the take length -> warning")
    many = builders.vo_prompt("BEAT 1: Kitchen\n" + "".join(f"Shot thing {i}.\n" for i in range(8))
                              + "[vo DANA] It was the last good day.\n", [{**DANA, "voice_ref": "v.wav"}])
    ok(many["prompt"].count("\nShot ") <= 4 and any("folded" in w for w in many["warnings"]),
       "0.9.1 vo_prompt: max ~4-5 shots per take (extra lines folded + warned)")
    elb = builders.vo_prompt(VO_BEAT, [DANA], provider="elevenlabs")
    ok("NARRATION" not in elb["prompt"] and "no voices" in elb["prompt"] and elb["attach"]["audio_urls"] == []
       and elb["ready"], "0.9.1 vo_prompt provider=elevenlabs: b-roll without narration, no voice clip needed")
    vp = builders.video_prompt(VO_BEAT, [DANA])
    ok(any("build_vo_prompt" in w for w in vp["warnings"]), "0.9.1 build_video_prompt points VO beats to build_vo_prompt")
    ok(not any(w in p.lower() for w in ("jess", "tulas", "christmas")),
       "0.9.1 vo_prompt: generic (no brand/names from the shipped example)")


# ------------------------------------------------------------------------------------------------ tools (mocked HTTP)
async def test_tools():
    d = TMP / "proj"
    (d / "voices").mkdir(parents=True)
    (d / "clips").mkdir()
    voice = audio(d / "voices" / "DANA.wav", 8)
    calm2 = audio(d / "voices" / "DANA-2.wav", 7, seed=4)
    for n in ("porch.png", "dana.png", "product.jpg"):
        ff("-f", "lavfi", "-i", "color=c=white:s=64x64:d=1", "-frames:v", "1", d / n)
    tts_mp3 = TMP / "tts.mp3"
    ff("-f", "lavfi", "-i", "anoisesrc=d=4:c=pink:r=44100:a=0.4:seed=21", "-ac", "1", "-c:a", "libmp3lame", tts_mp3)
    take = clip(d / "clips" / "T6.mp4", 6, "navy", seed=5)
    fake = Fake(tts_mp3.read_bytes(), tts_mp3.read_bytes())
    real_open, real_up = urllib.request.urlopen, kie.upload_file
    uploads = []

    def up(key, path):
        uploads.append(str(path))
        return f"https://files.test/{pathlib.Path(path).name}"
    urllib.request.urlopen, kie.upload_file = fake, up
    try:
        server.enable_local_mode()
        async with Client(server.mcp) as c:
            call = c.call_tool
            names = {t.name for t in (await c.list_tools()).tools}
            ok({"build_vo_prompt", "voice_clone", "voiceover"} <= names, "0.9.1 tools listed (local)")
            e = res(await call("estimate", {"script_text": SCRIPT, "slug": "porch"}))
            ok("DANA (VO): Last year" in e["stop1_md"] and "VO take" in e["stop1_md"],
               "0.9.1 estimate tool: Stop 1 shows the narration line + VO take")
            el_e = res(await call("estimate", {"script_text": SCRIPT, "slug": "porch", "vo_provider": "elevenlabs"}))
            ok(el_e["budget_credits"] == e["budget_credits"] and "ElevenLabs narration" in el_e["stop1_md"],
               "0.9.1 estimate tool: ElevenLabs line separate, same Kie budget")
            b = res(await call("build_vo_prompt", {
                "beat_text": VO_BEAT, "room": "the front porch at night", "room_ref": str(d / "porch.png"),
                "product_refs": [str(d / "product.jpg")],
                "characters": [{**DANA, "sheet_ref": str(d / "dana.png"), "voice_ref": str(voice)}]}))
            rc = b["render_clip"]
            args = {"slug": "porch", "clip_id": "T3", "prompt": b["prompt"], "model": rc["model"],
                    "duration": rc["duration"], "resolution": rc["resolution"], "image_urls": rc["image_urls"],
                    "audio_urls": rc["audio_urls"]}
            dry = res(await call("render_clip", args))
            ok(dry["dry_run"] and dry["plan"]["credits"] == 176 and dry["plan"]["pad_ref_video"] is False
               and dry["plan"]["kie_model"] == "wan/3-0-video", "0.9.1 render_clip dry run: Wan 720p 11 s = 176 cr, "
               "no pad clip", json.dumps(dry["plan"])[:400])
            nob = await call("render_clip", {**args, "dry_run": False})
            ok(res(nob).get("error") == "refused" and "budget" in str(res(nob).get("reason")).lower(),
               "0.9.1 render_clip: refused without an approved budget", json.dumps(res(nob))[:300])
            ok(not fake.kie_bodies(), "0.9.1 nothing sent to Kie without a budget")
            res(await call("budget", {"action": "approve", "slug": "porch", "credits": 100, "member_confirmed": True}))
            over = res(await call("render_clip", {**args, "dry_run": False}))
            ok(over.get("error") == "refused" and not fake.kie_bodies(), "0.9.1 render_clip: over budget -> refused")
            res(await call("budget", {"action": "approve", "slug": "porch", "credits": 600, "member_confirmed": True}))
            live = res(await call("render_clip", {**args, "dry_run": False}))
            body = fake.kie_bodies()[-1]
            inp = body["input"]
            ok(live.get("ok") and body["model"] == "wan/3-0-video" and inp["resolution"] == "720P"
               and inp["duration"] == 11 and inp["audio"] is True,
               "0.9.1 live VO take: Wan 3.0 createTask, 720P, 11 s, audio on", json.dumps(body)[:300])
            ok(inp["reference_audio_urls"] == ["https://files.test/DANA.wav"],
               "0.9.1 live VO take: reference_audio_urls = the voice clip", json.dumps(inp))
            ok(inp["reference_image_urls"] == ["https://files.test/porch.png", "https://files.test/dana.png",
                                               "https://files.test/product.jpg"],
               "0.9.1 live VO take: images in REFERENCES order (room, sheet, product)", json.dumps(inp))
            ok("reference_video_urls" not in inp and "Audio1 = Dana's voice" in inp["prompt"],
               "0.9.1 live VO take: no pad video; prompt sent as built")
            comp = res(await call("render_clip", {**args, "clip_id": "T3s", "prompt": b["silent_companion"]["prompt"],
                                                  "audio_urls": [], "audio": False, "dry_run": False}))
            ok(comp.get("ok") and fake.kie_bodies()[-1]["input"]["audio"] is False
               and "reference_audio_urls" not in fake.kie_bodies()[-1]["input"],
               "0.9.1 silent companion: audio=false sent, no voice ref")
            ok(not any("test-fake" in json.dumps(x) for x in fake.kie_bodies()), "0.9.1 the Kie key never in a body")

            # ---- ElevenLabs: voice_clone
            n0 = len(fake.el_calls())
            cd = res(await call("voice_clone", {"name": "Dana", "audio_paths": [str(voice), str(calm2)],
                                                "project_dir": str(d)}))
            ok(cd["dry_run"] and cd["plan"]["audio_seconds"] >= 14 and cd["plan"]["kie_credits"] == 0
               and "Starter" in cd["plan"]["billing"] and len(fake.el_calls()) == n0,
               "0.9.1 voice_clone: dry run by default (no call), plan notes the paid plan", json.dumps(cd)[:300])
            nc = await call("voice_clone", {"name": "Dana", "audio_paths": [str(voice)], "project_dir": str(d),
                                            "dry_run": False})
            ok(nc.is_error and "member_confirmed" in res(nc)["reason"] and len(fake.el_calls()) == n0,
               "0.9.1 voice_clone: live without member_confirmed -> refused, no call")
            lc = res(await call("voice_clone", {"name": "Dana", "audio_paths": [str(voice), str(calm2)],
                                                "project_dir": str(d), "dry_run": False, "member_confirmed": True}))
            cl = fake.el_calls()[-1]
            ok(lc.get("voice_id") == "voice-dana-123" and cl["url"] == "https://api.elevenlabs.io/v1/voices/add"
               and cl["headers"].get("xi-api-key") == "test-fake-xi-key-0910"
               and b'name="files"; filename="DANA.wav"' in cl["data"] and b'name="files"; filename="DANA-2.wav"' in
               cl["data"] and b'name="name"' in cl["data"], "0.9.1 voice_clone: POST /v1/voices/add multipart "
               "(name + files[]), xi-api-key header")
            saved = json.loads((d / "voices" / "elevenlabs.json").read_text())
            ok(saved["DANA"]["voice_id"] == "voice-dana-123", "0.9.1 voice_clone: voice_id saved per character")
            again = res(await call("voice_clone", {"name": "Dana", "audio_paths": [str(voice)], "project_dir": str(d),
                                                   "dry_run": False, "member_confirmed": True}))
            ok(again.get("already_cloned") and len(fake.el_calls()) == n0 + 1,
               "0.9.1 voice_clone: never clones the same character twice without reclone=true")

            # ---- voiceover: wan default, TTS
            wd = res(await call("voiceover", {}))
            ok(wd["provider"] == "wan" and any("build_vo_prompt" in s for s in wd["how"]),
               "0.9.1 voiceover default provider=wan: the VO-take steps, no account")
            line = "Last year I sat out here for an hour."
            td = res(await call("voiceover", {"provider": "elevenlabs", "name": "Dana", "text": line,
                                              "project_dir": str(d)}))
            rq = td["plan"]["request"]
            ok(td["dry_run"] and td["plan"]["characters"] == len(line) and rq["model_id"] == "eleven_turbo_v2_5"
               and rq["language_code"] == "en" and rq["voice_settings"]["speed"] == 0.82
               and len(fake.el_calls()) == n0 + 1, "0.9.1 voiceover TTS dry run: character count, turbo v2.5, en, "
               "speed 0.82, no call", json.dumps(td)[:400])
            bad = await call("voiceover", {"provider": "elevenlabs", "name": "Dana", "text": line, "speed": 1.5,
                                           "project_dir": str(d)})
            ok(bad.is_error and "0.7-1.2" in res(bad)["error"], "0.9.1 voiceover: speed outside 0.7-1.2 -> error")
            nv = await call("voiceover", {"provider": "elevenlabs", "name": "Leo", "text": line, "project_dir": str(d)})
            ok(nv.is_error and "voice_clone name=LEO" in res(nv)["error"], "0.9.1 voiceover: no cloned voice -> "
               "points to voice_clone")
            tl = res(await call("voiceover", {"provider": "elevenlabs", "name": "Dana", "text": line, "speed": 0.9,
                                              "project_dir": str(d), "dry_run": False, "member_confirmed": True}))
            tc = fake.el_calls()[-1]
            tb = json.loads(tc["data"])
            ok(tl.get("ok") and tc["url"] == ("https://api.elevenlabs.io/v1/text-to-speech/voice-dana-123?"
                                              "output_format=mp3_44100_128")
               and tb == {"text": line, "model_id": "eleven_turbo_v2_5", "language_code": "en",
                          "voice_settings": {"speed": 0.9}} and pathlib.Path(tl["out"]).is_file()
               and tl["out"].startswith(str(d.resolve() / "vo")), "0.9.1 voiceover TTS live: POST "
               "/v1/text-to-speech/{voice_id}, JSON body, mp3 saved in the project", json.dumps(tb))
            vo_mp3 = tl["out"]

            # ---- speech to speech: swap the cloned voice back onto a take
            sd = res(await call("voiceover", {"provider": "elevenlabs", "name": "Dana", "take": str(take),
                                              "project_dir": str(d)}))
            ok(sd["dry_run"] and sd["plan"]["mode"] == "speech_to_speech" and sd["plan"]["model_id"] ==
               "eleven_english_sts_v2" and abs(sd["plan"]["audio_seconds"] - 6) < 0.2,
               "0.9.1 voiceover STS dry run: english sts v2, take seconds")
            sl = res(await call("voiceover", {"provider": "elevenlabs", "name": "Dana", "take": str(take),
                                              "project_dir": str(d), "dry_run": False, "member_confirmed": True}))
            sc_ = fake.el_calls()[-1]
            outv = pathlib.Path(sl["out"])
            ok(sl.get("ok") and sc_["url"].startswith("https://api.elevenlabs.io/v1/speech-to-speech/voice-dana-123")
               and b'name="model_id"\r\n\r\neleven_english_sts_v2' in sc_["data"] and b'name="audio"' in sc_["data"]
               and outv.is_file() and abs(media.duration(outv) - media.duration(take)) < 0.15
               and media.has_audio(outv), "0.9.1 voiceover STS live: multipart audio + model_id, swapped back onto "
               "the take at the same length", json.dumps(sl))
            fake.sts_404 = True
            s2 = res(await call("voiceover", {"provider": "elevenlabs", "name": "Dana", "take": str(take),
                                              "out": str(d / "clips" / "T6-v2.mp4"), "project_dir": str(d),
                                              "dry_run": False, "member_confirmed": True}))
            ok(s2.get("ok") and fake.el_calls()[-1]["url"].startswith("https://api.elevenlabs.io/v1/voice-changer/"),
               "0.9.1 voiceover STS: falls back to /v1/voice-changer/{voice_id} on 404 (current docs path)")
            ok(not any("test-fake" in (c["data"] or b"").decode("latin-1") for c in fake.el_calls()),
               "0.9.1 the ElevenLabs key never in a body (header only)")

            # ---- EDL: narration track over the cut + audio-source override; music ducks under it
            t1, t2 = clip(d / "clips" / "T1.mp4", 5, "gray", 6), clip(d / "clips" / "T2.mp4", 5, "olive", 7)
            vo_take = clip(d / "clips" / "T3.mp4", 6, "maroon", 8)
            edl = d / "edit" / "edl.json"
            edl.parent.mkdir()
            edl.write_text(json.dumps({"canvas": {"w": 160, "h": 284, "fps": 24}, "main": [
                {"id": "T1", "src": "../clips/T1.mp4", "in": 0, "out": 4},
                {"id": "T2", "src": "../clips/T2.mp4", "in": 0, "out": 4, "audio": {"src": "../clips/T3.mp4", "in": 1}},
                {"id": "T3", "src": "../clips/T3.mp4", "in": 0, "out": 4}],
                "vo": [{"src": vo_mp3, "at": 8.5, "duck_db": -14}]}))
            cr = res(await call("cut", {"edl_path": str(edl)}))
            log = json.loads(pathlib.Path(cr["log"]).read_text())
            ok(abs(cr["duration_s"] - 12) < 0.1 and log["vo"][0]["at"] == 8.5 and abs(log["vo"][0]["dur"] - 3.5) < 0.1
               and log["main"][1]["audio_from"]["in"] == 1.0, "0.9.1 cut: `vo` track (clipped to the cut) + per-clip "
               "`audio` override logged", json.dumps(log)[:500])
            sy = res(await call("sync_check", {"video": cr["out"]}))
            rows = {r["id"]: r for r in sy["clips"]}
            ok(sy["in_sync"] and rows["T2"]["aud_off"] is None and rows["T3"]["aud_off"] is None
               and rows["T1"]["aud_off"] is not None, "0.9.1 sync_check: picture checked everywhere, audio skipped "
               "where the sound comes from elsewhere / under the narration", json.dumps(sy)[:500])
            mm = res(await call("music", {"video": cr["out"], "preset": "sad", "out": str(d / "edit" / "m.mp4")}))
            ok(pathlib.Path(mm["out"]).is_file() and mm["loudness"]["music_under_dialogue_db"] >= 10,
               "0.9.1 music on a cut with a narration track: the bed sits under the voices (the narration is part "
               "of the dialogue track it ducks under)", json.dumps(mm)[:400])
    finally:
        urllib.request.urlopen, kie.upload_file = real_open, real_up


def test_keys():
    ok(keys.NAMES["elevenlabs"] == "ELEVENLABS_API_KEY" and "Starter" in keys.LABELS["elevenlabs"]
       and "Speech to Speech" in keys.LABELS["elevenlabs"], "0.9.1 keys: ElevenLabs is an optional setup key")
    ok("elevenlabs set" in keys.status_line(), "0.9.1 `drama-studio keys` shows elevenlabs")
    os.environ.pop("ELEVENLABS_API_KEY")
    ok("elevenlabs missing" in keys.status_line(), "0.9.1 keys: missing when unset")
    p = keys.save({"ELEVENLABS_API_KEY": "file-xi-key"})
    ok(keys.get("elevenlabs") == "file-xi-key" and oct(p.stat().st_mode)[-3:] == "600"
       and "ELEVENLABS_API_KEY=file-xi-key" in p.read_text(), "0.9.1 keys: saved to keys.env (chmod 600) like the others")
    out = subprocess.run([sys.executable, "-m", "drama_studio", "keys"], capture_output=True, text=True,
                         env={**os.environ}).stdout
    ok("elevenlabs set" in out and "file-xi-key" not in out, "0.9.1 `drama-studio keys` CLI: set, value never shown")


def main():
    test_engine()
    test_builder()
    asyncio.run(test_tools())
    test_keys()
    print(f"ALL PASS ({N['pass']} checks)")
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
