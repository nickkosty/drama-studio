"""Caption cues: script text matched onto word timings (spelling + speaker from the script, timing from the
transcriber), 2-4 words per cue, never across two speakers, on while spoken (+0.1 s) and off in pauses, no
minimum length, no merging. Same code as the local kit."""
from ..kit.drama_kit.captions import _tok, cues, script_words  # noqa: F401
