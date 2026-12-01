"""Price table for the Stop 1 estimate and the ledger.

Models are the member's choice. This table only prices the models that work well today; any other model id is
allowed and priced by the member (credits_per_second / credits / usd_per_image overrides). Without a price an
unknown model still dry-runs, but live calls refuse until the member passes one.

verify at https://kie.ai/pricing  (https://ai.google.dev/gemini-api/docs/pricing for Gemini,
https://developers.openai.com/api/docs/pricing for OpenAI images)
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

# Reference stills (faces, rooms) via Kie image models. verify credits at https://kie.ai/pricing before going live.
KIE_IMAGE = {
    "nano-banana": {"api": "google/nano-banana", "credits": 4, "refs": False,
                    "use": "text-to-image: first face lock, empty room master"},
    "nano-banana-edit": {"api": "google/nano-banana-edit", "credits": 4, "refs": True,
                         "use": "image-to-image with reference image_urls: full body / sheet from the face lock, room angles from the master"},
}


def image_key(name):
    """Known Kie image model key for a name or Kie API id, else None (any other id is allowed, priced by the member)."""
    k = str(name or "nano-banana").strip().lower()
    if k in KIE_IMAGE:
        return k
    return next((mk for mk, m in KIE_IMAGE.items() if m["api"] == k), None)


# ---------------------------------------------------------------- make_image: Gemini + OpenAI stills
# Billed by the provider to the member's own key; converted to credit equivalents so the ad keeps one budget number.

# verify at https://ai.google.dev/gemini-api/docs/pricing  (USD per output image at 1K; Last checked: Nov 2026)
GEMINI_IMAGE_MODEL = "gemini-3.1-flash-image"     # "Nano Banana 2"; override with env GEMINI_IMAGE_MODEL
GEMINI_IMAGE_USD = {
    "gemini-3.1-flash-image": 0.067,      # verify
    "gemini-nano-banana-2.1": 0.0336,     # verify
    "gemini-3.1-flash-lite-image": 0.0336,  # verify
    "gemini-2.5-flash-image": 0.039,      # verify (original "nano banana"; deprecated by Google)
}
GEMINI_IMAGE_REF_USD = 0.001              # verify: input tokens per attached reference image + prompt

# verify at https://developers.openai.com/api/docs/pricing  (USD per image; Last checked: Nov 2026)
OPENAI_IMAGE_MODEL = "gpt-image-2.5-sunburst"     # override with env OPENAI_IMAGE_MODEL
OPENAI_IMAGE_USD = {   # model -> size -> quality -> USD per image
    # verify: OpenAI states the token rates match GPT Image 2; these are the GPT Image 2 per-image figures
    "gpt-image-2.5-sunburst": {"1024x1536": {"low": 0.005, "medium": 0.041, "high": 0.165},
                               "1536x1024": {"low": 0.005, "medium": 0.041, "high": 0.165},
                               "1024x1024": {"low": 0.006, "medium": 0.053, "high": 0.211}},
    "gpt-image-1.5": {"1024x1536": {"low": 0.013, "medium": 0.05, "high": 0.2},          # verify
                      "1536x1024": {"low": 0.013, "medium": 0.05, "high": 0.2},
                      "1024x1024": {"low": 0.009, "medium": 0.034, "high": 0.133}},
    "gpt-image-1": {"1024x1536": {"low": 0.016, "medium": 0.063, "high": 0.25},          # verify (retired by OpenAI)
                    "1536x1024": {"low": 0.016, "medium": 0.063, "high": 0.25},
                    "1024x1024": {"low": 0.011, "medium": 0.042, "high": 0.167}},
}
OPENAI_IMAGE_REF_USD = 0.01               # verify: image input tokens per attached reference (edits endpoint)
OPENAI_QUALITIES = ("low", "medium", "high")


def openai_size(aspect_ratio):
    """Map an aspect ratio to a size the OpenAI image models accept (portrait 1024x1536 for 9:16)."""
    a = str(aspect_ratio or "9:16").strip()
    try:
        w, h = (float(x) for x in a.split(":"))
    except ValueError:
        return "1024x1536"
    if abs(w - h) < 1e-6:
        return "1024x1024"
    return "1024x1536" if h > w else "1536x1024"


def image_usd(provider, model, quality="medium", aspect_ratio="9:16", n_refs=0, usd_per_image=None):
    """USD for one still from a paid provider (gemini | openai). Returns (usd, billing_note); usd is None when the
    model is not in the table and no usd_per_image was passed (cost unknown)."""
    over = float(usd_per_image) if usd_per_image else None
    if provider == "gemini":
        per = over if over is not None else GEMINI_IMAGE_USD.get(model)
        if per is None:
            return None, f"cost unknown: '{model}' is not in the price table (pass usd_per_image)"
        usd = per + GEMINI_IMAGE_REF_USD * (1 + n_refs)
        return usd, f"~${per}/image{' (your price)' if over is not None else ''} + inputs (verify)"
    if provider == "openai":
        q = str(quality or "medium").lower()
        if q not in OPENAI_QUALITIES:
            raise ValueError(f"quality must be one of {OPENAI_QUALITIES}")
        size = openai_size(aspect_ratio)
        per = over if over is not None else (OPENAI_IMAGE_USD.get(model) or {}).get(size, {}).get(q)
        if per is None:
            return None, f"cost unknown: '{model}' is not in the price table (pass usd_per_image)"
        usd = per + OPENAI_IMAGE_REF_USD * n_refs
        return usd, (f"~${per}/image at {size} {q}{' (your price)' if over is not None else ''}"
                     f"{f' + {n_refs} ref(s)' if n_refs else ''} (verify)")
    raise ValueError(f"no USD price for provider '{provider}'")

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
    """Known video model key for a name, alias or Kie API id, else None. Any other id is allowed (passed through to
    Kie as-is) and priced by the member with credits_per_second."""
    k = str(name or "").strip().lower()
    k = ALIASES.get(k, k)
    if k in KIE_VIDEO:
        return k
    return next((mk for mk, m in KIE_VIDEO.items() if m["api"] == k), None)


def video_api_id(name):
    """Kie createTask model id: the table's id for known models, the member's string as-is otherwise."""
    k = model_key(name)
    return KIE_VIDEO[k]["api"] if k else str(name).strip()


def clip_credits(model, resolution, seconds, pad_ref_video=True, ref_video_s=0, credits_per_second=None):
    """Credits for one take. Returns (credits, billing_note); credits is None when the model is unknown and no
    credits_per_second was passed."""
    if credits_per_second:
        cps = float(credits_per_second)
        secs = seconds + float(ref_video_s or 0)
        return math.ceil(cps * secs), f"{cps:g}/s x {secs:g}s (your price)"
    k = model_key(model)
    if not k:
        return None, f"cost unknown: '{model}' is not in the price table (pass credits_per_second)"
    m = KIE_VIDEO[k]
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
    return None if usd is None else math.ceil(usd / CREDIT_USD)


GEMINI_REVIEW_MODELS = ("gemini-3.5-flash", "gemini-3-flash-preview", "gemini-2.5-flash")  # priced by GEMINI above


def catalog():
    """Recommended models (what works well today) with their table prices. Any other id works too."""
    return {
        "note": ("Models are your choice. These are recommended because they work well today; pass any model id your "
                 "provider supports. Unknown ids need your price before a live run: render_clip/estimate "
                 "credits_per_second, make_image credits (kie) or usd_per_image (gemini/openai), gemini_review "
                 "credits. dry_run works without a price."),
        "video": {k: {"kie_model": m["api"], "credits_per_second": {r: v["no_video"] for r, v in m["per_s"].items()},
                      "seconds": f"{m['min_s']}-{m['max_s']}", "use": m["use"]} for k, m in KIE_VIDEO.items()},
        "video_defaults": {"dialogue": "seedance-2.5", "insert": "wan-3.0", "close": "wan-3.0",
                           "draft": "seedance-2-fast"},
        "image": {"kie": {k: {"kie_model": m["api"], "credits": m["credits"], "use": m["use"]}
                          for k, m in KIE_IMAGE.items()},
                  "gemini": {k: {"usd_per_image": v} for k, v in GEMINI_IMAGE_USD.items()},
                  "openai": {k: {"usd_per_image_medium_portrait": v["1024x1536"]["medium"]}
                             for k, v in OPENAI_IMAGE_USD.items()}},
        "image_defaults": {"kie": "nano-banana (nano-banana-edit with refs)", "gemini": GEMINI_IMAGE_MODEL,
                           "openai": OPENAI_IMAGE_MODEL},
        "review": {"gemini": list(GEMINI_REVIEW_MODELS)},
        "unknown_model_shape": ("Kie video ids not in this table get a generic input {prompt, duration, resolution, "
                                "aspect_ratio, image_urls, ...}; pass extra_input={...} to add or override fields the "
                                "model needs (see the model's page on https://kie.ai)."),
        "price_source": "verify at https://kie.ai/pricing, https://ai.google.dev/gemini-api/docs/pricing, "
                        "https://developers.openai.com/api/docs/pricing",
    }
