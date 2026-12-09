"""Voice clip: a 6-9 s voice reference for ONE character, cut RAW from a rendered take (never denoised).

Bind the same clip in the same voice slot of every later take (e.g. always the first audio ref) so the character
keeps one voice across the ad. Rules it follows:
- calm speech only: a shouted or crying line clones as a shouting/crying voice on every later line. Calm = low
  loudness spread between words and nothing far above the take's typical speech level.
- contiguous lines of one speaker, cut on word boundaries (never mid-word, never another character's words).
- 6-9 s by default (min_s down to 1.0; shorter clones worse, longer gains little). No single calm line long
  enough? Short lines of the same speaker are joined with 0.15 s gaps. RAW audio: no denoise and no filtering, only
  loudness normalised, 15 ms fades, mono 48 kHz wav. Denoising generated dialogue (afftdn, DeepFilterNet) made the
  hiss worse in A/B tests and a clone made from a cleaned copy carries the artifacts into every line: clone from the
  raw scene audio. denoise=True is still there for a member who wants it, off by default.

Pick the speaker with `text` (their line(s) from the script: matched onto the words) and/or `within` ([[s, e]] time
ranges where they talk). Both given = both must hold (the text is only matched inside the ranges: two characters who
share words like "same dog" or "I" never leak into each other's clip). Without either, the whole take is used.

Kie takes 2-30 s per reference audio (a 1.5 s clip fails with 422): a clip shorter than MIN_OUT_S is padded at both
ends with the take's OWN room tone (never digital silence) up to MIN_OUT_S. A transcriber "word" that spans a long
silence (whisper gives "I" 6.90-8.58 s) is trimmed to a normal word length so it can't pass for a calm line.

pick(words, ...)                      -> the best window + alternatives
extract(video, out, words=..., ...)   -> wav + report
"""
import difflib, json, pathlib, re, statistics
from . import media
from .roomtone import _pcm, _rms_db

SR = 16000
MIN_OUT_S = 2.2      # Kie: each reference audio 2-30 s; 2.2 leaves margin for encoder rounding
LONG_WORD_S = 1.0    # a short word longer than this is a transcriber artifact spanning silence


def _norm(w):
    return re.sub(r"[^a-z0-9']", "", str(w).lower().replace("\u2019", "'"))


def load_words(words=None, words_path=None, video=None, model="small.en"):
    """[{w, s, e}] from a list, a words.json/speech.json, faster-whisper, or (fallback) ffmpeg speech spans."""
    if words:
        return [dict(w) for w in words], "given"
    if words_path:
        d = json.loads(pathlib.Path(words_path).read_text())
        if isinstance(d, dict) and d.get("words"):
            return d["words"], "words.json"
        if isinstance(d, dict) and d.get("spans"):
            return _chunks(d["spans"]), "speech spans"
        if isinstance(d, list):
            return d, "words.json"
        raise ValueError(f"{words_path}: no words or spans in it")
    from . import captions
    if captions.has_whisper():
        import tempfile
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="ds-vc-")) / "w.json"
        captions.words(str(video), str(tmp), model)
        return json.loads(tmp.read_text())["words"], "faster-whisper"
    sp = captions.speech(str(video), None, -32, 0.18)
    return _chunks(sp["spans"]), "speech spans (no transcriber installed)"


def _chunks(spans, size=0.5):
    """Speech spans -> ~0.5 s pseudo-words (so loudness spread is measurable); a window may only start at a span's
    start and end at a span's end (never mid-word)."""
    out = []
    for sp in spans:
        a, b = float(sp["s"]), float(sp["e"])
        k = max(1, round((b - a) / size))
        for i in range(k):
            out.append({"w": "", "s": a + (b - a) * i / k, "e": a + (b - a) * (i + 1) / k,
                        "start_ok": i == 0, "end_ok": i == k - 1})
    return out


def _speaker_mask(ws, text=None, within=None):
    n = len(ws)
    if not text and not within:
        return [True] * n
    keep = [False] * n
    inside = [True] * n
    if within:
        for i, w in enumerate(ws):
            mid = (float(w["s"]) + float(w["e"])) / 2
            inside[i] = any(float(a) <= mid <= float(b) for a, b in within)
            keep[i] = inside[i]
    if text and within:   # both: match the text only on the words inside the ranges (AND, never OR)
        sub = [i for i in range(n) if inside[i]]
        km = _speaker_mask([ws[i] for i in sub], text, None)
        out = [False] * n
        for j, i in enumerate(sub):
            out[i] = km[j]
        return out if any(out) else keep
    if text:
        lines = text if isinstance(text, list) else re.split(r"[\n|]+", str(text))
        heard = [_norm(w.get("w", "")) for w in ws]
        for line in lines:
            lw = [_norm(x) for x in str(line).split() if _norm(x)]
            if not lw:
                continue
            sm = difflib.SequenceMatcher(a=lw, b=heard, autojunk=False)
            blocks = [b for b in sm.get_matching_blocks() if b.size]
            if not blocks or sum(b.size for b in blocks) < max(1, len(lw) // 3):
                continue
            # the densest stretch of matches for this line
            first, last = blocks[0].b, blocks[-1].b + blocks[-1].size - 1
            if last - first + 1 > 2 * len(lw) + 4:   # matches scattered over the take: keep the biggest block area
                big = max(blocks, key=lambda b: b.size)
                first = max(0, big.b - big.a)
                last = min(n - 1, first + len(lw) - 1)
            for i in range(first, last + 1):
                keep[i] = True
    return keep


def pick(ws, word_db, min_s=6.0, max_s=9.0, keep=None, max_gap=1.2, take_db=None):
    """Best calm window of contiguous kept words with min_s <= length <= max_s (word boundaries)."""
    n = len(ws)
    keep = keep or [True] * n
    spoken = [d for d, k in zip(word_db, keep) if k and d > -60] or [d for d in word_db if d > -60] or [-30.0]
    ref = take_db if take_db is not None else statistics.median(spoken)
    cands = []
    for i in range(n):
        if not keep[i]:
            continue
        for j in range(i, n):
            if not keep[j] or (j > i and float(ws[j]["s"]) - float(ws[j - 1]["e"]) > max_gap):
                break
            a, b = _bounds(ws, i, j)
            L = b - a
            if L > max_s:
                break
            if L < min_s or not ws[i].get("start_ok", True) or not ws[j].get("end_ok", True):
                continue
            dbs = [word_db[k] for k in range(i, j + 1) if word_db[k] > -60]
            if not dbs:
                continue
            spread = statistics.pstdev(dbs)
            loud = max(0.0, statistics.median(dbs) - (ref + 3))        # whole stretch louder than usual: shouting
            peak = max(0.0, max(dbs) - (statistics.median(dbs) + 8))   # one word far above the rest: a yell/sob
            talk = sum(float(ws[k]["e"]) - float(ws[k]["s"]) for k in range(i, j + 1)) / L
            score = spread + 1.5 * loud + 1.0 * peak + 3.0 * max(0.0, 0.55 - talk) + 0.3 * abs(L - 7.5)
            cands.append({"i": i, "j": j, "start": round(a, 3), "end": round(b, 3), "dur": round(L, 3),
                          "score": round(score, 2), "loudness_spread_db": round(spread, 1),
                          "level_vs_take_db": round(statistics.median(dbs) - ref, 1), "speech_ratio": round(talk, 2)})
    cands.sort(key=lambda c: c["score"])
    return cands


def _distinct(cands, best):
    out = [best]
    for c in cands:
        if all(min(c["end"], o["end"]) - max(c["start"], o["start"]) < 0.5 * c["dur"] for o in out):
            out.append(c)
    return out[1:]


def _bounds(ws, i, j):
    a = float(ws[i]["s"]) - 0.1
    b = float(ws[j]["e"]) + 0.18
    if i > 0 and float(ws[i - 1]["e"]) <= float(ws[i]["s"]):
        a = max(a, (float(ws[i - 1]["e"]) + float(ws[i]["s"])) / 2)
    if j + 1 < len(ws) and float(ws[j + 1]["s"]) >= float(ws[j]["e"]):
        b = min(b, (float(ws[j]["e"]) + float(ws[j + 1]["s"])) / 2)
    return max(0.0, a), b


def _concat_lines(ws, word_db, keep, min_s, max_s, take_db, gap):
    """Calm separate lines of the kept speaker joined in time order until min_s is reached (None if they can't)."""
    lines = pick(ws, word_db, 0.6, max_s, keep, take_db=take_db)
    whole = {}
    for c in lines:   # per contiguous line keep its longest calm window
        k = c["i"]
        if k not in whole or c["dur"] > whole[k]["dur"]:
            whole[k] = c
    chosen = []
    for c in sorted(whole.values(), key=lambda c: (c["score"] / max(c["dur"], 0.1), c["start"])):
        if any(min(c["end"], o["end"]) - max(c["start"], o["start"]) > 0 for o in chosen):
            continue
        if sum(o["dur"] for o in chosen) + c["dur"] + gap * len(chosen) > max_s:
            continue
        chosen.append(c)
        if sum(o["dur"] for o in chosen) + gap * (len(chosen) - 1) >= min_s:
            return sorted(chosen, key=lambda c: c["start"])
    return None


def _write_concat(video, out, parts, ws, mode, denoise, loudness, gap, min_s):
    import shutil, tempfile
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="ds-vc-"))
    try:
        files = []
        for n, c in enumerate(parts):
            f = tmp / f"p{n}.wav"
            L = c["end"] - c["start"]
            media.ffmpeg("-ss", f"{c['start']:.3f}", "-t", f"{L:.3f}", "-i", str(video), "-vn", "-ac", "1", "-af",
                         f"afade=t=in:d=0.015,afade=t=out:st={max(0.0, L - 0.015):.3f}:d=0.015", "-ar", "48000",
                         "-c:a", "pcm_s16le", str(f))
            files.append(f)
        sil = tmp / "gap.wav"
        media.ffmpeg("-f", "lavfi", "-i", f"anullsrc=r=48000:cl=mono", "-t", f"{gap:.3f}", "-c:a", "pcm_s16le", str(sil))
        seq = [x for f in files for x in (f, sil)][:-1]
        (tmp / "list.txt").write_text("".join(f"file '{f}'\n" for f in seq))
        af = (["highpass=f=70", "afftdn=nr=10:nf=-45"] if denoise else []) + \
             [f"loudnorm=I={loudness}:TP=-1.5:LRA=11", "aresample=48000"]
        out.parent.mkdir(parents=True, exist_ok=True)
        media.ffmpeg("-f", "concat", "-safe", "0", "-i", str(tmp / "list.txt"), "-ac", "1", "-af", ",".join(af),
                     "-ar", "48000", "-c:a", "pcm_s16le", str(out))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    txt = " | ".join(" ".join(str(ws[k].get("w", "")).strip() for k in range(c["i"], c["j"] + 1)).strip() for c in parts)
    warn = [f"no single {min_s:g} s calm line for this speaker: joined {len(parts)} short lines with {gap:g} s gaps"]
    if "spans" in mode:
        warn.append("cut on speech spans, not words (install faster-whisper for word boundaries); listen to the edges")
    return {"out": str(out.resolve()), "joined": [{"start": c["start"], "end": c["end"]} for c in parts],
            "duration_s": round(media.duration(out), 3), "text": txt, "words_from": mode, "warnings": warn,
            "audio": "denoised (afftdn)" if denoise else "raw (no denoise)",
            "use": "bind this wav as the same voice slot (e.g. the first audio ref) in every take of this character"}


def extract(video, out, words=None, words_path=None, text=None, within=None, min_s=6.0, max_s=9.0,
            denoise=False, loudness=-16.0, model="small.en", concat=None, gap=0.15):
    """concat: None (auto) joins short calm lines of the speaker when no single line reaches min_s; False never."""
    video, out = pathlib.Path(video), pathlib.Path(out)
    if not media.has_audio(video):
        raise ValueError(f"{video.name} has no audio")
    ws, mode = load_words(words, words_path, video, model)
    ws = sorted([dict(w) for w in ws if float(w.get("e", 0)) > float(w.get("s", 0))], key=lambda w: float(w["s"]))
    for w in ws:   # a short "word" spanning a silence is a transcriber artifact: give it a normal length
        L, t = float(w["e"]) - float(w["s"]), _norm(w.get("w", ""))
        if t and len(t) <= 4 and L > LONG_WORD_S:
            w["e"] = float(w["s"]) + 0.2 + 0.08 * len(t)
    if not ws:
        raise ValueError("no words/speech found in the take")
    x = _pcm(video, SR)
    word_db = [_rms_db(x[int(float(w["s"]) * SR):max(int(float(w["s"]) * SR) + 1, int(float(w["e"]) * SR))]) for w in ws]
    keep = _speaker_mask(ws, text, within)
    if not any(keep):
        raise ValueError("none of the words match text/within: check the line text or the time ranges")
    take_db = statistics.median([d for d in word_db if d > -60] or [-30.0])
    min_s, max_s = float(min_s), float(max_s)
    if min_s < 1.0 or max_s < min_s:
        raise ValueError("min_s must be >= 1.0 and max_s >= min_s")
    cands = pick(ws, word_db, min_s, max_s, keep, take_db=take_db)
    warn = []
    if not cands and concat is not False:
        # short lines of the same speaker: join the calmest ones (in order, tiny gaps) up to the target length
        joined = _concat_lines(ws, word_db, keep, min_s, max_s, take_db, gap)
        if joined:
            return _pad_min(video, _write_concat(video, out, joined, ws, mode, denoise, loudness, gap, min_s))
    if not cands:
        # fallback: the longest calm stretch available (still usable, lower confidence)
        floor = min(2.5, min_s)
        cands = pick(ws, word_db, floor, max_s, keep, take_db=take_db)
        longish = [c for c in cands if c["dur"] >= 4.0]   # calmest of the 4 s+ stretches, else the longest
        cands = sorted(longish, key=lambda c: c["score"]) if longish else sorted(cands, key=lambda c: -c["dur"])
        if not cands:
            raise ValueError(f"no stretch of this speaker reaches {floor:g} s without a long pause: pass a different "
                             "take, wider within ranges, or a lower min_s (down to 1.0)")
        warn.append(f"no {min_s:g}-{max_s:g} s calm stretch for this speaker; using {cands[0]['dur']} s "
                    "(usable, but a longer calm line from another take clones better)")
    best = cands[0]
    if best["level_vs_take_db"] > 4 or best["loudness_spread_db"] > 6:
        warn.append("even the calmest stretch is loud or uneven (shouting/crying?): listen before using it, or cut it "
                    "from a calmer take")
    if "spans" in mode:
        warn.append("cut on speech spans, not words (install faster-whisper for word boundaries); listen to the edges")
    a, b = best["start"], best["end"]
    if within:  # never let the edge padding reach outside the speaker's time range
        mid = (float(ws[best["i"]]["s"]) + float(ws[best["i"]]["e"])) / 2
        for lo, hi in within:
            if float(lo) <= mid <= float(hi):
                a, b = max(a, float(lo)), min(b, float(hi))
                break
    af = ["highpass=f=70", "afftdn=nr=10:nf=-45"] if denoise else []   # raw by default: denoise made it worse
    L = b - a
    af += [f"loudnorm=I={loudness}:TP=-1.5:LRA=11", "aresample=48000",
           "afade=t=in:d=0.015", f"afade=t=out:st={max(0.0, L - 0.015):.3f}:d=0.015"]
    out.parent.mkdir(parents=True, exist_ok=True)
    media.ffmpeg("-ss", f"{a:.3f}", "-t", f"{L:.3f}", "-i", str(video), "-vn", "-ac", "1", "-af", ",".join(af),
                 "-ar", "48000", "-c:a", "pcm_s16le", str(out))
    txt = " ".join(str(ws[k].get("w", "")).strip() for k in range(best["i"], best["j"] + 1)).strip()
    clean = lambda c: {k: v for k, v in c.items() if k not in ("i", "j")}  # noqa: E731
    return _pad_min(video, {"out": str(out.resolve()), "start": a, "end": b, "duration_s": round(media.duration(out), 3),
            "text": txt, "words_from": mode, **{k: best[k] for k in ("score", "loudness_spread_db",
                                                                     "level_vs_take_db", "speech_ratio")},
            "alternatives": [clean(c) for c in _distinct(cands[1:], best)[:3]], "warnings": warn,
            "audio": "denoised (afftdn)" if denoise else "raw (no denoise)",
            "use": "bind this wav as the same voice slot (e.g. the first audio ref) in every take of this character"})


def _pad_min(video, r, min_out=MIN_OUT_S):
    """Kie rejects reference audio under 2 s: pad a short clip at both ends with the take's own room tone."""
    import shutil, tempfile
    from . import roomtone
    out = pathlib.Path(r["out"])
    d = media.duration(out)
    if d >= min_out:
        return r
    need = min_out - d + 0.05
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="ds-vcpad-"))
    try:
        tone = tmp / "tone.wav"
        roomtone.make(video, tone, max(0.5, need))
        half = need / 2
        fc = (f"[1:a]aformat=sample_fmts=s16:channel_layouts=mono,aresample=48000,asplit[t1][t2];"
              f"[t1]atrim=0:{half:.3f},asetpts=PTS-STARTPTS[a];[t2]atrim=0:{need - half:.3f},asetpts=PTS-STARTPTS[c];"
              f"[0:a]aformat=sample_fmts=s16:channel_layouts=mono,aresample=48000[b];[a][b][c]concat=n=3:v=0:a=1[o]")
        padded = tmp / "padded.wav"
        media.ffmpeg("-i", str(out), "-i", str(tone), "-filter_complex", fc, "-map", "[o]", "-ac", "1", "-ar", "48000",
                     "-c:a", "pcm_s16le", str(padded))
        shutil.copyfile(padded, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    r = dict(r)
    r["speech_s"] = round(d, 3)
    r["duration_s"] = round(media.duration(out), 3)
    r["padded"] = f"{d:.2f} s of speech padded with the take's own room tone to {r['duration_s']:.2f} s (Kie needs >= 2 s)"
    r.setdefault("warnings", []).append("short voice ref: a longer calm line from another take clones better")
    return r
