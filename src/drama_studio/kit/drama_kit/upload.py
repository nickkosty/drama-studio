"""Upload a local file to Kie's temporary file host with YOUR key (env KIE_API_KEY) and print its public URL.
Kie keeps uploads ~24 h: upload refs right before you render. Free (no generation). Download a result URL too."""
import http.client, json, mimetypes, os, pathlib, ssl, time, urllib.error, urllib.request, uuid

UPLOAD = "https://kieai.redpandaai.co/api/file-stream-upload"


class UploadError(RuntimeError):
    pass


def _key():
    k = os.environ.get("KIE_API_KEY", "").strip()
    if not k:
        raise UploadError("set KIE_API_KEY first (your own Kie key; never paste it in chat)")
    return k


def upload(path, key=None):
    """Local file -> temporary public URL on Kie's file host. key defaults to env KIE_API_KEY."""
    path = pathlib.Path(path).expanduser()
    if not path.is_file():
        raise UploadError(f"not found: {path}")
    key = (key or "").strip() or _key()
    if os.environ.get("DRAMA_STUDIO_OFFLINE") == "1":
        raise UploadError("offline mode (DRAMA_STUDIO_OFFLINE=1): no upload")
    boundary = uuid.uuid4().hex
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    parts = []
    for name, val in (("uploadPath", "drama-kit/refs"), ("fileName", f"{uuid.uuid4().hex[:8]}-{path.name}")):
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{val}\r\n".encode())
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{path.name}\"\r\n"
                 f"Content-Type: {mime}\r\n\r\n".encode() + path.read_bytes() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(UPLOAD, method="POST", data=b"".join(parts),
                                 headers={"Authorization": f"Bearer {key}",
                                          "Content-Type": f"multipart/form-data; boundary={boundary}"})
    last = "unknown error"
    for attempt in range(4):     # 1 try + 3 retries with backoff (SSL 'bad record mac', resets, 5xx, timeouts)
        if attempt:
            time.sleep(2 ** attempt)
        try:
            d = json.loads(urllib.request.urlopen(req, timeout=300).read())
            data = d.get("data") or {}
            url = data.get("downloadUrl") or data.get("fileUrl")
            if url:
                return url
            last = str(d)[:300]
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}"
            if 400 <= e.code < 500 and e.code != 429:
                break
        except urllib.error.URLError as e:
            last = f"network error: {e.reason}"
        except (ssl.SSLError, ConnectionError, TimeoutError, http.client.HTTPException) as e:
            last = f"network error: {type(e).__name__}: {e}"
    raise UploadError(f"upload failed: {last.replace(key, '***')}")


def download(url, out):
    out = pathlib.Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".part")
    with urllib.request.urlopen(url, timeout=600) as r, open(tmp, "wb") as f:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
    os.replace(tmp, out)
    return out
