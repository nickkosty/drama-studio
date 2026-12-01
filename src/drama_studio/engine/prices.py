"""Price table for the Stop 1 estimate and the ledger.

verify at https://kie.ai/pricing  (and https://ai.google.dev/gemini-api/docs/pricing for Gemini)
Kie labels some of these as beta prices; update this file when they change. Last checked: Nov 2026.

Kie bills video per second of output; models with a "with_video" rate bill reference-video seconds + output
seconds at that rate when a reference video is attached.
"""
import math

CREDIT_USD = 0.005          # 1 Kie credit ~ $0.005 (larger top-ups include bonus credits)
PAD_SECONDS = 2             # reference clip length when pad_ref_video is set

# model key -> Kie API model id, credits per second by resolution, take length limits, notes
KIE_VIDEO = {
    "seedance-2.5": {
        "api": "bytedance/seedance-2-5", "family": "seedance",
        "per_s": {"480p": {"no_video": 28, "with_video": 17}, "720p": {"no_video": 63, "with_video": 38},
                  "1080p": {"no_video": 158, "with_video": 95}},
        "min_s": 4, "max_s": 30,
        "use": "people talking to each other (multi-speaker dialogue takes); holds identity best at 4-15 s",
    },
    "seedance-2-fast": {
        "api": "bytedance/seedance-2-fast", "family": "seedance",
        "per_s": {"480p": {"no_video": 11.7, "with_video": 6.8}, "720p": {"no_video": 24.8, "with_video": 15}},
        "min_s": 4, "max_s": 15,
        "use": "cheap drafts and tests",
    },
    "wan-3.0": {
        "api": "wan/3-0-video", "family": "wan",
        "per_s": {"480p": {"no_video": 8, "with_video": 8}, "720p": {"no_video": 16, "with_video": 16},
                  "1080p": {"no_video": 32, "with_video": 32}},
        "min_s": 2, "max_s": 30,
        "use": "objects, product and hand inserts, to-camera close with a voice reference (max ~4 shots per 15 s)",
    },
}
ALIASES = {"seedance": "seedance-2.5", "seedance-2-5": "seedance-2.5", "seedance2.5": "seedance-2.5",
           "seedance-fast": "seedance-2-fast", "wan": "wan-3.0", "wan3": "wan-3.0", "wan-3": "wan-3.0",
           "wan-3-0": "wan-3.0"}

KIE_VIDEO_UPSCALE_PER_S = 1.5   # optional only; no AI upscale by default

# Reference stills (faces, rooms) via Kie image models. Verify credits at https://kie.ai/pricing before going live.
KIE_IMAGE = {
    "nano-banana": {"api": "google/nano-banana", "credits": 4, "refs": False,
                    "use": "text-to-image: first face lock, empty room master"},
    "nano-banana-edit": {"api": "google/nano-banana-edit", "credits": 4, "refs": True,
                         "use": "image-to-image with reference image_urls: full body / sheet from the face lock, room angles from the master"},
}


def image_key(name):
    k = str(name or "nano-banana").strip().lower()
    if k not in KIE_IMAGE:
        raise ValueError(f"unknown image model '{name}' (known: {', '.join(KIE_IMAGE)})")
    return k

# Gemini review (billed by Google to the member's GEMINI_API_KEY, converted to credits for one budget number)
GEMINI = {
    "input_usd_per_m": 0.50,     # flash-class model, video/audio/text input
    "output_usd_per_m": 3.00,
    "video_tokens_per_s": 263,   # default media resolution at ~1 fps
    "audio_tokens_per_s": 32,
    "prompt_tokens": 4000,       # instructions + script + reference breakdown per call
    "output_tokens": 2500,
}


def model_key(name):
    k = str(name or "").strip().lower()
    k = ALIASES.get(k, k)
    if k not in KIE_VIDEO:
        raise ValueError(f"unknown model '{name}' (known: {', '.join(KIE_VIDEO)})")
    return k


def clip_credits(model, resolution, seconds, pad_ref_video=True, ref_video_s=0):
    """Credits for one take. Returns (credits, billing_note)."""
    m = KIE_VIDEO[model_key(model)]
    res = str(resolution).lower()
    if res not in m["per_s"]:
        raise ValueError(f"{model} has no {resolution} price (have: {', '.join(m['per_s'])})")
    r = m["per_s"][res]
    ref = float(ref_video_s or 0)
    if pad_ref_video and r["with_video"] < r["no_video"] and not ref:
        ref = PAD_SECONDS
    if ref:
        return math.ceil(r["with_video"] * (seconds + ref)), f"{r['with_video']}/s x ({seconds}+{ref:g}s ref)"
    return math.ceil(r["no_video"] * seconds), f"{r['no_video']}/s x {seconds}s"


def gemini_usd(video_seconds, passes=1):
    g = GEMINI
    tin = passes * (video_seconds * (g["video_tokens_per_s"] + g["audio_tokens_per_s"]) + g["prompt_tokens"])
    tout = passes * g["output_tokens"]
    return tin / 1e6 * g["input_usd_per_m"] + tout / 1e6 * g["output_usd_per_m"]


def usd_to_credits(usd):
    return math.ceil(usd / CREDIT_USD)
