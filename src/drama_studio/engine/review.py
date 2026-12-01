"""Gemini watches a video WITH sound, by public URL: a shot-by-shot breakdown of a reference ad (edit template),
or a timestamped fix list for the member's cut. Gemini samples ~1 fps: trust its story, pacing, glitch and close
notes; verify sub-second sync claims locally with the kit's sync check before re-cutting."""
import json, os, pathlib, shutil, subprocess, tempfile, urllib.request

MAX_BYTES = int(os.environ.get("MAX_VIDEO_MB", "300")) * 1024 * 1024

BREAKDOWN = """You are a senior short-form ad editor. Watch this whole ad WITH sound and map every shot.
Return ONLY JSON: {"duration_s":n,"shots":[{"start":s,"end":s,"shot":"wide|medium|close|extreme close|insert|over-shoulder|selfie|text card","who_on_screen":"","who_speaks":"","line":"exact words or empty","action":"","emotion":"","why_cut_here":"line ended | reaction | reveal | on the beat | mid-word | other","audio":"dialogue|VO|music only|silence|sfx","on_screen_text":""}],
"pacing":{"median_shot_s":n,"cuts_per_min":n},"hook_0_3s":"","where_product_first_seen_s":n,"music_cues":[{"start":s,"end":s,"mood":""}],"silences":[{"start":s,"end":s,"why":""}],"edit_rules":["8-12 concrete rules an editor could copy, with numbers"]}"""

REVIEW = """You are a brutal senior ad editor reviewing an AI-generated drama ad before it runs as a paid social ad. Watch it WITH sound.
List every problem with a timestamp, worst first, as markdown lines: `mm:ss.s | BLOCKER/MAJOR/MINOR | problem | exact fix (trim to x, cut to y, hold z s, swap shot, re-roll)`.
Check: the first 3 seconds stop the scroll; dead air or late cuts (cut 0.2-0.4 s after the last word unless a reaction is held on purpose); cuts mid-word; lip-sync drift; AI glitches (hands, faces morphing, extra people, people fading into furniture, warped text, wrong props/wardrobe between shots, daylight in a night scene); voice changes for the same character; audio level jumps, music fighting dialogue; captions wrong/late/covering faces or the product; story confusion (would a stranger follow it on mute?); the product readable when it matters; anything slow after the payoff; the close flowing in the speaker's own voice, not a list of sales lines.
Do NOT flag actors whose eyeline is near the lens: off-center eyelines are normal and not a defect.
End with: overall score /10, the 3 changes that matter most, and the target runtime if it drags."""


def build_prompt(mode, script_text=None, reference_breakdown=None):
    if mode not in ("review", "breakdown"):
        raise ValueError("mode must be review or breakdown")
    prompt = BREAKDOWN if mode == "breakdown" else REVIEW
    if mode == "review":
        if reference_breakdown:
            prompt += "\n\nMatch the pacing and edit rules of this reference breakdown:\n" + reference_breakdown[:12000]
        if script_text:
            prompt += "\n\nThe approved script (every line should be heard, in order):\n" + script_text[:8000]
    return prompt


def probe_duration(url, timeout=30):
    """ffprobe reads the URL's header (a plain HTTP GET to the member's own file, never a paid API)."""
    if not shutil.which("ffprobe"):
        raise RuntimeError("ffprobe not available on the server: pass duration_s")
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", url],
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError(f"could not read the video URL: {r.stderr[-300:]}")
    return float(json.loads(r.stdout)["format"]["duration"])


def _download(url, out):
    with urllib.request.urlopen(url, timeout=600) as r, open(out, "wb") as f:
        n = 0
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            n += len(b)
            if n > MAX_BYTES:
                raise RuntimeError(f"video is over {MAX_BYTES // (1024 * 1024)} MB: send a 480p proxy")
            f.write(b)


def run_live(client, video_url, prompt, model_list=None):
    """PAID (member's Gemini key). Download (or a local file in local mode) -> 640p proxy -> Files API ->
    generateContent. model_list: the member's model id(s); default list otherwise."""
    work = pathlib.Path(tempfile.mkdtemp(prefix="gem-"))
    try:
        src, px = work / "src.mp4", work / "proxy.mp4"
        if video_url.startswith(("http://", "https://")):
            _download(video_url, src)
        else:
            src = pathlib.Path(video_url).expanduser()
        use = src
        if shutil.which("ffmpeg"):
            r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(src), "-vf", "scale=-2:640", "-r", "24",
                                "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-c:a", "aac", "-b:a", "96k",
                                "-ac", "1", str(px)], capture_output=True)
            if r.returncode == 0:
                use = px
        f = client.upload(use)
        return client.analyze(f, prompt, model_list)
    finally:
        shutil.rmtree(work, ignore_errors=True)
