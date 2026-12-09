"""drama-studio: MCP server that teaches the drama-ad method and gives production tools.

Two modes, same tools:
  local (default, `drama-studio`): stdio, one local user, no member keys. Provider keys come from env vars
    keys saved with `drama-studio setup` (~/.drama-studio/keys.env) or env vars. Ledger in ~/.drama-studio/studio.db
    ($DRAMA_STUDIO_HOME). Local file paths work as refs; the edit kit runs as MCP tools (cut, sync_check, captions,
    review_pack, download).
  hosted (`drama-studio serve`): streamable HTTP at /mcp, `Authorization: Bearer <member key>` on every request,
    provider keys per request in headers X-Kie-Key / X-OpenAI-Key, media URL-in/URL-out.
Provider keys are never stored, logged or echoed.
"""
import json, math, os, pathlib, re, tempfile, time
import urllib.parse as urllib_parse
from typing import Any

import anyio
from mcp_types import CallToolResult, TextContent
from mcp.server.mcpserver import Context, MCPServer
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response

from . import __version__, builders, db, updates
from .engine import cues as cues_mod, estimate as est_mod, images, kie, music_prompts, prices, script_check as sc_mod
from .engine import originality as orig_mod, product as prod_mod, stories as stories_mod, style as style_mod
from .engine import packs as packs_mod
from .engine.scriptfmt import parse_script

PKG = pathlib.Path(__file__).resolve().parent
CONTENT, KIT, ASSETS, MUSIC = PKG / "content", PKG / "kit", PKG / "assets", PKG / "music"
VERSION = __version__
RES = ("480p", "720p", "1080p")


def _read(p):
    return pathlib.Path(p).read_text(encoding="utf-8")


_MODE = {"local": False}
LOCAL_MEMBER = "local"
ENV_KEY = {"kie": "KIE_API_KEY", "openai": "OPENAI_API_KEY", "scrapecreators": "SCRAPECREATORS_API_KEY",
           "elevenlabs": "ELEVENLABS_API_KEY", "higgsfield": "HIGGSFIELD_API_KEY"}


def is_local():
    return _MODE["local"]


INSTRUCTIONS = """drama-studio teaches the drama-ad method and gives production tools so the member builds their OWN ad.
Call `start_here` first (it returns the workflow and which tool to call next). The tools are the workflow; the
member's STYLE.md is their taste (my_style: fill it with them at setup, log their results so it grows). Research
first (free): research_product, competitors + scrape_ads (competitor ads by brand name: Meta Ad Library with the member's optional
X-ScrapeCreators-Key, or free URLs + paste), find_stories, breakdown_ad (runs locally), research_digest, then the ideas
loop (generate_ideas -> save_ideas -> review_ideas: the member picks with buttons), import_results for their past
results, remix_plan, originality_check; every member ends up with their own story. Brand packs (list_packs, use_pack) load a brand's facts, offer, rules and real product
photos for members who make ads for that brand; the story stays theirs. Free tools: start_here, my_style, list_music, script_check, story_check, estimate, budget, build_character_prompt, build_room_prompt, build_video_prompt, build_vo_prompt, build_phone_hold_prompt, caption_cues, local_kit, task_status,
make_image provider=manual. Paid tools (member's own keys): make_image provider=kie|openai (X-Kie-Key /
X-OpenAI-Key), render_clip, and the optional make_music (custom bed) / make_sfx (sound effects) (X-Kie-Key). They default to dry_run=true and
refuse without a budget approved at Stop 1 (budget action=approve member_confirmed=true, only after the member said yes)
or over it. Models are the member's choice (list_models shows recommended ones; any model id works, unknown ids need
the member's price before a live run). Media is URL-in/URL-out; editing runs on the member's machine with the local kit. You review the cut yourself
like a human editor (drama://guide/review, prompt review_video) and fix it.
If start_here returns `update` (a newer drama-studio is out), mention it to the member once (installed -> latest
and its `how`), then carry on; don't repeat it in the same chat."""

LOCAL_INSTRUCTIONS = """drama-studio (local) teaches the drama-ad method and gives production tools so the member builds their
OWN ad, on their own machine. Call `start_here` first (it returns the workflow and which tool to call next). The tools
are the workflow; the member's STYLE.md is their taste (my_style: fill it with them at setup, log their results so it
grows; the tools read it for pace, look, music, claims and preferred angles). Research first (free; drama://guide/research):
research_product, competitors + scrape_ads (competitor ads by brand name: Meta Ad Library via the member's optional ScrapeCreators key
from `drama-studio setup`, or free Ad Library URLs + paste; fetch_top breaks the best down), find_stories,
breakdown_ad, research_digest (one cited evidence brief in <project>/research/), then the ideas loop: generate_ideas ->
save_ideas -> review_ideas (the member approves / tweaks / rejects with buttons; approved ideas feed the script),
import_results for their past results, remix_plan, originality_check, so every member ends up with their own story,
not a copy of one ad. Brand packs (list_packs, use_pack)
load a brand's facts, offer, rules and real product photos into the project for members who make ads for that brand
(e.g. "Set me up with the Tulas pack"); the story stays theirs. Free tools: start_here, my_style,
list_music, list_models, script_check, estimate, budget, build_character_prompt, build_room_prompt, build_video_prompt, build_vo_prompt, build_phone_hold_prompt,
caption_cues, task_status, make_image provider=manual, and the edit tools words, frames, cut, sync_check, music, sfx, captions,
review_pack, hook_check, download (local paths, need ffmpeg). A [phone in-hand] beat (or any phone screen) = build_phone_wan (her hand + phone + the real
screen rendered together on Wan from flat screen refs, no green screen; the render goes through the same budget as render_clip). You edit the video yourself like a human editor (drama://guide/editing,
prompt edit_video): watch the takes, decide every cut, write the EDL; the tools do the precise parts. You review the
cut yourself the same way (drama://guide/review, prompt review_video): frame sheets, transcript vs script, sync, a
timestamped BLOCKER/MAJOR/MINOR fix list, then fix it. Paid tools use the member's own keys from env vars KIE_API_KEY /
OPENAI_API_KEY: make_image provider=kie|openai, render_clip, and the optional make_music (a custom music bed for the
ad, 2 takes) / make_sfx (short sound effects); the bundled music presets stay free. They default to dry_run=true and
refuse without a budget approved at Stop 1 (budget action=approve member_confirmed=true, only after the member said
yes) or over it. Models are the member's choice: list_models shows recommended ones; any model id works, unknown ids
need the member's price before a live run. Local file paths work as references (uploaded to Kie's file host when a
URL is needed).
If start_here returns `update` (a newer drama-studio is out), mention it to the member once (installed -> latest
and its `how`), then carry on; don't repeat it in the same chat."""

mcp = MCPServer("drama-studio", title="Drama Studio", version=VERSION, instructions=INSTRUCTIONS,
                description="Learn and produce AI drama-style video ads with your own keys.")


# ---------------------------------------------------------------- request helpers

def _headers(ctx):
    try:
        return ctx.headers or {}
    except Exception:  # noqa: BLE001 - no HTTP request (in-process tests)
        return {}


def _bearer(h):
    a = h.get("authorization") or ""
    return a[7:].strip() if a.lower().startswith("bearer ") else ""


SECRET_HEADERS = ("x-kie-key", "x-openai-key", "x-scrapecreators-key", "x-elevenlabs-key", "x-higgsfield-key")


def _secrets(h):
    return [s for s in (_bearer(h), *((h.get(k) or "").strip() for k in SECRET_HEADERS)) if s]


def _scrub(s, h):
    s = str(s)
    for k in _secrets(h):
        s = s.replace(k, "***")
    return s


def _base_url(h):
    env = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if env:
        return env
    host = h.get("x-forwarded-host") or h.get("host")
    if not host:
        return None
    proto = (h.get("x-forwarded-proto") or ("http" if host.startswith(("localhost", "127.")) else "https")).split(",")[0]
    return f"{proto}://{host}"


async def _call(ctx, tool, fn):
    """Resolve the member, run fn(member, headers) in a worker thread, never raise, log usage (no secrets)."""
    if is_local():
        h, member = _local_headers(), LOCAL_MEMBER
    else:
        h = _headers(ctx)
        member = await anyio.to_thread.run_sync(db.member_for_key, _bearer(h))
    if not member:
        return {"error": "unauthorized: send Authorization: Bearer <your member key>"}
    try:
        out = await anyio.to_thread.run_sync(fn, member, h)
        ok = "error" not in out
    except Exception as e:  # noqa: BLE001 - tools must never raise into the client
        out, ok = {"error": _scrub(f"{type(e).__name__}: {e}", h)}, False
    spent = int(out.pop("_spent", 0) or 0)
    provider = out.pop("_provider", None)
    plan = out.get("plan") if isinstance(out.get("plan"), dict) else {}
    est = spent or plan.get("credits") or out.get("credits_equiv") or 0
    await anyio.to_thread.run_sync(lambda: db.log_usage(member, tool, ok, est, spent, bool(out.get("dry_run")),
                                                        None if ok else _scrub(out.get("error"), h), provider))
    if not ok:   # MCP clients see a failed call as a failure (isError), with the same JSON body
        return CallToolResult(content=[TextContent(type="text", text=json.dumps(out, default=str))], is_error=True)
    return out


def _local_headers():
    """Local mode: provider keys from the env (the MCP client's env block), shaped like the hosted headers."""
    from . import keys
    return {"x-kie-key": keys.get("kie"), "x-openai-key": keys.get("openai"),
            "x-scrapecreators-key": keys.get("scrapecreators"), "x-elevenlabs-key": keys.get("elevenlabs"),
            "x-higgsfield-key": keys.get("higgsfield")}


def _missing(prov):
    """Refusal reason when a provider key is absent, worded for the current mode."""
    if is_local():
        from .keys import SETUP_CMD
        return (f"no {prov} key saved yet. Ask the member to run this once in their own terminal (hidden prompt, "
                f"never paste keys in chat): {SETUP_CMD}  (or set {ENV_KEY[prov]} in the MCP client env). "
                f"No restart needed.")
    return f"missing {KEY_HEADER[prov]} header: add your own {prov} key to your MCP client config"


def _urls(name, xs):
    """Media refs. Hosted: public http(s) URLs only. Local: URLs or paths of existing files on this machine."""
    xs = [str(x).strip() for x in (xs or []) if str(x).strip()]
    if is_local():
        out = []
        for x in xs:
            if re.match(r"^https?://", x):
                out.append(x)
                continue
            p = pathlib.Path(x).expanduser()
            if not p.is_file():
                raise ValueError(f"{name}: not a URL and no such file: {x}")
            out.append(str(p.resolve()))
        return out
    bad = [x for x in xs if not re.match(r"^https?://", x)]
    if bad:
        raise ValueError(f"{name} must be public http(s) URLs (local files: `python -m drama_kit upload <file>`): {bad[:2]}")
    return xs


def _is_path(x):
    return bool(x) and not re.match(r"^https?://", str(x))


def _public(key, xs):
    """Live calls that need URLs (Kie): upload local paths to Kie's file host (free, ~24 h). URLs pass through."""
    return [kie.upload_file(key, x) if _is_path(x) else x for x in xs]


def _pad_url(key):
    """Local mode: the 2 s pad clip as a Kie file-host URL, cached ~12 h."""
    cache = db.data_dir() / "pad_url.json"
    try:
        c = json.loads(cache.read_text())
        if time.time() - c["at"] < 12 * 3600:
            return c["url"]
    except (OSError, ValueError, KeyError):
        pass
    url = kie.upload_file(key, ASSETS / "pad-2s.mp4")
    cache.write_text(json.dumps({"url": url, "at": time.time()}))
    return url


def _unknown(param):
    return (f"cost unknown: this model is not in the price table. Pass {param} (from your provider's pricing page) "
            f"so the budget check works; dry_run works without it, live runs refuse until you pass it")


def _dry(v):
    return v not in (False, "false", "False", 0)


def _tristate(v, name):
    """'auto' / None -> None, true/false (bool or text) -> bool."""
    if v is None or (isinstance(v, str) and v.strip().lower() in ("", "auto")):
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("true", "yes", "1", "on"):
        return True
    if s in ("false", "no", "0", "off"):
        return False
    raise ValueError(f"{name} must be auto, true or false (got {v!r})")


# ---------------------------------------------------------------- the member's STYLE.md

def _style_file(member, project_dir=""):
    """Local: <project_dir>/STYLE.md (the last project_dir used is remembered), else ~/.drama-studio/STYLE.md.
    Hosted: the member's own data folder on the server (never shared between members)."""
    if not is_local():
        safe = re.sub(r"[^A-Za-z0-9_.@-]", "_", member)[:40] + "-" + __import__("hashlib").sha1(
            member.encode()).hexdigest()[:8]
        return db.data_dir() / "members" / safe / "STYLE.md"
    if str(project_dir or "").strip():
        return pathlib.Path(project_dir).expanduser().resolve() / "STYLE.md"
    ptr = db.data_dir() / "style_project.txt"
    try:
        d = pathlib.Path(ptr.read_text().strip())
        if (d / "STYLE.md").is_file():
            return d / "STYLE.md"
    except OSError:
        pass
    return db.data_dir() / "STYLE.md"


def _style(member, project_dir="", style_text=""):
    """The member's STYLE.md text ('' when there is none). style_text overrides the stored file."""
    if (style_text or "").strip():
        return style_text
    try:
        f = _style_file(member, project_dir)
        return f.read_text(encoding="utf-8") if f.is_file() else ""
    except OSError:
        return ""


def _style_save(member, project_dir, text):
    f = _style_file(member, project_dir)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    if is_local() and str(project_dir or "").strip():
        (db.data_dir() / "style_project.txt").write_text(str(f.parent))
    return f


# ---------------------------------------------------------------- method / start here

AMAZON_FIRST = ("Amazon shows full reviews only to SIGNED-IN visitors (signed out: ~8 excerpts). Before researching an "
                "Amazon product, tell the member up front and do this first: amazon_reviews action=signin url=<product> "
                "opens a real, VISIBLE Chrome window on this computer at Amazon's sign-in page (its own profile; a "
                "headless or agent-driven browser can't be seen, so never just 'open a tab'). The member signs in "
                "there themselves (password + 2FA; never type or ask for them) and says done. Then amazon_reviews "
                "action=pull url=<product> project_dir=<project> reads every star level (recent + helpful) from that "
                "window into research/amazon_reviews.json, and research_product reviews_path=<that file> analyses all "
                "of them. Don't write your own scraper.")


RESEARCH_TIP = ("Best results: scrape your competitors by brand name, and plug in your own inspo (paste links to ads you "
                "love; breakdown_ad / scrape_ads source=manual). The tool learns structure from them, you keep your own "
                "story.")

STAGES = [
    {"stage": "setup", "do": "Make the project folder (FACTS.md + ads/<slug>/), fill FACTS from drama://templates/facts "
     "(start from the research_product draft), install the local kit once. " + "{STYLE}",
     "tools": ["my_style", "list_packs", "use_pack", "local_kit"], "member_stop": False},
    {"stage": "research", "do": "Research flow (free; the optional ScrapeCreators key only speeds up step 3; "
     "drama://guide/research). Setup comes first (the stage before this one: use_pack + the STYLE.md interview); "
     "then: 1) (setup done) 2) research_product: real buyer words -> FACTS draft (Amazon product: amazon_reviews "
     "action=signin FIRST so the member signs in, then action=pull, then research_product reviews_path=...). 3) "
     "competitors (brands to watch first; pack brands come "
     "first) -> scrape_ads by brand name (the default; no query = the saved/pack competitor brands; none = ask the "
     "member for 3-6 competitor brand names) source=meta (dry_run first: show the member the credit estimate, then dry_run=false) or, without a key, the free "
     "Meta Ad Library URLs in your browser -> scrape_ads source=manual pasted=...; TikTok: source=tiktok. 4) Fetch + "
     "break down the top 3-5 (scrape_ads fetch_top=3 locally, or breakdown_ad each) and fill each BREAKDOWN.md by "
     "looking at the frames. 5) find_stories (pass project_dir so they are saved). 6) research_digest (one cited "
     "evidence brief; import_results first if the member has past results). 7) generate_ideas -> write the cards -> "
     "save_ideas (validates citations, engine spread, originality). 8) review_ideas: the member approves / tweaks / "
     "rejects with buttons. It finds the drama ads your competitors are running and breaks them down for inspo "
     "(scrape_ads format=drama, the default). Approved ideas feed the script stage. Keep structure and pacing only; "
     "every story, person, "
     "setting and line is the member's own. " + RESEARCH_TIP,
     "tools": ["research_product", "competitors", "scrape_ads", "breakdown_ad", "find_stories", "research_digest",
               "import_results", "generate_ideas", "save_ideas", "review_ideas"], "member_stop": False,
     "read": ["drama://guide/research", "drama://guide/ideation", "drama://story-engines"]},
    {"stage": "concept", "do": "Start from the approved idea cards (start_here shows approved_ideas; review_ideas if "
     "none yet). remix_plan on the closest breakdown gives the beat skeleton and pacing; keep your own people, setting "
     "and evidence object. No approved idea? Shortlist 3 concepts from remix_plan's 3 directions; member picks one.",
     "tools": ["review_ideas", "remix_plan"],
     "member_stop": False, "read": ["drama://playbook", "drama://rules/concept-and-script", "drama://story-engines"]},
    {"stage": "script", "do": "Write SCRIPT.md from the approved idea (engine, hooks, cited evidence) in the engine "
     "format on the remix skeleton; originality_check against "
     "each reference transcript (must be original); script_check (with reference_path) until no FAIL (WARN/NOTE "
     "lines are advice); story_check: answer its cold-viewer prompt yourself and show the member the questions; one "
     "script-doctor pass; read it aloud.", "tools": ["originality_check", "script_check", "story_check"],
     "member_stop": False,
     "read": ["drama://templates/script", "drama://examples/script"]},
    {"stage": "stop1", "do": "estimate -> show every spoken line + the budget -> member says yes -> budget approve "
     "member_confirmed=true. Music: the bundled presets are free; if the member wants music made just for this ad, "
     "add custom_music=true (one bed, 2 takes) and sfx=<how many sound effects> so it is inside the one budget. "
     "[vo NAME] beats are priced as Wan VO takes; vo_provider=elevenlabs shows the ElevenLabs characters as a "
     "separate line on the member's own plan (never in the Kie budget).", "tools": ["estimate", "budget"], "member_stop": True},
    {"stage": "refs", "do": "Per character (build_character_prompt with setting = their own place and moment = what they "
     "feel and do): face lock as a candid phone photo in that place, then profile + headless outfit plate from it; "
     "per room (build_room_prompt): one empty master + angles; real product photos (a brand pack has them). STORY "
     "STATES: a take copies its face ref's expression, so a character who changes (worn out -> relieved) gets one "
     "face ref per state (build_character_prompt states=['start: ...', 'end: ...']; a low-moment face lock gets an "
     "'end' state automatically); bind the state that matches each beat and pass emotion= in build_video_prompt. "
     "Outdoor wardrobe (hat, coat) in the face lock leaks into indoor beats: make an indoor state without it. Render "
     "each with make_image (provider=auto: faces on Higgsfield Soul when the member saved a Higgsfield key, bodies / "
     "outfits / sheets on the AI app's image tool; or hermes, kie, openai, manual).",
     "tools": ["build_character_prompt", "build_room_prompt", "make_image", "task_status"], "member_stop": False,
     "read": ["drama://rules/video-prompting"]},
    {"stage": "pilot", "do": "Render the climax two-hander first; cut each character's voice ref from it (a calm 6-9 s "
     "line, voice_clip locally); review it yourself with "
     "drama://guide/review (same fix list as the final review) before Stop 2. Read the preflight lines in "
     "render_clip's dry run before you pay: the pilot is the take that creates the voice refs, so no voice bound "
     "there is fine.",
     "tools": ["build_video_prompt", "render_clip", "preflight", "task_status"], "member_stop": False},
    {"stage": "stop2", "do": "Member watches the pilot: render the rest / fix voices / fix faces / stop.", "tools": [],
     "member_stop": True},
    {"stage": "render", "do": "Dry-run every remaining take first (render_clip dry_run=true), then run preflight "
     "slug=<slug> (free) to check them all at once: each ref attached in the order the prompt numbers it, every "
     "speaker's voice bound in the same @Audio slot with the same clip in every take, a face ref for everyone on "
     "screen, a real product photo on product shots, dark windows in night scenes, no take over the model's max "
     "length. Fix the WARN lines you agree with (it never blocks), then submit, poll each task; re-roll BLOCKERs "
     "inside the budget. A "
     "[phone in-hand] beat (or any phone screen: a post with comments popping in, a text thread) is one Wan 3.0 "
     "reference-to-video take that renders her hand, the phone AND the screen together (720p, silent, <= 5 s, ~80 "
     "cr): refs = a frame of the neighbouring take (scene=) + SHARP FLAT screenshots of the real screen, one per "
     "state in order (the post, then +2 comments, then +4), a prompt naming every word on each screen and 'Do not "
     "invent any other app'. NO green screen and no keying by default: Wan does screens and on-screen text well "
     "from good flat screen refs (the member asked for exactly this). build_phone_wan does it: product page = "
     "pack/brand+product; any other screen = screens=[png...] or screen_html=[...] + screen_elements per screen. "
     "Fallback only when the text garbles twice: a green-screen still + i2v, or build_phone_hold_prompt + "
     "phone_composite. A [vo NAME] "
     "beat is one VO take (build_vo_prompt: Wan speaks the narration from NAME's voice clip, 720p).",
     "tools": ["build_video_prompt", "build_vo_prompt", "render_clip", "preflight", "task_status", "budget", "build_phone_hold_prompt"],
     "member_stop": False},
    {"stage": "edit", "do": "Your AI edits it; the tools do the precise parts. Follow drama://guide/editing: word times "
     "per clip, look at frame sheets, decide every in/out with a one-line reason in edit/edl.json, kit cut -> clean.mp4, "
     "kit sync (every clip 0.00), look at the frames at every cut, fix and make a v2 when something looks off. Then "
     "music before captions: a free preset (list_music) or, if it is in the budget, a bed made for this ad "
     "(make_music: describe the SOUND, instruments + key + bpm + dynamics, never 'dramatic/epic/cinematic'; one cue "
     "per story section, silence on the reveal; it returns 2 takes and picks the one whose swell lands on the "
     "payoff) plus short sound effects on key actions (make_sfx), all mixed under the voices.",
     "tools": ["local_kit", "list_music", "make_music", "make_sfx", "task_status"], "member_stop": False,
     "read": ["drama://guide/editing", "drama://rules/production", "drama://kit/recipes"]},
    {"stage": "review", "do": "Your AI reviews the cut like a human editor (drama://guide/review, prompt review_video): "
     "kit pack -> OPEN every sheet; frames at every cut; transcript vs script line by line; kit sync (every clip 0.00); "
     "size/fps/duration/loudness; the AI-video failure checklist. Write a timestamped BLOCKER/MAJOR/MINOR fix list with "
     "the smallest fix each, fix every BLOCKER/MAJOR (re-cut, trim, insert, or re-render one take: dry_run first, inside "
     "the budget), make v2 and review again. kit `check` with --edit clean.mp4 --script SCRIPT.md (and --cues) adds "
     "timestamped flags: words cut off at a clip's in/out, dead air after a hard cut, script lines missing from the "
     "captions or not heard, runtime vs the script. No API key needed.", "tools": ["local_kit"], "agent_led": True,
     "needs_key": False, "member_stop": False, "read": ["drama://guide/review", "drama://guide/editing"]},
    {"stage": "captions", "do": "Word times (kit words) -> caption_cues -> kit burn at 1080 by 1920. Burn on the "
     "final mix but pass the cut before music as the timing audio (kit burn --align-audio edit/clean.mp4): each "
     "caption is lined up with the words actually spoken, so it appears on the exact frame the line starts "
     "(install the aligner once: pip install 'drama-studio[align]'; without it captions can show up to 0.4 s early "
     "or late). Making several hook versions of one ad? Run kit hook on them: each must open on a visibly "
     "different first frame.",
     "tools": ["caption_cues", "local_kit"], "member_stop": False},
    {"stage": "final", "do": "final_check (local; kit `check`) on the final: fix every FAIL; spot-check captions at 5+ "
     "timestamps, review pack on the final, budget status; send the final with spend vs budget (Stop 3).",
     "tools": ["budget"], "member_stop": True},
]


SETUP_PACK = ("If you make ads for a brand that has a pack, run use_pack first (list_packs: {PACKS}): it loads the "
              "product facts, offer, rules and real product photos, and the style interview then only covers what's "
              "left. ")
SETUP_STYLE = ("Then fill the member's STYLE.md with them (their taste, not yours): my_style action=questions gives a "
               "short interview; ask one question at a time, multiple choice when your client has buttons, skip what "
               "they don't care about, then my_style action=set (or update). Skip if start_here already shows a style.")
SETUP_PACK = SETUP_PACK.replace("{PACKS}", ", ".join(packs_mod.ids()) or "none yet")
for _st in STAGES:
    _st["do"] = _st["do"].replace("{STYLE}", SETUP_PACK + SETUP_STYLE)

LOCAL_EDIT_TOOLS = ["amazon_reviews", "words", "frames", "cut", "sync_check", "music", "sfx", "captions", "review_pack", "download",
                    "phone_insert", "phone_composite", "deflash", "voice_clip", "roomtone", "final_check", "hook_check"]


def _stages():
    """Hosted: the kit runs on the member's machine (local_kit). Local: the edit kit runs as MCP tools."""
    if not is_local():
        return STAGES
    out = []
    for st in STAGES:
        st = dict(st)
        if st["stage"] in ("pilot", "final"):
            st["tools"] = st["tools"] + ["voice_clip" if st["stage"] == "pilot" else "final_check"]
        if st["stage"] == "render":   # the Wan phone insert builds local files (screens, composite): local tool
            st["tools"] = st["tools"][:2] + ["build_phone_wan"] + st["tools"][2:]
        if "local_kit" in st["tools"]:
            st["tools"] = [t for t in st["tools"] if t != "local_kit"] + {
                "setup": ["list_models", "list_packs", "use_pack"], "edit": ["words", "review_pack", "cut", "sync_check", "frames",
                                                                 "phone_insert", "phone_composite", "deflash", "roomtone",
                                                                 "music", "sfx", "voiceover"],
                "review": ["review_pack", "frames", "words", "sync_check", "cut", "final_check"],
                "captions": ["words", "captions", "hook_check"]}.get(st["stage"], [])
            st["tools"] = list(dict.fromkeys(st["tools"]))
        if st["stage"] == "setup":
            st["do"] = ("Make the project folder (FACTS.md + ads/<slug>/), fill FACTS from drama://templates/facts "
                        "(start from the research_product draft), check ffmpeg is installed (ffmpeg -version). "
                        + SETUP_PACK + SETUP_STYLE + " Pass project_dir so STYLE.md lives in the project folder.")
        elif st["stage"] == "review":
            st["do"] = ("Your AI reviews the cut like a human editor (drama://guide/review, prompt review_video): "
                        "review_pack and OPEN every sheet; frames cuts=true and look at every cut; words on the cut vs "
                        "the script line by line; sync_check (every clip 0.00); ffprobe size/fps/duration + loudness; "
                        "the AI-video failure checklist. Write a timestamped BLOCKER/MAJOR/MINOR fix list with the "
                        "smallest fix each, fix every BLOCKER/MAJOR (re-cut, trim, insert, or re-render one take with "
                        "render_clip dry_run first, inside the budget), make v2 and review again. final_check "
                        "edit=<clean.mp4> script_path=<SCRIPT.md> (cues_path too once captions exist) adds timestamped "
                        "flags: words cut off at a clip's in/out, dead air after a hard cut, script lines missing from "
                        "the captions or not heard, runtime vs the script. No API key needed.")
        elif st["stage"] == "edit":
            st["do"] = ("Your AI edits it; the tools do the precise parts. Follow drama://guide/editing (prompt "
                        "edit_video): words per clip, review_pack/frames and LOOK at the frames, decide every in/out "
                        "and write edit/edl.json with a one-line reason per cut, cut -> clean.mp4, sync_check (every "
                        "clip 0.00), frames cuts=true and inspect each cut; iterate to a v2 when something looks off. "
                        "Then music before captions: a free preset (list_music, music preset=<id> payoff_at=<s>) or, "
                        "if the budget has it, a bed made for this ad (make_music: you describe the sound, "
                        "instruments + key + bpm + dynamics, never 'dramatic/epic/cinematic', or section=<part>; "
                        "it makes 2 takes, measures them and picks the one whose swell "
                        "lands on the payoff) and sound effects on key actions (make_sfx, then music sfx=[{path, "
                        "at}] or the sfx tool). The voices always stay on top.")
        elif st["stage"] == "captions":
            st["do"] = ("Word times (words tool) -> caption_cues with the script -> save cues.json -> captions (burn "
                        "at 1080 by 1920, align_audio=<edit/clean.mp4>, the cut before music) -> frames at 5+ caption "
                        "times and look (not covering the product). captions lines each caption up with the words "
                        "actually spoken, so it appears on the exact frame the line starts; that needs the aligner "
                        "installed once (pip install 'drama-studio[align]'), otherwise captions can show up to 0.4 s "
                        "early or late and the result says so. Making several hook versions of one ad? hook_check "
                        "them: each must open on a visibly different first frame, or the platform may treat them "
                        "as one ad.")
        out.append(st)
    return out


@mcp.tool(description="Models you can use and their prices: the recommended ones (what works well today) for video "
          "renders and reference images per provider. Models are your choice: pass any model id your "
          "provider supports; unknown ids need your price before a live run (credits_per_second / credits / "
          "usd_per_image). Free.")
async def list_models(ctx: Context) -> dict[str, Any]:
    return await _call(ctx, "list_models", lambda m, h: prices.catalog())


@mcp.tool(description="START HERE. Returns the drama-ad workflow (setup -> research -> concept -> script -> Stop 1 budget -> refs "
          "-> pilot -> Stop 2 -> render -> edit -> review -> captions -> final), the rules that matter, and which tool to "
          "call next. Pass `stage` (e.g. 'script', 'stop1', 'pilot') to get that stage plus the next one. `pack` (e.g. "
          "'tulas'): the member makes ads for a brand with a brand pack: returns the pack and how to load it "
          "(use_pack). Free.")
async def start_here(ctx: Context, stage: str = "", project_dir: str = "", pack: str = "") -> dict[str, Any]:
    def fn(member, h):
        stages = _stages()
        names = [s["stage"] for s in stages]
        out = {"member": member, "mode": "local" if is_local() else "hosted", "workflow": " -> ".join(names),
               "keys": {"kie": bool((h.get("x-kie-key") or "").strip()),
                        "openai": bool((h.get("x-openai-key") or "").strip())},
               "hard_rules": [
                   "You build your OWN ad from your own FACTS; claim nothing that is not in FACTS.",
                   "One budget per ad approved at Stop 1; paid tools default to dry_run=true and refuse without/over it.",
                   ("Never paste API keys in chat: the member saves them once with `drama-studio setup` in their own "
                    "terminal (hidden prompt)." if is_local() else
                    "Never paste API keys in chat: they go in your MCP client headers (X-Kie-Key, optional "
                    "X-OpenAI-Key)."),
                   ("Voiceover: dialogue holds the fights; a [vo NAME] VO take (one Wan take that speaks the "
                    "narration in NAME's own voice from their voice clip) is for backstory and time skips. "
                    "Narration length is not a rule (story ads held viewers through 33-59 s of VO); one VO take "
                    "holds faces best up to ~15 s, so long narration spans two takes."),
                   "Models are your choice: list_models shows the recommended ones (what works well today), or pass "
                   "any model id your provider supports (unknown ids need your price before a live run).",
                   ("Reference stills: make_image with provider hermes (your AI app's own image tool, e.g. Hermes on "
                    "the member's ChatGPT subscription: no key, no budget), kie, openai or manual (ChatGPT, Midjourney "
                    "or any image app, then pass the local file path)." if is_local() else
                    "Reference stills: make_image with provider kie, openai or manual (ChatGPT, Midjourney or "
                    "any image app, then a public URL)."),
                   ("Local file paths work as references (auto-uploaded to Kie's file host when a URL is needed); "
                    "you edit the video yourself (drama://guide/editing): words, frames, review_pack, cut, sync_check "
                    "and captions do the precise parts (need ffmpeg)." if is_local() else
                    "Media is URL-in/URL-out; editing runs locally with the kit (local_kit).")],
               "resources": ["drama://method", "drama://guide/research", "drama://story-engines", "drama://guide/editing", "drama://guide/review", "drama://playbook", "drama://rules/concept-and-script",
                             "drama://rules/video-prompting", "drama://rules/production", "drama://templates/script",
                             "drama://templates/facts", "drama://templates/edl", "drama://examples/script",
                             "drama://examples/facts", "drama://kit/recipes", "drama://kit/files"]}
        out["optional_keys"] = {"scrapecreators": bool((h.get("x-scrapecreators-key") or "").strip()),
                                "note": "optional: competitor ads via scrape_ads source=meta (~1 credit per 30 ads); "
                                        "free path = Meta Ad Library URLs + paste (source=manual)",
                                "elevenlabs": bool((h.get("x-elevenlabs-key") or "").strip()),
                                "elevenlabs_note": ("optional (local): voice_clone + voiceover provider=elevenlabs "
                                                    "for cleaner narration over any footage or fixing a close's "
                                                    "voice; needs the member's own paid ElevenLabs plan (Starter+). "
                                                    "The default VO take needs no extra account.")}
        if stage:
            st = stage.strip().lower()
            if st not in names:
                raise ValueError(f"unknown stage '{stage}' (stages: {', '.join(names)})")
            i = names.index(st)
            out["current"] = stages[i]
            out["next"] = stages[i + 1] if i + 1 < len(stages) else {"stage": "done", "do": "Log what changed and check "
                                                                     "results at 7 and 14 days (import_results)."}
            if st in ("concept", "script"):
                from . import research_v2
                appr = research_v2.approved_for_script(member, project_dir)
                out["approved_ideas"] = appr
                if not appr:
                    out["ideas_note"] = ("no approved idea cards yet: finish the research stage (generate_ideas -> "
                                         "save_ideas -> review_ideas) or write from remix_plan's directions")
        else:
            out["stages"] = stages
            out["method"] = _read(CONTENT / "method.md")
            out["next"] = stages[0]
            out["models"] = {"recommended": prices.catalog()["video_defaults"],
                             "note": "recommended = what works well today; or pass any model id your provider "
                                     "supports (list_models for prices and overrides)"}
        out["packs"] = {"available": [{"id": p["id"], "name": p["name"], "summary": p["summary"]}
                                      for p in packs_mod.list_packs()],
                        "how": "If you make ads for a brand that has a pack, run use_pack pack=<id> project_dir=<project>"}
        if str(pack or "").strip():
            pm = packs_mod.meta(pack)
            out["pack"] = {"id": pm["id"], "name": pm["name"], "product": pm.get("product", ""), "summary": pm["summary"],
                           "next": (f"use_pack pack={pm['id']}" + (f" project_dir={project_dir or '<project folder>'}"
                                                                  if is_local() else "")
                                    + ", then the style interview only for what's left, then the research stage")}
        st_text = _style(member, project_dir)
        if st_text:
            out["style"] = {"exists": True, "summary": style_mod.summary(st_text),
                            "note": "the member's taste: follow it (pace, look, music, claims, angles); every plan still "
                                    "includes one direction outside it so the ads stay broad"}
        else:
            out["style"] = {"exists": False, "next": "setup stage: fill STYLE.md with the member (my_style "
                                                     "action=questions, then action=set)"}
        out["resources"].append("drama://guide/ideation")
        out["version"] = VERSION
        wn = updates.whats_new()
        if wn:
            out["whats_new"] = wn
        upd = updates.check(db.data_dir(), VERSION, local=is_local())
        if upd:
            out["update"] = upd
        if is_local():
            from .kit.drama_kit import captions as _kc
            if not _kc.has_whisper():
                from .engine.breakdown import WHISPER_HINT
                out["transcription"] = {"faster_whisper": False, "note": WHISPER_HINT + ". Without it breakdown_ad "
                                        "and words give speech spans (where sound is), not the words: you read the "
                                        "frames' captions or transcribe yourself."}
            from .kit.drama_kit import align as _al
            if not _al.available():
                out["caption_timing"] = {"aligner": False, "note": "captions still work, but their timing comes "
                                         "from the transcriber and can be 0.1-0.4 s early or late. For captions "
                                         "on the exact frame each line starts: " + _al.HINT}
        missing = [] if out["keys"]["kie"] else ["kie"]   # OpenAI is optional (make_image provider=openai only)
        if missing and is_local():
            out["note"] = (f"no {' / '.join(ENV_KEY[k] for k in missing)} set: free tools, the edit tools and "
                           f"make_image provider=hermes/manual work. Before the first Kie step, have the member run once in "
                           f"their own terminal: {__import__('drama_studio.keys', fromlist=['x']).SETUP_CMD} "
                           f"(hidden prompt; never paste keys in chat)")
        elif missing:
            hdr = {"kie": "X-Kie-Key", "openai": "X-OpenAI-Key"}
            out["note"] = (f"no {' / '.join(missing)} key header: free tools (and make_image provider=manual) work; a "
                           f"paid tool needs its provider's header ({', '.join(hdr[k] for k in missing)}) in your MCP "
                           f"client config")
        return out
    return await _call(ctx, "start_here", fn)


MY_STYLE_ACTIONS = ("get", "show", "questions", "template", "set", "update", "log_result")
UPDATE_KEYS = {k: h for k, h in style_mod.HEADING.items()}


@mcp.tool(description="Your STYLE.md: your own taste, so the workflow fits you (any product, any angle). The tools "
          "are the workflow; STYLE.md is your taste: brand + product, audience, offer and allowed claims, angles you "
          "run, engines you prefer/avoid, tone, pacing, visual look, music, captions, hooks that worked / failed FOR "
          "YOU, reference ads, weekly volume. The other tools read it (start_here, script_check, build_video_prompt, "
          "music, remix_plan, find_stories). action: get (= show; summary + text; template + interview when empty) | "
          "questions (short setup interview, multiple choice where possible) | template | set (text = the whole "
          "file; or fields on the template) | update (fields={section: text | {Key: value}}) | log_result (ad, hook, "
          "result, worked true/false/omit to infer: appends to 'Hooks that worked FOR ME' or 'What failed FOR ME'). "
          "Local: <project_dir>/STYLE.md (remembered), hosted: your member data. Free.")
async def my_style(ctx: Context, action: str = "get", project_dir: str = "", text: str = "",
                   fields: dict[str, Any] | None = None, ad: str = "", hook: str = "", result: str = "",
                   worked: bool | None = None) -> dict[str, Any]:
    def fn(member, h):
        a = (action or "get").strip().lower()
        a = {"show": "get", "view": "get", "read": "get", "ask": "questions", "interview": "questions",
             "log": "log_result"}.get(a, a)
        if project_dir and not is_local():
            raise ValueError("project_dir only works locally (stdio); hosted STYLE.md lives in your member data")
        f = _style_file(member, project_dir)
        where = str(f) if is_local() else "your member data on this server"
        cur = f.read_text(encoding="utf-8") if f.is_file() else ""
        if a == "questions":
            pid = packs_mod.active(cur) if cur else ""
            todo = style_mod.questions_to_ask(cur, packs_mod.seed_sections(pid) if pid else None)
            return {"questions": todo, "sections": style_mod.KEYS, "update_keys": UPDATE_KEYS,
                    "still_empty": [style_mod.HEADING[k] for k in style_mod.empty_sections(cur)] if cur.strip()
                    else [style_mod.HEADING[k] for k in style_mod.KEYS if k not in style_mod.NOT_ASKED],
                    "how": ("Ask only these questions (what STYLE.md still leaves empty), one at a time (buttons if your client has them), skip what the member doesn't "
                            "care about, write their words, then my_style action=set text=<filled template> or "
                            "action=update fields={section: ...}. Keep it theirs: no taste of your own."),
                    "template": style_mod.template()}
        if a == "template":
            return {"template": style_mod.template(), "sections": style_mod.KEYS}
        if a == "get":
            if not cur:
                return {"exists": False, "where": where, "template": style_mod.template(),
                        "questions": style_mod.QUESTIONS,
                        "next": "run the setup interview (questions), then my_style action=set"}
            out = {"exists": True, "where": where, "text": cur, "summary": style_mod.summary(cur)}
            pid = packs_mod.active(cur)
            todo = style_mod.questions_to_ask(cur, packs_mod.seed_sections(pid) if pid else None)
            if todo:
                out["still_to_ask"] = todo
                out["next"] = "ask the member only still_to_ask (one at a time), then my_style action=update"
            return out
        if a == "set":
            new = text if text.strip() else style_mod.update(style_mod.template(), fields or {})
            if text.strip() and fields:
                new = style_mod.update(new, fields)
        elif a == "update":
            if not fields:
                raise ValueError("update needs fields={section: text | {Key: value}} (section keys: "
                                 + ", ".join(f"{k} ({style_mod.HEADING[k]})" for k in style_mod.KEYS) + ")")
            new = style_mod.update(cur or style_mod.template(), fields)
        elif a == "log_result":
            new, sec, line = style_mod.log_result(cur or style_mod.template(), ad, hook, result, worked)
            _style_save(member, project_dir, new)
            return {"ok": True, "where": where, "logged_to": style_mod.HEADING[sec], "line": line,
                    "summary": style_mod.summary(new),
                    "next": "next ads: reuse what worked, drop what failed (remix_plan and find_stories read it)"}
        else:
            raise ValueError(f"unknown action '{action}': use one of {', '.join(MY_STYLE_ACTIONS)} (show = get). "
                             f"update takes fields={{section: text | {{Key: value}}}} with these section keys: "
                             + ", ".join(f"{k} ({style_mod.HEADING[k]})" for k in style_mod.KEYS))
        _style_save(member, project_dir, new)
        return {"ok": True, "where": where, "summary": style_mod.summary(new), "text": new}
    return await _call(ctx, "my_style", fn)


# ---------------------------------------------------------------- brand packs

def _pack_url(base, pid, name):
    return f"{base or ''}/packs/{pid}/photos/{name}"


@mcp.tool(description="Brand packs that ship with drama-studio: id, name, summary. A pack loads one brand's product \
facts, offer, brand rules (never-say list), pronunciation and real product photos, for members who make ads for that \
brand; the story is still theirs. Load one with use_pack. Free.")
async def list_packs(ctx: Context) -> dict[str, Any]:
    def fn(member, h):
        ps = packs_mod.list_packs()
        return {"packs": [{"id": p["id"], "name": p["name"], "summary": p["summary"]} for p in ps], "count": len(ps),
                "how": ("use_pack pack=<id> project_dir=<project folder>" if is_local() else "use_pack pack=<id>")}
    return await _call(ctx, "list_packs", fn)


@mcp.tool(description="Load a brand pack (list_packs) for a member who makes ads for that brand. Local: copies the \
pack's FACTS.md into project_dir (FACTS.pack.md when a FACTS.md exists: never overwrites), seeds STYLE.md from the \
pack (only fills empty sections, keeps every answer the member gave, records `- Brand pack: <id>` so script_check \
also checks the brand's never-say list and build_video_prompt uses its pronunciation), and copies the real product \
photos into <project_dir>/refs/product/. Hosted: seeds your STYLE.md the same way and returns the FACTS, STYLE seed \
and RULES texts plus photo download URLs. Then: the style interview only for what's left, then the research stage. \
Free.")
async def use_pack(ctx: Context, pack: str, project_dir: str = "") -> dict[str, Any]:
    def fn(member, h):
        m = packs_mod.meta(pack)
        pid = m["id"]
        t = packs_mod.texts(pid)
        info = {"id": pid, "name": m["name"], "product": m.get("product", ""), "summary": m["summary"],
                "version": m.get("version", "")}
        if is_local():
            if not str(project_dir or "").strip():
                raise ValueError("pass project_dir (the member's project folder for these ads; it is created if new)")
            d = pathlib.Path(project_dir).expanduser().resolve()
            d.mkdir(parents=True, exist_ok=True)
        elif str(project_dir or "").strip():
            raise ValueError("project_dir only works locally (stdio); hosted returns the texts and photo URLs")
        sf = _style_file(member, project_dir)
        cur = sf.read_text(encoding="utf-8") if sf.is_file() else ""
        new, filled, kept = packs_mod.merge_style(cur, t["style_seed"], pid)
        _style_save(member, project_dir, new)
        empty_now = packs_mod.empty_sections(new)
        partly = [k for k in filled if k in empty_now]
        style_out = {"where": str(sf) if is_local() else "your member data on this server",
                     "filled_from_pack": [style_mod.HEADING.get(k, k) for k in filled if k not in partly],
                     "partly_filled": [f"{style_mod.HEADING.get(k, k)}: {style_mod.still_to_ask_note(k, new)}"
                                       for k in partly],
                     "kept_your_answers": [style_mod.HEADING.get(k, k) for k in kept],
                     "still_empty": [style_mod.HEADING[k] for k in empty_now if k not in partly], "brand_pack": pid,
                     "confirm": [style_mod.HEADING[k] for k in ("audience", "angles") if k in filled]}
        nxt = [f"Tell the member what the {m['name']} pack loaded (facts, offer, rules, photos) and that the story is "
               "still theirs.",
               "Style interview only for what's left: my_style action=questions, ask only about still_empty and "
               "partly_filled (tone, pace, look, music, captions, engines...); for the pack's audience and angles "
               "ask the member to confirm or change them; then my_style action=update.",
               "Then the research stage: start_here stage=research (find_stories with the pack's angles as keywords; "
               "research_product for real buyer words)."]
        out = {"ok": True, "pack": info, "style": style_out, "rules_md": t["rules"]}
        if is_local():
            out["facts"] = packs_mod.install_facts(pid, d)
            out["photos"] = packs_mod.install_photos(pid, d)
            out["product_refs"] = [p["path"] for p in out["photos"] if not p.get("labeled")]
            lab = [p["file"] for p in out["photos"] if p.get("labeled")]
            if lab:
                out["labeled_photos"] = {"files": lab, "note": "these have text printed on them (a name label): look, "
                                         "but never attach them as refs (the model copies the text)"}
            out["project_dir"] = str(d)
            nxt.insert(1, "Attach refs/product/ photos (product_refs) as refs for every shot that shows the product "
                          "(build_video_prompt product_refs).")
        else:
            base = _base_url(h)
            out["facts_md"] = t["facts"]
            out["style_seed_md"] = t["style_seed"]
            out["photos"] = [{"file": p["file"], "shows": p["shows"], "url": _pack_url(base, pid, p["file"]),
                              **({"labeled": True} if p["labeled"] else {})} for p in packs_mod.photos(pid)]
            out["save"] = ["Save facts_md as FACTS.md in the member's project folder (FACTS.pack.md if a FACTS.md "
                           "exists; never overwrite).",
                           "Download every photo url into <project>/refs/product/ (the URLs also work directly as "
                           "image_urls / product_refs)."]
        out["next"] = nxt
        out["start_here"] = "start_here stage=setup" + (f" project_dir={out['project_dir']}" if is_local() else "")
        return out
    return await _call(ctx, "use_pack", fn)


# ---------------------------------------------------------------- script + Stop 1

@mcp.tool(description="Free lint of a drama ad script (engine format: `BEAT n: place [tags]`, `NAME: line`, plain action "
          "sentences, `VO:`, `On screen:`). Checks talk runs, non-events, long lines, narration, beat length, ad-sounding "
          "hook, close (brand + offer + where to buy), hard words. Pass your FACTS text so brand/offer checks work. "
          "Optional reference_text / reference_path (a reference ad's transcript): also runs originality_check and "
          "FAILs when the script is too close. When the member has a STYLE.md (my_style) it also WARNs on claims "
          "outside their allowed claims (FACTS Proof counts too), never-say words and an audience mismatch "
          "(style_text overrides, project_dir picks the project). With a brand pack active (STYLE.md `- Brand pack: "
          "<id>`, set by use_pack) it also WARNs on the pack's never-say list (RULES.md). Only mechanical problems FAIL "
          "(no beats, a copied story); creative checks (hook framing, structure, close, narration length) are WARN/NOTE "
          "advice the member decides on. For a cold-viewer read of the story, see story_check.")
async def script_check(ctx: Context, script_text: str, facts_text: str = "", reference_text: str = "",
                       reference_path: str = "", style_text: str = "", project_dir: str = "") -> dict[str, Any]:
    def fn(member, h):
        r = sc_mod.check(script_text, facts_text)
        st = _style(member, project_dir, style_text)
        if st:
            r["warns"] = list(r["warns"]) + style_mod.check_script(script_text, st, facts_text)
            r["style_checked"] = True
            pid = packs_mod.active(st)
            if pid:
                r["warns"] = r["warns"] + packs_mod.check_rules(script_text, pid)
                r["pack_checked"] = pid
        refs = _refs(reference_text, reference_path)
        if refs:
            oc = orig_mod.check_many(script_text, refs, _facts_ignore(facts_text))
            r["originality"] = oc
            if oc["verdict"] == "too_close":
                r["fails"] = list(r["fails"]) + [f"too close to {oc['worst']}: " + "; ".join(
                    next(x for x in oc["results"] if x["label"] == oc["worst"])["reasons"]) +
                    " (rewrite originality.results[].lines_to_rewrite)"]
                r["ok"] = False
        r["text"] = sc_mod.render_text("SCRIPT", r)
        r["next"] = ("fix every FAIL, then story_check (cold-viewer questions) and one script-doctor pass (drama://rules/concept-and-script), then estimate"
                     if r["fails"] else "optional: story_check (cold-viewer questions) and a script-doctor pass on "
                     "the WARN lines you agree with (they are advice, not rules), then estimate for Stop 1")
        return r
    return await _call(ctx, "script_check", fn)


@mcp.tool(description="Cold-viewer story check (free, advisory, no API call inside): builds a prompt for YOUR own "
          "model to read the script the way a stranger in the feed meets it, once and in order, and list every spot "
          "where they'd think 'wait, what?' (who a line is aimed at, a name or term never explained, an object whose "
          "meaning doesn't land, a line that repeats what we just saw, a logic hole a commenter would point out), each "
          "tied to the line with a one-line fix. Run the returned `prompt` yourself in the `system` role as a fresh "
          "read, show the member the questions, fold in the ones they agree with. Notes only, never pass/fail. "
          "hooks=true: several alternative hooks share one body, each hook read as its own ad. audience defaults to "
          "the STYLE.md audience. answer=<your answer> parses it into items. Run it after script_check, before Stop 1.")
async def story_check(ctx: Context, script_text: str, hooks: bool = False, audience: str = "", answer: str = "",
                      project_dir: str = "") -> dict[str, Any]:
    def fn(member, h):
        from .engine import story_check as stc
        if (answer or "").strip():
            items = stc.parse(answer)
            return {"items": items, "count": len(items), "advisory": True,
                    "next": "show the member each question with its line; apply only the fixes they agree with"}
        aud = audience
        if not (aud or "").strip():
            st = _style(member, project_dir)
            aud = stc.audience_from_style(style_mod.defaults(st).get("audience")) if st else ""
        return stc.build(script_text, hooks, aud)
    return await _call(ctx, "story_check", fn)


@mcp.tool(description="STOP 1 estimate from a script, no network: takes per beat, model + seconds + credits per take, "
          "re-roll room, total credits + USD, and `stop1_md` (every spoken line + the table) to show the "
          "member. Ask the member to approve ONE budget, then call budget action=approve member_confirmed=true. "
          "Models are your choice (defaults are suggestions; any id works). For ids not in the price table pass "
          "credits_per_second={model_id: credits per second} or those takes show cost unknown. Optional audio "
          "lines: custom_music=true adds one custom music bed (make_music, ~12 cr for 2 takes; presets stay free), "
          "sfx=<n> adds n sound effects (make_sfx, 3 cr each in the ledger). Phone beats: [phone] = the free "
          "full-screen order recording (phone_insert); [phone in-hand] = one Wan 3.0 take, 720p, <= 5 s (~80 cr: "
          "build_phone_wan); [phone in-hand green] = the old green-screen take + phone_composite (fallback). `[vo NAME]` beats are VO takes: one Wan "
          "3.0 take at vo_resolution (720p) sized from the narration (~2.3 words/s + breathing room). "
          "vo_provider=elevenlabs (optional, the member's own ElevenLabs account) adds a separate line with the "
          "ElevenLabs characters, billed on their plan, never in the Kie budget. upscale stays false for new ads (AI "
          "upscalers garble product/screen text); set it only for a variation of a proven winner, and the estimate "
          "says so in warnings.")
async def estimate(ctx: Context, script_text: str, slug: str = "", resolution: str = "480p",
                   dialogue_model: str = "seedance-2.5", insert_model: str = "wan-3.0", close_model: str = "wan-3.0",
                   reroll_pct: float = 25, pad_ref_video: bool = True, upscale: bool = False,
                   max_take: int = 15, line_s: float = 2.8,
                   credits_per_second: dict[str, float] | None = None, custom_music: bool = False,
                   sfx: int = 0, vo_provider: str = "wan", vo_resolution: str = "720p") -> dict[str, Any]:
    def fn(member, h):
        if resolution not in RES or vo_resolution not in RES:
            raise ValueError(f"resolution must be one of {RES}")
        e = est_mod.estimate(script_text, resolution=resolution, dialogue_model=dialogue_model, insert_model=insert_model,
                             close_model=close_model, reroll_pct=reroll_pct, pad_ref_video=pad_ref_video, upscale=upscale, max_take=max_take, line_s=line_s,
                             credits_per_second=credits_per_second, custom_music=bool(custom_music), sfx=int(sfx or 0),
                             vo_provider=str(vo_provider or "wan").strip().lower(), vo_resolution=vo_resolution)
        meta, beats = parse_script(script_text)
        s = db.slugify(slug or meta.get("slug") or meta.get("title") or "")
        e["slug"] = s
        e["text"] = est_mod.render_text(e)
        lines = ["# Stop 1: " + (e["title"] or s), "", "## Every spoken line", ""]
        for b in beats:
            said = [it for it in b["items"] if it["kind"] in ("say", "vo")]
            if said:
                lines.append(f"**{b['name']}{(': ' + b['title']) if b['title'] else ''}**")
                lines += [f"- {it['raw']}" for it in said] + [""]
        bs = db.budget_status(member, s)
        e["budget_status"] = bs
        appr = bs.get("approved_credits") if bs.get("approved") else None
        if appr is not None:
            new, spent = e["budget_credits"], bs.get("spent_credits", 0)
            same = new == appr
            e["vs_approved"] = {"approved_credits": appr, "new_estimate_credits": new, "difference": new - appr,
                                "spent_credits": spent, "matches": same,
                                "note": (f"matches the approved budget ({appr} cr)" if same else
                                         f"this estimate ({new} cr) differs from the approved budget ({appr} cr, "
                                         f"{spent} spent) by {new - appr:+d} cr: show both to the member; the approved "
                                         f"{appr} stays the cap until they approve a new number")}
            e["text"] += ("\n" + ("Approved budget: " if same else "PREVIOUSLY APPROVED: ") + f"{appr} cr ({spent} spent)"
                          + ("" if same else f" | NEW ESTIMATE: {new} cr ({new - appr:+d})"))
            if not same:
                e["warnings"] = list(e["warnings"]) + [e["vs_approved"]["note"]]
        lines += ["## Budget", "", "```", e["text"], "```", ""] + [f"WARNING: {w}" for w in e["warnings"]] + [""] * bool(e["warnings"])
        if appr is not None and appr != e["budget_credits"]:
            lines.append(f"Ask once: \"The script changed. Approved so far: {appr} credits; the new estimate is "
                         f"{e['budget_credits']} credits (~${e['budget_usd']:.2f}). Approve the new number?\"")
        else:
            lines.append(f"Ask once: \"Approve these lines and a budget of {e['budget_credits']} credits "
                         f"(~${e['budget_usd']:.2f})?\" Paid steps inside it run without asking.")
        e["stop1_md"] = "\n".join(lines)
        e["next"] = (f"show stop1_md; after the member's yes: budget action=approve slug={s} "
                     f"credits={e['budget_credits']} member_confirmed=true")
        if appr is not None and appr == e["budget_credits"]:
            e["next"] = "already approved at this number: carry on (refs / pilot)"
        return e
    return await _call(ctx, "estimate", fn)


@mcp.tool(description="Per-ad budget ledger (yours only). status: approved/spent/left (omit slug for all ads). approve: set "
          "the ad's ONE budget, only after the member said yes to the Stop 1 lines + budget (member_confirmed=true). "
          "mark_failed: zero a reserved entry that will never bill. kie_credits: your Kie balance (needs X-Kie-Key).")
async def budget(ctx: Context, action: str = "status", slug: str = "", credits: int = 0, member_confirmed: bool = False,
                 entry_id: str = "", note: str = "") -> dict[str, Any]:
    def fn(member, h):
        if action == "status":
            return db.budget_status(member, slug or None)
        if action == "approve":
            if not slug:
                raise ValueError("slug is required")
            if member_confirmed is not True:
                return {"error": "refused", "reason": "approve only after the member said yes to the Stop 1 lines and "
                        "budget; pass member_confirmed=true"}
            st = db.approve(member, slug, credits, note)
            st["approved_usd"] = round(st["approved_credits"] * prices.CREDIT_USD, 2)
            return st
        if action == "mark_failed":
            e = db.update(member, entry_id, status="failed", credits=0, error=note or "marked failed")
            return {"ok": True, "entry": e, "budget": db.budget_status(member, e["slug"])}
        if action == "kie_credits":
            return {"kie_account": kie.credits(h.get("x-kie-key"))}
        raise ValueError("action must be status | approve | mark_failed | kie_credits")
    return await _call(ctx, "budget", fn)


# ---------------------------------------------------------------- prompt builders

@mcp.tool(description="Build reference-image prompts for one character. The face lock is a candid vertical 9:16 "
          "photo that looks shot on an iPhone by a friend, in the character's own lived-in place with real light and "
          "unretouched skin (never a gray-studio portrait: those look fake). Pass setting (alias scene) = the "
          "character's own place with 3-5 concrete details, and moment = what they feel and are doing right now; "
          "without a setting one is guessed from the description. Then side profile and headless outfit plate (or "
          "full body / 3-panel sheet with headless body panels), all image-to-image from the face lock of the SAME "
          "person in the same place and light. STORY STATES: a take copies its face ref's expression (one sad face "
          "lock made a happy payoff look teary), so states=['start: worn out, hurt', 'end: calm, relieved, dry eyes'] "
          "adds one image-to-image ref per story state (save_as refs/<name>_face_<state>.png); a face lock made in a "
          "low moment gets an 'end' state automatically. Bind each state in the beats where the character feels it "
          "(preflight warns when a payoff beat binds a low-moment ref). Each prompt carries `make_image` args: faces "
          "(face lock + states) go to Higgsfield Soul when the member has a Higgsfield key, bodies/outfits/sheets to "
          "the AI app's image tool (ChatGPT). Recommends 2K refs. kind: face_lock | profile | outfit | states | all "
          "(full_body / sheet on request). Free.")
async def build_character_prompt(ctx: Context, name: str, description: str, wardrobe: str = "", age: str = "",
                                 kind: str = "all", extra: str = "", setting: str = "", scene: str = "",
                                 moment: str = "", states: list[Any] | None = None, slug: str = "",
                                 project_dir: str = "") -> dict[str, Any]:
    def fn(m, h):
        r = builders.character_prompts(name, description, wardrobe, age, kind, extra, setting or scene, moment,
                                       states)
        soul = _has_soul(h)
        sl = db.slugify(slug) if slug else "<slug>"
        for k, v in r["prompts"].items():
            items = v.items() if k == "states" else [(k, v)]
            for sk, pv in items:
                face = k in ("face_lock", "states")
                prov = image_provider_for(h, kind="face_lock" if face else k)
                ref_id = pathlib.Path(pv.get("save_as") or f"{name}_{sk}").stem if face else \
                    f"{builders._state_slug(name)}_{sk}"
                pv["make_image"] = {"provider": prov, "slug": sl, "ref_id": ref_id, "prompt": "<this prompt>",
                                    "aspect_ratio": pv.get("aspect_ratio", "9:16"),
                                    **({"image_urls": ["<face lock path>"]} if k != "face_lock" else {}),
                                    **({"project_dir": project_dir} if project_dir else {}),
                                    **({"member_confirmed": "<true once the member said yes>"} if prov == "higgsfield"
                                       else {})}
        r["image_providers"] = ({"faces": "higgsfield (Soul 2: most real faces; your key is saved)",
                                 "bodies_outfits_sheets": "hermes (your AI app's image tool, e.g. ChatGPT)"} if soul else
                                {"faces": "hermes" if is_local() else "kie",
                                 "tip": "optional: a Higgsfield key (drama-studio setup) makes face locks with Soul, "
                                        "which reads as a real person more often; bodies stay on ChatGPT"})
        return r
    return await _call(ctx, "build_character_prompt", fn)


@mcp.tool(description="Build room reference prompts: one EMPTY master still (3/4 view, two walls, no sunbeams, no "
          "people, no readable text; night = windows black) plus angles derived from it by image-to-image (e.g. "
          "['reverse', 'close on the table']). Recommends 2K refs. Free.")
async def build_room_prompt(ctx: Context, room: str, time_of_day: str = "day", details: str = "",
                            angles: list[str] | None = None) -> dict[str, Any]:
    return await _call(ctx, "build_room_prompt",
                       lambda m, h: builders.room_prompts(room, time_of_day, details, angles if angles is not None else ["reverse"]))


@mcp.tool(description="Build a structured video take prompt from ONE script beat (paste the BEAT block). Blocks: "
          "REFERENCES (every attached ref numbered @Image1/@Audio1... with exactly one job), STYLE, SCENE, SHOTS (timed "
          "shots covering the duration, last line on its own single), RULES, CONTINUITY, PACE. Defaults for pace, "
          "wardrobe, setting style and cast ages come from the member's STYLE.md when not given. characters: [{name, "
          "look, wardrobe, position, intention, emotion, face_ref, outfit_ref, voice_ref}] (emotion = what they feel in "
          "THIS beat: it goes into SCENE and the face ref is used for identity only, not its expression; bind the "
          "story-state face ref that matches) where each *_ref is a URL/path or "
          "true (attach later). room_ref, product_refs [url or {url, job}], refs [{type: image|audio|video, job, url}]. "
          "pace: brisk | heavy | auto (heavy for [pilot]/[heavy] beats or payoff=true). pronunciation {word: "
          "respelling} (STYLE.md Pronunciation lines are used too; yours win). packaging: what the product ships in (a brand pack sets it; used when the beat mentions a pouch/box). Returns `attach` lists in the exact order render_clip needs so the @ numbers match. Free.")
async def build_video_prompt(ctx: Context, beat_text: str, characters: list[dict[str, Any]] | None = None,
                             room: str = "", time_of_day: str = "", is_close: bool = False, model: str = "",
                             duration: int = 0, shots: int = 0, selfie: bool = False, extra: str = "",
                             pace: str = "", room_ref: str = "", product_refs: list[Any] | None = None,
                             refs: list[dict[str, Any]] | None = None, pronunciation: dict[str, str] | None = None,
                             mood: str = "", payoff: bool = False, project_dir: str = "",
                             packaging: str = "") -> dict[str, Any]:
    def fn(m, h):
        st = _style(m, project_dir)
        d = style_mod.defaults(st) if st else {}
        pid = packs_mod.active(st) if st else ""
        pkg = packaging or (packs_mod.meta(pid).get("packaging", "") if pid else "")
        p, src = (pace, "given") if str(pace or "").strip() else (
            ("heavy", "STYLE.md") if d.get("pace") == "heavy" else
            ("auto", "STYLE.md (brisk; payoff beats still heavy)") if d.get("pace") == "brisk" else ("auto", "auto"))
        pron = {**(d.get("pronunciation") or {}), **(pronunciation or {})} or None
        r = builders.video_prompt(beat_text, characters, room, time_of_day, is_close, model or None, duration or None,
                                  shots or None, selfie, extra, p, room_ref or None, product_refs, refs, pron,
                                  mood, payoff, {k: d.get(k) for k in ("wardrobe", "cast_age", "settings")}, pkg)
        r["pace_source"] = src
        if d.get("pronunciation") and not pronunciation:
            r["pronunciation_source"] = "STYLE.md"
        return r
    return await _call(ctx, "build_video_prompt", fn)


@mcp.tool(description="FALLBACK for a [phone in-hand] beat (the default is build_phone_wan: Wan renders her hand, "
          "the phone and the real screen together, which reads real; this green-screen key reads more 2D). Prompt "
          "for a take where the character (face_ref) holds a phone toward the camera "
          "(view: over_shoulder | pov | front), the screen ONE solid bright green, hands still, phone barely moving, no "
          "talking. Render it with render_clip (one paid take), then phone_composite (local, "
          "free) lays the phone_insert order flow onto the green screen. Free.")
async def build_phone_hold_prompt(ctx: Context, name: str, view: str = "over_shoulder", face_ref: str = "",
                                  outfit_ref: str = "", room: str = "", room_ref: str = "", duration: int = 5,
                                  model: str = "wan-3.0", wardrobe: str = "", time_of_day: str = "",
                                  hand: str = "right") -> dict[str, Any]:
    return await _call(ctx, "build_phone_hold_prompt", lambda m, h: builders.phone_hold_prompt(
        name, view, face_ref or None, outfit_ref or None, room, room_ref or None, duration, model, wardrobe,
        time_of_day, hand))


@mcp.tool(description="Prompt for a VO (voiceover) take from ONE script beat with `[vo NAME] line` narration: one Wan 3.0 "
          "720p take (~15 s best, up to ~27 s) that renders 2-5 b-roll shots from the beat's action lines AND speaks "
          "the narration in NAME's own voice from their voice clip (Audio1), nobody on screen talking. Format: header "
          "(N-second vertical 9:16 photorealistic iPhone drama footage; flashback=true adds 'a memory: slightly softer "
          "and warmer'), REFERENCES (Image1 room plate, ImageN character sheets, product photos, Audio1 the voice), "
          "timed SHOTS, NARRATION, AUDIO (room tone, narration only, no music, no captions, hard cuts). characters: "
          "[{name, age, look, wardrobe, sheet_ref (or face_ref), outfit_ref, voice_ref}]; the narrator's voice_ref is "
          "REQUIRED (make it with voice_clip from a dialogue take first; it warns clearly when missing). Duration "
          "from the narration (~2.3-2.6 words/s + breathing room); warns when the words don't fit. Returns the "
          "prompt, `render_clip` args in REFERENCES order and a silent companion (same shots, audio off). "
          "provider=elevenlabs: the take renders without narration and the member's own ElevenLabs voice reads it "
          "in the edit (voiceover). Free.")
async def build_vo_prompt(ctx: Context, beat_text: str, characters: list[dict[str, Any]] | None = None,
                          narrator: str = "", room: str = "", room_ref: str = "", product_refs: list[Any] | None = None,
                          time_of_day: str = "", moment: str = "", duration: int = 0, flashback: bool = False,
                          model: str = "", provider: str = "wan", sound: str = "", extra: str = "",
                          voice_ref: str = "") -> dict[str, Any]:
    return await _call(ctx, "build_vo_prompt", lambda m, h: builders.vo_prompt(
        beat_text, characters, narrator, room, room_ref or None, product_refs, time_of_day, moment, duration or None,
        bool(flashback), model or None, provider, sound, extra, voice_ref or None))


def _final_prompt(prompt, n_imgs, n_auds, vids, pad, seedance):
    """Prompt sent to the model: adds the pad-ignore line; warns about attached refs the prompt never names."""
    out, warns = prompt.rstrip(), []
    if pad:
        n = len(vids) + 1
        if not re.search(rf"@Video{n}(?!\d)", out):
            out += f"\n\nIgnore the reference video @Video{n} entirely (it is only a technical placeholder)."
    if vids:
        warns.append(f"you attached {len(vids)} video ref(s): scope each one in the prompt ('Use @Video1 only for ...'), "
                     "or the model copies its people, motion or audio")
    if seedance:
        for kind, n in (("Image", n_imgs), ("Audio", n_auds), ("Video", len(vids))):
            silent = [f"@{kind}{i}" for i in range(1, n + 1) if not re.search(rf"@{kind}{i}(?!\d)", out)]
            if silent:
                warns.append(f"attached but never mentioned in the prompt: {', '.join(silent)}. Give each one job "
                             f"('Use @{kind}1 only for ...'): unscoped refs leak faces, rooms or voices into the take")
    return out, warns


# ---------------------------------------------------------------- preflight (free, advisory)

def _member_dir(member):
    safe = re.sub(r"[^A-Za-z0-9_.@-]", "_", member)[:40] + "-" + __import__("hashlib").sha1(member.encode()).hexdigest()[:8]
    return db.data_dir() / "members" / safe


def _takes_file(member, slug):
    """Where the last request per clip of an ad is kept (the member's own data folder), for cross-take checks."""
    return _member_dir(member) / "takes" / f"{db.slugify(slug)}.json"


def _ad_dir(project_dir, slug):
    """Local: <project_dir>/ads/<slug> when it exists, else project_dir itself when it holds SCRIPT.md/voices/refs."""
    if not is_local() or not str(project_dir or "").strip():
        return None
    d = pathlib.Path(project_dir).expanduser().resolve()
    for c in (d / "ads" / db.slugify(slug), d / "ads" / str(slug), d):
        if c.is_dir() and any((c / x).exists() for x in ("SCRIPT.md", "voices", "refs", "takes", "clips")):
            return c
    return None


def _remember_take(member, slug, take, project_dir=""):
    f = _takes_file(member, slug)
    try:
        cur = json.loads(f.read_text())
    except (OSError, ValueError):
        cur = {}
    cid = take["clip_id"]
    take = {**take, "first_at": (cur.get(cid) or {}).get("first_at") or time.time(), "at": time.time()}
    cur[cid] = take
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(cur, indent=1))
    ad = _ad_dir(project_dir, slug)
    if ad is not None:
        (ad / "takes").mkdir(exist_ok=True)
        (ad / "takes" / f"{re.sub(r'[^A-Za-z0-9_.-]', '_', cid)}.json").write_text(json.dumps(take, indent=1))


def _product_words(member, project_dir="", given=None):
    """Words that mean 'the product is in this shot': yours, else STYLE.md's product / the brand pack's product
    (its full name + its last word, e.g. 'necklace')."""
    out = [w for w in (given or []) if str(w).strip()]
    st = _style(member, project_dir)
    names = []
    if st:
        d = style_mod.defaults(st)
        names.append(d.get("product") or "")
        pid = packs_mod.active(st)
        if pid:
            names.append(packs_mod.meta(pid).get("product", ""))
    for n in names:
        ws = re.findall(r"[A-Za-z]{4,}", n or "")
        if ws:
            out += [n.strip(), ws[-1]]
    return list(dict.fromkeys(out))


def _preflight(member, slug, focus="", takes=None, project_dir="", product_words=None, voice_source=None):
    """Run preflight on an ad: the stored requests per clip (render_clip keeps the last one), the project's
    takes/*.json, voices/, refs/ and SCRIPT.md (local), and any takes passed in (they win)."""
    from .engine import preflight as pf
    pool = {}
    if slug:
        try:
            pool.update(json.loads(_takes_file(member, slug).read_text()))
        except (OSError, ValueError):
            pass
    proj = None
    ad = _ad_dir(project_dir, slug or "")
    if ad is not None:
        proj, ptakes = pf.load_project(ad)
        for t in ptakes:
            pool.setdefault(str(t.get("clip_id")), t)
    for i, t in enumerate(takes or []):
        t = dict(t)
        cid = str(t.get("clip_id") or t.get("id") or t.get("beat") or f"take{i + 1}")
        t["clip_id"] = cid
        t.setdefault("first_at", (pool.get(cid) or {}).get("first_at") or time.time() + i * 1e-3)
        pool[cid] = t
    return pf.check(list(pool.values()), focus=focus, project=proj,
                    product_words=_product_words(member, project_dir, product_words), voice_source=voice_source)


@mcp.tool(description="Preflight before you pay for renders (free, never blocks): checks every take of an ad for "
          "wrong ref and voice bindings. Per take: each @ImageN/@AudioN/@VideoN the prompt names is attached, in that "
          "order (a slot bound to MAYA's face that attaches dana.png is flagged), nothing attached is left unnamed; "
          "every speaking character has their voice bound (the first take they speak in may create it); every "
          "on-screen character has a face/sheet ref; a take that shows the product binds a real product photo; night "
          "scenes say the windows are dark; the take fits the model's max seconds and the lines fit the take. Across "
          "takes: each voice stays in the same @Audio slot and file, and no voice file is shared by two characters. "
          "takes: [{clip_id, prompt, image_urls, audio_urls, video_urls, model, duration}] (a build_video_prompt result "
          "with its `attach` works too); without takes it checks what render_clip saw for this slug (every dry run "
          "is remembered). Local: project_dir adds the ad folder (voices/, refs/, SCRIPT.md, takes/*.json). "
          "clip_id: report one take. product_words: words that mean the product is in the shot (default: STYLE.md / "
          "brand pack product). voice_source: {NAME: clip_id} for the take that creates a voice ref. Free.")
async def preflight(ctx: Context, slug: str = "", clip_id: str = "", takes: list[dict[str, Any]] | None = None,
                    project_dir: str = "", product_words: list[str] | None = None,
                    voice_source: dict[str, str] | None = None) -> dict[str, Any]:
    def fn(member, h):
        if not slug and not takes:
            raise ValueError("pass slug (checks the takes render_clip saw for that ad) and/or takes=[...]")
        r = _preflight(member, slug, clip_id, takes, project_dir, product_words, voice_source)
        if not r["takes"] and clip_id:
            raise ValueError(f"no take '{clip_id}' for {slug or 'these takes'}: dry-run it with render_clip or pass takes")
        r["advisory"] = "nothing is blocked: fix the WARN lines you agree with, then render_clip dry_run=false"
        return r
    return await _call(ctx, "preflight", fn)


# ---------------------------------------------------------------- paid: Kie

KIE_STATES = {"waiting": "accepted, waiting in Kie's queue (not started yet)",
              "queuing": "queued at the model provider (not started yet)",
              "generating": "rendering now", "success": "done", "fail": "failed (not billed)"}


def _elapsed(entry):
    import datetime
    try:
        t0 = datetime.datetime.fromisoformat(entry["at"])
        return int((datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())
    except (KeyError, TypeError, ValueError):
        return None


def _settle(member, key, entry):
    d = kie.record_info(key, entry["task_id"])
    if entry.get("kind") in ("music", "sfx"):   # Suno: clips in data.response.data[] (audio_url ...), 2 takes
        st, takes, why = kie.parse_audio(d)
        urls = [t["url"] for t in takes if not t["streaming_only"]]
    else:
        st, urls, why = kie.parse_state(d)
        takes = None
    if st == "success" and urls:
        e = db.update(member, entry["id"], status="billed", result_url=urls[0],
                      **({"extra": {"urls": urls, "takes": takes}} if takes is not None else {}))
    elif st == "fail":
        e = db.update(member, entry["id"], status="failed", credits=0, error=str(why)[:300])
    else:
        e = entry
    return st, urls, why, e


PROVIDERS = ("kie", "openai", "manual", "hermes", "higgsfield", "auto")
KEY_HEADER = {"kie": "X-Kie-Key", "openai": "X-OpenAI-Key", "scrapecreators": "X-ScrapeCreators-Key",
              "elevenlabs": "X-ElevenLabs-Key", "higgsfield": "X-Higgsfield-Key"}
FACE_REF = re.compile(r"face|portrait|headshot|(?:^|[_-])(?:start|end|calm|sad|happy|state)(?:$|[_-])", re.I)


def _has_soul(h):
    return bool((h.get("x-higgsfield-key") or "").strip())


def image_provider_for(h, ref_id="", kind=""):
    """provider=auto: Higgsfield Soul for faces (face lock + story states) when the member has a key; else the AI
    app's own image tool locally (free) / kie hosted. Bodies, outfits, sheets and rooms: hermes (ChatGPT) / kie."""
    face = kind in ("face_lock", "states", "face") or bool(FACE_REF.search(str(ref_id or "")))
    if face and _has_soul(h):
        return "higgsfield"
    return "hermes" if is_local() else "kie"


def _manual_image(prompt, imgs, aspect_ratio):
    mj = f" --ar {aspect_ratio}" if re.fullmatch(r"\d+:\d+", str(aspect_ratio or "")) else ""
    steps = ["Open ChatGPT (image generation), Midjourney or any image app you like.",
             (f"Download and attach the {len(imgs)} reference image(s) in `attach`, then paste `prompt`."
              if imgs else "Paste `prompt` (text to image, nothing to attach)."),
             f"Ask for a {aspect_ratio} image (Midjourney: add{mj or ' the aspect ratio flag'} at the end).",
             "Download the image you like best.",
             "Turn it into a public URL: `python -m drama_kit upload <file>` (local kit, your own KIE_API_KEY; Kie keeps "
             "it ~24 h) or any public image host.",
             "Pass that URL on as image_urls: the next make_image step (full body, sheet, room angle) or render_clip."]
    return {"provider": "manual", "prompt": prompt, "attach": imgs, "aspect_ratio": aspect_ratio,
            "midjourney_suffix": mj.strip(), "steps": steps, "credits": 0, "_provider": "manual",
            "note": "No network call and no budget: you run it in your own image app."}


def _hermes_image(prompt, imgs, aspect_ratio, slug, ref_id, project_dir=""):
    base = f"{project_dir.rstrip('/')}/" if project_dir else ""
    dest = f"{base}ads/{db.slugify(slug or 'ad')}/refs/{ref_id or 'ref'}.png"
    steps = ["Call your own image tool (Hermes: image_generate) with `prompt`"
             + (f" and the {len(imgs)} reference image(s) in `attach` as the reference images." if imgs else "."),
             f"Ask for a {aspect_ratio} image. Show it to the member; re-run with notes until they like it.",
             f"Save the image the member picks to `{dest}` (copy the file the tool returned).",
             "Use that local path as image_urls in the next make_image step (full body, sheet, room angle) or in "
             "render_clip: local files are uploaded to Kie's file host automatically when a render needs a URL."]
    return {"provider": "hermes", "prompt": prompt, "attach": imgs, "aspect_ratio": aspect_ratio, "save_to": dest,
            "steps": steps, "credits": 0, "_provider": "hermes",
            "note": ("Uses the image tool in your AI app, not a drama-studio key: in Hermes set up once with "
                     "`hermes auth add openai-codex` and `hermes config set image_gen.provider openai-codex` to make "
                     "images on your ChatGPT subscription. Not counted against the ad budget.")}


def _make_image(member, h, provider, slug, ref_id, prompt, model, image_urls, aspect_ratio, quality, dry_run, reroll,
                credits=0, usd_per_image=0, extra_input=None, project_dir="", request_id="", batch_size=1,
                member_confirmed=False):
    prov = str(provider or "kie").strip().lower()
    if prov not in PROVIDERS:
        raise ValueError(f"unknown provider '{prov}': provider must be one of {', '.join(PROVIDERS)}")
    chose = None
    if prov == "auto":
        prov = image_provider_for(h, ref_id)
        chose = (f"auto -> {prov}: " + ("Higgsfield Soul for faces (your key is set)" if prov == "higgsfield" else
                                         "faces use Higgsfield Soul only when its key is saved; bodies, outfits, "
                                         "sheets and rooms use your AI app's image tool"))
    if prov == "higgsfield":
        out = _soul_image(member, h, slug, ref_id, prompt, image_urls, aspect_ratio, dry_run, reroll, project_dir,
                          request_id, batch_size, member_confirmed)
        if chose:
            out["provider_choice"] = chose
        return out
    if not prompt.strip():
        raise ValueError("prompt is required (build one with build_character_prompt / build_room_prompt)")
    imgs = _urls("image_urls", image_urls)
    if prov == "manual":
        return _manual_image(prompt, imgs, aspect_ratio)
    if prov == "hermes":
        return _hermes_image(prompt, imgs, aspect_ratio, slug, ref_id, project_dir)
    if not slug or not ref_id:
        raise ValueError("slug and ref_id are required (one budget per ad)")
    clip = f"img:{ref_id}"
    key = (h.get(KEY_HEADER[prov].lower()) or "").strip()
    warn = None
    if prov == "kie":
        name = (model or "").strip() or ("nano-banana-edit" if imgs else "nano-banana")
        mk = prices.image_key(name)
        if mk:
            m = prices.KIE_IMAGE[mk]
            if m["refs"] and not imgs:
                raise ValueError(f"{mk} needs image_urls (reference images)")
            api, cost = m["api"], int(credits) if credits else m["credits"]
        else:
            mk, api = name, name
            cost = int(credits) if credits else None
            if cost is None:
                warn = _unknown("credits (Kie credits per image)")
        plan = {"provider": "kie", "slug": db.slugify(slug), "ref_id": ref_id, "model": mk, "kie_model": api,
                "aspect_ratio": aspect_ratio, "image_urls": imgs, "prompt_chars": len(prompt), "credits": cost,
                "usd": None if cost is None else round(cost * prices.CREDIT_USD, 3), "extra_input": extra_input or {}}
    else:
        mk = (model or "").strip() or images.openai_model()
        q = str(quality or "medium").lower()
        usd, note = prices.image_usd(prov, mk, q, aspect_ratio, len(imgs), usd_per_image or None)
        cost = prices.usd_to_credits(usd)
        if cost is None:
            warn = _unknown("usd_per_image")
        plan = {"provider": prov, "slug": db.slugify(slug), "ref_id": ref_id, "model": mk, "aspect_ratio": aspect_ratio,
                "image_urls": imgs, "prompt_chars": len(prompt), "credits": cost,
                "est_usd": None if usd is None else round(usd, 4), "billing": note}
        if prov == "openai":
            plan.update(quality=q, size=prices.openai_size(aspect_ratio),
                        endpoint="/v1/images/edits" if imgs else "/v1/images/generations")
    if cost is None:
        ok, reason = None, warn
    else:
        ok, reason = db.check(member, slug, cost)
    prior = db.find(member, slug, clip)
    if _dry(dry_run):
        out = {"dry_run": True, "plan": plan, "budget_ok": ok, "budget_reason": reason, "key_present": bool(key),
               f"{prov}_key_present": bool(key), "already_rendered": bool(prior), "_provider": prov,
               "note": "No network call made. Set dry_run=false to render (only inside the approved budget)."}
        if warn:
            out["warning"] = warn
        if is_local() and prov == "kie" and any(_is_path(x) for x in imgs):
            out["refs_note"] = "local reference files are uploaded to Kie's file host (free, ~24 h) at the live run"
        return out
    if cost is None:
        return {"error": "refused", "reason": warn, "plan": plan, "_provider": prov}
    if not key:
        return {"error": "refused", "reason": _missing(prov) + " (or use provider=manual)", "plan": plan,
                "_provider": prov}
    if not ok:
        return {"error": "refused", "reason": reason, "plan": plan, "_provider": prov}
    if prior and not reroll:
        return {"error": "refused", "reason": f"{ref_id} already has a {prior[-1]['status']} render "
                f"({prior[-1]['task_id'] or prior[-1]['result_url'] or prior[-1]['id']}). Pass reroll=true to re-render.",
                "plan": plan, "_provider": prov}
    if prov == "kie":
        try:
            imgs = _public(key, imgs)
        except Exception as e:  # noqa: BLE001 - nothing reserved yet
            return {"error": "reference upload failed (not billed)", "reason": _scrub(e, h)[:400], "_provider": prov}
    entry = db.reserve(member, slug, "image", cost, clip=clip, model=f"{prov}:{mk}", extra={"provider": prov})
    if prov == "kie":
        inp = {"prompt": prompt, "output_format": "png", "aspect_ratio": aspect_ratio}
        if imgs:
            inp["image_urls"] = imgs
        inp.update(extra_input or {})
        try:
            task_id = kie.create_task(key, api, inp)
        except Exception as e:  # noqa: BLE001 - nothing billed
            db.update(member, entry, status="failed", credits=0, error=_scrub(e, h)[:300])
            return {"error": "submit failed (not billed)", "reason": _scrub(e, h)[:400], "_provider": prov}
        db.update(member, entry, task_id=task_id)
        return {"ok": True, "provider": "kie", "submitted": task_id, "credits": cost, "_spent": cost, "_provider": prov,
                "next": f"task_status task_id={task_id}", "budget": db.budget_status(member, slug)}
    try:
        data, mime, used = images.openai_image(key, prompt, imgs, aspect_ratio, plan["quality"], mk,
                                               allow_local=is_local())
    except Exception as e:  # noqa: BLE001 - treat as not billed
        db.update(member, entry, status="failed", credits=0, error=_scrub(e, h)[:300])
        return {"error": f"{prov} image failed (not billed)", "reason": _scrub(e, h)[:400], "_provider": prov}
    if is_local():
        path = images.save_local(data, db.slugify(slug), ref_id, project_dir)
        url, up_err = None, None
        kkey = (h.get("x-kie-key") or "").strip()
        if kkey:
            try:
                url = kie.upload_file(kkey, path)
            except Exception as e:  # noqa: BLE001 - the image is saved locally either way
                up_err = _scrub(e, h)[:300]
        db.update(member, entry, status="billed", result_url=url or path, model=f"{prov}:{used}")
        out = {"ok": True, "provider": prov, "model": used, "path": path, "url": url, "credits_equiv": cost,
               "_spent": cost, "_provider": prov, "budget": db.budget_status(member, slug),
               "next": ("pass `path` (or `url`) as an image_urls reference to make_image / render_clip; local paths "
                        "are uploaded to Kie's file host automatically when a render needs a URL")}
        if url:
            out["url_expires"] = "Kie's file host keeps it ~24 h; the local file stays"
        elif up_err:
            out["upload_error"] = up_err
        return out
    base = _base_url(h)
    name = images.save(data)
    url = f"{base}/files/{name}" if base else f"/files/{name}"
    db.update(member, entry, status="billed", result_url=url, model=f"{prov}:{used}")
    return {"ok": True, "provider": prov, "model": used, "url": url, "credits_equiv": cost, "_spent": cost,
            "_provider": prov, "expires": "48 h after creation: download it now",
            "next": (f"download it: python -m drama_kit download '{url}' ads/{db.slugify(slug)}/refs/{ref_id}.png; "
                     "the URL also works as an image_urls reference for make_image and render_clip for 48 h"),
            "budget": db.budget_status(member, slug)}


def _soul_dest(slug, ref_id, project_dir):
    base = pathlib.Path(project_dir).expanduser() / "ads" / db.slugify(slug or "ad") / "refs" if project_dir else \
        db.data_dir() / "files" / db.slugify(slug or "ad")
    return base / f"{re.sub(r'[^A-Za-z0-9_.-]', '_', ref_id or 'face')}.png"


def _soul_image(member, h, slug, ref_id, prompt, image_urls, aspect_ratio, dry_run, reroll, project_dir, request_id,
                batch_size, member_confirmed):
    """Higgsfield Soul 2 (face locks + their story states). Billed on the member's own Higgsfield account (never the
    Kie budget): dry_run shows the request; live needs member_confirmed=true (the member said yes to Higgsfield)."""
    from .engine import higgsfield as hf
    key = (h.get("x-higgsfield-key") or "").strip()
    if not slug or not ref_id:
        raise ValueError("slug and ref_id are required (e.g. ref_id=nina_face_start, nina_face_end)")
    if not is_local() and project_dir:
        raise ValueError("project_dir only works locally")
    clip = f"img:{ref_id}"
    imgs = _urls("image_urls", image_urls)
    if len(imgs) > 1:
        raise ValueError("Higgsfield Soul takes ONE reference image (the face lock, for a story-state variant)")
    dest = _soul_dest(slug, ref_id, project_dir) if is_local() else None

    def fin(st):
        if st["status"] in hf.LIVE or st["status"] is None:
            return {"ok": True, "provider": "higgsfield", "pending": True, "request_id": rid, "status": st["status"],
                    "_provider": "higgsfield",
                    "next": f"make_image provider=higgsfield slug={slug} ref_id={ref_id} request_id={rid} "
                            "(asks again, never re-sends or re-bills)"}
        if st["status"] != "completed" or not st["images"]:
            why = "Higgsfield's moderation stopped it" if st["status"] == "nsfw" else (st.get("error") or st["status"])
            if eid:
                db.update(member, eid, status="failed", credits=0, error=str(why)[:300])
            return {"error": "higgsfield image failed (not charged)", "reason": hf.safe(why, key),
                    "_provider": "higgsfield"}
        if dest is not None:
            paths = hf.save_images(st["images"], dest)
            if eid:
                db.update(member, eid, status="billed", result_url=paths[0])
            return {"ok": True, "provider": "higgsfield", "path": paths[0], "paths": paths, "_provider": "higgsfield",
                    "billing": "your Higgsfield account (not the Kie budget)",
                    "next": "LOOK at it with the member; then pass `path` as face_ref (build_video_prompt / "
                            "render_clip image_urls) or as image_urls for the next state / profile / outfit still"}
        if eid:
            db.update(member, eid, status="billed", result_url=st["images"][0])
        return {"ok": True, "provider": "higgsfield", "urls": st["images"], "_provider": "higgsfield",
                "expires": "Higgsfield keeps results ~7 days: download them now"}

    eid = None
    if request_id:
        if not key:
            return {"error": "refused", "reason": _missing("higgsfield"), "_provider": "higgsfield"}
        e0 = db.entry_by_task(member, request_id)
        eid = e0["id"] if e0 and e0.get("status") == "reserved" else None
        rid = request_id
        try:
            return fin(hf.wait(key, rid, timeout=120))
        except hf.SoulError as e:
            return {"error": "higgsfield status failed", "reason": hf.safe(e, key), "_provider": "higgsfield"}
    body = hf.request(prompt, image_url="<uploaded at the live run>" if imgs else None, aspect_ratio=aspect_ratio,
                      batch_size=batch_size)
    plan = {"provider": "higgsfield", "model": hf.model_for(body), "slug": db.slugify(slug), "ref_id": ref_id,
            "request": body, "reference": imgs[0] if imgs else None, "save_to": str(dest) if dest else None,
            "billing": "your own Higgsfield account (Higgsfield's estimate is shown at the live run; failed and "
                       "moderated takes aren't charged); never counted in the Kie budget"}
    if _dry(dry_run):
        return {"dry_run": True, "plan": plan, "key_present": bool(key), "higgsfield_key_present": bool(key),
                "_provider": "higgsfield",
                "note": ("No network call made. Live: dry_run=false member_confirmed=true (the member agreed to make "
                         "it on their Higgsfield account)." if key else _missing("higgsfield")
                         + " Or use provider=hermes (free) for this still.")}
    if not key:
        return {"error": "refused", "reason": _missing("higgsfield") + " (or provider=hermes / manual)", "plan": plan,
                "_provider": "higgsfield"}
    if not member_confirmed:
        return {"error": "refused", "reason": "Higgsfield bills the member's own account: ask them once, then pass "
                "member_confirmed=true", "plan": plan, "_provider": "higgsfield"}
    prior = db.find(member, slug, clip)
    if prior and not reroll:
        p0 = prior[-1]
        return {"error": "refused", "reason": f"{ref_id} already has a {p0['status']} Soul image "
                f"({p0.get('result_url') or p0.get('task_id')}). Pass reroll=true for another take.",
                "_provider": "higgsfield"}
    try:
        if imgs:
            ref = imgs[0] if re.match(r"^https?://", imgs[0]) else hf.upload(key, imgs[0])
            body["image_url"] = ref
        usd = hf.estimate(key, body)
        sub = hf.submit(key, body)
    except hf.SoulError as e:
        return {"error": "higgsfield submit failed (not charged)", "reason": hf.safe(e, key), "plan": plan,
                "_provider": "higgsfield"}
    rid = sub["request_id"]
    eid = db.reserve(member, slug, "image", 0, clip=clip, model=f"higgsfield:{plan['model']}",
                     extra={"provider": "higgsfield", "usd_estimate": usd})
    db.update(member, eid, task_id=rid)
    try:
        st = hf.wait(key, rid, sub.get("status_url"), timeout=120)
    except hf.SoulError as e:
        return {"ok": True, "provider": "higgsfield", "pending": True, "request_id": rid, "_provider": "higgsfield",
                "warning": hf.safe(e, key), "next": f"make_image provider=higgsfield slug={slug} ref_id={ref_id} "
                                                    f"request_id={rid}"}
    out = fin(st)
    if usd is not None and "error" not in out:
        out["usd_estimate"] = round(usd, 3)
    return out


@mcp.tool(description="Make ONE reference still (face lock, full body, sheet, room) with the generator you choose. "
          "provider: 'auto' (faces -> Higgsfield Soul when the member saved a Higgsfield key, else the AI app's own "
          "image tool; bodies/outfits/sheets/rooms -> the AI app's image tool), 'higgsfield' (Soul 2, the most "
          "real-looking faces: face locks and story-state variants from the face lock as the one image_urls ref; "
          "billed on the member's own Higgsfield account, never the Kie budget; live needs member_confirmed=true; "
          "waits up to ~2 min and saves to <project_dir>/ads/<slug>/refs/<ref_id>.png, else returns request_id to "
          "ask again), 'kie' (returns task_id, poll task_status), 'openai' (quality low|medium|high), or "
          "'manual' (free, no network: returns the prompt + steps for ChatGPT, Midjourney or any image app), or "
          "'hermes' (free here: the agent makes it with its own image tool, e.g. Hermes image_generate on the "
          "member's ChatGPT subscription; returns prompt, refs to attach and where to save). "
          "model: your choice, any id the provider supports (list_models shows recommended ones; ids not in the "
          "price table need credits= for kie or usd_per_image= for openai before a live run). extra_input "
          "(kie): extra fields merged into the Kie request. image_urls are reference images (public URLs; local "
          "mode also takes local file paths). Hosted: openai results come back as a public URL valid 48 h. "
          "Local: saved to <project_dir>/ads/<slug>/refs/ (or ~/.drama-studio/files) and also uploaded to Kie's file "
          "host when KIE_API_KEY is set. Paid providers count against the ad budget, default dry_run=true and refuse "
          "without their key, without an approved budget or over it.")
async def make_image(ctx: Context, prompt: str = "", provider: str = "kie", slug: str = "", ref_id: str = "",
                     model: str = "", image_urls: list[str] | None = None, aspect_ratio: str = "9:16",
                     quality: str = "medium", dry_run: bool = True, reroll: bool = False, credits: float = 0,
                     usd_per_image: float = 0, extra_input: dict[str, Any] | None = None,
                     project_dir: str = "", request_id: str = "", batch_size: int = 1,
                     member_confirmed: bool = False) -> dict[str, Any]:
    return await _call(ctx, "make_image", lambda m, h: _make_image(
        m, h, provider, slug, ref_id, prompt, model, image_urls, aspect_ratio, quality, dry_run, reroll, credits,
        usd_per_image, extra_input, project_dir, request_id, batch_size, member_confirmed))


@mcp.tool(description="Same as make_image provider=kie (kept for older prompts): one reference still on Kie with YOUR "
          "key. Any Kie image model id works (credits= for ids not in the price table). dry_run defaults to true; "
          "live returns task_id, then poll task_status.")
async def kie_image(ctx: Context, slug: str, ref_id: str, prompt: str, model: str = "nano-banana",
                    image_urls: list[str] | None = None, aspect_ratio: str = "9:16", dry_run: bool = True,
                    reroll: bool = False, credits: float = 0,
                    extra_input: dict[str, Any] | None = None) -> dict[str, Any]:
    return await _call(ctx, "kie_image", lambda m, h: _make_image(
        m, h, "kie", slug, ref_id, prompt, model, image_urls, aspect_ratio, "medium", dry_run, reroll, credits, 0,
        extra_input))


def _render_clip(member, h, slug, clip_id, prompt="", model="seedance-2.5", duration=10, resolution="480p",
                 aspect_ratio="9:16", image_urls=None, audio_urls=None, video_urls=None, ref_video_seconds=0,
                 first_frame_url="", pad_ref_video="auto", dry_run=True, reroll=False, task_id="", credits_per_second=0,
                 extra_input=None, pad_ref=None, project_dir="", audio=True):
    """render_clip's body (budget check, ledger, uploads, createTask), shared with build_phone_wan."""
    key = (h.get("x-kie-key") or "").strip()
    if task_id:
        return _task_status(member, h, task_id)
    if not slug or not clip_id:
        raise ValueError("slug and clip_id are required (one budget per ad)")
    if not prompt.strip():
        raise ValueError("prompt is required (build one with build_video_prompt)")
    if not str(model or "").strip():
        raise ValueError("model is required (list_models shows recommended ones; any Kie model id works)")
    mk = prices.model_key(model)
    m = prices.KIE_VIDEO[mk] if mk else None
    res = resolution.lower()
    dur = int(duration)
    if m:
        if res not in m["per_s"]:
            raise ValueError(f"{mk} has no {res} (have: {', '.join(m['per_s'])})")
        if not m["min_s"] <= dur <= m["max_s"]:
            raise ValueError(f"{mk} takes {m['min_s']}-{m['max_s']} s, got {dur}")
    elif dur < 1:
        raise ValueError("duration must be at least 1 s")
    api = prices.video_api_id(model)
    imgs, auds, vids = _urls("image_urls", image_urls), _urls("audio_urls", audio_urls), _urls("video_urls", video_urls)
    from .engine import preflight as _pf
    bad_aud = [(x, d) for x in auds for d in [_pf._audio_secs(x)] if d is not None
               and not _pf.VOICE_MIN_S <= d <= _pf.VOICE_MAX_S]
    first = _urls("first_frame_url", [first_frame_url])[0] if first_frame_url else None
    if first and (imgs or auds or vids):
        raise ValueError("first_frame_url can't be combined with reference images/audio/video (Kie: mutually exclusive)")
    if vids and not ref_video_seconds:
        raise ValueError("pass ref_video_seconds (total length of video_urls) so the cost is exact")
    base = None if is_local() else _base_url(h)
    rate = m["per_s"][res] if m else None
    pv = _tristate(pad_ref if pad_ref is not None else pad_ref_video, "pad_ref_video")
    want_pad = (not vids) if pv is None else pv   # auto: only when no own video
    pad = (want_pad and bool(m) and not credits_per_second and not first
           and rate["with_video"] < rate["no_video"] and (is_local() or bool(base)))
    if not pad:
        pad_url = None
    elif is_local():
        pad_url = "uploaded to Kie's file host at the live run"
    else:
        pad_url = f"{base}/assets/pad-2s.mp4"
    final, ref_warns = _final_prompt(prompt, len(imgs), len(auds), vids, pad, bool(m) and m["family"] == "seedance")
    ref_s = (ref_video_seconds or 0) + (prices.PAD_SECONDS if pad and vids else 0)
    cost, note = prices.clip_credits(mk or model, res, dur, pad_ref_video=pad, ref_video_s=ref_s,
                                     credits_per_second=credits_per_second or None)
    warn = None if cost is not None else _unknown("credits_per_second")
    if cost is None:
        ok, reason = None, warn
    else:
        ok, reason = db.check(member, slug, cost)
    prior = db.find(member, slug, clip_id)
    plan = {"slug": db.slugify(slug), "clip_id": clip_id, "model": mk or api, "kie_model": api,
            "known_model": bool(m), "resolution": res,
            "duration": dur, "aspect_ratio": aspect_ratio, "prompt_chars": len(final), "image_urls": imgs,
            "audio_urls": auds, "video_urls": vids, "first_frame_url": first, "pad_ref_video": pad,
            "pad_url": pad_url, "pad_ref": f"@Video{len(vids) + 1}" if pad else None, "prompt": final, "credits": cost, "billing": note,
            "usd": None if cost is None else round(cost * prices.CREDIT_USD, 2), "extra_input": extra_input or {},
            "audio": audio not in (False, "false", "False", 0)}
    take = {"clip_id": clip_id, "prompt": final, "image_urls": imgs, "audio_urls": auds, "video_urls": vids,
            "model": mk or api, "duration": dur, "pad_ref_video": bool(pad)}
    try:
        _remember_take(member, slug, take, project_dir)
    except OSError:
        pass
    if _dry(dry_run):
        out = {"dry_run": True, "plan": plan, "budget_ok": ok, "budget_reason": reason, "kie_key_present": bool(key),
               "already_rendered": bool(prior), "budget": db.budget_status(member, slug),
               "note": "No network call made. Set dry_run=false to render (only inside the approved budget)."}
        try:
            pr = _preflight(member, slug, clip_id, project_dir=project_dir)
            out["preflight"] = pr["warn_lines"] or ["ok: refs and voice bindings look clean"]
            if pr["warn_lines"]:
                out["preflight_note"] = (f"{len(pr['warn_lines'])} preflight warning(s): advisory, nothing blocked. "
                                         "Fix the ones you agree with before dry_run=false (preflight tool for "
                                         "every take of this ad)")
        except Exception as e:  # noqa: BLE001 - advisory: never breaks a dry run
            out["preflight"] = [f"preflight could not run: {str(e)[:200]}"]
        if warn:
            out["warning"] = warn
        if ref_warns:
            out["ref_warnings"] = ref_warns
        if not m:
            out["model_note"] = ("not a built-in model: it is sent to Kie as-is with a generic input; if Kie "
                                 "rejects a field, pass extra_input={...} with what the model's page asks for")
        return out
    if prior and not reroll:
        p = prior[-1]
        if p["status"] == "reserved":
            return {"already_submitted": True, "clip_id": clip_id, "task_id": p["task_id"], "credits": p["credits"],
                    "note": f"{clip_id} is already submitted (task_id {p['task_id']}) and still rendering; nothing "
                            "new was sent or billed.", "next": f"task_status task_id={p['task_id']}"}
        return {"already_rendered": True, "clip_id": clip_id, "task_id": p["task_id"], "url": p.get("result_url"),
                "note": f"{clip_id} is already rendered (task_id {p['task_id']}); nothing new was sent or billed.",
                "next": "download it (task_status gives the URL), or pass reroll=true to render it again"}
    if cost is None:
        return {"error": "refused", "reason": warn, "plan": plan}
    if bad_aud:   # Kie answers 422 "Each reference audio must be between 2 and 30 seconds": catch it before upload
        x, d = bad_aud[0]
        return {"error": "refused", "plan": plan,
                "reason": (f"voice ref {pathlib.Path(x).name} is {d:.2f}s; Kie takes {_pf.VOICE_MIN_S:g}-"
                           f"{_pf.VOICE_MAX_S:g} s per reference audio. Re-cut it: voice_clip video=<take> out={x} "
                           "text=<the line> (it pads a short line with the take's own room tone to >= 2.2 s)")}
    if not key:
        return {"error": "refused", "reason": _missing("kie"), "plan": plan}
    if not ok:
        return {"error": "refused", "reason": reason, "plan": plan}
    try:
        imgs, auds, vids = _public(key, imgs), _public(key, auds), _public(key, vids)
        first = _public(key, [first])[0] if first else None
        if pad and is_local():
            pad_url = _pad_url(key)
    except Exception as e:  # noqa: BLE001 - nothing reserved yet
        return {"error": "reference upload failed (not billed)", "reason": _scrub(e, h)[:400]}
    entry = db.reserve(member, slug, "video", cost, clip=clip_id, model=mk or api,
                       extra={"reroll": bool(reroll), "seconds": dur, "resolution": res})
    snd = audio not in (False, "false", "False", 0)   # audio=false: a silent companion take
    inp = {"prompt": final, "duration": dur, "aspect_ratio": aspect_ratio}
    if m and m["family"] == "seedance":
        inp.update(resolution=res, generate_audio=snd)
    elif m:
        inp.update(resolution=res.upper(), audio=snd)
    else:
        inp["resolution"] = res
    if first:
        inp["first_frame_url"] = first
    elif m:
        if imgs:
            inp["reference_image_urls"] = imgs
        if auds:
            inp["reference_audio_urls"] = auds
        if vids or pad_url:
            inp["reference_video_urls"] = vids + ([pad_url] if pad_url else [])
    else:
        for k, v in (("image_urls", imgs), ("audio_urls", auds), ("video_urls", vids)):
            if v:
                inp[k] = v
    inp.update(extra_input or {})
    try:
        tid = kie.create_task(key, api, inp)
    except Exception as e:  # noqa: BLE001 - nothing billed
        db.update(member, entry, status="failed", credits=0, error=_scrub(e, h)[:300])
        return {"error": "submit failed (not billed)", "reason": _scrub(e, h)[:400]}
    db.update(member, entry, task_id=tid)
    return {"ok": True, "submitted": tid, "clip_id": clip_id, "credits": cost, "_spent": cost,
            "next": f"task_status task_id={tid} (poll every ~30 s; never re-bills)",
            "budget": db.budget_status(member, slug)}


@mcp.tool(description="Render ONE video take on Kie with YOUR key. model: your choice, any Kie video model id "
          "(recommended today: seedance-2.5 for people talking to each other, wan-3.0 for inserts and the to-camera "
          "close, seedance-2-fast for cheap drafts; list_models). Ids not in the price table are passed to Kie as-is "
          "with a generic input (prompt, duration, resolution, aspect_ratio, image_urls...): pass credits_per_second "
          "(your price) before a live run, and extra_input={...} for fields that model needs. pad_ref_video (auto: on "
          "when you attach no video of your own) adds the 2 s pad clip LAST among reference videos for the cheaper "
          "rate and appends 'Ignore the reference video @VideoN entirely' to the prompt; the dry run shows the final "
          "prompt and warns about attached refs the prompt never names. Refs: image_urls, "
          "audio_urls, video_urls or first_frame_url (exclusive); public URLs, or local file paths in local mode "
          "(uploaded to Kie's file host at the live run). dry_run defaults to true (plan + cost, no network). Live "
          "renders refuse without an approved budget, over budget, or for a clip already rendered unless "
          "reroll=true. Returns task_id at once; poll task_status (pass task_id here to resume the same way). Every "
          "dry run also runs preflight (free) on this take against the ad's other takes and returns its WARN lines "
          "in `preflight` (wrong ref order, unbound voice, missing face/product ref, night windows, too long); "
          "project_dir (local) adds the ad folder's voices/, refs/ and SCRIPT.md. Advisory: nothing is blocked. VO take: "
          "pass build_vo_prompt's render_clip args (wan-3.0, 720p, images in REFERENCES order, the narrator's voice "
          "clip as audio_urls); audio=false renders a silent companion take.")
async def render_clip(ctx: Context, slug: str, clip_id: str, prompt: str = "", model: str = "seedance-2.5",
                      duration: int = 10, resolution: str = "480p", aspect_ratio: str = "9:16",
                      image_urls: list[str] | None = None, audio_urls: list[str] | None = None,
                      video_urls: list[str] | None = None, ref_video_seconds: float = 0, first_frame_url: str = "",
                      pad_ref_video: bool | str | None = "auto", dry_run: bool = True, reroll: bool = False,
                      task_id: str = "", credits_per_second: float = 0,
                      extra_input: dict[str, Any] | None = None, pad_ref: bool | str | None = None,
                      project_dir: str = "", audio: bool = True) -> dict[str, Any]:
    return await _call(ctx, "render_clip", lambda m, h: _render_clip(
        m, h, slug, clip_id, prompt, model, duration, resolution, aspect_ratio, image_urls, audio_urls, video_urls,
        ref_video_seconds, first_frame_url, pad_ref_video, dry_run, reroll, task_id, credits_per_second, extra_input,
        pad_ref, project_dir, audio))


def _task_status(member, h, task_id):
    entry = db.entry_by_task(member, task_id)
    if not entry:
        return {"error": f"no task {task_id} in your ledger"}
    if entry["status"] != "reserved":
        out = {"task_id": task_id, "state": "success" if entry["status"] == "billed" else "fail",
               "url": entry["result_url"], "ledger_status": entry["status"], "clip": entry["clip"],
               "budget": db.budget_status(member, entry["slug"])}
        if entry["kind"] in AUDIO_KINDS and entry["status"] == "billed":
            out["urls"] = _audio_urls(entry)
        return out
    key = (h.get("x-kie-key") or "").strip()
    if not key:
        return {"error": "refused", "reason": _missing("kie") + " (needed to ask Kie for the task state)"}
    st, urls, why, e = _settle(member, key, entry)
    el = _elapsed(entry)
    out = {"task_id": task_id, "state": st, "kie_state": st, "state_note": KIE_STATES.get(st, "unknown Kie state"),
           "elapsed_s": el, "elapsed": None if el is None else f"{el // 60}m{el % 60:02d}s since submit",
           "clip": entry["clip"], "ledger_status": e["status"], "budget": db.budget_status(member, entry["slug"])}
    if urls and entry["kind"] in AUDIO_KINDS:
        out["url"], out["urls"] = urls[0], urls
        tool = "make_music" if entry["kind"] == "music" else "make_sfx"
        out["next"] = (f"{tool} slug={entry['slug']} task_id={task_id} downloads the takes"
                       + (" and picks the one whose swell lands on payoff_at" if entry["kind"] == "music" else "")
                       + " (Kie keeps them ~14 days)")
    elif urls:
        out["url"] = urls[0]
        dest = (f"ads/{entry['slug']}/{'refs' if entry['kind'] == 'image' else 'clips'}/"
                f"{str(entry['clip']).replace('img:', '')}.{'png' if entry['kind'] == 'image' else 'mp4'}")
        out["next"] = ((f"download it now with the download tool: url='{urls[0]}' out='<project>/{dest}' "
                        "(Kie result URLs expire)") if is_local() else
                       f"download it: python -m drama_kit download '{urls[0]}' {dest} (Kie result URLs expire; download now)")
    elif st == "fail":
        out["reason"] = why
        out["note"] = "failed tasks are not billed; the ledger entry is zeroed"
    else:
        out["next"] = ("still running: poll again in ~30 s (a 10-15 s take usually takes 2-10 min; waiting/queuing can "
                       "last longer when Kie is busy)")
    return out


@mcp.tool(description="State of a Kie task you submitted (render_clip, make_image provider=kie, make_music, make_sfx): waiting/queuing/generating/success/"
          "fail. On success returns the result URL and settles your ledger; failed tasks are zeroed (Kie doesn't bill "
          "them). Free (needs X-Kie-Key for pending tasks).")
async def task_status(ctx: Context, task_id: str) -> dict[str, Any]:
    return await _call(ctx, "task_status", lambda m, h: _task_status(m, h, task_id))


# ---------------------------------------------------------------- paid: custom music bed + sound effects (Kie Suno)

AUDIO_KINDS = ("music", "sfx")
BED_NEGATIVE = music_prompts.BED_NEGATIVE   # drums, brass, epic, pirate, trailer...: see engine/music_prompts.py
SFX_SUFFIX = "One short single sound effect, realistic, dry, no music, no melody, no voice."


def _entry_extra(e):
    try:
        return json.loads((e or {}).get("extra") or "{}")
    except (TypeError, ValueError):
        return {}


def _audio_urls(entry):
    urls = _entry_extra(entry).get("urls") or []
    return urls or ([entry["result_url"]] if entry.get("result_url") else [])


def bed_style(style, payoff_at=None, cut_seconds=None, rules=True):
    """The Suno style text: the AI's own description of the SOUND (instruments, key, bpm, dynamics) plus (rules=true)
    the plain bed rules that keep it a quiet underscore under dialogue and ask for one soft swell near the payoff.
    With rules, big feeling words (dramatic, epic, cinematic, intense...) are removed first: Suno turns them into an
    action/trailer orchestra and a negative tag can't undo a word in the style. Max 1000 characters."""
    s = re.sub(r"\s+", " ", str(style or "")).strip().rstrip(".")
    if not s:
        raise ValueError("style is required: describe the sound, not the feeling: instruments + key + bpm + dynamics "
                         "(e.g. 'felt piano + low cello, minor key, 66 bpm, very quiet, intimate family drama TV "
                         "underscore, no drums'), or pass section=<hook|backstory|fight|build|grief|together|cta>")
    if rules:
        s = music_prompts.lint(s)[0].rstrip(".") or "soft felt piano and low cello, minor key, 68 bpm, very quiet"
        if not re.search(r"\bno drums\b", s, re.I):
            s += ", no drums"
        extra = ("Instrumental TV underscore that sits under dialogue: no vocals, no drums, no brass, very quiet, "
                 "soft start")
        if payoff_at is not None:
            extra += f", builds to one soft swell around {float(payoff_at):g} seconds"
        if cut_seconds:
            extra += f", resolves near {float(cut_seconds):g} seconds"
        s = f"{s}. {extra}."
    else:
        s += "."
    if len(s) > 1000:
        raise ValueError(f"style is {len(s)} characters; the model takes up to 1000 (shorten the description)")
    return s


def bed_duration(cut_seconds):
    """Seconds to ask for: a bit longer than the cut (+15%, at least 6 s) so the song never runs out, 10-360 s."""
    lim = prices.KIE_AUDIO["music"]
    c = float(cut_seconds)
    return int(min(lim["max_s"], max(lim["min_s"], math.ceil(c + max(6.0, 0.15 * c)))))


def _audio_dir(slug, kind, project_dir="", out_dir=""):
    if str(out_dir or "").strip():
        return pathlib.Path(out_dir).expanduser()
    base = pathlib.Path(project_dir).expanduser() if str(project_dir or "").strip() else db.data_dir() / "files"
    return base / "ads" / db.slugify(slug) / kind


def _ext(url):
    suf = pathlib.Path(urllib_parse.urlparse(url).path).suffix.lower()
    return suf if suf in (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac") else ".mp3"


def _download_takes(urls, dest_dir, stem):
    from .kit.drama_kit import upload as k_upload
    if os.environ.get("DRAMA_STUDIO_OFFLINE") == "1":
        raise RuntimeError("offline mode (DRAMA_STUDIO_OFFLINE=1): no downloads")
    out = []
    for i, u in enumerate(urls, start=1):
        name = f"{stem}-{i}{_ext(u)}" if len(urls) > 1 else f"{stem}{_ext(u)}"
        out.append(str(k_upload.download(u, pathlib.Path(dest_dir) / name).resolve()))
    return out


def _audio_submit(member, h, kind, slug, clip, api, inp, cost, plan, dry_run, reroll):
    """Shared paid path for make_music / make_sfx: dry run, never double-bill a resubmit, budget, key, reserve,
    createTask. Same rules as render_clip."""
    key = (h.get("x-kie-key") or "").strip()
    ok, reason = db.check(member, slug, cost)
    prior = db.find(member, slug, clip)
    if _dry(dry_run):
        return {"dry_run": True, "plan": plan, "budget_ok": ok, "budget_reason": reason, "kie_key_present": bool(key),
                "already_submitted": bool(prior), "budget": db.budget_status(member, slug),
                "note": "No network call made. Set dry_run=false to generate (only inside the approved budget)."}
    if prior and not reroll:
        p = prior[-1]
        if p["status"] == "reserved":
            return {"already_submitted": True, "clip": clip, "task_id": p["task_id"], "credits": p["credits"],
                    "note": f"{clip} is already submitted (task_id {p['task_id']}); nothing new was sent or billed.",
                    "next": f"poll it: task_id={p['task_id']} (same tool) or task_status"}
        return {"already_rendered": True, "clip": clip, "task_id": p["task_id"], "urls": _audio_urls(p),
                "note": f"{clip} is already generated (task_id {p['task_id']}); nothing new was sent or billed.",
                "next": "pass task_id to fetch the takes again, or reroll=true for a new generation (billed again)"}
    if not key:
        return {"error": "refused", "reason": _missing("kie"), "plan": plan}
    if not ok:
        return {"error": "refused", "reason": reason, "plan": plan}
    entry = db.reserve(member, slug, kind, cost, clip=clip, model=api, extra={"reroll": bool(reroll)})
    try:
        tid = kie.create_task(key, api, inp)
    except Exception as e:  # noqa: BLE001 - nothing billed
        db.update(member, entry, status="failed", credits=0, error=_scrub(e, h)[:300])
        return {"error": "submit failed (not billed)", "reason": _scrub(e, h)[:400]}
    db.update(member, entry, task_id=tid)
    return {"ok": True, "submitted": tid, "clip": clip, "credits": cost, "_spent": cost,
            "next": f"poll with task_id={tid} on the same tool every ~20 s (never re-bills)",
            "budget": db.budget_status(member, slug)}


def _audio_poll(member, h, task_id, kind):
    """State of a music/sfx task; settles the ledger like task_status. Returns (out, urls)."""
    entry = db.entry_by_task(member, task_id)
    if not entry:
        return {"error": f"no task {task_id} in your ledger"}, []
    if entry["kind"] != kind:
        return {"error": f"task {task_id} is a {entry['kind']} task, not {kind}: use the matching tool or "
                         "task_status"}, []
    if entry["status"] != "reserved":
        urls = _audio_urls(entry) if entry["status"] == "billed" else []
        return {"task_id": task_id, "state": "success" if urls else "fail", "ledger_status": entry["status"],
                "clip": entry["clip"], "urls": urls, "budget": db.budget_status(member, entry["slug"])}, urls
    key = (h.get("x-kie-key") or "").strip()
    if not key:
        return {"error": "refused", "reason": _missing("kie") + " (needed to ask Kie for the task state)"}, []
    st, urls, why, e = _settle(member, key, entry)
    el = _elapsed(entry)
    out = {"task_id": task_id, "state": st, "state_note": KIE_STATES.get(st, "unknown Kie state"), "elapsed_s": el,
           "clip": entry["clip"], "ledger_status": e["status"], "urls": urls,
           "budget": db.budget_status(member, entry["slug"])}
    if st == "fail":
        out.update(reason=why, note="failed tasks are not billed; the ledger entry is zeroed")
    elif not urls:
        out["next"] = "still generating: poll again in ~20 s (music usually takes 1-4 min)"
    return out, urls


@mcp.tool(description="Generate a CUSTOM instrumental music bed for this ad with Kie's Suno model on YOUR Kie key "
          "(~12 credits, returns 2 takes). Optional: the bundled presets (list_music) stay free. Write `style` as the "
          "SOUND, not the feeling: instruments + key + bpm + dynamics (e.g. 'felt piano + low cello, minor key, 66 bpm, "
          "very quiet, intimate family drama TV underscore, no drums'). Never 'dramatic/epic/cinematic/powerful/"
          "intense/amplify the emotion': Suno turns those into a pirate/action orchestra (bed rules remove them and "
          "say so in style_notes). Or section=<hook|backstory|fight|build|grief|together|cta> uses a tested template "
          "for that part of the story; best is one cue per story section with silence on the reveal (list_music shows "
          "the templates). negative_tags defaults to a list that blocks drums, percussion, vocals, choir, guitar, "
          "brass, horns, epic/heroic/adventure/action, orchestral hits, pirate, battle, trailer, pop, corporate and "
          "electronic. Bed rules (no vocals, no drums, very quiet, one soft swell near payoff_at) are added unless "
          "bed_rules=false. duration defaults to a bit longer than the cut "
          "(cut_seconds, or the length of `video` locally). Counts against the Stop 1 budget (put it in the estimate "
          "with custom_music=true); dry_run defaults to true; refuses without/over the approved budget; a second "
          "submit of the same take_id never bills again (reroll=true for a new one). Poll with task_id=<id>: on "
          "success (local) both takes are downloaded, measured with ffmpeg like the presets (swells, loudness, "
          "loudest second) and the take whose swell lands best on payoff_at is picked; returns the paths, the "
          "measurements and the music call to make. Hosted: returns the take URLs + kit commands.")
async def make_music(ctx: Context, slug: str, style: str = "", title: str = "", cut_seconds: float = 0,
                     section: str = "",
                     payoff_at: float | None = None, video: str = "", negative_tags: str = BED_NEGATIVE,
                     duration: int = 0, model: str = "V6", style_weight: float = 0.8, take_id: str = "bed",
                     bed_rules: bool = True, dry_run: bool = True, reroll: bool = False, task_id: str = "",
                     project_dir: str = "", out_dir: str = "",
                     extra_input: dict[str, Any] | None = None) -> dict[str, Any]:
    def fn(member, h):
        if not slug:
            raise ValueError("slug is required (one budget per ad)")
        cut = float(cut_seconds or 0)
        if not cut and video and is_local():
            cut = _music_mod().duration(_file(video, "video"))
        if task_id:
            out, urls = _audio_poll(member, h, task_id, "music")
            if not urls or "error" in out:
                return out
            dest = _audio_dir(slug, "music", project_dir, out_dir)
            stem = re.sub(r"[^A-Za-z0-9_-]+", "-", str(take_id or "bed")) or "bed"
            if not is_local():
                d = f"ads/{db.slugify(slug)}/music"
                files = [f"{d}/{stem}-{i}{_ext(u)}" for i, u in enumerate(urls, start=1)]
                out["next"] = ([f"python -m drama_kit download '{u}' {f}" for u, f in zip(urls, files)]
                               + [f"python -m drama_kit takes {' '.join(files)}"
                                  + (f" --payoff-at {payoff_at:g} --video-s {cut:g}" if payoff_at is not None and cut
                                     else "") + "  (measures both takes and picks the best swell)",
                                  "python -m drama_kit music <clean.mp4> <picked take> <out.mp4> --start-at <start_at>"])
                out["expires"] = "Kie keeps generated files ~14 days: download now"
                return out
            paths = _download_takes(urls, dest, stem)
            mm = _music_mod()
            pick = mm.pick_take([mm.analyze_track(p) for p in paths], payoff_at, cut or None)
            out.update(takes=pick["takes"], pick=pick["pick"], path=pick["path"], start_at=pick["start_at"],
                       why=pick["why"], downloaded=paths)
            nxt = f"music video=<edit/clean.mp4> music_path={pick['path']} start_at={pick['start_at']:g}"
            out["next"] = (nxt + " (listen to both takes if you like; swap music_path to the other one if it "
                           "fits the story better)")
            return out
        if not cut and not duration:
            raise ValueError("pass cut_seconds (length of the cut) or video=<cut> (local), or duration=<seconds>")
        mv = str(model or "V6").strip()
        dur = int(duration) if duration else bed_duration(cut)
        lim = prices.KIE_AUDIO["music"]
        if not lim["min_s"] <= dur <= lim["max_s"]:
            raise ValueError(f"duration must be {lim['min_s']}-{lim['max_s']} s, got {dur}")
        raw = str(style or "").strip() or (music_prompts.section_style(section) if section else "")
        notes = music_prompts.lint(raw)[2] if (raw and bed_rules) else []
        sty = bed_style(raw, payoff_at, cut or None, bed_rules)
        ttl = (str(title or "").strip() or f"{db.slugify(slug).replace('-', ' ').title()} bed")[:80]
        sw = round(max(0.0, min(1.0, float(style_weight))), 2)
        inp = {"custom_mode": True, "instrumental": True, "model": mv, "title": ttl, "style": sty,
               "negative_tags": str(negative_tags or "").strip(), "duration": dur, "style_weight": sw}
        if not inp["negative_tags"]:
            inp.pop("negative_tags")
        inp.update(extra_input or {})
        cost = prices.audio_credits("music")
        clip = f"music:{take_id or 'bed'}"
        plan = {"slug": db.slugify(slug), "clip": clip, "kie_model": lim["api"], "input": inp, "credits": cost,
                "takes": lim["takes"], "usd": round(cost * prices.CREDIT_USD, 3), "cut_seconds": cut or None,
                "payoff_at": payoff_at}
        if section:
            plan["section"] = section
        if notes:
            plan["style_notes"] = notes
        plan["level"] = music_prompts.LEVEL_NOTE
        return _audio_submit(member, h, "music", slug, clip, lim["api"], inp, cost, plan, dry_run, reroll)
    return await _call(ctx, "make_music", fn)


@mcp.tool(description="Generate ONE short sound effect (a slam, glass breaking, a door, a phone buzz) with Kie's Suno "
          "sounds model on YOUR Kie key (~2.5 credits, the ledger reserves 3). Optional: count them in the Stop 1 "
          "estimate with sfx=<number>. prompt = the sound in plain words ('a heavy wooden door slams shut in a small "
          "kitchen'); one_shot=true adds 'one short single sound effect, no music, no voice'. sfx_id names it "
          "(one ledger line per id: a resubmit never bills again, reroll=true for a new one). dry_run defaults to "
          "true; refuses without/over the approved budget. Poll with task_id=<id>: on success (local) it is "
          "downloaded to <project>/ads/<slug>/sfx/; then place it with music sfx=[{path, at}] or the sfx tool.")
async def make_sfx(ctx: Context, slug: str, sfx_id: str = "", prompt: str = "", model: str = "V6",
                   one_shot: bool = True, loop: bool = False, tempo: int = 0, sound_key: str = "",
                   at: float | None = None, dry_run: bool = True, reroll: bool = False, task_id: str = "",
                   project_dir: str = "", out_dir: str = "",
                   extra_input: dict[str, Any] | None = None) -> dict[str, Any]:
    def fn(member, h):
        if not slug:
            raise ValueError("slug is required (one budget per ad)")
        sid = re.sub(r"[^A-Za-z0-9_-]+", "-", str(sfx_id or "").strip()).strip("-")
        if task_id:
            out, urls = _audio_poll(member, h, task_id, "sfx")
            if not urls or "error" in out:
                return out
            stem = sid or str(out.get("clip", "sfx")).replace("sfx:", "") or "sfx"
            if not is_local():
                out["next"] = [f"python -m drama_kit download '{u}' ads/{db.slugify(slug)}/sfx/{stem}-{i}{_ext(u)}"
                               for i, u in enumerate(urls, start=1)] + [
                    "python -m drama_kit sfx <clean.mp4> <out.mp4> --sfx <file> <seconds>"]
                return out
            paths = _download_takes(urls, _audio_dir(slug, "sfx", project_dir, out_dir), stem)
            out["downloaded"] = paths
            out["path"] = paths[0]
            where = f"{at:g}" if at is not None else "<seconds in the cut>"
            out["next"] = (f"listen to it (keep the one that sounds right if there are two), then place it: music "
                           f"... sfx=[{{\"path\": \"{paths[0]}\", \"at\": {where}}}] or sfx video=<cut> "
                           f"sfx=[{{\"path\": \"{paths[0]}\", \"at\": {where}}}]")
            return out
        if not sid:
            raise ValueError("sfx_id is required (e.g. 'door-slam'): one ledger line per effect")
        text = re.sub(r"\s+", " ", str(prompt or "")).strip()
        if not text:
            raise ValueError("prompt is required: the sound in plain words (e.g. 'a glass shatters on a tile floor')")
        if one_shot:
            text = f"{text.rstrip('.')}. {SFX_SUFFIX}"
        if len(text) > 500:
            raise ValueError(f"prompt is {len(text)} characters; the model takes up to 500")
        lim = prices.KIE_AUDIO["sfx"]
        inp = {"prompt": text, "model": str(model or "V6").strip(), "sound_loop": bool(loop)}
        if tempo:
            if not 1 <= int(tempo) <= 300:
                raise ValueError("tempo must be 1-300 BPM (or 0 for automatic)")
            inp["sound_tempo"] = int(tempo)
        if str(sound_key or "").strip():
            inp["sound_key"] = str(sound_key).strip()
        inp.update(extra_input or {})
        cost = prices.audio_credits("sfx")
        clip = f"sfx:{sid}"
        plan = {"slug": db.slugify(slug), "clip": clip, "kie_model": lim["api"], "input": inp, "credits": cost,
                "price_note": f"{lim['credits']:g} credits per effect, reserved as {cost} (whole credits)",
                "usd": round(lim["credits"] * prices.CREDIT_USD, 4), "at": at}
        return _audio_submit(member, h, "sfx", slug, clip, lim["api"], inp, cost, plan, dry_run, reroll)
    return await _call(ctx, "make_sfx", fn)


# ---------------------------------------------------------------- research: stories, product, ad breakdowns (free)

def _local_path(p, what):
    """Paths only in local mode (files live on the member's machine); hosted mode takes text/URLs only."""
    if not is_local():
        raise ValueError(f"{what}: local file paths only work when drama-studio runs locally (stdio); paste the text "
                         f"instead")
    return _file(p, what)


def _refs(reference_text="", reference_path="", other_paths=None):
    refs = []
    if (reference_text or "").strip():
        refs.append(("reference", reference_text))
    for i, p in enumerate([reference_path] + list(other_paths or [])):
        if p:
            f = _local_path(p, "reference_path" if i == 0 else "other_paths")
            refs.append((f.name, _read(f)))
    return refs


def _facts_ignore(facts_text):
    from .engine.scriptfmt import parse_facts, split_list
    f = parse_facts(facts_text or "")
    return [f.get("brand", ""), f.get("product", "")] + split_list(f.get("product words", ""))


@mcp.tool(description="Find real STORIES to build your ad on (free, no keys): searches Reddit's public JSON across "
          "drama-rich subs (AITA, TrueOffMyChest, relationship_advice, BestofRedditorUpdates, JUSTNOMIL, "
          "entitledparents, MaliciousCompliance, pettyrevenge...) or the subs you pass, and ranks what it fetched by a "
          "drama score (conflict, family/relationship roles, a reveal, a heated thread) + fit to your keywords and "
          "engines (drama://story-engines). keywords: product/theme words (e.g. 'gift, grandma, wedding'). engines: "
          "filter by engine ids. Returns title, sub, score, comments, url, a 300-char excerpt, engine tags and why it "
          "fits. If Reddit blocks the request it searches the free PullPush Reddit archive instead (labelled); if both "
          "fail it returns the exact URLs for your own browser/web tool: pass the raw JSON back as reddit_json to rank "
          "it. Cached 24 h. Only fetched posts are returned. Stories are inspiration: change "
          "names, details and setting; never copy text. With a STYLE.md (my_style) stories on the member's preferred "
          "engines/angles rank higher, and at least one story outside them is kept so it stays broad.")
async def find_stories(ctx: Context, keywords: str = "", engines: list[str] | None = None,
                       subs: list[str] | None = None, min_score: int = 50, limit: int = 10, timeframe: str = "year",
                       use_cache: bool = True, reddit_json: str = "", allow_nsfw: bool = False,
                       use_style: bool = True, project_dir: str = "") -> dict[str, Any]:
    def fn(member, h):
        st = _style(member, project_dir) if use_style else ""
        d = style_mod.defaults(st) if st else None
        prefer = style_mod.preferred_engines(d) if d and not engines else []
        words = [w for a in (d["angles"] if d else []) for w in re.split(r"\s*/\s*", a) if w.strip()]
        out = stories_mod.find(keywords, engines, subs, min_score, limit, timeframe, db.data_dir(), use_cache,
                               reddit_json or None, allow_nsfw, prefer, words)
        if d:
            out["style"] = {"preferred_engines": prefer, "angles": d["angles"]}
        if out.get("stories"):
            from . import research_v2
            saved = research_v2.save_stories(member, project_dir, out, keywords)
            if saved:
                out["saved_to"] = saved
        return out
    return await _call(ctx, "find_stories", fn)


@mcp.tool(description="Build your FACTS draft from real buyer text (free, local text processing, no AI calls). "
          "Works for any product: it detects the category from the text (pet, skincare, supplement, kitchen, baby, "
          "clothing, jewelry, or general) and adds that category's complaint types and buying moments. "
          "With text (pasted reviews, Q&A, comments): verbatim buyer phrases, pain points, objections (from negative "
          "reviews, 1-3 stars, plus the complaint inside mixed reviews), desires/outcomes, gift occasions, buying "
          "triggers (the moment or problem that made them buy: an aging dog, a breakout, a move), proof claims ONLY "
          "if present in the text, words buyers repeat, the 'secret message' signal when it is there, and story "
          "angles mapped to engines (your STYLE.md angles first); text may also be review-app JSON (Judge.me, Loox, Okendo, Yotpo, Stamped...). "
          "reviews_path (local): a reviews file instead of pasting text (amazon_reviews' research/amazon_reviews.json, "
          "or any text/JSON file): hundreds of reviews without filling the chat. AMAZON: full reviews need the member "
          "signed in; without text this returns amazon_first (amazon_reviews action=signin -> action=pull -> back "
          "here with reviews_path). The FACTS draft is "
          "prefilled from your active brand pack (brand, offer, rules); plus a FACTS.md draft (local mode with project_dir: written to "
          "<project_dir>/FACTS.md, or FACTS.draft.md when FACTS.md exists). Without text: a research plan with exact "
          "URLs (Amazon critical/recent reviews, Reddit, TikTok, YouTube) for your own browser/web tool; then call "
          "again with the text.")
async def research_product(ctx: Context, product: str = "", url: str = "", text: str = "",
                           project_dir: str = "", reviews_path: str = "") -> dict[str, Any]:
    def fn(member, h):
        from .engine import amazon as amz
        txt, n_file = text or "", None
        if str(reviews_path or "").strip():
            if not is_local():
                raise ValueError("reviews_path only works locally (stdio); hosted: pass the text")
            ftxt, n_file = amz.load(_file(reviews_path, "reviews_path"))
            txt = (txt + "\n\n" + ftxt).strip()
        if not txt.strip():
            out = prod_mod.plan(product, url)
            out["next"] = ("collect the text from these urls (or the reviews app JSON: reviews_json), then "
                           "research_product again with text=...")
            if amz.is_amazon(url):
                out["amazon_first"] = {
                    "why": "Amazon shows full reviews only to signed-in visitors (signed out: ~8 excerpts). Tell the "
                           "member this BEFORE researching, not after.",
                    "steps": ([f"amazon_reviews action=signin url={url}: opens a real VISIBLE Chrome window on this "
                               "computer at Amazon's sign-in page (a headless browser the member can't see won't "
                               "work). Ask the member to sign in there (password + 2FA themselves) and say done.",
                               f"amazon_reviews action=pull url={url} project_dir=<project>: every star level, "
                               "recent + helpful, 'Show more' pages -> research/amazon_reviews.json",
                               "research_product product=... url=... reviews_path=<that json> project_dir=<project>"]
                              if is_local() else
                              ["Ask the member to sign in to Amazon in their own browser, open the review pages above "
                               "and paste 30-100 reviews (star rating first) as text"]),
                    "never": "don't write your own scraper or guess from the ~8 public excerpts; never type or ask "
                             "for the member's Amazon password"}
                out["next"] = ("amazon_first: have the member sign in (amazon_reviews action=signin), pull, then "
                               "research_product reviews_path=...")
            return out
        st_text = _style(member, project_dir if is_local() else "")
        d_ = style_mod.defaults(st_text) if st_text else None
        a = prod_mod.analyze(txt, product, (d_ or {}).get("angles"))
        if n_file:
            a["reviews_from_file"] = n_file
        pid = packs_mod.active(st_text) if st_text else ""
        from .engine.scriptfmt import parse_facts
        md = prod_mod.facts_md(a, product, url, parse_facts(packs_mod.texts(pid)["facts"]) if pid else None, pid)
        out = {**a, "facts_md": md}
        if project_dir:
            if not is_local():
                raise ValueError("project_dir only works locally (stdio); hosted: save facts_md yourself")
            d = pathlib.Path(project_dir).expanduser()
            d.mkdir(parents=True, exist_ok=True)
            dest = d / ("FACTS.draft.md" if (d / "FACTS.md").exists() else "FACTS.md")
            dest.write_text(md, encoding="utf-8")
            rd = d / "research"
            rd.mkdir(exist_ok=True)
            (rd / "product.json").write_text(json.dumps(a, indent=1))
            out["facts_path"], out["research_json"] = str(dest.resolve()), str((rd / "product.json").resolve())
        elif not is_local():
            from . import research_v2
            if research_v2.save_product(member, a):
                out["research_json"] = "your member data: research/product.json (research_digest reads it)"
        out["next"] = ("check the draft with the member, fill every <...> line (brand, offer, where to buy), then "
                       "find_stories with the occasions / buying triggers / angles as keywords")
        return out
    return await _call(ctx, "research_product", fn)


@mcp.tool(description="Break down ANY reference ad to learn its structure (free). source: a video URL (TikTok, "
          "YouTube, Instagram, Facebook, direct mp4; downloaded with yt-dlp) or a local video path. Writes "
          "<project_dir>/research/<slug>/: the video, ffprobe info, shot list (scene detection), one frame per shot + "
          "shots sheet + hook strip (first 3 s), contact sheets, transcript (faster-whisper word times when installed, "
          "else speech spans), breakdown.json and BREAKDOWN.md for YOU to fill by looking at the frames: hook, setup, "
          "turn, product entry, payoff, close, who/where, engine. Returns paths + pacing stats (shots/min, avg shot, "
          "length). A board ad (its Ad Library id, Ad Library link, or the video URL from a saved board) is saved "
          "under research/breakdowns/ad-<id>/ with its brand, days live, copies and Ad Library link. Long videos: "
          "shots sheets in pages of 60, contact sheets sampled (max 36); transcription covers the first "
          "transcribe_head_s (360) + last transcribe_tail_s (120) seconds of very long ads (0 + 0 = all of it) with a "
          "smaller model over 10 min (whisper_model=auto; device=auto uses a GPU when there is one). Transcription "
          "never fails the breakdown: on any error it falls back to speech spans and says why. A DOWNLOADED video is "
          "deleted after the breakdown (keep_video=true keeps it; frames, sheets and transcript stay; your own local "
          "file is never deleted); disk_mb reports the folder size. Local mode only (runs on your machine, needs "
          "ffmpeg); hosted returns a plan.")
async def breakdown_ad(ctx: Context, source: str, project_dir: str = "", slug: str = "", scene_threshold: float = 0.3,
                       transcribe: str = "auto", keep_video: bool = False, transcribe_head_s: float = 360,
                       transcribe_tail_s: float = 120, whisper_model: str = "auto",
                       device: str = "auto") -> dict[str, Any]:
    def fn(member, h):
        if not is_local():
            return {"local_only": True, "source": source,
                    "plan": ["breakdown_ad downloads and cuts video on your machine, so it runs in local mode: add "
                             "drama-studio as a local (stdio) MCP server and call breakdown_ad there with the same "
                             "source and your project_dir.",
                             "No local server? Save the video yourself (yt-dlp '<url>' -o reference.mp4), run the kit's "
                             "`python -m drama_kit pack reference.mp4` and `words`, and fill drama://guide/research "
                             "step 6 by looking at the sheets.",
                             "Then remix_plan with breakdown_json (the shots + pacing) and your FACTS."]}
        from .engine import breakdown as bd_mod
        if str(transcribe).lower() not in ("auto", "whisper", "silence", "none"):
            raise ValueError("transcribe must be auto | whisper | silence | none")
        thr = float(scene_threshold or 0.3)
        if not 0.05 <= thr <= 0.9:
            raise ValueError("scene_threshold must be between 0.05 and 0.9")
        if str(device or "auto").lower() not in ("auto", "cpu", "cuda"):
            raise ValueError("device must be auto | cpu | cuda")
        tkw = {"keep_video": bool(keep_video), "transcribe_head_s": float(transcribe_head_s or 0),
               "transcribe_tail_s": float(transcribe_tail_s or 0), "whisper_model": whisper_model or "auto",
               "device": device or "auto"}
        from . import research_v2
        row, rdir = research_v2.board_ad_for(member, project_dir, source)
        if row:
            if not row.get("video_url") or row.get("no_media"):
                raise ValueError(f"board ad {row['id']} ({row.get('page')}) has no video in the scrape: open "
                                 f"{row.get('ad_library_url')}, download the video yourself and pass the file path "
                                 f"with slug=ad-{row['id']}")
            from .engine import adlib
            s_ = slug or f"ad-{row['id']}"
            src = source if pathlib.Path(str(source)).expanduser().is_file() else row["video_url"]
            out = bd_mod.run(src, project_dir, s_, thr, str(transcribe).lower(), out_dir=rdir / "breakdowns" /
                             adlib.slug(s_), ad=adlib.ad_meta(row), **tkw)
            out["board_ad"] = adlib.ad_meta(row)
            return out
        return bd_mod.run(source, project_dir, slug, thr, str(transcribe).lower(), **tkw)
    return await _call(ctx, "breakdown_ad", fn)


@mcp.tool(description="Turn a breakdown into a plan for a NEW story (free): a beat skeleton with timing proportions "
          "(hook, setup, turn, product entry, payoff, close; scaled to target_s), pacing targets, the rules for "
          "what to keep (structure, pacing) and what to change (engine details, characters, setting, evidence object, "
          "dialogue), and 3 distinct directions on 3 different engines chosen from your FACTS. Pass breakdown_path "
          "(local) or breakdown_json, and facts_text or facts_path. engines: force engine ids for the directions. "
          "With a STYLE.md (my_style) the member's preferred engines/angles rank first and avoided ones are skipped, "
          "but one direction always comes from outside them so the ads stay broad (use_style=false to ignore it).")
async def remix_plan(ctx: Context, breakdown_path: str = "", breakdown_json: dict[str, Any] | None = None,
                     facts_text: str = "", facts_path: str = "", engines: list[str] | None = None,
                     target_s: float = 0, use_style: bool = True, project_dir: str = "") -> dict[str, Any]:
    def fn(member, h):
        from .engine import breakdown as bd_mod
        if breakdown_path:
            bd = json.loads(_read(_local_path(breakdown_path, "breakdown_path")))
        elif breakdown_json:
            bd = breakdown_json
        else:
            raise ValueError("pass breakdown_path (from breakdown_ad) or breakdown_json")
        ft = _read(_local_path(facts_path, "facts_path")) if facts_path else facts_text
        bad = [e for e in (engines or []) if e not in stories_mod.ENGINES]
        if bad:
            raise ValueError(f"unknown engine(s) {bad}: pick from {', '.join(stories_mod.ENGINES)}")
        st = _style(member, project_dir) if use_style else ""
        d = style_mod.defaults(st) if st else None
        prefer = style_mod.preferred_engines(d) if d else []
        out = bd_mod.remix(bd, ft, engines, target_s, bd_mod.reference_names(bd), prefer,
                           d["engines_avoid"] if d else [])
        if d:
            out["style"] = {"preferred_engines": prefer, "avoid": d["engines_avoid"], "angles": d["angles"],
                            "target_s": d["target_s"], "pace": d["pace"]}
            if d["target_s"] and not target_s:
                out["style"]["note"] = f"your STYLE target length is {d['target_s']} s: pass target_s to scale the skeleton"
        if not ft.strip():
            out["warning"] = "no FACTS passed: directions are generic; pass facts_text for directions fitted to you"
        return out
    return await _call(ctx, "remix_plan", fn)


@mcp.tool(description="Is your script your OWN story? (free) Compares script_text against a reference ad's transcript "
          "(reference_text, or reference_path / other_paths locally: text, or words.json from words/breakdown_ad): "
          "word 5-gram overlap %, longest shared phrase, shared character names, shared distinctive words. Verdict "
          "original / too_close (over 8% overlap or any shared run of 10+ words) with the lines to rewrite.")
async def originality_check(ctx: Context, script_text: str, reference_text: str = "", reference_path: str = "",
                            other_paths: list[str] | None = None, facts_text: str = "") -> dict[str, Any]:
    def fn(member, h):
        refs = _refs(reference_text, reference_path, other_paths)
        if not refs:
            raise ValueError("pass reference_text or reference_path (the reference ad's transcript)")
        return orig_mod.check_many(script_text, refs, _facts_ignore(facts_text))
    return await _call(ctx, "originality_check", fn)


def _presets():
    return _music_mod().list_presets()


@mcp.tool(description="Music beds that ship with drama-studio: id, title, mood, best_for, duration, recommended "
          "start_at, swells (seconds where the track gets louder) and level_db. Pick a preset or bring your own track: "
          "music preset=<id> (local) or `python -m drama_kit music <video> <out> --preset <id>`; payoff_at=<seconds in "
          "your video> starts the song so a swell lands on your payoff. Also returns custom_bed: the make_music "
          "style template, one tested prompt per story section (hook, backstory, fight, build, reveal = silence, "
          "grief, together, cta), the words to avoid and the default negative tags. Free.")
async def list_music(ctx: Context) -> dict[str, Any]:
    def fn(member, h):
        ps = _presets()
        st = _style(member)
        out = {"presets": ps, "count": len(ps),
               "how": ("music video=<cut> preset=<id> [payoff_at=<s>] (local tool), or "
                       "python -m drama_kit music <cut> <out> --preset <id> [--payoff-at <s>]; or bring your own track "
                       "with music_path / <song>"),
               "own_tracks": ("royalty-free: YouTube Audio Library, Pixabay Music, the TikTok and Meta commercial "
                              "sound libraries, or your own licensed or generated track"),
               "custom_bed": music_prompts.guide(),
               "level": music_prompts.LEVEL_NOTE}
        if st:
            d = style_mod.defaults(st)
            out["your_style"] = {"preset": d["music_preset"], "own_file": d["music_file"], "level_db": d["music_level_db"]}
        if not is_local():
            base = _base_url(h)
            for p in ps:
                p["url"] = f"{base or ''}/music/{p['id']}.mp3"
            out["note"] = ("mixing runs on your machine: the kit finds the presets in an installed drama-studio "
                           "(uvx/pip) or in DRAMA_MUSIC_DIR; or download a track from its url")
        return out
    return await _call(ctx, "list_music", fn)


# ---------------------------------------------------------------- captions + local kit

@mcp.tool(description="Caption cues from word timings: words=[{w, s, e}] (seconds, from faster-whisper or any "
          "transcriber) + the script text for spelling and speakers. 2-4 words per cue, breaks on punctuation, gaps "
          "and speaker changes (never two speakers in one cue); each cue is on while its words are spoken (+0.1 s) and "
          "off in the pauses, with no minimum length and no merging of short cues. Transcriber word times run "
          "0.1-0.4 s early or late, so (local) pass video=<the cut, before music> and each cue's text is "
          "forced-aligned to that audio and snapped to its frame grid (needs the optional aligner: pip install "
          "'drama-studio[align]'; without it the times stay as given and `timing.note` says so). report=true lists "
          "every cue's shift. Save the result as cues.json and burn it locally: python -m drama_kit burn <video> "
          "cues.json <out>. Free.")
async def caption_cues(ctx: Context, words: list[dict[str, Any]], script_text: str = "", video: str = "",
                       align: bool = True, report: bool = False) -> dict[str, Any]:
    def fn(member, h):
        ws = [{"w": str(w.get("w", "")), "s": float(w["s"]), "e": float(w["e"])} for w in words if w.get("w")]
        if not ws:
            raise ValueError("words is empty: pass [{w, s, e}, ...]")
        c = cues_mod.cues(ws, script_text or None)
        if video and is_local():
            from .kit.drama_kit import align as al
            r = al.align(c, str(_file(video, "video")), report=report) if align else al.fallback(
                c["cues"], al.video_fps(str(_file(video, "video"))), "alignment off (align=false): whisper times, "
                "snapped to the frame grid", report)
            c = {"cues": r["cues"], "timing": r["align"]}
        elif video:
            c["timing"] = {"mode": "transcriber", "note": "alignment runs on your machine: python -m drama_kit cues "
                           "words.json --script SCRIPT.md --video edit/clean.mp4 (or the kit `align` command)"}
        elif is_local():
            c["timing"] = {"mode": "transcriber", "note": "pass video=<edit/clean.mp4> for frame-accurate times "
                           "(the captions tool also aligns before burning)"}
        c["count"] = len(c["cues"])
        c["next"] = ("captions video=<edit/clean.mp4> out=<out/final.mp4> cues=<these cues>" if is_local() else
                     "save as cues.json, then: python -m drama_kit burn edit/clean.mp4 cues.json out/final.mp4")
        return c
    return await _call(ctx, "caption_cues", fn)


def kit_files():
    files = {f"drama_kit/{p.name}": _read(p) for p in sorted((KIT / "drama_kit").glob("*.py"))}
    files["drama_kit/RECIPES.md"] = _read(KIT / "recipes.md")
    return files


@mcp.tool(description="The local edit kit for YOUR machine: returns every file of the `drama_kit` Python package "
          "(sync-safe cut, lip-sync check, word times, caption cues + burn, frame-by-frame review pack, Kie upload/"
          "download) plus exact ffmpeg recipes. Write each file under <project>/drama_kit/ and run "
          "`python -m drama_kit --help`. Needs ffmpeg. Free.")
async def local_kit(ctx: Context, include_files: bool = True) -> dict[str, Any]:
    def fn(member, h):
        out = {"install": ["Install ffmpeg.", "Write every entry of `files` to <project>/<path> exactly as named.",
                           "Optional: pip install pillow faster-whisper; for frame-accurate captions also pip "
                           "install 'torch<2.9' 'torchaudio<2.9' (forced alignment).", "Run: python -m drama_kit --help"],
               "commands": ["cut", "sync", "words", "speech", "frames", "cues", "align", "music", "burn", "hook", "pack",
                            "upload", "download"],
               "editing_guide": "drama://guide/editing (your AI edits the video; the kit does the precise parts)",
               "recipes_md": _read(KIT / "recipes.md")}
        if include_files:
            out["files"] = kit_files()
        else:
            out["file_names"] = sorted(kit_files())
        return out
    return await _call(ctx, "local_kit", fn)


# ---------------------------------------------------------------- local mode: the edit kit as MCP tools
# Registered only in local stdio mode (files are on the member's own machine). Hosted mode never touches files.

def _kit():
    from .kit.drama_kit import captions as k_captions, cut as k_cut, review_pack as k_pack, sync_check as k_sync
    from .kit.drama_kit import upload as k_upload
    return k_cut, k_sync, k_captions, k_pack, k_upload


def _music_mod():
    from .kit.drama_kit import music as k_music
    return k_music


def _frames_mod():
    from .kit.drama_kit import frames as k_frames
    return k_frames


def _file(p, what):
    q = pathlib.Path(str(p or "")).expanduser()
    if not str(p or "").strip() or not q.is_file():
        raise ValueError(f"{what} not found: {p}")
    return q.resolve()


async def cut(ctx: Context, edl_path: str, out: str = "", deflash: bool = True, roomtone: bool = True,
              protect_words: bool = True) -> dict[str, Any]:
    def fn(member, h):
        edl = _file(edl_path, "edl_path")
        r = _kit()[0].cut(edl, pathlib.Path(out).expanduser() if out else edl.parent / "clean.mp4", deflash, roomtone,
                          protect_words)
        r["out"], r["log"] = str(pathlib.Path(r["out"]).resolve()), str(pathlib.Path(r["log"]).resolve())
        r["next"] = (f"sync_check video={r['out']} (every clip must read 0.00), then frames video={r['out']} "
                     "cuts=true and look at every cut")
        if r.get("tail_short"):
            r["next"] += ("; tail_short: those takes end on the last word. Never freeze a frame over silence to "
                          "'finish' the line: start the next clip under the word's end or re-render with a beat after "
                          "the line")
        return r
    return await _call(ctx, "cut", fn)


async def sync_check(ctx: Context, video: str) -> dict[str, Any]:
    def fn(member, h):
        r = _kit()[1].check(_file(video, "video"))
        r["next"] = ("review the cut yourself: drama://guide/review (prompt review_video)" if r["in_sync"] else
                     "re-cut the clips listed in `off` with cut (never re-encode segments separately)")
        return r
    return await _call(ctx, "sync_check", fn)


async def captions(ctx: Context, video: str, out: str, cues: list[dict[str, Any]] | None = None, cues_path: str = "",
                   y: float = 0.72, font_path: str = "", font_name: str = "TikTok Sans", align: bool = True,
                   align_audio: str = "", report: bool = False) -> dict[str, Any]:
    def fn(member, h):
        src = _file(video, "video")
        if cues:
            tmp = pathlib.Path(tempfile.mkdtemp(prefix="ds-cues-")) / "cues.json"
            tmp.write_text(json.dumps({"cues": cues}))
            cj = tmp
        else:
            cj = _file(cues_path, "cues_path")
        dest = pathlib.Path(out).expanduser()
        dest.parent.mkdir(parents=True, exist_ok=True)
        r = _kit()[2].burn(str(src), str(cj), str(dest), y,
                           str(_file(font_path, "font_path")) if font_path else None, font_name, align,
                           str(_file(align_audio, "align_audio")) if align_audio else None, report)
        r["out"] = str(pathlib.Path(r["out"]).resolve())
        r["next"] = (f"frames video={r['out']} times=[5+ caption times] and look (words match, not covering the "
                     "product), then review_pack on the final")
        return r
    return await _call(ctx, "captions", fn)


async def music(ctx: Context, video: str, music_path: str = "", preset: str = "", out: str = "",
                level_db: float | None = None, duck: bool = True, fade_in: float | None = None,
                fade_out: float | None = None, start_at: float | None = None, payoff_at: float | None = None,
                sections: list[list[float]] | None = None, project_dir: str = "",
                sfx: list[dict[str, Any]] | None = None, sfx_level_db: float = -3.0) -> dict[str, Any]:
    def fn(member, h):
        src = _file(video, "video")
        pid, song, used = (preset or "").strip(), None, None
        if music_path and pid:
            raise ValueError("pass music_path OR preset, not both")
        if music_path:
            song = _file(music_path, "music_path")
        st = _style(member, project_dir)
        d = style_mod.defaults(st) if st else {}
        lvl = level_db
        if not pid and not song:
            if d.get("music_preset"):
                pid, used = d["music_preset"], "preset from your STYLE.md"
            elif d.get("music_file"):
                song, used = _file(d["music_file"], "STYLE.md music own file"), "own file from your STYLE.md"
            else:
                raise ValueError("pass preset=<id> (list_music) or music_path=<your track> (or set Music in STYLE.md)")
        if lvl is None and d.get("music_level_db") is not None:
            lvl = d["music_level_db"]
            used = (used + "; " if used else "") + "level from your STYLE.md"
        dest = pathlib.Path(out).expanduser() if out else src.with_name(src.stem + "-music.mp4")
        if sections and any(len(x) != 2 for x in sections):
            raise ValueError("sections must be [[start, end], ...] in seconds")
        fx = _sfx_items(sfx)
        r = _music_mod().mix_preset(src, dest, str(song) if song else None, pid or None, payoff_at, lvl, duck, fade_in,
                                    fade_out, start_at, sections, fx, sfx_level_db)
        if used:
            r["style"] = used
        r["next"] = (f"listen to a few lines: every word must stay clear over the music; then captions video={r['out']} "
                     "(captions go on AFTER the music)")
        return r
    return await _call(ctx, "music", fn)


def _sfx_items(sfx):
    if not sfx:
        return None
    out = []
    for i, it in enumerate(sfx, start=1):
        if not isinstance(it, dict) or "path" not in it or "at" not in it:
            raise ValueError(f"sfx item {i}: pass {{path, at}} (seconds in the cut), optional level_db, max_s")
        out.append({**it, "path": str(_file(it["path"], f"sfx item {i} path"))})
    return out


async def sfx(ctx: Context, video: str, sfx: list[dict[str, Any]], out: str = "", level_db: float = -3.0,
              duck: bool = True) -> dict[str, Any]:
    def fn(member, h):
        src = _file(video, "video")
        r = _music_mod().place_sfx(src, _out(out, src.with_name(src.stem + "-sfx.mp4")), _sfx_items(sfx), level_db,
                                   duck)
        r["next"] = ("listen around every effect: each line must stay clear; then music (or captions if the bed is "
                     "already in). To do both in one pass, give music the same sfx list instead")
        return r
    return await _call(ctx, "sfx", fn)


async def review_pack(ctx: Context, video: str, outdir: str = "", script_path: str = "", facts_path: str = "",
                      words_path: str = "", fps: float = 4.0, window: float = 5.0) -> dict[str, Any]:
    def fn(member, h):
        src = _file(video, "video")
        rd = lambda q, w: _read(_file(q, w)) if q else None  # noqa: E731
        od = str(pathlib.Path(outdir).expanduser()) if outdir else str(src.parent / f"pack-{src.stem}")
        return _kit()[3].build(str(src), od, fps, window, rd(script_path, "script_path"),
                               str(_file(words_path, "words_path")) if words_path else None,
                               rd(facts_path, "facts_path"))
    return await _call(ctx, "review_pack", fn)


async def words(ctx: Context, video: str, out: str = "", model: str = "small.en", engine: str = "auto",
                noise_db: float = -32, min_silence: float = 0.25) -> dict[str, Any]:
    def fn(member, h):
        src = _file(video, "video")
        k = _kit()[2]
        eng = (engine or "auto").strip().lower()
        if eng not in ("auto", "whisper", "silence"):
            raise ValueError("engine must be auto | whisper | silence")
        use_whisper = eng == "whisper" or (eng == "auto" and k.has_whisper())
        if use_whisper:
            dest = pathlib.Path(out).expanduser() if out else src.with_suffix(".words.json")
            r = k.words(str(src), str(dest), model)
            ws = json.loads(dest.read_text()).get("words", [])
            r["preview"] = ws[:40]
            r["last_word_end"] = ws[-1]["e"] if ws else None
            r["next"] = ("pick each clip's out ~0.2-0.4 s after its last word; for captions pass these words to "
                         "caption_cues with the script")
            return r
        dest = pathlib.Path(out).expanduser() if out else src.with_suffix(".speech.json")
        r = k.speech(str(src), str(dest), noise_db, min_silence)
        r["note"] = ("faster-whisper is not installed, so these are speech spans (where sound is), not words. Enough "
                     "for in/out points; for caption timing install faster-whisper (pip install faster-whisper) in the "
                     "same environment, or use any transcriber that gives word times")
        r["next"] = "out point ~0.2-0.4 s after the span that ends the last line; look at the frames there before deciding"
        return r
    return await _call(ctx, "words", fn)


async def frames(ctx: Context, video: str = "", times: list[float] | None = None, cuts: bool = False,
                 edl_path: str = "", outdir: str = "", width: int = 540) -> dict[str, Any]:
    def fn(member, h):
        f = _frames_mod()
        w = max(120, min(int(width or 540), 1080))
        if edl_path:
            edl = _file(edl_path, "edl_path")
            od = pathlib.Path(outdir).expanduser() if outdir else edl.parent / f"frames-{edl.stem}"
            r = f.edl(edl, od, w)
            r["next"] = "open every in_frame/out_frame: no half-blink, no stray shot, no mid-gesture freeze; adjust the EDL"
            return r
        src = _file(video, "video")
        od = pathlib.Path(outdir).expanduser() if outdir else src.parent / f"frames-{src.stem}"
        if cuts:
            r = f.cuts(src, od, w)
            r["next"] = "open every strip + first/last frame; fix any cut that shows a stray frame, re-cut, look again"
            return r
        if not times:
            raise ValueError("pass times=[seconds, ...], or cuts=true (a video made by cut), or edl_path")
        r = f.at(src, times, od, w)
        r["next"] = "open the PNGs and look"
        return r
    return await _call(ctx, "frames", fn)


async def download(ctx: Context, url: str, out: str) -> dict[str, Any]:
    def fn(member, h):
        if not re.match(r"^https?://", url or ""):
            raise ValueError("url must be http(s)")
        if os.environ.get("DRAMA_STUDIO_OFFLINE") == "1":
            raise RuntimeError("offline mode (DRAMA_STUDIO_OFFLINE=1): no downloads")
        return {"out": str(_kit()[4].download(url, pathlib.Path(out).expanduser()).resolve())}
    return await _call(ctx, "download", fn)


def _prod_mod(name):
    import importlib
    return importlib.import_module(f".kit.drama_kit.{name}", __package__)


def _out(p, default):
    return pathlib.Path(p).expanduser() if str(p or "").strip() else default


async def phone_insert(ctx: Context, out: str, text: str = "", pack: str = "", brand: str = "", product: str = "",
                       field_label: str = "", options: list[str] | None = None, photo: str = "", price: str = "",
                       badge: str = "", note: str = "", sub: str = "", button: str = "", template_path: str = "",
                       plate: str = "", corners: list[list[float]] | None = None, screens: list[str] | None = None,
                       edl_path: str = "", w: int = 0, h: int = 0, fps: float = 0, secs: float = 0,
                       typing: bool = True, push: float = 0.05, mode: str = "flow", qty: int = 1,
                       durations: dict[str, float] | None = None, full_screen: bool = False, take: str = "",
                       at: float = 0.0) -> dict[str, Any]:
    def fn(member, h_):
        pi = _prod_mod("phone_insert")
        md = (mode or "flow").strip().lower().replace("-", "_").replace(" ", "_")
        md = {"inhand": "in_hand", "hand": "in_hand", "still": "page", "type": "page"}.get(md, md)
        if screens:
            md = "page"
        if md not in ("flow", "page", "in_hand"):
            raise ValueError("mode must be flow (the whole order, default) | page (typing only) | in_hand")
        ww, hh, ff = w, h, fps
        if edl_path:
            c = json.loads(_file(edl_path, "edl_path").read_text()).get("canvas") or {}
            ww, hh, ff = ww or c.get("w"), hh or c.get("h"), ff or c.get("fps")
        W, H, FPS = int(ww or 1080), int(hh or 1920), float(ff or 30)
        dest = pathlib.Path(out).expanduser()
        common = dict(plate=str(_file(plate, "plate")) if plate else None, corners=corners, w=W, h=H, fps=FPS,
                      push=push)
        if screens:
            r = pi.make(dest, screens=[str(_file(x, "screen")) for x in screens], secs=secs or 3.0, typing=typing,
                        **common)
            r["mode"] = "page"
            return _phone_next(r)
        pdir = packs_mod._dir(pack) if pack else None
        page = pi.build_page(pdir, str(_file(template_path, "template_path")) if template_path else None,
                             brand=brand, product=product, text=text, field_label=field_label, options=options,
                             photo=str(_file(photo, "photo")) if photo else "", price=price, badge=badge,
                             note=note, sub=sub, button=button)
        if not page.get("product") and not page.get("brand"):
            raise ValueError("pass brand + product (or pack=<id>), and text = what she types")
        try:
            if md == "page":
                r = pi.make(dest, page=page, secs=secs or 3.0, typing=typing, **common)
                r["mode"] = "page"
                return _phone_next(r)
            pf = _prod_mod("phone_flow")
            scr = dest.with_name(dest.stem + "-screen.mp4")
            fsecs = secs or None
            if md == "in_hand" and take and not secs:   # the order fills the hold take (it ends as her take ends)
                fsecs = max(2.0, _prod_mod("media").duration(_file(take, "take")) - max(0.0, at))
            rec = pf.record(scr, page, qty=qty, fps=FPS, durations=durations, secs=fsecs)
        except pi.NoChrome as e:
            return {"error": str(e), "page_html": "write page_html to a file, screenshot it at 390x844 in any "
                    "browser, then call again with screens=[that PNG] (typing-only insert)"}
        if md == "in_hand":
            if not take:
                return {"mode": "in_hand", "screen_recording": rec["out"], "timeline": rec["timeline"],
                        "needs_take": True,
                        "recommended": ("build_phone_wan (the default for [phone in-hand]: Wan renders her hand, "
                                        "the phone and this real page together; the green-screen key below reads "
                                        "more 2D)"),
                        "next": ["fallback: build_phone_hold_prompt name=<character> face_ref=<face lock> (a take of "
                                 "her holding a phone with a solid green screen)",
                                 "render_clip it (dry_run first: one paid take, it's in the Stop 1 estimate as the "
                                 "[phone in-hand] beat), download it",
                                 f"phone_composite take=<that take> screen={rec['out']} out={dest}"]}
            r = _prod_mod("phone_composite").composite(str(_file(take, "take")), rec["out"], dest, corners=corners,
                                                       at=at)
            r.update(mode="in_hand", screen_recording=rec["out"], timeline=rec["timeline"])
            return _phone_next(r)
        r = pi.place_video(dest, rec["out"], full_screen=full_screen, **common)
        r.update(mode="flow", screen_recording=rec["out"], timeline=rec["timeline"], screens=rec["screens"])
        return _phone_next(r)
    return await _call(ctx, "phone_insert", fn)


def _phone_next(r):
    d = r.get("duration_s", 3)
    r["next"] = (f"frames video={r['out']} times=[0.5, {d / 2:.1f}, {max(0.6, d - 0.3):.1f}] and LOOK (name spelled "
                 "right, the right color + quantity, no price unless real); then put it in the EDL: its own clip with "
                 "mute=true, or \"cover\": [{\"src\": <this file>, \"at\": <s into the clip>, \"dur\": "
                 f"{d:.1f}}}] on the clip where she orders so her line keeps playing")
    return r


async def phone_composite(ctx: Context, take: str, screen: str, out: str = "", corners: list[list[float]] | None = None,
                          at: float = 0.0) -> dict[str, Any]:
    def fn(member, h):
        src = _file(take, "take")
        r = _prod_mod("phone_composite").composite(str(src), str(_file(screen, "screen")),
                                                   _out(out, src.with_name(src.stem + "-phone.mp4")),
                                                   corners=corners, at=at)
        return _phone_next(r)
    return await _call(ctx, "phone_composite", fn)


PHONE_WAN_RULES = ["<= 5 s on screen: one tap, trim in the edit",
                   "never AI-upscale the insert: splice it with a plain lanczos scale (the cut / captions do that)",
                   "never let a model invent a screen from scratch: the real page is always a reference",
                   "no price unless the page has a real one (FACTS)"]


async def build_phone_wan(ctx: Context, slug: str, out_dir: str = "", project_dir: str = "", clip_id: str = "phone-wan",
                          name: str = "", hand: str = "", wardrobe: str = "", room: str = "", room_ref: str = "",
                          face_ref: str = "", time_of_day: str = "", text: str = "", pack: str = "", brand: str = "",
                          product: str = "", field_label: str = "", options: list[str] | None = None, photo: str = "",
                          price: str = "", badge: str = "", note: str = "", sub: str = "", button: str = "",
                          template_path: str = "", qty: int = 1, screen: str = "", cart_screen: str = "",
                          green_still: str = "", corners: list[list[float]] | None = None, cart: bool = False,
                          secs: int = 5, mode: str = "r2v", action: str = "",
                          screen_elements: list[Any] | None = None, image_provider: str = "hermes",
                          dry_run: bool = True, reroll: bool = False, scene: str = "",
                          screens: list[str] | None = None, screen_html: list[str] | None = None,
                          screen_names: list[str] | None = None) -> dict[str, Any]:
    def fn(member, h):
        pw, pi = _prod_mod("phone_wan"), _prod_mod("phone_insert")
        if not str(slug or "").strip():
            raise ValueError("slug is required (one budget per ad)")
        s = db.slugify(slug)
        if screens or screen_html:   # ANY screen (a post + comments, texts, a notification): flat states in order
            d0 = (pathlib.Path(out_dir).expanduser() if str(out_dir or "").strip() else
                  pathlib.Path(project_dir).expanduser() / "ads" / s / "phone_wan" / db.slugify(clip_id)
                  if str(project_dir or "").strip() else db.data_dir() / "phone_wan" / s / db.slugify(clip_id))
            n0 = pw.check_secs(secs, prices.KIE_VIDEO[pw.MODEL]["min_s"])
            try:
                r = pw.screen_flow(d0, [str(_file(x, "screens")) for x in screens or []],
                                   elements=screen_elements, names=screen_names, html=screen_html,
                                   scene=str(_file(scene, "scene")) if scene else (str(_file(room_ref, "room_ref"))
                                                                                    if room_ref else ""),
                                   face_ref=str(_file(face_ref, "face_ref")) if face_ref else "", name=name,
                                   hand=hand, wardrobe=wardrobe, room=room, secs=n0, action=action)
            except pi.NoChrome as e:
                return {"error": str(e), "fix": "pass screens=[flat PNGs] instead of screen_html"}
            cost, billing = prices.clip_credits(pw.MODEL, pw.RESOLUTION, n0, pad_ref_video=False)
            rr = _render_clip(member, h, s, clip_id, r["prompt"], pw.MODEL, n0, pw.RESOLUTION, "9:16",
                              [x["path"] for x in r["refs"]], None, None, 0, "", False, dry_run, reroll, "", 0,
                              {"audio": False})
            spent = rr.pop("_spent", 0)
            out = {**r, "model": pw.MODEL, "resolution": pw.RESOLUTION, "render": rr, "rules": PHONE_WAN_RULES,
                   "estimate": {"credits": cost, "usd": round(cost * prices.CREDIT_USD, 2), "billing": billing},
                   "why": "Wan renders the phone, her hand and the real screen together from flat screen references "
                          "(no green screen, no keying): it reads real and the text stays readable",
                   "next": ([f"LOOK at every screen PNG first (text, names, photo right?), then dry_run=false (one "
                             f"paid {n0} s take: {cost} cr)"] if rr.get("dry_run") else
                            [f"task_status task_id={rr.get('submitted') or rr.get('task_id')}, then frames on it and "
                             "read the screen text frame by frame against screen_elements",
                             "text garbled twice? fallback: phone_composite with a green-screen take"])}
            if spent:
                out["_spent"] = spent
            if "error" in rr:
                out.update(error=rr["error"], reason=rr.get("reason"))
            return out
        md = str(mode or "r2v").strip().lower()
        if md not in pw.MODES:
            raise ValueError("mode must be r2v (two refs, the default) | i2v (the composite as first frame: the "
                             "fallback when r2v garbles the screen text)")
        lim = prices.KIE_VIDEO[pw.MODEL]
        n = pw.check_secs(secs, lim["min_s"])
        prov = str(image_provider or "hermes").strip().lower()
        if prov not in PROVIDERS:
            raise ValueError(f"image_provider must be one of {', '.join(PROVIDERS)}")
        if str(out_dir or "").strip():
            d = pathlib.Path(out_dir).expanduser()
        elif str(project_dir or "").strip():
            d = pathlib.Path(project_dir).expanduser() / "ads" / s / "phone_wan"
        else:
            d = db.data_dir() / "phone_wan" / s
        page = pi.build_page(packs_mod._dir(pack) if pack else None,
                             str(_file(template_path, "template_path")) if template_path else None,
                             brand=brand, product=product, text=text, field_label=field_label, options=options,
                             photo=str(_file(photo, "photo")) if photo else "", price=price, badge=badge, note=note,
                             sub=sub, button=button, qty=int(qty) if int(qty or 1) > 1 else None)
        if not page.get("product") and not page.get("brand") and not screen_elements:
            raise ValueError("pass the page: pack=<id> (or brand + product), and text = what she types; the prompt "
                             "names every element of that page")
        still_refs = _urls("room_ref", [room_ref]) + _urls("face_ref", [face_ref])
        try:
            r = pw.build(d, page, name=name, hand=hand, wardrobe=wardrobe, room=room, room_ref=room_ref,
                         face_ref=(_urls("face_ref", [face_ref]) or [""])[0], time_of_day=time_of_day,
                         green=str(_file(green_still, "green_still")) if green_still else None, corners=corners,
                         screen=str(_file(screen, "screen")) if screen else None,
                         cart_screen_png=str(_file(cart_screen, "cart_screen")) if cart_screen else None,
                         cart=bool(cart), qty=qty, secs=n, mode=md, action=action, elements=screen_elements,
                         scene=str(_file(scene, "scene")) if scene else "")
        except pi.NoChrome as e:
            return {"error": str(e), "fix": "pass screen=<a 390x844 screenshot of the real product page, final state> "
                    "(and cart_screen= for cart=true); never a made-up screen"}
        cost, billing = prices.clip_credits(pw.MODEL, pw.RESOLUTION, n, pad_ref_video=False)
        mi = {"provider": prov, "prompt": r["still_prompt"], "image_urls": still_refs, "aspect_ratio": "9:16",
              "slug": s, "ref_id": "phone-hand-green", **({"project_dir": project_dir} if project_dir else {})}
        out = {"dir": r["dir"], "mode": md, "model": pw.MODEL, "resolution": pw.RESOLUTION, "seconds": n,
               "screen": r["screen"], "cart_screen": r["cart_screen"], "screen_elements": r["screen_elements"],
               "still": {"prompt": r["still_prompt"], "attach": still_refs, "aspect_ratio": "9:16",
                         "save_to": r["green_still"], "make_image": mi,
                         "why": "the character's OWN hand (sleeve, nails, rings from the wardrobe) in the scene's room; "
                                "the screen stays solid green so the real page goes in, never an AI screen"},
               "composite": r["composite"], "in_hand": r["in_hand"], "refs": r["refs"], "first_frame": r["first_frame"],
               "prompt": r["prompt"], "prompt_path": r["prompt_path"], "request": r["request"],
               "request_path": r["request_path"], "notes": r["notes"], "rules": PHONE_WAN_RULES,
               "estimate": {"credits": cost, "usd": round(cost * prices.CREDIT_USD, 2), "billing": billing,
                            "note": "inside the ad's Stop 1 budget (estimate counts a [phone in-hand] beat as this "
                                    "Wan take)"},
               "fallback": ("the old green-screen path still works if Wan fails twice: build_phone_hold_prompt -> "
                            "render_clip -> phone_composite (it reads more 2D: keep it short)")}
        if not r.get("ready"):
            ok, reason = db.check(member, s, cost)
            out.update(ready=False, dry_run=True, budget_ok=ok, budget_reason=reason)
            nxt = [f"make the start-frame still: make_image {json.dumps({k: v for k, v in mi.items() if k != 'prompt'})} "
                   "with still.prompt (look at it: her hand, the room, phone big, the WHOLE screen solid green and "
                   "uncovered)", f"save it to {r['green_still']} (or pass green_still=<path>)",
                   "call build_phone_wan again with the same arguments: it composites the real screen in and renders "
                   "(dry_run first)"]
            out["next"] = nxt
            if not _dry(dry_run):
                return {**out, "error": "refused", "dry_run": False,
                        "reason": f"no green-screen start frame yet ({r['green_still']}): nothing was sent"}
            return out
        imgs = [x["path"] for x in r["refs"]] if md == "r2v" else None
        rr = _render_clip(member, h, s, clip_id, r["prompt"], pw.MODEL, n, pw.RESOLUTION, "9:16", imgs, None, None, 0,
                          r["first_frame"] or "", False, dry_run, reroll, "", 0, {"audio": False})
        spent = rr.pop("_spent", 0)
        out.update(ready=True, render=rr, dry_run=bool(rr.get("dry_run")))
        if spent:
            out["_spent"] = spent
        if "error" in rr:
            out.update(error=rr["error"], reason=rr.get("reason"))
            return out
        if rr.get("dry_run"):
            out["next"] = [f"open {r['in_hand'] or r['screen']} and look (screen sharp and right); then call again "
                           f"with dry_run=false (one paid {n} s take: {cost} cr)"]
        else:
            tid = rr.get("submitted") or rr.get("task_id")
            out["next"] = [f"task_status task_id={tid}, then download it to {pathlib.Path(r['dir']) / 'phone-wan.mp4'}",
                           "frames on it and check the screen text frame by frame against screen_elements (name "
                           "spelled right, nothing invented, no price unless real)",
                           "text garbled twice? fallback: make the green still (still.prompt), then build_phone_wan "
                           "mode=i2v green_still=<it> reroll=true (the composite becomes the first frame)",
                           "in the EDL: its own mute clip or a cover, <= 5 s; plain lanczos scale only, never AI-upscale"]
        return out
    return await _call(ctx, "build_phone_wan", fn)


async def amazon_reviews(ctx: Context, url: str = "", action: str = "pull", project_dir: str = "", out: str = "",
                         max_pages: int = 10, port: int = 9333) -> dict[str, Any]:
    def fn(member, h):
        from .engine import amazon as amz
        act = (action or "pull").strip().lower()
        dom = amz.domain(url)
        if act == "signin":
            r = amz.open_signin(port, dom, url=amz.signin_url(dom, url if str(url).startswith("http") else ""))
            r["say_to_member"] = ("A Chrome window just opened on this computer at Amazon's sign-in page (it uses its "
                                  "own profile, separate from your normal browser). Sign in there, including any 2FA "
                                  "code, leave the window open and tell me when you're done.")
            r["remote_note"] = ("the window is on the computer running drama-studio; if the member works remotely "
                                "(e.g. Screen Sharing from a laptop) they see it in that remote session")
            r["next"] = f"after they say done: amazon_reviews action=pull url={url or '<product url>'} project_dir=<project>"
            return r
        if act == "status":
            dv = amz.devtools(port)
            if not dv:
                return {"window": False, "next": "amazon_reviews action=signin url=<product>"}
            if not url:
                return {"window": True, "browser": dv.get("Browser")}
            pg = amz.connect(port)
            try:
                ok, d = amz.signed_in(pg, amz.asin(url), dom)
            finally:
                pg.close()
            return {"window": True, "signed_in": ok, "reviews_visible": len((d or {}).get("revs") or []),
                    "next": "amazon_reviews action=pull" if ok else "ask the member to sign in in that window"}
        if act != "pull":
            raise ValueError("action must be signin | pull | status")
        a = amz.asin(url)
        if not amz.devtools(port):
            return {"error": "no drama-studio Chrome window open", "next": f"amazon_reviews action=signin url={url}, "
                    "ask the member to sign in there, then pull again"}
        if out:
            dest = pathlib.Path(out).expanduser()
        elif project_dir:
            dest = pathlib.Path(project_dir).expanduser() / "research" / "amazon_reviews.json"
        else:
            dest = db.data_dir() / "research" / f"amazon_{a}.json"
        try:
            r = amz.pull(a, dest, max_pages=max(1, min(int(max_pages or 10), 40)), dom=dom, port=port)
        except amz.AmazonError as e:
            if "not signed in" in str(e):
                return {"error": "not signed in", "reason": str(e), "next": f"amazon_reviews action=signin url={url}"}
            raise
        r["log"] = r["log"][-12:]
        r["next"] = (f"research_product product=<name> url={url} reviews_path={r['out']}"
                     + (f" project_dir={project_dir}" if project_dir else "")
                     + ": it reads every review from the file (don't paste them into the chat)")
        return r
    return await _call(ctx, "amazon_reviews", fn)


async def deflash(ctx: Context, video: str, out: str = "", report_only: bool = False) -> dict[str, Any]:
    def fn(member, h):
        src = _file(video, "video")
        r = _prod_mod("deflash").fix(src, _out(out, src.with_name(src.stem + "-deflash" + src.suffix)), report_only)
        r["next"] = ("frames video=<out> cuts=true to see the fixed cuts" if r["fixed"] else
                     "no stray frames: nothing to fix")
        return r
    return await _call(ctx, "deflash", fn)


async def voice_clip(ctx: Context, video: str, out: str, words_path: str = "", text: str = "",
                     within: list[list[float]] | None = None, min_s: float = 6.0, max_s: float = 9.0,
                     denoise: bool = False, concat: bool | None = None) -> dict[str, Any]:
    def fn(member, h):
        src = _file(video, "video")
        r = _prod_mod("voice_clip").extract(src, pathlib.Path(out).expanduser(),
                                            words_path=str(_file(words_path, "words_path")) if words_path else None,
                                            text=text or None, within=within, min_s=min_s, max_s=max_s, denoise=denoise,
                                            concat=concat)
        r["next"] = ("listen to it once (one speaker, calm, no clipped words); then pass it as the same audio ref slot "
                     "in every take of this character (build_video_prompt / render_clip audio refs)")
        return r
    return await _call(ctx, "voice_clip", fn)


def _el_missing():
    return _missing("elevenlabs") + (" ElevenLabs is optional: the default VO take (build_vo_prompt) needs no extra "
                                     "account.")


async def voice_clone(ctx: Context, name: str, audio_paths: list[str], project_dir: str = "", description: str = "",
                      remove_background_noise: bool = False, dry_run: bool = True, member_confirmed: bool = False,
                      reclone: bool = False) -> dict[str, Any]:
    from . import voiceover as vo_mod
    return await _call(ctx, "voice_clone", lambda m, h: vo_mod.clone(
        (h.get("x-elevenlabs-key") or "").strip(), _el_missing(), name, audio_paths, project_dir, description,
        remove_background_noise, dry_run, member_confirmed, reclone))


async def voiceover(ctx: Context, provider: str = "wan", name: str = "", voice_id: str = "", text: str = "",
                    take: str = "", out: str = "", project_dir: str = "", speed: float = 0.82, model_id: str = "",
                    language_code: str = "en", output_format: str = "mp3_44100_128",
                    remove_background_noise: bool = False, swap: bool = True, dry_run: bool = True,
                    member_confirmed: bool = False) -> dict[str, Any]:
    from . import voiceover as vo_mod
    return await _call(ctx, "voiceover", lambda m, h: vo_mod.voiceover(
        (h.get("x-elevenlabs-key") or "").strip(), _el_missing(), provider, name, voice_id, text, take, out,
        project_dir, speed, model_id, language_code, output_format, remove_background_noise, swap, dry_run,
        member_confirmed))


async def roomtone(ctx: Context, video: str, out: str = "", tone_from: str = "", words_path: str = "",
                   tone_only_secs: float = 0) -> dict[str, Any]:
    def fn(member, h):
        src = _file(video, "video")
        rt = _prod_mod("roomtone")
        wp = str(_file(words_path, "words_path")) if words_path else None
        if tone_only_secs:
            return rt.make(str(_file(tone_from, "tone_from")) if tone_from else src,
                           _out(out, src.with_name(src.stem + "-roomtone.wav")), tone_only_secs, wp)
        return rt.fill(src, _out(out, src.with_name(src.stem + "-tone" + src.suffix)), wp,
                       str(_file(tone_from, "tone_from")) if tone_from else None)
    return await _call(ctx, "roomtone", fn)


async def hook_check(ctx: Context, videos: list[str], secs: list[float] | None = None,
                     max_bits: float = 40.0) -> dict[str, Any]:
    def fn(member, h):
        if not videos or len(videos) < 2:
            raise ValueError("pass videos=[2 or more hook variations] (local paths)")
        return _prod_mod("hook_check").check([str(_file(v, "video")) for v in videos], secs or None, max_bits)
    return await _call(ctx, "hook_check", fn)


async def final_check(ctx: Context, video: str, cues_path: str = "", caption_y: float | None = None,
                      edit: str = "", script_path: str = "", words_path: str = "", brand: str = "",
                      project_dir: str = "") -> dict[str, Any]:
    def fn(member, h):
        b = (brand or "").strip()
        if not b:   # the member's brand from STYLE.md, so a misheard brand is checked without asking
            st = _style(member, project_dir)
            b = style_mod.defaults(st).get("brand", "") if st else ""
        r = _prod_mod("final_check").check(_file(video, "video"), str(_file(cues_path, "cues_path")) if cues_path else None,
                                           caption_y, str(_file(edit, "edit")) if edit else None,
                                           script=str(_file(script_path, "script_path")) if script_path else None,
                                           words=str(_file(words_path, "words_path")) if words_path else None,
                                           brand=b or None)
        r["next"] = ("fix every FAIL (deflash / roomtone / re-mix loudness), look at every WARN, then the eye review "
                     "(drama://guide/review) before posting" if r["verdict"] != "PASS" else
                     "numbers are clean: do the eye review (drama://guide/review) and post")
        r["deliver"] = _deliver(r["video"])
        return r
    return await _call(ctx, "final_check", fn)


def _deliver(path):
    """Where the final is and how the member gets it: the file lives on the computer running drama-studio, which is
    not always the one they watch on (remote / Screen Sharing from a laptop)."""
    p = str(pathlib.Path(path).resolve())
    import sys as _sys
    reveal = (f"open -R '{p}'" if _sys.platform == "darwin" else f"explorer /select,\"{p}\"" if _sys.platform == "win32"
              else f"xdg-open '{pathlib.Path(p).parent}'")
    return {"path": p, "reveal": reveal,
            "say": ("Give the member this full path and offer to reveal it (`reveal`). The file is on THIS computer: "
                    "if they watch on another one (working remotely, a laptop), ask once and copy it where they can "
                    "open it: iCloud Drive (~/Library/Mobile Documents/com~apple~CloudDocs/), AirDrop, or a shared "
                    "folder. Keep the same versioned name (final_v2.mp4) so they always know which one is newest.")}


LOCAL_TOOLS = [
    (amazon_reviews, "Full Amazon reviews from the member's OWN signed-in browser (free, local, no keys). Amazon "
                     "shows full reviews only when signed in, so do this BEFORE research_product on an Amazon "
                     "product: action=signin url=<product> opens a real VISIBLE Chrome window on this computer (its "
                     "own profile + a local DevTools port; a headless/agent browser can't be seen, so never just "
                     "'open a tab') at Amazon's sign-in page; the member signs in there themselves (password + 2FA: "
                     "never type or ask for them) and says done; the profile remembers it next time. action=pull "
                     "url=<product> project_dir=<project> reads every star level x (recent, helpful), clicking "
                     "'Show more' up to max_pages each at a person's pace, de-duplicated, into "
                     "<project>/research/amazon_reviews.json (written after every page); a sign-in wall stops it "
                     "with 'not signed in'. action=status: window open / signed in. Then research_product "
                     "reviews_path=<that file>. Never touches the cart or the account."),
    (words, "Timing of what is said in a clip or cut (local path), to decide in/out points and time captions. "
            "engine=auto uses faster-whisper word times ({w, s, e}) when it is installed, else ffmpeg silencedetect "
            "speech spans + silences. Writes <video>.words.json or <video>.speech.json and returns the path. Free."),
    (frames, "PNG stills for YOU to open and look at (local paths): times=[s, ...] on any video; cuts=true on a video "
             "made by `cut` = last frame before + first frame after every cut + a frame strip around it; edl_path = "
             "the in and out frame of every clip in an EDL, from the source takes, before you cut. Returns absolute "
             "file paths. Needs ffmpeg. Free."),
    (cut, "Sync-safe cut of your clips from an edl.json (local paths; src paths relative to the EDL): one ffmpeg graph, "
          "video and audio trimmed together, -14 LUFS. Per clip `cover` lays an insert's picture (e.g. phone_insert) "
          "over the clip while its audio keeps playing; per clip `audio` {src, in} plays another file's sound under "
          "the clip's picture (a VO take's narration over other footage); top-level `vo` [{src, at, duck_db}] lays "
          "a narration track over the cut with the takes ducked under it (duck_db default -17: duck the background, "
          "never filter or denoise it). Each clip's speech is levelled toward the median clip (max +-6 dB; EDL "
          "\"level\": false or per clip \"gain_db\" to override) so lines match. protect_words=true (default): with each take's words.json (words tool) an in/out that lands "
          "inside a word, or less than 0.25 s after the last word, is moved to the word's edge from the take's own "
          "audio (never into the next word or past the take's end; per clip keep_in/keep_out locks an edge); a take "
          "that ends ON its last word is listed in tail_short (never pad it with a frozen frame over silence). "
          "Then deflash=true replaces 1-3 frame stray flashes at cuts "
          "and roomtone=true fills dead digital-silence gaps with the takes' own room tone (each only when found). "
          "Writes clean.mp4 (or out) + a timeline log for sync_check. Template: drama://templates/edl. Needs ffmpeg. "
          "Free."),
    (sync_check, "Lip-sync check of a cut made by `cut` (reads <video>.log.json): PASS = every clip within +-1 frame "
                 "(0.00 ideal). Needs ffmpeg. Free."),
    (music, "Mix a music bed under a cut (local paths), BEFORE captions; dialogue always wins. Pick a preset or bring "
            "your own track: preset=<id> (list_music) or music_path=<file>; with neither, the Music line of your "
            "STYLE.md is used. payoff_at=<seconds in the video>: start_at is chosen so the track's swell lands there "
            "(measured on your own track too). Level: by default the bed is measured and set ~18 dB under the dialogue "
            "(after the duck; 10 dB under was far too loud in real ads); a quiet bed under the whole story is fine. "
            "level_db=<n> sets it yourself (bed loudness relative to the dialogue, no correction); duck=true pulls "
            "it a little further under every line (sidechain on the dialogue). One cue per story section works best; "
            "leave the reveal silent with sections. "
            "fade_in/fade_out (1.5 s, or the preset's), start_at (seconds into the song; default the preset's), loops "
            "a short song, trims to the video, "
            "sections=[[start, end], ...] for music only in montage stretches. Video stream copied, final -14 LUFS. "
            "Returns out + measured music vs dialogue loudness. Own tracks: only music you have the rights to. "
            "A custom bed from make_music works the same way (music_path=<picked take> start_at=<its start_at>). "
            "sfx=[{path, at, level_db?}] lays sound effects (make_sfx or your own files) into the same mix at those "
            "seconds, just under the voices (sfx_level_db, default -3) and pulled further down while someone talks; "
            "the bed ducks under them too. Needs ffmpeg. Free."),
    (sfx, "Lay short sound effects into a cut at timestamps (local paths): sfx=[{path, at, level_db?, max_s?}] with "
          "at = seconds in the cut. Each effect is set relative to the dialogue (level_db, default -3 = just under the "
          "voices), trimmed to max_s (4 s) with a short fade, and duck=true pulls it further down while someone is "
          "talking so a slam never covers a line. Video copied, final -14 LUFS. Use make_sfx to generate effects, or "
          "your own files. To add music too, pass the same list to music sfx=... instead (one mix). Needs ffmpeg. "
          "Free."),
    (captions, "Burn caption cues into a video at 1080 by 1920 (local paths), posting size (~30 MB/min). cues: "
               "[{at, end, text}] from caption_cues, or cues_path to a saved cues.json ({cues: [...]} or a plain list). "
               "Before burning, each cue's text is forced-aligned to the audio so it appears on the frame its first "
               "word is spoken (align_audio=<the cut before music> is best, else the video's own audio) and snapped "
               "to the frame grid; needs the optional aligner (pip install 'drama-studio[align]'), without it the "
               "times stay as given and `timing.note` says so; align=false skips it; report=true lists each cue's "
               "shift. The cues actually burned are saved as <out>.cues.json. Needs ffmpeg. Free."),
    (review_pack, "Frame-by-frame review pack of a video (local path): contact sheets per window + a reviewer "
                  "checklist; pass script_path / facts_path / words_path to include them. Returns the sheet paths: "
                  "open them and look. Needs ffmpeg. Free."),
    (phone_insert, "Phone ORDER insert, free, no AI. mode=flow (default): one continuous screen recording of a "
                   "real order: product page -> tap the option (options like 'Color: Gold') -> type `text` on the "
                   "keyboard -> quantity (qty) -> Add to cart -> cart drawer -> Checkout -> Place order -> Order "
                   "confirmed, with touch dots; ~7-8 s (secs rescales it, durations={step: s} per step). No price or "
                   "review count unless you pass them. Shown on a built-in phone mock, your green-screen hand still "
                   "(plate; corners or auto), or full_screen=true. For her own hand on the phone ([phone in-hand]) "
                   "use build_phone_wan (the default: Wan renders hand + phone + the real screen together). "
                   "mode=in_hand (fallback, reads more 2D): the same flow keyed onto a rendered take of the "
                   "character holding a green-screen phone (take=; without it you get the steps: "
                   "build_phone_hold_prompt -> render_clip -> this). mode=page: the old typing-only page (screens=[PNG] "
                   "skips Chrome). pack=<id> uses a brand pack's page (list_packs). Canvas from edl_path or w/h/fps. "
                   "Never let the video model show a phone screen: cut to this when the character orders."),
    (build_phone_wan, "THE phone-screen insert (the default for [phone in-hand] and ANY phone screen: a post with "
                      "comments popping in, a text thread, a notification): Wan 3.0 reference-to-video renders her "
                      "hand, the phone and the REAL screen together from SHARP FLAT screen references, so the text "
                      "reads and the screen sits in the room's light. NO green screen and no keying by default. "
                      "Product page: pack=<id> or brand/product/text/options... (headless Chrome renders the flat "
                      "page; cart=true adds the cart screen; or screen=<your PNG>). Any other screen: screens=[flat "
                      "PNG per state, in order] or screen_html=[html per state] (rendered 390x844 @3x), "
                      "screen_elements=[[the words on screen 1], [screen 2]...] and screen_names. scene=<a frame of "
                      "the neighbouring take> (or room_ref) keeps her sleeve, the room and the light; face_ref "
                      "optional. A PHONE_SCREEN paragraph names every word, 'Do not invent any other app', silent, "
                      "720p, <= 5 s (secs); writes prompt.txt + request.json and renders through render_clip (same "
                      "budget + ledger: ~16 cr/s, 5 s = 80 cr). dry_run defaults to true. Fallback only when the text "
                      "garbles twice: green_still=<a still of her hand holding a solid-green phone> (still.prompt) + "
                      "mode=i2v (the keyed composite as first frame), or build_phone_hold_prompt + phone_composite. "
                      "Never AI-upscale the insert; no price unless real."),
    (phone_composite, "Fallback for [phone in-hand] (build_phone_wan is the default). Lay a screen recording (phone_insert flow) into a take where the character holds a phone with "
                      "a solid green screen (build_phone_hold_prompt + render_clip): finds and tracks the screen "
                      "(or corners=[[x,y] tl, tr, br, bl]), ffmpeg chromakey limited to the screen, edge spill "
                      "removed, perspective warp, soft blur + glare to sit in the shot; keeps the take's audio. at = "
                      "seconds into the take where the recording starts. Errors clearly when no green screen is "
                      "found. Free."),
    (deflash, "Find and remove 1-3 frame stray flashes at cuts (frames that match neither the shot before nor after "
              "the cut; generated takes leave them and trims land on them). Replaces them with the neighbour frame; "
              "same length, audio copied untouched. report_only=true just lists them. `cut` runs it by default."),
    (voice_clip, "Cut a RAW 6-9 s voice reference (min_s down to 1.0; when no single calm line is long enough, short \
lines of the same speaker are joined with tiny gaps unless concat=false) for ONE character from a rendered take: contiguous calm lines "
                 "(loudness spread and level checked so it never picks shouting or crying), cut on word boundaries, "
                 "raw audio (no denoise: denoising generated dialogue made the hiss worse in A/B tests and a clone "
                 "copies the artifacts; denoise=true only if you really want it), loudness-normalised mono wav. words_path = the take's words.json (else faster-whisper "
                 "or speech spans); text = that character's line(s) from the script and/or within=[[s, e]] picks the "
                 "speaker. Bind the wav as the same voice slot in every take so the voice never drifts."),
    (voice_clone, "OPTIONAL ElevenLabs route (the member's own ElevenLabs account; the default VO take needs none). "
                  "Instant voice clone of ONE character from their RAW on-screen lines (voice_clip outputs, never a "
                  "denoised/cleaned copy: the clone copies the artifacts; calm lines, not crying; 30 s-2 min is "
                  "best). Saves the voice_id per character in "
                  "<project_dir>/voices/elevenlabs.json. Needs a paid ElevenLabs plan (Starter or higher) and a key "
                  "(drama-studio setup) with Voices read+write. Billed on their ElevenLabs plan, never Kie credits. "
                  "dry_run=true by default; live needs member_confirmed=true."),
    (voiceover, "Narration in a character's own voice. provider=wan (default): returns the VO-take steps (a [vo NAME] "
                "beat -> build_vo_prompt -> render_clip: Wan speaks it from the voice clip, no extra account). "
                "provider=elevenlabs (optional, the member's own account, voice_clone first): text= -> text to speech "
                "(eleven_turbo_v2_5, language_code en, speed 0.82 default, 0.7-1.2) saved as mp3/wav in the project, "
                "laid in the EDL top-level `vo` list over chosen segments (the takes and music duck under it); or "
                "take=<video> -> speech to speech (eleven_english_sts_v2): the take's spoken audio in the cloned "
                "voice, same timing so lip sync holds, swapped back onto the take (fixes a Wan close that came out "
                "in a different voice). Billed in characters / audio length on their ElevenLabs plan, never Kie "
                "credits; dry_run=true shows the character count, live needs member_confirmed=true."),
    (roomtone, "Fill dead digital-silence gaps (muted inserts, silent clips, hard cuts) with matched low room tone "
               "sampled from the takes' own quietest steady stretch (phase-randomised, so no creak or knock repeats). "
               "Video copied, same length. tone_only_secs=N writes just a room-tone wav. `cut` runs it by default."),
    (final_check, "One check before posting: size/9:16/fps, duration, loudness (-14 LUFS) + true peak, black and "
                  "frozen frames (>= 0.5 s; FAIL with a cut log unless the clip is a planned still; a frozen last frame padded "
                  "over silence to finish a line is never the fix), flash frames left "
                  "at cuts, audio dropouts, captions (cues_path: past the end; no minimum length; caption_y inside the "
                  "safe zone), sync_check summary when edit=<clean.mp4 from cut>. "
                  "With edit= and each take's words.json (words tool), or words_path: words cut off at a clip's in/out, a line "
                  "that ends right on the cut (sounds cut off), "
                  "dead air after a hard cut, a < 250 ms voice blip at a cut (FAIL), hiss-floor jumps between clips "
                  "(WARN), line loudness spread > 4 dB (WARN) and, with cues, caption starts vs the word onset "
                  "(FAIL > 250 ms, WARN > 120 ms). brand= (default: STYLE.md brand): the brand heard as often as the "
                  "script says it (WARN: listen for a misheard brand). Looking at the lens is never flagged. script_path=SCRIPT.md: script lines missing from the captions, lines/words not "
                  "heard (words_path= or the takes' words) and runtime vs what the lines need. Flagged items carry "
                  "the time on the video. Returns PASS/WARN/FAIL lines + a verdict. Still review by eye after."),
    (hook_check, "Near-duplicate check for hook variations, before uploading 2+ versions of one ad: compares the "
                 "videos' frames at secs (default 0.3, 1.0, 2.0 s) pairwise and flags pairs that open on "
                 "near-identical frames (ad platforms can group near-duplicate ads and serve them as one, so each "
                 "variation should open on a visibly different first frame: angle, who is in frame, setting). "
                 "Per pair: bits that differ out of 256 per frame (0 = same picture, ~128 = unrelated); mean <= "
                 "max_bits (40) = TOO SIMILAR. Needs ffmpeg. Free."),
    (download, "Save a rendered result URL (task_status / make_image) to a local file before it expires. Free."),
]


def enable_local_mode():
    """Switch to local stdio mode: single local user, keys from env, ledger in ~/.drama-studio, edit tools on."""
    if _MODE["local"]:
        return
    _MODE["local"] = True
    db.use_local_home()
    db.connect().close()
    mcp._lowlevel_server.instructions = LOCAL_INSTRUCTIONS
    for f, desc in LOCAL_TOOLS:
        mcp.tool(name=f.__name__, description=desc)(f)


def run_stdio():
    enable_local_mode()
    mcp.run("stdio")


# ---------------------------------------------------------------- resources

RESOURCES = {
    "drama://method": ("method.md", "The method: start-here guide, research to final, 3 member stops"),
    "drama://guide/research": ("research.md", "Research guide: product research -> competitor ads (scrape_ads or "
                               "paste) -> break down the top 3-5 -> stories -> digest -> idea cards -> member review "
                               "-> script -> originality_check"),
    "drama://guide/editing": ("editing.md", "Editing guide for the AI: watch the takes, decide every cut, write the "
                              "EDL, check sync and every cut frame, music, captions, final check, iterate"),
    "drama://guide/review": ("review.md", "Review guide for the AI: review the cut like a human editor (frame sheets, "
                             "transcript vs script, sync, loudness, AI-video failure checklist) -> timestamped "
                             "BLOCKER/MAJOR/MINOR fix list -> smallest fix -> v2"),
    "drama://playbook": ("playbook.md", "Playbook: what to make next (80/20, iteration grid, cheapest test, hooks)"),
    "drama://rules/concept-and-script": ("concept-and-script.md", "Concept and script rules, script-doctor pass, close"),
    "drama://rules/video-prompting": ("video-prompting.md", "Video prompting rules (takes, model choice, failure modes, refs)"),
    "drama://rules/production": ("production-rules.md", "Production rules (cut, sync, audio, captions, encoding, spend)"),
    "drama://templates/script": ("SCRIPT.md", "SCRIPT template in the engine format"),
    "drama://templates/facts": ("FACTS.md", "FACTS template (the only source of brand/product claims)"),
    "drama://templates/edl": ("edl.example.json", "Edit decision list example for the kit's cut"),
    "drama://examples/script": ("example-script.md", "Worked example script (fictional brand)"),
    "drama://examples/facts": ("example-FACTS.md", "FACTS for the example script (fictional brand)"),
}


def _register_resource(uri, fname, desc):
    mime = "application/json" if fname.endswith(".json") else "text/markdown"

    def read() -> str:
        return _read(CONTENT / fname)
    read.__name__ = "res_" + re.sub(r"\W+", "_", uri.split("://", 1)[1])
    mcp.resource(uri, name=uri.split("://", 1)[1], description=desc, mime_type=mime)(read)


for _u, (_f, _d) in RESOURCES.items():
    _register_resource(_u, _f, _d)


@mcp.resource("drama://story-engines", name="story-engines", description="12 generic drama engines: core conflict, "
              "who wants what, typical turn, how a product can drive the plot, hook idea types", mime_type="text/markdown")
def res_story_engines() -> str:
    return stories_mod.engines_md()


@mcp.resource("drama://kit/recipes", name="kit/recipes", description="Local kit install + exact ffmpeg recipes",
              mime_type="text/markdown")
def res_kit_recipes() -> str:
    return _read(KIT / "recipes.md")


@mcp.resource("drama://kit/files", name="kit/files", description="All local kit files as JSON {path: text}",
              mime_type="application/json")
def res_kit_files() -> str:
    return json.dumps(kit_files(), indent=1)


@mcp.resource("drama://kit/file/{name}", name="kit/file", description="One local kit file by name, e.g. cut.py",
              mime_type="text/plain")
def res_kit_file(name: str) -> str:
    p = KIT / "drama_kit" / name
    if not re.fullmatch(r"[a-z_]+\.py", name) or not p.is_file():
        raise ValueError(f"no kit file {name}")
    return _read(p)


# ---------------------------------------------------------------- prompts

@mcp.prompt(name="start_here", description="The drama-ad method: the whole workflow with the 3 member stops")
def prompt_start_here() -> str:
    return ("Follow this method to help me make my OWN drama-style ad with the drama-studio tools. Start by calling "
            "start_here, then go stage by stage and stop at each member stop.\n\n" + _read(CONTENT / "method.md"))


@mcp.prompt(name="research", description="Research first: buyer words -> real stories -> pick an engine -> break down "
            "3 reference ads -> remix plan, so the ad is your own story")
def prompt_research(product: str = "", project_dir: str = "") -> str:
    return (f"Run the research stage for {product or 'my product'} with the drama-studio tools"
            f"{(' in ' + project_dir) if project_dir else ''}. Follow this guide step by step, ask me one decision at a "
            "time (which story, which engine, which direction), and never copy a story or an ad: keep only the "
            "structure and pacing, everything else is mine.\n\n" + _read(CONTENT / "research.md")
            + "\n\n" + stories_mod.engines_md())


@mcp.prompt(name="remix_plan", description="Write a NEW story on a reference ad's structure: skeleton + 3 directions "
            "on 3 engines, then originality_check")
def prompt_remix_plan(breakdown_path: str = "", facts: str = "") -> str:
    return ("Call remix_plan with " + (f"breakdown_path={breakdown_path}" if breakdown_path else "the breakdown")
            + " and my FACTS. Show me the 3 directions as one-paragraph pitches (each a different engine, its own "
            "people, setting and evidence object) and ask me to pick one. Then write SCRIPT.md on the skeleton "
            "(drama://templates/script), run originality_check against the reference transcript until the verdict is "
            "original, then script_check with reference_path. Keep only the structure and pacing of the reference."
            "\n\nRules:\n- " + "\n- ".join(__import__("drama_studio.engine.breakdown", fromlist=["x"]).REMIX_RULES)
            + f"\n\n## FACTS\n{facts or '(read FACTS.md)'}")


@mcp.prompt(name="write_script", description="Write a drama ad script from your concept + FACTS, then lint it")
def prompt_write_script(concept: str, facts: str = "") -> str:
    return ("Write a drama ad script for this concept, in the engine format below. Mostly dialogue, lines of 2-8 words, "
            "one buyer, open on conflict, the product does a job in the story, close in the speaker's own voice with "
            "brand + offer + where to buy. Claim nothing that isn't in FACTS. Then call script_check with the script and "
            "FACTS, fix every FAIL, do one script-doctor pass, and show me the result.\n\n"
            f"## Concept\n{concept}\n\n## FACTS\n{facts or '(ask me for FACTS first: template drama://templates/facts)'}\n\n"
            f"## Format\n{_read(CONTENT / 'SCRIPT.md')}\n\n## Rules\n{_read(CONTENT / 'concept-and-script.md')}")


@mcp.prompt(name="stop1_approval", description="Run Stop 1: estimate, show every line + one budget, ask once")
def prompt_stop1(script: str, slug: str = "") -> str:
    return ("Run STOP 1 for this script: call estimate (slug " + (slug or "from the title") + "), show me stop1_md "
            "(every spoken line + the budget table), then ask me ONE question: approve these lines and this budget / "
            "change lines first / lower budget / stop. Only after I approve, call budget action=approve with "
            "member_confirmed=true. Never render before that.\n\n## Script\n" + script)


@mcp.prompt(name="edit_video", description="Edit the ad yourself like a human editor: takes -> EDL -> cut -> checks "
            "-> captions -> final")
def prompt_edit_video(slug: str = "", project_dir: str = "") -> str:
    where = f"ads/{slug}/" if slug else "ads/<slug>/"
    if project_dir:
        where = f"{project_dir.rstrip('/')}/{where}"
    return (f"Edit my ad in {where} yourself, the way a human editor would: you watch and read the material and make "
            "every creative decision; the drama-studio tools (words, review_pack, frames, cut, sync_check, music, sfx, "
            "captions) "
            "do the precise parts. Open and look at every frame sheet and PNG they return. Follow this guide step by "
            "step, write edit/edl.json with a one-line reason per cut, and finish with the final check list. When "
            "something looks off, make a v2 and tell me what changed. For music, a free preset is the default; only "
            "make a custom bed or sound effects (make_music / make_sfx) when they are in my approved budget, and "
            "write the music description yourself from the story.\n\n" + _read(CONTENT / "editing.md"))


@mcp.prompt(name="review_video", description="Review the cut (or the pilot) yourself like a human editor: sheets, "
            "transcript vs script, sync, loudness, failure checklist -> timestamped BLOCKER/MAJOR/MINOR fix list -> fix "
            "-> v2")
def prompt_review_video(slug: str = "", video: str = "", project_dir: str = "") -> str:
    where = f"ads/{slug}/" if slug else "ads/<slug>/"
    if project_dir:
        where = f"{project_dir.rstrip('/')}/{where}"
    what = video or f"{where}edit/clean.mp4 (or out/final.mp4, or the pilot clip)"
    return (f"Review {what} yourself, the way a senior human editor would, then fix it. The script is "
            f"{where}SCRIPT.md. Use the drama-studio tools (review_pack, frames, words, sync_check, cut) for the "
            "precise parts and OPEN every sheet and PNG they return. If you can run subagents, give 2-3 reviewers "
            "separate sheets in parallel and merge their lists. Follow this guide step by step and finish with the "
            "timestamped BLOCKER/MAJOR/MINOR fix list, the fixes you made, and what I should listen for when I "
            "watch it.\n\n" + _read(CONTENT / "review.md"))


@mcp.prompt(name="brand_pack", description="Set me up with a brand pack (e.g. tulas): load it, interview me only for "
            "what's left, then research")
def prompt_brand_pack(pack: str, project_dir: str = "") -> str:
    ids = packs_mod.ids()
    return (f"Set me up with the {pack} brand pack with the drama-studio tools. 1) Call use_pack pack={pack}"
            + (f" project_dir={project_dir}" if project_dir else " (ask me for my project folder first if you run "
               "locally and don't know it)")
            + ". Tell me in a few lines what it loaded: product facts, offer, brand rules, pronunciation, product "
            "photos. 2) Run the style interview (my_style action=questions) ONLY for the sections use_pack lists as "
            "still_empty, one question at a time; skip everything the pack filled; save with my_style action=update. "
            "3) Then go to the research stage (start_here stage=research): the pack is the product, the story is mine, "
            "so find real stories and pick my own engine. Follow the pack's RULES.md in every script."
            + (f"\n\nPacks available: {', '.join(ids)}." if ids else ""))


@mcp.prompt(name="video_prompt_rules", description="The video prompting rules to apply when writing take prompts")
def prompt_video_rules() -> str:
    return "Apply these rules to every take prompt (build_video_prompt does most of it):\n\n" + _read(CONTENT / "video-prompting.md")


# ---------------------------------------------------------------- HTTP routes + auth

@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request):
    return JSONResponse({"ok": True, "name": "drama-studio", "version": VERSION})


@mcp.custom_route("/assets/pad-2s.mp4", methods=["GET", "HEAD"])
async def pad_asset(request: Request):
    """Neutral 2 s gray clip, attached as a reference video for the lower with-video billing rate. Public, no data."""
    return FileResponse(ASSETS / "pad-2s.mp4", media_type="video/mp4")


@mcp.custom_route("/music/{name}", methods=["GET", "HEAD"])
async def music_file(request: Request):
    """Bundled preset tracks (public, same files as the package)."""
    name = request.path_params.get("name", "")
    files = {f"{p['id']}.mp3": p["path"] for p in _music_mod().presets()}
    if name not in files:
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(files[name], media_type="audio/mpeg", headers={"Cache-Control": "public, max-age=86400"})


@mcp.custom_route("/packs/{pid}/photos/{name}", methods=["GET", "HEAD"])
async def pack_photo(request: Request):
    """Brand pack product photos (public, same files as the package; only files listed in pack.json)."""
    p = packs_mod.photo_path(request.path_params.get("pid", ""), request.path_params.get("name", ""))
    if not p:
        return JSONResponse({"error": "not found"}, status_code=404)
    mime = "image/png" if p.suffix == ".png" else "image/webp" if p.suffix == ".webp" else "image/jpeg"
    return FileResponse(p, media_type=mime, headers={"Cache-Control": "public, max-age=86400",
                                                     "X-Content-Type-Options": "nosniff"})


_MAGIC = ((b"\x89PNG", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"RIFF", "image/webp"))


@mcp.custom_route("/files/{name}", methods=["GET", "HEAD"])
async def hosted_file(request: Request):
    """Images made by make_image (openai). Public by design so render providers can fetch them as refs:
    unguessable uuid names, deleted after 48 h, no listing."""
    p = images.file_path(request.path_params.get("name", ""))
    if not p:
        return JSONResponse({"error": "not found"}, status_code=404)
    head = p.open("rb").read(12)
    mime = next((m for sig, m in _MAGIC if head.startswith(sig)), "image/png")
    return FileResponse(p, media_type=mime, headers={"Cache-Control": "public, max-age=3600",
                                                     "X-Content-Type-Options": "nosniff"})


class AuthMiddleware:
    """Every /mcp request needs a valid, unrevoked member key, else 401 before the MCP layer sees it."""

    def __init__(self, app, prefix="/mcp"):
        self.app, self.prefix = app, prefix

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith(self.prefix) and scope.get("method") != "OPTIONS":
            h = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
            key = _bearer(h)
            member = await anyio.to_thread.run_sync(db.member_for_key, key) if key else None
            if not member:
                resp = JSONResponse({"error": "unauthorized", "detail": "send Authorization: Bearer <member key> "
                                     "(unknown or revoked keys are rejected)"}, status_code=401,
                                    headers={"WWW-Authenticate": 'Bearer realm="drama-studio"'})
                await resp(scope, receive, send)
                return
        await self.app(scope, receive, send)


def build_app():
    from mcp.server.transport_security import TransportSecuritySettings
    hosts = [x.strip() for x in os.environ.get("ALLOWED_HOSTS", "").split(",") if x.strip()]
    sec = TransportSecuritySettings(enable_dns_rebinding_protection=bool(hosts), allowed_hosts=hosts,
                                    allowed_origins=[f"https://{x}" for x in hosts])
    app = mcp.streamable_http_app(streamable_http_path="/mcp", stateless_http=True, transport_security=sec,
                                  host="0.0.0.0")
    db.connect().close()  # create the schema at boot
    images.cleanup()      # drop hosted images older than 48 h
    return AuthMiddleware(app)


# Research v2 tools (scrape_ads, competitors, research_digest, import_results, generate_ideas, save_ideas, review_ideas)
from . import research_v2  # noqa: E402,F401  (registers its tools on `mcp`)
