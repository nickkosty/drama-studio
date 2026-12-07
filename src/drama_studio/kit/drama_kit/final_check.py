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
  clipped    with edit= and word times per take (<take>.words.json from the words tool): a word cut off at a
             clip's out or in point (FAIL when the sound is still loud at the cut, WARN when it is quiet: listen)
  dead_air   a line ends, hard cut, then 1.4 s+ with no words and nothing under it (no music / sound effect):
             FAIL from 1.6 s, WARN below or when it is only a little quieter than the voices. A clip marked
             "hold": true in the EDL is a planned silent beat and is skipped.
  captions   with cues + words: how much of the speech the captions cover (stale cues for another version?);
             with cues + script: script lines that never appear in the captions
  script     with script + words: script lines not heard on the video (dropped?) and missing content words
             (whisper can mishear: listen at the time given); runtime vs what the script's lines need
Word times come from words=<words.json of this video>, else from each take's <take>.words.json mapped through the
cut log (edit=). Every flagged item carries the time on the video (seconds).

check(video, cues=None, caption_y=None, edit=None, script=None, words=None) -> {"verdict", "lines", "checks"}
Still look at it yourself: the review guide (frames, transcript vs script) catches what numbers can't.
"""
import difflib, json, pathlib, re
from . import media, deflash, roomtone

LUFS = -14.0
DEAD_WARN, DEAD_FAIL = 1.4, 1.6     # seconds of near-silence after a hard cut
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


def check(video, cues=None, caption_y=None, edit=None, target_w=1080, target_h=1920, script=None, words=None):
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
    # word times + cut log -> clipped words, dead air, captions vs speech/script, script vs heard
    log = _log(edit) if edit else None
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
        if not _dead_air(rows, video, ws, cuts, holds):
            _status(rows, "dead_air", "PASS", f"no dead air after {len(cuts)} hard cut(s)")
    if cues is not None and cl and (ws or lines):
        _captions_vs(rows, cl, ws, lines)
    elif lines and cues is None:
        _status(rows, "captions_script", "WARN", f"the script has {len(lines)} spoken line(s) but no cues were "
                "passed: captions not checked against it (pass cues=cues.json)")
    if lines:
        _script_vs(rows, ws, lines, dur)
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
