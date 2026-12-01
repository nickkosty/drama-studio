"""Frames to LOOK at: PNG stills at given times, at every cut of a timeline, or at the in/out points of an EDL.

at(video, times, outdir)        one PNG per timestamp
cuts(video, outdir)             every cut of a video made by `cut` (reads <video>.log.json; scene detection otherwise):
                                the last frame before the cut, the first frame after it, and a strip of the frames
                                around it (stray frames from another shot hide at take boundaries)
edl(edl_path, outdir)           before cutting: the frame at each clip's `in` and the last frame before its `out`,
                                taken from the source clips, so in/out points can be checked by eye

Every result lists absolute file paths: open them and look.
"""
import json, pathlib, re
from . import media


def _png(video, t, path, width):
    media.ffmpeg("-ss", f"{max(0.0, t):.4f}", "-i", str(video), "-frames:v", "1", "-vf", f"scale={width}:-2", str(path))
    if not path.is_file():  # past the end: fall back to the very last frame
        media.ffmpeg("-sseof", "-0.1", "-i", str(video), "-frames:v", "1", "-vf", f"scale={width}:-2", str(path))
    return str(path.resolve())


def _strip(video, t, path, fps, n=6, width=180):
    """n frames before + n frames after t, one row, reading order."""
    a = max(0.0, t - n / fps)
    media.ffmpeg("-ss", f"{a:.4f}", "-t", f"{2 * n / fps:.4f}", "-i", str(video), "-vf",
                 f"fps={fps},scale={width}:-2,tile={2 * n}x1:padding=2:color=black", "-frames:v", "1", "-q:v", "3",
                 str(path))
    return str(path.resolve()) if path.is_file() else None


def _tag(t):
    return re.sub(r"\.", "_", f"{t:07.3f}")


def at(video, times, outdir, width=540):
    video, outdir = pathlib.Path(video), pathlib.Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    dur = media.duration(video)
    out = []
    for t in times:
        t = min(max(0.0, float(t)), max(0.0, dur - 0.01))
        out.append({"t": round(t, 3), "png": _png(video, t, outdir / f"t{_tag(t)}.png", width)})
    return {"video": str(video.resolve()), "outdir": str(outdir.resolve()), "frames": out}


def cut_points(video):
    """Cut times of a video: from the `cut` timeline log when present, else scene detection."""
    log = pathlib.Path(str(video) + ".log.json")
    if log.is_file():
        m = json.loads(log.read_text()).get("main", [])
        return [{"t": round(x["start"], 4), "from": a.get("id"), "to": x.get("id")} for a, x in zip(m, m[1:])], "log"
    from .review_pack import cut_times
    return [{"t": round(t, 4), "from": None, "to": None} for t in cut_times(video)], "scene detection"


def cuts(video, outdir, width=540):
    video, outdir = pathlib.Path(video), pathlib.Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    fps = media.video_info(video)["fps"] or 24.0
    pts, source = cut_points(video)
    out = []
    for i, c in enumerate(pts, 1):
        t = c["t"]
        out.append({**c, "n": i,
                    "last_before": _png(video, t - 1.0 / fps, outdir / f"cut{i:02d}-a-last.png", width),
                    "first_after": _png(video, t + 0.02, outdir / f"cut{i:02d}-b-first.png", width),
                    "strip": _strip(video, t, outdir / f"cut{i:02d}-strip.jpg", fps)})
    return {"video": str(video.resolve()), "outdir": str(outdir.resolve()), "cut_source": source, "fps": fps,
            "cuts": out, "look_for": "a stray frame from another shot in the strip, a flash/black frame, a jump "
                                     "inside a shot, a word clipped mid-syllable (check the audio around it)"}


def edl(edl_path, outdir, width=540):
    edl_path, outdir = pathlib.Path(edl_path), pathlib.Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    e = json.loads(edl_path.read_text())
    out = []
    for i, m in enumerate(e.get("main") or [], 1):
        src = pathlib.Path(m["src"])
        src = src if src.is_absolute() else edl_path.parent / src
        if not src.is_file():
            raise ValueError(f"clip not found: {src}")
        fps = media.video_info(src)["fps"] or 24.0
        cid = re.sub(r"[^\w-]", "_", str(m.get("id", i)))
        a, b = float(m["in"]), float(m["out"])
        out.append({"n": i, "id": m.get("id"), "src": str(src.resolve()), "in": a, "out": b,
                    "in_frame": _png(src, a, outdir / f"{i:02d}-{cid}-in.png", width),
                    "out_frame": _png(src, b - 1.0 / fps, outdir / f"{i:02d}-{cid}-out.png", width)})
    return {"edl": str(edl_path.resolve()), "outdir": str(outdir.resolve()), "clips": out}
