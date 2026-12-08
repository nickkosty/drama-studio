"""Nightly 2026-12-08 regressions: TTS delivery tags stripped by default, final_check lead_air (quiet before the
first word), story_check cold-viewer prompt asks about unexplained jumps, impossible actions and lines with no job.

Synthetic media only (ffmpeg lavfi). No network, no paid calls.
  uv run python tests/regressions_nightly_1208_test.py
"""
import os, pathlib, subprocess, sys, tempfile, warnings

warnings.filterwarnings("ignore")
TMP = pathlib.Path(tempfile.mkdtemp(prefix="ds-n1208-"))
os.environ.update({"DRAMA_STUDIO_HOME": str(TMP / "home"), "DRAMA_STUDIO_OFFLINE": "1"})
os.environ.pop("KIE_API_KEY", None)

from drama_studio.engine import elevenlabs as el, story_check as stc  # noqa: E402
from drama_studio.kit.drama_kit import final_check  # noqa: E402

HARM = "(0.30*sin(2*PI*150*t)+0.20*sin(2*PI*300*t)+0.15*sin(2*PI*450*t)+0.10*sin(2*PI*600*t))"


def ok(cond, label):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        sys.exit(1)


# 1. ElevenLabs: delivery tags stripped, [pause] kept, keep_tags opt-out
clean, tags = el.strip_tags("[quietly, hurt] My mistake was showing her. [softly] It was [pause] mine.")
ok(clean == "My mistake was showing her. It was [pause] mine." and len(tags) == 2, "strip_tags drops delivery tags, keeps [pause]")
ok("[" not in el.tts_body("[whispers] Hello there.")["text"], "tts_body strips tags by default")
ok(el.tts_body("[whispers] Hello there.", keep_tags=True)["text"].startswith("[whispers]"), "keep_tags=True keeps them")


# 2. final_check lead_air on synthetic audio: voice at 0.9 s over near-silence = FAIL; voice at 0.1 s = nothing;
#    a loud hit at 0 s then voice at 0.9 s = nothing (the hit carries the open)
def mk(name, expr):
    p = TMP / name
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=48000:d=3",
                    "-c:a", "pcm_s16le", str(p)], check=True)
    return str(p)


voice = lambda a, b: f"if(between(t,{a},{b}),{HARM},0)"  # noqa: E731
words = lambda a: [{"w": "Babe,", "s": a, "e": a + 0.4}, {"w": "look", "s": a + 0.5, "e": a + 0.9}]  # noqa: E731
late = mk("late.wav", voice(0.9, 1.9) + "+0.0005*sin(2*PI*90*t)")
early = mk("early.wav", voice(0.1, 1.1) + "+0.0005*sin(2*PI*90*t)")
hit = mk("hit.wav", voice(0.9, 1.9) + "+if(lt(t,0.15),0.9*sin(2*PI*60*t),0)")
for path, w, want, label in [(late, words(0.9), "FAIL", "0.9 s quiet open = FAIL"),
                             (early, words(0.1), None, "line at 0.1 s = no flag"),
                             (hit, words(0.9), None, "loud hit carries a 0.9 s open = no flag")]:
    rows = []
    final_check._lead_air(rows, path, w, [])
    got = next((r for r in rows if "lead_air" in str(r)), None)
    ok((want is None and got is None) or (want and got and want in str(got)), f"lead_air: {label}")
rows = []
final_check._lead_air(rows, late, words(0.9), [(0.0, 1.0)])
ok(not rows, "lead_air: a planned hold on the opening clip is respected")

# 3. story_check prompt carries the new questions
P = stc.PROMPT
ok("why is she telling me" in P and "physically happen" in P and "carry me there" in P,
   "story_check asks about lines with no job, impossible actions and unexplained jumps")
print("ALL PASS")
