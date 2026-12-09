"""Final check: one command before posting. Prints a PASS / WARN / FAIL line per check.

  format     size (1080x1920 for posting), 9:16, fps (24+; 30 is safest on phones), audio present
  duration   length (WARN over 3 min)
  loudness   integrated -14 LUFS (+-1 PASS, +-2 WARN, else FAIL), true peak <= -1 dBTP
  black      black frames (blackdetect)
  frozen     truly static picture >= 0.5 s (freezedetect): FAIL with a cut log unless the clip is a planned still
             (a frozen last frame padded over silence to "finish" a line is never the fix)
             (hold: true, an image clip, a card or a cover insert), WARN without a log
  flash      1-3 frame stray flashes left at cuts (deflash detector) -> FAIL, run deflash
  dropouts   digital-silence gaps in the audio -> WARN, run roomtone
  captions   with cues: every cue inside the video (no minimum length), the caption lane inside the safe zone
             (y 0.15-0.80 of the height; app buttons cover the bottom and right)
  sync       with edit=<clean.mp4 made by cut>: the sync_check summary
  clipped    with edit= and word times per take (<take>.words.json from the words tool): a word cut off at a
             clip's out or in point (FAIL when the sound is still loud at the cut, WARN when it is quiet: listen)
  lead_air   0.35 s+ (WARN) / 0.6 s+ (FAIL) of quiet before the first word, unless a loud open carries it
  dead_air   a line ends, hard cut, then 1.4 s+ with no words and nothing under it (no music / sound effect):
             FAIL from 1.6 s, WARN below or when it is only a little quieter than the voices. A clip marked
             "hold": true in the EDL is a planned silent beat and is skipped.
  captions   with cues + words: how much of the speech the captions cover (stale cues for another version?);
             with cues + script: script lines that never appear in the captions
  script     with script + words: script lines not heard on the video (dropped?) and missing content words
             (whisper can mishear: listen at the time given); runtime vs what the script's lines need;
             brand=<name>: the brand heard as often as the script says it (WARN: listen for a misheard brand)
  blip       with word times + cuts: a < 250 ms voiced burst within 0.4 s of a cut that is no word = a stray
             syllable from the neighbouring take (FAIL; WARN when several bursts sit together, like a laugh)
  hiss       with word times: a clip whose noise between words sits 12+ dB over the others, or a hiss-band (>6 kHz)
             floor jump of 10+ dB between adjacent dialogue clips (WARN: a denoised or boosted take)
  line_loudness  with word times: lines spread more than ~4 dB (WARN: level the clips)
  caption_sync   with cues + word times: cue start vs the word onset (measured on the audio after a pause):
             FAIL > 250 ms, WARN > 120 ms; inside running speech WARN > 250 ms only
Not a defect, never flagged: a character glancing at or talking to the lens.
Word times come from words=<words.json of this video>, else from each take's <take>.words.json mapped through the
cut log (edit=). Every flagged item carries the time on the video (seconds).

check(video, cues=None, caption_y=None, edit=None, script=None, words=None) -> {"verdict", "lines", "checks"}
Still look at it yourself: the review guide (frames, transcript vs script) catches what numbers can't.
"""
import difflib, json, pathlib, re
from . import media, deflash, roomtone

LUFS = -14.0
DEAD_WARN, DEAD_FAIL = 1.4, 1.6     # seconds of near-silence after a hard cut
LEAD_WARN, LEAD_FAIL = 0.35, 0.6   # s of quiet before the first word (hook dead space)
LOUD_DB = -32.0                     # source level that counts as "still sounding" at a cut
MAX_ITEMS = 8                       # flagged items listed per check
STOP = set("""a an the and or but so if then than that this these those there here it its is are was were be been am
do does did dont not no yes yeah oh okay ok of in on at to for from with by up out off over just what whats who how why
when where which you your youre i me my we our us he him his she her they them their have has had will would could
should can cant one get got go going im ill thats well hm hmm uh um like really very all some any too also""".split())


def _status(rows, name, status, detail, t=None):
    row = {"check": name, "status": status, "detail": detail}
    if t is not None:
        row["t"] = round(float(t), 2)
    rows.append(row)


# ---------------------------------------------------------------- word times, cut log, script
def _words_file(p):
    try:
        d = json.loads(pathlib.Path(p).read_text())
    except (OSError, ValueError):
        return None
    ws = d.get("words", []) if isinstance(d, dict) else d
    out = []
    for w in ws or []:
        try:
            s, e = float(w.get("s", w.get("start"))), float(w.get("e", w.get("end")))
        except (TypeError, ValueError):
            continue
        if str(w.get("w", w.get("word", ""))).strip() and 0 <= e - s < 2.0:    # 2 s+ 'words' are whisper junk
            out.append({"w": str(w.get("w", w.get("word"))).strip(), "s": s, "e": e})
    return out


def _take_words(src):
    """Word times of a take: <take>.words.json (the words tool's default) or <take>.mp4.words.json."""
    src = pathlib.Path(src)
    for p in (src.with_suffix(".words.json"), src.parent / (src.name + ".words.json")):
        if p.is_file():
            return _words_file(p)
    return None


def _log(edit):
    p = pathlib.Path(str(edit) + ".log.json")
    try:
        return json.loads(p.read_text()).get("main") or None
    except (OSError, ValueError):
        return None


def _timeline_words(log):
    """Each take's words mapped onto the cut's timeline through the cut log. (words, segments without words)."""
    out, missing = [], []
    for m in log:
        if m.get("mute"):
            continue
        ws = _take_words(m["src"])
        if ws is None:
            missing.append(m.get("id") or pathlib.Path(m["src"]).name)
            continue
        a, b, t0 = float(m["in"]), float(m["out"]), float(m["start"])
        for w in ws:
            mid = (w["s"] + w["e"]) / 2
            if a <= mid <= b:
                out.append({"w": w["w"], "s": round(t0 + max(w["s"], a) - a, 3), "e": round(t0 + min(w["e"], b) - a, 3)})
    return sorted(out, key=lambda w: w["s"]), missing


def _toks(text):
    t = re.sub(r"\[.*?\]|\(.*?\)", " ", str(text).lower().replace("’", "'"))
    return [w.replace("'", "") for w in re.findall(r"[a-z0-9']+", t) if w.replace("'", "")]


def _script_lines(script):
    """Spoken lines of a script (text or path), in order: [(speaker, text)]."""
    from .scriptfmt import parse_script
    s = str(script)
    if "\n" not in s and len(s) < 400 and pathlib.Path(s).expanduser().is_file():
        s = pathlib.Path(s).expanduser().read_text(encoding="utf-8", errors="ignore")
    out = []
    for b in parse_script(s)[1]:
        for it in b["items"]:
            if it["kind"] in ("say", "vo"):
                out.append((it.get("speaker") or "VO", it["text"]))
    return out


def _lvl(src, a, b):
    """Loudest 20 ms frame (dBFS) of src between a and b seconds."""
    if b <= a:
        return -120.0
    db = roomtone.frame_db(roomtone._pcm(src, start=max(0.0, a), dur=b - max(0.0, a)))
    return max(db) if db else -120.0


# ---------------------------------------------------------------- the mechanical edit checks
def _clipped(rows, log):
    """A word straddling a clip's out (tail cut) or in (head cut) in its own take. Skipped where the next clip
    continues the same take from the same point (a picture cut over continuous sound)."""
    n = 0
    for k, m in enumerate(log):
        if m.get("mute"):
            continue
        ws = _take_words(m["src"])
        if not ws:
            continue
        a, b = float(m["in"]), float(m["out"])
        nxt = log[k + 1] if k + 1 < len(log) else None
        prv = log[k - 1] if k else None
        cont_next = nxt and nxt["src"] == m["src"] and abs(float(nxt["in"]) - b) < 0.05
        cont_prev = prv and prv["src"] == m["src"] and abs(float(prv["out"]) - a) < 0.05
        name = m.get("id") or pathlib.Path(m["src"]).name
        if not cont_next:
            last = next((w for w in reversed(ws) if a <= (w["s"] + w["e"]) / 2 <= b), None)
            if last and last["e"] <= b + 0.02 and b - last["e"] < 0.12:
                _status(rows, "clipped", "WARN",
                        f"[{name}] '{last['w']}' ends {max(0.0, b - last['e']):.2f}s before the clip's out {b:.2f}s: the "
                        "line ends on the cut and sounds cut off. Move the out ~0.25 s later if the take has it; if the "
                        "take ends on the word, let the next clip start under it or re-render with a beat after the "
                        "line (never a frozen frame over silence)", float(m["end"]))
                n += 1
            w = next((w for w in ws if w["s"] < b - 0.05 and w["e"] > b + 0.02), None)
            if w:
                loud = _lvl(m["src"], b - 0.03, b) > LOUD_DB and _lvl(m["src"], b, b + 0.12) > LOUD_DB
                _status(rows, "clipped", "FAIL" if loud else "WARN",
                        f"[{name}] '{w['w']}' ({w['s']:.2f}-{w['e']:.2f}s in the take) is cut off at the clip's out "
                        f"{b:.2f}s" + ("" if loud else " (quiet at the cut: listen)") + ": move the out after the word",
                        float(m["end"]))
                n += 1
        if not cont_prev:
            w = next((w for w in ws if w["s"] < a - 0.02 and w["e"] - a > 0.08), None)
            if w:
                loud = _lvl(m["src"], a - 0.1, a) > LOUD_DB and _lvl(m["src"], a, a + 0.05) > LOUD_DB
                _status(rows, "clipped", "FAIL" if loud else "WARN",
                        f"[{name}] '{w['w']}' ({w['s']:.2f}-{w['e']:.2f}s in the take) starts before the clip's in "
                        f"{a:.2f}s (head cut)" + ("" if loud else " (quiet at the cut: listen)")
                        + ": move the in before the word", float(m["start"]))
                n += 1
    return n


def _cut_points(log, cut_times):
    if log:
        return [float(m["end"]) for m in log[:-1]], [(float(m["start"]), float(m["end"])) for m in log if m.get("hold")]
    pts = []
    for c in sorted(cut_times or []):
        if not pts or c - pts[-1] > 0.2:
            pts.append(c)
    return pts, []


def _dead_air(rows, video, words, cuts, holds):
    """A line ends, hard cut, then >= 1.4 s with no words and nothing carrying the pause (music/SFX). The level under
    the pause is compared with the voices: <= 24 dB under = nothing carries it."""
    if not words or not cuts:
        return []
    x = roomtone._pcm(video)
    db = roomtone.frame_db(x)
    fr = roomtone.FRAME
    if not db:
        return []
    wl = sorted(max(db[int(w["s"] / fr):max(int(w["e"] / fr), int(w["s"] / fr) + 1)] or [-120.0]) for w in words)
    ref = wl[len(wl) // 2] if wl else -20.0
    found = []
    for c in cuts:
        nxt = next((w for w in words if w["s"] >= c - 0.05), None)
        prv = [w for w in words if w["e"] <= c + 0.05]
        if nxt is None or not prv:
            continue
        gap = nxt["s"] - c
        if gap < DEAD_WARN or c - prv[-1]["e"] > 0.5:
            continue
        if any(a <= c + 0.2 and nxt["s"] - 0.2 <= b for a, b in holds):
            continue
        seg = sorted(db[int((c + 0.1) / fr):int(nxt["s"] / fr)])
        if not seg:
            continue
        bed = seg[len(seg) // 2] - ref
        if bed > -22:
            continue                                           # music / a sound effect carries the pause
        found.append(round(gap, 2))
        _status(rows, "dead_air", "FAIL" if gap >= DEAD_FAIL and bed <= -24 else "WARN",
                f"{gap:.1f}s of near-silence ({bed:.0f} dB under the voices) after the hard cut at {c:.2f}s, right "
                f"after '{prv[-1]['w']}': trim it, lay music/a sound under it, or mark the clip \"hold\": true", c)
    return found


def _lead_air(rows, video, words, holds):
    """Quiet before the first spoken word: >= 0.35 s WARN, >= 0.6 s FAIL, unless something loud opens the video (a
    slam, a scream, a music hit within 8 dB of the voices) or the opening clip is a planned hold. A hook that opens on
    0.7 s of room tone reads as dead space."""
    if not words:
        return None
    t = words[0]["s"]
    if t < LEAD_WARN or any(a <= 0.05 and t - 0.1 <= b for a, b in holds):
        return None
    db = roomtone.frame_db(roomtone._pcm(video))
    fr = roomtone.FRAME
    if not db:
        return None
    wl = sorted(max(db[int(w["s"] / fr):max(int(w["e"] / fr), int(w["s"] / fr) + 1)] or [-120.0]) for w in words)
    ref = wl[len(wl) // 2]
    head = db[:max(1, int(t / fr))]
    if max(head) - ref > -8:
        return None
    _status(rows, "lead_air", "FAIL" if t >= LEAD_FAIL else "WARN",
            f"{t:.2f}s of quiet before the first word '{words[0]['w']}': start on the line or on a hit, or mark the "
            "opening clip \"hold\": true", 0.0)
    return round(t, 2)


def _captions_vs(rows, cl, words, lines):
    st = lambda c: float(c.get("at", c.get("start", 0)))  # noqa: E731
    if words:
        mids = [((w["s"] + w["e"]) / 2, w) for w in words]
        miss = [w for m, w in mids if not any(st(c) - 0.3 <= m <= float(c.get("end", 0)) + 0.3 for c in cl)]
        cov = 1 - len(miss) / max(1, len(mids))
        if cov < 0.85:
            _status(rows, "captions_cover", "WARN", f"captions cover {cov:.0%} of the speech (stale cues for another "
                    f"version?); first uncaptioned words: " + ", ".join(f"'{w['w']}' {w['s']:.2f}s" for w in miss[:5]),
                    miss[0]["s"])
        else:
            _status(rows, "captions_cover", "PASS", f"captions cover {cov:.0%} of the speech")
    if lines:
        cap = [t for c in cl for t in _toks(c.get("text", ""))]
        sm_tokens, owner = [], []
        for i, (_, txt) in enumerate(lines):
            tk = _toks(txt)
            sm_tokens += tk
            owner += [i] * len(tk)
        hit = [False] * len(sm_tokens)
        for blk in difflib.SequenceMatcher(None, sm_tokens, cap, autojunk=False).get_matching_blocks():
            for j in range(blk.size):
                hit[blk.a + j] = True
        missing = []
        for i, (who, txt) in enumerate(lines):
            idx = [k for k, o in enumerate(owner) if o == i]
            if idx and sum(hit[k] for k in idx) / len(idx) < 0.5:
                missing.append(f"{who}: '{txt[:40]}{'...' if len(txt) > 40 else ''}'")
        if missing:
            _status(rows, "captions_script", "WARN", f"{len(missing)} script line(s) not in the captions (cut on "
                    f"purpose? else re-make the cues): " + "; ".join(missing[:5]))
        else:
            _status(rows, "captions_script", "PASS", f"every script line ({len(lines)}) is in the captions")


def _script_vs(rows, words, lines, dur):
    need = sum(len(_toks(t)) / 2.5 + 0.4 for _, t in lines)
    if lines:
        if dur < 0.7 * need:
            _status(rows, "script_length", "WARN", f"{dur:.1f}s video but the script's lines need ~{need:.0f}s: lines "
                    "dropped or rushed?")
        elif dur > 1.8 * need + 8:
            _status(rows, "script_length", "WARN", f"{dur:.1f}s video for ~{need:.0f}s of lines: long pauses or slow "
                    "cuts? (fine for a montage or held reactions)")
        else:
            _status(rows, "script_length", "PASS", f"{dur:.1f}s video, the lines need ~{need:.0f}s")
    if not (words and lines):
        return
    S, owner = [], []
    for i, (_, txt) in enumerate(lines):
        tk = _toks(txt)
        S += tk
        owner += [i] * len(tk)
    H, hidx = [], []
    for k, w in enumerate(words):
        for t in _toks(w["w"]):
            H.append(t)
            hidx.append(k)
    if not S or not H:
        return
    pos: list = [None] * len(S)
    for blk in difflib.SequenceMatcher(None, S, H, autojunk=False).get_matching_blocks():
        for j in range(blk.size):
            pos[blk.a + j] = blk.b + j
    matters = lambda w: w not in STOP and len(w) > 2  # noqa: E731
    dropped, n_flag = [], 0
    for i, (who, txt) in enumerate(lines):
        idx = [k for k, o in enumerate(owner) if o == i]
        if not idx:
            continue
        before = next((pos[k] for k in range(idx[0] - 1, -1, -1) if pos[k] is not None), None)
        t_at = words[hidx[before]]["e"] if before is not None else 0.0
        if sum(pos[k] is not None for k in idx) / len(idx) < 0.5:
            dropped.append((who, txt, t_at))
            continue
        miss = [S[k] for k in idx if pos[k] is None and matters(S[k])]
        if miss and n_flag < MAX_ITEMS:
            first = next(k for k in idx if pos[k] is None and matters(S[k]))
            prv = next((pos[k] for k in range(first - 1, -1, -1) if pos[k] is not None), None)
            t = words[hidx[prv]]["e"] if prv is not None else t_at
            _status(rows, "script_words", "WARN", f"{who}: '{txt[:50]}{'...' if len(txt) > 50 else ''}': "
                    f"{', '.join(repr(m) for m in miss[:4])} not heard (misheard or dropped: listen)", t)
            n_flag += 1
    if len(dropped) > 3:                                   # many lines: one row, not a flood
        _status(rows, "script_lines", "WARN", f"{len(dropped)} script lines not heard on the video (cut on purpose? "
                f"else dropped lines), first at {dropped[0][2]:.2f}s: " + "; ".join(
                    f"{w}: '{x[:30]}{'...' if len(x) > 30 else ''}'" for w, x, _ in dropped[:4]), dropped[0][2])
    else:
        for who, txt, t in dropped:
            _status(rows, "script_lines", "WARN", f"line not heard on the video (cut on purpose? else a dropped "
                    f"line): {who}: '{txt[:60]}{'...' if len(txt) > 60 else ''}'", t)
    if not dropped and not n_flag:
        _status(rows, "script_words", "PASS", f"every script line heard ({len(lines)} lines)")



# ---------------------------------------------------------------- audio checks on the cut (10 ms envelopes, no numpy)
HOP = 0.01
BLIP_MAX, BLIP_WIN = 0.25, 0.4       # a voiced burst shorter than this, within +-this of a cut
CAP_WARN, CAP_FAIL = 0.12, 0.25      # |caption start - word onset| (s)
HISS_JUMP = 10.0                     # >6 kHz floor step between adjacent dialogue clips (dB)
HISS_FLOOR = 12.0                    # a clip's pause floor this far over the cut's median floor (dB)
LINE_SPREAD = 4.0                    # p90-p10 of per-line loudness across the lines (dB)
FREEZE_MIN = 0.5                     # s of truly static picture (a 0.7 s freeze-frame "hold" on silence slipped past 0.8)


def _pcm_af(src, af=None, sr=16000):
    import array
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", str(sr)]
    cmd += (["-af", af] if af else []) + ["-f", "s16le", "-"]
    r = media.run(cmd)
    a = array.array("h")
    a.frombytes((r.stdout or b"")[: len(r.stdout or b"") // 2 * 2])
    return a


def _env(x, sr=16000, hop=HOP):
    n = int(sr * hop)
    return [roomtone._rms_db(x[i:i + n]) for i in range(0, len(x) - n + 1, n)]


def _pct(v, q):
    v = sorted(v)
    if not v:
        return None
    k = (len(v) - 1) * q / 100.0
    f = int(k)
    return v[f] + (v[min(f + 1, len(v) - 1)] - v[f]) * (k - f)


def _speech_mask(words, n, pad=0.04):
    m = [False] * n
    for w in words:
        for i in range(max(0, int((w["s"] - pad) / HOP)), min(n, int((w["e"] + pad) / HOP) + 1)):
            m[i] = True
    return m


def _speech_ref(env, words):
    lv = [max(env[int(w["s"] / HOP):max(int(w["e"] / HOP), int(w["s"] / HOP) + 1)] or [-120.0]) for w in words]
    return _pct(lv, 50) if lv else -20.0


def _periodicity(x, sr=16000):
    """Max normalised autocorrelation at pitch lags 70-400 Hz: a voiced sound ~0.8-0.9, noise/rumble ~0.3."""
    n = len(x)
    lo, hi = sr // 400, sr // 70
    if n < hi + 8:
        return 0.0
    m = sum(x) / n
    y = [v - m for v in x]
    e0 = sum(v * v for v in y)
    if e0 <= 0:
        return 0.0
    best = 0.0
    for lag in range(lo, hi + 1):
        c = sum(y[i] * y[i + lag] for i in range(n - lag))
        best = max(best, c / e0 * n / (n - lag))
    return min(1.0, best)


def _blips(rows, video, words, cuts):
    """A short (< 250 ms) voiced burst within +-0.4 s of a cut that is not a transcribed word: a stray syllable or
    mouth sound from the neighbouring take = FAIL (several bursts close together, like a laugh or breath = WARN)."""
    if not words or not cuts:
        return []
    x = _pcm_af(video)
    bb = _env(x)
    vb = _env(_pcm_af(video, "highpass=f=80,lowpass=f=3400"))
    n = min(len(bb), len(vb))
    if n < 40:
        return []
    sp = _speech_mask(words, n)
    sp_wide = _speech_mask(words, n, pad=0.1)
    ref = _speech_ref(bb, words)
    found = []
    for c in cuts:
        a, b = max(0, int((c - BLIP_WIN - 0.1) / HOP)), min(n, int((c + BLIP_WIN + 0.1) / HOP))
        if b - a < 20:
            continue
        bg = [vb[i] for i in range(a, b) if vb[i] > -90 and not sp[i]]
        floor = _pct(bg if len(bg) >= 10 else vb[a:b], 30)
        thr = max(floor + 10, ref - 35)
        k = a
        while k < b:
            if vb[k] <= thr:
                k += 1
                continue
            j = k
            while j < b and (vb[j] > thr or (j + 2 < b and (vb[j + 1] > thr or vb[j + 2] > thr))):
                j += 1
            s0, e0, k = k, j, j
            t0, t1 = s0 * HOP, e0 * HOP
            if not (c - BLIP_WIN <= t0 <= c + BLIP_WIN) or not 0.02 <= t1 - t0 < BLIP_MAX or s0 < 8 or e0 + 10 > n:
                continue
            peak = max(bb[s0:e0])
            around = max(max(bb[s0 - 8:s0]), max(bb[e0:e0 + 8]))
            pv = sum(10 ** (v / 10) for v in vb[s0:e0]) / max(1e-12, sum(10 ** (v / 10) for v in bb[s0:e0]))
            if peak - around < 15 or peak < ref - 30 or pv < 0.5:
                continue
            if any(bb[e0 + q] >= peak - 15 for q in range(10)):
                continue                                     # no quiet after it: the start of a real word
            if any(w["s"] - 0.03 < t1 + 0.1 and w["e"] + 0.03 > t0 for w in words):
                continue                                     # a transcribed word
            if _periodicity(x[int(t0 * 16000):int(t1 * 16000)]) < 0.6:
                continue                                     # not pitched: a click/clatter, not a voice
            near = sum(1 for i in range(max(0, s0 - 60), min(n, e0 + 60))
                       if not (s0 - 3 <= i < e0 + 3) and not sp_wide[i] and vb[i] > thr)
            rep = near >= 4
            found.append(round(t0, 2))
            if len(found) <= MAX_ITEMS:
                _status(rows, "blip", "WARN" if rep else "FAIL",
                        f"{(t1 - t0) * 1000:.0f} ms voiced burst {t0:.2f}-{t1:.2f}s, {t0 - c:+.2f}s from the cut at "
                        f"{c:.2f}s, no word heard there: " + ("more bursts close by (a laugh/breath? listen)" if rep
                                                             else "a stray syllable from the next/previous take; move "
                                                                  "the in/out past it"), t0)
    return found


def _segments(log, cuts, dur):
    if log:
        return [(float(m["start"]), float(m["end"]), str(m.get("id") or k)) for k, m in enumerate(log)]
    e = [0.0] + list(cuts) + [dur]
    return [(a, b, f"shot@{a:.2f}") for a, b in zip(e, e[1:]) if b - a > 0.05]


def _hiss(rows, video, words, segs):
    """Noise between words per clip: a clip whose pause floor sits far over the cut's median, or a >6 kHz (hiss band)
    floor that jumps between two adjacent dialogue clips = WARN (a denoised or boosted take; listen)."""
    if not words or len(segs) < 2:
        return []
    bb = _env(_pcm_af(video))
    hf = _env(_pcm_af(video, "highpass=f=6000", 32000), 32000)
    n = min(len(bb), len(hf))
    sp = _speech_mask(words, n)
    info = []
    for a, b, sid in segs:
        i0, i1 = int(a / HOP) + 5, min(n, int(b / HOP) - 5)
        ws = [w for w in words if a - 0.02 <= (w["s"] + w["e"]) / 2 < b]
        r = {"id": sid, "a": a, "b": b, "words": len(ws), "floor": None, "hf": None}
        if i1 - i0 < 20 or len(ws) < 2:
            info.append(r)
            continue
        spk = _pct([bb[i] for i in range(i0, i1) if sp[i]], 90)
        quiet = [i for i in range(i0, i1) if not sp[i]]
        pz = [i for i in quiet if ws[0]["s"] - 0.3 <= i * HOP <= ws[-1]["e"] + 0.3]
        if len(pz) >= 10:
            r["floor"] = _pct([bb[i] for i in pz], 20)
            if spk is not None and spk - r["floor"] < 6:
                r["floor"] = None                            # 'pauses' as loud as the words are not pauses
        hq = [i for i in quiet if spk is None or bb[i] <= spk - 10]
        if len(hq) >= 15:
            r["hf"] = _pct([hf[i] for i in hq], 20)
        info.append(r)
    fl = [r["floor"] for r in info if r["floor"] is not None]
    med = _pct(fl, 50) if len(fl) >= 2 else None
    out = []
    for r in info:
        if med is not None and r["floor"] is not None and r["floor"] - med >= HISS_FLOOR:
            out.append(round(r["a"], 2))
            _status(rows, "hiss", "WARN", f"[{r['id']}] noise between words {r['floor'] - med:+.0f} dB over the "
                    f"cut's median ({r['a']:.2f}-{r['b']:.2f}s): listen for hiss/static (a boosted or denoised "
                    "take? use the raw take, never denoise)", r["a"])
    for p_, q in zip(info, info[1:]):
        if p_["hf"] is None or q["hf"] is None or abs(q["a"] - p_["b"]) > 0.05 or not (p_["words"] and q["words"]):
            continue
        d = q["hf"] - p_["hf"]
        if abs(d) >= HISS_JUMP:
            loud = q if d > 0 else p_
            out.append(round(q["a"], 2))
            _status(rows, "hiss", "WARN", f"[{p_['id']}->{q['id']}] hiss band (>6 kHz) floor {'jumps' if d > 0 else 'drops'} "
                    f"{abs(d):.0f} dB at the cut: listen to [{loud['id']}] {loud['a']:.2f}-{loud['b']:.2f}s for "
                    "static (raw takes match better than denoised ones)", q["a"])
    return out


def _onset(env, ws, prev_e):
    """Measured start of a word that follows a pause: the first 10 ms frame >= 12 dB over the pause floor that stays
    up, searched from 0.3 s before to 0.5 s after the transcriber's start. None when there is no clear rise."""
    lo = max(prev_e + 0.02, ws - 0.3) if prev_e is not None else ws - 0.3
    pa, pb = int(max(0.0, (prev_e + 0.02) if prev_e is not None else ws - 0.4) / HOP), int(max(0.0, lo) / HOP)
    pause = env[pa:max(pb, pa + 1)]
    if len(pause) < 3:
        return None
    floor = _pct(pause, 50)
    for i in range(int(max(0.0, lo) / HOP), min(len(env) - 3, int((ws + 0.5) / HOP))):
        if env[i] >= floor + 12 and env[i + 1] >= floor + 9 and env[i + 2] >= floor + 9:
            return i * HOP
    return None


def _caption_sync(rows, video, cl, words):
    """Each cue's start vs the start of its first word on the cut (early = negative). After a pause the word onset is
    measured on the audio (transcriber starts run 0.1-0.4 s off): FAIL > 250 ms, WARN > 120 ms. Inside running
    speech only the transcriber's boundary exists (+-250 ms noise): WARN > 250 ms, never FAIL."""
    if not cl or not words:
        return
    env = _env(_pcm_af(video))
    C, cue_of, first = [], [], {}
    for i, c in enumerate(cl):
        t = _toks(c.get("text", ""))
        if t:
            first[len(C)] = i
        C += t
        cue_of += [i] * len(t)
    H, hidx = [], []
    for k, w in enumerate(words):
        for t in _toks(w["w"]):
            H.append(t)
            hidx.append(k)
    if not C or not H:
        return
    pos = {}
    for blk in difflib.SequenceMatcher(None, C, H, autojunk=False).get_matching_blocks():
        for j in range(blk.size):
            pos[blk.a + j] = hidx[blk.b + j]
    n_bad, measured, checked = 0, 0, 0
    for ci, cue_i in first.items():
        k = pos.get(ci)
        if k is None:
            continue
        w = words[k]
        if pos.get(ci - 1) == k:
            continue                                         # the cue starts mid-word: nothing to compare
        prev_e = words[k - 1]["e"] if k else None
        after_pause = prev_e is None or w["s"] - prev_e >= 0.15
        on = _onset(env, w["s"], prev_e) if after_pause else None
        ref = on if on is not None else w["s"]
        at = float(cl[cue_i].get("at", cl[cue_i].get("start", 0)))
        d = at - ref
        checked += 1
        measured += on is not None
        st = ("FAIL" if abs(d) > CAP_FAIL else "WARN" if abs(d) > CAP_WARN else None) if on is not None else \
             ("WARN" if abs(d) > CAP_FAIL else None)
        if st:
            n_bad += 1
            if n_bad <= MAX_ITEMS:
                _status(rows, "caption_sync", st, f"'{cl[cue_i].get('text', '')[:30]}' shows {abs(d) * 1000:.0f} ms "
                        f"{'early' if d < 0 else 'late'} (cue {at:.2f}s, word {'onset measured' if on is not None else 'starts'} "
                        f"{ref:.2f}s): re-time it (captions align=true) or move the cue", at)
    if checked and not n_bad:
        _status(rows, "caption_sync", "PASS", f"{checked} cue starts within {CAP_WARN * 1000:.0f} ms of the speech "
                f"({measured} measured on the audio)")


def _line_loudness(rows, video, words):
    """Per spoken line (words joined over gaps < 0.35 s): the loud end (p90) of its 10 ms levels. Lines spread over
    more than ~4 dB (p10..p90 across the lines) = WARN with the loudest and quietest lines."""
    if not words:
        return None
    env = _env(_pcm_af(video))
    lines, cur = [], []
    for w in words:
        if cur and w["s"] - cur[-1]["e"] > 0.35:
            lines.append(cur)
            cur = []
        cur.append(w)
    if cur:
        lines.append(cur)
    vals = []
    for ln in lines:
        a, b = ln[0]["s"], ln[-1]["e"]
        if b - a < 0.3:
            continue
        v = [x for x in env[int(a / HOP):int(b / HOP) + 1] if x > -70]
        if v:
            vals.append((_pct(v, 90), a, " ".join(w["w"] for w in ln)))
    if len(vals) < 4:
        return None
    p = [v[0] for v in vals]
    lo, hi = _pct(p, 10), _pct(p, 90)
    if hi - lo > LINE_SPREAD:
        srt = sorted(vals)
        fmt = lambda r: f"{r[1]:.1f}s '{r[2][:24]}{'...' if len(r[2]) > 24 else ''}'"  # noqa: E731
        _status(rows, "line_loudness", "WARN", f"line levels spread {hi - lo:.1f} dB (keep lines within "
                f"~{LINE_SPREAD:g} dB; cut levels each clip by default); loudest: {fmt(srt[-1])}, quietest: "
                f"{fmt(srt[0])}", srt[-1][1])
    else:
        _status(rows, "line_loudness", "PASS", f"{len(vals)} lines within {hi - lo:.1f} dB")
    return round(hi - lo, 1)


def _frozen(rows, video, dur, log):
    """freezedetect: a truly static picture >= 0.8 s. With a cut log, a stretch not covered by a planned still (a
    hold:true clip, a cover insert, an image clip or a card) = FAIL (a stalled take or a still image looks cheap);
    without a log it is a WARN (intent unknown)."""
    fr = [(a, b if b is not None else round(dur, 2))
          for a, b in _detect(video, f"freezedetect=n=0.0008:d={FREEZE_MIN}", "freeze_start", "freeze_end")]
    if not fr:
        _status(rows, "frozen", "PASS", f"no frozen stretches (>= {FREEZE_MIN:g} s)")
        return
    allowed = []
    for m in log or []:
        src = str(m.get("src", "")).lower()
        if m.get("hold") or src.endswith((".png", ".jpg", ".jpeg", ".webp")) or "card" in str(m.get("id", "")).lower():
            allowed.append((float(m["start"]), float(m["end"])))
        for cv in m.get("cover") or []:
            a0 = float(m["start"]) + float(cv.get("at", 0))
            allowed.append((a0, a0 + float(cv.get("dur", 0))))
    bad = [(a, b) for a, b in fr if (b - a) - sum(max(0.0, min(b, y) - max(a, x)) for x, y in allowed) >= FREEZE_MIN]
    if log and bad:
        _status(rows, "frozen", "FAIL", f"frozen picture at {bad[:6]} (a stalled take, a still image, or a frozen "
                "last frame padded on to finish a line): replace with moving video (never freeze a frame over silence: "
                "let the next clip start under the word, or re-render with a beat after the line), or mark the clip "
                "\"hold\": true if the still is planned", bad[0][0])
    else:
        _status(rows, "frozen", "WARN", f"frozen picture at {fr[:6]} (fine for a planned still; look at it)", fr[0][0])


def _brand_heard(rows, words, lines, brand):
    """The brand said in the script vs heard on the video. A transcriber can mishear a name said right, so this is a
    WARN to listen at the time given (a misheard brand in the ad is a real defect)."""
    bt = _toks(brand)
    if not bt or not lines:
        return
    said = sum(" ".join(_toks(t)).count(" ".join(bt)) for _, t in lines)
    if not said:
        return
    heard_toks = [t for w in (words or []) for t in _toks(w["w"])]
    hs = " ".join(heard_toks)
    heard = hs.count(" ".join(bt))
    if not words:
        return
    if heard < said:
        near = [w for w in words if any(difflib.SequenceMatcher(None, t, bt[0]).ratio() >= 0.6 for t in _toks(w["w"]))
                and " ".join(_toks(w["w"])) != bt[0]]
        where = ("; close-sounding words at " + ", ".join("%.2fs %r" % (w["s"], w["w"]) for w in near[:4])) if near else ""
        _status(rows, "brand", "WARN", f"'{brand}' is in the script {said}x but heard {heard}x{where}: listen; a "
                "misheard brand name is a defect (re-render or swap the line)", near[0]["s"] if near else None)
    else:
        _status(rows, "brand", "PASS", f"'{brand}' heard {heard}x")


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


def check(video, cues=None, caption_y=None, edit=None, target_w=1080, target_h=1920, script=None, words=None,
          brand=None):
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
    log = _log(edit) if edit else None
    _frozen(rows, video, dur, log)
    # flash frames
    fl = deflash.fix(video, video, report_only=True)
    cut_times = fl.get("cut_times") or []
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
    cl = []
    if cues is not None:
        cl = cues
        if isinstance(cues, (str, pathlib.Path)):
            d = json.loads(pathlib.Path(cues).read_text())
            cl = d.get("cues", d) if isinstance(d, dict) else d
        cl = list(cl or [])
        st = lambda c: float(c.get("at", c.get("start", 0)))  # noqa: E731
        en = lambda c: float(c.get("end", 0))  # noqa: E731
        outside = [c.get("text", "") for c in cl if en(c) > dur + 0.05 or st(c) < 0]
        if not cl:
            _status(rows, "captions", "FAIL", "no caption cues")
        elif outside:   # no minimum length: a short line gets a short cue
            _status(rows, "captions", "WARN", f"past the end of the video: {outside[:4]}")
        else:
            _status(rows, "captions", "PASS", f"{len(cl)} cues, last ends {max(en(c) for c in cl):.2f}s")
    if caption_y is not None:
        y = float(caption_y)
        _status(rows, "caption_zone", "PASS" if 0.15 <= y <= 0.80 else "WARN",
                f"caption lane at y={y:.2f}" + ("" if 0.15 <= y <= 0.80 else " (outside 0.15-0.80: app UI covers it)"))
    if cues is None and caption_y is None:
        _status(rows, "captions", "INFO", "not checked (pass cues=cues.json and caption_y)")
    # word times + cut log -> clipped words, dead air, captions vs speech/script, script vs heard
    ws, no_words = ((_words_file(words) or []) if words else None), []
    if ws is None and log:
        ws, no_words = _timeline_words(log)
        ws = ws or None
    lines = _script_lines(script) if script else []
    if log:
        if no_words:
            _status(rows, "clipped", "INFO", f"no word times for {', '.join(no_words[:6])}: run the words tool on "
                    "those takes (writes <take>.words.json) to check the word edges")
        if not _clipped(rows, log) and len(no_words) < sum(1 for m in log if not m.get("mute")):
            _status(rows, "clipped", "PASS", "no word cut off at a clip's in or out")
    elif edit:
        _status(rows, "clipped", "INFO", f"no cut log next to {pathlib.Path(edit).name} (make it with cut)")
    if has_a and ws:
        cuts, holds = _cut_points(log, cut_times)
        _lead_air(rows, video, ws, holds)
        if not _dead_air(rows, video, ws, cuts, holds):
            _status(rows, "dead_air", "PASS", f"no dead air after {len(cuts)} hard cut(s)")
        if cuts and not _blips(rows, video, ws, cuts):
            _status(rows, "blip", "PASS", f"no stray voice blip at {len(cuts)} cut(s)")
        segs = _segments(log, cuts, dur)
        if sum(1 for a, b, _ in segs if any(a <= w["s"] < b for w in ws)) >= 2 and not _hiss(rows, video, ws, segs):
            _status(rows, "hiss", "PASS", "noise floor between words matches across clips")
        _line_loudness(rows, video, ws)
    if has_a and ws and cl:
        _caption_sync(rows, video, cl, ws)
    if cues is not None and cl and (ws or lines):
        _captions_vs(rows, cl, ws, lines)
    elif lines and cues is None:
        _status(rows, "captions_script", "WARN", f"the script has {len(lines)} spoken line(s) but no cues were "
                "passed: captions not checked against it (pass cues=cues.json)")
    if lines:
        _script_vs(rows, ws, lines, dur)
        if brand and ws:
            _brand_heard(rows, ws, lines, brand)
        if not ws:
            _status(rows, "script_words", "INFO", "no word times (words=<words.json> or edit= with takes' "
                    "words.json): heard words vs script not checked")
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
    out_lines = [f"{r['status']:<4} {r['check']}: " + (f"@{r['t']:.2f}s " if "t" in r else "") + r["detail"]
                 for r in rows]
    return {"video": str(video.resolve()), "verdict": worst, "lines": out_lines, "checks": rows,
            "note": "numbers only: still review it by eye (drama://guide/review) before posting"}
