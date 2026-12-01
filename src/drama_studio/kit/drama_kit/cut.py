"""Sync-safe cut: one ffmpeg graph, each clip's video and audio trimmed together from the same source
(trim/atrim on identical times, then concat v+a in pairs), so lip sync stays exactly as generated.
A per-segment render-and-join drifts picture 0.1-0.25 s off the voices after ~20 s; this doesn't.
Trims snap to the source frame grid (mixed 24/30 fps sources drift lips otherwise).

EDL (edl.json):
{"canvas": {"w": 480, "h": 854, "fps": 24}, "loudness": -14,
 "main": [{"id": "T1a", "src": "clips/T1.mp4", "in": 0.0, "out": 4.2, "zoom": 1.0, "focus": [0.5, 0.5], "mute": false}]}
src paths are relative to the EDL file (or absolute). Writes <out> and <out>.log.json (timeline for `python -m drama_kit sync`).
"""
import json, pathlib
from . import media


def _snap(t, fps):
    return round(round(float(t) * fps) / fps, 4)


def cut(edl_path, out):
    edl_path, out = pathlib.Path(edl_path), pathlib.Path(out)
    e = json.loads(edl_path.read_text())
    c = e.get("canvas") or {}
    W, H, FPS = int(c.get("w", 480)), int(c.get("h", 854)), float(c.get("fps", 24))
    if not e.get("main"):
        raise ValueError("EDL has no main clips")
    inputs, fc, pairs, log, t = [], [], [], {"main": [], "canvas": {"w": W, "h": H, "fps": FPS}}, 0.0
    for i, m in enumerate(e["main"]):
        src = pathlib.Path(m["src"])
        src = src if src.is_absolute() else (edl_path.parent / src)
        if not src.is_file():
            raise ValueError(f"clip not found: {src}")
        sfps = media.video_info(src)["fps"]
        a, b = _snap(m["in"], sfps), _snap(m["out"], sfps)
        if b <= a:
            raise ValueError(f"clip {m.get('id', i)}: out must be after in")
        inputs += ["-i", str(src)]
        z = float(m.get("zoom", 1.0))
        if z != 1.0:
            fx, fy = m.get("focus", [0.5, 0.5])
            geo = (f"scale={W}*{z}:{H}*{z},crop={W}:{H}:"
                   f"'min(max(0,iw*{fx}-{W}/2),iw-{W})':'min(max(0,ih*{fy}-{H}/2),ih-{H})'")
        else:
            geo = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
        fc.append(f"[{i}:v]trim={a}:{b},setpts=PTS-STARTPTS,fps={FPS},{geo},setsar=1,format=yuv420p[v{i}]")
        if media.has_audio(src) and not m.get("mute"):
            fc.append(f"[{i}:a]atrim={a}:{b},asetpts=PTS-STARTPTS,aresample=48000,"
                      f"aformat=sample_fmts=fltp:channel_layouts=stereo,apad,atrim=0:{b - a:.4f}[a{i}]")
        else:
            fc.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{b - a:.4f},aformat=sample_fmts=fltp[a{i}]")
        pairs.append(f"[v{i}][a{i}]")
        log["main"].append({**m, "src": str(src), "in": a, "out": b, "start": round(t, 4), "end": round(t + b - a, 4)})
        t += b - a
    fc.append(f"{''.join(pairs)}concat=n={len(pairs)}:v=1:a=1[v][ac]")
    fc.append(f"[ac]loudnorm=I={e.get('loudness', -14)}:TP=-1.0:LRA=11,aresample=48000[a]")
    out.parent.mkdir(parents=True, exist_ok=True)
    media.ffmpeg(*inputs, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-r", str(FPS),
                 *media.venc("14M"), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out))
    (out.parent / (out.name + ".log.json")).write_text(json.dumps(log, indent=1))
    return {"out": str(out), "duration_s": round(t, 3), "clips": len(pairs), "log": str(out) + ".log.json"}
