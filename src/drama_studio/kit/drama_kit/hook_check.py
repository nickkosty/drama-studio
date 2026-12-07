"""Near-duplicate check for hook variations: run it before uploading 2+ versions of one ad. Free, local, ffmpeg.

Why: ad platforms can group ads that open on the same look as near-duplicates and serve them as one ad, so hook tests
that open on the same frame don't really test anything. Each variation should open on a visibly different first
frame (a different angle, who is in frame, setting or action).

How: a 16x16 difference hash (brightness gradients of a 17x16 grey thumbnail) of each video's frame at `secs`
(default 0.3, 1.0, 2.0 s), compared pairwise. Distance 0-256 bits per frame (0 = same picture, ~128 = unrelated);
a pair whose mean distance is <= max_bits (default 40) is TOO SIMILAR.

check([a.mp4, b.mp4, ...], secs=(0.3, 1.0, 2.0), max_bits=40) -> {"verdict", "pairs", "too_similar", "next"}
"""
import itertools, pathlib

from . import media

N = 16
SECS = (0.3, 1.0, 2.0)
MAX_BITS = 40


def dhash(path, t, n=N):
    """Difference hash (n*n booleans) of the frame at t seconds, or None when there is no frame there."""
    r = media.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{float(t):.3f}", "-i", str(path), "-frames:v", "1",
                   "-vf", f"scale={n + 1}:{n}:flags=area,format=gray", "-f", "rawvideo", "-"])
    raw = r.stdout or b""
    if len(raw) < (n + 1) * n:
        return None
    return [raw[y * (n + 1) + x] > raw[y * (n + 1) + x + 1] for y in range(n) for x in range(n)]


def distance(ha, hb):
    return sum(x != y for x, y in zip(ha, hb))


def check(videos, secs=SECS, max_bits=MAX_BITS):
    vids = [pathlib.Path(v) for v in videos]
    if len(vids) < 2:
        raise ValueError("pass 2 or more hook variations (video files) to compare")
    for v in vids:
        if not v.is_file():
            raise ValueError(f"video not found: {v}")
    secs = [float(s) for s in (secs or SECS)]
    hashes = {v: [dhash(v, t) for t in secs] for v in vids}
    pairs, bad = [], 0
    for a, b in itertools.combinations(vids, 2):
        d = {f"{t:g}s": distance(ha, hb) for t, ha, hb in zip(secs, hashes[a], hashes[b]) if ha and hb}
        if not d:
            pairs.append({"a": str(a), "b": str(b), "verdict": "UNREADABLE",
                          "note": "no frame at any of the check times in one of them"})
            continue
        m = sum(d.values()) / len(d)
        v = "TOO SIMILAR" if m <= max_bits else "ok"
        bad += v != "ok"
        pairs.append({"a": str(a), "b": str(b), "mean_bits": round(m, 1), "bits": d, "verdict": v})
    out = {"verdict": "FAIL" if bad else "PASS", "too_similar": bad, "videos": len(vids),
           "secs": secs, "max_bits": max_bits, "pairs": pairs,
           "scale": "bits differ per frame out of 256: 0 = same picture, ~128 = unrelated pictures"}
    out["next"] = ("change the opening frame (camera angle, who is in frame, setting, first action) on the flagged "
                   "versions, then run this again before uploading" if bad else
                   "every pair opens on a visibly different frame: fine to upload as separate ads")
    return out
