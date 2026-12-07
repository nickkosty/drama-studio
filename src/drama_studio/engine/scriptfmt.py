"""Script + facts parsing shared by the checker and the estimator.

Script format (markdown is fine):
  Title: ...                      optional preamble lines before the first beat (Key: value)
  BEAT 1: Kitchen, night [seedance] [pilot] [12s]
  Action lines are plain sentences.
  NAME: spoken line               NAME (quietly): line  also works
  VO: narration line              (VO / Narrator / Voiceover)
  [vo NAME] narration line        a named voiceover: NAME narrates off screen in their own voice (a VO take:
                                  one Wan take that renders the shots and speaks the lines from NAME's voice clip)
  On screen: TEXT CARD
Tags in [brackets] on a BEAT header are optional: a model key from engine/prices.py (seedance, wan, ...),
[pilot] marks the pilot take, [Ns] forces the clip length, [480p]/[720p] forces resolution.
"""
import re

SPEAKER = re.compile(r"^([A-Z][\w .'-]{0,30}?)(?:\s*\(.*?\))?:\s*(.+)$")
BEAT = re.compile(r"^(?:#+\s*)?BEAT\s*([\w.-]+)\s*[:.\-]?\s*(.*)$", re.I)
TAG = re.compile(r"\[([^\]]+)\]")
VO_NAMES = ("vo", "narrator", "voiceover", "v.o.", "voice over")
VO_LINE = re.compile(r"^\[\s*(?:vo|v\.o\.|voiceover)\s+([A-Za-z][\w .'-]{0,30}?)\s*\]\s*:?\s*(.+)$", re.I)


def parse_script(text):
    meta, beats, cur = {}, [], None
    for raw in text.splitlines():
        line = raw.strip().strip("*").strip()
        if not line or line.startswith("<!--") or line.startswith(">"):
            continue
        m = BEAT.match(line)
        if m:
            rest = m.group(2)
            tags = [t.strip().lower() for t in TAG.findall(rest)]
            title = TAG.sub("", rest).strip(" -:")
            cur = {"id": m.group(1), "name": f"BEAT {m.group(1)}", "title": title, "tags": tags, "items": []}
            beats.append(cur)
            continue
        if line.startswith("#") or line.startswith("---"):
            continue
        if cur is None:
            km = re.match(r"^([A-Za-z][\w ]{0,30}):\s*(.+)$", line)
            if km:
                meta[km.group(1).strip().lower()] = km.group(2).strip()
            continue
        vm = VO_LINE.match(line)
        if vm:   # [vo NAME] line: named narration ('narrator', never 'speaker': nobody on screen says it)
            who, said = vm.group(1).strip().upper(), vm.group(2).strip()
            cur["items"].append({"kind": "vo", "narrator": who, "text": said, "raw": f"{who} (VO): {said}"})
            continue
        sm = SPEAKER.match(line)
        if line.lower().startswith("on screen"):
            cur["items"].append({"kind": "card", "text": line.split(":", 1)[-1].strip(), "raw": line})
        elif sm and sm.group(1).strip().lower() in VO_NAMES:
            cur["items"].append({"kind": "vo", "text": sm.group(2).strip(), "raw": line})
        elif sm:
            cur["items"].append({"kind": "say", "speaker": sm.group(1).strip().upper(), "text": sm.group(2).strip(),
                                 "raw": f"{sm.group(1).strip()}: {sm.group(2).strip()}"})
        else:
            cur["items"].append({"kind": "act", "text": line, "raw": line})
    return meta, beats


def vo_lines(beat):
    """The beat's named narration lines ([vo NAME]): a beat with any of them is a VO take."""
    return [it for it in beat["items"] if it["kind"] == "vo" and it.get("narrator")]


VO_WPS = 2.3          # calm narration pace that shipped (2.3-2.6 words/s); slower reads as grief, faster as an ad
VO_WPS_MAX = 2.6
VO_BREATH = 1.5       # room before the first word and after the last


def vo_seconds(words):
    """Take length a narration needs: words at ~2.3 words/s + breathing room."""
    return words / VO_WPS + VO_BREATH


def parse_facts(text):
    """FACTS.md: `- Key: value` lines. Returns lower-case keys -> value strings."""
    out = {}
    for raw in (text or "").splitlines():
        m = re.match(r"^\s*[-*]?\s*\**([A-Za-z][A-Za-z /()]{1,40}?)\**\s*:\s*(.+)$", raw)
        if m:
            v = m.group(2).strip()
            if v and not v.startswith("<") and "fill in" not in v.lower():
                out[m.group(1).strip().lower()] = v
    return out


def split_list(v):
    return [x.strip().strip('"').strip() for x in re.split(r"[|;,]", v or "") if x.strip().strip('"').strip()]


_NUM = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5"}


def norm(s):
    s = re.sub(r"[^a-z0-9%]+", " ", (s or "").lower())
    return " ".join(_NUM.get(w, w) for w in s.split())


def contains_phrase(text, phrase):
    a, b = f" {norm(text)} ", f" {norm(phrase)} "
    return bool(norm(phrase)) and b in a
