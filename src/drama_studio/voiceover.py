"""Local voiceover tools: voice_clone + voiceover (optional ElevenLabs route; the Wan VO take is the default).

Everything here runs on the member's machine with their own ElevenLabs key. Nothing touches the Kie budget: ElevenLabs
bills characters (text to speech) / audio length (speech to speech) on the member's own plan. Paid calls default to
dry_run=true and need member_confirmed=true (the member said yes to the character count) before they run.
"""
import hashlib, pathlib, re, tempfile

from .engine import elevenlabs as el
from .engine.scriptfmt import VO_WPS


def _media():
    from .kit.drama_kit import media
    return media


def _data_dir():
    from . import db
    return db.data_dir()


def _file(p, what):
    q = pathlib.Path(str(p or "")).expanduser()
    if not str(p or "").strip() or not q.is_file():
        raise ValueError(f"{what} not found: {p}")
    return q.resolve()


def _confirm_refusal(what):
    return {"error": "refused", "reason": (f"{what} runs on the member's ElevenLabs plan: show them the plan above "
                                           "(characters / seconds) and ask once; after their yes call again with "
                                           "dry_run=false member_confirmed=true")}


def clone(key, missing, name, audio_paths, project_dir="", description="", remove_background_noise=False,
          dry_run=True, member_confirmed=False, reclone=False):
    who = str(name or "").strip().upper()
    if not who:
        raise ValueError("name is required (the character, e.g. DANA)")
    files = [_file(p, "audio_paths item") for p in (audio_paths or [])]
    if not files:
        raise ValueError("audio_paths is required: the character's clean on-screen lines (voice_clip output: calm "
                         "lines, not crying or shouting)")
    secs = round(sum(_media().duration(f) for f in files), 1)
    warns = []
    if secs < 10:
        warns.append(f"only {secs}s of audio: an instant clone gets closer with 30 s - 2 min of calm, clean lines (join "
                     "several voice_clip outputs from different takes)")
    if any(re.search(r"cry|sob|shout|scream", f.stem, re.I) for f in files):
        warns.append("a file name says crying/shouting: clone from calm lines, or every narration line sounds upset")
    have = el.load_voices(project_dir).get(who)
    plan = {"provider": "elevenlabs", "endpoint": "POST /v1/voices/add (instant voice clone)", "name": who,
            "files": [str(f) for f in files], "audio_seconds": secs, "remove_background_noise":
            bool(remove_background_noise), "saves_to": str(el.voices_file(project_dir)),
            "billing": el.PLAN_NOTE, "kie_credits": 0}
    if dry_run not in (False, "false", "False", 0):
        return {"dry_run": True, "plan": plan, "warnings": warns, "already_cloned": have,
                "key_present": bool(key), "next": "show the plan; after the member's yes: dry_run=false "
                                                  "member_confirmed=true"}
    if have and not reclone:
        return {"already_cloned": True, "voice_id": have["voice_id"], "name": who,
                "note": "this character already has a cloned voice; pass reclone=true to make a new one"}
    if member_confirmed is not True:
        return _confirm_refusal("voice cloning")
    if not key:
        return {"error": "refused", "reason": missing}
    r = el.clone(key, f"drama-studio {who}", files, description or f"{who}, drama-studio character voice",
                 remove_background_noise)
    entry = {"voice_id": r["voice_id"], "provider": "elevenlabs", "files": [str(f) for f in files],
             "audio_seconds": secs, "requires_verification": r["requires_verification"]}
    p = el.save_voice(project_dir, who, entry)
    out = {"ok": True, "name": who, "voice_id": r["voice_id"], "saved_to": str(p), "warnings": warns,
           "next": (f"voiceover provider=elevenlabs name={who} text=<narration> (text to speech), or take=<a take> "
                    "(speech to speech: fix a close that came out in a different voice)")}
    if r["requires_verification"]:
        out["warnings"] = warns + ["ElevenLabs flagged this voice for verification: finish it in the ElevenLabs app "
                                   "before using it"]
    return out


def _voice_id(name, voice_id, project_dir):
    if str(voice_id or "").strip():
        return str(voice_id).strip(), str(name or "").strip().upper() or "VOICE"
    who = str(name or "").strip().upper()
    if not who:
        raise ValueError("pass name=<character> (cloned with voice_clone) or voice_id")
    v = el.load_voices(project_dir).get(who)
    if not v:
        raise ValueError(f"no cloned voice for {who} in {el.voices_file(project_dir)}: run voice_clone name={who} "
                         f"audio_paths=[<voice_clip wav of {who}>] first (same project_dir)")
    return v["voice_id"], who


def voiceover(key, missing, provider="wan", name="", voice_id="", text="", take="", out="", project_dir="",
              speed=el.SPEED, model_id="", language_code=el.LANGUAGE, output_format=el.OUTPUT,
              remove_background_noise=False, swap=True, dry_run=True, member_confirmed=False):
    prov = str(provider or "wan").strip().lower()
    if prov == "wan":
        return {"provider": "wan", "default": True,
                "how": ["Write the narration as `[vo NAME] line` in its own beat (estimate prices it as a Wan take).",
                        "voice_clip: cut NAME's clean 6-9 s voice clip from a dialogue take (calm lines).",
                        "build_vo_prompt beat_text=<the VO beat> characters=[{name, sheet_ref, voice_ref}] room_ref=...",
                        "render_clip with its render_clip args (Wan 3.0, 720p): the take renders the shots AND speaks "
                        "the narration in NAME's voice. No extra account."],
                "elevenlabs": ("optional: provider=elevenlabs for cleaner narration over any footage or to fix a "
                               "close's voice (needs the member's own ElevenLabs account; see voice_clone)")}
    if prov != "elevenlabs":
        raise ValueError("provider must be wan (default, the VO take) or elevenlabs (your own ElevenLabs account)")
    vid, who = _voice_id(name, voice_id, project_dir)
    fmt = output_format or el.OUTPUT
    base = pathlib.Path(project_dir).expanduser() if str(project_dir or "").strip() else None
    if str(take or "").strip():   # speech to speech: same performance + timing, the cloned voice
        src = _file(take, "take")
        secs = round(_media().duration(src), 2)
        dest = pathlib.Path(out).expanduser() if str(out or "").strip() else src.with_name(
            src.stem + ("-voice" + src.suffix if swap else "-voice" + el._ext(fmt)))
        plan = {"provider": "elevenlabs", "mode": "speech_to_speech", "endpoint":
                f"POST /v1/speech-to-speech/{vid}", "model_id": model_id or el.STS_MODEL, "voice": who,
                "take": str(src), "audio_seconds": secs, "swap_back": bool(swap), "out": str(dest),
                "billing": el.PLAN_NOTE, "kie_credits": 0}
        if dry_run not in (False, "false", "False", 0):
            return {"dry_run": True, "plan": plan, "key_present": bool(key),
                    "note": "timing stays identical, so lip sync holds; then cut it like any take"}
        if member_confirmed is not True:
            return _confirm_refusal("speech to speech")
        if not key:
            return {"error": "refused", "reason": missing}
        m = _media()
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="ds-sts-"))
        wav = tmp / "take.wav"
        m.ffmpeg("-i", str(src), "-vn", "-ac", "1", "-ar", "44100", str(wav))
        audio = el.sts(key, vid, wav, model_id or el.STS_MODEL, fmt, remove_background_noise)
        conv = tmp / ("voice" + el._ext(fmt))
        conv.write_bytes(audio)
        dest.parent.mkdir(parents=True, exist_ok=True)
        has_video = any(s.get("codec_type") == "video" for s in m.probe(src).get("streams", []))
        if swap and has_video:
            m.ffmpeg("-i", str(src), "-i", str(conv), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                     "-af", "apad", "-t", f"{secs}", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dest))
        else:
            dest.write_bytes(audio)
        return {"ok": True, "mode": "speech_to_speech", "out": str(dest.resolve()), "voice": who,
                "take_seconds": secs, "voice_seconds": round(m.duration(conv), 2),
                "next": (f"sync_check after the cut; listen once: same words, same timing, {who}'s voice")}
    said = re.sub(r"\s+", " ", str(text or "")).strip()
    if not said:
        raise ValueError("pass text=<the narration> (text to speech) or take=<a take> (speech to speech)")
    body = el.tts_body(said, model_id or el.TTS_MODEL, language_code, speed)
    words = len(said.split())
    tag = hashlib.sha1(f"{vid}|{said}|{speed}".encode()).hexdigest()[:8]
    dest = pathlib.Path(out).expanduser() if str(out or "").strip() else \
        (base or _data_dir()) / "vo" / f"{who}-{tag}{el._ext(fmt)}"
    plan = {"provider": "elevenlabs", "mode": "text_to_speech", "endpoint": f"POST /v1/text-to-speech/{vid}",
            "voice": who, "characters": len(said), "words": words,
            "est_seconds": round(words / (VO_WPS * body["voice_settings"]["speed"] / el.SPEED), 1),
            "request": {**body, "output_format": fmt},
            "out": str(dest), "billing": el.PLAN_NOTE, "kie_credits": 0}
    if dry_run not in (False, "false", "False", 0):
        return {"dry_run": True, "plan": plan, "key_present": bool(key),
                "next": (f"show the member: {len(said)} characters on their ElevenLabs plan; after their yes call "
                         "again with dry_run=false member_confirmed=true")}
    if member_confirmed is not True:
        return _confirm_refusal("text to speech")
    if not key:
        return {"error": "refused", "reason": missing}
    audio = el.tts(key, vid, said, body["model_id"], language_code, body["voice_settings"]["speed"], fmt)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(audio)
    d = round(_media().duration(dest), 2)
    return {"ok": True, "mode": "text_to_speech", "out": str(dest.resolve()), "voice": who, "characters": len(said),
            "seconds": d, "words_per_s": round(words / d, 2) if d else None,
            "edl": {"vo": [{"src": str(dest.resolve()), "at": "<seconds in the cut where the narration starts>",
                            "duck_db": -17}]},
            "next": ("add it to the EDL's top-level `vo` list at the seconds where it plays (the takes duck under it), "
                     "cut, then music: the bed ducks under the narration too")}
