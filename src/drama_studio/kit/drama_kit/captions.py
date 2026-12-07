"""Captions: word times -> 2-4 word cues -> burned in one ffmpeg pass at 1080 wide.

words:  faster-whisper (optional, `pip install faster-whisper`) on each clip or the cut -> {"words":[{"w","s","e"}]}.
        whisper.cpp word times drift up to ~1 s; prefer faster-whisper. On a long cut with silent inserts, time
        each segment separately (whole-file times drift).
cues:   script text matched onto the word times (spelling from the script, timing from whisper), 2-4 words per
        cue, breaks on punctuation and gaps, merged so none flashes under 0.7 s.
timing: whisper word starts drift 0.1-0.4 s, so before burning each cue's text is forced-aligned to the cut's own
        audio and snapped to the frame grid (align.py; optional `pip install 'drama-studio[align]'`). Without it the
        cues keep whisper's times (snapped) and the result says so.
burn:   TikTok-default look (white, thin dark outline, soft shadow, no box, one lane). Drawn at 1080 wide: a smaller
        cut is lanczos-scaled (a plain resize, not an AI upscale) in the same pass. Uses Pillow cards when
        installed, else the ffmpeg `subtitles` (libass) filter.
"""
import difflib, json, os, pathlib, re, shutil, subprocess, sys, tempfile
from . import media


_MODELS = {}


def _model(model, device="auto"):
    """One WhisperModel per (model, device) per process. device: auto (cuda when available, else cpu) | cpu | cuda;
    DRAMA_STUDIO_WHISPER_DEVICE overrides auto."""
    from faster_whisper import WhisperModel  # optional dependency
    dev = (device or "auto").lower()
    if dev == "auto":
        dev = (os.environ.get("DRAMA_STUDIO_WHISPER_DEVICE") or "auto").lower()
    key = (model, dev)
    if key not in _MODELS:
        try:
            _MODELS[key] = WhisperModel(model, device=dev, compute_type="int8" if dev == "cpu" else "default")
        except Exception:  # noqa: BLE001 - auto/cuda not usable here: plain cpu int8 always works
            if dev == "cpu":
                raise
            _MODELS[key] = WhisperModel(model, device="cpu", compute_type="int8")
    return _MODELS[key]


def words(src, out, model="small.en", start=0.0, length=None, device="auto"):
    """faster-whisper word times -> out ({"words": [{w, s, e}]}). start/length: only that part of the audio (word
    times stay relative to the whole file)."""
    try:
        import faster_whisper  # noqa: F401  optional dependency
    except Exception:  # noqa: BLE001
        raise RuntimeError("faster-whisper is not installed (pip install faster-whisper 'av<18'), or pass a words.json you made yourself")
    tmp = tempfile.mkdtemp(prefix="words-")
    wav = os.path.join(tmp, "a.wav")
    cut = (["-ss", f"{float(start):.3f}"] if start else []) + (["-t", f"{float(length):.3f}"] if length else [])
    media.ffmpeg(*cut, "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", wav)
    try:
        wm = _model(model, device)
        segs, _ = wm.transcribe(wav, word_timestamps=True, vad_filter=True, beam_size=5, condition_on_previous_text=False)
        off = float(start or 0)
        segs = list(segs)
        pcm = _pcm16(wav)
        kept = [s for s in segs if not _hallucinated(s, pcm)]
        dropped = [s.text.strip() for s in segs if s not in kept]
        ws = [{"w": w.word.strip(), "s": round(w.start + off, 3), "e": round(w.end + off, 3)} for s in kept
              for w in (s.words or [])]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    pathlib.Path(out).write_text(json.dumps({"words": ws}, indent=0))
    r = {"out": str(pathlib.Path(out).resolve()), "words": len(ws), "mode": "faster-whisper"}
    if dropped:
        r["dropped_filler"] = dropped
    return r


FILLER = re.compile(r"^\W*(thank you( (so|very) much)?( for watching)?|thanks( for watching)?|bye|you|subscribe|please "
                    r"subscribe|like and subscribe|see you next time|music)\W*$", re.I)


def _pcm16(wav):
    import array, wave
    with wave.open(wav, "rb") as f:
        a = array.array("h")
        a.frombytes(f.readframes(f.getnframes()))
    return a


def _rms_db(pcm, s, e, sr=16000):
    import math
    seg = pcm[max(0, int(s * sr)):max(int(s * sr) + 1, int(e * sr))]
    if not seg:
        return -120.0
    r = math.sqrt(sum(v * v for v in seg) / len(seg)) / 32768
    return 20 * math.log10(r) if r > 0 else -120.0


def _hallucinated(seg, pcm):
    """Whisper invents 'Thank you' / 'Thanks for watching' on silent or music-only audio: drop a filler-only
    segment when its audio is quiet or whisper itself says it's probably not speech."""
    if not FILLER.match(seg.text.strip()):
        return False
    return getattr(seg, "no_speech_prob", 0) > 0.5 or _rms_db(pcm, seg.start, seg.end) < -40


def speech(src, out=None, noise_db=-32, min_silence=0.25):
    """No transcriber? ffmpeg silencedetect gives speech spans [{s, e}] (where sound is) and the silences between
    them: enough to place in/out points (cut ~0.2-0.4 s after a span ends). Not word-level, no text."""
    dur = media.duration(src)
    r = media.run(["ffmpeg", "-nostdin", "-i", str(src), "-vn", "-af",
                   f"silencedetect=noise={noise_db}dB:d={min_silence}", "-f", "null", "-"], text=True)
    sil, cur = [], None
    for line in (r.stderr or "").splitlines():
        m = re.search(r"silence_start: (-?[\d.]+)", line)
        if m:
            cur = max(0.0, float(m.group(1)))
        m = re.search(r"silence_end: ([\d.]+)", line)
        if m and cur is not None:
            sil.append((cur, float(m.group(1))))
            cur = None
    if cur is not None:
        sil.append((cur, dur))
    spans, t = [], 0.0
    for a, b in sil:
        if a - t > 0.05:
            spans.append({"s": round(t, 3), "e": round(a, 3)})
        t = b
    if dur - t > 0.05:
        spans.append({"s": round(t, 3), "e": round(dur, 3)})
    res = {"mode": "silencedetect", "duration": round(dur, 3), "spans": spans,
           "silences": [{"s": round(a, 3), "e": round(b, 3)} for a, b in sil]}
    if out:
        pathlib.Path(out).write_text(json.dumps(res, indent=0))
        res["out"] = str(pathlib.Path(out).resolve())
    return res


def has_whisper():
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def _tok(s):
    return re.sub(r"[^a-z0-9']", "", s.lower())


def script_words(script_text, speakers=False):
    """Spoken words of a script in order; speakers=True -> [(word, speaker)] (VO = 'VO')."""
    from .scriptfmt import parse_script
    _, beats = parse_script(script_text)
    out = []
    for b in beats:
        for it in b["items"]:
            if it["kind"] in ("say", "vo"):
                who = it.get("speaker") or "VO"
                out += [(w, who) if speakers else w for w in it["text"].split()]
    return out


def cues(word_list, script_text=None, min_dur=0.7, max_words=4, gap=0.45):
    """2-4 word cues; never one cue across two speakers (speaker from the words' `speaker` field or the script);
    a cue under min_dur merges into a same-speaker neighbour, else holds into the silence after it."""
    ws = [dict(w) for w in word_list if w.get("w")]
    if script_text:  # spelling/punctuation + speaker from the script where the words line up
        sw = script_words(script_text, speakers=True)
        sm = difflib.SequenceMatcher(a=[_tok(w["w"]) for w in ws], b=[_tok(x) for x, _ in sw], autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
                for k in range(i2 - i1):
                    ws[i1 + k]["w"], spk = sw[j1 + k]
                    ws[i1 + k].setdefault("speaker", spk)
        last = None   # unmatched words keep the speaker of the word before them
        for w in ws:
            last = w.setdefault("speaker", last) or last
    spk = lambda x: x.get("speaker")  # noqa: E731
    out, cur = [], []
    for w in ws:
        if cur and (len(cur) >= max_words or w["s"] - cur[-1]["e"] > gap or cur[-1]["w"][-1:] in ".?!,"
                    or spk(w) != spk(cur[-1])):
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    res = [{"at": c[0]["s"], "end": c[-1]["e"], "text": " ".join(x["w"] for x in c), "speaker": spk(c[0])} for c in out]
    dur = lambda c: c["end"] - c["at"]  # noqa: E731

    def join(a, b):
        return {"at": a["at"], "end": b["end"], "text": a["text"] + " " + b["text"], "speaker": a["speaker"]}
    merged = []
    for c in res:
        p = merged[-1] if merged else None
        if p and p["speaker"] == c["speaker"] and (dur(c) < min_dur or dur(p) < min_dur) \
                and c["at"] - p["end"] < gap and len((p["text"] + " " + c["text"]).split()) <= max_words + 2:
            merged[-1] = join(p, c)
        else:
            merged.append(c)
    i = 0   # enforce min_dur: merge a short cue with a same-speaker neighbour (any word count) ...
    while i < len(merged):
        c = merged[i]
        if dur(c) < min_dur:
            nx = merged[i + 1] if i + 1 < len(merged) else None
            pv = merged[i - 1] if i else None
            if nx and nx["speaker"] == c["speaker"] and nx["at"] - c["end"] < 1.0:
                merged[i:i + 2] = [join(c, nx)]
                continue
            if pv and pv["speaker"] == c["speaker"] and c["at"] - pv["end"] < 1.0:
                merged[i - 1:i + 1] = [join(pv, c)]
                i -= 1
                continue
        i += 1
    for a, b in zip(merged, merged[1:]):  # hold each cue until the next starts if the gap is tiny
        if 0 < b["at"] - a["end"] < 0.25:
            a["end"] = b["at"]
    for k, c in enumerate(merged):        # ... else hold it on screen into the silence after it (never over the next)
        if dur(c) < min_dur:
            nxt = merged[k + 1]["at"] if k + 1 < len(merged) else c["at"] + min_dur
            c["end"] = max(c["end"], min(c["at"] + min_dur, nxt))
    for c in merged:
        c["at"], c["end"] = round(c["at"], 3), round(max(c["end"], c["at"] + 0.3), 3)
        if c["speaker"] is None:
            c.pop("speaker")
    return {"cues": merged}


def _ass_time(t):
    h, r = divmod(max(t, 0), 3600)
    m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _target(src):
    vi = media.video_info(src)
    W, H = vi["w"], vi["h"]
    if W < 1080:
        H, W = round(H * 1080 / W / 2) * 2, 1080
        if abs(H / W - 16 / 9) < 0.01:
            H = 1920
        return W, H, True
    return W, H, False


def _burn_pil(src, cue_list, out, y, font_path):
    from PIL import Image, ImageDraw, ImageFilter, ImageFont  # optional
    W, H, up = _target(src)
    dur = media.duration(src)
    k = W / 1080
    size, stroke, max_w, lh = round(44 * k), max(2, round(3 * k)), 640 * k, round(44 * k * 1.22)
    try:
        f = ImageFont.truetype(font_path, size) if font_path else ImageFont.truetype("Arial Bold.ttf", size)
    except OSError:
        f = ImageFont.load_default(size)
    work = pathlib.Path(tempfile.mkdtemp(prefix="caps-"))
    blank = work / "blank.png"
    Image.new("RGBA", (W, H), (0, 0, 0, 0)).save(blank)
    lines, t = [], 0.0
    for i, c in enumerate(cue_list):
        s, e = max(float(c["at"]), t), min(float(c["end"]), dur)
        if e - s < 0.04:
            continue
        if s > t + 0.001:
            lines += [f"file '{blank}'", f"duration {s - t:.3f}"]
        txt, sh = Image.new("RGBA", (W, H), (0, 0, 0, 0)), Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d, sd = ImageDraw.Draw(txt), ImageDraw.Draw(sh)
        rows, cur = [], ""
        for w in c["text"].split():
            tt = (cur + " " + w).strip()
            if d.textlength(tt, font=f) > max_w and cur:
                rows.append(cur)
                cur = w
            else:
                cur = tt
        rows.append(cur)
        yy = int(H * y - lh * len(rows) / 2)
        for r in rows:
            x = (W - d.textlength(r, font=f)) / 2
            sd.text((x, yy + 3 * k), r, font=f, fill=(0, 0, 0, 120), stroke_width=stroke, stroke_fill=(0, 0, 0, 120))
            d.text((x, yy), r, font=f, fill=(255, 255, 255, 255), stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
            yy += lh
        p = work / f"c{i:03d}.png"
        Image.alpha_composite(sh.filter(ImageFilter.GaussianBlur(3 * k)), txt).save(p)
        lines += [f"file '{p}'", f"duration {e - s:.3f}"]
        t = e
    lines += [f"file '{blank}'", f"duration {max(dur - t, 0.04):.3f}", f"file '{blank}'"]
    (work / "list.txt").write_text("\n".join(lines) + "\n")
    pre = f"[0:v]scale={W}:{H}:flags=lanczos[s];" if up else ""
    media.ffmpeg("-i", str(src), "-f", "concat", "-safe", "0", "-i", str(work / "list.txt"), "-filter_complex",
                 pre + "[1:v]format=rgba[c];" + ("[s]" if up else "[0:v]") + "[c]overlay=0:0:eof_action=pass:shortest=0[v]",
                 "-map", "[v]", "-map", "0:a?", *media.venc_final(), "-pix_fmt", "yuv420p", "-c:a", "copy",
                 "-movflags", "+faststart", str(out))
    shutil.rmtree(work, ignore_errors=True)
    return {"out": str(out), "size": f"{W}x{H}", "renderer": "pillow"}


def _burn_ass(src, cue_list, out, y, font_name):
    if not media.has_filter("subtitles"):
        raise RuntimeError("no caption renderer: install Pillow (pip install pillow) or an ffmpeg built with libass")
    W, H, up = _target(src)
    work = pathlib.Path(tempfile.mkdtemp(prefix="caps-"))
    hdr = ("[Script Info]\nScriptType: v4.00+\nPlayResX: %d\nPlayResY: %d\nWrapStyle: 0\n\n[V4+ Styles]\n"
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
           "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
           "MarginR, MarginV, Encoding\n"
           "Style: Cap,%s,%d,&H00FFFFFF,&H00FFFFFF,&H00000000,&H78000000,-1,0,0,0,100,100,0,0,1,%d,2,5,200,200,0,1\n\n"
           "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    k = W / 1080
    body = hdr % (W, H, font_name, round(52 * k), max(2, round(3 * k)))
    for c in cue_list:
        text = c["text"].replace("{", "(").replace("}", ")").replace("\n", " ")
        body += f"Dialogue: 0,{_ass_time(c['at'])},{_ass_time(c['end'])},Cap,,0,0,0,,{{\\pos({W // 2},{int(H * y)})}}{text}\n"
    (work / "caps.ass").write_text(body, encoding="utf-8")
    vf = (f"scale={W}:{H}:flags=lanczos," if up else "") + "subtitles=caps.ass"
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(pathlib.Path(src).resolve()), "-vf", vf,
                        *media.venc_final(), "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
                        str(pathlib.Path(out).resolve())], cwd=work, capture_output=True, text=True)
    shutil.rmtree(work, ignore_errors=True)
    if r.returncode:
        raise RuntimeError(f"ffmpeg subtitles failed: {r.stderr[-600:]}")
    return {"out": str(out), "size": f"{W}x{H}", "renderer": "libass"}


def time_cues(cl, src, align=True, align_audio=None, report=False):
    """Frame-accurate cue times before burning: forced alignment of each cue's text to the audio (align_audio, e.g.
    the pre-music clean.mp4, else src) when the optional aligner is installed, snapped to src's frame grid. Without it
    (or align=False) the cues keep their times, snapped to the grid, with a note. Never raises: captions always burn.
    -> (cues, timing info)"""
    from . import align as al
    fps = al.video_fps(src)
    if not align:
        r = al.fallback(cl, fps, "alignment off (align=false): cue times used as given, snapped to the frame grid",
                        report)
    elif al.is_aligned(cl):
        r = {"cues": cl, "align": {"mode": "forced", "note": "cues were already aligned (caption_cues with video)",
                                   "total": len(cl), "fps": round(fps, 3)}}
    else:
        try:
            r = al.align(cl, align_audio or src, fps=fps, report=report)
        except Exception as e:  # noqa: BLE001 - never fail the caption step over timing
            r = al.fallback(cl, fps, f"alignment step failed ({type(e).__name__}), cue times used as given", report)
    return r["cues"], r["align"]


def burn(src, cues_json, out, y=0.72, font_path=None, font_name="TikTok Sans", align=True, align_audio=None,
         report=False):
    """Burn cues into src. align=True: cue times are forced-aligned to the audio first (see time_cues); the cues
    actually burned are saved next to out as <out>.cues.json."""
    d = json.loads(pathlib.Path(cues_json).read_text())
    cl = d.get("cues", []) if isinstance(d, dict) else d
    cl, timing = time_cues(cl, src, align, align_audio, report)
    try:
        from PIL import Image, ImageDraw  # noqa: F401  (optional; a broken install falls back too)
        has_pil = True
    except Exception:  # noqa: BLE001
        has_pil = False
    r = _burn_pil(src, cl, out, y, font_path) if has_pil else _burn_ass(src, cl, out, y, font_name)
    used = pathlib.Path(out).with_suffix(".cues.json")
    used.write_text(json.dumps({"cues": cl}, indent=1))
    r.update(timing=timing, cues_used=str(used.resolve()))
    return r
