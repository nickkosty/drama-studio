"""Ad breakdown (local) + remix plan.

run(source, project_dir)  URL (TikTok/YouTube/Instagram/Facebook/direct mp4, via yt-dlp) or a local video ->
                          <project>/research/<slug>/: source.mp4, ffprobe info, shot list (ffmpeg scene detection),
                          one frame per shot + a shots sheet + a hook strip (first 3 s), review_pack contact sheets,
                          transcript (faster-whisper word times when installed, else speech spans), breakdown.json and a
                          BREAKDOWN.md template the agent fills by LOOKING at the frames and reading the transcript.
remix(breakdown, facts)   structure + pacing skeleton (beat list with timing proportions) and the rules to write a NEW
                          story on it, with 3 directions on 3 different engines.
"""
import hashlib, json, os, pathlib, re, shutil, subprocess, sys, urllib.parse

from ..kit.drama_kit import captions as k_captions, frames as k_frames, media, review_pack as k_pack
from .stories import ENGINES, tag_engines

SCENE = 0.3
SHEET_MAX_SHOTS = 60        # per shots sheet page (6 x 10, ~3.6k px tall at 200 px tiles)
SHEET_COLS = 6
SHEET_TILE_W = 200
PACK_MAX_WINDOWS = 36       # contact sheets: long videos are sampled into at most this many windows
WHISPER_HINT = ("faster-whisper is not installed, so there are speech spans but no words. Install it once (optional, "
                "~150 MB model download on first use): restart drama-studio from `uvx --from "
                "'drama-studio[transcribe] @ git+https://github.com/nickkosty/drama-studio' drama-studio` (the extra "
                "pins av<18), or `uv tool install --with faster-whisper --with 'av<18' ...` / `pip install "
                "faster-whisper 'av<18'` in the same environment")
WHISPER_FAILED = ("transcription failed ({err}), so this breakdown has speech spans instead of words (the rest of the "
                  "breakdown is complete). {fix}Paste the lines yourself (read the captions on the frames) or fix the "
                  "install and run breakdown_ad again.")
AV_FIX = ("This is PyAV 18+/19 removing an argument faster-whisper uses: reinstall with the [transcribe] extra (it pins "
          "av<18), e.g. add --with 'av<18' to your uvx command. ")
TRANSCRIBE_HEAD_S = 360     # long ads: transcribe the first 6 min ...
TRANSCRIBE_TAIL_S = 120     # ... and the last 2 min (the close); 0/0 = everything
LONG_AD_S = 600             # over 10 min: the smaller whisper model by default
MODEL_DEFAULT = "small.en"
MODEL_LONG = "base.en"
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
BEATS = [  # default proportions when the agent hasn't marked the beats yet
    ("hook", 0.0, 0.08, "Open on conflict mid-action; the first line or image must make a stranger stay."),
    ("setup", 0.08, 0.32, "Who wants what, and what stands in the way. Show it, don't explain it."),
    ("turn", 0.32, 0.55, "The situation flips: a reveal, an accusation, a choice. Stakes go up."),
    ("product_entry", 0.55, 0.72, "The product enters as part of the story (evidence, gift, answer), not as an ad."),
    ("payoff", 0.72, 0.90, "The emotional release: the room turns, the truth lands, someone is seen."),
    ("close", 0.90, 1.0, "One character, own voice: brand + offer + where to buy, with a reason to act now."),
]
REMIX_RULES = [
    "Keep ONLY the structure and pacing: number of beats, where the turn lands, how long the hook is, shots per minute.",
    "New engine details: if you keep the reference's engine, change what the conflict is about and who causes it.",
    "New characters: different names, ages, relationships and jobs. No name from the reference.",
    "New setting: a different room, place, time of day and occasion.",
    "New evidence object: whatever proves the turn must be different from the reference's (and should be your product "
    "or point to it).",
    "New dialogue: write every line yourself from your FACTS and buyer words. No line, phrase or catchphrase from the "
    "reference.",
    "Product claims only from your FACTS.",
    "Run originality_check against the reference transcript before script_check: verdict must be original.",
]


def slug_for(source):
    s = str(source)
    if re.match(r"^https?://", s):
        u = urllib.parse.urlparse(s)
        host = (u.hostname or "web").removeprefix("www.").removeprefix("m.").split(".")[0]
        ident = re.findall(r"[A-Za-z0-9_-]{6,}", u.path + "?" + u.query)
        tail = ident[-1] if ident else hashlib.sha1(s.encode()).hexdigest()[:8]
        return re.sub(r"[^a-z0-9-]+", "-", f"{host}-{tail}".lower()).strip("-")[:60]
    return re.sub(r"[^a-z0-9-]+", "-", pathlib.Path(s).stem.lower()).strip("-")[:60] or "ad"


def download_video(url, dest_dir):
    """yt-dlp into dest_dir/source.<ext> (mp4 preferred). Returns (path, meta). Clear errors, never partial junk."""
    if os.environ.get("DRAMA_STUDIO_OFFLINE") == "1":
        raise RuntimeError("offline mode (DRAMA_STUDIO_OFFLINE=1): no downloads")
    dest_dir = pathlib.Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    try:
        import yt_dlp  # noqa: F401
        cmd = [sys.executable, "-m", "yt_dlp"]
    except ImportError:
        if not shutil.which("yt-dlp"):
            raise RuntimeError("yt-dlp is not installed (pip install yt-dlp, or brew install yt-dlp)") from None
        cmd = ["yt-dlp"]
    cmd += ["--no-playlist", "--no-progress", "--restrict-filenames", "--write-info-json", "--max-filesize", "500M",
            "-f", "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b", "--merge-output-format", "mp4",
            "-o", str(dest_dir / "source.%(ext)s"), "--print", "after_move:filepath", url]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900, stdin=subprocess.DEVNULL)
    if r.returncode:
        err = (r.stderr or r.stdout or "").strip().splitlines()
        msg = next((x for x in reversed(err) if "ERROR" in x), err[-1] if err else "unknown error")
        raise RuntimeError(f"download failed (yt-dlp): {msg[:400]}. If the post is private, login-only or "
                           f"region-locked, download it yourself and pass the local file path instead.")
    path = next((pathlib.Path(x.strip()) for x in reversed(r.stdout.splitlines()) if x.strip()), None)
    if not path or not path.is_file():
        found = [p for p in dest_dir.glob("source.*") if p.suffix.lower() in VIDEO_EXT]
        if not found:
            raise RuntimeError("download finished but no video file was written (is it an image post?)")
        path = found[0]
    meta = {}
    info = dest_dir / "source.info.json"
    if info.is_file():
        try:
            j = json.loads(info.read_text())
            meta = {k: j.get(k) for k in ("title", "webpage_url", "extractor", "duration", "upload_date")
                    if j.get(k) is not None}
        except ValueError:
            pass
        info.unlink(missing_ok=True)
    return path, meta


def parse_scene_times(stderr, min_gap=0.2):
    """pts_time values from ffmpeg select='gt(scene,X)',showinfo stderr; drops near-zero and too-close repeats."""
    out = []
    for line in (stderr or "").splitlines():
        m = re.search(r"pts_time:\s*([\d.]+)", line)
        if m:
            t = float(m.group(1))
            if t > min_gap and (not out or t - out[-1] >= min_gap):
                out.append(t)
    return out


def shots_from_cuts(cuts, duration, min_len=0.25):
    bounds = [0.0] + [c for c in cuts if 0 < c < duration] + [duration]
    shots = []
    for a, b in zip(bounds, bounds[1:]):
        if b - a < min_len and shots:
            shots[-1]["end"] = round(b, 3)
            continue
        shots.append({"start": round(a, 3), "end": round(b, 3)})
    for i, s in enumerate(shots, 1):
        s["n"], s["len"] = i, round(s["end"] - s["start"], 3)
    return shots


def detect_shots(video, threshold=SCENE):
    r = media.run(["ffmpeg", "-nostdin", "-i", str(video), "-vf", f"select='gt(scene,{threshold})',showinfo",
                   "-an", "-f", "null", "-"], text=True)
    return parse_scene_times(r.stderr)


def pacing(shots, duration, speech=None, words=None):
    lens = sorted(s["len"] for s in shots) or [duration]
    p = {"total_s": round(duration, 2), "shots": len(shots),
         "shots_per_min": round(len(shots) / max(duration, 0.1) * 60, 1),
         "avg_shot_s": round(sum(lens) / len(lens), 2), "median_shot_s": round(lens[len(lens) // 2], 2),
         "shortest_shot_s": round(lens[0], 2), "longest_shot_s": round(lens[-1], 2),
         "first_cut_s": shots[1]["start"] if len(shots) > 1 else None,
         "shots_in_first_3s": sum(1 for s in shots if s["start"] < 3.0)}
    if speech:
        talk = sum(x["e"] - x["s"] for x in speech)
        p["speech_share"] = round(talk / max(duration, 0.1), 2)
        p["first_sound_s"] = speech[0]["s"] if speech else None
    if words:
        p["words"] = len(words)
        p["words_per_min"] = round(len(words) / max(duration, 0.1) * 60, 1)
        p["first_word_s"] = words[0]["s"]
    return p


def _lines(words):
    out, cur = [], []
    for w in words:
        if cur and (w["s"] - cur[-1]["e"] > 0.45 or cur[-1]["w"][-1:] in ".?!"):
            out.append({"s": cur[0]["s"], "e": cur[-1]["e"], "text": " ".join(x["w"] for x in cur)})
            cur = []
        cur.append(w)
    if cur:
        out.append({"s": cur[0]["s"], "e": cur[-1]["e"], "text": " ".join(x["w"] for x in cur)})
    return out


def _is_expiring(u):
    return bool(re.search(r"fbcdn\.net|cdninstagram|tiktokcdn|[?&](?:oe|expires?|x-expires)=", str(u or "")))


def _md(bd):
    p, st = bd["pacing"], bd["shots"]
    tr = bd["transcript"]
    ad = bd.get("ad") or {}
    if ad:
        title = f"{ad.get('page') or 'unknown advertiser'}, ad {ad.get('id')}"
        src = [f"Ad Library: {ad.get('ad_library_url') or '?'}  ",
               "Board: " + ", ".join(x for x in (ad.get("page"), f"{ad['days_live']} days live" if ad.get("days_live")
                                                 is not None else "", f"{ad.get('copies', 1)} copies") if x) + "  "]
    else:
        title = bd["source_meta"].get("title") or bd["slug"]
        src = [f"Source: {bd['source'] if not _is_expiring(bd['source']) else bd['source'][:80] + '... (expiring media URL)'}  "]
    sheets = bd.get("shots_sheets") or [bd["shots_sheet"]]
    vid = (f"Video: deleted after the breakdown to save disk ({bd.get('video_deleted_mb', '?')} MB; keep_video=true keeps "
           f"it)  " if bd.get("video_deleted") else f"Video: `{bd['video']}`  ")
    L = [f"# Breakdown: {title}", "", *src, vid,
         f"Shots sheet{'s' if len(sheets) > 1 else ''}: " + ", ".join(f"`{x}`" for x in sheets) + "  ",
         f"Hook strip (0-3 s): `{bd['hook_strip']}`  ",
         f"Contact sheets: `{bd['pack']['out']}` ({bd['pack']['windows']} windows"
         + (f", sampled every {bd['pack'].get('window_s')} s" if bd["pack"].get("sampled") else "") + ")", "",
         "<!-- Fill every <...> by LOOKING at the frames (open the sheets) and reading the transcript. Describe what "
         "happens in neutral, generic terms. This is for learning structure, not for copying. -->", "",
         "## Pacing (measured)",
         f"- Length {p['total_s']} s, {p['shots']} shots, {p['shots_per_min']} shots/min, avg shot {p['avg_shot_s']} s "
         f"(median {p['median_shot_s']}, shortest {p['shortest_shot_s']}, longest {p['longest_shot_s']})",
         f"- Shots in the first 3 s: {p['shots_in_first_3s']}; first cut at {p['first_cut_s']} s"]
    if "words_per_min" in p:
        L.append(f"- {p['words']} words, {p['words_per_min']} words/min, first word at {p['first_word_s']} s")
    if "speech_share" in p:
        L.append(f"- Speech {int(p['speech_share'] * 100)}% of the runtime, first sound at {p['first_sound_s']} s")
    L += ["", "## Beats (fill in; timestamps in seconds)",
          "- Hook (0-3 s): <what we see + the first line; why a stranger keeps watching>",
          "- Setup: <start-end s: who wants what, what's in the way>",
          "- The turn: <timestamp: what flips and how it is shown>",
          "- Product entry: <timestamp + how: evidence / gift / answer / insert shot; how long it is on screen>",
          "- Payoff: <start-end s: the emotional release>",
          "- Close / CTA: <start-end s: who says it, to camera or not, offer + where to buy, reason to act now>",
          "", "## Who / where",
          "- People: <count, roles and relationships (no names needed)>",
          "- Places: <rooms/locations, time of day>",
          "- Evidence object: <the thing that proves the turn>",
          "- Engine: <ONE engine id from this list (optionally `+ second_id`): " + " | ".join(ENGINES) + ">"
          + (f" (transcript hints: {', '.join(bd['engine_hints'])})" if bd["engine_hints"] else ""),
          "", "## Shots", "", "| # | start | end | len | frame | said |", "|---|---|---|---|---|---|"]
    for s in st:
        said = " / ".join(s.get("said", []))[:120].replace("|", "/")
        L.append(f"| {s['n']} | {s['start']} | {s['end']} | {s['len']} | `{pathlib.Path(s['frame']).name}` | {said} |")
    L += ["", "## Transcript", ""]
    if tr.get("note"):
        L += [f"> {tr['note']}", ""]
    if tr.get("lines"):
        L += [f"- {x['s']:.1f}-{x['e']:.1f}s: {x['text']}" for x in tr["lines"]]
    else:
        L += [f"<{tr.get('todo', 'paste the transcript here')}>"]
    L += ["", "## What to keep / what to change (for remix_plan)",
          "- Keep: <structure and pacing only: beat order, where the turn lands, hook length, shot rhythm>",
          "- Change: <engine details, characters, setting, evidence object, every line of dialogue>", ""]
    return "\n".join(L)


def shots_sheets(fd, n_shots, out, max_shots=SHEET_MAX_SHOTS, cols=SHEET_COLS, tile_w=SHEET_TILE_W):
    """One frame per shot -> shots.jpg (+ shots-02.jpg ...): pages of at most max_shots so long videos stay readable
    (each page <= ~4000 px tall for vertical video)."""
    out = pathlib.Path(out)
    for old in out.glob("shots-*.jpg"):
        old.unlink()
    pages = []
    for pi, start in enumerate(range(0, max(n_shots, 1), max_shots)):
        n = min(max_shots, n_shots - start) if n_shots else 1
        c = min(cols, max(1, n))
        r = (n + c - 1) // c
        dest = out / ("shots.jpg" if pi == 0 else f"shots-{pi + 1:02d}.jpg")
        media.ffmpeg("-framerate", "1", "-start_number", str(start + 1), "-i", str(fd / "shot%03d.png"), "-frames:v",
                     "1", "-vf", f"scale={tile_w}:-2,tile={c}x{r}:padding=4:color=black", "-q:v", "3", str(dest))
        pages.append(str(dest))
    return pages


def _video_files(d):
    return [p for p in pathlib.Path(d).glob("source.*") if p.suffix.lower() in VIDEO_EXT or ".part" in p.name
            or re.match(r"source\.f\d+", p.name)]


def delete_downloads(d):
    """Remove downloaded source video files (source.mp4, yt-dlp parts) from a breakdown folder -> MB freed."""
    freed = 0
    for p in _video_files(d):
        try:
            freed += p.stat().st_size
            p.unlink()
        except OSError:
            pass
    return round(freed / 1e6, 1)


def disk_mb(d):
    d = pathlib.Path(d)
    if not d.exists():
        return 0.0
    return round(sum(p.stat().st_size for p in d.rglob("*") if p.is_file()) / 1e6, 1)


def pick_model(dur, whisper_model="auto"):
    m = str(whisper_model or "auto").strip()
    if m.lower() != "auto":
        return m
    return MODEL_LONG if dur > LONG_AD_S else MODEL_DEFAULT


def transcribe_windows(dur, head_s=TRANSCRIBE_HEAD_S, tail_s=TRANSCRIBE_TAIL_S):
    """[(start, length)] to transcribe. Long ads: the first head_s + the last tail_s (one window when that already
    covers almost everything, or head_s/tail_s are 0)."""
    head_s, tail_s = float(head_s or 0), float(tail_s or 0)
    if head_s <= 0 and tail_s <= 0 or dur <= head_s + tail_s + 30:
        return [(0.0, None)]
    out = [(0.0, head_s)] if head_s > 0 else []
    if tail_s > 0:
        out.append((round(max(head_s, dur - tail_s), 3), None))
    return out


def _whisper(video, out, dur, model, device, head_s, tail_s, words_fn=None):
    """-> (words, note). Transcribes the windows from transcribe_windows and merges them into out/words.json."""
    fn = words_fn or k_captions.words
    wins = transcribe_windows(dur, head_s, tail_s)
    allw = []
    for i, (a, ln) in enumerate(wins):
        part = out / (f"words.part{i}.json" if len(wins) > 1 else "words.json")
        fn(str(video), str(part), model, start=a, length=ln, device=device)
        allw += json.loads(part.read_text()).get("words", [])
        if len(wins) > 1:
            part.unlink(missing_ok=True)
    allw.sort(key=lambda w: w["s"])
    (out / "words.json").write_text(json.dumps({"words": allw}, indent=0))
    note = ""
    if len(wins) > 1:
        cov = " and ".join(f"{a:.0f}-{(a + ln) if ln else dur:.0f} s" for a, ln in wins)
        note = (f"Long ad ({dur / 60:.1f} min): transcribed {cov} only, to keep it fast (model {model}); the middle has "
                f"no words. breakdown_ad transcribe_head_s=0 transcribe_tail_s=0 transcribes all of it.")
    elif model != MODEL_DEFAULT:
        note = f"transcribed with the {model} model (faster on long ads)"
    return allw, note


def run(source, project_dir="", slug="", threshold=SCENE, transcribe="auto", whisper_model="auto",
        downloader=None, out_dir=None, ad=None, keep_video=False, transcribe_head_s=TRANSCRIBE_HEAD_S,
        transcribe_tail_s=TRANSCRIBE_TAIL_S, device="auto", words_fn=None):
    """ad: the board row this video came from (id, page, days_live, copies, ad_library_url): the breakdown is titled
    and cited by it instead of the (expiring) media URL. keep_video=False (default): a DOWNLOADED video is deleted
    after the breakdown (frames, sheets and transcript stay) and also when the breakdown fails; a local file you
    passed is never deleted. Transcription never fails the breakdown: on any error it falls back to speech spans."""
    src_s = str(source or "").strip()
    if not src_s:
        raise ValueError("source is required: a video URL or a local file path")
    is_url = bool(re.match(r"^https?://", src_s))
    if not is_url:
        local = pathlib.Path(src_s).expanduser()
        if not local.is_file():
            raise ValueError(f"source is not a URL and no such file: {src_s}")
    s = re.sub(r"[^a-z0-9-]+", "-", (slug or slug_for(src_s)).lower()).strip("-") or "ad"
    root = pathlib.Path(project_dir).expanduser() if project_dir else (
        pathlib.Path(src_s).expanduser().resolve().parent if not is_url else pathlib.Path.home() / "drama-studio")
    out = (pathlib.Path(out_dir).expanduser() if out_dir else root / "research" / s).resolve()
    out.mkdir(parents=True, exist_ok=True)
    meta = {}
    if is_url:
        try:
            video, meta = (downloader or download_video)(src_s, out)
        except Exception:
            if not keep_video:
                delete_downloads(out)
            raise
    else:
        video = pathlib.Path(src_s).expanduser().resolve()
    video = pathlib.Path(video)
    owned = is_url and video.resolve().parent == out   # we downloaded it: ours to delete
    try:
        res = _analyze(video, out, s, src_s, meta, threshold, transcribe, whisper_model, ad, transcribe_head_s,
                       transcribe_tail_s, device, words_fn)
    except Exception:
        if owned and not keep_video:
            delete_downloads(out)
        raise
    bd = res.pop("_bd")
    if owned and not keep_video:
        bd["video_deleted_mb"] = delete_downloads(out)
        bd["video_deleted"] = True
        res["video_deleted"] = True
        res["video"] = None
    (out / "breakdown.json").write_text(json.dumps(bd, indent=1))
    (out / "BREAKDOWN.md").write_text(_md(bd), encoding="utf-8")
    res["disk_mb"] = disk_mb(out)
    return res


def _analyze(video, out, s, src_s, meta, threshold, transcribe, whisper_model, ad, head_s, tail_s, device, words_fn):
    media.need("ffprobe")
    info = media.probe(video)
    vi = media.video_info(video)
    dur = media.duration(video)
    cuts = detect_shots(video, threshold)
    shots = shots_from_cuts(cuts, dur)
    fd = out / "frames"
    if fd.exists():
        shutil.rmtree(fd)
    fd.mkdir()
    for sh in shots:
        t = sh["start"] + sh["len"] / 2
        sh["frame"] = k_frames._png(video, t, fd / f"shot{sh['n']:03d}.png", 360)
    sheets = shots_sheets(fd, len(shots), out)
    sheet = pathlib.Path(sheets[0])
    hook = out / "hook-0-3s.jpg"
    hook_len = min(3.0, dur)
    media.ffmpeg("-t", f"{hook_len:.3f}", "-i", str(video), "-vf",
                 f"fps={8 / max(hook_len, 0.1):.4f},scale=200:-2,tile=8x1:padding=2:color=black", "-frames:v", "1",
                 "-q:v", "3", str(hook))
    # transcript: never fails the breakdown (whisper errors fall back to speech spans with a clear message)
    tmode = (transcribe or "auto").lower()
    tr, words, speech = {"mode": "none"}, None, None
    has_audio = media.has_audio(video)
    failed = ""
    if tmode in ("auto", "whisper") and has_audio:
        if words_fn or k_captions.has_whisper():
            model = pick_model(dur, whisper_model)
            try:
                words, note = _whisper(video, out, dur, model, device, head_s, tail_s, words_fn)
                tr = {"mode": "faster-whisper", "path": str(out / "words.json"), "lines": _lines(words),
                      "model": model}
                if note:
                    tr["note"] = note
                if len(transcribe_windows(dur, head_s, tail_s)) > 1:
                    tr["windows"] = [[a, (a + ln) if ln else round(dur, 3)]
                                     for a, ln in transcribe_windows(dur, head_s, tail_s)]
            except Exception as e:  # noqa: BLE001 - PyAV / model download / anything: keep going
                words = None
                err = str(e).strip().splitlines()[0][:200] if str(e).strip() else type(e).__name__
                failed = WHISPER_FAILED.format(err=err, fix=AV_FIX if "metadata_errors" in str(e) else "")
        elif tmode == "whisper":
            raise RuntimeError(WHISPER_HINT + "; or use transcribe=auto")
    if tr["mode"] == "none" and tmode != "none" and has_audio:
        sp = out / "speech.json"
        speech = k_captions.speech(str(video), str(sp)).get("spans", [])
        tr = {"mode": "silencedetect", "path": str(sp), "spans": speech,
              "todo": (("transcription failed: " if failed else "no transcriber installed: ")
                       + "transcribe source audio yourself (any transcriber, or read the captions on the frames) and "
                       "paste the lines with timestamps here; or " + ("fix the install" if failed else
                                                                      "install faster-whisper")
                       + " and run breakdown_ad again"), "install": WHISPER_HINT}
        if failed:
            tr["whisper_error"] = failed
            tr["note"] = failed
    elif tr["mode"] == "none":
        tr["todo"] = "no audio track (or transcribe=none): write what is on screen (text cards) here"
    for sh in shots:
        if tr.get("lines"):
            sh["said"] = [x["text"] for x in tr["lines"] if x["s"] < sh["end"] and x["e"] > sh["start"]]
        elif speech:
            sh["speech_s"] = round(sum(max(0.0, min(x["e"], sh["end"]) - max(x["s"], sh["start"])) for x in speech), 2)
    pk = k_pack.build(str(video), str(out / "pack"), 4.0, 5.0, None, tr.get("path") if words else None, None,
                      max_windows=PACK_MAX_WINDOWS)
    text = " ".join(x["text"] for x in tr.get("lines", []))
    bd = {"slug": s, "source": src_s, "source_meta": meta, "video": str(video), "dir": str(out),
          "info": {"w": vi["w"], "h": vi["h"], "fps": round(vi["fps"], 3), "duration": round(dur, 3),
                   "has_audio": has_audio,
                   "streams": [x.get("codec_type") for x in info.get("streams", [])]},
          "scene_threshold": threshold, "shots": shots, "pacing": pacing(shots, dur, speech, words),
          "shots_sheet": str(sheet), "shots_sheets": sheets, "hook_strip": str(hook),
          "pack": {"out": pk["out"], "windows": pk["windows"], "sheets": pk["sheets"], "sampled": pk.get("sampled"),
                   "window_s": pk.get("window_s")},
          "transcript": tr, "engine_hints": [t["engine"] for t in tag_engines(text)][:3] if text else [],
          "beats": {k: None for k, *_ in BEATS},
          **({"ad": ad} if ad else {}),
          "engine": None,
          "fill_in": "Open shots_sheet, hook_strip and the pack sheets, read the transcript, then fill BREAKDOWN.md. "
                     "Optionally set beats {hook, setup, turn, product_entry, payoff, close} to [start, end] seconds "
                     "and engine (one engine id) in this file: remix_plan uses them."}
    md = out / "BREAKDOWN.md"
    res = {"dir": str(out), "video": str(video), "breakdown_json": str(out / "breakdown.json"),
           "breakdown_md": str(md), "shots_sheet": str(sheet), "shots_sheets": sheets, "hook_strip": str(hook),
           "frames": [x["frame"] for x in shots],
           "pack_sheets": pk["sheets"], "stats": bd["pacing"], "shots": len(shots), "transcript_mode": tr["mode"],
           "transcript_text": text, "transcript_lines": tr.get("lines") or [], "engine_hints": bd["engine_hints"],
           "source_meta": meta, **({"ad": ad} if ad else {}),
           **({"install_hint": WHISPER_HINT} if tr["mode"] == "silencedetect" and not failed else {}),
           **({"transcription_failed": failed} if failed else {}),
           **({"transcript_note": tr["note"]} if tr.get("note") and not failed else {}),
           "next": ("open shots_sheet, hook_strip and the pack sheets and LOOK; read the transcript; fill every <...> "
                    "in BREAKDOWN.md; then remix_plan breakdown_path=<breakdown_json> with your FACTS"
                    + ("" if tr.get("lines") else ". No transcript: write the lines yourself (see transcript.todo)")),
           "_bd": bd}
    return res


# ---------------------------------------------------------------- remix

def _beats_from(bd):
    dur = float(bd.get("pacing", {}).get("total_s") or bd.get("info", {}).get("duration") or 0) or 30.0
    marked = bd.get("beats") or {}
    cuts = [s["start"] for s in bd.get("shots", [])[1:]]
    out = []
    for name, a, b, goal in BEATS:
        m = marked.get(name)
        if isinstance(m, (list, tuple)) and len(m) == 2 and m[1] is not None:
            s, e, how = float(m[0]), float(m[1]), "marked"
        else:
            s, e, how = a * dur, b * dur, "default"
            if cuts and name != "hook":
                s = min(cuts, key=lambda c: abs(c - s)) if abs(min(cuts, key=lambda c: abs(c - s)) - s) < dur * 0.06 else s
        out.append({"beat": name, "start_s": round(s, 2), "end_s": round(e, 2), "goal": goal, "source": how})
    for x, nxt in zip(out, out[1:]):
        if x["source"] == "default":
            x["end_s"] = nxt["start_s"] if nxt["start_s"] > x["start_s"] else x["end_s"]
    for x in out:
        x["share"] = round(max(0.0, x["end_s"] - x["start_s"]) / dur, 3)
        x["shots"] = sum(1 for s in bd.get("shots", []) if x["start_s"] <= s["start"] < x["end_s"])
    return out, dur


def _seed(*xs):
    return int(hashlib.sha1("|".join(map(str, xs)).encode()).hexdigest(), 16)


def remix(bd, facts_text="", engines=None, target_s=0, ref_names=(), prefer=(), avoid=()):
    """prefer/avoid: the member's engines from STYLE.md. Preferred engines rank first, avoided ones last, and one
    direction always comes from outside the preferred set so the plan stays broad."""
    from .product import OCCASIONS, ANGLE_HINTS
    from .scriptfmt import parse_facts
    beats, dur = _beats_from(bd)
    tgt = float(target_s or dur)
    for b in beats:
        b["target_s"] = round(b["share"] * tgt, 1)
    facts = parse_facts(facts_text)
    product = facts.get("product", "your product")
    buyer = facts.get("buyer", "")
    ref_engine = bd.get("engine") or (bd.get("engine_hints") or [None])[0]
    chosen = [e for e in (engines or []) if e in ENGINES]
    # rank the rest by fit to FACTS (occasions + engine keywords in FACTS), break ties by a per-member seed so two
    # members with different FACTS get different directions
    score = {e: 0.0 for e in ENGINES}
    ftext = facts_text or ""
    for t in tag_engines(ftext):
        score[t["engine"]] += 2
    for occ, rx in OCCASIONS.items():
        if re.search(r"\b(?:" + rx + r")\b", ftext, re.I):
            for e in ANGLE_HINTS.get(occ, []):
                score[e] += 1
    prefer = [e for e in (prefer or []) if e in ENGINES]
    avoid = [e for e in (avoid or []) if e in ENGINES and e not in chosen]
    for e in prefer:
        score[e] += 10
    for e in avoid:
        score[e] -= 20
    seed = _seed(facts.get("brand", ""), product, buyer, bd.get("slug", ""))
    order = sorted(ENGINES, key=lambda e: (-score[e], (seed >> (list(ENGINES).index(e) * 4)) & 0xFFFF))
    forced = list(chosen)
    for e in order:
        if len(chosen) >= 3:
            break
        if e not in chosen and e != ref_engine:
            chosen.append(e)
    chosen = chosen[:3]
    if prefer and all(e in prefer for e in chosen):
        out = next((e for e in order if e not in prefer and e not in avoid and e != ref_engine and e not in chosen), None)
        if out:
            i = max((j for j, e in enumerate(chosen) if e not in forced), default=len(chosen) - 1)
            chosen[i] = out
    dirs = []
    for e in chosen:
        en = ENGINES[e]
        dirs.append({"engine": e, "name": en["name"], "core_conflict": en["core_conflict"],
                     "who_wants_what": en["who_wants_what"], "turn": en["typical_turn"],
                     "product_drives_plot": en["product_role"].replace("The product", f"The {product}"),
                     "hook_types": en["hook_types"],
                     "make_it_yours": [f"Pick people who would really buy a {product}" + (f" ({buyer})" if buyer else "")
                                       + ", none from the reference.",
                                       "Pick a setting and occasion the reference doesn't use.",
                                       f"The evidence object at the turn is the {product} or points to it."],
                     "beat_map": {b["beat"]: f"{b['target_s']}s" for b in beats}})
        if prefer:
            dirs[-1]["your_style"] = e in prefer
            if e not in prefer:
                dirs[-1]["outside_your_style"] = ("outside your preferred engines on purpose: one fresh direction keeps "
                                                  "your ads broad; skip it if it doesn't fit")
    p = bd.get("pacing", {})
    return {"reference": {"slug": bd.get("slug"), "length_s": round(dur, 1), "shots": p.get("shots"),
                          "shots_per_min": p.get("shots_per_min"), "avg_shot_s": p.get("avg_shot_s"),
                          "engine": ref_engine, "names_to_avoid": sorted(ref_names)},
            "target_length_s": round(tgt, 1),
            "skeleton": beats,
            "pacing_targets": {"shots_per_min": p.get("shots_per_min"), "avg_shot_s": p.get("avg_shot_s"),
                               "hook_s": beats[0]["target_s"],
                               "note": "match the rhythm, not the shots: same cut density, your own images"},
            "rules": REMIX_RULES, "directions": dirs,
            "next": ("pick ONE direction with the member, write SCRIPT.md on the skeleton, then originality_check "
                     "script vs the reference transcript (must be original), then script_check")}


def reference_names(bd):
    from .originality import names
    text = " ".join(x["text"] for x in bd.get("transcript", {}).get("lines", []))
    return names(text) if text else set()
