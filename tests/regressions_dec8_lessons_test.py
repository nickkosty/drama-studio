"""Regression tests for the production lessons (music prompts + level, captions on-while-spoken, raw dialogue audio,
line levelling, the new final_check checks, upscale, advisory script rules, the cold-viewer story_check).

Synthetic media only (ffmpeg lavfi: moving testsrc2 pictures, harmonic 'voice' bursts at known times, seeded noise).
No network, no paid calls (DRAMA_STUDIO_OFFLINE=1, no Kie key).

  uv run python tests/regressions_dec8_lessons_test.py
"""
import asyncio, inspect, json, os, pathlib, random, subprocess, sys, tempfile, time, warnings

warnings.filterwarnings("ignore")
TMP = pathlib.Path(tempfile.mkdtemp(prefix="ds-dec8-"))
os.environ.update({"DRAMA_STUDIO_HOME": str(TMP / "home"), "DRAMA_STUDIO_OFFLINE": "1"})
os.environ.pop("KIE_API_KEY", None)

from mcp import Client  # noqa: E402
from drama_studio import server  # noqa: E402
from drama_studio.engine import estimate as est, music_prompts, script_check as sc, story_check as stc  # noqa: E402
from drama_studio.kit.drama_kit import align, captions, cut as kcut, final_check, music, review_pack  # noqa: E402
from drama_studio.kit.drama_kit import voice_clip  # noqa: E402

N = {"pass": 0}
HARM = "(0.30*sin(2*PI*150*t)+0.20*sin(2*PI*300*t)+0.15*sin(2*PI*450*t)+0.10*sin(2*PI*600*t))"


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


def gate(spans):
    return "+".join(f"between(t,{a},{b})" for a, b in spans) or "0"


def voiced_clip(path, secs, spans, amp=1.0, noise=0.0005, hiss=0.0, still=False):
    """Moving picture (or a still one) + harmonic 'voice' bursts in spans [(a, b)] at amp, a faint seeded noise
    floor, optional hiss-band (>6 kHz) noise at `hiss` amplitude."""
    pic = (f"color=c=gray:s=480x854:r=24:d={secs}" if still else f"testsrc2=s=480x854:r=24:d={secs}")
    expr = f"{amp}*({gate(spans)})*{HARM}+{noise}*(random(0)-0.5)"
    args = ["-f", "lavfi", "-i", pic, "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=48000:d={secs}"]
    if hiss:
        args += ["-f", "lavfi", "-i", f"anoisesrc=d={secs}:c=white:r=48000:a={hiss}:seed=3",
                 "-filter_complex", "[2:a]highpass=f=6500,highpass=f=6500[h];[1:a][h]amix=inputs=2:normalize=0[a]",
                 "-map", "0:v", "-map", "[a]"]
    else:
        args += ["-map", "0:v", "-map", "1:a"]
    ff(*args, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", path)
    return path


def words_json(path, ws):
    pathlib.Path(path).write_text(json.dumps({"words": ws}))


def wl(spans, names):
    return [{"w": n, "s": a, "e": b} for (a, b), n in zip(spans, names)]


def st(r, name):
    return [x for x in r["checks"] if x["check"] == name]


# ------------------------------------------------------------------------------------------------ 1. music
def test_music_prompts():
    neg = server.BED_NEGATIVE.lower()
    need = ["drums", "percussion", "beat", "vocals", "choir", "guitar", "brass", "horns", "epic", "heroic",
            "adventure", "action", "orchestral hits", "pirate", "battle", "trailer", "uplifting pop", "corporate",
            "electronic"]
    ok(all(w in neg for w in need), "dec8 music: default negative_tags block every lesson term",
       str([w for w in need if w not in neg]))
    ok(inspect.signature(server.make_music).parameters["negative_tags"].default == server.BED_NEGATIVE,
       "dec8 music: make_music uses the new negatives by default")
    s = server.bed_style("epic dramatic cinematic orchestral score, felt piano, amplify the emotion", 18, 30)
    low = s.lower()
    ok(not any(w in low for w in ("epic", "dramatic", "cinematic", "orchestral", "amplify")) and "felt piano" in low
       and "no drums" in low and "around 18 seconds" in low and "no vocals" in low,
       "dec8 music: bed_style strips big feeling words, keeps instruments, adds no drums + one soft swell", s)
    ok("family drama" in server.bed_style("intimate family drama TV underscore, felt piano, 66 bpm, minor key"),
       "dec8 music: 'drama' survives (only 'dramatic' is removed)")
    _, removed, notes = music_prompts.lint("powerful intense music")
    ok(set(removed) == {"powerful", "intense"} and any("instruments" in n for n in notes)
       and any("bpm" in n for n in notes), "dec8 music: lint reports removed words + missing instruments/bpm/key")
    good = music_prompts.SECTIONS["hook"]
    ok(not music_prompts.lint(good)[1] and "bpm" in good and "no drums" in good,
       "dec8 music: section templates pass their own lint (instrument + key + bpm + dynamics)")
    try:
        music_prompts.section_style("reveal")
        ok(False, "dec8 music: reveal section")
    except ValueError as e:
        ok("silent" in str(e), "dec8 music: the reveal section is silence, not a cue")


async def test_music_tools():
    server.enable_local_mode()
    async with Client(server.mcp) as c:
        lm = res(await c.call_tool("list_music", {}))
        cb = lm.get("custom_bed") or {}
        secs = {x["section"]: x["style"] for x in cb.get("one_cue_per_section", [])}
        ok(list(secs) == list(music_prompts.SECTION_ORDER) and secs["reveal"].startswith("SILENCE")
           and "18 dB" in lm.get("level", ""), "dec8 list_music: section templates, silence on the reveal, 18 dB level")
        d = res(await c.call_tool("make_music", {"slug": "door", "style": "epic dramatic powerful score",
                                                 "cut_seconds": 30, "payoff_at": 20}))
        inp = d["plan"]["input"]
        ok(d.get("dry_run") and "epic" not in inp["style"].lower() and "pirate" in inp["negative_tags"]
           and any("removed" in n for n in d["plan"].get("style_notes", [])),
           "dec8 make_music dry run: risky words removed + reported, negatives sent", json.dumps(d)[:400])
        d = res(await c.call_tool("make_music", {"slug": "door", "section": "grief", "cut_seconds": 30}))
        ok(d["plan"]["input"]["style"].startswith("tender solo felt piano") and d["plan"]["section"] == "grief",
           "dec8 make_music section=grief: the tested template is the style")


def test_music_level():
    d = TMP / "mus"
    d.mkdir()
    spans = [(x, x + 1.6) for x in (0.5, 3.0, 5.5, 8.0, 10.5, 13.0)]
    v = voiced_clip(d / "cut.mp4", 15, spans)
    song = d / "bed.wav"
    ff("-f", "lavfi", "-i", "anoisesrc=d=20:c=pink:r=48000:a=0.4:seed=21", "-af", "lowpass=f=3000", "-ac", "2", song)
    r = music.mix_preset(v, d / "out.mp4", str(song))
    u = r["loudness"]["music_under_dialogue_db"]
    ok(abs(u - 18) <= 1.5 and r["check"] == "dialogue wins" and r["level_mode"].startswith("target 18"),
       "dec8 music: default level lands the bed ~18 dB under the dialogue (measured after the duck)", json.dumps(r))
    r = music.mix_preset(v, d / "loud.mp4", str(song), level_db=-8)
    u2 = r["loudness"]["music_under_dialogue_db"]
    ok(u2 < 15 and "18" in r["check"] and r["level_mode"] == "level_db as given",
       "dec8 music: an explicit loud level_db is kept but flagged (aim for ~18)", json.dumps(r))
    ok(all(p["level_db"] == -18.0 for p in music.list_presets()), "dec8 music: presets list -18 dB")


# ------------------------------------------------------------------------------------------------ 2. captions
def test_cues():
    ws = [{"w": "Mom!", "s": 0.0, "e": 0.25, "speaker": "LEAH"}, {"w": "Who", "s": 0.5, "e": 0.7, "speaker": "MARK"},
          {"w": "is", "s": 0.72, "e": 0.8, "speaker": "MARK"}, {"w": "Sam?", "s": 0.82, "e": 1.1, "speaker": "MARK"},
          {"w": "No.", "s": 3.0, "e": 3.2, "speaker": "LEAH"}]
    c = captions.cues(ws)["cues"]
    ok([x["text"] for x in c] == ["Mom!", "Who is Sam?", "No."], "dec8 cues: short cues stay their own (no merging)",
       str(c))
    ok(abs(c[0]["end"] - 0.35) < 1e-6 and abs(c[2]["end"] - 3.3) < 1e-6 and abs(c[1]["end"] - 1.2) < 1e-6,
       "dec8 cues: on while spoken + 0.1 s tail, no minimum length", str(c))
    ok(c[1]["end"] < c[2]["at"] - 1.0, "dec8 cues: off in the pause")
    # fuzz: random word streams (tiny words, speaker flips, pauses); a single pass always ends and keeps the rules
    rnd = random.Random(8)
    t0 = time.time()
    for _ in range(300):
        t, ws = 0.0, []
        for k in range(rnd.randint(1, 400)):
            t += rnd.choice([0.0, 0.01, 0.05, 0.2, 0.5, 1.2])
            d = rnd.choice([0.02, 0.05, 0.1, 0.3, 0.6])
            ws.append({"w": rnd.choice(["a", "no.", "why?", "Sam,", "ok"]), "s": round(t, 3), "e": round(t + d, 3),
                       "speaker": rnd.choice(["A", "B"]) if rnd.random() < 0.3 else (ws[-1]["speaker"] if ws else "A")})
            t += d
        cl = captions.cues(ws)["cues"]
        flat = " ".join(x["text"] for x in cl).split()
        assert flat == [w["w"] for w in ws], "every word once, in order"
        k = 0
        for i, x in enumerate(cl):
            n = len(x["text"].split())
            grp = ws[k:k + n]
            k += n
            assert len({g["speaker"] for g in grp}) == 1, "never two speakers"
            assert abs(x["at"] - grp[0]["s"]) < 1e-6, "starts on its first word"
            assert x["end"] <= grp[-1]["e"] + 0.1 + 1e-6, "ends <= last word + 0.1"
            if i + 1 < len(cl):
                assert x["end"] <= cl[i + 1]["at"] + 1e-6, "never over the next cue"
    ok(time.time() - t0 < 20, "dec8 cues: 300 random streams (up to 400 words) finish fast: nothing can loop, every "
       "word once, one speaker per cue, on while spoken")
    out = align.finish([{"at": 1.0, "end": 1.2, "text": "No."}], [(1.0, 1.2, 0.9)], 24.0)
    ok(abs(out[0]["end"] - align.snap(1.3, 24.0)) < 1e-6,
       "dec8 align.finish: no 0.7 s minimum, end = last word + 0.1 (frame-snapped)", str(out))
    ok(inspect.signature(align.align).parameters["min_show"].default == 0.0
       and inspect.signature(align.align).parameters["hold"].default == 0.1, "dec8 align: defaults min_show 0, hold 0.1")


def test_caption_sync():
    d = TMP / "cap"
    d.mkdir()
    spans = [(1.0, 1.5), (2.5, 3.0), (4.0, 4.6)]
    v = voiced_clip(d / "v.mp4", 5.5, spans)
    # transcriber starts run early by 0.1 s; the check measures the real onset after each pause
    words_json(d / "w.json", [{"w": "Hello", "s": 0.9, "e": 1.2}, {"w": "there.", "s": 1.2, "e": 1.5},
                              {"w": "Where", "s": 2.4, "e": 2.7}, {"w": "were", "s": 2.7, "e": 2.85},
                              {"w": "you?", "s": 2.85, "e": 3.0}, {"w": "Out.", "s": 3.9, "e": 4.6}])
    (d / "cues.json").write_text(json.dumps({"cues": [
        {"at": 1.0, "end": 1.6, "text": "Hello there."}, {"at": 2.15, "end": 3.1, "text": "Where were you?"},
        {"at": 4.05, "end": 4.2, "text": "Out."}]}))
    r = final_check.check(v, str(d / "cues.json"), 0.72, words=str(d / "w.json"))
    cs = st(r, "caption_sync")
    print("[caption_sync]\n  " + "\n  ".join(x for x in r["lines"] if "caption" in x))
    ok(len(cs) == 1 and cs[0]["status"] == "FAIL" and "Where were" in cs[0]["detail"] and "early" in cs[0]["detail"],
       "dec8 final_check caption_sync: a cue 350 ms early FAILs; on-time and 50 ms-late cues pass", str(cs))
    ok(not [x for x in st(r, "captions") if x["status"] != "PASS"],
       "dec8 final_check: a 0.15 s cue is not flagged (no minimum caption length)", str(st(r, "captions")))


# ------------------------------------------------------------------------------------------------ 3. audio
def test_audio():
    ok(inspect.signature(voice_clip.extract).parameters["denoise"].default is False
       and inspect.signature(server.voice_clip).parameters["denoise"].default is False,
       "dec8 voice_clip: raw by default (kit + MCP tool)")
    d = TMP / "aud"
    d.mkdir()
    spans = [(0.3, 2.3), (2.4, 4.4), (4.5, 6.5), (6.6, 8.6)]
    take = voiced_clip(d / "take.mp4", 9, spans)
    seen = []
    real = voice_clip.media.ffmpeg
    voice_clip.media.ffmpeg = lambda *a, **k: (seen.append(" ".join(map(str, a))), real(*a, **k))[1]
    try:
        r = voice_clip.extract(take, d / "v.wav", words=wl(spans, ["one", "two", "three", "four"]), min_s=4, max_s=9)
    finally:
        voice_clip.media.ffmpeg = real
    ok(r["audio"] == "raw (no denoise)" and not any("afftdn" in s or "highpass" in s for s in seen),
       "dec8 voice_clip: no afftdn/highpass in the ffmpeg calls, result says raw", str(seen)[:300])
    # line levelling in the cut
    g = kcut.level_gains([(0, -20, None, True), (1, -30, None, True), (2, -21, None, True), (3, -45, None, True),
                          (4, None, 3, True), (5, -19, None, False)])
    ok(g[1] == 6.0 and g[3] == 0.0 and g[4] == 3.0 and g[5] == 0.0 and abs(g[0]) < 1.01,
       "dec8 cut.level_gains: +-6 dB cap, room-tone clip and level:false left alone, manual gain kept", str(g))
    a = voiced_clip(d / "A.mp4", 3, [(0.2, 2.8)], amp=1.0)
    b = voiced_clip(d / "B.mp4", 3, [(0.2, 2.8)], amp=0.4)   # ~8 dB quieter take
    edl = {"canvas": {"w": 480, "h": 854, "fps": 24}, "main": [
        {"id": "A", "src": str(a), "in": 0, "out": 3}, {"id": "B", "src": str(b), "in": 0, "out": 3}]}
    (d / "edl.json").write_text(json.dumps(edl))
    r = kcut.cut(d / "edl.json", d / "clean.mp4", deflash=False, roomtone=False)
    la, lb = music.loudness(d / "clean.mp4", 0.2, 2.6), music.loudness(d / "clean.mp4", 3.2, 2.6)
    ok(isinstance(r["levels"], dict) and abs(la - lb) <= 1.5,
       f"dec8 cut: an 8 dB quieter take is levelled to match (A {la}, B {lb} LUFS)", json.dumps(r.get("levels")))
    edl["level"] = False
    (d / "edl.json").write_text(json.dumps(edl))
    kcut.cut(d / "edl.json", d / "raw.mp4", deflash=False, roomtone=False)
    la, lb = music.loudness(d / "raw.mp4", 0.2, 2.6), music.loudness(d / "raw.mp4", 3.2, 2.6)
    ok(la - lb > 3, "dec8 cut: \"level\": false leaves the takes as they are", f"A {la} B {lb}")
    ok(kcut.VO_DUCK == -17.0, "dec8 cut: background ducks -17 dB under narration by default")


# ------------------------------------------------------------------------------------------------ 4. QC
def edit_of(d, clips):
    edl = {"canvas": {"w": 480, "h": 854, "fps": 24}, "level": False, "main": clips}
    (d / "edl.json").write_text(json.dumps(edl))
    kcut.cut(d / "edl.json", d / "clean.mp4", deflash=False, roomtone=False)
    return d / "clean.mp4"


def test_qc():
    d = TMP / "qc"
    d.mkdir()
    sa = [(0.3, 0.9), (1.0, 1.6)]
    a = voiced_clip(d / "A.mp4", 2.0, sa)
    words_json(d / "A.words.json", wl(sa, ["Who", "called?"]))
    sb = [(0.8, 1.4), (1.5, 2.2)]
    b = voiced_clip(d / "B.mp4", 3.0, [(0.05, 0.17)] + sb)        # 120 ms voiced blip right at its in point
    words_json(d / "B.words.json", wl(sb, ["Nobody", "did."]))
    c = voiced_clip(d / "C.mp4", 3.0, sb)
    words_json(d / "C.words.json", wl(sb, ["Nobody", "did."]))
    clean = edit_of(d, [{"id": "T1", "src": str(a), "in": 0, "out": 2.0}, {"id": "T2", "src": str(b), "in": 0, "out": 3.0}])
    r = final_check.check(clean, edit=str(clean))
    print("[blip]\n  " + "\n  ".join(r["lines"]))
    bl = st(r, "blip")
    ok(bl and bl[0]["status"] == "FAIL" and 1.95 <= bl[0]["t"] <= 2.2,
       "dec8 final_check blip: a 120 ms voiced burst at the cut that is no word -> FAIL at ~2.05 s", str(bl))
    clean = edit_of(d, [{"id": "T1", "src": str(a), "in": 0, "out": 2.0}, {"id": "T2", "src": str(c), "in": 0, "out": 3.0}])
    r = final_check.check(clean, edit=str(clean))
    ok([x["status"] for x in st(r, "blip")] == ["PASS"], "dec8 final_check blip: a clean cut passes",
       str(st(r, "blip")))
    ok([x["status"] for x in st(r, "hiss")] == ["PASS"], "dec8 final_check hiss: matching floors pass",
       str(st(r, "hiss")))
    # hiss: the second take carries a hiss band under its pauses (a denoised/boosted take)
    h = voiced_clip(d / "H.mp4", 3.0, sb, hiss=0.05)
    words_json(d / "H.words.json", wl(sb, ["Nobody", "did."]))
    clean = edit_of(d, [{"id": "T1", "src": str(a), "in": 0, "out": 2.0}, {"id": "T2", "src": str(h), "in": 0, "out": 3.0}])
    r = final_check.check(clean, edit=str(clean))
    hs = st(r, "hiss")
    ok(hs and all(x["status"] == "WARN" for x in hs) and any("T2" in x["detail"] for x in hs),
       "dec8 final_check hiss: a hiss floor jump between clips -> WARN naming the clip", str(hs))
    # frozen picture >= 0.8 s: FAIL in a cut unless the clip is a planned still
    s = voiced_clip(d / "S.mp4", 1.5, [], still=True)
    clips = [{"id": "T1", "src": str(a), "in": 0, "out": 2.0}, {"id": "T5", "src": str(s), "in": 0, "out": 1.5}]
    clean = edit_of(d, clips)
    fz = st(final_check.check(clean, edit=str(clean)), "frozen")
    ok(fz and fz[0]["status"] == "FAIL", "dec8 final_check frozen: a 1.5 s still in a cut -> FAIL (>= 0.8 s)", str(fz))
    clips[1]["hold"] = True
    clean = edit_of(d, clips)
    fz = st(final_check.check(clean, edit=str(clean)), "frozen")
    ok(fz and fz[0]["status"] == "WARN", "dec8 final_check frozen: hold:true marks a planned still -> WARN only", str(fz))
    # line loudness: lines 10 dB apart
    spans = [(x, x + 1.0) for x in (0.3, 1.8, 3.3, 4.8, 6.3, 7.8)]
    ln = d / "lines.mp4"
    expr = "+".join(f"{1.0 if i % 2 == 0 else 0.3}*between(t,{a},{b})" for i, (a, b) in enumerate(spans))
    ff("-f", "lavfi", "-i", "testsrc2=s=480x854:r=24:d=9", "-f", "lavfi", "-i",
       f"aevalsrc='({expr})*{HARM}+0.0005*(random(0)-0.5)':s=48000:d=9", "-map", "0:v", "-map", "1:a",
       "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", ln)
    words_json(d / "lines.json", wl(spans, ["one.", "two.", "three.", "four.", "five.", "six."]))
    r = final_check.check(ln, words=str(d / "lines.json"))
    ll = st(r, "line_loudness")
    ok(ll and ll[0]["status"] == "WARN" and "spread" in ll[0]["detail"],
       "dec8 final_check line_loudness: lines 10 dB apart -> WARN", str(ll))
    # misheard brand: the script says it twice, the words heard it once ('Valora' for a made-up brand 'Velora')
    script = "BEAT 1: Kitchen\nMAYA: Is that from Velora?\nDANA: Yes, Velora.\n"
    words_json(d / "brand.json", [{"w": "Is", "s": 0.3, "e": 0.4}, {"w": "that", "s": 0.45, "e": 0.6},
                                  {"w": "from", "s": 0.62, "e": 0.8}, {"w": "Valora?", "s": 0.82, "e": 1.3},
                                  {"w": "Yes,", "s": 1.8, "e": 2.0}, {"w": "Velora.", "s": 2.05, "e": 2.6}])
    r = final_check.check(ln, script=script, words=str(d / "brand.json"), brand="Velora")
    br = st(r, "brand")
    ok(br and br[0]["status"] == "WARN" and "Valora" in br[0]["detail"],
       "dec8 final_check brand: brand heard fewer times than the script says -> WARN with the close-sounding word",
       str(br))
    ok("lens" in review_pack.CHECKLIST.split("Not defects")[1] and "Crying" in review_pack.CHECKLIST
       and "same voice" in review_pack.CHECKLIST, "dec8 review_pack: lens is not a defect, crying light, shared voice")
    ok("lens" in final_check.__doc__ and "Not a defect" in final_check.__doc__, "dec8 final_check: lens never flagged")


# ------------------------------------------------------------------------------------------------ 5-7
SCRIPT = ("Title: Receipt\nBEAT 1: Kitchen\nVO: Velora saved my marriage.\nMAYA: Velora sale, 50% off!\n"
          + "".join(f"DANA: Line {i} about it.\n" for i in range(8))
          + "BEAT 2: Hall\nVO: That was last year.\nVO: Then everything changed.\nVO: I still think of it.\n"
            "MAYA: I love you.\n")


def test_rules():
    e = est.estimate(SCRIPT)
    ok(e["upscale_credits"] == 0 and not any("upscale" in w for w in e["warnings"]),
       "dec8 estimate: no upscale by default for a new ad")
    e = est.estimate(SCRIPT, upscale=True)
    ok(e["upscale_credits"] > 0 and any("proved itself" in w and "garble" in w for w in e["warnings"]),
       "dec8 estimate: upscale=true warns (only variations of proven winners; garbles product/screen text)")
    facts = "Brand: Velora\nOffer phrases: buy 2 get 1\n"
    r = sc.check(SCRIPT, facts)
    print("[script_check]\n" + sc.render_text("SCRIPT", r))
    cf = [f for f in r["fails"] if not f.startswith("close:")]
    ok(not cf, "dec8 script_check: creative rules never FAIL (only the close brand/offer/where-to-buy can)", str(r["fails"]))
    W = " | ".join(r["warns"])
    ok("ad hook" in W and "talk run" in W, "dec8 script_check: hook / talk run are WARN (close brand/offer/where stays FAIL: an ad must sell)", W)
    ok(any("narration" in n and "info only" in n for n in r["notes"]) and not any("narration" in w for w in r["warns"])
       and "advice" in r["advisory"], "dec8 script_check: narration length/count is a NOTE (info only)", str(r["notes"]))
    ok(not sc.check("no beats here")["ok"], "dec8 script_check: a script with no beats still FAILs (mechanical)")


async def test_story_tools():
    server.enable_local_mode()
    async with Client(server.mcp) as c:
        tools = {t.name for t in (await c.list_tools()).tools}
        ok("story_check" in tools, "dec8 story_check: tool registered")
        d = res(await c.call_tool("story_check", {"script_text": SCRIPT}))
        ok("wait, what" in d["prompt"] and SCRIPT.strip() in d["prompt"] and "never seen" in d["system"]
           and "free" in d["cost"] and d["mode"] == "single",
           "dec8 story_check: prompt-only cold-viewer read, the member's own model runs it")
        d = res(await c.call_tool("story_check", {"script_text": SCRIPT, "hooks": True, "audience": "a dad aged 40"}))
        ok("EACH hook" in d["prompt"] and d["system"].startswith("You are a dad aged 40"),
           "dec8 story_check: hooks mode + audience")
        ans = ('1. [watch] > "MAYA: Velora sale"\n   - **Q:** Who is Maya talking to?\n   - **Fix:** Name Dana.\n'
               '2. [H-A] [logic] > "VO: That was last year."\n   - **Q:** Why now?\n   - **Fix:** Add a reason.\n')
        d = res(await c.call_tool("story_check", {"script_text": SCRIPT, "answer": ans}))
        ok(d["count"] == 2 and d["items"][0]["q"].startswith("Who is Maya") and d["items"][1]["hook"] == "H-A"
           and d["items"][1]["kind"] == "logic", "dec8 story_check: answer parsed into items")
        sc_ = res(await c.call_tool("script_check", {"script_text": SCRIPT}))
        ok("story_check" in sc_["next"], "dec8 script_check next step points at story_check")
    ok(stc.audience_from_style({"age": "35-54", "gender": "women"}) == "a woman aged 35-54 scrolling a social media "
       "feed", "dec8 story_check: STYLE.md audience becomes the viewer")


def main():
    test_music_prompts()
    asyncio.run(test_music_tools())
    test_music_level()
    test_cues()
    test_caption_sync()
    test_audio()
    test_qc()
    test_rules()
    asyncio.run(test_story_tools())
    print(f"\nALL PASS ({N['pass']} checks)")


if __name__ == "__main__":
    main()
