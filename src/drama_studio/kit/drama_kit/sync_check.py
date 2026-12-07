"""Verify a cut kept lip sync: for every clip in <cut>.log.json, compare frames of the cut with frames of the
source at small offsets (picture) and cross-correlate the audio envelopes (sound). Every clip should read 0.00.
Pure stdlib (ffmpeg decodes). Clips with zoom/mute are skipped (they don't match the source pixel for pixel); picture
samples under a `cover` insert are skipped (the audio is still checked)."""
import array, json, pathlib
from . import media

FW, FH = 96, 172


def _frame(path, t):
    r = media.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", f"{max(t, 0):.4f}", "-i", str(path), "-frames:v", "1",
                   "-vf", f"scale={FW}:{FH},format=gray", "-f", "rawvideo", "-"])
    return r.stdout if len(r.stdout) == FW * FH else None


def _diff(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def _env(path, start, dur, rate=8000, hop=80):
    r = media.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", f"{start}", "-t", f"{dur}", "-i", str(path),
                   "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"])
    s = array.array("h")
    s.frombytes(r.stdout[: len(r.stdout) // 2 * 2])
    return [sum(abs(v) for v in s[i:i + hop]) / hop for i in range(0, len(s) - hop + 1, hop)]


def _lag(a, b, max_lag=30):
    n = min(len(a), len(b))
    if n < 20:
        return None
    a, b = a[:n], b[:n]
    ma, mb = sum(a) / n, sum(b) / n
    a = [x - ma for x in a]
    b = [x - mb for x in b]
    best, best_l = None, 0
    for l in range(-max_lag, max_lag + 1):
        s = sum(b[i] * a[i - l] for i in range(max(0, l), min(n, n + l)))
        if best is None or s > best:
            best, best_l = s, l
    return best_l / 100.0  # hop 80 @ 8 kHz = 10 ms


def check(clean):
    clean = pathlib.Path(clean)
    logp = clean.parent / (clean.name + ".log.json")
    if not logp.exists():
        raise ValueError(f"{logp.name} not found: cut with `python -m drama_kit cut` first (it writes the timeline log)")
    log = json.loads(logp.read_text())
    fps = float((log.get("canvas") or {}).get("fps", 24))
    rows, bad = [], []
    for m in log["main"]:
        if m.get("zoom", 1.0) != 1.0 or m.get("mute") or m.get("skip_sync"):
            rows.append({"id": m.get("id"), "skipped": True})
            continue
        d = m["end"] - m["start"]
        offs = []
        covered = [(c["at"], c["at"] + c["dur"]) for c in m.get("cover") or []]
        for frac in (0.15, 0.4, 0.65, 0.9):
            if any(a0 - 0.1 <= d * frac <= b0 + 0.1 for a0, b0 in covered):
                continue   # an insert covers the picture here (the clip's audio still checks below)
            c = _frame(clean, m["start"] + d * frac)
            if c is None:
                continue
            errs = []
            for k in range(-6, 7):
                o = k / fps
                f = _frame(m["src"], m["in"] + d * frac + o)
                if f is not None:
                    errs.append((_diff(f, c), o))
            if errs:
                offs.append(round(min(errs, key=lambda x: (round(x[0], 3), abs(x[1])))[1], 2))  # ties (static shots) -> 0
        under_vo = any(v["at"] < m["end"] and v["at"] + v["dur"] > m["start"] for v in log.get("vo") or [])
        if m.get("audio_from") or under_vo:   # sound from another file / a narration track: picture check only
            lag = None
        else:
            a = _env(m["src"], m["in"], d)
            b = _env(clean, m["start"], d)
            lag = _lag(a, b) if a and b and max(a) > 50 else None
        tol = 1.0 / fps + 0.005           # +-1 frame is match noise (static shots, frame snapping), not drift
        ok = all(abs(o) <= tol for o in offs) and (lag is None or abs(lag) <= tol)
        row = {"id": m.get("id"), "start": m["start"], "end": m["end"], "vid_off": [f"{o:+.2f}" for o in offs],
               "aud_off": None if lag is None else f"{lag:+.2f}", "ok": ok}
        rows.append(row)
        if not ok:
            bad.append(m.get("id"))
    return {"clips": rows, "in_sync": not bad, "off": bad,
            "note": "PASS = every clip within +-1 frame (0.00 is ideal; 1 frame is match noise on static shots)"}
