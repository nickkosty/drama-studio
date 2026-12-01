"""Gemini REST client (Files API + generateContent) driven by the MEMBER's key (X-Gemini-Key header).
Never stored, logged or echoed. Busy models are retried, then the next model in the list is tried.
Docs: https://ai.google.dev/gemini-api/docs/vision and /files."""
import json, os, pathlib, time, urllib.error, urllib.request

BASE = "https://generativelanguage.googleapis.com"
DEFAULT_MODELS = ["gemini-3.5-flash", "gemini-3-flash-preview", "gemini-2.5-flash"]
RETRY = ("unavailable", "resource_exhausted", "too many", "overloaded", "503", "429", "deadline", "internal")


class GeminiError(RuntimeError):
    pass


def models():
    env = os.environ.get("GEMINI_MODEL", "").strip()
    return [env] if env else list(DEFAULT_MODELS)


class Client:
    def __init__(self, key):
        if not key or not key.strip():
            raise GeminiError("missing X-Gemini-Key header: add your own Gemini key to your MCP client config")
        self.key = key.strip()

    def _scrub(self, s):
        return s.replace(self.key, "***")

    def _call(self, req, timeout=300, raw=False):
        if os.environ.get("DRAMA_STUDIO_OFFLINE") == "1":
            raise GeminiError("offline mode (DRAMA_STUDIO_OFFLINE=1): no Gemini network calls")
        try:
            r = urllib.request.urlopen(req, timeout=timeout)
            return r if raw else json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise GeminiError(self._scrub(f"Gemini HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:500]}")) from None
        except urllib.error.URLError as e:
            raise GeminiError(self._scrub(f"Gemini network error: {e.reason}")) from None

    def upload(self, path, mime="video/mp4"):
        data = pathlib.Path(path).read_bytes()
        start = urllib.request.Request(
            f"{BASE}/upload/v1beta/files", method="POST",
            data=json.dumps({"file": {"display_name": pathlib.Path(path).name}}).encode(),
            headers={"x-goog-api-key": self.key, "X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
                     "X-Goog-Upload-Header-Content-Length": str(len(data)),
                     "X-Goog-Upload-Header-Content-Type": mime, "Content-Type": "application/json"})
        r = self._call(start, raw=True)
        url = r.headers.get("X-Goog-Upload-URL") or r.headers.get("x-goog-upload-url")
        if not url:
            raise GeminiError("Files API did not return an upload URL")
        put = urllib.request.Request(url, method="POST", data=data,
                                     headers={"X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize",
                                              "Content-Length": str(len(data))})
        f = self._call(put, timeout=900).get("file") or {}
        name = f.get("name")
        for _ in range(120):
            if f.get("state") == "ACTIVE":
                return f
            if f.get("state") == "FAILED":
                raise GeminiError("Gemini could not process the video")
            time.sleep(5)
            f = self._call(urllib.request.Request(f"{BASE}/v1beta/{name}", headers={"x-goog-api-key": self.key}))
        raise GeminiError("Gemini file stayed in PROCESSING")

    def generate(self, model, file_res, prompt):
        body = {"contents": [{"role": "user", "parts": [
            {"file_data": {"mime_type": file_res.get("mimeType", "video/mp4"), "file_uri": file_res["uri"]}},
            {"text": prompt}]}]}
        req = urllib.request.Request(f"{BASE}/v1beta/models/{model}:generateContent", method="POST",
                                     data=json.dumps(body).encode(),
                                     headers={"x-goog-api-key": self.key, "Content-Type": "application/json"})
        d = self._call(req, timeout=600)
        parts = ((d.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts).strip()
        if not text:
            raise GeminiError(f"empty Gemini answer: {str(d)[:300]}")
        return text, d.get("usageMetadata") or {}

    def analyze(self, file_res, prompt, model_list=None):
        last = ""
        for model in (model_list or models()):
            for attempt in range(3):
                try:
                    text, usage = self.generate(model, file_res, prompt)
                    return {"model": model, "text": text, "usage": usage}
                except GeminiError as e:
                    last = str(e)
                    if not any(k in last.lower() for k in RETRY):
                        raise
                    time.sleep(15 * (attempt + 1))
        raise GeminiError(f"all Gemini models busy: {last[:300]}")
