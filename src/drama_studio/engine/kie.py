"""Minimal Kie.ai client (public API, https://docs.kie.ai) driven by the MEMBER's key.

The key is passed per call (from the X-Kie-Key request header). It is never stored, logged or echoed; every
error message is scrubbed of it before it leaves this module.

Endpoints:
  GET  /api/v1/chat/credit                  remaining credits (free)
  POST /api/v1/jobs/createTask {model, input}   start a generation (PAID; callers check the budget first)
  GET  /api/v1/jobs/recordInfo?taskId=...   state: waiting|queuing|generating|success|fail (free)
"""
import http.client, json, os, ssl, time, urllib.error, urllib.parse, urllib.request

API = "https://api.kie.ai"


# Kie DNS fallback: when *.kie.ai stops resolving (registrar outage, Dec 8 2026) connect to Kie's published
# edge IP instead; TLS still checks the real hostname. KIE_IP overrides the IP, KIE_IP=off disables it.
def _kie_dns_fallback():
    import socket
    if getattr(socket, "_kie_fallback", False):
        return
    ip = os.environ.get("KIE_IP", "104.18.4.14")
    if ip == "off":
        return
    real = socket.getaddrinfo

    def gai(host, *a, **k):
        try:
            return real(host, *a, **k)
        except socket.gaierror:
            if isinstance(host, str) and (host == "kie.ai" or host.endswith(".kie.ai")):
                return real(ip, *a, **k)
            raise
    socket.getaddrinfo = gai
    socket._kie_fallback = True


_kie_dns_fallback()


class KieError(RuntimeError):
    pass


def _scrub(s, key):
    return s.replace(key, "***") if key else s


def _req(key, method, url, body=None, timeout=60):
    if os.environ.get("DRAMA_STUDIO_OFFLINE") == "1":
        raise KieError("offline mode (DRAMA_STUDIO_OFFLINE=1): no Kie network calls")
    if not key or not key.strip():
        raise KieError("missing Kie key: add your own Kie key to your MCP client config")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, method=method, data=data,
                                 headers={"Authorization": f"Bearer {key.strip()}", "Content-Type": "application/json"})
    tries = 4 if method == "GET" else 1   # GETs are free + idempotent: retry flaky SSL/connection errors; never re-POST
    for attempt in range(tries):
        try:
            return json.loads(urllib.request.urlopen(req, timeout=timeout).read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code >= 500 and attempt < tries - 1:
                time.sleep(2 ** attempt)
                continue
            raise KieError(_scrub(f"Kie HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:400]}", key)) from None
        except (urllib.error.URLError, ssl.SSLError, ConnectionError, TimeoutError, http.client.HTTPException) as e:
            if attempt < tries - 1:
                time.sleep(2 ** attempt)
                continue
            raise KieError(_scrub(f"Kie network error: {getattr(e, 'reason', e)}", key)) from None


def credits(key):
    r = _req(key, "GET", f"{API}/api/v1/chat/credit")
    return r.get("data", r)


def create_task(key, model_api, inp):
    """PAID. Returns the task id."""
    r = _req(key, "POST", f"{API}/api/v1/jobs/createTask", {"model": model_api, "input": inp})
    if r.get("code") != 200 or not (r.get("data") or {}).get("taskId"):
        raise KieError(_scrub(f"createTask failed: {str(r)[:400]}", key))
    return r["data"]["taskId"]


def record_info(key, task_id):
    q = urllib.parse.urlencode({"taskId": task_id})
    return _req(key, "GET", f"{API}/api/v1/jobs/recordInfo?{q}").get("data") or {}


def parse_state(d):
    """-> (state, urls, fail_reason) from a recordInfo payload."""
    st = d.get("state") or "unknown"
    urls = []
    if st == "success":
        try:
            urls = (json.loads(d.get("resultJson") or "{}").get("resultUrls")) or []
        except ValueError:
            urls = []
    return st, urls, (d.get("failMsg") or d.get("failCode")) if st == "fail" else None


def _audio_items(obj):
    """Audio clip dicts from any of the shapes Kie uses for Suno tasks: {data: [...]}, {sunoData: [...]},
    a bare list, or nested one level under response/data."""
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]
    if not isinstance(obj, dict):
        return []
    for k in ("data", "sunoData", "clips", "tracks", "resultObject"):
        v = obj.get(k)
        if isinstance(v, list) and any(isinstance(x, dict) for x in v):
            return [x for x in v if isinstance(x, dict)]
        if isinstance(v, dict):
            inner = _audio_items(v)
            if inner:
                return inner
    return []


def _first_url(it, keys):
    for k in keys:
        v = it.get(k)
        if isinstance(v, str) and v.startswith("http"):
            return v
    return None


def parse_audio(d):
    """-> (state, takes, fail_reason) for a Suno music/sounds task.

    takes = [{url, stream_url, id, duration, title, streaming_only}]. The docs put the clips in data.response.data[]
    (audio_url, stream_audio_url, image_url, id, duration); resultJson may hold the same object as a string or a plain
    {resultUrls: [...]}. A clip with only a stream URL (Suno's early 'text' stage) is kept but marked streaming_only,
    and the task counts as finished only when at least one clip has a real audio_url."""
    st = d.get("state") or "unknown"
    items = _audio_items(d.get("response") or {})
    if not items:
        raw = d.get("resultJson")
        try:
            rj = json.loads(raw) if isinstance(raw, str) and raw.strip() else (raw if isinstance(raw, dict) else {})
        except ValueError:
            rj = {}
        items = _audio_items(rj)
        if not items:
            items = [{"audio_url": u} for u in (rj.get("resultUrls") or []) if isinstance(u, str)]
    takes = []
    for i, it in enumerate(items):
        url = _first_url(it, ("audio_url", "audioUrl", "source_audio_url", "sourceAudioUrl", "url"))
        stream = _first_url(it, ("stream_audio_url", "streamAudioUrl", "source_stream_audio_url"))
        if not url and not stream:
            continue
        raw_d = it.get("duration")
        try:
            dur = float(raw_d) if raw_d is not None else None
        except (TypeError, ValueError):
            dur = None
        takes.append({"url": url or stream, "stream_url": stream, "id": str(it.get("id") or i + 1),
                      "duration": dur, "title": it.get("title") or "", "streaming_only": not url})
    if st == "success" and takes and all(t["streaming_only"] for t in takes):
        st = "generating"   # only stream previews so far: keep polling for the full file
    return st, takes, (d.get("failMsg") or d.get("failCode")) if st == "fail" else None


def upload_file(key, path):
    """Local file -> temporary public URL on Kie's file host (free, ~24 h), same code as the kit's `upload`.
    Used in local stdio mode so local paths work as render refs."""
    from ..kit.drama_kit import upload as kit_upload
    if not key or not key.strip():
        raise KieError("KIE_API_KEY is not set: needed to upload local files to Kie's file host")
    try:
        return kit_upload.upload(path, key)
    except kit_upload.UploadError as e:
        raise KieError(_scrub(str(e), key)) from None
