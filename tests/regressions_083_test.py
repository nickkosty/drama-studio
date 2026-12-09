"""Regression tests for the 'Who Is Sam' member test (drama-studio 0.8.2 -> 0.8.3) + the phone order flow / in-hand
composite. Offline (DRAMA_STUDIO_OFFLINE=1, fake keys), in-process MCP client, synthetic media. Zero paid calls.

  uv run python tests/regressions_083_test.py
"""
import asyncio, json, os, pathlib, shutil, ssl, subprocess, sys, tempfile, types

TMP = pathlib.Path(tempfile.mkdtemp(prefix="ds-083-"))
os.environ.update({"DRAMA_STUDIO_HOME": str(TMP / "home"), "DRAMA_STUDIO_OFFLINE": "1",
                   "KIE_API_KEY": "test-fake-kie-key-0830"})
os.environ.pop("OPENAI_API_KEY", None)

from mcp import Client  # noqa: E402
from drama_studio import builders, db, server  # noqa: E402
from drama_studio.engine import cues as cues_mod, estimate as est, ideas, kie, packs, script_check  # noqa: E402
from drama_studio.kit.drama_kit import captions, phone_composite as pc, phone_flow as pf, phone_insert as pi  # noqa: E402
from drama_studio.kit.drama_kit import sync_check, upload, voice_clip  # noqa: E402

N = {"pass": 0}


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


# ------------------------------------------------------------------------------------------------ pure functions
def test_builders():
    beat = ("BEAT 5: Dining room, night\nLEAH: Who is Sam?\nMARK: Sam is the name of my mother.\n"
            "BARBARA: It's Morse code.\nLeah points at the pouch. MARK stands up and walks to the window.\n")
    chars = [{"name": "Leah", "look": "30s, flat stomach, not pregnant", "wardrobe": "cream sweater",
              "position": "seated left", "face_ref": "a"}, {"name": "Mark", "face_ref": "b", "position": "seated right"},
             {"name": "Barbara", "face_ref": "c"}]
    r = builders.video_prompt(beat, chars, duration=13, packaging="a flat cream suede envelope pouch",
                              product_refs=[{"url": "n.png", "job": "the necklace: its exact shape, color and finish"}])
    p = r["prompt"]
    shots = [l for l in p.splitlines() if l.startswith("SHOT")]
    ok(all(sum(f"{n} says" in s for n in ("LEAH", "MARK", "BARBARA")) <= 1 for s in shots),
       "0.8.3 one_speaker_per_shot: never two speakers' lines in one shot (no 3-person wide with two lines)", str(shots))
    ok("silent reaction on LEAH and MARK" in shots[-1] and "says" not in shots[-1],
       "0.8.3 trailing_action_shot: actions after the last line get their own silent reaction shot naming who acts")
    ok("no pointing" not in p and "no counting on fingers" in p, "0.8.3 gesture_ban_respects_action: pointing in "
       "the action is not forbidden; other gestures still are")
    ok("only moves when the action says so" in p and "same seat and position all take" not in p,
       "0.8.3 positions_allow_moves: a stand/walk action gets start positions, not 'keep the same seat'")
    ok(p.count("exact shape, color and finish") == 1, "0.8.3 product_suffix_once: the product ref suffix is not doubled")
    ok("Packaging: a flat cream suede envelope pouch" in p, "0.8.3 packaging_desc: pouch in the beat -> packaging line")
    ok("flat stomach" not in p and "pregnant" not in p and "past the hips" in p,
       "0.8.3 no_bump_words: 'flat stomach / not pregnant' replaced by a positive loose-top line")
    solo = builders.video_prompt("BEAT 2: Kitchen\nLEAH: I can't believe it.\nLEAH: He lied.\n", [{"name": "Leah"}])
    ok("two-shot" not in solo["prompt"] and "single on LEAH" in solo["prompt"], "0.8.3 solo_not_two_shot")
    long = "BEAT 3: Hall\n" + "".join(f"{'ANA' if i % 2 else 'BEN'}: This is a much longer line number {i} said aloud "
                                      "slowly.\nShe slams the door.\n" for i in range(9))
    w = builders.video_prompt(long, [{"name": "Ana"}, {"name": "Ben"}])["warnings"]
    ok(any("split it into" in x and "before" in x for x in w), "0.8.3 split_warning: a beat over the model max gets "
       "a split point", str(w))
    ok(builders.neutral_person("Mark's mother, 60s, silver bob") == "a woman, 60s, silver bob"
       and builders.neutral_person("his wife Leah, 30s").startswith("a woman")
       and builders.neutral_person("Leah's husband, beard").startswith("a man"),
       "0.8.3 neutral_roles: role words -> a woman / a man")
    cp = builders.character_prompts("Barbara", "Mark's mother, silver bob", age="60s")
    ok("mother" not in cp["prompts"]["face_lock"]["prompt"] and "a woman, 60s" in cp["prompts"]["face_lock"]["prompt"]
       and "hermes" in cp["works_with"], "0.8.3 character_prompt_neutral + hermes provider listed")
    hold = builders.phone_hold_prompt("Leah", face_ref="leah.png")
    ok("#00FF00" in hold["prompt"] and hold["attach"]["image_urls"] == ["leah.png"] and hold["model"] == "wan-3.0",
       "0.8.3 phone_hold_prompt: green screen take prompt with the face ref attached")


def test_engine():
    e = est.estimate("BEAT 1: K\nA: hi\nB: yo\nBEAT 2: Insert [phone]\nShe orders.\nBEAT 3: Hall [phone in-hand]\n"
                     "She orders it.\n")
    t2, t3 = e["takes"][1], e["takes"][2]
    ok(t2["credits"] == 0 and t3["credits"] > 0 and t3["model"] == "wan-3.0" and "phone_composite" in t3["billing"],
       "0.8.3 phone_tags_estimate: [phone] free, [phone in-hand] one paid insert take + free composite", str(e["takes"]))
    sc = script_check.check("BEAT 1: K [6s]\nA: " + "word " * 30 + "\n")
    ok(sc["beats"][0]["secs"] == 6 and any("[6s]" in w for w in sc["warns"]), "0.8.3 script_check_duration_tag")
    ok("every idea cites one" not in pathlib.Path(ideas.__file__).read_text(), "0.8.3 digest_text_trimmed")
    ws = [{"w": "Mom", "s": 0.0, "e": 0.3}, {"w": "Who", "s": 0.5, "e": 0.7}, {"w": "is", "s": 0.7, "e": 0.8},
          {"w": "Sam", "s": 0.8, "e": 1.0}, {"w": "No", "s": 3.0, "e": 3.2}]
    c = cues_mod.cues(ws, "BEAT 1: x\nLEAH: Mom!\nMARK: Who is Sam?\nLEAH: No.")["cues"]
    ok([x["speaker"] for x in c] == ["LEAH", "MARK", "LEAH"] and abs(c[-1]["end"] - 3.3) < 1e-6
       and abs(c[1]["end"] - 1.1) < 1e-6,
       "0.8.3 cues_speakers: never two speakers in a cue (updated: no 0.7 s minimum, on while spoken + 0.1 s)",
       str(c))
    m = packs.meta("tulas")
    labeled = [p for p in packs.photos("tulas") if p["labeled"]]
    ok(len(labeled) == 3 and packs.photos("tulas")[0]["file"] == "gold-necklace-worn-clean.jpg" and "pouch" in
       m["packaging"] and "note" not in m["phone_page"]["defaults"] and
       all((packs._dir("tulas") / "photos" / f).stat().st_size < 400_000 for f in ("gold-necklace-worn-clean.jpg",
                                                                                   "tulas-pouch-single.jpg")),
       "0.8.3 tulas_pack: clean refs first, labeled marked, pouch desc, no review count, photos compressed")
    tpl, page = pi.pack_page(packs._dir("tulas"))
    h = pi.page_html(**{**page, "template": tpl, "options": ["Color: Gold"], "qty": 3, "text": "SAM"})
    ok('class="sw on" data-tap="opt-0-1">Gold' in h and "<b>3</b>" in h and "1,700" not in h and "Reviews" not in h,
       "0.8.3 phone_page_options_qty: picked color selected, quantity shown, no review count")
    seg = types.SimpleNamespace(text=" Thank you.", start=0.0, end=1.0, no_speech_prob=0.1)
    import array
    silent = array.array("h", [0] * 16000)
    loud = array.array("h", [8000, -8000] * 8000)
    ok(captions._hallucinated(seg, silent) and not captions._hallucinated(seg, loud)
       and not captions._hallucinated(types.SimpleNamespace(text="Who is Sam?", start=0, end=1, no_speech_prob=0.9),
                                      silent), "0.8.3 whisper_filler_dropped: 'Thank you' on silence dropped only")
    src = (pathlib.Path(captions.__file__)).read_text()
    ok("vad_filter=True" in src, "0.8.3 whisper_vad_on")


def test_retry():
    calls = {"n": 0}

    class Resp:
        def read(self):
            return json.dumps({"data": {"downloadUrl": "https://x/y.png"}}).encode()

    def flaky(req, timeout=0):
        calls["n"] += 1
        if calls["n"] < 3:
            raise ssl.SSLError("bad record mac")
        return Resp()
    f = TMP / "ref.png"
    f.write_bytes(b"x")
    o_open, o_sleep, o_off = upload.urllib.request.urlopen, upload.time.sleep, os.environ.pop("DRAMA_STUDIO_OFFLINE")
    upload.urllib.request.urlopen, upload.time.sleep = flaky, lambda s: None
    try:
        url = upload.upload(f, "k")
    finally:
        upload.urllib.request.urlopen, upload.time.sleep = o_open, o_sleep
        os.environ["DRAMA_STUDIO_OFFLINE"] = o_off
    ok(url == "https://x/y.png" and calls["n"] == 3, "0.8.3 upload_retries_ssl: SSL 'bad record mac' retried")


# ------------------------------------------------------------------------------------------------ media
def test_media():
    d = TMP / "media"
    d.mkdir()
    # sync: 1 frame off = PASS, 3 frames off = FAIL
    src = d / "src.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=240x426:r=24:d=4", "-f", "lavfi", "-i", "sine=f=440:d=4:beep_factor=4",
       "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", src)
    for off, want in ((1, True), (3, False)):
        clean = d / f"clean{off}.mp4"
        ff("-ss", f"{1 + off / 24:.4f}", "-i", src, "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
           clean)
        (d / f"clean{off}.mp4.log.json").write_text(json.dumps({"canvas": {"fps": 24}, "main": [
            {"id": "T1", "src": str(src), "in": 1.0, "start": 0.0, "end": 2.0}]}))
        r = sync_check.check(clean)
        ok(r["in_sync"] is want, f"0.8.3 sync_one_frame: {off} frame(s) off -> {'PASS' if want else 'FAIL'}", str(r))
    # captions: plain list cues, posting-size encode
    big = d / "big.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=30:d=4", "-f", "lavfi", "-i", "sine=d=4", "-c:v", "libx264",
       "-crf", "10", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", big)
    cj = d / "cues.json"
    cj.write_text(json.dumps([{"at": 0.5, "end": 1.5, "text": "Who is Sam?"}]))
    out = d / "final.mp4"
    captions.burn(str(big), str(cj), str(out))
    mb_min = out.stat().st_size / 1e6 / 4 * 60
    ok(out.is_file() and mb_min < 32, f"0.8.3 captions_list_and_size: plain-list cues burn, {mb_min:.0f} MB/min")
    # voice_clip: three short calm lines of one speaker joined; min_s down to 1.0
    tone = d / "lines.mp4"
    ff("-f", "lavfi", "-i", "color=c=gray:s=160x284:r=24:d=9", "-f", "lavfi", "-i",
       "aevalsrc='0.3*sin(2*PI*220*t)*(lt(mod(t,3),1.2))':s=16000:d=9", "-c:v", "libx264", "-pix_fmt", "yuv420p",
       "-c:a", "aac", "-shortest", tone)
    words = [{"w": w, "s": s + k * 0.4, "e": s + k * 0.4 + 0.35} for s, line in ((0.0, "one two three"),
             (3.0, "four five six"), (6.0, "seven eight nine")) for k, w in enumerate(line.split())]
    r = voice_clip.extract(tone, d / "v.wav", words=words, min_s=3.0, max_s=6.0)
    ok(len(r.get("joined", [])) >= 2 and r["duration_s"] >= 3.0, "0.8.3 voice_concat: short lines joined to min_s",
       str(r))
    r = voice_clip.extract(tone, d / "v1.wav", words=words, min_s=1.0, max_s=1.6)
    ok(1.0 <= r.get("speech_s", r["duration_s"]) <= 1.65 and "joined" not in r and r["duration_s"] >= 2.2,
       "0.8.3 voice_min_1s: min_s=1.0 honored (0.9.5: padded with room tone to Kie's 2 s minimum)", str(r))


def test_phone():
    d = TMP / "phone"
    chrome = pi.find_chrome()
    if not chrome:
        print("SKIP phone flow (no Chrome on this machine)")
        return None
    page = pi.build_page(packs._dir("tulas"), None, text="SAM", options=["Color: Gold"])
    r = pf.record(d / "flow-screen.mp4", page, qty=3, fps=24, screen_w=390)
    labels = [t["what"] for t in r["timeline"]]
    ok({"tap Gold", "type S", "type M", "qty 3", "tap add to cart", "cart drawer", "tap checkout", "tap place order",
        "order confirmed"} <= set(labels) and 6.0 <= r["duration_s"] <= 9.0,
       "0.8.3 phone_flow: option -> typing -> qty -> cart -> checkout -> place order -> confirmed, ~7-8 s", str(labels))
    s0 = (d / "flow-screen-screens" / "page.html").read_text()
    ok('class="sw on" data-tap="opt-0-1">Gold' in s0 and "<b>3</b>" in s0, "0.8.3 phone_flow_honors_color_qty")
    take = pc.synthetic_take(d / "take.mp4", w=360, h=640, secs=2.5)
    c = pc.composite(take, r["out"], d / "inhand.mp4", at=0.2)
    ok(c["tracked"] and pathlib.Path(c["out"]).is_file() and c["frames"] == 60,
       "0.8.3 phone_composite: green screen found + tracked on a moving synthetic take", str(c))
    rgb = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", "1.2", "-i", c["out"], "-frames:v", "1", "-f",
                          "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    q = c["corners"]
    cx, cy = int(sum(p[0] for p in q) / 4), int(sum(p[1] for p in q) / 4)
    green = sum(1 for y in range(cy - 60, cy + 60, 4) for x in range(cx - 40, cx + 40, 4)
                if rgb[3 * (y * 360 + x) + 1] > 150 and rgb[3 * (y * 360 + x)] < 90 and rgb[3 * (y * 360 + x) + 2] < 90)
    px = rgb[3 * (630 * 360 + 20):3 * (630 * 360 + 20) + 3]
    ok(green <= 2 and px[1] > 110 and px[0] < 80, "0.8.3 phone_composite_keyed: no green left on the screen (<=2 of 600 sampled px: codec edge), the green "
       "shirt outside the phone kept", f"green={green} shirt={list(px)}")
    nog = d / "nogreen.mp4"
    ff("-f", "lavfi", "-i", "color=c=0x806048:s=200x356:r=12:d=1", "-vf", "noise=alls=20:allf=t", "-c:v", "libx264",
       "-pix_fmt", "yuv420p", nog)
    try:
        pc.composite(nog, r["out"], d / "x.mp4")
        ok(False, "0.8.3 phone_composite_no_green")
    except pc.NoGreen as e:
        ok("no green screen found" in str(e) and "corners" in str(e), "0.8.3 phone_composite_no_green: clear error")
    return r["out"]


# ------------------------------------------------------------------------------------------------ MCP tools
async def test_tools(screen):
    server.enable_local_mode()
    async with Client(server.mcp) as c:
        call = lambda n, a: c.call_tool(n, a)  # noqa: E731
        sh = res(await call("start_here", {"stage": "refs"}))
        ok("note" not in sh and "profile" in sh["current"]["do"] and "outfit plate" in sh["current"]["do"]
           and "hermes" in sh["current"]["do"], "0.8.3 start_here: Kie key alone = no setup/OpenAI demand; refs "
           "steps match build_character_prompt; hermes listed", str(sh.get("note")))
        script = "Title: Sam\nBEAT 1: Kitchen\nLEAH: Who is Sam?\nMARK: Nobody.\nShe slams the box.\n"
        await call("budget", {"action": "approve", "slug": "sam", "credits": 500, "member_confirmed": True})
        e = res(await call("estimate", {"script_text": script, "slug": "sam"}))
        ok(e["vs_approved"]["approved_credits"] == 500 and not e["vs_approved"]["matches"]
           and "Approved so far: 500" in e["stop1_md"] and "PREVIOUSLY APPROVED: 500" in e["text"],
           "0.8.3 estimate_vs_approved: the approved budget and the new estimate shown side by side", e["text"])
        bad = await call("render_clip", {"slug": "", "clip_id": "x", "prompt": "p"})
        ok(bad.is_error and "error" in res(bad), "0.8.3 tool_errors_is_error: a failed call is marked isError")
        dry = res(await call("render_clip", {"slug": "sam", "clip_id": "T1", "prompt": "p", "pad_ref_video": "auto",
                                             "duration": 5}))
        ok(dry["dry_run"] and dry["plan"]["pad_ref_video"] is True, "0.8.3 pad_ref_auto: 'auto' accepted (pad on)")
        dry = res(await call("render_clip", {"slug": "sam", "clip_id": "T1", "prompt": "p", "pad_ref": "false",
                                             "duration": 5}))
        ok(dry["plan"]["pad_ref_video"] is False, "0.8.3 pad_ref_false: pad_ref=false turns it off")
        eid = db.reserve(server.LOCAL_MEMBER, "sam", "video", 100, clip="T1", model="seedance-2.5")
        db.update(server.LOCAL_MEMBER, eid, task_id="task-abc")
        again = await call("render_clip", {"slug": "sam", "clip_id": "T1", "prompt": "p", "duration": 5,
                                           "dry_run": False})
        a = res(again)
        ok(not again.is_error and a.get("already_submitted") and a["task_id"] == "task-abc"
           and "task_status" in a["next"], "0.8.3 resubmit_already_submitted: clear note with the task id", str(a))
        o_ri = server.kie.record_info
        server.kie.record_info = lambda key, tid: {"state": "queuing"}
        try:
            ts = res(await call("task_status", {"task_id": "task-abc"}))
        finally:
            server.kie.record_info = o_ri
        ok(ts["kie_state"] == "queuing" and isinstance(ts["elapsed_s"], int) and "queue" in ts["state_note"],
           "0.8.3 task_status_state_elapsed: Kie state + elapsed since submit", str(ts))
        hp = res(await call("build_phone_hold_prompt", {"name": "Leah", "face_ref": "leah.png", "view": "pov"}))
        ok(hp["view"] == "pov" and "#00FF00" in hp["prompt"], "0.8.3 build_phone_hold_prompt tool")
        if screen:
            d = TMP / "tool"
            r = res(await call("phone_insert", {"out": str(d / "phone.mp4"), "pack": "tulas", "text": "SAM",
                                                "options": ["Color: Gold"], "qty": 3, "w": 360, "h": 640, "fps": 24}))
            ok(r.get("mode") == "flow" and pathlib.Path(r["out"]).is_file() and r["plate"] == "mock"
               and pathlib.Path(r["screen_recording"]).is_file(), "0.8.3 phone_insert tool: flow by default", str(r))
            ih = res(await call("phone_insert", {"out": str(d / "ih.mp4"), "pack": "tulas", "text": "SAM",
                                                 "mode": "in_hand", "fps": 24}))
            ok(ih.get("needs_take") and "build_phone_hold_prompt" in ih["next"][0],
               "0.8.3 phone_insert in_hand without a take: steps (hold prompt -> render -> composite)")
            take = pc.synthetic_take(d / "take.mp4", w=360, h=640, secs=2, move=False)
            r = res(await call("phone_composite", {"take": take, "screen": screen, "out": str(d / "comp.mp4")}))
            ok(pathlib.Path(r["out"]).is_file() and r["tracked"] is False, "0.8.3 phone_composite tool (still phone "
               "locked)", str(r))


def main():
    test_builders()
    test_engine()
    test_retry()
    test_media()
    screen = test_phone()
    asyncio.run(test_tools(screen))
    print(f"ALL PASS ({N['pass']} checks)")
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
