"""Optional ElevenLabs route (the member's OWN ElevenLabs account + API key; never Kie credits).

Endpoints (verify at https://elevenlabs.io/docs/api-reference, last checked Dec 2026):
  instant voice clone  POST /v1/voices/add                    multipart: name, files[], description,
                                                              remove_background_noise -> {voice_id, requires_verification}
                       https://elevenlabs.io/docs/api-reference/voices/ivc/create
  text to speech       POST /v1/text-to-speech/{voice_id}?output_format=...   JSON: text, model_id, language_code,
                                                              voice_settings{speed, ...} -> audio bytes
                       https://elevenlabs.io/docs/api-reference/text-to-speech/convert
  speech to speech     POST /v1/speech-to-speech/{voice_id}?output_format=... multipart: audio, model_id,
                                                              remove_background_noise -> audio bytes (same timing)
                       https://elevenlabs.io/docs/api-reference/speech-to-speech/convert (the docs now list the
                       same call as /v1/voice-changer/{voice_id}; we try that path when the first answers 404)
Auth header: xi-api-key. Voice cloning needs a paid plan (Starter or higher); the key needs Voices read+write and
Text to Speech + Speech to Speech (voice changer) permissions.
Billing: text to speech is billed in characters on the member's plan; speech to speech by audio length.
"""
import json, mimetypes, pathlib, urllib.error, urllib.parse, urllib.request, uuid, re

API = "https://api.elevenlabs.io"
TTS_MODEL = "eleven_turbo_v2_5"           # language_code=en: the multilingual model drifted accents
STS_MODEL = "eleven_english_sts_v2"
LANGUAGE = "en"
SPEED = 0.82                              # calm narration; adjustable 0.7-1.2 (the API's range)
SPEED_RANGE = (0.7, 1.2)
OUTPUT = "mp3_44100_128"                  # wav_44100 / pcm need a Pro plan
PLAN_NOTE = ("ElevenLabs is optional and billed on YOUR ElevenLabs plan (characters for text to speech, audio length "
             "for speech to speech), never Kie credits. Voice cloning needs a paid plan (Starter or higher); the API "
             "key needs Voices read+write and Text to Speech + Speech to Speech permissions.")


class ElevenLabsError(RuntimeError):
    def __init__(self, msg, code=None):
        super().__init__(msg)
        self.code = code


def _ext(output_format):
    f = str(output_format or OUTPUT).lower()
    return ".mp3" if f.startswith("mp3") else ".wav" if f.startswith("wav") else ".opus" if f.startswith("opus") \
        else ".pcm"


def _multipart(fields, files):
    """fields: [(name, value)], files: [(field, path)] -> (body, content_type)."""
    bnd = "----drama" + uuid.uuid4().hex
    out = []
    for k, v in fields:
        out += [f"--{bnd}\r\n".encode(), f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode(),
                str(v).encode(), b"\r\n"]
    for k, p in files:
        p = pathlib.Path(p)
        mt = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        out += [f"--{bnd}\r\n".encode(),
                f'Content-Disposition: form-data; name="{k}"; filename="{p.name}"\r\nContent-Type: {mt}\r\n\r\n'.encode(),
                p.read_bytes(), b"\r\n"]
    out.append(f"--{bnd}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={bnd}"


def _post(key, path, body, ctype, timeout=180):
    req = urllib.request.Request(API + path, data=body, method="POST",
                                 headers={"xi-api-key": key, "Content-Type": ctype, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8", "replace")[:400]
        except Exception:  # noqa: BLE001
            detail = ""
        raise ElevenLabsError(f"ElevenLabs {e.code} on {path.split('?')[0]}: {detail}", e.code) from None


def clone(key, name, files, description="", remove_background_noise=False):
    """Instant voice clone from clean samples. Returns {voice_id, requires_verification}."""
    fields = [("name", name)]
    if description:
        fields.append(("description", description))
    if remove_background_noise:
        fields.append(("remove_background_noise", "true"))
    body, ct = _multipart(fields, [("files", f) for f in files])
    d = json.loads(_post(key, "/v1/voices/add", body, ct))
    if not d.get("voice_id"):
        raise ElevenLabsError(f"no voice_id in the clone response: {str(d)[:200]}")
    return {"voice_id": d["voice_id"], "requires_verification": bool(d.get("requires_verification"))}


def check_speed(speed):
    s = float(SPEED if speed is None else speed)
    if not SPEED_RANGE[0] <= s <= SPEED_RANGE[1]:
        raise ValueError(f"speed must be {SPEED_RANGE[0]}-{SPEED_RANGE[1]} (default {SPEED}), got {s}")
    return s


_TAG = re.compile(r"\[(?!pause\])[^\]]*\]", re.I)


def strip_tags(text):
    """Remove delivery/emotion tags ([quietly], [softly], [whispers], [sad]...) and keep [pause]. In production these
    tags pushed cloned voices into a whisper or rasp, lowered the pitch and made the read quieter; the plain line on
    the natural setting (stability 0.5) matched the on-camera voice better. Returns (clean_text, removed_tags)."""
    tags = _TAG.findall(text or "")
    return re.sub(r"\s{2,}", " ", _TAG.sub("", text or "")).strip(), tags


def tts_body(text, model_id=TTS_MODEL, language_code=LANGUAGE, speed=SPEED, voice_settings=None, keep_tags=False):
    vs = {**(voice_settings or {}), "speed": check_speed(speed)}
    if not keep_tags:
        text, _ = strip_tags(text)
    body = {"text": text, "model_id": model_id or TTS_MODEL, "voice_settings": vs}
    if language_code:
        body["language_code"] = language_code
    return body


def tts(key, voice_id, text, model_id=TTS_MODEL, language_code=LANGUAGE, speed=SPEED, output_format=OUTPUT,
        voice_settings=None, keep_tags=False):
    """Text to speech in the cloned voice. Delivery tags are stripped unless keep_tags. Returns audio bytes."""
    q = urllib.parse.urlencode({"output_format": output_format or OUTPUT})
    body = tts_body(text, model_id, language_code, speed, voice_settings, keep_tags)
    return _post(key, f"/v1/text-to-speech/{urllib.parse.quote(voice_id)}?{q}", json.dumps(body).encode(),
                 "application/json")


def sts(key, voice_id, audio_path, model_id=STS_MODEL, output_format=OUTPUT, remove_background_noise=False):
    """Speech to speech: the same performance and timing, in the cloned voice. Returns audio bytes."""
    fields = [("model_id", model_id or STS_MODEL)]
    if remove_background_noise:
        fields.append(("remove_background_noise", "true"))
    body, ct = _multipart(fields, [("audio", audio_path)])
    q = urllib.parse.urlencode({"output_format": output_format or OUTPUT})
    vid = urllib.parse.quote(voice_id)
    try:
        return _post(key, f"/v1/speech-to-speech/{vid}?{q}", body, ct)
    except ElevenLabsError as e:
        if e.code != 404:
            raise
        return _post(key, f"/v1/voice-changer/{vid}?{q}", body, ct)


# ---------------------------------------------------------------- per-project voices (voice_id per character)

def voices_file(project_dir=""):
    if str(project_dir or "").strip():
        return pathlib.Path(project_dir).expanduser() / "voices" / "elevenlabs.json"
    from .. import db
    return db.data_dir() / "elevenlabs_voices.json"


def load_voices(project_dir=""):
    p = voices_file(project_dir)
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return {}


def save_voice(project_dir, name, entry):
    p = voices_file(project_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    cur = load_voices(project_dir)
    cur[str(name).strip().upper()] = entry
    p.write_text(json.dumps(cur, indent=1))
    return p
