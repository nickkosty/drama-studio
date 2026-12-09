"""Regression tests for preflight (free, advisory pre-render check of ref + voice bindings) and the new mechanical
checks in final_check (clipped words at cuts, dead air after a hard cut, captions vs speech/script, heard words vs
script, runtime vs script).

No network, no keys, no paid calls. Media are synthetic (ffmpeg testsrc2 + seeded pink noise / digital silence);
word times are written by hand as <take>.words.json, the way the words tool writes them.

  uv run python tests/regressions_091_preflight_test.py
"""
import asyncio, json, os, pathlib, re, shutil, subprocess, sys, tempfile

TMP = pathlib.Path(tempfile.mkdtemp(prefix="ds-091-"))
os.environ.update({"DRAMA_STUDIO_HOME": str(TMP / "home"), "DRAMA_STUDIO_OFFLINE": "1"})
os.environ.pop("KIE_API_KEY", None)
os.environ.pop("OPENAI_API_KEY", None)

from mcp import Client  # noqa: E402
from drama_studio import builders, server  # noqa: E402
from drama_studio.engine import preflight as pf  # noqa: E402
from drama_studio.kit.drama_kit import cut as kcut, final_check  # noqa: E402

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


def has(lines, *pats):
    return any(all(re.search(p, l) for p in pats) for l in lines)


# ------------------------------------------------------------------------------------------------ a project folder
SCRIPT = """Title: The Receipt
BEAT 1: Hallway, day
DANA: You're home early.
MAYA: Where were you last night?
BEAT 2: Kitchen, night [pilot]
MAYA: Who gave you that?
DANA: Nobody. I bought it myself.
MAYA holds up the necklace.
BEAT 3: Kitchen, night
MAYA: Then where is the receipt?
"""


def project():
    ad = TMP / "proj" / "ads" / "receipt"
    for sub in ("voices", "refs/product", "clips"):
        (ad / sub).mkdir(parents=True, exist_ok=True)
    (ad / "SCRIPT.md").write_text(SCRIPT)
    for f in ("voices/MAYA.wav", "voices/DANA.wav"):
        ff("-f", "lavfi", "-i", "anoisesrc=d=3:c=pink:r=16000:a=0.2:seed=3", ad / f)   # Kie: 2-30 s
    for f in ("refs/maya-face.png", "refs/dana-face.png", "refs/kitchen-night.png", "refs/hallway.png",
              "refs/product/p1.jpg"):
        (ad / f).write_bytes(b"\x89PNG fake")
    return ad


def take(ad, beat, chars, room_ref, **kw):
    r = builders.video_prompt(beat, chars, room=kw.pop("room", "kitchen"), time_of_day=kw.pop("tod", ""),
                              room_ref=str(ad / room_ref), product_refs=kw.pop("product_refs", None),
                              model=kw.pop("model", None))
    return {"prompt": r["prompt"], **r["attach"], "model": r["model"], "duration": r["duration"], **kw}


def chars(ad, voices=True, who=("MAYA", "DANA")):
    out = []
    for n in who:
        c = {"name": n.title(), "face_ref": str(ad / f"refs/{n.lower()}-face.png")}
        if voices:
            c["voice_ref"] = str(ad / f"voices/{n}.wav")
        out.append(c)
    return out


BEAT1 = "BEAT 1: Hallway, day\nDANA: You're home early.\nMAYA: Where were you last night?"
BEAT2 = "BEAT 2: Kitchen, night\nMAYA: Who gave you that?\nDANA: Nobody. I bought it myself.\nMAYA holds up the necklace."
BEAT3 = "BEAT 3: Kitchen, night\nMAYA: Then where is the receipt?\nDANA stares at her."


def test_engine(ad):
    proj, _ = pf.load_project(ad)
    ok(set(proj["voices"]) == {"MAYA", "DANA"} and any("p1.jpg" in p for p in proj["product_photos"])
       and set(proj["beats"]) == {"1", "2", "3"}, "load_project: voices, product photos, script beats")
    # the pilot (beat 2) as build_video_prompt makes it: clean
    t2 = take(ad, BEAT2, chars(ad), "refs/kitchen-night.png", tod="night", product_refs=[str(ad / "refs/product/p1.jpg")],
              clip_id="T2")
    r = pf.check([t2], project=proj, product_words=["necklace"])
    ok(r["warnings"] == 0, "a correctly bound take (build_video_prompt + its attach list) is clean", r["text"])
    # deliberately mis-bound take: voices swapped, faces swapped, product photo dropped, night windows gone, too long
    bad = dict(t2, clip_id="T2b", model="seedance-2-fast", duration=20)
    im = list(t2["image_urls"])
    bad["image_urls"] = [im[0], im[2], im[1]]                       # faces swapped, product photo not attached
    bad["audio_urls"] = list(reversed(t2["audio_urls"]))
    bad["prompt"] = (t2["prompt"].replace("Time: night, fully dark outside, windows black, warm lamps on inside.",
                                          "Time: night, warm lamps on inside.")
                     .replace("- Use @Image4 only for the product: its exact shape, color and finish.\n", ""))
    r = pf.check([t2, bad], focus="T2b", project=proj, product_words=["necklace"])
    L = r["takes"]["T2b"]
    print(r["text"])
    ok(has(L, r"WARN @Audio1 is bound to MAYA", r"DANA\.wav") and has(L, r"WARN @Audio2 is bound to DANA", r"MAYA\.wav"),
       "voice refs attached in the wrong order -> WARN per slot")
    ok(has(L, r"WARN @Image2 is bound to MAYA", r"dana-face") and has(L, r"WARN @Image3 is bound to DANA", r"maya-face"),
       "face refs attached in the wrong order -> WARN per slot")
    ok(has(L, r"WARN this take shows the product but no @Image"), "product shot without a product photo -> WARN")
    ok(has(L, r"WARN night scene .* windows are dark"), "night scene without dark windows -> WARN")
    ok(has(L, r"WARN 20s is over seedance-2-fast's max of 15s"), "take over the model's max -> WARN")
    ok(any(re.search(r"MAYA's voice uses different files: DANA\.wav in T2b; MAYA\.wav in T2", g) for g in r["general"])
       and any(re.search(r"shared voice: DANA, MAYA both bind", g) for g in r["general"]),
       "cross-take: a character's voice changes file + one file bound to two characters -> WARN", str(r["general"]))
    # cross-take slot drift: beat 3 lists DANA first, so MAYA's voice lands in @Audio2 (it is @Audio1 in the pilot)
    t3 = take(ad, BEAT3, chars(ad, who=("DANA", "MAYA")), "refs/kitchen-night.png", tod="night", clip_id="T3")
    r = pf.check([t2, t3], focus="T3", project=proj, product_words=["necklace"])
    ok(any(re.search(r"MAYA's voice sits in different slots: @Audio1 in T2; @Audio2 in T3", g) for g in r["general"]),
       "cross-take: the same voice in a different @Audio slot -> WARN", str(r["general"]))
    # @Image count: prompt names a slot nothing is attached to; an attached file the prompt never names
    short = dict(t2, clip_id="T2c", image_urls=t2["image_urls"][:2])
    extra = dict(t2, clip_id="T2d", image_urls=t2["image_urls"] + [str(ad / "refs/hallway.png")])
    L = pf.check([short, extra], project=proj, product_words=["necklace"])["takes"]
    ok(has(L["T2c"], r"names @Image3, @Image4 but only 2 image"), "prompt names more @Image refs than attached -> WARN")
    ok(has(L["T2d"], r"never named in the prompt: @Image5", "hallway"), "attached ref the prompt never names -> WARN")
    # on-screen character without a face ref
    noface = take(ad, BEAT3, [{"name": "Maya", "face_ref": str(ad / "refs/maya-face.png"),
                               "voice_ref": str(ad / "voices/MAYA.wav")}, {"name": "Dana"}],
                  "refs/kitchen-night.png", tod="night", clip_id="T3")
    L = pf.check([t2, noface], focus="T3", project=proj)["takes"]["T3"]
    ok(has(L, r"WARN DANA is on screen but no face"), "on-screen character with no face/sheet ref -> WARN", str(L))
    # voices: the first take a character speaks in creates the voice ref; a later one must bind it
    a = take(ad, BEAT2, chars(ad, voices=False), "refs/kitchen-night.png", tod="night", clip_id="T2",
             product_refs=[str(ad / "refs/product/p1.jpg")], order=0)
    b = take(ad, BEAT1, chars(ad, voices=False), "refs/hallway.png", room="hallway", clip_id="T1", order=1)
    r = pf.check([a, b], product_words=["necklace"])                 # no project: no voices/ on disk
    ok(has(r["takes"]["T2"], r"ok   MAYA: no voice ref yet, so this take creates it")
       and has(r["takes"]["T1"], r"WARN MAYA has no voice ref and T2 is meant to create it"),
       "voice source: the pilot creates the ref (ok), a later take without it -> WARN")
    r = pf.check([b], project=proj)
    ok(has(r["takes"]["T1"], r"WARN DANA speaks but no @Audio is bound", r"DANA\.wav exists"),
       "voices/NAME.wav exists but the take binds no voice -> WARN")
    # a placeholder left in the attach list (true = attach later)
    ph = take(ad, BEAT1, [{"name": "Dana", "face_ref": True, "voice_ref": True},
                          {"name": "Maya", "face_ref": True, "voice_ref": True}], "refs/hallway.png",
              room="hallway", clip_id="T1")
    ok(has(pf.check([ph])["takes"]["T1"], r"WARN @Image2 is still a placeholder"), "placeholder ref -> WARN")
    return bad


async def test_tools(ad, bad):
    server.enable_local_mode()
    async with Client(server.mcp) as c:
        tools = {t.name for t in (await c.list_tools()).tools}
        ok("preflight" in tools, "preflight tool registered")
        good = take(ad, BEAT2, chars(ad), "refs/kitchen-night.png", tod="night",
                    product_refs=[str(ad / "refs/product/p1.jpg")])
        base = {"slug": "receipt", "project_dir": str(TMP / "proj"), "resolution": "480p"}
        d = res(await c.call_tool("render_clip", {**base, "clip_id": "T2", "prompt": good["prompt"],
                                                  "image_urls": good["image_urls"], "audio_urls": good["audio_urls"],
                                                  "model": "seedance-2.5", "duration": 10}))
        ok(d.get("dry_run") and d.get("preflight") == ["ok: refs and voice bindings look clean"],
           "render_clip dry run: preflight runs and a clean take says so", str(d.get("preflight")))
        ok((ad / "takes" / "T2.json").is_file(), "render_clip with project_dir saves the request to takes/<clip>.json")
        d = res(await c.call_tool("render_clip", {**base, "clip_id": "T2b", "prompt": bad["prompt"],
                                                  "image_urls": bad["image_urls"], "audio_urls": bad["audio_urls"],
                                                  "model": "seedance-2-fast", "duration": 10}))
        P = d.get("preflight") or []
        print("[render_clip dry run preflight]\n  " + "\n  ".join(P))
        ok(d.get("dry_run") and has(P, r"T2b: WARN @Audio1 is bound to MAYA") and has(P, r"windows are dark")
           and "preflight_note" in d and d["plan"]["credits"] > 0,
           "render_clip dry run: WARN lines included, nothing blocked (plan + cost still returned)")
        p = res(await c.call_tool("preflight", {"slug": "receipt", "project_dir": str(TMP / "proj"),
                                                "product_words": ["necklace"]}))
        ok(set(p["takes"]) >= {"T2", "T2b"} and p["warnings"] > 0 and p["takes"]["T2"] == ["ok"],
           "preflight tool: checks every take render_clip saw for the slug", str(p.get("takes")))
        p = res(await c.call_tool("preflight", {"takes": [{**good, "clip_id": "X1", "duration": 40,
                                                           "model": "seedance-2.5"}]}))
        ok(has(p["lines"], r"X1: WARN 40s is over seedance-2.5's max of 30s"), "preflight tool: inline takes work")
        st = res(await c.call_tool("start_here", {"stage": "render"}))
        ok("preflight" in st["current"]["tools"] and "preflight" in st["current"]["do"],
           "start_here render stage names preflight")
        st = res(await c.call_tool("start_here", {"stage": "review"}))
        ok("dead air" in st["current"]["do"] and "final_check" in st["current"]["do"],
           "start_here review stage names the new final_check checks")


# ------------------------------------------------------------------------------------------------ final_check
def test_final_check():
    d = TMP / "fc"
    (d / "clips").mkdir(parents=True)
    a, b = d / "clips" / "A.mp4", d / "clips" / "B.mp4"
    # A: sound the whole way (a line still sounding at its out); B: 2 s of digital silence, then the next line
    ff("-f", "lavfi", "-i", "testsrc2=s=480x854:r=24:d=4", "-f", "lavfi", "-i",
       "anoisesrc=d=4:c=pink:r=48000:a=0.5:seed=7", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
       "-shortest", a)
    ff("-f", "lavfi", "-i", "testsrc=s=480x854:r=24:d=4", "-f", "lavfi", "-i",
       "anoisesrc=d=4:c=pink:r=48000:a=0.5:seed=9", "-filter_complex", "[1:a]volume='if(lt(t,2),0,1)':eval=frame[a]",
       "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", b)
    wa = [{"w": "Who", "s": 0.2, "e": 0.6}, {"w": "gave", "s": 0.7, "e": 1.2}, {"w": "you", "s": 1.3, "e": 1.7},
          {"w": "that?", "s": 1.8, "e": 2.6}]
    wb = [{"w": "I", "s": 2.1, "e": 2.3}, {"w": "bought", "s": 2.35, "e": 2.8}, {"w": "it", "s": 2.85, "e": 3.0},
          {"w": "myself.", "s": 3.05, "e": 3.6}]
    (d / "clips" / "A.words.json").write_text(json.dumps({"words": wa}))
    (d / "clips" / "B.words.json").write_text(json.dumps({"words": wb}))
    edl = {"canvas": {"w": 480, "h": 854, "fps": 24}, "main": [
        {"id": "T2", "src": "../clips/A.mp4", "in": 0.0, "out": 2.2},
        {"id": "T3", "src": "../clips/B.mp4", "in": 0.0, "out": 4.0}]}
    (d / "edit").mkdir()
    (d / "edit" / "edl.json").write_text(json.dumps(edl))
    clean = d / "edit" / "clean.mp4"
    kcut.cut(d / "edit" / "edl.json", clean, deflash=False, roomtone=False, protect_words=False)  # 0.9.5: cut would fix it
    script = ("BEAT 1: Kitchen, night\nMAYA: Who gave you that?\nDANA: I bought it myself.\n"
              "MAYA: Then where is the receipt?\n")
    (d / "cues.json").write_text(json.dumps({"cues": [{"at": 0.2, "end": 2.2, "text": "Who gave you that?"}]}))
    r = final_check.check(clean, str(d / "cues.json"), 0.72, str(clean), script=script)
    L = r["lines"]
    print("[final_check]\n  " + "\n  ".join(L))
    ok(has(L, r"^FAIL clipped: @2\.2\ds \[T2\] 'that\?'"), "clipped word at a clip's out -> FAIL with the cut time")
    ok(has(L, r"^FAIL dead_air: @2\.2\ds", r"after 'that\?'"), "dead air after a hard cut -> FAIL with the cut time")
    ok(has(L, r"^WARN captions_cover:", r"'bought' 4\.\d\ds"), "captions cover too little of the speech -> WARN")
    ok(has(L, r"^WARN captions_script: 2 script line"), "script lines missing from the captions -> WARN")
    ok(has(L, r"^WARN script_lines: @\d+\.\d\ds line not heard", r"receipt"), "script line not heard -> WARN + time")
    ok(r["verdict"] == "FAIL", "verdict FAIL")
    # a planned silent beat ("hold": true) is not dead air; a script far longer than the video -> runtime WARN
    edl["main"][1]["hold"] = True
    edl["main"][0]["out"] = 2.7
    (d / "edit" / "edl.json").write_text(json.dumps(edl))
    kcut.cut(d / "edit" / "edl.json", clean, deflash=False, roomtone=False, protect_words=False)  # 0.9.5: cut would fix it
    long_script = script + "".join(f"DANA: I already told you everything about it, line {i}.\n" for i in range(8))
    r = final_check.check(clean, edit=str(clean), script=long_script)
    L = r["lines"]
    print("[final_check v2]\n  " + "\n  ".join(L))
    ok(not has(L, r"^(FAIL|WARN) dead_air") and not has(L, r"^FAIL clipped"),
       "hold:true beat is not dead air; an out after the last word is not clipped")
    ok(has(L, r"^WARN script_length: .* lines need ~\d+s"), "runtime far under what the script needs -> WARN")
    ok(has(L, r"^WARN captions_script: the script has \d+ spoken line\(s\) but no cues"),
       "script given but no cues -> captions not checked WARN")
    # no edit / script / words: the old checks only (no new rows)
    r = final_check.check(clean)
    ok(not any(x["check"] in ("clipped", "dead_air", "script_words", "captions_script") for x in r["checks"]),
       "without edit/script/words final_check runs only the old checks")


def main():
    ad = project()
    bad = test_engine(ad)
    asyncio.run(test_tools(ad, bad))
    test_final_check()
    print(f"ALL PASS ({N['pass']} checks)")
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
