"""drama-studio: hosted MCP server (streamable HTTP at /mcp) that teaches the drama-ad method and gives members
production tools. Members bring their own provider keys per request (headers X-Kie-Key / X-Gemini-Key /
X-OpenAI-Key);
those keys are never stored, logged or echoed. Every request needs `Authorization: Bearer <member key>`.
"""
import json, os, pathlib, re
from typing import Any

import anyio
from mcp.server.mcpserver import Context, MCPServer
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response

from . import builders, db
from .engine import cues as cues_mod, estimate as est_mod, images, kie, prices, review, script_check as sc_mod
from .engine.gemini import Client as GeminiClient, GeminiError, models as gemini_models
from .engine.scriptfmt import parse_script

PKG = pathlib.Path(__file__).resolve().parent
CONTENT, KIT, ASSETS = PKG / "content", PKG / "kit", PKG / "assets"
VERSION = "0.1.0"
RES = ("480p", "720p", "1080p")


def _read(p):
    return pathlib.Path(p).read_text(encoding="utf-8")


INSTRUCTIONS = """drama-studio teaches the drama-ad method and gives production tools so the member builds their OWN ad.
Call `start_here` first (it returns the workflow and which tool to call next). Free tools: start_here, script_check,
estimate, budget, build_character_prompt, build_room_prompt, build_video_prompt, caption_cues, local_kit, task_status,
make_image provider=manual. Paid tools (member's own keys): make_image provider=kie|gemini|openai (X-Kie-Key /
X-Gemini-Key / X-OpenAI-Key), render_clip (X-Kie-Key), gemini_review (X-Gemini-Key). They default to dry_run=true and
refuse without a budget approved at Stop 1 (budget action=approve member_confirmed=true, only after the member said yes)
or over it. Media is URL-in/URL-out; editing runs on the member's machine with the local kit."""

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


SECRET_HEADERS = ("x-kie-key", "x-gemini-key", "x-openai-key")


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
    return out


def _urls(name, xs):
    xs = [str(x).strip() for x in (xs or []) if str(x).strip()]
    bad = [x for x in xs if not re.match(r"^https?://", x)]
    if bad:
        raise ValueError(f"{name} must be public http(s) URLs (local files: `python -m drama_kit upload <file>`): {bad[:2]}")
    return xs


def _dry(v):
    return v not in (False, "false", "False", 0)


# ---------------------------------------------------------------- method / start here

STAGES = [
    {"stage": "setup", "do": "Make the project folder (FACTS.md + ads/<slug>/), fill FACTS from drama://templates/facts, "
     "install the local kit once.", "tools": ["local_kit"], "member_stop": False},
    {"stage": "concept", "do": "Research a proven drama ad + buyer reviews; shortlist 3 concepts (keep the engine, change "
     "story/setting/evidence object); member picks one.", "tools": ["gemini_review mode=breakdown (optional, paid)"],
     "member_stop": False, "read": ["drama://playbook", "drama://rules/concept-and-script"]},
    {"stage": "script", "do": "Write SCRIPT.md in the engine format; script_check until no FAIL; one script-doctor pass; "
     "read it aloud.", "tools": ["script_check"], "member_stop": False,
     "read": ["drama://templates/script", "drama://examples/script"]},
    {"stage": "stop1", "do": "estimate -> show every spoken line + the budget -> member says yes -> budget approve "
     "member_confirmed=true.", "tools": ["estimate", "budget"], "member_stop": True},
    {"stage": "refs", "do": "Face lock -> full body -> sheet per character; one empty master per room; real product photos.",
     "tools": ["build_character_prompt", "build_room_prompt", "make_image", "task_status"], "member_stop": False,
     "read": ["drama://rules/video-prompting"]},
    {"stage": "pilot", "do": "Render the climax two-hander first; cut voice refs from it.",
     "tools": ["build_video_prompt", "render_clip", "task_status"], "member_stop": False},
    {"stage": "stop2", "do": "Member watches the pilot: render the rest / fix voices / fix faces / stop.", "tools": [],
     "member_stop": True},
    {"stage": "render", "do": "Submit the remaining takes, poll each task; re-roll BLOCKERs inside the budget.",
     "tools": ["build_video_prompt", "render_clip", "task_status", "budget"], "member_stop": False},
    {"stage": "edit", "do": "Write edl.json; kit cut -> clean.mp4; kit sync (every clip 0.00).",
     "tools": ["local_kit"], "member_stop": False, "read": ["drama://rules/production", "drama://kit/recipes"]},
    {"stage": "review", "do": "Kit review pack (frame sheets) + gemini_review mode=review on a public URL of the cut; fix "
     "every BLOCKER/MAJOR.", "tools": ["gemini_review"], "member_stop": False},
    {"stage": "captions", "do": "Word times (kit words) -> caption_cues -> kit burn at 1080 by 1920.",
     "tools": ["caption_cues", "local_kit"], "member_stop": False},
    {"stage": "final", "do": "Spot-check captions at 5+ timestamps, review pack on the final, budget status; send the "
     "final with spend vs budget (Stop 3).", "tools": ["budget"], "member_stop": True},
]


@mcp.tool(description="START HERE. Returns the drama-ad workflow (research -> concept -> script -> Stop 1 budget -> refs "
          "-> pilot -> Stop 2 -> render -> edit -> review -> captions -> final), the rules that matter, and which tool to "
          "call next. Pass `stage` (e.g. 'script', 'stop1', 'pilot') to get that stage plus the next one. Free.")
async def start_here(ctx: Context, stage: str = "") -> dict[str, Any]:
    def fn(member, h):
        names = [s["stage"] for s in STAGES]
        out = {"member": member, "workflow": " -> ".join(names),
               "keys": {"kie": bool((h.get("x-kie-key") or "").strip()), "gemini": bool((h.get("x-gemini-key") or "").strip()),
                        "openai": bool((h.get("x-openai-key") or "").strip())},
               "hard_rules": [
                   "You build your OWN ad from your own FACTS; claim nothing that is not in FACTS.",
                   "One budget per ad approved at Stop 1; paid tools default to dry_run=true and refuse without/over it.",
                   "Never paste API keys in chat: they go in your MCP client headers (X-Kie-Key, X-Gemini-Key, "
                   "optional X-OpenAI-Key).",
                   "Reference stills: make_image with provider kie, gemini, openai or manual (ChatGPT, Midjourney or "
                   "any image app, then a public URL).",
                   "Media is URL-in/URL-out; editing runs locally with the kit (local_kit)."],
               "resources": ["drama://method", "drama://playbook", "drama://rules/concept-and-script",
                             "drama://rules/video-prompting", "drama://rules/production", "drama://templates/script",
                             "drama://templates/facts", "drama://templates/edl", "drama://examples/script",
                             "drama://examples/facts", "drama://kit/recipes", "drama://kit/files"]}
        if stage:
            st = stage.strip().lower()
            if st not in names:
                raise ValueError(f"unknown stage '{stage}' (stages: {', '.join(names)})")
            i = names.index(st)
            out["current"] = STAGES[i]
            out["next"] = STAGES[i + 1] if i + 1 < len(STAGES) else {"stage": "done", "do": "Log what changed and check "
                                                                     "results at 7 and 14 days."}
        else:
            out["stages"] = STAGES
            out["method"] = _read(CONTENT / "method.md")
            out["next"] = STAGES[0]
        missing = [k for k, v in out["keys"].items() if not v]
        if missing:
            hdr = {"kie": "X-Kie-Key", "gemini": "X-Gemini-Key", "openai": "X-OpenAI-Key"}
            out["note"] = (f"no {' / '.join(missing)} key header: free tools (and make_image provider=manual) work; a "
                           f"paid tool needs its provider's header ({', '.join(hdr[k] for k in missing)}) in your MCP "
                           f"client config")
        return out
    return await _call(ctx, "start_here", fn)


# ---------------------------------------------------------------- script + Stop 1

@mcp.tool(description="Free lint of a drama ad script (engine format: `BEAT n: place [tags]`, `NAME: line`, plain action "
          "sentences, `VO:`, `On screen:`). Checks talk runs, non-events, long lines, narration, beat length, ad-sounding "
          "hook, close (brand + offer + where to buy), hard words. Pass your FACTS text so brand/offer checks work. "
          "Fix every FAIL before Stop 1.")
async def script_check(ctx: Context, script_text: str, facts_text: str = "") -> dict[str, Any]:
    def fn(member, h):
        r = sc_mod.check(script_text, facts_text)
        r["text"] = sc_mod.render_text("SCRIPT", r)
        r["next"] = ("fix every FAIL, then one script-doctor pass (drama://rules/concept-and-script), then estimate"
                     if r["fails"] else "script-doctor pass on the WARN lines, then estimate for Stop 1")
        return r
    return await _call(ctx, "script_check", fn)


@mcp.tool(description="STOP 1 estimate from a script, no network: takes per beat, model + seconds + credits per take, "
          "re-roll room, Gemini review, total credits + USD, and `stop1_md` (every spoken line + the table) to show the "
          "member. Ask the member to approve ONE budget, then call budget action=approve member_confirmed=true.")
async def estimate(ctx: Context, script_text: str, slug: str = "", resolution: str = "480p",
                   dialogue_model: str = "seedance-2.5", insert_model: str = "wan-3.0", close_model: str = "wan-3.0",
                   reroll_pct: float = 25, review_passes: int = 3, pad_ref_video: bool = True, upscale: bool = False,
                   max_take: int = 15, line_s: float = 2.8) -> dict[str, Any]:
    def fn(member, h):
        if resolution not in RES:
            raise ValueError(f"resolution must be one of {RES}")
        e = est_mod.estimate(script_text, resolution=resolution, dialogue_model=dialogue_model, insert_model=insert_model,
                             close_model=close_model, reroll_pct=reroll_pct, review_passes=review_passes,
                             pad_ref_video=pad_ref_video, upscale=upscale, max_take=max_take, line_s=line_s)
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
        lines += ["## Budget", "", "```", e["text"], "```", "",
                  f"Ask once: \"Approve these lines and a budget of {e['budget_credits']} credits (~${e['budget_usd']:.2f})?\" "
                  "Paid steps inside it run without asking."]
        e["stop1_md"] = "\n".join(lines)
        e["budget_status"] = db.budget_status(member, s)
        e["next"] = (f"show stop1_md; after the member's yes: budget action=approve slug={s} "
                     f"credits={e['budget_credits']} member_confirmed=true")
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

@mcp.tool(description="Build reference-image prompts for one character: face lock (gray background, flat light, real "
          "skin) -> full body -> 3-panel sheet with headless body panels. Returns prompts + which image model and refs "
          "to use. kind: face_lock | full_body | sheet | all. Free.")
async def build_character_prompt(ctx: Context, name: str, description: str, wardrobe: str = "", age: str = "",
                                 kind: str = "all", extra: str = "") -> dict[str, Any]:
    return await _call(ctx, "build_character_prompt",
                       lambda m, h: builders.character_prompts(name, description, wardrobe, age, kind, extra))


@mcp.tool(description="Build room reference prompts: one EMPTY master still (3/4 view, two walls, no sunbeams, no "
          "people; night = windows black) plus derived angles (e.g. ['reverse', 'close on the table']). Free.")
async def build_room_prompt(ctx: Context, room: str, time_of_day: str = "day", details: str = "",
                            angles: list[str] | None = None) -> dict[str, Any]:
    return await _call(ctx, "build_room_prompt",
                       lambda m, h: builders.room_prompts(room, time_of_day, details, angles if angles is not None else ["reverse"]))


@mcp.tool(description="Build a video take prompt from ONE script beat (paste the BEAT block) + character notes "
          "[{name, look, wardrobe, position, intention, voice_ref: bool}] + room. Applies the video-prompting rules "
          "(pacing and silent beats, positions, night windows, voice slots, selfie = camera is the phone, max ~4 shots "
          "per 15 s), picks model + duration, and lists what to attach. Free.")
async def build_video_prompt(ctx: Context, beat_text: str, characters: list[dict[str, Any]] | None = None,
                             room: str = "", time_of_day: str = "", is_close: bool = False, model: str = "",
                             duration: int = 0, shots: int = 0, selfie: bool = False, extra: str = "") -> dict[str, Any]:
    return await _call(ctx, "build_video_prompt", lambda m, h: builders.video_prompt(
        beat_text, characters, room, time_of_day, is_close, model or None, duration or None, shots or None, selfie, extra))


# ---------------------------------------------------------------- paid: Kie

def _settle(member, key, entry):
    st, urls, why = kie.parse_state(kie.record_info(key, entry["task_id"]))
    if st == "success" and urls:
        e = db.update(member, entry["id"], status="billed", result_url=urls[0])
    elif st == "fail":
        e = db.update(member, entry["id"], status="failed", credits=0, error=str(why)[:300])
    else:
        e = entry
    return st, urls, why, e


PROVIDERS = ("kie", "gemini", "openai", "manual")
KEY_HEADER = {"kie": "X-Kie-Key", "gemini": "X-Gemini-Key", "openai": "X-OpenAI-Key"}


def _manual_image(prompt, imgs, aspect_ratio):
    mj = f" --ar {aspect_ratio}" if re.fullmatch(r"\d+:\d+", str(aspect_ratio or "")) else ""
    steps = ["Open ChatGPT (image generation), Midjourney, the Gemini app or any image app you like.",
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


def _make_image(member, h, provider, slug, ref_id, prompt, model, image_urls, aspect_ratio, quality, dry_run, reroll):
    prov = str(provider or "kie").strip().lower()
    if prov not in PROVIDERS:
        raise ValueError(f"provider must be one of {', '.join(PROVIDERS)}")
    if not prompt.strip():
        raise ValueError("prompt is required (build one with build_character_prompt / build_room_prompt)")
    imgs = _urls("image_urls", image_urls)
    if prov == "manual":
        return _manual_image(prompt, imgs, aspect_ratio)
    if not slug or not ref_id:
        raise ValueError("slug and ref_id are required (one budget per ad)")
    clip = f"img:{ref_id}"
    key = (h.get(KEY_HEADER[prov].lower()) or "").strip()
    if prov == "kie":
        mk = prices.image_key(model or ("nano-banana-edit" if imgs else "nano-banana"))
        m = prices.KIE_IMAGE[mk]
        if m["refs"] and not imgs:
            raise ValueError(f"{mk} needs image_urls (reference images)")
        cost = m["credits"]
        plan = {"provider": "kie", "slug": db.slugify(slug), "ref_id": ref_id, "model": mk, "kie_model": m["api"],
                "aspect_ratio": aspect_ratio, "image_urls": imgs, "prompt_chars": len(prompt), "credits": cost,
                "usd": round(cost * prices.CREDIT_USD, 3)}
    else:
        mk = (model or "").strip() or (images.gemini_model() if prov == "gemini" else images.openai_model())
        q = str(quality or "medium").lower()
        usd, note = prices.image_usd(prov, mk, q, aspect_ratio, len(imgs))
        cost = prices.usd_to_credits(usd)
        plan = {"provider": prov, "slug": db.slugify(slug), "ref_id": ref_id, "model": mk, "aspect_ratio": aspect_ratio,
                "image_urls": imgs, "prompt_chars": len(prompt), "credits": cost, "est_usd": round(usd, 4),
                "billing": note}
        if prov == "openai":
            plan.update(quality=q, size=prices.openai_size(aspect_ratio),
                        endpoint="/v1/images/edits" if imgs else "/v1/images/generations")
    ok, reason = db.check(member, slug, cost)
    prior = db.find(member, slug, clip)
    if _dry(dry_run):
        return {"dry_run": True, "plan": plan, "budget_ok": ok, "budget_reason": reason, "key_present": bool(key),
                f"{prov}_key_present": bool(key), "already_rendered": bool(prior), "_provider": prov,
                "note": "No network call made. Set dry_run=false to render (only inside the approved budget)."}
    if not key:
        return {"error": "refused", "reason": f"missing {KEY_HEADER[prov]} header: add your own {prov} key to your MCP "
                "client config (or use provider=manual)", "plan": plan, "_provider": prov}
    if not ok:
        return {"error": "refused", "reason": reason, "plan": plan, "_provider": prov}
    if prior and not reroll:
        return {"error": "refused", "reason": f"{ref_id} already has a {prior[-1]['status']} render "
                f"({prior[-1]['task_id'] or prior[-1]['result_url'] or prior[-1]['id']}). Pass reroll=true to re-render.",
                "plan": plan, "_provider": prov}
    entry = db.reserve(member, slug, "image", cost, clip=clip, model=f"{prov}:{mk}", extra={"provider": prov})
    if prov == "kie":
        inp = {"prompt": prompt, "output_format": "png", "aspect_ratio": aspect_ratio}
        if imgs:
            inp["image_urls"] = imgs
        try:
            task_id = kie.create_task(key, prices.KIE_IMAGE[mk]["api"], inp)
        except Exception as e:  # noqa: BLE001 - nothing billed
            db.update(member, entry, status="failed", credits=0, error=_scrub(e, h)[:300])
            return {"error": "submit failed (not billed)", "reason": _scrub(e, h)[:400], "_provider": prov}
        db.update(member, entry, task_id=task_id)
        return {"ok": True, "provider": "kie", "submitted": task_id, "credits": cost, "_spent": cost, "_provider": prov,
                "next": f"task_status task_id={task_id}", "budget": db.budget_status(member, slug)}
    base = _base_url(h)
    try:
        if prov == "gemini":
            data, mime, used = images.gemini_image(key, prompt, imgs, aspect_ratio, mk)
        else:
            data, mime, used = images.openai_image(key, prompt, imgs, aspect_ratio, plan["quality"], mk)
    except Exception as e:  # noqa: BLE001 - treat as not billed
        db.update(member, entry, status="failed", credits=0, error=_scrub(e, h)[:300])
        return {"error": f"{prov} image failed (not billed)", "reason": _scrub(e, h)[:400], "_provider": prov}
    name = images.save(data)
    url = f"{base}/files/{name}" if base else f"/files/{name}"
    db.update(member, entry, status="billed", result_url=url, model=f"{prov}:{used}")
    return {"ok": True, "provider": prov, "model": used, "url": url, "credits_equiv": cost, "_spent": cost,
            "_provider": prov, "expires": "48 h after creation: download it now",
            "next": (f"download it: python -m drama_kit download '{url}' ads/{db.slugify(slug)}/refs/{ref_id}.png; "
                     "the URL also works as an image_urls reference for make_image and render_clip for 48 h"),
            "budget": db.budget_status(member, slug)}


@mcp.tool(description="Make ONE reference still (face lock, full body, sheet, room) with the generator you choose. "
          "provider: 'kie' (nano-banana / nano-banana-edit, X-Kie-Key; returns task_id, poll task_status), 'gemini' "
          "(Google image model, X-Gemini-Key), 'openai' (GPT image model, X-OpenAI-Key; quality low|medium|high), or "
          "'manual' (free, no network: returns the prompt + steps for ChatGPT, Midjourney or any image app). "
          "image_urls are public reference images. Gemini/OpenAI results come back as a public URL valid 48 h that "
          "works as a reference for later renders. Paid providers count against the ad budget, default dry_run=true "
          "and refuse without their key, without an approved budget or over it.")
async def make_image(ctx: Context, prompt: str, provider: str = "kie", slug: str = "", ref_id: str = "",
                     model: str = "", image_urls: list[str] | None = None, aspect_ratio: str = "9:16",
                     quality: str = "medium", dry_run: bool = True, reroll: bool = False) -> dict[str, Any]:
    return await _call(ctx, "make_image", lambda m, h: _make_image(
        m, h, provider, slug, ref_id, prompt, model, image_urls, aspect_ratio, quality, dry_run, reroll))


@mcp.tool(description="Same as make_image provider=kie (kept for older prompts): one reference still on Kie with YOUR "
          "key (X-Kie-Key). dry_run defaults to true; live returns task_id, then poll task_status.")
async def kie_image(ctx: Context, slug: str, ref_id: str, prompt: str, model: str = "nano-banana",
                    image_urls: list[str] | None = None, aspect_ratio: str = "9:16", dry_run: bool = True,
                    reroll: bool = False) -> dict[str, Any]:
    return await _call(ctx, "kie_image", lambda m, h: _make_image(
        m, h, "kie", slug, ref_id, prompt, model, image_urls, aspect_ratio, "medium", dry_run, reroll))


@mcp.tool(description="Render ONE video take on Kie with YOUR key (X-Kie-Key): seedance-2.5 for people talking to each "
          "other, wan-3.0 for inserts and the to-camera close, seedance-2-fast for cheap drafts. Refs are public URLs "
          "(image_urls, audio_urls, video_urls) or first_frame_url (exclusive). dry_run defaults to true (plan + cost, no "
          "network). Live renders refuse without an approved budget, over budget, or for a clip already rendered unless "
          "reroll=true. Returns task_id at once; poll task_status (pass task_id here to resume the same way).")
async def render_clip(ctx: Context, slug: str, clip_id: str, prompt: str = "", model: str = "seedance-2.5",
                      duration: int = 10, resolution: str = "480p", aspect_ratio: str = "9:16",
                      image_urls: list[str] | None = None, audio_urls: list[str] | None = None,
                      video_urls: list[str] | None = None, ref_video_seconds: float = 0, first_frame_url: str = "",
                      pad_ref_video: bool = True, dry_run: bool = True, reroll: bool = False,
                      task_id: str = "") -> dict[str, Any]:
    def fn(member, h):
        key = (h.get("x-kie-key") or "").strip()
        if task_id:
            return _task_status(member, h, task_id)
        if not slug or not clip_id:
            raise ValueError("slug and clip_id are required (one budget per ad)")
        if not prompt.strip():
            raise ValueError("prompt is required (build one with build_video_prompt)")
        mk = prices.model_key(model)
        m = prices.KIE_VIDEO[mk]
        res = resolution.lower()
        if res not in m["per_s"]:
            raise ValueError(f"{mk} has no {res} (have: {', '.join(m['per_s'])})")
        dur = int(duration)
        if not m["min_s"] <= dur <= m["max_s"]:
            raise ValueError(f"{mk} takes {m['min_s']}-{m['max_s']} s, got {dur}")
        imgs, auds, vids = _urls("image_urls", image_urls), _urls("audio_urls", audio_urls), _urls("video_urls", video_urls)
        first = _urls("first_frame_url", [first_frame_url])[0] if first_frame_url else None
        if first and (imgs or auds or vids):
            raise ValueError("first_frame_url can't be combined with reference images/audio/video (Kie: mutually exclusive)")
        if vids and not ref_video_seconds:
            raise ValueError("pass ref_video_seconds (total length of video_urls) so the cost is exact")
        base = _base_url(h)
        rate = m["per_s"][res]
        pad = bool(pad_ref_video) and not first and not vids and rate["with_video"] < rate["no_video"] and bool(base)
        pad_url = f"{base}/assets/pad-2s.mp4" if pad else None
        cost, note = prices.clip_credits(mk, res, dur, pad_ref_video=pad, ref_video_s=ref_video_seconds or 0)
        ok, reason = db.check(member, slug, cost)
        prior = db.find(member, slug, clip_id)
        plan = {"slug": db.slugify(slug), "clip_id": clip_id, "model": mk, "kie_model": m["api"], "resolution": res,
                "duration": dur, "aspect_ratio": aspect_ratio, "prompt_chars": len(prompt), "image_urls": imgs,
                "audio_urls": auds, "video_urls": vids, "first_frame_url": first, "pad_ref_video": pad,
                "pad_url": pad_url, "credits": cost, "billing": note, "usd": round(cost * prices.CREDIT_USD, 2)}
        if _dry(dry_run):
            return {"dry_run": True, "plan": plan, "budget_ok": ok, "budget_reason": reason, "kie_key_present": bool(key),
                    "already_rendered": bool(prior), "budget": db.budget_status(member, slug),
                    "note": "No network call made. Set dry_run=false to render (only inside the approved budget)."}
        if not key:
            return {"error": "refused", "reason": "missing X-Kie-Key header: add your own Kie key to your MCP client config",
                    "plan": plan}
        if not ok:
            return {"error": "refused", "reason": reason, "plan": plan}
        if prior and not reroll:
            return {"error": "refused", "reason": f"{clip_id} already has a {prior[-1]['status']} render (task "
                    f"{prior[-1]['task_id']}). Pass reroll=true to re-render, or task_status to resume.", "plan": plan}
        entry = db.reserve(member, slug, "video", cost, clip=clip_id, model=mk,
                           extra={"reroll": bool(reroll), "seconds": dur, "resolution": res})
        inp = {"prompt": prompt, "duration": dur, "aspect_ratio": aspect_ratio}
        if m["family"] == "seedance":
            inp.update(resolution=res, generate_audio=True)
        else:
            inp.update(resolution=res.upper(), audio=True)
        if first:
            inp["first_frame_url"] = first
        else:
            if imgs:
                inp["reference_image_urls"] = imgs
            if auds:
                inp["reference_audio_urls"] = auds
            if vids or pad_url:
                inp["reference_video_urls"] = vids + ([pad_url] if pad_url else [])
        try:
            tid = kie.create_task(key, m["api"], inp)
        except Exception as e:  # noqa: BLE001 - nothing billed
            db.update(member, entry, status="failed", credits=0, error=_scrub(e, h)[:300])
            return {"error": "submit failed (not billed)", "reason": _scrub(e, h)[:400]}
        db.update(member, entry, task_id=tid)
        return {"ok": True, "submitted": tid, "clip_id": clip_id, "credits": cost, "_spent": cost,
                "next": f"task_status task_id={tid} (poll every ~30 s; never re-bills)",
                "budget": db.budget_status(member, slug)}
    return await _call(ctx, "render_clip", fn)


def _task_status(member, h, task_id):
    entry = db.entry_by_task(member, task_id)
    if not entry:
        return {"error": f"no task {task_id} in your ledger"}
    if entry["status"] != "reserved":
        return {"task_id": task_id, "state": "success" if entry["status"] == "billed" else "fail",
                "url": entry["result_url"], "ledger_status": entry["status"], "clip": entry["clip"],
                "budget": db.budget_status(member, entry["slug"])}
    key = (h.get("x-kie-key") or "").strip()
    if not key:
        return {"error": "refused", "reason": "missing X-Kie-Key header (needed to ask Kie for the task state)"}
    st, urls, why, e = _settle(member, key, entry)
    out = {"task_id": task_id, "state": st, "clip": entry["clip"], "ledger_status": e["status"],
           "budget": db.budget_status(member, entry["slug"])}
    if urls:
        out["url"] = urls[0]
        out["next"] = (f"download it: python -m drama_kit download '{urls[0]}' ads/{entry['slug']}/clips/"
                       f"{str(entry['clip']).replace('img:', '')}.{'png' if entry['kind'] == 'image' else 'mp4'} "
                       "(Kie result URLs expire; download now)")
    elif st == "fail":
        out["reason"] = why
        out["note"] = "failed tasks are not billed; the ledger entry is zeroed"
    else:
        out["next"] = "still running: poll again in ~30 s"
    return out


@mcp.tool(description="State of a Kie task you submitted (render_clip or make_image provider=kie): waiting/queuing/generating/success/"
          "fail. On success returns the result URL and settles your ledger; failed tasks are zeroed (Kie doesn't bill "
          "them). Free (needs X-Kie-Key for pending tasks).")
async def task_status(ctx: Context, task_id: str) -> dict[str, Any]:
    return await _call(ctx, "task_status", lambda m, h: _task_status(m, h, task_id))


# ---------------------------------------------------------------- paid: Gemini

@mcp.tool(description="Gemini watches a video WITH sound by public URL, using YOUR key (X-Gemini-Key). mode=breakdown: "
          "shot map JSON of a reference ad (an edit template). mode=review: timestamped BLOCKER/MAJOR/MINOR fix list for "
          "your cut (pass script_text and optionally reference_breakdown). Counts against the ad budget in credit "
          "equivalents. dry_run defaults to true (pass duration_s, or the server reads it from the URL).")
async def gemini_review(ctx: Context, slug: str, video_url: str, mode: str = "review", script_text: str = "",
                        reference_breakdown: str = "", duration_s: float = 0, dry_run: bool = True) -> dict[str, Any]:
    def fn(member, h):
        if not slug:
            raise ValueError("slug is required")
        url = _urls("video_url", [video_url])[0]
        prompt = review.build_prompt(mode, script_text or None, reference_breakdown or None)
        dur = float(duration_s or 0) or review.probe_duration(url)
        usd = prices.gemini_usd(dur, 1)
        cost = prices.usd_to_credits(usd)
        ok, reason = db.check(member, slug, cost)
        key = (h.get("x-gemini-key") or "").strip()
        if _dry(dry_run):
            return {"dry_run": True, "mode": mode, "video_s": round(dur, 1), "est_usd": round(usd, 4), "credits_equiv": cost,
                    "budget_ok": ok, "budget_reason": reason, "gemini_key_present": bool(key), "models": gemini_models()}
        if not key:
            return {"error": "refused", "reason": "missing X-Gemini-Key header: add your own Gemini key to your MCP client config"}
        if not ok:
            return {"error": "refused", "reason": reason}
        entry = db.reserve(member, slug, "gemini", cost, clip=f"gemini-{mode}", model=gemini_models()[0])
        try:
            res = review.run_live(GeminiClient(key), url, prompt)
        except Exception as e:  # noqa: BLE001
            db.update(member, entry, status="failed", credits=0, error=_scrub(e, h)[:300])
            return {"error": "gemini failed (not billed)", "reason": _scrub(e, h)[:400]}
        db.update(member, entry, status="billed", model=res["model"])
        txt = res["text"]
        out = {"ok": True, "mode": mode, "model": res["model"], "credits_equiv": cost, "_spent": cost,
               "budget": db.budget_status(member, slug)}
        if mode == "breakdown":
            t = txt.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            try:
                out["breakdown"] = json.loads(t)
            except ValueError:
                out["error"], out["raw"] = "Gemini returned invalid JSON (billed)", t[:4000]
        else:
            out["review_md"] = txt
            out["blockers"] = sum(1 for line in txt.splitlines() if "BLOCKER" in line)
            out["majors"] = sum(1 for line in txt.splitlines() if "MAJOR" in line)
            out["next"] = "fix every BLOCKER/MAJOR, re-cut locally, re-review until none"
        return out
    return await _call(ctx, "gemini_review", fn)


# ---------------------------------------------------------------- captions + local kit

@mcp.tool(description="Caption cues from word timings: words=[{w, s, e}] (seconds, from faster-whisper or any "
          "transcriber) + the script text for spelling. 2-4 words per cue, breaks on punctuation and gaps, none under "
          "0.7 s. Save the result as cues.json and burn it locally: python -m drama_kit burn <video> cues.json <out>. Free.")
async def caption_cues(ctx: Context, words: list[dict[str, Any]], script_text: str = "") -> dict[str, Any]:
    def fn(member, h):
        ws = [{"w": str(w.get("w", "")), "s": float(w["s"]), "e": float(w["e"])} for w in words if w.get("w")]
        if not ws:
            raise ValueError("words is empty: pass [{w, s, e}, ...]")
        c = cues_mod.cues(ws, script_text or None)
        c["count"] = len(c["cues"])
        c["next"] = "save as cues.json, then: python -m drama_kit burn edit/clean.mp4 cues.json out/final.mp4"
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
                           "Optional: pip install pillow faster-whisper.", "Run: python -m drama_kit --help"],
               "commands": ["cut", "sync", "words", "cues", "burn", "pack", "upload", "download"],
               "recipes_md": _read(KIT / "recipes.md")}
        if include_files:
            out["files"] = kit_files()
        else:
            out["file_names"] = sorted(kit_files())
        return out
    return await _call(ctx, "local_kit", fn)


# ---------------------------------------------------------------- resources

RESOURCES = {
    "drama://method": ("method.md", "The method: start-here guide, research to final, 3 member stops"),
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


_MAGIC = ((b"\x89PNG", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"RIFF", "image/webp"))


@mcp.custom_route("/files/{name}", methods=["GET", "HEAD"])
async def hosted_file(request: Request):
    """Images made by make_image (gemini/openai). Public by design so render providers can fetch them as refs:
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
