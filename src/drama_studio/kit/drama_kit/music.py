"""Mix a music bed under a finished cut (clean.mp4) BEFORE captions. Dialogue always wins.

The bed is set relative to the dialogue's measured loudness (level_db, default -13: a ~-27 LUFS bed against -14 LUFS
dialogue), ducked under the voices with a sidechain compressor (about 5 dB more under every line, so roughly 18 dB
under while people talk), faded in and out, looped when the song is shorter than the video and trimmed to the video.
Optional sections=[[start, end], ...] keeps music only in those stretches (montages). The video stream is copied,
the final mix is normalized to -14 LUFS. Returns the out path and the measured loudness of music vs dialogue.
"""
import json, pathlib, re, shutil, tempfile

from .media import MediaError, duration, ffmpeg, has_audio, need, run

TARGET_LUFS = -14.0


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


def _envelope(sections, fade_in, fade_out):
    fi, fo = max(fade_in, 0.01), max(fade_out, 0.01)
    parts = [f"min(1,max(0,(t-{s:.3f})/{fi:.3f}))*min(1,max(0,({e:.3f}-t)/{fo:.3f}))" for s, e in sections]
    return "+".join(parts)


def mix(video, music, out, level_db=-13.0, duck=True, fade_in=1.5, fade_out=1.5, start_at=0.0, sections=None):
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
    gain = round(ref + float(level_db) - mus_lufs, 2)
    env = _envelope(secs, float(fade_in), float(fade_out))
    bed = pathlib.Path(tempfile.mkdtemp(prefix="ds-music-")) / "bed.wav"

    mus = (f"[1:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{D:.3f},asetpts=PTS-STARTPTS,"
           f"volume={gain}dB,volume='{env}':eval=frame[m0]")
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
    inputs = ["-i", str(video)] + (["-stream_loop", "-1"] if loop else []) + ["-ss", f"{start_at:.3f}", "-i", str(music)]
    out.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg(*inputs, "-filter_complex", ";".join(g),
           "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{D:.3f}",
           "-movflags", "+faststart", str(out),
           "-map", "[mb]", "-t", f"{D:.3f}", "-c:a", "pcm_s16le", str(bed))
    bed_lufs = loudness(bed)
    shutil.rmtree(bed.parent, ignore_errors=True)
    final_lufs = loudness(out)
    under = None if (bed_lufs is None or dlg_lufs is None) else round(dlg_lufs - bed_lufs, 1)
    return {"out": str(out.resolve()), "duration_s": round(duration(out), 3), "video_s": round(D, 3),
            "song_s": round(song_s, 2), "looped": loop, "start_at": start_at, "sections": secs, "ducked": bool(duck and has_dlg),
            "music_gain_db": gain, "loudness": {"dialogue_lufs": dlg_lufs, "music_bed_lufs": bed_lufs,
                                                 "music_under_dialogue_db": under, "final_lufs": final_lufs,
                                                 "target_final_lufs": TARGET_LUFS},
            "check": ("dialogue wins" if under is not None and under >= 10 else
                      "music is close to the dialogue: lower level_db" if under is not None else "no dialogue track")}
