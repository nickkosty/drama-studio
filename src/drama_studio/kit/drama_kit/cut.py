"""Sync-safe cut: one ffmpeg graph, each clip's video and audio trimmed together from the same source
(trim/atrim on identical times, then concat v+a in pairs), so lip sync stays exactly as generated.
A per-segment render-and-join drifts picture 0.1-0.25 s off the voices after ~20 s; this doesn't.
Trims snap to the source frame grid (mixed 24/30 fps sources drift lips otherwise).

EDL (edl.json):
{"canvas": {"w": 480, "h": 854, "fps": 24}, "loudness": -14,
 "main": [{"id": "T1a", "src": "clips/T1.mp4", "in": 0.0, "out": 4.2, "zoom": 1.0, "focus": [0.5, 0.5], "mute": false}]}
src paths are relative to the EDL file (or absolute). Writes <out> and <out>.log.json (timeline for `python -m drama_kit sync`).

Per clip, "cover": [{"src": "../inserts/phone.mp4", "at": 1.2, "dur": 3.0, "in": 0.0}] lays an insert's PICTURE over
the clip from `at` seconds into the clip (relative to its `in`) while the clip's own audio keeps playing: e.g. the
phone order insert while she says "I'm ordering it right now". sync_check skips covered stretches.

After the cut (both on by default, each only touches the file when it finds something):
  deflash   stray 1-3 frame flashes at cuts are replaced by the neighbour frame (same length, audio untouched)
  roomtone  digital-silence gaps (muted inserts, silent clips) get the takes' own room tone instead of dead air
"""
import json, pathlib
from . import media


def _snap(t, fps):
    return round(round(float(t) * fps) / fps, 4)


def cut(edl_path, out, deflash=True, roomtone=True):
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
        vin = len(inputs) // 2 - 1
        covers, cov_log = m.get("cover") or [], []
        if isinstance(covers, dict):
            covers = [covers]
        fc.append(f"[{vin}:v]trim={a}:{b},setpts=PTS-STARTPTS,fps={FPS},{geo},setsar=1,format=yuv420p"
                  + (f"[b{i}_0]" if covers else f"[v{i}]"))
        for j, cv in enumerate(covers):
            cs = pathlib.Path(cv["src"])
            cs = cs if cs.is_absolute() else (edl_path.parent / cs)
            if not cs.is_file():
                raise ValueError(f"clip {m.get('id', i)}: cover not found: {cs}")
            at, cin = max(0.0, float(cv.get("at", 0.0))), float(cv.get("in", 0.0))
            cd = min(float(cv.get("dur", media.duration(cs) - cin)), b - a - at)
            if cd <= 0:
                raise ValueError(f"clip {m.get('id', i)}: cover at {at} s is past the clip's end")
            inputs += ["-i", str(cs)]
            ci = len(inputs) // 2 - 1
            fc.append(f"[{ci}:v]trim={cin}:{cin + cd:.4f},setpts=PTS-STARTPTS+{at:.4f}/TB,fps={FPS},"
                      f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,format=yuv420p[c{i}_{j}]")
            nxt = f"[b{i}_{j + 1}]" if j + 1 < len(covers) else f"[v{i}]"
            fc.append(f"[b{i}_{j}][c{i}_{j}]overlay=eof_action=pass:enable='between(t,{at:.4f},{at + cd:.4f})'"
                      f",format=yuv420p{nxt}")
            cov_log.append({"src": str(cs), "at": round(at, 4), "dur": round(cd, 4)})
        if media.has_audio(src) and not m.get("mute"):
            fc.append(f"[{vin}:a]atrim={a}:{b},asetpts=PTS-STARTPTS,aresample=48000,"
                      f"aformat=sample_fmts=fltp:channel_layouts=stereo,apad,atrim=0:{b - a:.4f}[a{i}]")
        else:
            fc.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{b - a:.4f},aformat=sample_fmts=fltp[a{i}]")
        pairs.append(f"[v{i}][a{i}]")
        entry = {**m, "src": str(src), "in": a, "out": b, "start": round(t, 4), "end": round(t + b - a, 4)}
        if cov_log:
            entry["cover"] = cov_log
        log["main"].append(entry)
        t += b - a
    fc.append(f"{''.join(pairs)}concat=n={len(pairs)}:v=1:a=1[v][ac]")
    fc.append(f"[ac]loudnorm=I={e.get('loudness', -14)}:TP=-1.0:LRA=11,aresample=48000[a]")
    out.parent.mkdir(parents=True, exist_ok=True)
    media.ffmpeg(*inputs, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-r", str(FPS),
                 *media.venc("14M"), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out))
    (out.parent / (out.name + ".log.json")).write_text(json.dumps(log, indent=1))
    res = {"out": str(out), "duration_s": round(t, 3), "clips": len(pairs), "log": str(out) + ".log.json"}
    if deflash:
        from . import deflash as dfl
        r = dfl.fix(out, out)
        res["deflash"] = r["fixed"] or "no stray frames"
    if roomtone:
        from . import roomtone as rt
        r = rt.fill(out, out)
        res["roomtone"] = ({"filled": r["gaps"], "tone": r.get("tone")} if r["filled"] else "no dead-silence gaps")
    return res
