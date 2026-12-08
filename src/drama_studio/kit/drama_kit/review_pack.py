"""Frame-by-frame review pack for AI video: dense frame sheets per window + the words spoken in each window,
so reviewer subagents can catch AI defects (morphing hands, props popping, extra people, wrong mouth moving).

Writes into <outdir>: w01.jpg ... (default 5 s windows at 4 fps = 20 frames, 5x4 grid, reading order),
shots.jpg (one frame per shot, for continuity), manifest.json, REVIEWER.md (checklist + output format).
ffmpeg only; timestamps are in manifest.json (frame k of a window is at start + (k + 0.5) / fps).
"""
import json, pathlib, shutil
from . import media

COLS, ROWS = 5, 4

CHECKLIST = """# Reviewer brief: frame-by-frame AI defect check

You are checking AI-generated ad footage frame by frame. Each sheet = one window of the ad, frames in reading order
(left to right, top to bottom); frame k is at window start + (k + 0.5) / fps seconds. manifest.json lists each window's
time range, the cut times inside it and the words spoken.

Flag EVERY defect you can see. Check each frame against the one before it:
1. Hands/fingers: extra or missing fingers, fused hands, hands melting into objects, a third hand.
2. Faces: identity changes between frames or shots of the same person, warping, a face that morphs mid-shot,
   smiling on a sad line. Do NOT flag eyelines near the lens: off-center eyelines are normal.
3. Mouths vs audio: is the person whose mouth moves the one speaking the line at that timestamp?
4. Props and physics: objects appearing, vanishing, duplicating, changing shape/color; a finished action undone.
5. People count: extra people, lookalike duplicates, people fading in or out of furniture (check the hook's first 3 s).
6. Wardrobe + set continuity: clothes/hair/jewelry changing within a scene; the room or light changing; daylight
   in the windows of a night scene.
7. Text/screens: garbled on-screen text, AI phone screens with nonsense (replace with a real screen insert).
8. Edit problems: a stray frame from another shot at a cut, a jump inside a shot, black/frozen frames, a cut that clips a word.
9. Product: must match the FACTS.md description; flag chunky, missing, or morphing product details.
10. Crying: at most one person tears up per ad, at the payoff; flag bloodshot or red eyes.
11. Voices (use manifest words + listen): two different characters with the same voice, a voice that changes
    between takes of one character, a brand/product name said wrong, a word clipped at a cut, a short stray syllable
    or blip right at a cut, hiss or static that appears on one clip only.
Not defects (never flag): a character glancing at or talking to the lens; a short caption on a short line.

Output ONLY this format, one line per defect, worst first:
DEFECT | <start>-<end>s | <BLOCKER / MAJOR / MINOR> | <what exactly is wrong> | <fix: trim / cut-around / insert / re-render>
If a window is clean: CLEAN | <window range>
BLOCKER = a viewer would notice on first watch (hand horror, wrong person talking, object teleporting).
"""


def cut_times(v):
    r = media.run(["ffmpeg", "-nostdin", "-i", str(v), "-vf", "select='gt(scene,0.08)',showinfo", "-an", "-f", "null", "-"],
                  text=True)
    out = []
    for line in r.stderr.splitlines():
        if "pts_time:" in line:
            try:
                out.append(float(line.split("pts_time:")[1].split()[0]))
            except ValueError:
                pass
    return [c for c in out if c > 0.2]


SHOTS_PER_PAGE = 64   # shots.jpg pages: 8 x 8 tiles (~2.6k px tall)


def build(video, outdir, fps=4.0, window=5.0, script_text=None, words_json=None, facts_text=None, max_windows=None):
    """max_windows: long videos are sampled: the window grows to dur / max_windows and fps drops so each sheet still
    holds one 5x4 grid (frames spread across the window)."""
    video, outdir = pathlib.Path(video), pathlib.Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    dur = media.duration(video)
    sampled = False
    if max_windows and dur / window > max_windows:
        window = round(dur / max_windows, 2)
        fps = (COLS * ROWS) / window
        sampled = True
    for old in list(outdir.glob("w*.jpg")) + list(outdir.glob("shots-*.jpg")):
        old.unlink()
    cuts = cut_times(video)
    said = []
    if words_json and pathlib.Path(words_json).exists():
        ws = json.loads(pathlib.Path(words_json).read_text()).get("words", [])
        cur = []
        for w in ws:
            if cur and (w["s"] - cur[-1]["e"] > 0.45 or cur[-1]["w"][-1:] in ".?!"):
                said.append((cur[0]["s"], cur[-1]["e"], " ".join(x["w"] for x in cur)))
                cur = []
            cur.append(w)
        if cur:
            said.append((cur[0]["s"], cur[-1]["e"], " ".join(x["w"] for x in cur)))
    windows, n, t0 = [], 0, 0.0
    per = COLS * ROWS
    tail = max(0.5, 2.0 / fps)
    while t0 < dur - 0.05:
        t1 = min(dur, t0 + window)
        if dur - t1 < tail:          # a sliver at the end (e.g. 0.15 s) joins this window: it may hold no frame
            t1 = dur
        n += 1
        p = outdir / f"w{n:02d}.jpg"
        media.ffmpeg("-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-i", str(video), "-vf",
                     f"fps={fps:.4f},scale=300:-2,tile={COLS}x{ROWS}:padding=2:color=black", "-frames:v", "1",
                     "-q:v", "4", str(p))
        if not p.is_file():          # no frame decoded in this window: skip it, keep going
            n -= 1
            t0 = t1
            continue
        windows.append({"id": f"w{n:02d}", "start": round(t0, 2), "end": round(t1, 2), "sheet": str(p),
                        "frame_times": [round(t0 + (k + 0.5) / fps, 2) for k in range(per) if t0 + k / fps < t1],
                        "cuts": [round(c, 2) for c in cuts if t0 <= c < t1],
                        "said": [f"{a:.1f}-{b:.1f}s: {x}" for a, b, x in said if b > t0 and a < t1]})
        t0 = t1
    bounds = [0.0] + cuts + [dur]
    shots = [(a, b) for a, b in zip(bounds, bounds[1:]) if b - a > 0.25]
    tmp = outdir / "_shots"
    tmp.mkdir(exist_ok=True)
    for i, (a, b) in enumerate(shots):
        media.ffmpeg("-ss", f"{(a + b) / 2:.3f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=180:320", str(tmp / f"s{i:04d}.png"))
    shot_pages = []
    for pi, start in enumerate(range(0, len(shots), SHOTS_PER_PAGE)):
        k = min(SHOTS_PER_PAGE, len(shots) - start)
        rows = (k + 7) // 8
        dest = outdir / ("shots.jpg" if pi == 0 else f"shots-{pi + 1:02d}.jpg")
        media.ffmpeg("-framerate", "1", "-start_number", str(start), "-i", str(tmp / "s%04d.png"), "-vf",
                     f"tile=8x{rows}:padding=2:color=black", "-frames:v", "1", "-q:v", "4", str(dest))
        shot_pages.append(str(dest.resolve()))
    shutil.rmtree(tmp, ignore_errors=True)
    brief = CHECKLIST
    if facts_text:
        brief += "\n## Product facts (what the product must look like)\n\n" + facts_text[:4000]
    if script_text:
        brief += "\n## The script (who says what, who is in each scene)\n\n" + script_text[:12000]
    (outdir / "REVIEWER.md").write_text(brief, encoding="utf-8")
    man = {"video": str(video), "duration": round(dur, 2), "fps": fps, "windows": windows,
           "shots": [[round(a, 2), round(b, 2)] for a, b in shots], "shots_sheet": str(outdir / "shots.jpg"),
           "brief": str(outdir / "REVIEWER.md"),
           "how": "split windows across reviewer subagents (<=8 sheets each, in parallel) + one continuity reviewer "
                  "on shots.jpg; merge into REVIEW.md; fix every BLOCKER/MAJOR"}
    (outdir / "manifest.json").write_text(json.dumps(man, indent=1))
    return {"windows": len(windows), "shots": len(shots), "out": str(outdir.resolve()), "sampled": sampled,
            "window_s": round(window, 2), "shots_sheets": shot_pages,
            "manifest": str((outdir / "manifest.json").resolve()), "brief": str((outdir / "REVIEWER.md").resolve()),
            "sheets": [str(pathlib.Path(w["sheet"]).resolve()) for w in windows],
            "shots_sheet": str((outdir / "shots.jpg").resolve()) if shots else None}
