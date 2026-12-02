"""Caption cues: script text matched onto word timings (spelling + speaker from the script, timing from the
transcriber), 2-4 words per cue, never across two speakers, none under 0.7 s. Same code as the local kit."""
from ..kit.drama_kit.captions import _tok, cues, script_words  # noqa: F401
