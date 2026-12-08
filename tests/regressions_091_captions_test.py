"""Regression tests for frame-accurate captions (forced alignment + frame-grid snapping) and the hook near-duplicate
check.

- timing logic (pure): word normalising, frame snapping, start/end/min-show/next-cue rules, never reordering
- fallback: no aligner / a broken aligner / a failing align step never fails the caption step; the note says why
- burn: cues are timed before burning and the cues actually burned are saved as <out>.cues.json
- real speech (when the optional aligner is installed and macOS `say` exists): a track built from per-word `say`
  clips at seeded offsets (true onsets measured from each clip), cue times pushed off by a seeded -0.4..+0.1 s like a
  transcriber's; every aligned cue must start within 1 frame (24 fps) of its first spoken word. Otherwise SKIP with
  the reason.
- hook_check: seeded synthetic videos (ffmpeg `life` with a seed + seeded noise audio): same opening = TOO SIMILAR,
  different opening = ok; MCP tool + kit command (exit 1 on a flagged pair).

  uv run python tests/regressions_091_captions_test.py
"""
import array, asyncio, json, os, pathlib, random, shutil, subprocess, sys, tempfile, time, warnings, wave

warnings.filterwarnings("ignore")
TMP = pathlib.Path(tempfile.mkdtemp(prefix="ds-091-"))
os.environ.update({"DRAMA_STUDIO_HOME": str(TMP / "home"), "DRAMA_STUDIO_OFFLINE": "1"})
os.environ.pop("KIE_API_KEY", None)

from mcp import Client  # noqa: E402
from drama_studio import server  # noqa: E402
from drama_studio.kit.drama_kit import align, captions, hook_check  # noqa: E402

N = {"pass": 0, "skip": 0}
FPS = 24.0
FRAME = 1 / FPS
KIT = pathlib.Path(server.__file__).parent / "kit"


def ok(cond, label, extra=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        sys.stdout.flush()
        os._exit(1)
    N["pass"] += 1


def skip(label, why):
    print(f"SKIP {label}: {why}")
    N["skip"] += 1


def ff(*a):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, a)], check=True)


def res(r):
    if getattr(r, "structured_content", None):
        d = r.structured_content
        return d.get("result", d) if isinstance(d, dict) and set(d) == {"result"} else d
    return json.loads(r.content[0].text)


def on_grid(t, fps=FPS):
    return abs(t * fps - round(t * fps)) < 0.03


# ------------------------------------------------------------------------------------------------ synthetic media
def noise_video(path, secs, seed, w=270, h=480, fps=FPS, look="life", bright=0.0):
    """Seeded moving picture (Conway's life from a seed) + seeded pink-noise audio. Never a sine tone."""
    src = (f"life=s={w}x{h}:r={fps}:seed={seed}:ratio=0.45:mold=10:life_color=#d8c0a0:death_color=#203040"
           if look == "life" else f"color=c=gray:s={w}x{h}:r={fps}")
    ff("-f", "lavfi", "-i", src, "-f", "lavfi", "-i", f"anoisesrc=d={secs}:c=pink:r=48000:a=0.05:seed={seed}",
       "-t", secs, "-vf", f"eq=brightness={bright},format=yuv420p", "-c:v", "libx264", "-preset", "ultrafast",
       "-c:a", "aac", "-shortest", path)
    return path


def _pcm(path):
    with wave.open(str(path)) as f:
        a = array.array("h")
        a.frombytes(f.readframes(f.getnframes()))
        return a, f.getframerate()


def _edges(path, thr=0.02):
    """(onset, offset) seconds of the audible part of a clean clip: first/last 5 ms window above thr (-34 dBFS)."""
    a, sr = _pcm(path)
    win = int(sr * 0.005)
    hot = [k for k in range(0, len(a) - win, win) if max(abs(v) for v in a[k:k + win]) / 32768 > thr]
    return (hot[0] / sr, (hot[-1] + win) / sr) if hot else (0.0, len(a) / sr)


LINES = ["Who is Sam?", "Nobody, I swear.", "Then why does he", "call you every night?", "It is not what",
         "you think it is.", "Show me the phone.", "Fine. Look at it.", "Twelve missed calls.", "I can explain.",
         "Explain it to me", "right now."]


def speech_cut(wd, seed=91):
    """Per-word `say` clips laid out tightly (20-80 ms audible gaps inside a line, 120-450 ms between lines) over a
    seeded low pink-noise floor, on a 24 fps video. Returns (cut.mp4, clean speech.wav, truth cues)."""
    rnd = random.Random(seed)
    wd.mkdir(parents=True, exist_ok=True)
    SR = 16000
    t, parts, truth = 0.6, [], []
    for li, line in enumerate(LINES):
        first = None
        last_end = t
        for wi, word in enumerate(line.split()):
            aiff, w = wd / f"w{li}_{wi}.aiff", wd / f"w{li}_{wi}.wav"
            subprocess.run(["say", "-o", str(aiff), word], check=True)
            ff("-i", aiff, "-ac", "1", "-ar", SR, w)
            on, off = _edges(w)
            place = t - on                       # audible onset lands exactly at t
            parts.append((w, place))
            first = t if first is None else first
            last_end = place + off
            t = last_end + rnd.uniform(0.02, 0.08)
        truth.append({"at": round(first, 4), "end": round(last_end, 4), "text": line})
        t = last_end + rnd.uniform(0.12, 0.45)
    total = t + 0.6
    ins, flt = [], []
    for k, (w, off) in enumerate(parts):
        ins += ["-i", w]
        flt.append(f"[{k + 1}:a]adelay={max(0, round(off * 1000))}:all=1[a{k}]")
    n = len(parts)
    ff("-f", "lavfi", "-i", f"anoisesrc=d={total:.3f}:c=pink:r={SR}:a=0.003:seed={seed}", *ins, "-filter_complex",
       ";".join(flt) + ";[0:a]" + "".join(f"[a{k}]" for k in range(n)) + f"amix=inputs={n + 1}:normalize=0[o]",
       "-map", "[o]", "-ar", SR, wd / "speech.wav")
    ff("-f", "lavfi", "-i", f"color=c=0x303840:s=270x480:r={FPS:g}:d={total:.3f}", "-i", wd / "speech.wav",
       "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", wd / "cut.mp4")
    return wd / "cut.mp4", wd / "speech.wav", truth


def drifted(truth, seed=7):
    """What a transcriber hands over: starts 0.4 s early .. 0.1 s late, ends +-0.2 s."""
    rnd = random.Random(seed)
    return [{**c, "at": round(max(0.0, c["at"] + rnd.uniform(-0.4, 0.1)), 3),
             "end": round(c["end"] + rnd.uniform(-0.2, 0.2), 3)} for c in truth]


# ------------------------------------------------------------------------------------------------ tests
def test_pure():
    ok(align.words_of("Fine. 2 o'clock, Sam's!") == ["fine", "two", "o'clock", "sam's"]
       and align.words_of("Hm? ...") == ["hm", ""], "words_of: lower case, digits spelled, punctuation dropped")
    ok(align.snap(1.0, 24) == 1.0 and align.snap(1.02, 24) == 1.0 and align.snap(1.03, 24) == 1.042
       and align.snap(-0.2, 24) == 0.0 and align.snap(0.51, 30) == 0.5, "snap: nearest frame boundary, never < 0")
    cl = [{"at": 1.0, "end": 1.6, "text": "Who is Sam?"}, {"at": 1.7, "end": 2.2, "text": "Nobody."},
          {"at": 2.25, "end": 3.0, "text": "Hm?"}, {"at": 3.1, "end": 4.0, "text": "Then why?"}]
    out = align.finish(cl, [(1.23, 1.81, 0.9), (2.01, 2.3, 0.9), None, (3.40, 3.9, 0.8)], FPS)
    ok(out[0]["at"] == 1.25 and out[1]["at"] == 2.0 and out[3]["at"] == 3.417, "finish: start on the word's frame",
       str([o["at"] for o in out]))
    ok(out[0]["end"] == 1.917 and out[0]["end"] <= out[1]["at"],
       "finish: a cue ends at its last word + hold (0.1 s), before the next", str(out[:2]))
    ok(out[1]["end"] == out[2]["at"], "finish: a cue is cut where the next starts (never overlaps)", str(out[1:3]))
    ok(out[1]["end"] == 2.25 and out[2]["at"] == 2.25, "finish: a kept cue keeps its own start (snapped)", str(out))
    ok(out[3]["end"] == align.snap(4.0, FPS),
       "finish: a short last line ends at its last word + 0.1 s (updated: no 0.7 s minimum)",
       str(out[3]))
    ok(all(on_grid(o["at"]) and on_grid(o["end"]) for o in out), "finish: every start/end on the 24 fps grid",
       str(out))
    o2 = align.finish([{"at": 1, "end": 2, "text": "a"}, {"at": 1, "end": 2, "text": "b"}],
                      [(1.5, 1.8, 1), (1.4, 1.9, 1)], FPS)
    ok(o2[1]["at"] > o2[0]["at"] and o2[0]["end"] > o2[0]["at"] and o2[1]["end"] > o2[1]["at"],
       "finish: never reorders cues, every cue >= 1 frame", str(o2))
    o3 = align.finish(cl[:1], [(1.23, 1.81, 0.9)], FPS, lead=FRAME)
    ok(o3[0]["at"] == 1.208, "finish: lead=1 frame shows the caption one frame early", str(o3))
    ok(align.is_aligned([{"timing": "aligned"}, {"timing": "kept"}]) and not align.is_aligned([{"at": 1}])
       and not align.is_aligned([]), "is_aligned: only when every cue went through alignment")


def test_fallback(media_):
    real = align.available
    align.available = lambda: False
    try:
        cl = [{"at": 0.51, "end": 1.33, "text": "Who is Sam?"}, {"at": 1.4, "end": 2.6, "text": "Nobody."}]
        r = align.align(cl, media_["video"], report=True)
        ok(r["align"]["mode"] == "transcriber" and "drama-studio[align]" in r["align"]["note"]
           and "early or late" in r["align"]["note"], "no aligner: clear note with the install line",
           json.dumps(r["align"]))
        ok([c["at"] for c in r["cues"]] == [0.5, 1.417] and all(on_grid(c["end"]) for c in r["cues"]),
           "no aligner: transcriber times kept, snapped to the video's frame grid", str(r["cues"]))
        ok(len(r["align"]["per_cue"]) == 2 and r["align"]["per_cue"][0]["status"] == "kept",
           "report=true lists every cue")
        cj = TMP / "fb-cues.json"
        cj.write_text(json.dumps({"cues": cl}))
        out = TMP / "fb-final.mp4"
        b = captions.burn(str(media_["video"]), str(cj), str(out))
        used = json.loads(pathlib.Path(b["cues_used"]).read_text())["cues"]
        ok(out.is_file() and b["timing"]["mode"] == "transcriber" and [c["at"] for c in used] == [0.5, 1.417],
           "burn without the aligner still burns; cues used saved next to the output", json.dumps(b)[:300])
    finally:
        align.available = real
    real_spans = align._spans
    align._spans = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("model download failed"))
    real_av = align.available
    align.available = lambda: True
    try:
        r = align.align([{"at": 0.5, "end": 1.0, "text": "Hi there."}], media_["video"])
        ok(r["align"]["mode"] == "transcriber" and "failed" in r["align"]["note"], "a broken aligner falls back",
           json.dumps(r["align"]))
    finally:
        align._spans, align.available = real_spans, real_av
    real_align = align.align
    align.align = lambda *a, **k: (_ for _ in ()).throw(ValueError("boom"))
    try:
        cl2, t = captions.time_cues([{"at": 0.5, "end": 1.0, "text": "Hi."}], str(media_["video"]))
        ok(t["mode"] == "transcriber" and "failed" in t["note"] and cl2[0]["at"] == 0.5,
           "time_cues never fails the caption step", json.dumps(t))
    finally:
        align.align = real_align
    cl3, t = captions.time_cues([{"at": 0.51, "end": 1.0, "text": "Hi."}], str(media_["video"]), align=False)
    ok(t["mode"] == "transcriber" and "align=false" in t["note"] and cl3[0]["at"] == 0.5, "align=false: snapped only")
    cl4 = [{"at": 0.5, "end": 1.0, "text": "Hi.", "timing": "aligned"}]
    ok(captions.time_cues(cl4, str(media_["video"]))[0] == cl4, "already-aligned cues are not aligned twice")


def test_hook(media_):
    r = hook_check.check([media_["a"], media_["a2"], media_["b"]])
    pairs = {(pathlib.Path(p["a"]).stem, pathlib.Path(p["b"]).stem): p for p in r["pairs"]}
    ok(pairs[("hook-a", "hook-a2")]["verdict"] == "TOO SIMILAR", "hook_check: same opening frame = TOO SIMILAR",
       json.dumps(pairs[("hook-a", "hook-a2")]))
    ok(pairs[("hook-a", "hook-b")]["verdict"] == "ok" and pairs[("hook-a2", "hook-b")]["verdict"] == "ok",
       "hook_check: a different opening = ok", json.dumps(r["pairs"]))
    ok(r["verdict"] == "FAIL" and r["too_similar"] == 1 and "opening frame" in r["next"], "hook_check verdict + fix")
    ok(pairs[("hook-a", "hook-b")]["mean_bits"] > 60 and pairs[("hook-a", "hook-a2")]["mean_bits"] < 20,
       "hook_check distances: near-identical < 20 bits, different > 60 of 256", json.dumps(r["pairs"]))
    ok(hook_check.check([media_["a"], media_["b"]])["verdict"] == "PASS", "hook_check: distinct pair passes")
    try:
        hook_check.check([media_["a"]])
        ok(False, "hook_check refuses a single video")
    except ValueError:
        ok(True, "hook_check refuses a single video")
    kenv = {**os.environ, "PYTHONPATH": str(KIT)}
    p = subprocess.run([sys.executable, "-m", "drama_kit", "hook", str(media_["a"]), str(media_["a2"])],
                       env=kenv, capture_output=True, text=True)
    ok(p.returncode == 1 and json.loads(p.stdout)["verdict"] == "FAIL" and "TOO SIMILAR" in p.stderr,
       "kit hook: exit 1 + TOO SIMILAR line", p.stderr[-300:])
    p = subprocess.run([sys.executable, "-m", "drama_kit", "hook", str(media_["a"]), str(media_["b"]), "--secs", "0.3",
                        "1.0"], env=kenv, capture_output=True, text=True)
    ok(p.returncode == 0 and json.loads(p.stdout)["secs"] == [0.3, 1.0], "kit hook: --secs, exit 0 when distinct",
       p.stderr[-300:])


async def test_tools(media_):
    server.enable_local_mode()
    async with Client(server.mcp) as c:
        tools = {t.name for t in (await c.list_tools()).tools}
        ok({"hook_check", "captions", "caption_cues"} <= tools, "MCP list_tools has hook_check + captions")
        d = res(await c.call_tool("hook_check", {"videos": [str(media_["a"]), str(media_["a2"]), str(media_["b"])]}))
        ok(d["verdict"] == "FAIL" and d["too_similar"] == 1, "MCP hook_check flags the near-duplicate pair", str(d)[:300])
        d = res(await c.call_tool("start_here", {"stage": "captions"}))
        ok("hook_check" in d["current"]["tools"] and "exact frame" in d["current"]["do"]
           and "align" in d["current"]["do"], "start_here captions stage: alignment + hook_check in plain words",
           json.dumps(d["current"])[:400])
        words = [{"w": "Who", "s": 0.4, "e": 0.6}, {"w": "is", "s": 0.62, "e": 0.7}, {"w": "Sam?", "s": 0.72, "e": 1.1}]
        real = align.available
        align.available = lambda: False
        try:
            d = res(await c.call_tool("caption_cues", {"words": words, "script_text": "BEAT 1: K\nLEAH: Who is Sam?\n",
                                                       "video": str(media_["video"])}))
            ok(d["timing"]["mode"] == "transcriber" and "[align]" in d["timing"]["note"] and d["count"] == 1
               and d["cues"][0]["at"] == round(round(0.4 * FPS) / FPS, 3),
               "MCP caption_cues video=: falls back with the note, frame-snapped", json.dumps(d)[:300])
            d = res(await c.call_tool("caption_cues", {"words": words}))
            ok("video=" in d["timing"]["note"], "MCP caption_cues without video: says to pass video for exact timing")
            out = TMP / "tool-final.mp4"
            d = res(await c.call_tool("captions", {"video": str(media_["video"]), "out": str(out),
                                                   "cues": [{"at": 0.4, "end": 1.2, "text": "Who is Sam?"}],
                                                   "report": True}))
            ok(out.is_file() and d["timing"]["mode"] == "transcriber" and pathlib.Path(d["cues_used"]).is_file()
               and len(d["timing"]["per_cue"]) == 1, "MCP captions: burns + timing note + per-cue report",
               json.dumps(d)[:300])
            d = res(await c.call_tool("start_here", {}))
            ok("caption_timing" in d and "[align]" in d["caption_timing"]["note"],
               "start_here (no aligner): says captions can be early/late + how to fix", str(d.get("caption_timing")))
        finally:
            align.available = real
    txt = (pathlib.Path(server.__file__).parent / "content" / "editing.md").read_text()
    ok("align_audio" in txt and "hook_check" in txt and "exact frame" in txt, "editing guide covers both")
    readme = (pathlib.Path(server.__file__).parents[2] / "README.md").read_text()
    ok("| `hook_check` |" in readme and "[align]" in readme, "README tool table: hook_check + [align] extra")
    ok("drama_kit/align.py" in server.kit_files() and "drama_kit/hook_check.py" in server.kit_files(),
       "local_kit ships align.py + hook_check.py")
    src = (KIT / "drama_kit" / "align.py").read_text() + (KIT / "drama_kit" / "hook_check.py").read_text()
    ok(not any(b in src.lower() for b in ("tulas", "meta ", "nick", "ceo_")), "kit files are brand-free")


def test_onset():
    """The start refine on a synthetic envelope (seeded noise bursts as 'words', silence = a low noise floor)."""
    if not align.available():
        return skip("onset refine", "torch is not installed (the [align] extra)")
    import torch
    g = torch.Generator().manual_seed(91)
    SR = align.SR

    def track(words, total=2.0):
        w = torch.randn(int(total * SR), generator=g) * 0.001
        for s, e in words:
            w[int(s * SR):int(e * SR)] = torch.randn(int(e * SR) - int(s * SR), generator=g) * 0.3
        return w
    wav = track([(0.1, 0.5), (0.5, 0.9), (0.9, 1.3)])      # connected speech: no gap before our word (0.5)
    r = align._onset(wav, 0.55, 0.5, 2.0, 0.9)
    ok(0.5 <= r <= 0.57, "onset: connected speech never jumps to the next word", f"{r:.3f}")
    wav = track([(0.1, 0.4), (0.7, 1.0), (1.05, 1.4)])     # our word at 0.7 after a gap
    ok(abs(align._onset(wav, 0.6, 0.4, 2.0, 0.65) - 0.7) <= 0.01, "onset: word placed in silence -> its sound start")
    ok(abs(align._onset(wav, 0.85, 0.4, 2.0, 1.05) - 0.7) <= 0.01,
       "onset: word placed mid-sound -> back to where its sound starts")
    ok(abs(align._onset(wav, 1.06, 1.0, 2.0, 1.3) - 1.05) <= 0.01, "onset: never earlier than the previous word")


def test_real_speech():
    if not shutil.which("say"):
        return skip("real speech alignment", "macOS `say` not found (no offline speech to test against)")
    if not align.available():
        return skip("real speech alignment", "the optional aligner is not installed (pip install "
                    "'drama-studio[align]'); timing/fallback logic is tested above")
    cut, _, truth = speech_cut(TMP / "speech")
    drift = drifted(truth)
    before = [abs(d["at"] - t["at"]) for d, t in zip(drift, truth)]
    t0 = time.time()
    r = align.align(drift, cut, report=True)
    secs = time.time() - t0
    if r["align"]["mode"] != "forced":
        return skip("real speech alignment", "aligner could not run here: " + r["align"]["note"])
    after = [abs(o["at"] - t["at"]) for o, t in zip(r["cues"], truth)]
    print(f"     before: max {max(before) * 1000:.0f} ms, mean {sum(before) / len(before) * 1000:.0f} ms | after: max "
          f"{max(after) * 1000:.0f} ms, mean {sum(after) / len(after) * 1000:.0f} ms | {secs:.1f} s for "
          f"{len(truth)} cues")
    ok(r["align"]["aligned"] == len(truth), "real speech: every cue aligned", json.dumps(r["align"].get("kept")))
    worst = max(range(len(truth)), key=lambda i: after[i])
    ok(max(after) <= FRAME + 0.005, f"real speech: every cue starts within 1 frame of its first word "
       f"(worst {after[worst] * 1000:.0f} ms)", f"{truth[worst]['text']}: {after[worst]:.3f}")
    ok(max(before) > 2 * FRAME, "real speech: the transcriber-style input really was off (sanity)")
    ok(all(on_grid(c["at"]) for c in r["cues"]) and all(a["end"] <= b["at"] for a, b in zip(r["cues"], r["cues"][1:])),
       "real speech: aligned cues on the frame grid, no overlaps")
    ok(len(r["align"]["per_cue"]) == len(truth) and r["align"]["shift"]["min"] < 0 < r["align"]["shift"]["max"],
       "real speech: report lists every cue's shift", json.dumps(r["align"]["shift"]))
    r2 = align.align(drifted(truth, seed=8), cut)
    err2 = [abs(o["at"] - t["at"]) for o, t in zip(r2["cues"], truth)]
    ok(max(err2) <= FRAME + 0.005, "real speech: a second set of transcriber drifts also lands within 1 frame",
       f"worst {max(err2):.3f}")
    # the whole path: burn on a music version, timed on the clean cut, cues file in -> cues used out
    music_v = TMP / "speech" / "cut-music.mp4"
    ff("-i", cut, "-f", "lavfi", "-i", "anoisesrc=d=30:c=brown:r=16000:a=0.02:seed=5", "-filter_complex",
       "[0:a][1:a]amix=inputs=2:duration=first:normalize=0[o]", "-map", "0:v", "-map", "[o]", "-c:v", "copy",
       "-c:a", "aac", music_v)
    cj = TMP / "speech" / "cues.json"
    cj.write_text(json.dumps({"cues": drift}))
    kenv = {**os.environ, "PYTHONPATH": str(KIT)}
    p = subprocess.run([sys.executable, "-m", "drama_kit", "burn", str(music_v), str(cj),
                        str(TMP / "speech" / "final.mp4"), "--align-audio", str(cut)], env=kenv, capture_output=True,
                       text=True)
    ok(p.returncode == 0, "kit burn --align-audio", p.stderr[-400:])
    used = json.loads((TMP / "speech" / "final.cues.json").read_text())["cues"]
    err = [abs(u["at"] - t["at"]) for u, t in zip(used, truth)]
    ok(json.loads(p.stdout)["timing"]["mode"] == "forced" and max(err) <= FRAME + 0.005,
       "kit burn: burned cues start within 1 frame (timed on the clean cut, burned on the music version)",
       f"max {max(err):.3f}")
    p = subprocess.run([sys.executable, "-m", "drama_kit", "align", str(cut), str(cj), str(TMP / "a.json"), "--report"],
                       env=kenv, capture_output=True, text=True)
    ok(p.returncode == 0 and json.loads(p.stdout)["mode"] == "forced" and "per_cue" in json.loads(p.stdout),
       "kit align --report", p.stderr[-300:])


def main():
    m = {"video": noise_video(TMP / "v.mp4", 3, 11, look="gray"),
         "a": noise_video(TMP / "hook-a.mp4", 3, 101),
         "a2": noise_video(TMP / "hook-a2.mp4", 3, 101, bright=0.03),   # same opening, slightly brighter
         "b": noise_video(TMP / "hook-b.mp4", 3, 202)}
    test_pure()
    test_fallback(m)
    test_hook(m)
    asyncio.run(test_tools(m))
    test_onset()
    test_real_speech()
    print(f"\nPASS regressions_091_captions: {N['pass']} checks" + (f", {N['skip']} skipped" if N["skip"] else ""))
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
