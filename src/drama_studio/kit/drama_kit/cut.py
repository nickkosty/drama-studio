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

Per clip, "audio": {"src": "../clips/T5.mp4", "in": 2.0} plays the clip's PICTURE with another file's SOUND (from `in`,
same length): e.g. a VO take's narration over a different take's picture. sync_check skips that clip's audio.

Top level, "vo": [{"src": "../vo/B3.mp3", "at": 7.5, "in": 0.0, "dur": 6.2, "level_db": 0, "duck_db": -17}] lays a
narration track over the cut at `at` seconds (ElevenLabs voiceover, or audio lifted from a VO take); the takes' own
sound is pulled duck_db (default -17 dB) under it while it plays: duck the background under narration, never filter
or denoise it. Run `music` after the cut: the bed ducks under the narration too.

Line levels (top level "level": true, the default): each clip's speech loudness is measured (gated LUFS, so pauses
barely count) and the clip is turned up or down toward the median clip, at most LEVEL_MAX dB either way, so lines
match (spread <= ~4 dB) instead of jumping between takes. Per clip "gain_db": <n> sets it by hand, "level": false
leaves that clip alone. The cap keeps a whisper from being boosted into audible hiss. Never a denoise or EQ.

Word edges (top level "protect_words": true, the default): with the take's word times (<take>.words.json from the
words tool) a clip's in/out that lands inside a word, or closer than TAIL_PAD after the last word, is moved to the
word's edge from the TAKE'S OWN audio (in -> just before the first word, out -> TAIL_PAD after the last word), never
into the next word and never past the take's end. Per clip "keep_in"/"keep_out": true leaves an edge as written. When
the take itself ends on the word (nothing left to extend into) the result lists it under `tail_short`: never pad it
with a frozen frame over silence (that reads as a stall); let the next clip's picture or sound start under the word's
end, or re-render the take with a second of reaction after the line.

After the cut (both on by default, each only touches the file when it finds something):
  deflash   stray 1-3 frame flashes at cuts are replaced by the neighbour frame (same length, audio untouched)
  roomtone  digital-silence gaps (muted inserts, silent clips) get the takes' own room tone instead of dead air
"""
import json, pathlib, statistics
from . import media

LEVEL_MAX = 6.0      # dB: the most a clip is turned up/down to match the other lines (bigger boosts bring up hiss)
LEVEL_MIN = 1.0      # dB: smaller differences are left alone
SKIP_BELOW = 12.0    # dB: a clip this far under the median is room tone / an insert, not a line: left alone
VO_DUCK = -17.0      # dB: the takes' own sound under a narration track
TAIL_PAD = 0.25      # s kept after a clip's last word (breath + decay); a line ending on the cut sounds clipped
HEAD_PAD = 0.08      # s kept before a clip's first word
SHORT_TAIL = 0.15    # s: less room than this after the last word at the take's end = the take ends on the word


def _speech_lufs(src, a, b):
    """Gated integrated loudness of src's audio between a and b (None when too short/silent to measure)."""
    if b - a < 0.4:
        return None
    from .music import loudness
    try:
        return loudness(src, a, b - a)
    except media.MediaError:
        return None


def level_gains(items, max_db=LEVEL_MAX, min_db=LEVEL_MIN):
    """items: [(key, lufs or None, manual gain or None, levelled?)] -> {key: gain_db}. Pure: the median of the
    measured clips is the target, each clip moves toward it by at most max_db; under min_db is left at 0; a clip more
    than SKIP_BELOW under the target (no line in it) is left alone."""
    meas = [l for _, l, g, on in items if l is not None and g is None and on]
    if len(meas) >= 2:   # clips far under the rest (room tone, an insert) don't pull the target down
        top = statistics.median(meas)
        meas = [l for l in meas if top - l <= SKIP_BELOW] or meas
    target = statistics.median(meas) if len(meas) >= 2 else None
    out = {}
    for k, l, g, on in items:
        if g is not None:
            out[k] = round(float(g), 1)
        elif on and target is not None and l is not None and target - l <= SKIP_BELOW:
            d = max(-max_db, min(max_db, target - l))
            out[k] = round(d, 1) if abs(d) >= min_db else 0.0
        else:
            out[k] = 0.0
    return out


def _take_words(src):
    """Word times of a take: <take>.words.json (the words tool) or <take>.mp4.words.json; None when there are none."""
    src = pathlib.Path(src)
    for p in (src.with_suffix(".words.json"), src.parent / (src.name + ".words.json")):
        if p.is_file():
            try:
                d = json.loads(p.read_text())
            except (OSError, ValueError):
                return None
            ws = d.get("words", []) if isinstance(d, dict) else d
            out = []
            for w in ws or []:
                try:
                    a, b = float(w.get("s", w.get("start"))), float(w.get("e", w.get("end")))
                except (TypeError, ValueError):
                    continue
                if str(w.get("w", w.get("word", ""))).strip() and 0 <= b - a < 2.0:
                    out.append({"w": str(w.get("w", w.get("word"))).strip(), "s": a, "e": b})
            return sorted(out, key=lambda w: w["s"])
    return None


def edge_fix(a, b, ws, src_dur, keep_in=False, keep_out=False):
    """(in, out, notes, tail_short) with the clip's edges moved off its words (pure). ws: the take's words."""
    notes, short = [], None
    if not ws:
        return a, b, notes, short
    inside = [w for w in ws if w["e"] > a + 0.02 and w["s"] < b - 0.02]
    if not inside:
        return a, b, notes, short
    if not keep_out:
        last = inside[-1]
        nxt = next((w for w in ws if w["s"] >= last["e"] - 1e-6 and w is not last), None)
        if b < last["e"] - 0.02:   # the out lands inside a word: finish the phrase (words with no pause between)
            while nxt and nxt["s"] - last["e"] < 0.12:
                last = nxt
                nxt = next((w for w in ws if w["s"] >= last["e"] - 1e-6 and w is not last), None)
        want = last["e"] + TAIL_PAD
        cap = min(src_dur, (last["e"] + nxt["s"]) / 2 if nxt else src_dur)
        nb = max(b, min(want, cap)) if b < want else b
        if nb > b + 0.005:
            notes.append(f"out {b:.2f}->{nb:.2f}s: '{last['w']}' ends at {last['e']:.2f}s in the take")
            b = nb
        if src_dur - last["e"] < SHORT_TAIL and b >= src_dur - 0.02:
            short = {"word": last["w"], "word_end": round(last["e"], 3), "take_end": round(src_dur, 3),
                     "fix": "the take ends on this word: never hold a frozen frame over silence. Let the next "
                            "clip start under the word's end (its picture first: a cover/cutaway), or re-render "
                            "this take with ~1 s of reaction after the line"}
    if not keep_in:
        first = inside[0]
        prv = next((w for w in reversed(ws) if w["e"] <= first["s"] + 1e-6 and w is not first), None)
        want = first["s"] - HEAD_PAD
        floor = max(0.0, (prv["e"] + first["s"]) / 2 if prv else 0.0)
        if first["s"] < a + 0.02:   # the in lands inside the first word (or right on its start)
            na = max(floor, min(a, want))
            if na < a - 0.005:
                notes.append(f"in {a:.2f}->{na:.2f}s: '{first['w']}' starts at {first['s']:.2f}s in the take")
                a = na
    return a, b, notes, short


def _snap(t, fps):
    return round(round(float(t) * fps) / fps, 4)


def _plan_levels(e, edl_path):
    """Per-clip gain (dB) so every clip's speech sits at the same loudness (see level_gains)."""
    items = []
    for i, m in enumerate(e["main"]):
        if m.get("mute"):
            items.append((i, None, None, False))
            continue
        ao = m.get("audio")
        if isinstance(ao, str):
            ao = {"src": ao}
        src = pathlib.Path((ao or m)["src"])
        src = src if src.is_absolute() else (edl_path.parent / src)
        a = float(ao["in"]) if ao and ao.get("in") is not None else float(m["in"])
        b = a + float(m["out"]) - float(m["in"])
        on = m.get("level", True) is not False
        lufs = _speech_lufs(src, a, b) if (on and m.get("gain_db") is None and src.is_file()
                                           and media.has_audio(src)) else None
        items.append((i, lufs, m.get("gain_db"), on))
    return level_gains(items)


def cut(edl_path, out, deflash=True, roomtone=True, protect_words=None):
    edl_path, out = pathlib.Path(edl_path), pathlib.Path(out)
    e = json.loads(edl_path.read_text())
    protect = e.get("protect_words", True) if protect_words is None else bool(protect_words)
    edge_log, tail_short = {}, {}
    c = e.get("canvas") or {}
    W, H, FPS = int(c.get("w", 480)), int(c.get("h", 854)), float(c.get("fps", 24))
    if not e.get("main"):
        raise ValueError("EDL has no main clips")
    inputs, fc, pairs, log, t = [], [], [], {"main": [], "canvas": {"w": W, "h": H, "fps": FPS}}, 0.0
    gains = _plan_levels(e, edl_path) if e.get("level", True) else {
        i: round(float(m["gain_db"]), 1) if m.get("gain_db") is not None else 0.0 for i, m in enumerate(e["main"])}
    for i, m in enumerate(e["main"]):
        gv = f"volume={gains.get(i, 0.0)}dB," if gains.get(i, 0.0) else ""
        src = pathlib.Path(m["src"])
        src = src if src.is_absolute() else (edl_path.parent / src)
        if not src.is_file():
            raise ValueError(f"clip not found: {src}")
        sfps = media.video_info(src)["fps"]
        a, b = float(m["in"]), float(m["out"])
        nxt_m = e["main"][i + 1] if i + 1 < len(e["main"]) else None
        cont = nxt_m and nxt_m.get("src") == m.get("src") and abs(float(nxt_m["in"]) - b) < 0.05
        if protect and not m.get("mute") and not m.get("audio") and not cont:
            ws = _take_words(src)
            if ws:
                a, b, en, short = edge_fix(a, b, ws, media.duration(src), bool(m.get("keep_in")),
                                           bool(m.get("keep_out")))
                if en:
                    edge_log[str(m.get("id", i))] = en
                if short:
                    tail_short[str(m.get("id", i))] = short
        a, b = _snap(a, sfps), _snap(b, sfps)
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
        ao, afrom = m.get("audio") or None, None
        if isinstance(ao, str):
            ao = {"src": ao}
        if ao and not m.get("mute"):   # this clip's picture, another file's sound (e.g. a VO take's narration)
            asrc = pathlib.Path(ao["src"])
            asrc = asrc if asrc.is_absolute() else (edl_path.parent / asrc)
            if not asrc.is_file():
                raise ValueError(f"clip {m.get('id', i)}: audio src not found: {asrc}")
            if not media.has_audio(asrc):
                raise ValueError(f"clip {m.get('id', i)}: audio src has no sound: {asrc}")
            ain = float(ao["in"]) if ao.get("in") is not None else a
            afrom = {"src": str(asrc), "in": round(ain, 4)}
            inputs += ["-i", str(asrc)]
            ai = len(inputs) // 2 - 1
            fc.append(f"[{ai}:a]atrim={ain:.4f}:{ain + b - a:.4f},asetpts=PTS-STARTPTS,aresample=48000,"
                      f"aformat=sample_fmts=fltp:channel_layouts=stereo,volume={float(ao.get('level_db', 0))}dB,"
                      f"{gv}apad,atrim=0:{b - a:.4f}[a{i}]")
        elif media.has_audio(src) and not m.get("mute"):
            fc.append(f"[{vin}:a]atrim={a}:{b},asetpts=PTS-STARTPTS,aresample=48000,"
                      f"aformat=sample_fmts=fltp:channel_layouts=stereo,{gv}apad,atrim=0:{b - a:.4f}[a{i}]")
        else:
            fc.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{b - a:.4f},aformat=sample_fmts=fltp[a{i}]")
        pairs.append(f"[v{i}][a{i}]")
        entry = {**m, "src": str(src), "in": a, "out": b, "start": round(t, 4), "end": round(t + b - a, 4)}
        if cov_log:
            entry["cover"] = cov_log
        if gains.get(i):
            entry["level_gain_db"] = gains[i]
        if afrom:
            entry["audio_from"] = afrom
            entry.pop("audio", None)
        log["main"].append(entry)
        t += b - a
    vos = e.get("vo") or []
    if isinstance(vos, dict):
        vos = [vos]
    fc.append(f"{''.join(pairs)}concat=n={len(pairs)}:v=1:a=1[v][ac]")
    last, vlog = "[ac]", []
    for j, vo in enumerate(vos):   # narration track(s) over the cut; the takes' sound ducks under each one
        vs = pathlib.Path(vo["src"])
        vs = vs if vs.is_absolute() else (edl_path.parent / vs)
        if not vs.is_file():
            raise ValueError(f"vo {j + 1}: not found: {vs}")
        at, vin_ = max(0.0, float(vo.get("at", 0.0))), max(0.0, float(vo.get("in", 0.0)))
        if at >= t:
            raise ValueError(f"vo {j + 1}: at {at} s is past the end of the cut ({t:.2f} s)")
        vd = min(float(vo.get("dur") or (media.duration(vs) - vin_)), t - at)
        if vd <= 0:
            raise ValueError(f"vo {j + 1}: nothing to play (check in/dur)")
        inputs += ["-i", str(vs)]
        k = len(inputs) // 2 - 1
        ms = int(round(at * 1000))
        fc.append(f"[{k}:a]atrim={vin_:.4f}:{vin_ + vd:.4f},asetpts=PTS-STARTPTS,aresample=48000,"
                  f"aformat=sample_fmts=fltp:channel_layouts=stereo,volume={float(vo.get('level_db', 0))}dB,"
                  f"adelay={ms}|{ms}[vo{j}]")
        duck = float(vo.get("duck_db", VO_DUCK))
        fc.append(f"{last}volume=volume={duck}dB:enable='between(t,{at:.4f},{at + vd:.4f})'[ad{j}]")
        last = f"[ad{j}]"
        vlog.append({"src": str(vs), "at": round(at, 4), "in": round(vin_, 4), "dur": round(vd, 4), "duck_db": duck})
    if vlog:
        fc.append(f"{last}{''.join(f'[vo{j}]' for j in range(len(vlog)))}amix=inputs={len(vlog) + 1}:"
                  f"duration=first:normalize=0[am]")
        last = "[am]"
        log["vo"] = vlog
    fc.append(f"{last}loudnorm=I={e.get('loudness', -14)}:TP=-1.0:LRA=11,aresample=48000[a]")
    out.parent.mkdir(parents=True, exist_ok=True)
    media.ffmpeg(*inputs, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-r", str(FPS),
                 *media.venc("14M"), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out))
    (out.parent / (out.name + ".log.json")).write_text(json.dumps(log, indent=1))
    res = {"out": str(out), "duration_s": round(t, 3), "clips": len(pairs), "log": str(out) + ".log.json"}
    if edge_log:
        res["word_edges"] = {"moved": edge_log, "note": "edges moved off words using each take's own audio (EDL "
                             "protect_words:false, or per clip keep_in/keep_out, to turn it off)"}
    if tail_short:
        res["tail_short"] = tail_short
    if vlog:
        res["vo"] = vlog
    lv = {str(m.get("id", i)): gains[i] for i, m in enumerate(e["main"]) if gains.get(i)}
    res["levels"] = ({"gain_db": lv, "note": f"lines levelled toward the median clip (max +-{LEVEL_MAX:g} dB)"}
                     if lv else "lines already level (or level: false)")
    if deflash:
        from . import deflash as dfl
        r = dfl.fix(out, out)
        res["deflash"] = r["fixed"] or "no stray frames"
    if roomtone:
        from . import roomtone as rt
        r = rt.fill(out, out)
        res["roomtone"] = ({"filled": r["gaps"], "tone": r.get("tone")} if r["filled"] else "no dead-silence gaps")
    return res
