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
