"""Still-image generation for make_image with the MEMBER's own key (X-Gemini-Key / X-OpenAI-Key), plus the short-lived
public file host the results are served from (/files/<uuid>.png).

Keys are passed per call, never stored, logged or echoed; every error message is scrubbed of them.
  Gemini: POST /v1beta/models/<model>:generateContent  (text + inline_data refs -> inline image)
          https://ai.google.dev/gemini-api/docs/image-generation
  OpenAI: POST /v1/images/generations (no refs) | POST /v1/images/edits (multipart, refs)  -> b64_json
          https://developers.openai.com/api/docs/guides/image-generation
DRAMA_STUDIO_OFFLINE=1 blocks every network call (tests).
"""
import base64, json, mimetypes, os, pathlib, re, time, urllib.error, urllib.request, uuid

from . import prices

GEMINI_BASE = "https://generativelanguage.googleapis.com"
OPENAI_BASE = "https://api.openai.com"
MAX_REF_BYTES = 20 * 1024 * 1024
MAX_REFS = 8
FILE_TTL_S = 48 * 3600
FILE_RE = re.compile(r"^[0-9a-f]{32}\.png$")
_last_cleanup = [0.0]


class ImageError(RuntimeError):
    pass


def gemini_model():
    return os.environ.get("GEMINI_IMAGE_MODEL", "").strip() or prices.GEMINI_IMAGE_MODEL


def openai_model():
    return os.environ.get("OPENAI_IMAGE_MODEL", "").strip() or prices.OPENAI_IMAGE_MODEL


def _offline(what):
    if os.environ.get("DRAMA_STUDIO_OFFLINE") == "1":
        raise ImageError(f"offline mode (DRAMA_STUDIO_OFFLINE=1): no {what} network calls")


def _scrub(s, key):
    s = str(s)
    return s.replace(key, "***") if key else s


def _open(req, key, who, timeout=180):
    try:
        return json.loads(urllib.request.urlopen(req, timeout=timeout).read() or b"{}")
    except urllib.error.HTTPError as e:
        raise ImageError(_scrub(f"{who} HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:400]}", key)) from None
    except urllib.error.URLError as e:
        raise ImageError(_scrub(f"{who} network error: {e.reason}", key)) from None


# ---------------------------------------------------------------- reference images

def _local_ref(path):
    p = pathlib.Path(path).expanduser()
    if not p.is_file():
        raise ImageError(f"reference file not found: {str(path)[:120]}")
    if p.stat().st_size > MAX_REF_BYTES:
        raise ImageError(f"reference over {MAX_REF_BYTES // 1048576} MB: {p.name}")
    mime = mimetypes.guess_type(p.name)[0] or ""
    if not mime.startswith("image/"):
        raise ImageError(f"reference is not an image: {p.name}")
    return p.read_bytes(), mime


def fetch_ref(url, allow_local=False):
    """One reference image -> (bytes, mime). Public URLs are downloaded (images only, size-capped); local file paths
    are read directly only when allow_local (local stdio mode, files on the member's own machine)."""
    if allow_local and not re.match(r"^https?://", url or ""):
        return _local_ref(url)
    _offline("reference download")
    if not re.match(r"^https?://", url or ""):
        raise ImageError(f"reference must be a public http(s) URL: {url[:80]}")
    req = urllib.request.Request(url, headers={"User-Agent": "drama-studio/1"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read(MAX_REF_BYTES + 1)
            mime = (r.headers.get_content_type() or "").lower()
    except (urllib.error.URLError, ValueError) as e:
        raise ImageError(f"could not download reference {url[:80]}: {getattr(e, 'reason', e)}") from None
    if len(data) > MAX_REF_BYTES:
        raise ImageError(f"reference over {MAX_REF_BYTES // 1048576} MB: {url[:80]}")
    if not mime.startswith("image/"):
        guess = mimetypes.guess_type(url.split("?")[0])[0] or ""
        if not guess.startswith("image/"):
            raise ImageError(f"reference is not an image ({mime or 'unknown type'}): {url[:80]}")
        mime = guess
    return data, mime


def _refs(urls, allow_local=False):
    if len(urls) > MAX_REFS:
        raise ImageError(f"at most {MAX_REFS} reference images")
    return [fetch_ref(u, allow_local) for u in urls]


# ---------------------------------------------------------------- Gemini

def gemini_image(key, prompt, ref_urls=(), aspect_ratio="9:16", model=None, allow_local=False):
    """PAID (member's Gemini key). Returns (png_or_image_bytes, mime, model)."""
    _offline("Gemini")
    key = (key or "").strip()
    if not key:
        raise ImageError("missing Gemini key")
    model = model or gemini_model()
    parts = [{"text": prompt}]
    for data, mime in _refs(list(ref_urls), allow_local):
        parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode()}})
    body = {"contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"responseModalities": ["IMAGE", "TEXT"], "imageConfig": {"aspectRatio": aspect_ratio}}}
    req = urllib.request.Request(f"{GEMINI_BASE}/v1beta/models/{model}:generateContent", method="POST",
                                 data=json.dumps(body).encode(),
                                 headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    d = _open(req, key, "Gemini", timeout=300)
    for c in d.get("candidates") or []:
        for p in (c.get("content") or {}).get("parts") or []:
            inl = p.get("inline_data") or p.get("inlineData")
            if inl and inl.get("data"):
                return base64.b64decode(inl["data"]), inl.get("mime_type") or inl.get("mimeType") or "image/png", model
    raise ImageError(_scrub(f"Gemini returned no image: {str(d)[:300]}", key))


# ---------------------------------------------------------------- OpenAI

def _multipart(fields, files):
    b = uuid.uuid4().hex
    out = []
    for k, v in fields.items():
        out.append(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    for i, (data, mime) in enumerate(files):
        ext = (mimetypes.guess_extension(mime) or ".png").lstrip(".")
        out.append(f"--{b}\r\nContent-Disposition: form-data; name=\"image[]\"; filename=\"ref{i}.{ext}\"\r\n"
                   f"Content-Type: {mime}\r\n\r\n".encode() + data + b"\r\n")
    out.append(f"--{b}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={b}"


def openai_image(key, prompt, ref_urls=(), aspect_ratio="9:16", quality="medium", model=None, allow_local=False):
    """PAID (member's OpenAI key). generations without refs, edits with refs. Returns (bytes, mime, model)."""
    _offline("OpenAI")
    key = (key or "").strip()
    if not key:
        raise ImageError("missing OpenAI key")
    model = model or openai_model()
    size = prices.openai_size(aspect_ratio)
    refs = _refs(list(ref_urls), allow_local)
    auth = {"Authorization": f"Bearer {key}"}
    if refs:
        body, ctype = _multipart({"model": model, "prompt": prompt, "size": size, "quality": quality, "n": "1"}, refs)
        req = urllib.request.Request(f"{OPENAI_BASE}/v1/images/edits", method="POST", data=body,
                                     headers={**auth, "Content-Type": ctype})
    else:
        body = {"model": model, "prompt": prompt, "size": size, "quality": quality, "n": 1}
        req = urllib.request.Request(f"{OPENAI_BASE}/v1/images/generations", method="POST",
                                     data=json.dumps(body).encode(), headers={**auth, "Content-Type": "application/json"})
    d = _open(req, key, "OpenAI", timeout=300)
    item = (d.get("data") or [{}])[0]
    if not item.get("b64_json"):
        raise ImageError(_scrub(f"OpenAI returned no image: {str(d)[:300]}", key))
    fmt = d.get("output_format") or "png"
    return base64.b64decode(item["b64_json"]), f"image/{fmt}", model


# ---------------------------------------------------------------- public file host ($DATA_DIR/files)

def files_dir():
    from .. import db
    d = db.data_dir() / "files"
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_local(data, slug, ref_id, project_dir=""):
    """Local stdio mode: keep the image (no expiry). <project>/ads/<slug>/refs/<ref_id>.png when a project folder is
    given, else ~/.drama-studio/files/<slug>/<ref_id>.png. An existing file is never overwritten (re-rolls get a
    numbered name). Returns the absolute path."""
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(ref_id)).strip("-.") or "image"
    base = (pathlib.Path(project_dir).expanduser() / "ads" / slug / "refs") if project_dir else files_dir() / slug
    base.mkdir(parents=True, exist_ok=True)
    out, n = base / f"{safe}.png", 2
    while out.exists():
        out, n = base / f"{safe}-{n}.png", n + 1
    tmp = out.with_name(out.name + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, out)
    return str(out.resolve())


def cleanup(max_age_s=FILE_TTL_S, force=True):
    """Delete hosted files older than 48 h. Runs at startup and at most hourly on new saves."""
    now = time.time()
    if not force and now - _last_cleanup[0] < 3600:
        return 0
    _last_cleanup[0] = now
    n = 0
    for p in files_dir().glob("*"):
        try:
            if p.is_file() and now - p.stat().st_mtime > max_age_s:
                p.unlink()
                n += 1
        except OSError:
            pass
    return n


def save(data):
    """Store image bytes under an unguessable name. Returns the file name (<uuid hex>.png)."""
    cleanup(force=False)
    name = uuid.uuid4().hex + ".png"
    tmp = files_dir() / (name + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, files_dir() / name)
    return name


def file_path(name):
    """Path of a hosted file, or None for bad/unknown/expired names."""
    if not FILE_RE.match(name or ""):
        return None
    p = files_dir() / name
    if not p.is_file() or time.time() - p.stat().st_mtime > FILE_TTL_S:
        return None
    return p
