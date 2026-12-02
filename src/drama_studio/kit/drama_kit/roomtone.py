"""Room tone: fill digital-silence gaps in dialogue audio so cuts never drop to dead silence.

Muted inserts, silent clips and some hard cuts leave stretches of pure digital silence; on a phone that reads as the
sound cutting out. This fills them with the room's own tone:

1. find the steadiest quiet window in the takes (no words, no transients: quiet AND steady wins; words.json spans are
   excluded when given; digital silence never counts as a room),
2. build tone from it without repeating any event in it: the window is looped forward-backward (no seam clicks) and
   its phase is randomised per FFT frame (same spectrum and level, nothing recognisable to repeat - copying a stretch
   of a take as filler replays whatever is in it, a creak or a knock, and repeated fillers read as sound effects),
3. mix the tone in ONLY where the audio is digitally silent, with 30 ms ramps. The video stream is copied, length
   identical.

find_quiet(src)          -> {"start", "dur", "rms_db"} or None
make(src, out_wav, secs) -> a room-tone wav
fill(src, out)           -> src with every digital-silence gap filled (+ report)
gaps(src)                -> digital-silence spans [(s, e)]
"""
import array, json, math, pathlib, shutil, tempfile
from . import media

SR = 16000
FRAME = 0.02
SILENT_DB = -70.0       # a 20 ms frame quieter than this is digital silence
FALLBACK_DB = -60.0     # no quiet window anywhere: soft pink noise at this level
MAX_TONE_DB = -42.0     # a "quiet" window louder than this is not a room (music, a hum): tone capped here


def _pcm(src, sr=SR, start=None, dur=None):
    cmd = ["ffmpeg", "-nostdin", "-v", "error"]
    if start is not None:
        cmd += ["-ss", f"{start:.4f}"]
    if dur is not None:
        cmd += ["-t", f"{dur:.4f}"]
    cmd += ["-i", str(src), "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"]
    r = media.run(cmd)
    a = array.array("h")
    a.frombytes(r.stdout[: len(r.stdout) // 2 * 2])
    return a


def _rms_db(seg):
    if not len(seg):
        return -120.0
    s = math.fsum(v * v for v in seg) / len(seg)
    return 10 * math.log10(s / (32768.0 ** 2) + 1e-14)


def frame_db(x, sr=SR, frame=FRAME):
    n = int(sr * frame)
    return [_rms_db(x[i:i + n]) for i in range(0, len(x) - n + 1, n)]


def _words(words):
    if not words:
        return []
    if isinstance(words, (str, pathlib.Path)):
        d = json.loads(pathlib.Path(words).read_text())
        words = d.get("words", d.get("spans", [])) if isinstance(d, dict) else d
    return [(float(w.get("s", w.get("start", 0))), float(w.get("e", w.get("end", 0)))) for w in words]


def gaps(src, min_gap=0.06, thresh_db=SILENT_DB, x=None):
    x = x if x is not None else _pcm(src)
    db = frame_db(x)
    out, cur = [], None
    for i, v in enumerate(db + [0.0]):
        if v < thresh_db:
            cur = i if cur is None else cur
        elif cur is not None:
            if (i - cur) * FRAME >= min_gap:
                out.append((round(cur * FRAME, 3), round(i * FRAME, 3)))
            cur = None
    return out


def find_quiet(src, words=None, win=None, x=None):
    """Steadiest quiet window (score = level dB + 6 x the window's frame-level range in dB). Tries 0.35 s first, then
    0.2 s when the pauses between lines are short (keeps the quieter result)."""
    x = x if x is not None else _pcm(src)
    db = frame_db(x)
    if win:
        return _quiet(db, words, win)
    best = None
    for w in (0.35, 0.2):
        q = _quiet(db, words, w)
        if q and (best is None or q["rms_db"] < best["rms_db"] - 3):
            best = q
        if best and best["rms_db"] <= MAX_TONE_DB:
            break
    return best


def _quiet(db, words, win):
    busy = [False] * len(db)
    for s, e in _words(words):
        for i in range(max(0, int((s - 0.2) / FRAME)), min(len(db), int((e + 0.35) / FRAME) + 1)):
            busy[i] = True
    k = max(3, int(round(win / FRAME)))
    best = None
    for i in range(0, len(db) - k + 1):
        w = db[i:i + k]
        if any(busy[i:i + k]) or min(w) < SILENT_DB:
            continue
        lvl = 10 * math.log10(sum(10 ** (v / 10) for v in w) / k)
        sc = lvl + 6 * (max(w) - min(w))
        if best is None or sc < best[0]:
            best = (sc, i, lvl)
    if not best:
        return None
    return {"start": round(best[1] * FRAME, 3), "dur": round(k * FRAME, 3), "rms_db": round(best[2], 1)}


def make(src, out, secs=10.0, words=None, quiet=None):
    """Room tone wav (48 kHz stereo) sampled from src. Falls back to soft pink noise when src has no usable quiet."""
    out = pathlib.Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    q = quiet or find_quiet(src, words)
    secs = max(0.5, float(secs))
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="ds-tone-"))
    try:
        raw = tmp / "raw.wav"
        if q:
            fc = (f"[0:a]aresample=48000,pan=mono|c0=c0,asplit[x][y];[y]areverse[r];[x][r]concat=n=2:v=0:a=1,"
                  f"aloop=loop=-1:size={int(q['dur'] * 2 * 48000)},atrim=0:{secs:.3f},"
                  "afftfilt=real='hypot(re,im)*cos((random(0)*2-1)*PI)':imag='hypot(re,im)*sin((random(1)*2-1)*PI)'"
                  ":win_size=1024:overlap=0.75[t]")
            media.ffmpeg("-ss", f"{q['start']:.3f}", "-t", f"{q['dur']:.3f}", "-i", str(src), "-filter_complex", fc,
                         "-map", "[t]", "-ar", "48000", str(raw))
            target = min(q["rms_db"], MAX_TONE_DB)
        else:
            media.ffmpeg("-f", "lavfi", "-i", f"anoisesrc=color=pink:amplitude=0.5:sample_rate=48000:d={secs:.3f}",
                         str(raw))
            target = FALLBACK_DB
        have = _rms_db(_pcm(raw))
        gain = max(-60.0, min(40.0, target - have))
        media.ffmpeg("-i", str(raw), "-af", f"volume={gain:.2f}dB", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le",
                     str(out))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"out": str(out), "source": q or "pink noise fallback (no quiet room in the takes)",
            "level_db": round(target, 1), "secs": secs}


def fill(src, out, words=None, tone_from=None, min_gap=0.06, ramp=0.03):
    """Mix room tone into every digital-silence gap of src's audio. tone_from: another file to sample the room from
    (default src itself). Video copied; same length. Returns the report (gaps filled, tone source)."""
    src, out = pathlib.Path(src), pathlib.Path(out)
    if not media.has_audio(src):
        raise ValueError(f"{src.name} has no audio track")
    x = _pcm(src)
    gs = gaps(src, min_gap, x=x)
    res = {"gaps": [{"s": a, "e": b} for a, b in gs], "filled": len(gs)}
    if not gs:
        if src.resolve() != out.resolve():
            shutil.copyfile(src, out)
        res["out"] = str(out)
        return res
    gs = gs[:300]
    dur = media.duration(src)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="ds-fill-"))
    try:
        tsrc = pathlib.Path(tone_from) if tone_from else src
        q = find_quiet(tsrc, words if not tone_from else None, x=x if not tone_from else None)
        tone = make(tsrc, tmp / "tone.wav", dur + 0.5, quiet=q)
        res["tone"] = {"source": tone["source"], "level_db": tone["level_db"]}
        gate = "+".join(f"clip(min((t-{a:.3f})/{ramp},({b:.3f}-t)/{ramp})+0.5,0,1)" for a, b in gs)
        is_video = any(s.get("codec_type") == "video" for s in media.probe(src).get("streams", []))
        tmp_out = tmp / ("o" + (out.suffix or ".mp4"))
        fc = (f"[1:a]asetnsamples=n=240,volume='{gate}':eval=frame[g];"
              f"[0:a]aresample=48000,aformat=channel_layouts=stereo[m];"
              f"[m][g]amix=inputs=2:normalize=0:duration=first[a]")
        cmd = ["-i", str(src), "-i", str(tmp / "tone.wav"), "-filter_complex", fc, "-map", "[a]"]
        if is_video:
            cmd = ["-i", str(src), "-i", str(tmp / "tone.wav"), "-filter_complex", fc, "-map", "0:v", "-map", "[a]",
                   "-c:v", "copy"]
        if out.suffix.lower() in (".wav",):
            cmd += ["-c:a", "pcm_s16le", "-ar", "48000"]
        else:
            cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart"]
        media.ffmpeg(*cmd, "-t", f"{dur:.4f}", str(tmp_out))
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tmp_out), str(out))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    res["out"] = str(out)
    return res
