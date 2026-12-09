"""Higgsfield Soul 2: photoreal face stills on the member's OWN Higgsfield account (optional key, `drama-studio setup`).

Why: Soul reads as a real person in a real phone photo far more often than the general image models, so it is the
default for FACE LOCKS and their story-state variants when the member has a key. ChatGPT / the Hermes image tool stays
the default for bodies, outfit plates and sheets (better at clothes and full bodies).

API (https://api.higgsfield.ai, header `Authorization: Key KEY_ID:KEY_SECRET`):
  POST /files/generate-upload-url {content_type}  -> {upload_url, public_url, upload_headers}; PUT the bytes there
  POST /estimate/<model>  <request>               -> {usd}   (free)
  POST /<model>  <request> + Idempotency-Key      -> {request_id, status, status_url}
  GET  <status_url> | /requests/<id>/status       -> {status: queued|in_progress|completed|failed|nsfw, images: [{url}]}
models: text-to-image  higgsfield-ai/soul/v2/standard
        image-to-image higgsfield-ai/soul/v2/image-to-image  (+ image_url: the face lock, for a state variant)
request: {prompt, batch_size 1|4, resolution 720p|1080p, aspect_ratio, enhance_prompt false[, image_url, seed]}
Failed and moderated takes are not charged. Billed on the member's Higgsfield account, never the Kie budget.
The key is never logged, echoed or put in a result.
"""
import hashlib, json, mimetypes, pathlib, re, time, urllib.error, urllib.parse, urllib.request, uuid

API = "https://api.higgsfield.ai"
MODELS = {"text": "higgsfield-ai/soul/v2/standard", "image": "higgsfield-ai/soul/v2/image-to-image"}
ASPECTS = ("9:16", "16:9", "4:3", "3:4", "1:1", "2:3", "3:2")
RESOLUTIONS = ("720p", "1080p")
LIVE = ("queued", "in_progress")
UA = "drama-studio-soul/1.0"
UPLOAD_TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif")


class SoulError(Exception):
    def __init__(self, msg, code=None):
        super().__init__(msg)
        self.code = code


def check_key(key):
    k = str(key or "").strip()
    if not k:
        raise SoulError("no Higgsfield key")
    if ":" not in k:
        raise SoulError("the Higgsfield key must be KEY_ID:KEY_SECRET (both parts of the API key from "
                        "console.higgsfield.ai, joined by a colon)")
    return k


# ---------------------------------------------------------------- HTTP (tests replace _open)
def _open(req, timeout):
    return urllib.request.urlopen(req, timeout=timeout)


def api(method, url, key, body=None, headers=None, timeout=60):
    h = {"User-Agent": UA, "Accept": "application/json", "Authorization": f"Key {check_key(key)}", **(headers or {})}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    try:
        with _open(urllib.request.Request(url, data=data, method=method, headers=h), timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read() or b"{}").get("detail")
        except (ValueError, AttributeError, OSError):
            detail = e.reason
        why = {401: "the key was refused (check KEY_ID:KEY_SECRET)", 403: "the Higgsfield balance is too low",
               404: "the model isn't available to this account", 422: f"Higgsfield rejected the request: {detail}",
               423: "the model is blocked for now", 429: "rate limited: try again in a minute"}.get(e.code)
        raise SoulError(f"Higgsfield HTTP {e.code}: {why or str(detail)[:300]}", e.code) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SoulError(f"no answer from Higgsfield ({type(e).__name__})") from None
    try:
        return json.loads(raw) if raw.strip() else {}
    except ValueError:
        raise SoulError(f"Higgsfield answered with something that isn't JSON: {raw[:120]!r}") from None


def _put(url, data, headers):
    req = urllib.request.Request(url, data=data, method="PUT", headers={"User-Agent": UA, **headers})
    try:
        with _open(req, 300) as r:
            r.read()
    except urllib.error.HTTPError as e:
        raise SoulError(f"reference upload failed (HTTP {e.code})", e.code) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SoulError(f"reference upload got no answer ({type(e).__name__})") from None


def _fetch(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with _open(req, 600) as r:
        data = r.read()
        ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip() if getattr(r, "headers", None) else ""
    ext = pathlib.Path(urllib.parse.urlparse(url).path).suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        ext = mimetypes.guess_extension(ctype or "") or ".png"
    dest = pathlib.Path(dest).with_suffix(ext)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return dest


# ---------------------------------------------------------------- the request
def request(prompt, image_url=None, aspect_ratio="9:16", resolution="1080p", batch_size=1, seed=None,
            enhance_prompt=False):
    if not str(prompt or "").strip():
        raise SoulError("prompt is required")
    ar = str(aspect_ratio or "9:16")
    if ar not in ASPECTS:
        raise SoulError(f"aspect_ratio must be one of {', '.join(ASPECTS)}")
    res = str(resolution or "1080p").lower()
    if res not in RESOLUTIONS:
        raise SoulError("resolution must be 720p or 1080p")
    n = int(batch_size or 1)
    if n not in (1, 4):
        raise SoulError("batch_size must be 1 or 4")
    body = {"prompt": str(prompt).strip(), "batch_size": n, "resolution": res, "aspect_ratio": ar,
            "enhance_prompt": bool(enhance_prompt)}
    if seed is not None:
        body["seed"] = int(seed)
    if image_url:
        body["image_url"] = image_url
    return body


def model_for(body):
    return MODELS["image" if body.get("image_url") else "text"]


def upload(key, path):
    """A local reference -> a public URL on Higgsfield's storage (presigned PUT; the key never goes to storage)."""
    p = pathlib.Path(path).expanduser()
    if not p.is_file():
        raise SoulError(f"reference not found: {path}")
    ctype = mimetypes.guess_type(p.name)[0] or "image/png"
    ctype = "image/jpeg" if ctype == "image/jpg" else ctype
    data = p.read_bytes()
    if ctype not in UPLOAD_TYPES:
        from PIL import Image
        import io
        buf = io.BytesIO()
        Image.open(p).convert("RGB").save(buf, "JPEG", quality=95)
        data, ctype = buf.getvalue(), "image/jpeg"
    info = api("POST", f"{API}/files/generate-upload-url", key, body={"content_type": ctype})
    if not info.get("upload_url") or not info.get("public_url"):
        raise SoulError("Higgsfield's upload answer had no upload_url/public_url")
    _put(info["upload_url"], data, info.get("upload_headers") or {"Content-Type": ctype})
    return info["public_url"]


def estimate(key, body):
    """Higgsfield's own USD estimate for this exact request (free), or None."""
    try:
        v = api("POST", f"{API}/estimate/{model_for(body)}", key, body=body).get("usd")
        return float(v) if v is not None else None
    except SoulError as e:
        if e.code == 401:
            raise
        return None


def submit(key, body, idem=None):
    idem = idem or str(uuid.uuid4())
    d = api("POST", f"{API}/{model_for(body)}", key, body=body, headers={"Idempotency-Key": idem}, timeout=120)
    if not d.get("request_id"):
        raise SoulError(f"Higgsfield accepted nothing (no request_id): {str(d)[:200]}")
    return {"request_id": d["request_id"], "status": d.get("status") or "queued", "status_url": d.get("status_url"),
            "idempotency_key": idem}


def status(key, request_id, status_url=None):
    d = api("GET", status_url or f"{API}/requests/{request_id}/status", key)
    st = d.get("status")
    urls = [i.get("url") for i in d.get("images") or [] if i.get("url")]
    return {"status": st, "images": urls, "error": d.get("error")}


def wait(key, request_id, status_url=None, timeout=150, sleep=time.sleep, poll=3.0):
    """Poll until the take lands (or timeout): {status, images, error}. status stays queued/in_progress on timeout."""
    end, last = time.time() + timeout, {"status": "queued", "images": []}
    while True:
        last = status(key, request_id, status_url)
        if last["status"] not in LIVE and last["status"] is not None:
            return last
        if time.time() >= end:
            return last
        sleep(poll)


def save_images(urls, dest_stem):
    """Download every image: <stem>.png (first) and <stem>_2.png ... Returns the local paths."""
    out = []
    for i, u in enumerate(urls, 1):
        stem = pathlib.Path(dest_stem)
        target = stem if i == 1 else stem.with_name(f"{stem.stem}_{i}{stem.suffix}")
        out.append(str(_fetch(u, target)))
    return out


def signature(body):
    return hashlib.sha256(json.dumps({k: v for k, v in body.items() if k != "image_url"}, sort_keys=True)
                          .encode()).hexdigest()[:16]


def safe(s, key):
    """Any text with the key scrubbed (both halves too)."""
    out = str(s)
    k = str(key or "")
    for part in [k] + ([x for x in k.split(":") if len(x) >= 6] if k else []):
        if part:
            out = out.replace(part, "***")
    return re.sub(r"Key\s+\S+:\S+", "Key ***", out)
