"""Mix a music bed under a finished cut (clean.mp4) BEFORE captions. Dialogue always wins.

The bed is set so it measures ~18 dB under the dialogue (UNDER_DB, measured on the bed after the duck, corrected in
up to 2 more passes; 10 dB under was far too loud in real ads). A quiet bed under the whole story is fine: it does
not have to drop out under dialogue. level_db=<n> instead sets the bed relative to the dialogue yourself (no
correction). Ducked under the voices with a light sidechain compressor, faded in and out, looped when the song is shorter than the video and trimmed to the video.
Optional sections=[[start, end], ...] keeps music only in those stretches (montages). The video stream is copied,
the final mix is normalized to -14 LUFS. Returns the out path and the measured loudness of music vs dialogue.

Presets: a few tracks ship with drama-studio (drama_studio/music/presets.json). preset=<id> instead of a song path;
payoff_at=<seconds in the video> picks start_at so the track's swell lands on that moment (works on your own track
too: the swells are measured with ebur128).

Custom beds (make_music returns 2 takes): analyze_track() measures each take like the presets, pick_take() picks the
take whose swell lands best on payoff_at. Sound effects: place_sfx() lays short effects at timestamps under/around
the dialogue (or pass sfx=[{path, at}] to mix_preset so it all happens in one mix).
"""
import json, os, pathlib, re, shutil, tempfile

from .media import MediaError, duration, ffmpeg, has_audio, need, run

TARGET_LUFS = -14.0
UNDER_DB = 18.0     # music bed this far under the dialogue (measured after the duck); 10 was far too loud


def loudness(path, start=0.0, length=None, loop=False, stream="a:0"):
    """Integrated loudness (LUFS) of an audio stream via loudnorm's measurement pass. None if silent."""
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "info"]
    if loop:
        cmd += ["-stream_loop", "-1"]
    if start:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(path)]
    if length:
        cmd += ["-t", f"{length:.3f}"]
    cmd += ["-map", stream, "-af", "loudnorm=print_format=json", "-f", "null", "-"]
    r = run(cmd, text=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr or "", re.S)
    if r.returncode or not m:
        raise MediaError(f"loudness measurement failed on {path}: {(r.stderr or '')[-300:]}")
    v = float(json.loads(m.group(0))["input_i"])
    return None if v <= -70 else round(v, 1)


# ---------------------------------------------------------------- presets + swells

def presets_dir():
    """Where the bundled tracks live: $DRAMA_MUSIC_DIR, the installed drama_studio package, or next to this kit."""
    cands = []
    if os.environ.get("DRAMA_MUSIC_DIR", "").strip():
        cands.append(pathlib.Path(os.environ["DRAMA_MUSIC_DIR"]).expanduser())
    here = pathlib.Path(__file__).resolve()
    cands.append(here.parents[2] / "music")            # drama_studio/kit/drama_kit -> drama_studio/music
    try:
        import importlib.util
        spec = importlib.util.find_spec("drama_studio")
        if spec and spec.origin:
            cands.append(pathlib.Path(spec.origin).parent / "music")
    except (ImportError, ValueError):
        pass
    cands.append(pathlib.Path.cwd() / "music")
    for d in cands:
        if (d / "presets.json").is_file():
            return d
    return None


def presets():
    d = presets_dir()
    if not d:
        raise MediaError("music presets not found: install drama-studio (uvx --from "
                         "git+https://github.com/nickkosty/drama-studio drama-studio) or set DRAMA_MUSIC_DIR to a folder "
                         "with presets.json")
    data = json.loads((d / "presets.json").read_text(encoding="utf-8"))
    for p in data["presets"]:
        p["path"] = str((d / p["file"]).resolve())
    return data["presets"]


def preset(pid):
    pid = str(pid or "").strip().lower()
    ps = presets()
    for p in ps:
        if p["id"] == pid:
            return p
    raise MediaError(f"unknown music preset '{pid}' (presets: {', '.join(p['id'] for p in ps)})")


def list_presets():
    return [{k: p[k] for k in ("id", "title", "mood", "best_for", "duration", "start_at", "swells", "level_db",
                               "loop_ok")} for p in presets()]


def loudness_curve(path):
    """Momentary loudness (ebur128 M, LUFS) per second, 3 s smoothed."""
    r = run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(path), "-af", "ebur128=peak=none", "-f", "null", "-"],
            text=True)
    pts = [(float(t), float(m)) for t, m in re.findall(r"t:\s*([\d.]+)\s+TARGET.*?M:\s*(-?[\d.]+)", r.stderr or "")]
    if not pts:
        raise MediaError(f"ebur128 measurement failed on {path}")
    bins = {}
    for t, m in pts:
        bins.setdefault(int(t), []).append(max(m, -70.0))
    sec = [sum(v) / len(v) for _, v in sorted(bins.items())]
    return [sum(sec[max(0, i - 1):i + 2]) / len(sec[max(0, i - 1):i + 2]) for i in range(len(sec))]


def find_swells(curve, min_rise=2.5, gap=12):
    """Seconds where the music gets clearly louder: mean of the next 4 s vs the previous 6 s, >= min_rise LU."""
    rise = []
    for t in range(9, len(curve) - 6):
        a, b = sum(curve[t - 6:t]) / 6, sum(curve[t:t + 4]) / 4
        if b - a >= min_rise:
            rise.append((round(b - a, 1), t))
    out = []
    for r, t in sorted(rise, reverse=True):
        if all(abs(t - s["at"]) > gap for s in out):
            out.append({"at": float(t), "rise_lu": r})
    return sorted(out, key=lambda x: x["at"])


def pick_start(swells, payoff_at, video_s, song_s, default=0.0):
    """start_at so a swell lands on payoff_at (seconds in the video). Prefers a swell that leaves enough song to cover
    the video without looping; returns (start_at, info)."""
    payoff_at = float(payoff_at)
    fits = [s for s in swells if s["at"] - payoff_at >= 0]
    whole = [s for s in fits if s["at"] - payoff_at + video_s <= song_s + 0.05]
    pick = (whole or fits or [None])[0]
    if pick is None:
        first = swells[0]["at"] if swells else None
        why = ("this track has no clear swell" if first is None else
               f"its first swell is at {first:g}s, earlier than the payoff at {payoff_at:g}s")
        hint = ("" if first is None else f"; to land it, let the music enter later: sections=[[{payoff_at - first:g}, "
                f"{video_s:g}]] with start_at=0")
        return float(default), {"payoff_at": payoff_at, "landed": False, "note": why + hint}
    st = round(pick["at"] - payoff_at, 2)
    return st, {"payoff_at": payoff_at, "landed": True, "swell_at_in_song": pick["at"], "rise_lu": pick["rise_lu"],
                "loops": st + video_s > song_s,
                "note": f"song starts at {st:g}s so its swell ({pick['at']:g}s in the song) lands at {payoff_at:g}s"}


def resolve(music=None, preset_id=None, payoff_at=None, video_s=None, start_at=None, level_db=None, fade_in=None,
            fade_out=None):
    """Song path + mix settings from a preset or your own file. Explicit values win over preset defaults."""
    info = {}
    if preset_id:
        p = preset(preset_id)
        song = pathlib.Path(p["path"])
        info["preset"] = {k: p[k] for k in ("id", "title", "mood")}
        swells, default_start = p.get("swells", []), p.get("start_at", 0.0)
        fade_in = p.get("fade_in", 1.5) if fade_in is None else fade_in
        fade_out = p.get("fade_out", 1.5) if fade_out is None else fade_out
        song_s = p["duration"]
    else:
        if not music:
            raise MediaError("pass a music file or a preset id (list them with --list / list_music)")
        song = pathlib.Path(music)
        swells, default_start, song_s = None, 0.0, None
    if start_at is None and payoff_at is not None and video_s:
        if swells is None:
            swells = find_swells(loudness_curve(song))
            song_s = duration(song)
        start_at, info["payoff"] = pick_start(swells, payoff_at, video_s, song_s, default_start)
    if start_at is None:
        start_at = default_start
    return song, {"start_at": float(start_at), "level_db": None if level_db is None else float(level_db),
                  "fade_in": 1.5 if fade_in is None else float(fade_in),
                  "fade_out": 1.5 if fade_out is None else float(fade_out)}, info


def _envelope(sections, fade_in, fade_out):
    fi, fo = max(fade_in, 0.01), max(fade_out, 0.01)
    parts = [f"min(1,max(0,(t-{s:.3f})/{fi:.3f}))*min(1,max(0,({e:.3f}-t)/{fo:.3f}))" for s, e in sections]
    return "+".join(parts)


def mix_preset(video, out, music=None, preset_id=None, payoff_at=None, level_db=None, duck=True, fade_in=None,
               fade_out=None, start_at=None, sections=None, sfx=None, sfx_level_db=-3.0):
    """mix() with a preset id or your own file; payoff_at picks start_at so the swell lands there. sfx=[{path, at}]
    lays sound effects in first (place_sfx, lossless), so the bed ducks under the effects as well as the lines."""
    need("ffmpeg")
    if not pathlib.Path(video).is_file():
        raise MediaError(f"video not found: {video}")
    song, kw, info = resolve(music, preset_id, payoff_at, duration(video), start_at, level_db, fade_in, fade_out)
    src, tmp, placed = video, None, None
    if sfx:
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="ds-sfx-"))
        placed = place_sfx(video, tmp / "with-sfx.mkv", sfx, sfx_level_db, duck=True, normalize=False)["placed"]
        src = tmp / "with-sfx.mkv"
    try:
        r = mix(src, song, out, kw["level_db"], duck, kw["fade_in"], kw["fade_out"], kw["start_at"], sections)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    r.update(info)
    r["level_db"], r["music"] = kw["level_db"], str(song)
    if placed is not None:
        r["sfx"] = placed
    return r


def mix(video, music, out, level_db=None, duck=True, fade_in=1.5, fade_out=1.5, start_at=0.0, sections=None,
        under_db=UNDER_DB):
    """level_db=None (default): the bed is set so it measures `under_db` (18) dB under the dialogue AFTER the duck,
    with up to 2 correction passes (10 dB under was far too loud in real ads). level_db=<n>: your exact setting
    (bed loudness relative to the dialogue before the duck), no correction."""
    need("ffmpeg")
    video, music, out = pathlib.Path(video), pathlib.Path(music), pathlib.Path(out)
    for p, what in ((video, "video"), (music, "music")):
        if not p.is_file():
            raise MediaError(f"{what} not found: {p}")
    if not has_audio(music):
        raise MediaError(f"no audio stream in {music}")
    D = duration(video)
    song_s = duration(music)
    start_at = max(0.0, float(start_at or 0))
    if start_at >= song_s:
        raise MediaError(f"start_at {start_at}s is past the end of the song ({song_s:.1f}s)")
    secs = [[max(0.0, float(s)), min(D, float(e))] for s, e in (sections or [[0.0, D]])]
    secs = [x for x in secs if x[1] - x[0] > 0.2]
    if not secs:
        raise MediaError("sections are empty or outside the video")
    loop = song_s - start_at < D
    has_dlg = has_audio(video)
    dlg_lufs = loudness(video) if has_dlg else None
    ref = dlg_lufs if dlg_lufs is not None else TARGET_LUFS
    mus_lufs = loudness(music, start_at, min(D, song_s - start_at) if not loop else D, loop=loop) or -40.0
    target = level_db is None and dlg_lufs is not None
    under_db = float(under_db)
    gain = round(ref + (-under_db if level_db is None else float(level_db)) - mus_lufs, 2)
    env = _envelope(secs, float(fade_in), float(fade_out))
    inputs = ["-i", str(video)] + (["-stream_loop", "-1"] if loop else []) + ["-ss", f"{start_at:.3f}", "-i", str(music)]
    out.parent.mkdir(parents=True, exist_ok=True)

    def render(g_db):
        bed = pathlib.Path(tempfile.mkdtemp(prefix="ds-music-")) / "bed.wav"
        mus = (f"[1:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{D:.3f},asetpts=PTS-STARTPTS,"
               f"volume={g_db}dB,volume='{env}':eval=frame[m0]")
        if has_dlg:
            g = [f"[0:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{D:.3f},asplit=2[d1][dsc]", mus]
            if duck:
                g.append("[m0][dsc]sidechaincompress=threshold=0.1:ratio=4:knee=4:attack=20:release=350[m1]")
            else:
                g.append("[dsc]anullsink")
                g.append("[m0]anull[m1]")
            g.append("[m1]asplit=2[mb][mx]")
            g.append(f"[d1][mx]amix=inputs=2:duration=first:normalize=0,loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11,"
                     f"aresample=48000[a]")
        else:
            g = [mus, "[m0]asplit=2[mb][mx]", f"[mx]loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11,aresample=48000[a]"]
        ffmpeg(*inputs, "-filter_complex", ";".join(g),
               "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{D:.3f}",
               "-movflags", "+faststart", str(out),
               "-map", "[mb]", "-t", f"{D:.3f}", "-c:a", "pcm_s16le", str(bed))
        b = loudness(bed)
        shutil.rmtree(bed.parent, ignore_errors=True)
        return b

    bed_lufs, passes = render(gain), 1
    while target and bed_lufs is not None and abs((dlg_lufs - bed_lufs) - under_db) > 1.0 and passes < 3:
        gain = round(gain + (dlg_lufs - bed_lufs) - under_db, 2)   # measured after the duck: one global correction
        bed_lufs, passes = render(gain), passes + 1
    final_lufs = loudness(out)
    under = None if (bed_lufs is None or dlg_lufs is None) else round(dlg_lufs - bed_lufs, 1)
    if under is None:
        chk = "no dialogue track"
    elif under >= under_db - 3:
        chk = "dialogue wins"
    elif under >= 10:
        chk = (f"music only {under:g} dB under the dialogue: aim for ~{under_db:g} (10 dB under was far too loud in "
               "real ads); leave level_db unset or lower it")
    else:
        chk = "music is close to the dialogue: leave level_db unset (targets ~18 dB under) or lower it"
    return {"out": str(out.resolve()), "duration_s": round(duration(out), 3), "video_s": round(D, 3),
            "song_s": round(song_s, 2), "looped": loop, "start_at": start_at, "sections": secs, "ducked": bool(duck and has_dlg),
            "music_gain_db": gain, "level_mode": (f"target {under_db:g} dB under the dialogue ({passes} pass"
                                                  f"{'es' if passes > 1 else ''})" if target else
                                                  "level_db as given" if level_db is not None else "no dialogue"),
            "loudness": {"dialogue_lufs": dlg_lufs, "music_bed_lufs": bed_lufs,
                         "music_under_dialogue_db": under, "target_under_db": under_db if target else None,
                         "final_lufs": final_lufs, "target_final_lufs": TARGET_LUFS},
            "check": chk}


# ---------------------------------------------------------------- custom beds: measure the takes, pick one

def analyze_track(path):
    """Measure one track the way the presets were measured: duration, integrated LUFS, swells (ebur128, 3 s smoothed,
    >= 2.5 LU rise) and the loudest second (peak_at) as a fallback when no swell is clear."""
    need("ffmpeg")
    path = pathlib.Path(path)
    if not path.is_file():
        raise MediaError(f"track not found: {path}")
    if not has_audio(path):
        raise MediaError(f"no audio stream in {path}")
    curve = loudness_curve(path)
    peak = max(range(len(curve)), key=lambda i: curve[i])
    return {"path": str(path.resolve()), "duration": round(duration(path), 2), "lufs": loudness(path),
            "swells": find_swells(curve), "peak_at": float(peak), "peak_lu": round(curve[peak], 1)}


def pick_take(takes, payoff_at=None, video_s=None):
    """Pick the take whose swell lands best on payoff_at (seconds in the cut). takes = analyze_track() results.
    Score: a landed swell's rise, minus a little for every second the song has to start late, minus 3 if it would
    loop; a take with no usable swell falls back to its loudest second. Returns {pick, path, start_at, why, takes}."""
    if not takes:
        raise MediaError("no takes to pick from")
    rows = []
    for i, t in enumerate(takes):
        row = dict(t, take=i + 1)
        if payoff_at is not None and video_s:
            st, info = pick_start(t["swells"], payoff_at, video_s, t["duration"], 0.0)
            if info["landed"]:
                row.update(start_at=st, landed=True, payoff=info,
                           score=round(info["rise_lu"] - 0.05 * st - (3.0 if info["loops"] else 0.0), 2))
            else:
                late = t["peak_at"] - float(payoff_at)
                st = round(late, 2) if late >= 0 else 0.0
                row.update(start_at=st, landed=False, payoff=info,
                           score=round(-10.0 - 0.1 * abs(late), 2))
        else:
            best = max([s["rise_lu"] for s in t["swells"]] or [0.0])
            row.update(start_at=0.0, landed=None, score=round(best, 2))
        rows.append(row)
    best = max(rows, key=lambda r: r["score"])
    if payoff_at is None or not video_s:
        why = f"take {best['take']}: no payoff_at given, so the take with the biggest swell ({best['score']} LU)"
    elif best["landed"]:
        why = (f"take {best['take']}: its swell at {best['payoff']['swell_at_in_song']:g}s (+{best['payoff']['rise_lu']} "
               f"LU) lands on the payoff at {float(payoff_at):g}s with the song starting at {best['start_at']:g}s")
    else:
        why = (f"take {best['take']}: neither take has a clear swell after the payoff; its loudest second "
               f"({best['peak_at']:g}s) is the closest, start_at {best['start_at']:g}s. Listen before using it")
    return {"pick": best["take"], "path": best["path"], "start_at": best["start_at"], "landed": best["landed"],
            "why": why, "takes": rows}


# ---------------------------------------------------------------- sound effects at timestamps

def _sfx_lufs(path, length):
    """Loudness of a short effect: integrated LUFS when it is long enough to gate, else volumedetect's mean level."""
    try:
        v = loudness(path, 0.0, length)
    except MediaError:
        v = None
    if v is not None:
        return v
    r = run(["ffmpeg", "-nostdin", "-hide_banner", "-t", f"{length:.3f}", "-i", str(path), "-af", "volumedetect",
             "-f", "null", "-"], text=True)
    m = re.search(r"mean_volume:\s*(-?[\d.]+) dB", r.stderr or "")
    return float(m.group(1)) if m else -30.0


def place_sfx(video, out, sfx, level_db=-3.0, duck=True, normalize=True):
    """Lay short sound effects into a cut at timestamps. sfx = [{path, at, level_db?, max_s? (4), fade_out? (0.15)}].
    Each effect is set relative to the dialogue's loudness (level_db, default -3: just under the voices), cut to max_s
    with a short fade, and with duck=true pulled further down by a sidechain on the dialogue wherever someone is
    talking, so a slam never covers a line. The video stream is copied; normalize=true ends at -14 LUFS (false
    leaves the level for a following music pass). A .mkv out keeps the audio lossless for that next pass."""
    need("ffmpeg")
    video, out = pathlib.Path(video), pathlib.Path(out)
    if not video.is_file():
        raise MediaError(f"video not found: {video}")
    items = list(sfx or [])
    if not items:
        raise MediaError("sfx is empty: pass [{path, at}, ...]")
    D = duration(video)
    has_dlg = has_audio(video)
    dlg_lufs = loudness(video) if has_dlg else None
    ref = dlg_lufs if dlg_lufs is not None else TARGET_LUFS
    inputs, g, placed = ["-i", str(video)], [], []
    for k, it in enumerate(items, start=1):
        p = pathlib.Path(str(it.get("path") or "")).expanduser()
        if not p.is_file():
            raise MediaError(f"sfx {k}: file not found: {it.get('path')}")
        if not has_audio(p):
            raise MediaError(f"sfx {k}: no audio stream in {p}")
        at = float(it.get("at", -1))
        if not 0 <= at < D:
            raise MediaError(f"sfx {k}: at={at} is outside the video (0-{D:.2f}s)")
        L = min(float(it.get("max_s") or 4.0), duration(p), D - at)
        fo = min(float(it.get("fade_out", 0.15) or 0.0), L / 2)
        lvl = float(it["level_db"]) if it.get("level_db") is not None else float(level_db)
        s_lufs = _sfx_lufs(p, L)
        gain = round(max(-40.0, min(20.0, ref + lvl - s_lufs)), 2)
        ms = int(round(at * 1000))
        inputs += ["-i", str(p)]
        fade = f",afade=t=out:st={max(0.0, L - fo):.3f}:d={fo:.3f}" if fo > 0 else ""
        g.append(f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{L:.3f},asetpts=PTS-STARTPTS,"
                 f"volume={gain}dB{fade},adelay={ms}|{ms}[s{k}]")
        placed.append({"path": str(p.resolve()), "at": round(at, 3), "length_s": round(L, 3), "level_db": lvl,
                       "sfx_lufs": round(s_lufs, 1), "gain_db": gain})
    n = len(items)
    labels = "".join(f"[s{k}]" for k in range(1, n + 1))
    g.append(f"{labels}amix=inputs={n}:normalize=0:duration=longest,apad,atrim=0:{D:.3f}[sb0]" if n > 1 else
             f"[s1]apad,atrim=0:{D:.3f}[sb0]")
    tail = f",loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11,aresample=48000" if normalize else ""
    if has_dlg:
        g.append(f"[0:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{D:.3f},asplit=2[d1][dsc]")
        if duck:
            g.append("[sb0][dsc]sidechaincompress=threshold=0.05:ratio=3:knee=3:attack=10:release=250[sb]")
        else:
            g += ["[dsc]anullsink", "[sb0]anull[sb]"]
        g.append(f"[d1][sb]amix=inputs=2:duration=first:normalize=0{tail}[a]")
    else:
        g.append(f"[sb0]anull{tail}[a]")
    lossless = out.suffix.lower() == ".mkv"
    out.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg(*inputs, "-filter_complex", ";".join(g), "-map", "0:v:0", "-map", "[a]", "-c:v", "copy",
           *(["-c:a", "pcm_s16le"] if lossless else ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]),
           "-t", f"{D:.3f}", str(out))
    return {"out": str(out.resolve()), "duration_s": round(duration(out), 3), "video_s": round(D, 3),
            "placed": placed, "ducked": bool(duck and has_dlg),
            "loudness": {"dialogue_lufs": dlg_lufs, "final_lufs": loudness(out) if normalize else None,
                         "target_final_lufs": TARGET_LUFS if normalize else None}}
