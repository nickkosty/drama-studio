"""Cold-viewer story check (free, prompt only, no API call inside).

script_check lints the mechanics; this reads the story the way a stranger in the feed meets it: in order, once, with
no context. It builds a prompt for the member's OWN model (the AI app they're already talking to) to answer: every
spot where a first-time viewer would stop and think "wait, what?", tied to the exact line, with a one-line fix.
Notes only, never pass/fail: the member decides which ones to fold into the script before Stop 1.

build(script, hooks=False, audience="")  -> {"system", "prompt", ...}
parse(answer)                            -> [{"kind", "line", "q", "fix"}] (best effort, from the format asked for)
"""
import re

DEFAULT_AUDIENCE = "an adult scrolling a social media feed"

SYSTEM = ("You are {who}. A short video ad starts playing: a drama acted out by people, maybe with voiceover. You "
          "have never seen this story or these people. You only know what the video shows and says, in order, as it "
          "plays. You are not a writer and you do not judge quality; you just notice where you got lost.")

PROMPT = """Below is the script of the video (spoken lines plus descriptions of what you see; ignore production \
notes, file names, tags in [brackets] and anything that is clearly instructions to the crew).

Go through it twice, in order, as a first-time viewer, and write down every spot where you'd stop and think \
"wait, what?" or "huh?" or would type a question in the comments.

Pass 1, WATCHING (who, what, why):
- who a line is said TO: could it be heard as aimed at the wrong person? (a pet name, "you", with two people near);
- who someone is: a name, relationship or term used before it's explained, or never;
- order: who has the object, who speaks first, what we saw happen; does it look the way it's described?
- the opening should make you wonder; flag any line there that explains the answer instead of letting you wonder;
- an object or detail the camera or a line points at: do I get what it means that THIS person has or uses it right \
now? If I'd ask "ok, so what's the significance?", flag it;
- an action that wouldn't read on screen (a push with no contact, a feeling with no visible action, an object slammed or \
thrown that we never actually see), or one that couldn't physically happen in the room as described;
- a jump to a new place, time or close-up with nothing said or shown to carry me there (where are we now, and why?).

Pass 2, LISTENING (every spoken line, by ear):
- a line that repeats or re-asks something just said or shown, even in other words or by another speaker or the \
narrator (twice the same info = I check out);
- a line that's odd for that person to say, or a judgment with no reason given: why would she put it that way?
- a line whose job I can't tell: what is it telling me that matters to the story? If I'd ask "why is she telling me \
this?", flag it;
- one word or name said again and again across nearby lines until it sounds odd;
- a sentence that's clumsy, tangled or ungrammatical out loud.

Then: logic holes a commenter would point out (why didn't she just..., how did he know...), at most 3, only the \
biggest. Small Pass 2 snags matter as much as plot holes: list them.
{hooks}
Rules: only real snags a normal viewer would hit, most confusing first, at most 12. Cover both passes. Skip praise. \
Don't comment on the sales part unless it confuses the story. If nothing snags, say so in one line.

Answer in plain markdown, exactly this shape per item, nothing before or after:
1. [watch|listen|logic] > "<exact line or action from the script, short>"
   - **Q:** <your question, in your own words, one sentence>
   - **Fix:** <one-line suggestion>

SCRIPT:
{script}
"""

HOOKS = """- This script holds several alternative openings (hooks) that each lead into the same shared body. Treat \
EACH hook as its own separate ad (that hook, then the body), as if you'd never seen the other hooks. Prefix each item \
with the hook's name in brackets, e.g. [H-A]. Check that each hook makes sense alone and matches what the body later \
says happened.
"""


def audience_from_style(aud):
    """STYLE.md Audience fields ({'age': '35-54', 'gender': 'women', ...}) -> 'a woman aged 35-54 ...'."""
    if not isinstance(aud, dict) or not aud:
        return ""
    age = str(aud.get("age", "")).strip()
    g = str(aud.get("gender", "")).strip().lower()
    who = {"women": "a woman", "woman": "a woman", "men": "a man", "man": "a man"}.get(g, "an adult")
    return f"{who}{' aged ' + age if age else ''} scrolling a social media feed"


def build(script, hooks=False, audience=""):
    s = str(script or "").strip()
    if not s:
        raise ValueError("script_text is required")
    who = (str(audience or "").strip() or DEFAULT_AUDIENCE).rstrip(".")
    return {"system": SYSTEM.format(who=who), "prompt": PROMPT.format(hooks=HOOKS if hooks else "", script=s),
            "audience": who, "mode": "hooks" if hooks else "single",
            "how": ("Run this yourself (the AI the member is talking to): answer `prompt` in the role given by "
                    "`system`, as a fresh read (don't use what you know about the story from this chat). Show the "
                    "member the questions; fold in the fixes they agree with. Notes only, never pass/fail. Optional: "
                    "call story_check again with answer=<your answer> to get the items as a list."),
            "cost": "free: no API call inside drama-studio; it runs on the member's own model"}


ITEM = re.compile(r"^\s*\d+\.\s*(?:\[(?P<hook>[^\]]+)\]\s*)?\[(?P<kind>watch|listen|logic)\]\s*>?\s*(?P<line>.+)$", re.I)


def parse(answer):
    out, cur = [], None
    for raw in str(answer or "").splitlines():
        m = ITEM.match(raw)
        if m:
            cur = {"kind": m.group("kind").lower(), "line": m.group("line").strip().strip('"'), "q": "", "fix": ""}
            if m.group("hook"):
                cur["hook"] = m.group("hook").strip()
            out.append(cur)
            continue
        if cur is None:
            continue
        q = re.match(r"^\s*[-*]\s*\*\*Q:\*\*\s*(.+)$", raw)
        f = re.match(r"^\s*[-*]\s*\*\*Fix:\*\*\s*(.+)$", raw)
        if q:
            cur["q"] = q.group(1).strip()
        elif f:
            cur["fix"] = f.group(1).strip()
    return out
