"""Final check: one command before posting. Prints a PASS / WARN / FAIL line per check.

  format     size (1080x1920 for posting), 9:16, fps (24+; 30 is safest on phones), audio present
  duration   length (WARN over 3 min)
  loudness   integrated -14 LUFS (+-1 PASS, +-2 WARN, else FAIL), true peak <= -1 dBTP
  black      black frames (blackdetect)
  frozen     frozen picture >= 1.5 s (freezedetect; fine for a held still, WARN so you look)
  flash      1-3 frame stray flashes left at cuts (deflash detector) -> FAIL, run deflash
  dropouts   digital-silence gaps in the audio -> WARN, run roomtone
  captions   with cues: every cue >= 0.4 s and inside the video, the caption lane inside the safe zone
             (y 0.15-0.80 of the height; app buttons cover the bottom and right)
  sync       with edit=<clean.mp4 made by cut>: the sync_check summary

check(video, cues=None, caption_y=None, edit=None) -> {"verdict", "lines", "checks"}
Still look at it yourself: the review guide (frames, transcript vs script) catches what numbers can't.
"""
import json, pathlib, re
from . import media, deflash, roomtone

LUFS = -14.0


def _status(rows, name, status, detail):
    rows.append({"check": name, "status": status, "detail": detail})


def _loudness(video):
    r = media.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(video), "-vn", "-af", "ebur128=peak=true",
                   "-f", "null", "-"], text=True)
    err = r.stderr or ""
    I = re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", err)
    tp = re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", err)
    f = lambda v: float("-inf") if v == "-inf" else float(v)  # noqa: E731
    return (f(I[-1]) if I else None), (f(tp[-1]) if tp else None)


def _detect(video, vf, start_key, end_key):
    r = media.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(video), "-an", "-vf", vf, "-f", "null", "-"],
                  text=True)
    out, cur = [], None
    for line in (r.stderr or "").splitlines():
        m = re.search(start_key + r"[:=]\s*(-?[\d.]+)", line)
        if m:
            cur = float(m.group(1))
        m = re.search(end_key + r"[:=]\s*(-?[\d.]+)", line)
        if m and cur is not None:
            out.append((round(cur, 2), round(float(m.group(1)), 2)))
            cur = None
    if cur is not None:
        out.append((round(cur, 2), None))
    return out


def _black(video):
    r = media.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(video), "-an", "-vf",
                   "blackdetect=d=0.04:pic_th=0.97:pix_th=0.08", "-f", "null", "-"], text=True)
    return [(round(float(a), 2), round(float(b), 2)) for a, b in
            re.findall(r"black_start:(-?[\d.]+) black_end:(-?[\d.]+)", r.stderr or "")]


def check(video, cues=None, caption_y=None, edit=None, target_w=1080, target_h=1920):
    video = pathlib.Path(video)
    rows = []
    info = media.probe(video)
    vs = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    has_a = any(s.get("codec_type") == "audio" for s in info.get("streams", []))
    dur = float(info.get("format", {}).get("duration", 0) or 0)
    if not vs:
        raise ValueError(f"{video.name} has no video stream")
    vi = media.video_info(video)
    w, h, fps = vi["w"], vi["h"], vi["fps"]
    # format
    if (w, h) == (target_w, target_h):
        _status(rows, "format", "PASS", f"{w}x{h}")
    elif abs(w / h - 9 / 16) < 0.01:
        _status(rows, "format", "WARN", f"{w}x{h}: 9:16 but not {target_w}x{target_h} (burn captions with the "
                                          "captions tool: it scales to 1080x1920)")
    else:
        _status(rows, "format", "FAIL", f"{w}x{h} is not 9:16")
    if fps < 23.5:
        _status(rows, "fps", "FAIL", f"{fps:.2f} fps (under 24 looks choppy)")
    elif fps < 29.5:
        _status(rows, "fps", "PASS", f"{fps:.2f} fps (30 is smoothest on phones; fine as rendered)")
    else:
        _status(rows, "fps", "PASS", f"{fps:.2f} fps")
    _status(rows, "audio", "PASS" if has_a else "FAIL", "audio track present" if has_a else "no audio track")
    # duration
    _status(rows, "duration", "WARN" if dur > 180 or dur < 5 else "PASS", f"{dur:.2f} s")
    # loudness
    if has_a:
        I, tp = _loudness(video)
        if I is None or I == float("-inf"):
            _status(rows, "loudness", "FAIL", "silent audio")
        else:
            d = abs(I - LUFS)
            _status(rows, "loudness", "PASS" if d <= 1 else "WARN" if d <= 2 else "FAIL",
                    f"{I:.1f} LUFS (target {LUFS:g})")
        if tp is not None:
            _status(rows, "true_peak", "PASS" if tp <= -1.0 else "WARN" if tp <= 0 else "FAIL", f"{tp:.1f} dBTP (max -1)")
    # black / frozen
    bl = _black(video)
    _status(rows, "black", "WARN" if bl else "PASS",
            f"black at {bl[:6]}" if bl else "no black frames")
    fr = [(a, b if b is not None else round(dur, 2))
          for a, b in _detect(video, "freezedetect=n=0.0008:d=1.5", "freeze_start", "freeze_end")]
    _status(rows, "frozen", "WARN" if fr else "PASS",
            f"frozen picture at {fr[:6]} (fine for a planned still; look at it)" if fr else "no frozen stretches")
    # flash frames
    fl = deflash.fix(video, video, report_only=True)
    if fl["fixed"]:
        _status(rows, "flash", "FAIL", "stray frames at " + ", ".join(f"{r['t']}s ({r['frames']}f)" for r in fl["fixed"])
                + ": run deflash")
    else:
        _status(rows, "flash", "PASS", f"no stray frames at {fl['cuts_checked']} cut(s)")
    # dropouts
    if has_a:
        gs = [g for g in roomtone.gaps(video, min_gap=0.1) if g[0] > 0.05 and g[1] < dur - 0.05]
        _status(rows, "dropouts", "WARN" if gs else "PASS",
                f"digital silence at {gs[:6]}: run roomtone" if gs else "no audio dropouts")
    # captions
    if cues is not None:
        cl = cues
        if isinstance(cues, (str, pathlib.Path)):
            d = json.loads(pathlib.Path(cues).read_text())
            cl = d.get("cues", d) if isinstance(d, dict) else d
        cl = list(cl or [])
        st = lambda c: float(c.get("at", c.get("start", 0)))  # noqa: E731
        en = lambda c: float(c.get("end", 0))  # noqa: E731
        short = [c.get("text", "") for c in cl if en(c) - st(c) < 0.4]
        outside = [c.get("text", "") for c in cl if en(c) > dur + 0.05 or st(c) < 0]
        if not cl:
            _status(rows, "captions", "FAIL", "no caption cues")
        elif short or outside:
            _status(rows, "captions", "WARN", f"under 0.4 s: {short[:4]}; past the end: {outside[:4]}")
        else:
            _status(rows, "captions", "PASS", f"{len(cl)} cues, last ends {max(en(c) for c in cl):.2f}s")
    if caption_y is not None:
        y = float(caption_y)
        _status(rows, "caption_zone", "PASS" if 0.15 <= y <= 0.80 else "WARN",
                f"caption lane at y={y:.2f}" + ("" if 0.15 <= y <= 0.80 else " (outside 0.15-0.80: app UI covers it)"))
    if cues is None and caption_y is None:
        _status(rows, "captions", "INFO", "not checked (pass cues=cues.json and caption_y)")
    # sync
    if edit:
        from . import sync_check
        try:
            s = sync_check.check(edit)
            _status(rows, "sync", "PASS" if s["in_sync"] else "FAIL",
                    "every clip 0.00" if s["in_sync"] else f"off: {s['off']}")
        except ValueError as e:
            _status(rows, "sync", "WARN", str(e))
    worst = "FAIL" if any(r["status"] == "FAIL" for r in rows) else "WARN" if any(r["status"] == "WARN" for r in rows) \
        else "PASS"
    lines = [f"{r['status']:<4} {r['check']}: {r['detail']}" for r in rows]
    return {"video": str(video.resolve()), "verdict": worst, "lines": lines, "checks": rows,
            "note": "numbers only: still review it by eye (drama://guide/review) before posting"}
