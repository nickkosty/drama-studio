"""Regression tests for drama-studio 0.8.4: the [phone in-hand] composite on a REAL rendered hold take (Leah, 'Who Is
Sam', wan-3.0 480p) + the no-test-tone audio rule. Offline, zero paid calls.

Fixture tests/fixtures/phone_hold_real.mp4: 9 frames (5 fps, 200x260 crop around the phone) cut from the real take.
The AI green is 0x25B63F (dim, not #00FF00), the thumb covers the lower screen and, at t~0.25 s, the bottom-right
corner (that sample's fitted corner jumps ~10 px). 0.8.3's ffmpeg chromakey half-keyed the black bezel (a black ring
round the screen) and the thumb (a ghosted thumb).

  uv run python tests/regressions_084_test.py
"""
import asyncio, json, os, pathlib, re, shutil, subprocess, sys, tempfile

TMP = pathlib.Path(tempfile.mkdtemp(prefix="ds-084-"))
os.environ.update({"DRAMA_STUDIO_HOME": str(TMP / "home"), "DRAMA_STUDIO_OFFLINE": "1",
                   "KIE_API_KEY": "test-fake-kie-key-0840"})
os.environ.pop("OPENAI_API_KEY", None)

from mcp import Client  # noqa: E402
from PIL import Image  # noqa: E402
from drama_studio import builders, server  # noqa: E402
from drama_studio.kit.drama_kit import media, phone_composite as pc  # noqa: E402

FIX = pathlib.Path(__file__).parent / "fixtures" / "phone_hold_real.mp4"
N = {"pass": 0}


def ok(cond, label, extra=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        sys.stdout.flush()
        os._exit(1)
    N["pass"] += 1


def ff(*a):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, a)], check=True)


def res(r):
    if getattr(r, "structured_content", None):
        d = r.structured_content
        return d.get("result", d) if isinstance(d, dict) and set(d) == {"result"} else d
    return json.loads(r.content[0].text)


def max_volume(path):
    """dB of the loudest sample (-91 or -inf = digital silence); None when there's no audio stream."""
    if not media.has_audio(path):
        return None
    err = subprocess.run(["ffmpeg", "-nostdin", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    m = re.search(r"max_volume:\s*(-?[\d.]+|-inf) dB", err)
    return -200.0 if not m or m.group(1) == "-inf" else float(m.group(1))


def frames(path, w, h):
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-"], capture_output=True).stdout
    fs = w * h * 3
    return [Image.frombytes("RGB", (w, h), raw[i * fs:(i + 1) * fs]) for i in range(len(raw) // fs)]


# ------------------------------------------------------------------------------------------------ audio
def test_audio():
    d = TMP / "audio"
    take = pc.synthetic_take(d / "take.mp4", w=240, h=426, secs=1.5)
    mv = max_volume(take)
    ok(mv is not None and mv <= -80, "0.8.4 synthetic_take_silent: the test clip's audio is silence, not a 220 Hz tone",
       str(mv))
    scr = d / "scr.png"
    Image.new("RGB", (390, 844), (240, 240, 240)).save(scr)
    c = pc.composite(take, scr, d / "comp.mp4")
    mv = max_volume(c["out"])
    ok(c["audio"] == "take" and mv is not None and mv <= -80, "0.8.4 composite keeps the take's (silent) audio",
       f"{c['audio']} {mv}")
    mute = d / "mute.mp4"
    ff("-i", take, "-an", "-c:v", "copy", mute)
    c = pc.composite(mute, scr, d / "comp-mute.mp4")
    mv = max_volume(c["out"])
    ok(c["audio"] == "silent" and mv is not None and mv <= -80,
       "0.8.4 composite_no_audio_take: a silent track is added (never a tone, never missing)", f"{c['audio']} {mv}")


# ------------------------------------------------------------------------------------------------ units
def test_units():
    key = "0x25B63F"                                    # the real take's sampled green
    lut = pc.matte_lut(key)
    dom = lambda rgb: lut[max(0, rgb[1] - max(rgb[0], rgb[2]))]  # noqa: E731
    ok(dom((37, 182, 63)) == 255 and dom((60, 150, 80)) > 150, "0.8.4 matte: the dim AI green (and its shaded part) "
       "keys fully")
    ok(all(dom(c) == 0 for c in [(200, 150, 120), (150, 110, 90), (20, 22, 25), (60, 64, 60), (230, 232, 228),
                                  (120, 125, 118)]),
       "0.8.4 matte: skin, black bezel, gray and white never key (0.8.3 chromakey half-keyed bezel + thumb)")
    lo, hi = pc.screen_levels(key)
    ok(150 <= hi <= 238 and abs(hi - 182 * 1.08) < 3, "0.8.4 screen_levels: white follows the take's lit green",
       str((lo, hi)))
    q = lambda dx, dy=0: [[100 + dx, 100 + dy], [160 + dx, 104 + dy], [140 + dx, 260 + dy], [80 + dx, 250 + dy]]  # noqa
    pts = [(0.0, q(0)), (0.2, q(2)), (0.4, q(4)), (0.6, q(6)), (0.8, q(8))]
    bad = [[list(p) for p in q(4)]]
    bad[0][2] = [144 - 11, 260]                        # thumb over the bottom-right corner: that corner jumps 11 px
    pts[2] = (0.4, bad[0])
    fixed, n = pc._despike(pts, 5.0)
    ok(n == 1 and abs(fixed[2][1][2][0] - 144) < 0.01 and fixed[2][1][0] == q(4)[0],
       "0.8.4 _despike: a corner bent by the thumb is put back between its neighbours, the others untouched",
       str((n, fixed[2])))
    hp = builders.phone_hold_prompt("Leah", face_ref="leah.png")["prompt"]
    ok("Taps change nothing" in hp and "portrait" in hp and "no keyboard" in hp and "only the thumb" in hp,
       "0.8.4 phone_hold_prompt: taps never change the green, upright phone, only the thumb on the screen")


# ------------------------------------------------------------------------------------------------ real take
def test_real_take():
    ok(FIX.is_file() and FIX.stat().st_size < 60_000, "0.8.4 fixture: real hold-take frames are small")
    d = TMP / "real"
    d.mkdir(parents=True, exist_ok=True)
    blue = d / "blue.png"
    Image.new("RGB", (390, 844), (30, 80, 230)).save(blue)
    c = pc.composite(FIX, blue, d / "comp.mp4")
    ok(c["tracked"] and c["key_color"].startswith("0x2") and c["key_strength"] > 90 and c["audio"] == "take",
       "0.8.4 real take: screen found + tracked, key auto-sampled from the dim AI green", str(c))
    ok(c["corners_fixed"] >= 1, "0.8.4 real take: the thumb-bent corner sample is despiked", str(c))
    km = c["key_strength"]
    W, H = 200, 260
    ta, tb = frames(FIX, W, H), frames(c["out"], W, H)
    ok(len(ta) == len(tb) == 9, "0.8.4 real take: all frames composited", f"{len(ta)} {len(tb)}")
    worst_left, thumb_bad, ring, cover = 0, 0, [], []
    for a, b in zip(ta, tb):
        A, B = a.load(), b.load()
        green = left = skin = skin_blue = dark_a = dark_b = blue_px = 0
        xs, ys = [], []
        for y in range(H):
            for x in range(W):
                r, g, bb = A[x, y]
                if g - max(r, bb) > 0.6 * km:
                    green += 1
                    xs.append(x)
                    ys.append(y)
                    R, G, Bv = B[x, y]
                    if G - max(R, Bv) > 45:
                        left += 1
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                r, g, bb = A[x, y]
                R, G, Bv = B[x, y]
                if r > g + 15 and r > 120:             # skin (her thumb) over the screen
                    skin += 1
                    if Bv > R + 40:
                        skin_blue += 1
                if max(r, g, bb) < 35:
                    dark_a += 1
                if max(R, G, Bv) < 35:
                    dark_b += 1
                if Bv > R + 60 and Bv > G + 60:
                    blue_px += 1
        worst_left = max(worst_left, left)
        thumb_bad = max(thumb_bad, skin_blue / max(1, skin))
        ring.append((dark_a, dark_b))
        cover.append(blue_px / max(1, green))
    ok(worst_left <= 4, "0.8.4 real take: no key green left on the screen", str(worst_left))
    ok(thumb_bad < 0.03, "0.8.4 real take: the thumb stays solid in front of the screen (0.8.3 ghosted it)",
       f"{thumb_bad:.3f}")
    ok(all(db <= da * 1.35 + 40 for da, db in ring), "0.8.4 real take: no black ring round the screen (0.8.3 keyed "
       "the bezel)", str(ring))
    ok(min(cover) > 0.85, "0.8.4 real take: the screen recording covers the green", str([round(v, 2) for v in cover]))


# ------------------------------------------------------------------------------------------------ MCP
async def test_tools():
    server.enable_local_mode()
    async with Client(server.mcp) as c:
        d = TMP / "tool"
        take = pc.synthetic_take(d / "take.mp4", w=360, h=640, secs=3.0)
        try:
            r = res(await c.call_tool("phone_insert", {"out": str(d / "ih.mp4"), "pack": "tulas", "text": "SAM",
                                                       "options": ["Color: Gold"], "qty": 3, "mode": "in_hand",
                                                       "take": take, "fps": 24}))
        except Exception as e:  # noqa: BLE001
            r = {"error": repr(e)}
        if "error" in r and "Chrome" in str(r.get("error")):
            print("SKIP phone_insert in_hand (no Chrome)")
            return
        ok(pathlib.Path(r.get("out", "")).is_file() and abs(media.duration(r["screen_recording"]) - 3.0) < 0.15
           and r["audio"] == "take",
           "0.8.4 phone_insert in_hand with a take: the order flow is timed to the take length", str(r)[:400])
        ok(r["timeline"][-1]["what"] == "order confirmed", "0.8.4 phone_insert in_hand: ends on order confirmed")


def main():
    test_audio()
    test_units()
    test_real_take()
    asyncio.run(test_tools())
    print(f"ALL PASS ({N['pass']} checks)")
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
