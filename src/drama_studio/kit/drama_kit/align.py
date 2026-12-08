"""Frame-accurate caption timing: forced-align each cue's script text against the cut's own audio, then snap to the
video's frame grid.

Why: transcriber word starts (faster-whisper) drift 0.1-0.4 s, so captions land early or late. Forced alignment
knows the words already (the script) and only asks WHERE they are in the audio, at 20 ms steps (wav2vec2 MMS_FA via
torchaudio). Each cue is aligned together with its neighbours (cue i-1, i, i+1 in a window around them) so a cue can't
grab a neighbour's words. A cue starts on the frame its first word starts on and ends where its last word ends (+hold,
~0.1 s), so it is off in the pauses; no minimum on-screen time (min_show=0), and it is cut at the next cue.

Optional: pip install 'drama-studio[align]' (torch + torchaudio; first use downloads a ~1.2 GB speech model). Without
it, align() never fails: cues keep the transcriber's times (snapped to the frame grid) with a note saying so.
Use the cut BEFORE music (clean.mp4) as the audio when you can, so the bed can't smear word onsets.

align(cues, audio_src, fps=None) -> {"cues": [...], "align": {mode, aligned, total, shift, note, per_cue?}}
"""
import json, pathlib, re, warnings

from . import media

SR = 16000
HINT = ("pip install 'drama-studio[align]' (or pip install 'torch<2.9' 'torchaudio<2.9'; first use downloads a "
        "~1.2 GB speech model)")
FALLBACK_NOTE = ("forced alignment is not installed, so caption times are the transcriber's word times (they can run "
                 "0.1-0.4 s early or late); snapped to the frame grid. For frame-accurate captions: " + HINT)
NUM = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven",
       "8": "eight", "9": "nine"}
_B = {}


def available():
    """True when torch + torchaudio (with the MMS_FA pipeline) import."""
    try:
        import torch  # noqa: F401
        from torchaudio.pipelines import MMS_FA  # noqa: F401
        return True
    except Exception:  # noqa: BLE001 - missing or broken install: fall back
        return False


def words_of(text):
    """Alignable spelling of each word (same length as text.split(); "" = nothing alignable): lower case, digits
    spelled out, letters and apostrophes only."""
    out = []
    for w in str(text).split():
        n = re.sub(r"\d", lambda m: NUM[m.group()], w.lower())
        out.append(re.sub(r"[^a-z']", "", n).strip("'"))
    return out


def snap(t, fps):
    """Nearest frame boundary at fps, in seconds (3 decimals)."""
    return round(round(max(0.0, float(t)) * fps) / fps, 3)


def video_fps(src, default=30.0):
    try:
        return float(media.video_info(src)["fps"]) or default
    except Exception:  # noqa: BLE001 - audio-only source
        return default


def _bundle():
    if not _B:
        from torchaudio.pipelines import MMS_FA as b
        _B.update(model=b.get_model(), tok=b.get_tokenizer(), aligner=b.get_aligner(), dict=b.get_dict())
    return _B


def _audio(src):
    import torch
    r = media.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le",
                   "-"])
    if r.returncode or not r.stdout:
        raise media.MediaError(f"could not read audio from {src}")
    return torch.frombuffer(bytearray(r.stdout), dtype=torch.float32)


def _onset(wav, a, lo, hi, nxt, step=0.005, back=0.4, fwd=0.4):
    """Refine a cue's start to where its first word's sound begins. The aligner works on letters, so a cue's first
    word can land 50-300 ms off its sound: mid-word for a vowel-initial word ("I", "and": the letter matches only
    part of the sound), or in the silence before it. Here: per 5 ms peak level in [lo, hi] (lo = the previous word's
    aligned end); sound = >= 40% of the way from the noise floor to the loudest speech (dB), runs joined over gaps
    < 15 ms, kept when >= 30 ms long and within 20 dB of the loudest (so breaths, clicks and soft foley don't count).
    The previous word's tail (a run touching lo) is skipped. The cue starts on the first remaining run that begins
    at most `back` s before the aligner's start and, when `a` is inside the word's own sound, no later than `a` (only
    ever earlier: in connected speech the start never jumps to the second word); when the aligner put the word in
    silence or in the previous word's tail, no later than the next word (nxt) or `fwd` s. No such run = keep `a`."""
    import math
    n = int(step * SR)
    s0 = int(max(0.0, lo) * SR)
    seg = wav[s0:int(hi * SR)]
    k = len(seg) // n
    if k < 8:
        return a
    lv = [20 * math.log10(float(x) + 1e-9) for x in seg[:k * n].reshape(k, n).abs().amax(1)]
    floor, peak = sorted(lv)[len(lv) // 10], max(lv)
    if peak - floor < 12:          # no clear onsets here (a music bed, a breathy line): trust the aligner
        return a
    thr = floor + 0.4 * (peak - floor)
    runs, cur = [], None           # [start_frame, end_frame, run peak]
    for j, v in enumerate(lv):
        if v >= thr:
            if cur and j - cur[1] <= 3:
                cur[1], cur[2] = j + 1, max(cur[2], v)
            else:
                cur = [j, j + 1, v]
                runs.append(cur)
    t = lambda j: s0 / SR + j * step  # noqa: E731
    ia = min(k - 1, max(0, int((a - s0 / SR) / step)))
    tail = runs[0] if runs and runs[0][0] <= 4 else None     # starts at lo: the previous word's tail
    inside = lv[ia] >= thr and not (tail and tail[0] <= ia < tail[1])   # `a` sits in this word's own sound
    runs = [r for r in runs if r is not tail and (r[1] - r[0]) * step >= 0.03 and r[2] >= peak - 20]
    limit = a + 0.02 if inside else min(max(a + fwd, nxt), a + 1.0)
    for r in runs:
        if t(r[0]) > limit + step:
            break
        if t(r[1]) > a - back and t(r[0]) >= a - back:
            return t(r[0])
    return a


def _spans(cl, wav, pad=0.6, min_score=0.15, refine=True):
    """Per cue: (start, end, score) of its words in the audio, or None + a reason."""
    import torch
    b = _bundle()
    total = len(wav) / SR
    res, why = [], {}
    for i, c in enumerate(cl):
        ctx = [j for j in (i - 1, i, i + 1) if 0 <= j < len(cl)]
        t0 = max(0.0, float(cl[ctx[0]]["at"]) - pad)
        t1 = min(total, float(cl[ctx[-1]]["end"]) + pad)
        toks, owner = [], []
        for j in ctx:
            for w in words_of(cl[j]["text"]):
                w = "".join(ch for ch in w if ch in b["dict"])
                if w:
                    toks.append(w)
                    owner.append(j)
        mine = [n for n, j in enumerate(owner) if j == i]
        if not mine:
            res.append(None)
            why[i] = "no alignable letters"
            continue
        seg = wav[int(t0 * SR):int(t1 * SR)].unsqueeze(0)
        try:
            with torch.inference_mode(), warnings.catch_warnings():
                warnings.simplefilter("ignore")      # torchaudio 2.8 deprecation notice on forced_align (pinned <2.9)
                em, _ = b["model"](seg)
                sp = b["aligner"](em[0], b["tok"](toks))
        except Exception as e:  # noqa: BLE001 - window too short for the text, etc.
            res.append(None)
            why[i] = f"could not align ({type(e).__name__})"
            continue
        ratio = seg.size(1) / em.size(1) / SR      # seconds per emission frame (~0.02)
        a = t0 + sp[mine[0]][0].start * ratio
        e = t0 + sp[mine[-1]][-1].end * ratio
        score = sum(s.score for n in mine for s in sp[n]) / max(1, sum(len(sp[n]) for n in mine))
        if score < min_score:   # grunts/hums ("Hm?") don't align: keep the old timing
            res.append(None)
            why[i] = f"weak match (score {score:.2f})"
            continue
        if refine:
            prev = t0 + sp[mine[0] - 1][-1].end * ratio if mine[0] > 0 else t0
            nxt = t0 + sp[mine[0] + 1][0].start * ratio if mine[0] + 1 < len(sp) else e
            a = _onset(wav, a, prev, t1, nxt)
        res.append((a, e, score))
    return res, why


def finish(cl, res, fps, lead=0.0, hold=0.1, min_show=0.0):
    """Pure timing step: aligned (start, end) -> frame-snapped cues. res[i] None = keep that cue's own times (snapped).
    Start = the frame the first word starts on (minus lead); end = last word end + hold (on while spoken, off in the
    pause; min_show=0: no minimum length, a short line gets a short cue), at least min_show after the
    start (the start never moves for this), never past the next cue's start, always >= 1 frame."""
    out = []
    for c, r in zip(cl, res):
        if r is None:
            a, e = float(c["at"]), float(c["end"])
        else:
            a, e = max(0.0, r[0] - lead), r[1] + hold
        o = {**c, "at": snap(a, fps), "end": snap(e, fps)}
        if r is not None:
            o["end"] = snap(max(e, a + min_show), fps)
        out.append(o)
    for i in range(len(out) - 1):
        if out[i + 1]["at"] <= out[i]["at"]:         # never reorder: a later cue starts >= 1 frame after the one before
            out[i + 1]["at"] = round(out[i]["at"] + 1 / fps, 3)
            out[i + 1]["end"] = max(out[i + 1]["end"], round(out[i + 1]["at"] + 1 / fps, 3))
        out[i]["end"] = min(out[i]["end"], out[i + 1]["at"])
    for o in out:
        if o["end"] <= o["at"]:
            o["end"] = round(o["at"] + 1 / fps, 3)
    return out


def _summary(cl, out, res, why, mode, fps, report):
    moved = sorted(o["at"] - float(c["at"]) for o, c in zip(out, cl))
    info = {"mode": mode, "fps": round(fps, 3), "total": len(cl),
            "aligned": sum(r is not None for r in res),
            "shift": {"median": round(moved[len(moved) // 2], 3), "min": round(moved[0], 3),
                      "max": round(moved[-1], 3)} if moved else {}}
    if why:
        info["kept"] = [{"i": i, "text": cl[i]["text"], "why": w} for i, w in sorted(why.items())]
    if report:
        info["per_cue"] = [{"i": i, "text": c["text"], "old_at": round(float(c["at"]), 3), "at": o["at"],
                            "shift": round(o["at"] - float(c["at"]), 3), "end": o["end"],
                            "score": round(r[2], 2) if r else None, "status": "aligned" if r else "kept"}
                           for i, (c, o, r) in enumerate(zip(cl, out, res))]
    return info


def fallback(cl, fps, note=FALLBACK_NOTE, report=False):
    """No aligner: keep the transcriber's times, snapped to the frame grid, with a clear note."""
    res = [None] * len(cl)
    out = finish(cl, res, fps)
    info = _summary(cl, out, res, {}, "transcriber", fps, report)
    info["note"] = note
    return {"cues": out, "align": info}


def align(cues, audio_src, fps=None, lead=0.0, hold=0.1, min_show=0.0, report=False, min_score=0.15):
    """Forced-align cues ([{at, end, text}] or {"cues": [...]}) to audio_src (a video or audio file). fps: the frame
    grid to snap to (default: audio_src's video fps, else 30). Never raises for a missing/broken aligner: falls back to
    the cues' own times with align.note saying why."""
    cl = [dict(c) for c in (cues.get("cues", []) if isinstance(cues, dict) else cues)]
    fps = float(fps or video_fps(audio_src))
    if not cl:
        return {"cues": [], "align": {"mode": "none", "total": 0, "aligned": 0, "fps": fps}}
    if not available():
        return fallback(cl, fps, report=report)
    try:
        wav = _audio(audio_src)
        res, why = _spans(cl, wav, min_score=min_score)
    except Exception as e:  # noqa: BLE001 - model download failed offline, unreadable audio, ...
        return fallback(cl, fps, f"forced alignment failed ({type(e).__name__}: {str(e)[:160]}), so caption times "
                                 "are the transcriber's word times, snapped to the frame grid", report)
    out = finish(cl, res, fps, lead, hold, min_show)
    for o, r in zip(out, res):
        o["timing"] = "aligned" if r else "kept"
    info = _summary(cl, out, res, why, "forced", fps, report)
    info["note"] = (f"aligned {info['aligned']}/{info['total']} cues to the audio (20 ms steps), snapped to the "
                    f"{fps:g} fps frame grid" + (f"; {len(why)} kept their old times (see kept)" if why else ""))
    return {"cues": out, "align": info}


def is_aligned(cues):
    """True when every cue already went through forced alignment (so burn doesn't redo it)."""
    cl = cues.get("cues", []) if isinstance(cues, dict) else cues
    return bool(cl) and all(c.get("timing") in ("aligned", "kept") for c in cl)


def align_file(audio_src, cues_json, out_json, **kw):
    d = json.loads(pathlib.Path(cues_json).read_text())
    r = align(d, audio_src, **kw)
    pathlib.Path(out_json).write_text(json.dumps({"cues": r["cues"]}, indent=1))
    return {"out": str(pathlib.Path(out_json).resolve()), **r["align"]}
