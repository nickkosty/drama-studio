"""ffmpeg/ffprobe helpers. Every ffmpeg call gets -nostdin (a background ffmpeg without it can stall at 0% CPU
waiting on the terminal). Encodes use the hardware H.264 encoder when present (VideoToolbox on macOS), else libx264."""
import functools, json, shutil, subprocess


class MediaError(RuntimeError):
    pass


def need(tool):
    if not shutil.which(tool):
        raise MediaError(f"{tool} not found on PATH (install ffmpeg)")


def run(cmd, **kw):
    cmd = list(cmd)
    if cmd and cmd[0] == "ffmpeg" and "-nostdin" not in cmd:
        cmd.insert(1, "-nostdin")
    need(cmd[0])
    r = subprocess.run(cmd, capture_output=True, **kw)
    return r


def ffmpeg(*args, check=True):
    args = [str(a) for a in args]
    if args and args[-1].lower().endswith((".jpg", ".jpeg")) and "-pix_fmt" not in args and "-c:v" not in args:
        # full-range YUV for the mjpeg encoder: without it some inputs (or a window that decodes no frame) fail to
        # open the encoder ("Non full-range YUV is non-standard")
        args = args[:-1] + ["-pix_fmt", "yuvj420p", args[-1]]
    r = run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args])
    if check and r.returncode:
        err = r.stderr.decode("utf-8", "replace") if isinstance(r.stderr, bytes) else r.stderr
        raise MediaError(f"ffmpeg failed: {err[-800:]}")
    return r


def probe(path):
    r = run(["ffprobe", "-v", "error", "-show_entries",
             "stream=index,codec_type,width,height,r_frame_rate:format=duration", "-of", "json", str(path)], text=True)
    if r.returncode:
        raise MediaError(f"ffprobe failed on {path}: {r.stderr[-300:]}")
    return json.loads(r.stdout)


def duration(path):
    return float(probe(path)["format"]["duration"])


def has_audio(path):
    return any(s.get("codec_type") == "audio" for s in probe(path).get("streams", []))


def video_info(path):
    for s in probe(path).get("streams", []):
        if s.get("codec_type") == "video":
            num, _, den = (s.get("r_frame_rate") or "24/1").partition("/")
            fps = float(num) / float(den or 1) if float(den or 1) else 24.0
            return {"w": s["width"], "h": s["height"], "fps": fps}
    raise MediaError(f"no video stream in {path}")


@functools.lru_cache(maxsize=1)
def encoders():
    r = run(["ffmpeg", "-hide_banner", "-encoders"], text=True)
    return r.stdout or ""


@functools.lru_cache(maxsize=1)
def filters():
    r = run(["ffmpeg", "-hide_banner", "-filters"], text=True)
    return r.stdout or ""


def has_filter(name):
    return f" {name} " in filters()


def venc_final():
    """Posting-size encode: x264 CRF 19, preset medium, capped ~3.2 Mb/s (under ~30 MB/min at 1080x1920)."""
    if "libx264" in encoders():
        return ["-c:v", "libx264", "-preset", "medium", "-crf", "19", "-maxrate", "3200k", "-bufsize", "6400k"]
    return ["-c:v", "h264_videotoolbox", "-b:v", "3000k", "-maxrate", "3200k"] if "h264_videotoolbox" in encoders() \
        else ["-c:v", "mpeg4", "-q:v", "3"]


def venc(bitrate="14M"):
    """Hardware encoder args when available (fast, cool laptop), libx264 otherwise."""
    if "h264_videotoolbox" in encoders():
        return ["-c:v", "h264_videotoolbox", "-b:v", bitrate]
    return ["-c:v", "libx264", "-preset", "medium", "-crf", "18"]
