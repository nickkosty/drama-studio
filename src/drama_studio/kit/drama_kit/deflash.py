"""Deflash: remove 1-3 stray frames at hard cuts.

Generated takes often leave a frame or two of a third shot, a blend or a flash right at a cut (inside a multi-shot
take, or where a trim lands). For every hard cut (a frame-to-frame difference spike), each frame within 3 of the cut
is compared with the shot before (cut-4) and the shot after (cut+4); a frame that matches neither is a stray. Runs of
1-3 stray frames are replaced by duplicating the neighbour frame (ffmpeg freezeframes). Longer runs are real motion
or dissolves and are left alone. Frame count, length and audio are untouched (audio is stream-copied), so sync holds.

detect(video)          -> {"runs": [[first, last], ...], "frames": [...], "fps", "cuts"}
fix(video, out)        -> writes out (a plain copy when nothing is found) + the report
"""
import operator, pathlib, shutil, tempfile
from . import media

FW, FH = 64, 114
CUT_DIFF = 14.0       # mean abs gray difference (0-255) that counts as a hard cut
STRAY_MIN = 12.0      # a stray differs at least this much from both shots ...
STRAY_FRAC = 0.45     # ... and at least this fraction of the difference between the two shots


def _frames(video):
    r = media.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-map", "0:v:0", "-vf",
                   f"scale={FW}:{FH},format=gray", "-f", "rawvideo", "-"])
    n = FW * FH
    data = r.stdout
    if r.returncode or len(data) < n:
        raise media.MediaError(f"could not decode frames of {video}")
    return [data[i:i + n] for i in range(0, len(data) - n + 1, n)]


def _diff(a, b):
    return sum(map(abs, map(operator.sub, a, b))) / len(a)


def detect(video, frames=None):
    f = frames if frames is not None else _frames(video)
    n = len(f)
    cache = {}

    def D(a, b):
        k = (a, b) if a < b else (b, a)
        if k not in cache:
            cache[k] = _diff(f[a], f[b])
        return cache[k]
    cuts = [i for i in range(1, n) if D(i, i - 1) > CUT_DIFF]
    bad = set()
    for c in cuts:
        A, B = c - 4, c + 4
        if A < 0 or B >= n:
            continue
        base = D(A, B)
        for k in range(c - 3, c + 4):
            m = min(D(k, A), D(k, B))
            if m > STRAY_FRAC * base and m > STRAY_MIN:
                bad.add(k)
    runs, cur = [], []
    for k in sorted(bad):
        if cur and k != cur[-1] + 1:
            runs.append(cur)
            cur = []
        cur.append(k)
    if cur:
        runs.append(cur)
    runs = [[r[0], r[-1]] for r in runs if len(r) <= 3 and r[0] > 0 and r[-1] < n - 1]
    fps = media.video_info(video)["fps"]
    return {"runs": runs, "frames": [k for a, b in runs for k in range(a, b + 1)], "fps": round(fps, 3),
            "cuts": [round(c / fps, 3) for c in cuts], "n_frames": n,
            "_D": D}


def fix(video, out, report_only=False):
    video, out = pathlib.Path(video), pathlib.Path(out)
    d = detect(video)
    d.pop("_D")
    fps = d["fps"]
    fixed = []
    for a, b in d["runs"]:
        # duplicate the first good frame after the run (the incoming shot starts a frame or two early)
        rep = b + 1 if b + 1 < d["n_frames"] else a - 1
        fixed.append({"first": a, "last": b, "t": round(a / fps, 3), "frames": b - a + 1, "replaced_with": rep})
    res = {"fixed": fixed, "flash_frames": d["frames"], "cuts_checked": len(d["cuts"]), "fps": fps,
           "frames": d["n_frames"], "cut_times": d["cuts"]}
    if report_only:
        return res
    out.parent.mkdir(parents=True, exist_ok=True)
    if not fixed:
        if video.resolve() != out.resolve():
            shutil.copyfile(video, out)
        res["out"] = str(out)
        return res
    fc, prev = [], "0:v"
    for i, r in enumerate(fixed):   # freezeframes takes [source][replacement]; chain one split per run
        fc.append(f"[{prev}]split=2[s{i}][r{i}];[s{i}][r{i}]freezeframes=first={r['first']}:last={r['last']}:"
                  f"replace={r['replaced_with']}[o{i}]")
        prev = f"o{i}"
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="ds-deflash-")) / ("x" + (out.suffix or ".mp4"))
    try:
        media.ffmpeg("-i", str(video), "-filter_complex", ";".join(fc), "-map", f"[{prev}]", "-map", "0:a?",
                     "-fps_mode", "passthrough", *media.venc("14M"), "-pix_fmt", "yuv420p", "-c:a", "copy",
                     "-movflags", "+faststart", str(tmp))
        shutil.move(str(tmp), str(out))
    finally:
        shutil.rmtree(tmp.parent, ignore_errors=True)
    res["out"] = str(out)
    return res
