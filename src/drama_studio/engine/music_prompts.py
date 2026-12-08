"""Suno style prompts for drama-ad underscore (make_music), and the words that break them.

Why: Suno reads big feeling words ("dramatic", "epic", "cinematic", "intense", "amplify the emotion") as a cue for an
orchestral action score; members got pirate/battle music under a quiet family scene. What works: describe the SOUND
(instruments, key, tempo, how loud, what it does in the scene), never the feeling in big words, and always send the
negative tags below.

Template (one cue per story section):
  "<1-2 instruments> + <low support instrument>, <key> key, <bpm> bpm, <dynamics: very quiet / sparse / builds
   slowly>, intimate family drama TV underscore, <what it does in this section>, no drums"
Rules of thumb: piano + cello/strings, 60-76 bpm, "felt piano" for intimacy, "low sustained cello drone" for tension,
"slow string swell" for the payoff, one swell per cue (never "huge"). Leave the reveal silent: the cut to silence is
the loudest moment in the ad.
"""
import re

# Default negative_tags for make_music: blocks the action/trailer/pop directions Suno drifts into.
BED_NEGATIVE = ("drums, percussion, beat, vocals, singing, choir, lyrics, spoken word, guitar, synth lead, brass, "
                "horns, epic, heroic, adventure, action, orchestral hits, pirate, battle, trailer, uplifting pop, "
                "corporate, electronic, EDM drop")

# Words that pull Suno toward big orchestral action music. Matched as whole words ("drama" stays, "dramatic" goes).
RISKY = ("amplify the emotions", "amplify the emotion", "amplifies the emotion", "film score", "movie score",
         "full orchestra", "orchestral", "orchestra", "dramatic", "dramatically", "epic", "cinematic", "powerful", "intense", "intensity", "emotional climax",
         "climax", "amplify", "amplifies", "amplifying", "heroic", "huge", "massive", "soaring", "triumphant",
         "trailer", "blockbuster", "action", "adventure", "battle", "orchestral hits", "explosive")
_RISKY_RE = re.compile(r"\b(" + "|".join(sorted((re.escape(w) for w in RISKY), key=len, reverse=True)) + r")\b",
                       re.I)
_INSTR = re.compile(r"\b(piano|cello|strings?|violin|viola|guitar|harp|pad|bass|celesta|music.?box|organ|flute|"
                    r"clarinet|oboe|synth|bells?|marimba|drone)\b", re.I)
_BPM = re.compile(r"\b\d{2,3}\s*bpm\b", re.I)
_KEY = re.compile(r"\b(minor|major)\b", re.I)
_DYN = re.compile(r"\b(quiet|soft|sparse|gentle|tender|restrained|subtle|low|builds?|swell|calm|hushed)\b", re.I)

UNDERSCORE = "intimate family drama TV underscore that sits under dialogue"

# One cue per story section. Copy one, then swap the last clause for what the scene does.
SECTIONS = {
    "hook": ("low sustained cello drone with a few sparse dark felt piano notes, minor key, 66 bpm, very quiet and "
             "tense, intimate family drama TV underscore, uneasy, no melody yet, no drums"),
    "backstory": ("sparse soft felt piano in a low register, minor key, 68 bpm, long pauses between phrases, quiet "
                  "cello underneath, intimate family drama TV underscore that sits under narration, no drums"),
    "fight": ("soft piano with a slow pulsing low cello ostinato and a quiet sad violin line, minor key, 72 bpm, "
              "restrained tension, intimate family drama TV underscore, never loud, no drums"),
    "build": ("quiet piano and strings slowly rising over 15 seconds, minor key, 70 bpm, a soft heartbeat-like low "
              "string pulse, restrained build that stops abruptly, family drama TV underscore, no drums, no brass"),
    "reveal": None,   # silence: cut the music out on the reveal, bring the grief cue in after it
    "grief": ("tender solo felt piano with a warm slow cello melody, minor to major, 64 bpm, very soft and "
              "heartbreaking, intimate family drama TV underscore, no drums"),
    "together": ("warm piano with soft strings slowly swelling, major key, 70 bpm, gentle, bittersweet then hopeful, "
                 "intimate family drama TV underscore, one soft swell, no drums"),
    "cta": "soft warm simple piano melody, major key, 72 bpm, calm and tender, light underscore under talking, no drums",
}
SECTION_ORDER = ("hook", "backstory", "fight", "build", "reveal", "grief", "together", "cta")
ALIASES = {"suspicion": "backstory", "humiliation": "fight", "build into the reveal": "build", "payoff": "together",
           "coming together": "together", "close": "cta", "resolution": "together", "montage": "build"}

LEVEL_NOTE = ("level: the bed sits ~18 dB under the voices (the music tool measures it and corrects the gain; "
              "10 dB under was far too loud). A quiet scored bed under the whole story is fine; it does not have to "
              "drop out under dialogue. Silence on the reveal.")


def section_style(name):
    """The template style for a story section (hook, backstory, fight, build, reveal, grief, together, cta)."""
    k = ALIASES.get(str(name or "").strip().lower(), str(name or "").strip().lower())
    if k not in SECTIONS:
        raise ValueError(f"unknown section {name!r}: use one of {', '.join(SECTION_ORDER)}")
    if SECTIONS[k] is None:
        raise ValueError("the reveal gets no music: leave it silent (music sections=[[...]] around it) and start the "
                         "grief cue right after it")
    return SECTIONS[k]


def lint(style):
    """-> (cleaned style, removed risky words, advisory notes). Risky words are removed from what Suno gets because a
    negative tag can't undo a word in the style; notes say what the prompt is missing (advisory only)."""
    s = str(style or "")
    removed = sorted({m.group(0).lower() for m in _RISKY_RE.finditer(s)})
    if removed:
        s = _RISKY_RE.sub("", s)
        s = re.sub(r"\(\s*\)", "", s)
        s = re.sub(r"\s+([,.;])", r"\1", s)
        s = re.sub(r"([,;])\s*(?:[,;]\s*)+", r"\1 ", s)
        s = re.sub(r"\s{2,}", " ", s).strip(" ,;")
    notes = []
    if removed:
        notes.append("removed " + ", ".join(repr(w) for w in removed) + ": Suno turns big feeling words into an "
                     "action/trailer orchestra; describe instruments, key, tempo and how quiet instead")
    if not _INSTR.search(s):
        notes.append("name 1-2 instruments (e.g. 'felt piano + low cello')")
    if not _KEY.search(s):
        notes.append("give a key ('minor key', 'minor to major')")
    if not _BPM.search(s):
        notes.append("give a tempo (60-76 bpm sits under talking)")
    if not _DYN.search(s):
        notes.append("give the dynamics ('very quiet', 'sparse', 'one soft swell')")
    if not re.search(r"\bno drums\b", s, re.I):
        notes.append("'no drums' was added (drums pull it toward a beat)")
    return s, removed, notes


def guide():
    """What list_music / make_music show the AI about writing a custom bed."""
    return {"template": ("<1-2 instruments> + <low support instrument>, <key> key, <bpm> bpm, <dynamics>, "
                         "intimate family drama TV underscore, <what it does in this section>, no drums"),
            "avoid_words": ["dramatic", "epic", "cinematic", "powerful", "intense", "amplify the emotion",
                            "orchestral", "emotional climax", "huge", "trailer"],
            "negative_tags": BED_NEGATIVE,
            "one_cue_per_section": [{"section": k, "style": SECTIONS[k] or "SILENCE (no music on the reveal)"}
                                    for k in SECTION_ORDER],
            "level": LEVEL_NOTE}
