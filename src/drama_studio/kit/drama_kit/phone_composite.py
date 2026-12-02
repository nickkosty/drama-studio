"""Phone in hand: lay the order-flow screen recording into a rendered take where the character holds a phone with a
solid green screen (build_phone_hold_prompt makes that take). Free, local.

  1. find the green screen: largest green quad on sampled frames (a thumb over a corner is fine), or your `corners`;
     a phone that drifts is tracked (corners interpolated per frame), a still one is locked.
  2. key it: a green-dominance matte (G - max(R, B)) auto-tuned from the sampled screen green, limited to the screen
     area (green clothes elsewhere stay; skin, bezel and white never key), green spill on the edges pulled to neutral.
  3. lay the screen in: pre-scaled to its on-screen size, perspective-warped per frame, brightness matched to the
     take's lit green, a faint glare. The take's audio is kept (else a silent track; never a test tone).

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


def track(take, w, h, dur, samples=None, fps=None):
    """[(t, quad|None, key)] on evenly spaced frames (a frame that can't be read or has no green = None)."""
    fps = fps or 24.0
    last = max(0, int(round(dur * fps)) - 1)            # seeking past the last frame decodes nothing
    n = max(1, min(samples or max(3, min(24, int(dur * 5))), last + 1))
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="ds-pc-"))
    out = []
    try:
        for i in range(n):
            k = int(round(i * last / max(1, n - 1))) if n > 1 else last // 2   # distinct frames, first + last too
            t = k / fps                         # an exact frame time: the quad belongs to the frame shown at t
            if out and t <= out[-1][0] + 1e-6:
                continue
            try:
                png = _frame_png(take, max(0.0, (k - 0.25) / fps), tmp / f"f{i}.png")
                q, key = green_quad(png, w, h)
                out.append((t, q, key))
            except (ValueError, media.MediaError):
                out.append((t, None, None))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def _fill(track_pts):
    """Occluded samples take the nearest found quad."""
    found = [(t, q) for t, q, _ in track_pts if q]
    return [(t, q or min(found, key=lambda f: abs(f[0] - t))[1]) for t, q, _ in track_pts]


def _despike(pts, tol, win=4):
    """Corners bent by a thumb. The screen is rigid, so each corner's offset from the centroid of the other three
    stays about the same from sample to sample (motion moves all four together). A thumb over a corner bends the
    fitted side: that corner's offset jumps by the full bend (the others' by a third of it). The corner furthest from
    its usual offset (a rolling median over +-win samples, so a few bent samples in a row are outvoted) is put back
    at the other three's centroid + that offset."""
    import statistics as st
    n = len(pts)
    if n < 3:
        return pts, 0
    qs = [[list(p) for p in q] for _, q in pts]
    ts = [t for t, _ in pts]

    def rel(q, i):
        ox = sum(q[j][0] for j in range(4) if j != i) / 3
        oy = sum(q[j][1] for j in range(4) if j != i) / 3
        return q[i][0] - ox, q[i][1] - oy, ox, oy

    base = [[rel(q, i)[:2] for i in range(4)] for q in qs]
    fixed = 0
    for k in range(n):
        lo, hi = max(0, k - win), min(n, k + win + 1)
        med = [(st.median(base[m][i][0] for m in range(lo, hi)), st.median(base[m][i][1] for m in range(lo, hi)))
               for i in range(4)]
        for _ in range(2):                     # at most two bent corners per sample
            best = (0.0, None, None)
            for i in range(4):
                rx, ry, ox, oy = rel(qs[k], i)
                d = ((rx - med[i][0]) ** 2 + (ry - med[i][1]) ** 2) ** 0.5
                if d > best[0]:
                    best = (d, i, [ox + med[i][0], oy + med[i][1]])
            if best[0] <= tol:
                break
            qs[k][best[1]] = best[2]
            fixed += 1
    return list(zip(ts, qs)), fixed


def _smooth(pts):
    """3-tap average of each corner over neighbouring samples (corner-finding jitter would make the screen wobble)."""
    if len(pts) < 3:
        return pts
    out = [pts[0]]
    for (_, a), (t, b), (_, c) in zip(pts, pts[1:], pts[2:]):
        out.append((t, [[(a[i][j] + 2 * b[i][j] + c[i][j]) / 4 for j in (0, 1)] for i in range(4)]))
    return out + [pts[-1]]


def _quad_at(pts, t):
    if t <= pts[0][0]:
        return pts[0][1]
    for (t0, q0), (t1, q1) in zip(pts, pts[1:]):
        if t <= t1:
            u = (t - t0) / max(t1 - t0, 1e-6)
            return [[a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u] for a, b in zip(q0, q1)]
    return pts[-1][1]


def _grow(q, px):
    """The quad pushed ~px outward from its centre."""
    cx, cy = sum(p[0] for p in q) / 4, sum(p[1] for p in q) / 4
    out = []
    for x, y in q:
        d = max(1.0, ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5)
        out.append((x + (x - cx) * px / d, y + (y - cy) * px / d))
    return out


def key_strength(key):
    """How green the sampled screen is: G minus the larger of R, B (0..255). The matte thresholds scale with it, so
    a dim or desaturated AI green (e.g. 0x26B841 instead of 0x00FF00) keys as cleanly as a perfect one."""
    r, g, b = int(key[2:4], 16), int(key[4:6], 16), int(key[6:8], 16)
    return max(1, g - max(r, b))


def matte_lut(key, lo=0.30, hi=0.70):
    """LUT for the green-dominance matte (input G - max(R, B)) -> 255 = screen green, 0 = keep the take. Skin, the
    black bezel, white tiles and gray walls have G - max(R, B) <= ~10, so they never key (ffmpeg's chromakey, a UV
    distance, half-keyed the bezel and the thumb)."""
    km = key_strength(key)
    a, b = max(6.0, lo * km), max(12.0, hi * km)
    return [0 if v <= a else 255 if v >= b else int(255 * (v - a) / (b - a)) for v in range(256)]


def screen_matte(rgb, key, lo=0.30, hi=0.70):
    """L image: where rgb (PIL RGB) is the screen green."""
    from PIL import ImageChops
    r, g, b = rgb.split()
    return ImageChops.subtract(g, ImageChops.lighter(r, b)).point(matte_lut(key, lo, hi))


def screen_levels(key, dim=None):
    """(black, white) output levels for the laid-in screen. Auto (dim=None): white follows the take's own lit green
    (a screen showing G=180 green in this light shows white at about that level), so the screen sits in the shot
    instead of glowing."""
    if dim is not None:
        return 10, int(10 + 255 * dim * 0.97)
    g = int(key[4:6], 16)
    return 14, int(min(238, max(150, g * 1.08)))


def composite(take, screen, out, *, corners=None, at=0.0, key_lo=0.30, key_hi=0.70, soften=0.6, glare=0.08,
              dim=None, samples=None, feather=0.6):
    """take: the green-screen hold take (video). screen: the screen recording (phone_flow) or any image/video.
    corners: [[x,y] tl, tr, br, bl] in take pixels (else found + tracked). at: seconds into the take where the
    screen recording starts (before it: its first frame; after its end: its last frame). key_lo/key_hi: matte
    thresholds as fractions of the sampled green's strength. dim: None = match the take's green brightness."""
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
        pts, tracked, despiked = [(0.0, quad)], False, 0
        tp = track(take, W, H, dur, 3, fps)
    else:
        tp = track(take, W, H, dur, samples, fps)
        if not any(q for _, q, _ in tp):
            raise NoGreen(f"no green screen found in the take (checked {len(tp)} frames). The phone screen must be "
                          "flat, bright green (#00FF00) and facing the camera: re-render the hold take (build_phone_"
                          "hold_prompt), or pass corners=[[x,y] top-left, top-right, bottom-right, bottom-left]")
        pts = _fill(tp)
        med = [[statistics.median(q[i][j] for _, q in pts) for j in (0, 1)] for i in range(4)]
        dev = max(abs(q[i][j] - med[i][j]) for _, q in pts for i in range(4) for j in (0, 1))
        tracked = dev > 0.004 * max(W, H)
        despiked = 0
        if tracked:
            pts, despiked = _despike(pts, max(4.0, 0.006 * max(W, H)))
            pts = _smooth(pts)
        else:
            pts = [(0.0, med)]
    keys = [k for _, _, k in tp if k]
    key = ("0x%02X%02X%02X" % tuple(int(statistics.median(int(k[2 + 2 * c:4 + 2 * c], 16) for k in keys))
                                    for c in range(3))) if keys else "0x00FF00"
    lut_m = matte_lut(key, key_lo, key_hi)
    km = key_strength(key)
    lut_a = [min(255, int(v * 255 / km)) for v in range(256)]                     # linear green share
    lut_k = [[int(v * int(key[2 + 2 * c:4 + 2 * c], 16) / 255) for v in range(256)] for c in range(3)]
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
    lo_lvl, hi_lvl = screen_levels(key, dim)
    lut = [int(lo_lvl + v * (hi_lvl - lo_lvl) / 255) for v in range(256)] * 3

    def prep(img):
        return Image.composite(white, img.convert("RGB").resize((SW, SH)), sheen).point(lut)

    tp_ = subprocess.Popen(tcmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    sp = subprocess.Popen(scmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE) if scmd else None
    enc = subprocess.Popen(ecmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    cur = None if sp else prep(Image.open(screen))
    pad = max(3, round(0.012 * max(W, H)))
    n, keyed_px = 0, 0
    try:
        while n < N:
            tb = tp_.stdout.read(W * H * 3)
            if len(tb) < W * H * 3:
                break
            frame = Image.frombytes("RGB", (W, H), tb)
            if sp:
                sb = sp.stdout.read(SW * SH * 3)
                if len(sb) == SW * SH * 3:      # (else hold the last screen frame)
                    cur = prep(Image.frombytes("RGB", (SW, SH), sb))
            if cur is None:
                break
            q = _quad_at(pts, n / fps)
            big = _grow(q, pad)                 # search area: the quad + a margin (rounded corners, drift)
            bx0, by0 = max(0, int(min(p[0] for p in big)) - 1), max(0, int(min(p[1] for p in big)) - 1)
            bx1, by1 = min(W, int(max(p[0] for p in big)) + 2), min(H, int(max(p[1] for p in big)) + 2)
            if bx1 - bx0 < 4 or by1 - by0 < 4:
                enc.stdin.write(frame.tobytes())
                n += 1
                continue
            bw, bh = bx1 - bx0, by1 - by0
            crop = frame.crop((bx0, by0, bx1, by1))
            area = Image.new("L", (bw, bh), 0)
            ImageDraw.Draw(area).polygon([(x - bx0, y - by0) for x, y in big], fill=255)
            r, g, b = crop.split()
            mx = ImageChops.lighter(r, b)
            m = ImageChops.subtract(g, mx).point(lut_m)
            if feather:                         # soft matte edge: no stair-steps along the thumb
                m = m.filter(ImageFilter.GaussianBlur(feather))
            m = ImageChops.multiply(m, area)    # green AND inside the screen
            keyed_px += sum(1 for v in m.getdata() if v > 127) if n == N // 2 else 0
            # the content fills the quad grown 1 px (the matte, not the quad, decides the visible edge), pre-scaled
            # to about its on-screen size so text doesn't alias on a 10x downscale
            ql = [(x - bx0, y - by0) for x, y in _grow(q, 1.0)]
            tw = max(8, round((((ql[1][0] - ql[0][0]) ** 2 + (ql[1][1] - ql[0][1]) ** 2) ** 0.5
                               + ((ql[2][0] - ql[3][0]) ** 2 + (ql[2][1] - ql[3][1]) ** 2) ** 0.5) / 2))
            th = max(8, round((((ql[3][0] - ql[0][0]) ** 2 + (ql[3][1] - ql[0][1]) ** 2) ** 0.5
                               + ((ql[2][0] - ql[1][0]) ** 2 + (ql[2][1] - ql[1][1]) ** 2) ** 0.5) / 2))
            small = cur.resize((tw, th), Image.Resampling.LANCZOS)
            warped = small.transform((bw, bh), Image.Transform.PERSPECTIVE,
                                     persp_coeffs(ql, [(0, 0), (tw, 0), (tw, th), (0, th)]),
                                     Image.Resampling.BICUBIC, fillcolor=(12, 12, 14))
            if soften:
                warped = warped.filter(ImageFilter.GaussianBlur(soften * 0.5))
            # edge pixels (thumb, bezel) are part green: swap that part for the screen (pixel - a*key + a*screen,
            # a = linear green share) so the edge isn't darkened to a dotted outline, then despill: G capped at
            # (R + B) / 2 turns what's left of the fringe skin-toned / neutral (skin, white: G below that, untouched)
            a_lin = ImageChops.multiply(ImageChops.subtract(g, mx).point(lut_a), area)
            akey = Image.merge("RGB", [a_lin.point(lk) for lk in lut_k])
            mixed = ImageChops.add(ImageChops.subtract(crop, akey),
                                   ImageChops.multiply(warped, Image.merge("RGB", (a_lin,) * 3)))
            mr, mg, mb = mixed.split()
            despilled = Image.merge("RGB", (mr, ImageChops.darker(mg, ImageChops.add(mr, mb, scale=2.0)), mb))
            crop = Image.composite(despilled, crop, area)
            crop = Image.composite(warped, crop, m)
            frame.paste(crop, (bx0, by0))
            enc.stdin.write(frame.tobytes())
            n += 1
        enc.stdin.close()
        err = enc.stderr.read().decode("utf-8", "replace")
        if enc.wait():
            raise media.MediaError(f"encoding failed: {err[-400:]}")
    finally:
        for p in [tp_] + ([sp] if sp else []):
            p.kill()
            p.wait()
    if n == 0:
        tmpv.unlink(missing_ok=True)
        raise media.MediaError("could not read frames from the take")
    # audio: the take's own sound when it has some (room tone, taps), else a silent track. Never a generated tone.
    if media.has_audio(take):
        media.ffmpeg("-i", str(tmpv), "-i", str(take), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
                     "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out))
        audio = "take"
    else:
        media.ffmpeg("-i", str(tmpv), "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a",
                     "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out))
        audio = "silent"
    tmpv.unlink(missing_ok=True)
    return {"out": str(out), "frames": n, "duration_s": round(n / fps, 3), "size": f"{W}x{H}", "fps": fps,
            "tracked": tracked, "key_color": key, "key_strength": key_strength(key), "samples": len(pts), "corners_fixed": despiked,
            "screen_levels": [lo_lvl, hi_lvl], "audio": audio, "keyed_px_mid": keyed_px,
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
           str(fps), "-i", "-", "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={secs}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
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
