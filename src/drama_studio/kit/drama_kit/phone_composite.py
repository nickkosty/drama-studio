"""Phone in hand: lay the order-flow screen recording into a rendered take where the character holds a phone with a
solid green screen (build_phone_hold_prompt makes that take). Free, local.

  1. find the green screen: largest green quad on sampled frames (a thumb over a corner is fine), or your `corners`;
     a phone that drifts is tracked (corners interpolated per frame), a still one is locked.
  2. key it: ffmpeg chromakey on the take, limited to the screen area (green clothes elsewhere stay), green spill on
     the edges pulled to neutral.
  3. lay the screen in: perspective-warped per frame, slightly softened and dimmed to sit in the shot, a faint glare.
     The take's audio is kept.

composite(take, screen, out, ...) -> {out, corners, tracked, ...}
"""
import json, pathlib, shutil, statistics, subprocess, tempfile
from . import media
from .phone_insert import green_quad


class NoGreen(ValueError):
    pass


def _solve(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        if abs(M[p][c]) < 1e-12:
            raise ValueError("degenerate screen corners")
        M[c], M[p] = M[p], M[c]
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]
                M[r] = [x - f * y for x, y in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] for i in range(n)]


def persp_coeffs(dst, src):
    """Pillow PERSPECTIVE coefficients mapping output points dst[i] -> input points src[i] (4 pairs)."""
    A, b = [], []
    for (x, y), (u, v) in zip(dst, src):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        b.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        b.append(v)
    return _solve(A, b)


def _frame_png(video, t, path):
    media.ffmpeg("-ss", f"{max(0.0, t):.3f}", "-i", str(video), "-frames:v", "1", str(path))
    return path


def track(take, w, h, dur, samples=None):
    """[(t, quad|None, key)] on evenly spaced frames."""
    n = samples or max(3, min(16, int(dur * 3)))
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="ds-pc-"))
    out = []
    try:
        for i in range(n):
            t = (i + 0.5) * dur / n
            png = _frame_png(take, t, tmp / f"f{i}.png")
            try:
                q, key = green_quad(png, w, h)
                out.append((t, q, key))
            except ValueError:
                out.append((t, None, None))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def _fill(track_pts):
    """Occluded samples take the nearest found quad."""
    found = [(t, q) for t, q, _ in track_pts if q]
    return [(t, q or min(found, key=lambda f: abs(f[0] - t))[1]) for t, q, _ in track_pts]


def _quad_at(pts, t):
    if t <= pts[0][0]:
        return pts[0][1]
    for (t0, q0), (t1, q1) in zip(pts, pts[1:]):
        if t <= t1:
            u = (t - t0) / max(t1 - t0, 1e-6)
            return [[a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u] for a, b in zip(q0, q1)]
    return pts[-1][1]


def composite(take, screen, out, *, corners=None, at=0.0, similarity=0.22, blend=0.1, soften=0.7, glare=0.10,
              dim=0.9, samples=None):
    """take: the green-screen hold take (video). screen: the screen recording (phone_flow) or any image/video.
    corners: [[x,y] tl, tr, br, bl] in take pixels (else found + tracked). at: seconds into the take where the
    screen recording starts (before it: its first frame; after its end: its last frame)."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    take, screen, out = pathlib.Path(take), pathlib.Path(screen), pathlib.Path(out).resolve()
    for p, what in ((take, "take"), (screen, "screen")):
        if not p.is_file():
            raise ValueError(f"{what} not found: {p}")
    vi = media.video_info(take)
    W, H, fps = vi["w"], vi["h"], vi["fps"] or 24.0
    dur = media.duration(take)
    N = max(1, int(round(dur * fps)))
    if corners:
        if len(corners) != 4:
            raise ValueError("corners must be 4 points: top-left, top-right, bottom-right, bottom-left")
        quad = [[float(x), float(y)] for x, y in corners]
        pts, tracked = [(0.0, quad)], False
        tp = track(take, W, H, dur, 3)
        key = next((k for _, q, k in tp if k), "0x00FF00")
    else:
        tp = track(take, W, H, dur, samples)
        if not any(q for _, q, _ in tp):
            raise NoGreen(f"no green screen found in the take (checked {len(tp)} frames). The phone screen must be "
                          "flat, bright green (#00FF00) and facing the camera: re-render the hold take (build_phone_"
                          "hold_prompt), or pass corners=[[x,y] top-left, top-right, bottom-right, bottom-left]")
        pts = _fill(tp)
        keys = [k for _, q, k in tp if k]
        key = keys[len(keys) // 2]
        med = [[statistics.median(q[i][j] for _, q in pts) for j in (0, 1)] for i in range(4)]
        dev = max(abs(q[i][j] - med[i][j]) for _, q in pts for i in range(4) for j in (0, 1))
        tracked = dev > 0.004 * max(W, H)
        if not tracked:
            pts = [(0.0, med)]
    # screen frames at the take's fps and the screen's own size, held before/after
    sv = media.video_info(screen) if screen.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp") else None
    if sv:
        SW, SH = sv["w"] - sv["w"] % 2, sv["h"] - sv["h"] % 2
        scmd = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(screen), "-vf",
                f"fps={fps:.4f},scale={SW}:{SH},tpad=start_duration={max(0.0, at):.3f}:start_mode=clone:"
                f"stop_mode=clone:stop_duration={dur + 1:.3f},format=rgb24", "-frames:v", str(N), "-f", "rawvideo", "-"]
    else:
        im = Image.open(screen)
        SW, SH = im.size
        scmd = None
    kr, kg, kb = int(key[2:4], 16), int(key[4:6], 16), int(key[6:8], 16)
    kcmd = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(take), "-vf",
            f"format=yuva444p,chromakey=color=0x{kr:02X}{kg:02X}{kb:02X}:similarity={similarity}:blend={blend},"
            "alphaextract,format=gray", "-frames:v", str(N), "-f", "rawvideo", "-"]
    tcmd = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(take), "-vf", "format=rgb24", "-frames:v", str(N),
            "-f", "rawvideo", "-"]
    out.parent.mkdir(parents=True, exist_ok=True)
    tmpv = out.with_name(out.stem + ".video-only.mp4")
    ecmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
            "-r", f"{fps:.4f}", "-i", "-", *media.venc("12M"), "-pix_fmt", "yuv420p", str(tmpv)]
    # glare: a faint diagonal sheen in screen space (it moves with the phone)
    sheen = Image.new("L", (SW, SH), 0)
    d = ImageDraw.Draw(sheen)
    for i in range(SW + SH):
        a = max(0.0, 1 - abs(i - 0.35 * (SW + SH)) / (0.25 * (SW + SH)))
        d.line([(i, 0), (i - SH, SH)], fill=int(255 * glare * a * a))
    sheen = sheen.filter(ImageFilter.GaussianBlur(SW / 30))
    white = Image.new("RGB", (SW, SH), (255, 255, 255))
    lut = [int(10 + v * dim * 0.97) for v in range(256)] * 3
    procs = [subprocess.Popen(c, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for c in (tcmd, kcmd)]
    sp = subprocess.Popen(scmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE) if scmd else None
    enc = subprocess.Popen(ecmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    cur = None
    if not sp:
        cur = Image.composite(white, Image.open(screen).convert("RGB").resize((SW, SH)), sheen).point(lut)
        if soften:
            cur = cur.filter(ImageFilter.GaussianBlur(soften * SW / 780))
    src_pts = [(0, 0), (SW, 0), (SW, SH), (0, SH)]
    pad = max(2, round(0.008 * max(W, H)))
    area, n = None, 0
    try:
        while n < N:
            tb = procs[0].stdout.read(W * H * 3)
            kbuf = procs[1].stdout.read(W * H)
            if len(tb) < W * H * 3 or len(kbuf) < W * H:
                break
            frame = Image.frombytes("RGB", (W, H), tb)
            alpha = Image.frombytes("L", (W, H), kbuf)          # 255 = keep the take, 0 = green
            if sp:
                sb = sp.stdout.read(SW * SH * 3)
                if len(sb) == SW * SH * 3:      # (else hold the last screen frame)
                    cur = Image.composite(white, Image.frombytes("RGB", (SW, SH), sb), sheen).point(lut)
                    if soften:
                        cur = cur.filter(ImageFilter.GaussianBlur(soften * SW / 780))
            if cur is None:
                break
            still_scr = cur
            q = _quad_at(pts, n / fps)
            if area is None or tracked:
                cx, cy = sum(p[0] for p in q) / 4, sum(p[1] for p in q) / 4
                big = [(cx + (x - cx) * (1 + pad / max(1.0, abs(x - cx))), cy + (y - cy) * (1 + pad / max(1.0, abs(y - cy))))
                       for x, y in q]      # the quad grown ~pad px outward (rounded green corners stay inside)
                area = Image.new("L", (W, H), 0)
                ImageDraw.Draw(area).polygon(big, fill=255)
            screen_mask = ImageChops.multiply(ImageChops.invert(alpha), area)   # green AND inside the screen
            warped = still_scr.transform((W, H), Image.Transform.PERSPECTIVE, persp_coeffs(q, src_pts),
                                         Image.Resampling.BICUBIC, fillcolor=(0, 0, 0))
            r, g, b = frame.split()                                # despill the screen edges (green fringe)
            despilled = Image.merge("RGB", (r, ImageChops.darker(g, ImageChops.lighter(r, b)), b))
            frame = Image.composite(despilled, frame, area)
            frame = Image.composite(warped, frame, screen_mask)
            enc.stdin.write(frame.tobytes())
            n += 1
        enc.stdin.close()
        err = enc.stderr.read().decode("utf-8", "replace")
        if enc.wait():
            raise media.MediaError(f"encoding failed: {err[-400:]}")
    finally:
        for p in procs + ([sp] if sp else []):
            p.kill()
            p.wait()
    if n == 0:
        tmpv.unlink(missing_ok=True)
        raise media.MediaError("could not read frames from the take")
    if media.has_audio(take):
        media.ffmpeg("-i", str(tmpv), "-i", str(take), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
                     "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out))
        tmpv.unlink(missing_ok=True)
    else:
        tmpv.replace(out)
    return {"out": str(out), "frames": n, "duration_s": round(n / fps, 3), "size": f"{W}x{H}", "fps": fps,
            "tracked": tracked, "key_color": key, "samples": len(pts),
            "corners": [[round(x, 1), round(y, 1)] for x, y in pts[len(pts) // 2][1]], "screen_starts_at": at}


def synthetic_take(out, w=720, h=1280, secs=4.0, fps=24, move=True, green_shirt=True):
    """Test clip: a hand-held phone with a flat green screen (slightly tilted, a thumb over its edge, gentle drift),
    a green shirt patch outside the phone that must survive the key. No AI."""
    from PIL import Image, ImageDraw, ImageFilter
    import math
    out = pathlib.Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    bg = Image.new("RGB", (w, h))
    dd = ImageDraw.Draw(bg)
    for y in range(h):
        u = y / h
        dd.line([(0, y), (w, y)], fill=(int(206 - 40 * u), int(190 - 45 * u), int(170 - 50 * u)))
    if green_shirt:
        dd.rectangle([0, int(h * 0.82), w, h], fill=(30, 150, 60))
    sw, sh = int(w * 0.46), int(w * 0.46 * 2.16)
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r",
           str(fps), "-i", "-", "-f", "lavfi", "-i", f"sine=f=220:d={secs}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-shortest", str(out)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    for i in range(int(secs * fps)):
        t = i / fps
        dx, dy = (6 * math.sin(t * 1.7), 4 * math.sin(t * 1.3 + 1)) if move else (0, 0)
        ph = Image.new("RGBA", (sw + 24, sh + 24), (0, 0, 0, 0))
        pd = ImageDraw.Draw(ph)
        pd.rounded_rectangle([0, 0, sw + 23, sh + 23], 34, fill=(25, 25, 28, 255))
        pd.rounded_rectangle([12, 12, sw + 11, sh + 11], 24, fill=(0, 255, 0, 255))
        ph = ph.rotate(-6, resample=Image.Resampling.BICUBIC, expand=True)
        f = bg.copy()
        x0, y0 = int(w * 0.26 + dx), int(h * 0.12 + dy)
        f.paste(ph, (x0, y0), ph)
        fd = ImageDraw.Draw(f)
        tx, ty = x0 + 52, y0 + int(ph.height * 0.66)
        fd.ellipse([tx - 46, ty - 26, tx + 34, ty + 36], fill=(214, 168, 140))
        p.stdin.write(f.filter(ImageFilter.GaussianBlur(0.6)).tobytes())
    p.stdin.close()
    if p.wait():
        raise media.MediaError(p.stderr.read().decode()[-300:])
    return str(out)
