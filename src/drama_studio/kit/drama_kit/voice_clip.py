"""Voice clip: a clean 6-9 s voice reference for ONE character, cut from a rendered take.

Bind the same clip in the same voice slot of every later take (e.g. always the first audio ref) so the character
keeps one voice across the ad. Rules it follows:
- calm speech only: a shouted or crying line clones as a shouting/crying voice on every later line. Calm = low
  loudness spread between words and nothing far above the take's typical speech level.
- contiguous lines of one speaker, cut on word boundaries (never mid-word, never another character's words).
- 6-9 s by default (shorter clones worse, longer gains little); light denoise (high-pass + afftdn), loudness
  normalised, 15 ms fades, mono 48 kHz wav.

Pick the speaker with `text` (their line(s) from the script: matched onto the words) and/or `within` ([[s, e]] time
ranges where they talk). Without either, the whole take is used (fine for a one-person take).

pick(words, ...)                      -> the best window + alternatives
extract(video, out, words=..., ...)   -> wav + report
"""
import difflib, json, pathlib, re, statistics
from . import media
from .roomtone import _pcm, _rms_db

SR = 16000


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
    if within:
        for i, w in enumerate(ws):
            mid = (float(w["s"]) + float(w["e"])) / 2
            if any(float(a) <= mid <= float(b) for a, b in within):
                keep[i] = True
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
            if len(dbs) < 2:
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


def extract(video, out, words=None, words_path=None, text=None, within=None, min_s=6.0, max_s=9.0,
            denoise=True, loudness=-16.0, model="small.en"):
    video, out = pathlib.Path(video), pathlib.Path(out)
    if not media.has_audio(video):
        raise ValueError(f"{video.name} has no audio")
    ws, mode = load_words(words, words_path, video, model)
    ws = sorted([w for w in ws if float(w.get("e", 0)) > float(w.get("s", 0))], key=lambda w: float(w["s"]))
    if not ws:
        raise ValueError("no words/speech found in the take")
    x = _pcm(video, SR)
    word_db = [_rms_db(x[int(float(w["s"]) * SR):max(int(float(w["s"]) * SR) + 1, int(float(w["e"]) * SR))]) for w in ws]
    keep = _speaker_mask(ws, text, within)
    if not any(keep):
        raise ValueError("none of the words match text/within: check the line text or the time ranges")
    take_db = statistics.median([d for d in word_db if d > -60] or [-30.0])
    cands = pick(ws, word_db, min_s, max_s, keep, take_db=take_db)
    warn = []
    if not cands:
        # fallback: the longest calm stretch available (still usable, lower confidence)
        cands = pick(ws, word_db, 2.5, max_s, keep, take_db=take_db)
        longish = [c for c in cands if c["dur"] >= 4.0]   # calmest of the 4 s+ stretches, else the longest
        cands = sorted(longish, key=lambda c: c["score"]) if longish else sorted(cands, key=lambda c: -c["dur"])
        if not cands:
            raise ValueError("no stretch of this speaker reaches 2.5 s without a long pause: pass a different take, "
                             "or wider within ranges")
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
    af = ["highpass=f=70"]
    if denoise:
        af.append("afftdn=nr=10:nf=-45")
    L = b - a
    af += [f"loudnorm=I={loudness}:TP=-1.5:LRA=11", "aresample=48000",
           "afade=t=in:d=0.015", f"afade=t=out:st={max(0.0, L - 0.015):.3f}:d=0.015"]
    out.parent.mkdir(parents=True, exist_ok=True)
    media.ffmpeg("-ss", f"{a:.3f}", "-t", f"{L:.3f}", "-i", str(video), "-vn", "-ac", "1", "-af", ",".join(af),
                 "-ar", "48000", "-c:a", "pcm_s16le", str(out))
    txt = " ".join(str(ws[k].get("w", "")).strip() for k in range(best["i"], best["j"] + 1)).strip()
    clean = lambda c: {k: v for k, v in c.items() if k not in ("i", "j")}  # noqa: E731
    return {"out": str(out.resolve()), "start": a, "end": b, "duration_s": round(media.duration(out), 3),
            "text": txt, "words_from": mode, **{k: best[k] for k in ("score", "loudness_spread_db",
                                                                     "level_vs_take_db", "speech_ratio")},
            "alternatives": [clean(c) for c in _distinct(cands[1:], best)[:3]], "warnings": warn,
            "use": "bind this wav as the same voice slot (e.g. the first audio ref) in every take of this character"}
