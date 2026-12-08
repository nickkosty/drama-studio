"""End-to-end local test. ZERO paid calls: the server runs with DRAMA_STUDIO_OFFLINE=1 (the Kie/OpenAI clients
refuse any network call), all keys are fake, and live calls are only made where a refusal or the offline guard stops them.

  uv run python tests/e2e_test.py

Starts the server on a free port with a temp DATA_DIR, creates a member with the admin CLI, then drives it with the
official mcp client over streamable HTTP. Also runs the local kit (as a member would install it) on synthetic clips.
"""
import asyncio, json, os, pathlib, socket, sqlite3, subprocess, sys, tempfile, time

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONTENT = ROOT / "src" / "drama_studio" / "content"
FAKE_KIE = "test-fake-kie-key-0000"        # never valid; proves keys are not stored/echoed
GONE = "gem" + "ini"   # the removed review/image provider (spelled out of grep's way)
FAKE_OLD = "test-fake-old-key-0000"     # sent in the removed provider's header: must be ignored
FAKE_OAI = "test-fake-openai-key-0000"
FAKE_SC = "test-fake-scrapecreators-key-0000"
PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63f8cf"
                    "c0f01f0005000201a5b1d6a10000000049454e44ae426082")
PY = sys.executable


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def admin(env, *args):
    r = subprocess.run([PY, "-m", "drama_studio.admin", *args], env=env, capture_output=True, text=True, cwd=ROOT)
    return r.returncode, r.stdout + r.stderr


def client(url, key=None, kie=None, old=None, oai=None, sc=None):
    h = {}
    if key:
        h["Authorization"] = f"Bearer {key}"
    if kie:
        h["X-Kie-Key"] = kie
    if old:
        h[f"X-{GONE.title()}-Key"] = old
    if oai:
        h["X-OpenAI-Key"] = oai
    if sc:
        h["X-ScrapeCreators-Key"] = sc
    return Client(streamable_http_client(url, http_client=httpx2.AsyncClient(headers=h, timeout=60)))


def data(res):
    if getattr(res, "structured_content", None):
        d = res.structured_content
        return d.get("result", d) if isinstance(d, dict) and set(d) == {"result"} else d
    for c in res.content:
        if getattr(c, "text", None):
            return json.loads(c.text)
    raise AssertionError(f"no content: {res}")


def ok(cond, label, extra=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
    if not cond:
        raise SystemExit(1)


async def main():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="drama-studio-test-"))
    port = free_port()
    url = f"http://127.0.0.1:{port}/mcp"
    env = {**os.environ, "DATA_DIR": str(tmp / "data"), "PORT": str(port), "HOST": "127.0.0.1",
           "DRAMA_STUDIO_OFFLINE": "1", "LOG_LEVEL": "warning"}
    env.pop("KIE_API_KEY", None)
    env.pop("OPENAI_API_KEY", None)
    rc, out = admin(env, "add", "test-member")
    ok(rc == 0 and "ds_" in out, "admin add prints a key once")
    key = next(line.split()[-1] for line in out.splitlines() if line.startswith("key:"))
    rc, out = admin(env, "add", "other-member")
    other_key = next(line.split()[-1] for line in out.splitlines() if line.startswith("key:"))
    files = tmp / "data" / "files"
    files.mkdir(parents=True, exist_ok=True)
    stale = files / ("0" * 32 + ".png")
    stale.write_bytes(PNG)
    os.utime(stale, (time.time() - 3 * 86400, time.time() - 3 * 86400))  # 3 days old: removed at startup
    srv = subprocess.Popen([PY, "-m", "drama_studio", "serve"], env=env, cwd=ROOT)
    try:
        for _ in range(100):
            try:
                if httpx2.get(f"http://127.0.0.1:{port}/health", timeout=1).status_code == 200:
                    break
            except Exception:  # noqa: BLE001
                time.sleep(0.1)
        print(f"server up on :{port}")
        init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18",
                "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}}
        hdr = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        r = httpx2.post(url, json=init, headers=hdr)
        ok(r.status_code == 401, "no Authorization header -> 401", str(r.status_code))
        r = httpx2.post(url, json=init, headers={**hdr, "Authorization": "Bearer ds_not-a-real-key"})
        ok(r.status_code == 401, "unknown key -> 401", str(r.status_code))
        r = httpx2.post(url, json=init, headers={**hdr, "Authorization": f"Bearer {key}"})
        ok(r.status_code == 200, "valid key -> 200 on initialize", str(r.status_code))

        # ---------------- /files: hosted images are public (no auth), unguessable, expire after 48 h
        base = f"http://127.0.0.1:{port}"
        ok(not stale.exists(), "startup cleanup deletes hosted files older than 48 h")
        fname = os.urandom(16).hex() + ".png"
        (files / fname).write_bytes(PNG)
        r = httpx2.get(f"{base}/files/{fname}")
        ok(r.status_code == 200 and r.content == PNG and r.headers["content-type"].startswith("image/png"),
           "/files serves a written image without auth", f"{r.status_code} {r.headers.get('content-type')}")
        r = httpx2.get(f"{base}/files/{os.urandom(16).hex()}.png")
        ok(r.status_code == 404, "/files 404s an unknown id", str(r.status_code))
        r = httpx2.get(f"{base}/files/studio.db")
        ok(r.status_code == 404, "/files 404s anything that is not <uuid>.png", str(r.status_code))

        script = (CONTENT / "example-script.md").read_text()
        facts = (CONTENT / "example-FACTS.md").read_text()

        # ---------------- member without any provider keys
        async with client(url, key) as c:
            tools = [t.name for t in (await c.list_tools()).tools]
            print("tools:", tools)
            ok(len(tools) >= 10, f"list_tools ({len(tools)})")
            prompts = [p.name for p in (await c.list_prompts()).prompts]
            print("prompts:", prompts)
            res = [str(r.uri) for r in (await c.list_resources()).resources]
            print("resources:", res)
            ok(len(prompts) >= 3 and len(res) >= 10, "list_prompts + list_resources")
            ok({"list_music", "my_style"} <= set(tools) and "music" not in tools, "hosted: list_music + my_style, no local music tool")
            lm = data(await c.call_tool("list_music", {}))
            ok(lm["count"] == 6 and all(p["url"].endswith(f"/music/{p['id']}.mp3") for p in lm["presets"])
               and "your machine" in lm["note"], "list_music (hosted): presets + download urls, mixing stays local")
            r = httpx2.get(lm["presets"][0]["url"])
            ok(r.status_code == 200 and r.headers["content-type"].startswith("audio/mpeg") and len(r.content) > 100000,
               "/music serves a preset track", f"{r.status_code} {len(r.content)} bytes")
            ok(httpx2.get(f"{base}/music/studio.db").status_code == 404, "/music 404s anything that is not a preset")
            lp = data(await c.call_tool("list_packs", {}))
            ok(any(p["id"] == "tulas" for p in lp["packs"]), "list_packs (hosted) has tulas")
            up = data(await c.call_tool("use_pack", {"pack": "tulas"}))
            ok(up.get("ok") and "- Brand: Tulas" in up["facts_md"] and "Brand pack: tulas" in up["style_seed_md"]
               and "## Never say" in up["rules_md"] and len(up["photos"]) == 8
               and all(p["url"].startswith(f"{base}/packs/tulas/photos/") and p["shows"] for p in up["photos"]),
               "use_pack (hosted): texts + photo download URLs", up.get("error", ""))
            r = httpx2.get(up["photos"][0]["url"])
            ok(r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content[:3] == b"\xff\xd8\xff",
               "/packs/<id>/photos/<file> serves a pack photo", f"{r.status_code} {len(r.content)} bytes")
            ok(httpx2.get(f"{base}/packs/tulas/photos/pack.json").status_code == 404
               and httpx2.get(f"{base}/packs/nope/photos/x.jpg").status_code == 404,
               "/packs 404s anything that is not a listed pack photo")
            sc = data(await c.call_tool("script_check", {"script_text": "BEAT 1: Kitchen\nANNA: Only $36, gift box "
                                                         "included.\nBEAT 2: Car\nANNA: Tulas, buy 2 get 1 free, links "
                                                         "below.", "facts_text": up["facts_md"]}))
            ok(sc.get("pack_checked") == "tulas" and sum(w.startswith("PACK tulas") for w in sc["warns"]) >= 2,
               "hosted script_check checks the pack rules after use_pack", str(sc["warns"])[:200])
            d = data(await c.call_tool("my_style", {"action": "set", "fields": {
                "pacing": {"Default pace": "heavy"}, "offer_claims": {"Allowed claims": "handmade"}}}))
            g = data(await c.call_tool("my_style", {}))
            ok(d.get("ok") and g["exists"] and g["summary"]["pace"] == "heavy" and "member data" in g["where"],
               "hosted my_style set/get (member data)")
            d = data(await c.call_tool("my_style", {"action": "log_result", "hook": "Open the box", "result": "best CTR yet"}))
            ok(d.get("logged_to") == "Hooks that worked FOR ME", "hosted my_style log_result")
            d = data(await c.call_tool("my_style", {"project_dir": "/tmp"}))
            ok("only works locally" in d.get("error", ""), "hosted my_style refuses a local project_dir")
            m = await c.read_resource("drama://method")
            ok("STOP 1" in m.contents[0].text, "read drama://method")
            kf = await c.read_resource("drama://kit/file/cut.py")
            ok("def cut" in kf.contents[0].text, "read template resource drama://kit/file/cut.py")
            ok("review_video" in prompts and "drama://guide/review" in res, "review_video prompt + drama://guide/review")
            rg = (await c.read_resource("drama://guide/review")).contents[0].text
            ok("# Review guide" in rg and "BLOCKER" in rg and "review_pack" in rg, "read drama://guide/review")
            ok(not any(GONE in t for t in tools), f"no {GONE}_review tool")
            gp = await c.get_prompt("write_script", {"concept": "a found letter changes a family dinner"})
            ok("script_check" in gp.messages[0].content.text, "get_prompt write_script")

            d = data(await c.call_tool("start_here", {}))
            ok(d["next"]["stage"] == "setup" and d["workflow"].startswith("setup -> research") and "method" in d,
               "start_here: setup -> research", f"workflow: {d['workflow']}")
            ok(d["keys"] == {"kie": False, "openai": False}, "start_here sees no provider keys",
               d.get("note", ""))
            ok(any("make_image" in x for x in d["hard_rules"]), "start_here mentions make_image providers")
            rv = data(await c.call_tool("start_here", {"stage": "review"}))["current"]
            ok(rv["agent_led"] is True and rv["needs_key"] is False and "drama://guide/review" in rv["read"]
               and "No API key needed" in rv["do"], "start_here review stage is agent-led, no key", str(rv["tools"]))
            ok({"find_stories", "research_product", "breakdown_ad", "remix_plan", "originality_check"} <= set(tools)
               and "drama://guide/research" in res and "drama://story-engines" in res and "research" in prompts,
               "hosted: research tools, guide, engines, prompt")
            d = data(await c.call_tool("breakdown_ad", {"source": "https://www.youtube.com/shorts/abcdefghijk"}))
            ok(d.get("local_only") and d["plan"], "hosted breakdown_ad returns a run-locally plan")
            d = data(await c.call_tool("find_stories", {"keywords": "inheritance", "engines": ["inheritance_fight"]}))
            ok(d.get("blocked") and d["fallback"]["json_urls"] and d["stories"] == [], "hosted find_stories offline -> fallback")
            d = data(await c.call_tool("research_product", {"product": "dog bed", "text": "5 stars. My puppy loves it "
                                                            "and sleeps all night now. Great christmas gift."}))
            ok(d["facts_md"].startswith("# Facts") and "facts_path" not in d, "hosted research_product returns facts_md")
            d = data(await c.call_tool("originality_check", {"script_text": "BEAT 1: X\nA: one two three four five six",
                                                             "reference_path": "/etc/hosts"}))
            ok("local" in d.get("error", ""), "hosted originality_check refuses local paths")
            d = data(await c.call_tool("remix_plan", {"breakdown_json": {"slug": "x", "pacing": {"total_s": 30, "shots": 10},
                                                                         "shots": []}}))
            ok(len(d["skeleton"]) == 6 and len(d["directions"]) == 3 and "warning" in d, "hosted remix_plan from JSON")
            d = data(await c.call_tool("start_here", {"stage": "script"}))
            ok(d["next"]["stage"] == "stop1", "start_here stage=script -> next stop1", str(d["next"]["tools"]))

            d = data(await c.call_tool("script_check", {"script_text": script, "facts_text": facts}))
            print("\n[script_check]\n" + d["text"])
            ok(d["ok"] and not d["fails"], "script_check on the example: no FAIL")
            bad = "BEAT 1: Kitchen\nANNA: Hollis Lane bracelets are buy 2 get 1 free!\n"
            d = data(await c.call_tool("script_check", {"script_text": bad, "facts_text": facts}))
            ok(any("ad hook" in w for w in d["warns"]) and not any("ad hook" in f for f in d["fails"]),
               "script_check flags an ad-sounding hook as WARN (its one-beat close missing where-to-buy may FAIL)")

            e = data(await c.call_tool("estimate", {"script_text": script}))
            print("\n[estimate]\n" + e["text"])
            ok(e["budget_credits"] > 0 and e["slug"] == "the-toast" and "Every spoken line" in e["stop1_md"], "estimate (Stop 1)")
            ok(GONE not in json.dumps(e).lower() and e["budget_credits"] == -(-e["kie_credits"] // 10) * 10,
               "estimate has no extra review line; budget = Kie total")
            budget_cr = e["budget_credits"]

            d = data(await c.call_tool("budget", {"action": "status", "slug": "the-toast"}))
            print("[budget status]", json.dumps({k: d[k] for k in ("approved", "approved_credits", "spent_credits", "left_credits")}))
            ok(d["approved"] is False, "budget status: not approved yet")

            clip = {"slug": "the-toast", "clip_id": "T6", "model": "seedance-2.5", "duration": 15, "resolution": "480p",
                    "prompt": "Dining room, night. Dad opens the small box...",
                    "image_urls": ["https://example.com/refs/dad-sheet.png"]}
            d = data(await c.call_tool("render_clip", clip))
            print("[render_clip dry_run]", json.dumps({k: d["plan"][k] for k in ("credits", "billing", "pad_url")}),
                  "budget_ok:", d["budget_ok"])
            ok(d["dry_run"] is True and d["plan"]["credits"] > 0 and d["budget_ok"] is False, "render_clip defaults to dry_run")
            d = data(await c.call_tool("render_clip", {**clip, "dry_run": False}))
            ok(d.get("error") == "refused" and "X-Kie-Key" in d["reason"], "render_clip live refuses without X-Kie-Key", d["reason"][:70])
            d = data(await c.call_tool("render_clip", {**clip, "image_urls": ["/Users/me/face.png"]}))
            ok("error" in d and "public http" in d["error"], "render_clip rejects local paths (URL-in only)")
            d = data(await c.call_tool("build_character_prompt", {"name": "Maya", "description": "a woman in her early 30s, "
                                       "shoulder-length dark hair, tired eyes", "wardrobe": "gray knit sweater"}))
            ok(set(d["prompts"]) == {"face_lock", "profile", "outfit"} and d["prompts"]["outfit"]["ref_resolution"] == "2K"
               and "SAME person" in d["prompts"]["profile"]["prompt"] and any("bleed" in r for r in d["rules"]),
               "build_character_prompt (face lock -> profile + headless outfit, 2K, face-bleed rule)")
            ok(all(p in d["works_with"] for p in ("kie", "openai", "manual")) and GONE not in d["works_with"],
               "build_character_prompt says the prompt works with every image provider")
            face = d["prompts"]["face_lock"]["prompt"]
            d = data(await c.call_tool("build_room_prompt", {"room": "dining room", "time_of_day": "night"}))
            ok("windows black" in d["prompts"]["master"]["prompt"], "build_room_prompt (night master)")
            ok("manual" in d["works_with"] and "openai" in d["works_with"], "build_room_prompt mentions every provider")

            # make_image: manual is free, the paid providers dry-run and refuse without their key
            ref = ["https://example.com/refs/maya-face.png"]
            d = data(await c.call_tool("make_image", {"provider": "manual", "prompt": face, "image_urls": ref}))
            ok(d["provider"] == "manual" and d["prompt"] == face and d["attach"] == ref and d["credits"] == 0
               and any("drama_kit upload" in x for x in d["steps"]) and "dry_run" not in d,
               "make_image manual: prompt + refs + steps, no budget, no network", d["steps"][0][:50])
            img = {"slug": "the-toast", "ref_id": "maya-face", "prompt": face}
            for prov in ("kie", "openai"):
                d = data(await c.call_tool("make_image", {**img, "provider": prov}))
                ok(d["dry_run"] is True and d["plan"]["credits"] > 0 and d["budget_ok"] is False
                   and d["key_present"] is False, f"make_image {prov} defaults to dry_run",
                   f"{d['plan']['model']}: {d['plan']['credits']} cr {d['plan'].get('billing', '')}")
            d = data(await c.call_tool("make_image", {**img, "provider": "openai", "quality": "high", "image_urls": ref}))
            ok(d["plan"]["size"] == "1024x1536" and d["plan"]["endpoint"] == "/v1/images/edits",
               "make_image openai: 9:16 -> 1024x1536, refs -> edits endpoint", f"{d['plan']['credits']} cr")
            d = data(await c.call_tool("make_image", {**img, "provider": "kie", "image_urls": ref}))
            ok(d["plan"]["model"] == "nano-banana-edit", "make_image kie picks nano-banana-edit when refs are attached")
            for prov, hdr_name in (("kie", "X-Kie-Key"), ("openai", "X-OpenAI-Key")):
                d = data(await c.call_tool("make_image", {**img, "provider": prov, "dry_run": False}))
                ok(d.get("error") == "refused" and hdr_name in d["reason"], f"make_image {prov} live refuses without {hdr_name}")
            d = data(await c.call_tool("make_image", {**img, "provider": "midjourney-api"}))
            ok("error" in d and "provider must be" in d["error"], "make_image rejects unknown providers")
            d = data(await c.call_tool("make_image", {**img, "provider": GONE}))
            ok("unknown provider" in d.get("error", "") and "kie, openai, manual" in d["error"],
               f"make_image provider={GONE} rejected as unknown")
            beat = script.split("BEAT 4:")[1].split("BEAT 5:")[0]
            d = data(await c.call_tool("build_video_prompt", {"beat_text": "BEAT 4:" + beat, "room": "dining room, night",
                "characters": [{"name": "Maya", "look": "early 30s, dark hair", "position": "standing by the door",
                                "intention": "make peace without saying sorry", "voice_ref": True},
                               {"name": "Renee", "look": "late 30s, sharp bob", "position": "seat left of Dad",
                                "intention": "prove she was the good daughter"}]}))
            print("[build_video_prompt]", d["model"], d["duration"], "s | warnings:", d["warnings"])
            ok(d["model"] == "seedance-2.5" and "silent beat" in d["prompt"] and "SHOTS:" in d["prompt"]
               and "@Audio1 only for MAYA's voice" in d["prompt"], "build_video_prompt applies the rules")
            d = data(await c.call_tool("caption_cues", {"script_text": script, "words": [
                {"w": w, "s": 0.3 * i, "e": 0.3 * i + 0.25} for i, w in enumerate("you came empty handed again i brought something later".split())]}))
            print("[caption_cues]", " / ".join(x["text"] for x in d["cues"]))
            ok(d["count"] > 0 and d["cues"][0]["text"].startswith("You"), "caption_cues takes spelling from the script")
            kit = data(await c.call_tool("local_kit", {}))
            ok("drama_kit/cut.py" in kit["files"] and "ffmpeg" in kit["recipes_md"], f"local_kit ({len(kit['files'])} files)")

        # ---------------- member with a (fake) Kie key: budget gates fire BEFORE any network call
        async with client(url, key, kie=FAKE_KIE, old=FAKE_OLD, oai=FAKE_OAI) as c:
            d = data(await c.call_tool("start_here", {}))
            ok(d["keys"] == {"kie": True, "openai": True}, "hosted keys: only X-Kie-Key / X-OpenAI-Key, old header ignored")
            d = data(await c.call_tool("render_clip", {**clip, "dry_run": False}))
            ok(d.get("error") == "refused" and "no approved budget" in d["reason"], "render_clip live refuses without a budget",
               d["reason"][:60])
            d = data(await c.call_tool("kie_image", {"slug": "the-toast", "ref_id": "maya-face", "prompt": "portrait",
                                                      "dry_run": False}))
            ok(d.get("error") == "refused" and "no approved budget" in d["reason"], "kie_image (alias) live refuses without a budget")
            for prov in ("kie", "openai"):
                d = data(await c.call_tool("make_image", {**img, "provider": prov, "dry_run": False}))
                ok(d.get("error") == "refused" and "no approved budget" in d["reason"],
                   f"make_image {prov} live refuses without a budget (key present)")
            d = data(await c.call_tool("budget", {"action": "approve", "slug": "the-toast", "credits": budget_cr}))
            ok(d.get("error") == "refused", "budget approve refuses without member_confirmed")
            d = data(await c.call_tool("budget", {"action": "approve", "slug": "the-toast", "credits": budget_cr,
                                                   "member_confirmed": True}))
            ok(d["approved"] and d["left_credits"] == budget_cr, "budget approve with member_confirmed=true",
               f"{budget_cr} cr (~${d['approved_usd']})")
            d = data(await c.call_tool("render_clip", clip))
            ok(d["dry_run"] and d["budget_ok"] is True and d["kie_key_present"], "render_clip dry_run inside the budget")
            for prov in ("kie", "openai"):
                d = data(await c.call_tool("make_image", {**img, "provider": prov}))
                ok(d["dry_run"] and d["budget_ok"] is True and d["key_present"] is True,
                   f"make_image {prov} dry_run inside the budget, key seen")
            # live inside the budget: the offline guard stops it before any network; nothing is billed
            d = data(await c.call_tool("make_image", {**img, "provider": "openai", "dry_run": False}))
            ok("not billed" in d.get("error", "") and "offline" in d.get("reason", "") and FAKE_OAI not in json.dumps(d),
               "make_image openai live: offline guard, not billed", d.get("reason", "")[:60])
            d = data(await c.call_tool("budget", {"action": "status", "slug": "the-toast"}))
            ok(d["spent_credits"] == 0, "failed image calls cost 0 credits")
            big = {**clip, "duration": 30, "resolution": "1080p", "dry_run": False}
            d = data(await c.call_tool("render_clip", big))
            ok(d.get("error") == "refused" and "over budget" in d["reason"], "render_clip live over budget refused (no network)",
               d["reason"][:70])
            d = data(await c.call_tool("task_status", {"task_id": "nope"}))
            ok("error" in d, "task_status rejects tasks not in your ledger")
            s = json.dumps(d)
            ok(FAKE_KIE not in s and FAKE_OLD not in s and FAKE_OAI not in s, "provider keys never echoed")

        # ---------------- research v2, hosted: member data folder, header key, no network
        sys.path.insert(0, str(ROOT / "tests"))
        import research_v2_fixtures as fx
        async with client(url, key) as c:
            d = data(await c.call_tool("scrape_ads", {"query": "gift"}))
            ok(d["dry_run"] and not d["key_present"] and "X-ScrapeCreators-Key" in d["no_key"] and d["fallback"]["urls"],
               "hosted scrape_ads: dry run, no header -> free URLs + how to add the header")
            d = data(await c.call_tool("scrape_ads", {"query": "gift", "dry_run": False}))
            ok(d.get("error") == "refused" and "X-ScrapeCreators-Key" in d["reason"], "hosted scrape_ads live without "
               "header: refused")
            d = data(await c.call_tool("scrape_ads", {"query": "gift", "project_dir": "/tmp/x"}))
            ok("only works locally" in d.get("error", ""), "hosted: project_dir refused")
            d = data(await c.call_tool("scrape_ads", {"source": "manual", "pasted": json.dumps(fx.SEARCH_PAGE),
                                                      "name": "gift", "fetch_top": 2}))
            ok(d["count"] == 3 and "your member data" in d["saved"]["board_md"] and "fetch" not in d,
               "hosted scrape_ads manual: saved in member data (fetch_top is local only)", d["saved"]["board_md"])
            d = data(await c.call_tool("scrape_ads", {"source": "manual", "name": "gift", "fetch_top": 2}))
            ok(d.get("local_only"), "hosted fetch_top on a saved board: local-only plan")
            r = data(await c.call_tool("import_results", {"pasted": fx.CREATOR_TABLE, "source": "creator dashboard"}))
            ok(r["rank_by"] == "revenue" and r["ads"][0]["ad"] == "The Toast at Dinner", "hosted import_results")
            dg = data(await c.call_tool("research_digest", {}))
            ok(dg["counts"].get("ad") == 3 and dg["counts"].get("result") and "**A1**" in dg["digest_md"],
               "hosted research_digest from member data", str(dg["counts"]))
            g = data(await c.call_tool("generate_ideas", {"n": 3}))
            e1 = g["evidence"][0]["id"]
            cards = [{"title": f"T{i}", "engine": eng, "logline": f"Original plot {i}: a ferry ticket and a lost "
                      f"recipe card {i}", "hooks": [{"line": f"Give it back, Mara{i}!", "action": f"she grabs the ferry ticket {i} from his hand"}, f"b{i} he slams the recipe box", f"c{i} who took it?"],
                      "why": [{"point": "proof", "cite": [e1]}], "product_role": "proof", "cast": "two friends",
                      "setting": "a ferry", "length_s": 60, "risk": "-", "buyer": "women 35-60 buying for a friend",
                      "purchase_trigger": "the friend opens the gift on the ferry", "who_it_is_for": "gift: a friend",
                      "product_is_plot": True}
                     for i, eng in enumerate(["rivalry", "betrayal", "grief_loss"])]
            d = data(await c.call_tool("save_ideas", {"cards": cards}))
            ok(d.get("ok") and len(d["saved"]) == 3, "hosted save_ideas", str(d)[:100])
            d = data(await c.call_tool("review_ideas", {"action": "decide", "decisions": [{"id": "I2",
                                                                                            "decision": "approve"}]}))
            sh = data(await c.call_tool("start_here", {"stage": "script"}))
            ok([x["id"] for x in d["approved"]] == ["I2"] and [x["id"] for x in sh["approved_ideas"]] == ["I2"],
               "hosted review_ideas decide -> start_here script shows the approved idea")
        async with client(url, key, sc=FAKE_SC) as c:
            d = data(await c.call_tool("scrape_ads", {"query": "gift", "mode": "brand"}))
            ok(d["key_present"] and d["plan"]["requests"][0]["params"].get("query") == "gift",
               "hosted scrape_ads sees X-ScrapeCreators-Key")
            d2 = data(await c.call_tool("scrape_ads", {"query": "gift", "dry_run": False}))
            sh = data(await c.call_tool("start_here", {}))
            ok(d2.get("calls") == 0 and any("offline" in e for e in d2["errors"]) and sh["optional_keys"]["scrapecreators"],
               "hosted live scrape: offline guard, no network")
            ok(FAKE_SC not in json.dumps([d, d2, sh]), "ScrapeCreators key never echoed")

        # ---------------- isolation: another member sees no budget for the same slug
        async with client(url, other_key) as c:
            d = data(await c.call_tool("budget", {"action": "status", "slug": "the-toast"}))
            ok(d["approved"] is False, "budgets are per member")
            d = data(await c.call_tool("my_style", {}))
            ok(d["exists"] is False, "STYLE.md is per member")
            d = data(await c.call_tool("research_digest", {}))
            r = data(await c.call_tool("review_ideas", {}))
            ok(not d["counts"] and r["cards"] == [], "research workspace + ideas are per member")

        # ---------------- revoke -> 401
        rc, out = admin(env, "revoke", "test-member")
        ok(rc == 0, "admin revoke", out.strip())
        r = httpx2.post(url, json=init, headers={**hdr, "Authorization": f"Bearer {key}"})
        ok(r.status_code == 401, "revoked key -> 401", str(r.status_code))
        rc, out = admin(env, "list")
        print(out.strip())
        rc, out = admin(env, "usage", "test-member", "--limit", "5")
        u = json.loads(out)
        print("[usage summary]", json.dumps(u["summary"]))
        print("[usage recent]", json.dumps(u["recent"][:3]))
        ok(u["summary"] and u["summary"][0]["calls"] >= 20, "usage log rows per call")
        raw = b"".join(p.read_bytes() for p in (tmp / "data").glob("studio.db*"))
        ok(FAKE_KIE.encode() not in raw and FAKE_OLD.encode() not in raw and FAKE_OAI.encode() not in raw
           and FAKE_SC.encode() not in raw and key.encode() not in raw,
           "DB holds no provider keys and no plaintext member key")
        con = sqlite3.connect(tmp / "data" / "studio.db")
        provs = {r[0] for r in con.execute("SELECT DISTINCT provider FROM usage WHERE provider IS NOT NULL")}
        print("[usage providers]", sorted(provs))
        ok(provs >= {"kie", "openai", "manual"} and GONE not in provs, "usage log rows record the image provider")
        rows = con.execute("SELECT status, SUM(credits) FROM ledger GROUP BY status").fetchall()
        print("[ledger]", rows, "(only offline-blocked image attempts, zeroed)")
        ok(all(st == "failed" and cr == 0 for st, cr in rows), "ledger holds no billed or reserved paid calls")
        con.close()
    finally:
        srv.terminate()
        srv.wait(10)

    # ---------------- the local kit, installed the way a member would (files from local_kit)
    proj = tmp / "member-project"
    for path, text in kit["files"].items():
        (proj / path).parent.mkdir(parents=True, exist_ok=True)
        (proj / path).write_text(text)
    clips = proj / "ads" / "the-toast" / "clips"
    clips.mkdir(parents=True)
    for i, (src, hz) in enumerate((("testsrc2", 440), ("testsrc", 660))):
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"{src}=s=480x854:r=24:d=4",
                        "-f", "lavfi", "-i", f"sine=f={hz}:d=4:beep_factor=4", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-shortest", str(clips / f"T{i + 1}.mp4")], check=True)
    edl = proj / "ads" / "the-toast" / "edit" / "edl.json"
    edl.parent.mkdir(parents=True)
    edl.write_text(json.dumps({"canvas": {"w": 480, "h": 854, "fps": 24}, "main": [
        {"id": "T1", "src": "../clips/T1.mp4", "in": 0.5, "out": 3.0}, {"id": "T2", "src": "../clips/T2.mp4", "in": 0.0, "out": 2.5}]}))
    kenv = {k: v for k, v in os.environ.items() if k not in ("KIE_API_KEY", "PYTHONPATH")}

    def kit_run(*a):
        r = subprocess.run([PY, "-m", "drama_kit", *a], cwd=proj, env=kenv, capture_output=True, text=True)
        ok(r.returncode == 0, "kit " + a[0], (r.stderr or "")[-300:])
        return json.loads(r.stdout)
    r = kit_run("cut", str(edl))
    print(f"[kit cut] {r['clips']} clips, {r['duration_s']}s")
    r = kit_run("sync", str(edl.parent / "clean.mp4"))
    print("[kit sync]", [(x["id"], x.get("vid_off"), x.get("aud_off")) for x in r["clips"]], "in_sync:", r["in_sync"])
    ok(r["in_sync"], "kit sync: every clip 0.00")
    (edl.parent / "cues.json").write_text(json.dumps({"cues": [{"at": 0.2, "end": 1.4, "text": "You came empty-handed."},
                                                               {"at": 1.6, "end": 3.0, "text": "Again."}]}))
    song = proj / "song.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:d=2", str(song)], check=True)
    r = kit_run("music", str(edl.parent / "clean.mp4"), str(song), str(edl.parent / "clean-music.mp4"), "--fade-in", "0.5")
    print("[kit music]", r["duration_s"], r["loudness"])
    ok(abs(r["duration_s"] - r["video_s"]) < 0.05 and r["looped"], "kit music: looped bed, trimmed to the video")
    r = kit_run("music", "--list")
    ok(len(r["presets"]) == 6 and r["presets"][0]["id"] == "story-ill-tell", "kit music --list (presets from the installed package)")
    r = kit_run("music", str(edl.parent / "clean.mp4"), str(edl.parent / "clean-preset.mp4"), "--preset", "story-ill-tell",
                "--payoff-at", "3")
    print("[kit music --preset]", r["start_at"], r["payoff"]["note"], r["loudness"]["music_under_dialogue_db"])
    ok(abs(r["duration_s"] - r["video_s"]) < 0.05 and r["start_at"] == 64.0 and r["preset"]["id"] == "story-ill-tell",
       "kit music --preset --payoff-at: swell lands at 3 s")
    r = kit_run("burn", str(edl.parent / "clean.mp4"), str(edl.parent / "cues.json"), str(proj / "final.mp4"))
    print("[kit burn]", r["size"], r["renderer"])
    r = kit_run("pack", str(proj / "final.mp4"))
    print(f"[kit pack] {r['windows']} windows, {r['shots']} shots")
    r = kit_run("speech", str(clips / "T1.mp4"))
    ok(r["mode"] == "silencedetect" and r["spans"], "kit speech (silencedetect spans)", str(r["spans"][:2]))
    r = kit_run("frames", str(edl.parent / "clean.mp4"), "--cuts")
    ok(len(r["cuts"]) == 1 and pathlib.Path(r["cuts"][0]["strip"]).is_file(), "kit frames --cuts")
    r = kit_run("frames", "--edl", str(edl))
    ok(len(r["clips"]) == 2 and pathlib.Path(r["clips"][0]["in_frame"]).is_file(), "kit frames --edl")
    # production tools from the installed kit files (synthetic media)
    ok(all(f"drama_kit/{n}.py" in kit["files"] for n in ("phone_insert", "deflash", "voice_clip", "roomtone", "final_check")),
       "local_kit ships phone_insert, deflash, voice_clip, roomtone, final_check")
    shot = proj / "screen.png"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=white:s=390x844:d=1",
                    "-frames:v", "1", str(shot)], check=True)
    r = kit_run("phone", str(proj / "phone.mp4"), "--screen", str(shot), "--edl", str(edl), "--secs", "2")
    ok(r["plate"] == "mock" and r["size"] == "480x854" and r["frames"] == 48, "kit phone (mock, canvas from the EDL)")
    r = kit_run("deflash", str(edl.parent / "clean.mp4"), "--report")
    ok(r["fixed"] == [], "kit deflash --report (clean cut: nothing to fix)")
    r = kit_run("roomtone", str(clips / "T1.mp4"), str(proj / "tone.wav"), "--tone-only", str(proj / "tone.wav"), "--secs", "3")
    ok(pathlib.Path(r["out"]).is_file(), "kit roomtone --tone-only")
    r = kit_run("check", str(proj / "final.mp4"), "--cues", str(edl.parent / "cues.json"), "--caption-y", "0.72")
    ok(r["verdict"] in ("PASS", "WARN", "FAIL") and any(x["check"] == "flash" for x in r["checks"]), "kit check",
       " | ".join(r["lines"][:4]))
    print(f"\nALL TESTS PASSED (no paid calls; temp dir {tmp})")


if __name__ == "__main__":
    asyncio.run(main())
