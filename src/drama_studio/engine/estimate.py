"""Stop 1 estimate from a script file. No network calls.

Clip length per beat = spoken lines x line_s (or words / 2.4 + 0.5 s for long lines)
+ VO words at 2.4 words/s + ~1 s per real action line + 1.5 s per text card, min 4 s. Beats longer than
max_take split into several takes. Model per beat: [tag] on the BEAT header wins; otherwise two or more
speakers -> dialogue model, no speech -> insert model, one speaker in the last beat -> close model. Beats tagged
[phone] (or titled 'Insert, phone screen') are free: phone_insert makes them, 0 credits. [phone in-hand] = one paid
Wan 3.0 take at 720p, <= 5 s (her hand + phone + the real page rendered together from refs: build_phone_wan; 5 s = 80
credits). [phone in-hand green] = the fallback: a green-screen take (insert model, beat resolution) + the free flow
composited in (phone_composite).
Optional audio lines: custom_music=true adds one custom instrumental bed (make_music, 2 takes per call) and
sfx=<n> adds n short sound effects (make_sfx); bundled presets stay free. Neither gets re-roll room.
VO beats (any `[vo NAME]` line) are VO takes: one Wan 3.0 take at 720p (vo_resolution) that renders the b-roll shots
AND speaks the narration in NAME's voice from their voice clip; seconds = narration words at ~2.3 words/s + 1.5 s
breathing room (a [Ns] tag wins), split above vo_max_take (27 s worked in production; ~15 s holds identity best).
vo_provider=elevenlabs (optional, the member's own ElevenLabs account): the same Wan take renders without narration
and ElevenLabs reads the lines; its cost is characters on the member's ElevenLabs plan, shown as a separate line and
never part of the Kie budget.
Models are the member's choice: any id works. Ids outside the price table need credits_per_second={model: rate};
without it those takes show cost unknown and the budget excludes them (cost_unknown lists them).
"""
import math, re
from . import prices
from .script_check import is_event
from .scriptfmt import parse_script, vo_lines, vo_seconds

DEFAULTS = {"line_s": 2.8, "action_s": 1.0, "card_s": 1.5, "min_take": 4, "max_take": 15,
            "dialogue_model": "seedance-2.5", "insert_model": "wan-3.0", "close_model": "wan-3.0",
            "resolution": "480p", "pad_ref_video": True, "reroll_pct": 25, "upscale": False,
            "custom_music": False, "sfx": 0, "vo_model": "wan-3.0", "vo_resolution": "720p", "vo_max_take": 27,
            "vo_provider": "wan"}
VO_PROVIDERS = ("wan", "elevenlabs")
UPSCALE_WARN = ("upscale=true: AI upscalers (Topaz and the like) garble product and screen text and look unnatural. "
                "Upscale only a variation of an ad that already proved itself (a winner's new hook), never a new ad, "
                "never phone/screen inserts; check every product/screen frame after. New ads ship the plain lanczos "
                "1080x1920 from the captions step.")


GENERIC_LIMITS = {"min_s": 2, "max_s": 30}
PHONE_WAN = {"model": "wan-3.0", "resolution": "720p", "max_s": 5}   # [phone in-hand]: build_phone_wan


def _tag_model(tags):
    for t in tags:
        if t.lower().startswith("model:"):
            return t.split(":", 1)[1].strip()
        k = prices.model_key(t)
        if k:
            return k
    return None


def _norm(name):
    """Known key for known models (aliases resolved), else the member's id as given."""
    return prices.model_key(name) or str(name).strip()


def estimate(script_text, **opts):
    cps = {str(k).strip(): float(v) for k, v in (opts.pop("credits_per_second", None) or {}).items() if v}
    cps.update({_norm(k): v for k, v in list(cps.items())})
    o = {**DEFAULTS, **{k: v for k, v in opts.items() if v is not None}}
    meta, beats = parse_script(script_text)
    if not beats:
        raise ValueError("no BEAT headers found")
    if o["vo_provider"] not in VO_PROVIDERS:
        raise ValueError(f"vo_provider must be one of {', '.join(VO_PROVIDERS)}")
    takes, story_s, spoken_total = [], 0.0, 0
    el_chars, el_lines = 0, []
    pilot_marked = any("pilot" in b["tags"] for b in beats)
    best_pilot = max(range(len(beats)), key=lambda i: sum(1 for it in beats[i]["items"] if it["kind"] == "say"))
    for bi, b in enumerate(beats):
        say = [it for it in b["items"] if it["kind"] == "say"]
        speakers = {it["speaker"] for it in say}
        vo_words = sum(len(it["text"].split()) for it in b["items"] if it["kind"] == "vo")
        acts = sum(1 for it in b["items"] if it["kind"] == "act" and is_event(it["text"]))
        cards = sum(1 for it in b["items"] if it["kind"] == "card")
        secs = sum(max(o["line_s"], len(it["text"].split()) / 2.4 + 0.5) for it in say) + vo_words / 2.4 + acts * o["action_s"] + cards * o["card_s"]
        spoken_total += len(say)
        forced = next((int(t[:-1]) for t in b["tags"] if t.endswith("s") and t[:-1].isdigit()), None)
        res = next((t for t in b["tags"] if t in ("480p", "720p", "1080p")), o["resolution"])
        ptag = next((t for t in b["tags"] if t.startswith("phone")), None)
        in_hand = bool(ptag and re.search(r"in[- ]?hand", ptag))
        if in_hand and re.search(r"green|composite|key", ptag):   # fallback: green-screen take + free composite
            model = _tag_model(b["tags"]) or _norm(o["insert_model"])
            lim = prices.KIE_VIDEO.get(model, GENERIC_LIMITS)
            dur = min(lim["max_s"], max(lim["min_s"], forced or 5))
            cr, note = prices.clip_credits(model, res, dur, pad_ref_video=o["pad_ref_video"],
                                           credits_per_second=cps.get(model))
            story_s += dur
            takes.append({"take": f"T{len(takes) + 1}", "beat": b["name"], "title": b["title"][:28], "model": model,
                          "resolution": res, "seconds": dur, "credits": cr,
                          "billing": f"phone in-hand (fallback): green-screen take ({note}) + free phone_composite",
                          "lines": len(say), "pilot": False})
            continue
        if in_hand:   # default: one Wan 3.0 take, her hand + phone + the real page rendered together from refs
            model = _tag_model(b["tags"]) or PHONE_WAN["model"]
            lim = prices.KIE_VIDEO.get(model, GENERIC_LIMITS)
            pres = next((t for t in b["tags"] if t in ("480p", "720p", "1080p")), PHONE_WAN["resolution"])
            dur = min(PHONE_WAN["max_s"], lim["max_s"], max(lim["min_s"], forced or PHONE_WAN["max_s"]))
            cr, note = prices.clip_credits(model, pres, dur, pad_ref_video=False, credits_per_second=cps.get(model))
            story_s += dur
            takes.append({"take": f"T{len(takes) + 1}", "beat": b["name"], "title": b["title"][:28], "model": model,
                          "resolution": pres, "seconds": dur, "credits": cr,
                          "billing": f"phone in-hand: Wan hand + phone + real screen from refs, silent, <= "
                                     f"{PHONE_WAN['max_s']} s ({note}; build_phone_wan; fallback [phone in-hand green] = "
                                     "green-screen take + phone_composite)",
                          "lines": len(say), "pilot": False})
            continue
        named = vo_lines(b)
        if named and not say:   # VO take: Wan renders the shots and speaks the narration from the voice clip
            words = sum(len(it["text"].split()) for it in named)
            who = sorted({it["narrator"] for it in named})
            model = _tag_model(b["tags"]) or _norm(o["vo_model"])
            vres = next((t for t in b["tags"] if t in ("480p", "720p", "1080p")), o["vo_resolution"])
            lim = prices.KIE_VIDEO.get(model, GENERIC_LIMITS)
            total = forced or max(o["min_take"], vo_seconds(words) + cards * o["card_s"])
            cap = min(lim["max_s"], int(o["vo_max_take"]))
            n = 1 if forced else max(1, math.ceil(total / cap))
            story_s += total
            el = o["vo_provider"] == "elevenlabs"
            if el:
                ch = sum(len(it["text"]) for it in named)
                el_chars += ch
                el_lines += [{"beat": b["name"], "narrator": it["narrator"], "characters": len(it["text"])}
                             for it in named]
            for k in range(n):
                dur = min(lim["max_s"], max(lim["min_s"], math.ceil(total / n)))
                cr, note = prices.clip_credits(model, vres, dur, pad_ref_video=o["pad_ref_video"],
                                               credits_per_second=cps.get(model))
                how = (f"VO b-roll, narration by ElevenLabs ({', '.join(who)})" if el else
                       f"VO take: {', '.join(who)} narrates from the voice clip")
                takes.append({"take": f"T{len(takes) + 1}", "beat": b["name"], "title": b["title"][:28],
                              "model": model, "resolution": vres, "seconds": dur, "credits": cr,
                              "billing": f"{how} ({note})", "lines": 0, "vo": True, "vo_words": words,
                              "narrator": who, "pilot": False})
            continue
        if ptag or b["title"].strip().lower().startswith("insert, phone screen"):
            total = forced or max(o["min_take"], secs)
            story_s += total
            takes.append({"take": f"T{len(takes) + 1}", "beat": b["name"], "title": b["title"][:28],
                          "model": "phone_insert", "resolution": res, "seconds": math.ceil(total), "credits": 0,
                          "billing": "free: made by phone_insert, no AI", "lines": len(say), "pilot": False})
            continue
        model = _tag_model(b["tags"])
        if not model:
            if not say and not vo_words:
                model = _norm(o["insert_model"])
            elif bi == len(beats) - 1 and len(speakers) <= 1:
                model = _norm(o["close_model"])
            elif len(speakers) >= 2:
                model = _norm(o["dialogue_model"])
            else:
                model = _norm(o["dialogue_model"] if say else o["close_model"])
        lim = prices.KIE_VIDEO.get(model, GENERIC_LIMITS)
        total = forced or max(o["min_take"], secs)
        n = 1 if forced else max(1, math.ceil(total / o["max_take"]))
        story_s += total
        for k in range(n):
            dur = min(lim["max_s"], max(lim["min_s"], math.ceil(total / n)))
            cr, note = prices.clip_credits(model, res, dur, pad_ref_video=o["pad_ref_video"],
                                           credits_per_second=cps.get(model))
            is_pilot = ("pilot" in b["tags"]) if pilot_marked else (bi == best_pilot)
            takes.append({"take": f"T{len(takes) + 1}", "beat": b["name"], "title": b["title"][:28], "model": model,
                          "resolution": res, "seconds": dur, "credits": cr, "billing": note,
                          "lines": len(say) * (k + 1) // n - len(say) * k // n, "pilot": bool(is_pilot and k == 0)})
    unknown = sorted({t["model"] for t in takes if t["credits"] is None})
    clips = sum(t["credits"] or 0 for t in takes)
    reroll = math.ceil(clips * o["reroll_pct"] / 100)
    upscale = math.ceil(story_s * prices.KIE_VIDEO_UPSCALE_PER_S) if o["upscale"] else 0
    n_sfx = max(0, int(o["sfx"] or 0))
    music_cr = prices.audio_credits("music") if o["custom_music"] else 0   # optional: presets are free
    sfx_cr = prices.audio_credits("sfx", n_sfx)
    kie_total = clips + reroll + upscale + music_cr + sfx_cr
    budget = int(math.ceil(kie_total / 10.0) * 10)
    vo_takes = [t for t in takes if t.get("vo")]
    vo = None
    if vo_takes:
        vo = {"provider": o["vo_provider"], "takes": [t["take"] for t in vo_takes],
              "narrators": sorted({n for t in vo_takes for n in t["narrator"]})}
        if o["vo_provider"] == "elevenlabs":
            vo.update(elevenlabs_characters=el_chars, lines=el_lines,
                      line=(f"ElevenLabs narration: ~{el_chars} characters on YOUR ElevenLabs plan (not Kie credits, "
                            "not in this budget); voice_clone once per narrator, then voiceover provider=elevenlabs"))
        else:
            vo["line"] = ("VO takes: Wan speaks the narration from each narrator's voice clip (voice_clip from a "
                          "dialogue take first); no extra account")
    return {"voiceover": vo, "title": meta.get("title", ""), "beats": len(beats), "takes": takes, "spoken_lines": spoken_total,
            "story_seconds": round(story_s), "render_seconds": sum(t["seconds"] for t in takes),
            "clip_credits": clips, "reroll_pct": o["reroll_pct"], "reroll_credits": reroll, "upscale_credits": upscale,
            "music": ({"line": "custom music bed (make_music: 2 takes, the AI picks the one whose swell lands on the "
                                "payoff)", "credits": music_cr} if music_cr else
                      {"line": "bundled music preset (list_music), free; a custom bed is +"
                               f"{prices.audio_credits('music')} cr (custom_music=true)", "credits": 0}),
            "music_credits": music_cr, "sfx_count": n_sfx, "sfx_credits": sfx_cr,
            "kie_credits": kie_total,
            "kie_usd": round(kie_total * prices.CREDIT_USD, 2), "budget_credits": budget,
            "budget_usd": round(budget * prices.CREDIT_USD, 2), "credit_usd": prices.CREDIT_USD,
            "cost_unknown": unknown,
            "warnings": ([f"cost unknown for {', '.join(unknown)}: not in the price table, so the budget EXCLUDES those "
                          f"takes. Pass credits_per_second={{\"{unknown[0]}\": <credits per second from your provider's "
                          f"pricing>}} and re-run estimate before Stop 1."] if unknown else [])
                        + ([UPSCALE_WARN] if o["upscale"] else []),
            "options": {**o, "credits_per_second": cps}, "price_source": "drama_studio/engine/prices.py (verify at https://kie.ai/pricing)"}


def render_text(e):
    rows = [f"Stop 1 estimate: {e['title'] or 'untitled'}  ({e['beats']} beats, {len(e['takes'])} takes, "
            f"{e['spoken_lines']} spoken lines, ~{e['story_seconds']}s story)",
            f"{'take':5} {'beat':8} {'model':15} {'res':5} {'secs':>4} {'credits':>7}  note"]
    for t in e["takes"]:
        rows.append(f"{t['take']:5} {t['beat'].replace('BEAT ', 'B'):8} {t['model']:15} {t['resolution']:5} "
                    f"{t['seconds']:>4} {t['credits'] if t['credits'] is not None else '?':>7}  "
                    f"{'PILOT ' if t['pilot'] else ''}{t['billing']}")
    rows.append(f"Clips: {e['clip_credits']} cr | re-roll room +{e['reroll_pct']}%: {e['reroll_credits']} cr"
                + (f" | upscale: {e['upscale_credits']} cr" if e["upscale_credits"] else " | no AI upscale"))
    m = e.get("music") or {}
    rows.append(f"Music: {m.get('line', 'preset, free')}" + (f" {m['credits']} cr" if m.get("credits") else "")
                + (f" | SFX: {e['sfx_count']} x {prices.audio_credits('sfx')} = {e['sfx_credits']} cr "
                   f"({prices.KIE_AUDIO['sfx']['credits']:g} each, rounded up)"
                   if e.get("sfx_count") else ""))
    if e.get("voiceover"):
        rows.append(e["voiceover"]["line"])
    rows.append(f"Kie total: {e['kie_credits']} cr (~${e['kie_usd']:.2f}) | review: your AI, free")
    if e.get("cost_unknown"):
        rows.append(f"COST UNKNOWN for {', '.join(e['cost_unknown'])}: pass credits_per_second, budget excludes them")
    rows.append(f"BUDGET TO APPROVE: {e['budget_credits']} credits (~${e['budget_usd']:.2f} at ${e['credit_usd']}/credit)")
    return "\n".join(rows)
