"""Local stdio mode test. ZERO paid calls: the server runs with DRAMA_STUDIO_OFFLINE=1 (every Kie/OpenAI call and
file upload refuses), keys are absent or fake, and live calls only happen where a refusal or the offline guard stops them.

  uv run python tests/stdio_test.py

Launches `uv run drama-studio` (no args = stdio) with a temp DRAMA_STUDIO_HOME through the official mcp stdio client,
exactly the way an MCP client config launches it.
"""
import asyncio, json, os, pathlib, shutil, sqlite3, subprocess, sys, tempfile

from mcp import Client, StdioServerParameters

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONTENT = ROOT / "src" / "drama_studio" / "content"
UV = shutil.which("uv") or str(pathlib.Path.home() / ".hermes" / "bin" / "uv")
FAKE = {"KIE_API_KEY": "test-fake-kie-key-1111", "OPENAI_API_KEY": "test-fake-openai-key-1111"}
GONE = "gem" + "ini"   # the removed review/image provider (spelled out of grep's way)
OLD_KEY = "test-old-unused-key-2222"   # an extra key line left in an old keys.env must be ignored
PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63f8cf"
                    "c0f01f0005000201a5b1d6a10000000049454e44ae426082")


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
        sys.stdout.flush(); os._exit(1)  # a SystemExit inside the stdio client only shows up as an exception group


def server(home, keys=None):
    env = {"DRAMA_STUDIO_HOME": str(home), "DRAMA_STUDIO_OFFLINE": "1", "PATH": os.environ.get("PATH", ""),
           "HOME": os.environ.get("HOME", ""), "UV_NO_PROGRESS": "1", **(keys or {})}
    return Client(StdioServerParameters(command=UV, args=["run", "--quiet", "--project", str(ROOT), "drama-studio"],
                                        env=env, cwd=str(ROOT)))


def make_clips(d):
    d.mkdir(parents=True, exist_ok=True)
    for i, (src, hz) in enumerate((("testsrc2", 440), ("testsrc", 660))):
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"{src}=s=480x854:r=24:d=4",
                        "-f", "lavfi", "-i", f"sine=f={hz}:d=4:beep_factor=4", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-shortest", str(d / f"T{i + 1}.mp4")], check=True)


def cli(home, *args, stdin=""):
    env = {"DRAMA_STUDIO_HOME": str(home), "PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", ""),
           "UV_NO_PROGRESS": "1"}
    return subprocess.run([UV, "run", "--quiet", "--project", str(ROOT), "drama-studio", *args], env=env, cwd=str(ROOT),
                          input=stdin, capture_output=True, text=True, timeout=300, start_new_session=True)


def keys_cli_checks(tmp):
    """setup + keys show only Kie and OpenAI; an old keys.env with an extra provider line still works."""
    kh = tmp / "keys-home"
    kh.mkdir()
    (kh / "keys.env").write_text(f"KIE_API_KEY=test-file-kie-3333\n{GONE.upper()}_API_KEY={OLD_KEY}\n")
    r = cli(kh, "keys")
    line = r.stdout.strip()
    ok(r.returncode == 0 and line.startswith("Keys: kie set, openai missing") and line.count(",") == 1,
       "keys: only kie and openai, old extra key line ignored", line[:60])
    r = cli(kh, "setup", stdin="\ntest-file-openai-4444\n")
    out = r.stdout + r.stderr
    ok(r.returncode == 0 and "KIE_API_KEY" in out and "OPENAI_API_KEY" in out and out.count("[saved]") +
       out.count("[not set]") == 2 and GONE not in out.lower(), "setup prompts for kie and openai only",
       out.strip().splitlines()[-1][:70])
    saved = (kh / "keys.env").read_text()
    ok("KIE_API_KEY=test-file-kie-3333" in saved and "OPENAI_API_KEY=test-file-openai-4444" in saved
       and OLD_KEY not in saved, "setup keeps kie, adds openai, drops the unused old line")


async def main():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="drama-studio-stdio-"))
    keys_cli_checks(tmp)
    home = tmp / "home"
    proj = tmp / "project"
    script = (CONTENT / "example-script.md").read_text()
    facts = (CONTENT / "example-FACTS.md").read_text()
    face = proj / "ads" / "the-toast" / "refs" / "maya-face.png"
    face.parent.mkdir(parents=True)
    face.write_bytes(PNG)
    clips = proj / "ads" / "the-toast" / "clips"
    make_clips(clips)

    # ---------------- no provider keys at all
    async with server(home) as c:
        tools = sorted(t.name for t in (await c.list_tools()).tools)
        print("tools:", tools)
        ok({"cut", "sync_check", "captions", "review_pack", "download", "words", "frames", "list_models", "render_clip", "make_image",
            "start_here", "estimate", "budget", "find_stories", "research_product", "breakdown_ad", "remix_plan",
            "originality_check"} <= set(tools), f"stdio list_tools ({len(tools)}) incl. local edit + research tools")
        d = data(await c.call_tool("start_here", {}))
        ok(d["mode"] == "local" and d["member"] == "local" and d["next"]["stage"] == "research", "start_here (local mode)",
           d["workflow"])
        ok(d["keys"] == {"kie": False, "openai": False} and "KIE_API_KEY" in d["note"],
           "start_here sees no keys, points at the env block", d["note"][:80])
        ok(any("any model id" in r for r in d["hard_rules"]), "start_here: models are your choice")
        ed = data(await c.call_tool("start_here", {"stage": "edit"}))
        ok("cut" in ed["current"]["tools"] and "local_kit" not in ed["current"]["tools"], "edit stage uses the cut tool")
        ok({"words", "frames", "review_pack"} <= set(ed["current"]["tools"]) and "Your AI edits it" in ed["current"]["do"]
           and "drama://guide/editing" in ed["current"]["read"], "edit stage is agent-led and points to the guide")
        rv = data(await c.call_tool("start_here", {"stage": "review"}))["current"]
        ok(rv.get("agent_led") is True and rv.get("needs_key") is False and "drama://guide/review" in rv["read"]
           and {"review_pack", "frames", "words", "sync_check"} <= set(rv["tools"]) and "BLOCKER/MAJOR/MINOR" in rv["do"]
           and "No API key needed" in rv["do"], "review stage is agent-led, needs no key", ",".join(rv["tools"]))
        pl = data(await c.call_tool("start_here", {"stage": "pilot"}))["current"]
        ok("drama://guide/review" in pl["do"], "pilot stage reviews with the same guide")
        prompts = [p.name for p in (await c.list_prompts()).prompts]
        ok("edit_video" in prompts and "review_video" in prompts, "edit_video + review_video prompts listed", str(prompts))
        rp = (await c.get_prompt("review_video", {"slug": "the-toast"})).messages[0].content.text
        ok("ads/the-toast/" in rp and "review_pack" in rp and "BLOCKER" in rp and "subagents" in rp,
           "get_prompt review_video carries the review guide")
        rg = (await c.read_resource("drama://guide/review")).contents[0].text
        ok("# Review guide" in rg and "sync_check" in rg and "BLOCKER" in rg and "MINOR" in rg and "dry_run" in rg
           and "can't hear the audio" in rg, "resource drama://guide/review")
        gp = await c.get_prompt("edit_video", {"slug": "the-toast"})
        gtxt = gp.messages[0].content.text
        ok("ads/the-toast/" in gtxt and "edl.json" in gtxt and "sync_check" in gtxt and "frames" in gtxt,
           "get_prompt edit_video carries the editing guide")
        g = (await c.read_resource("drama://guide/editing")).contents[0].text
        ok("# Editing guide" in g and "-nostdin" in g and "1080x1920" in g, "resource drama://guide/editing")
        # ---------------- research tools (free, no keys; network blocked by DRAMA_STUDIO_OFFLINE)
        rs = data(await c.call_tool("start_here", {"stage": "research"}))
        ok(rs["current"]["tools"] == ["research_product", "find_stories", "breakdown_ad", "remix_plan"]
           and rs["next"]["stage"] == "setup" and rs["workflow"].startswith("research -> setup"),
           "start_here: research is the first stage", rs["workflow"][:40])
        ok("research" in prompts and "remix_plan" in prompts, "research + remix_plan prompts listed")
        rr = (await c.read_resource("drama://guide/research")).contents[0].text
        ok("# Research guide" in rr and "originality_check" in rr and "facebook.com/ads/library" in rr,
           "resource drama://guide/research")
        se = (await c.read_resource("drama://story-engines")).contents[0].text
        ok(se.count("\n## ") == 12 and "How the product can drive the plot" in se, "resource drama://story-engines (12)")
        pr = (await c.get_prompt("research", {"product": "engraved necklace"})).messages[0].content.text
        ok("engraved necklace" in pr and "find_stories" in pr and "Story engines" in pr, "get_prompt research")
        fs = data(await c.call_tool("find_stories", {"keywords": "gift, grandma"}))
        ok(fs.get("blocked") and fs["stories"] == [] and "offline" in fs["reason"] and fs["fallback"]["json_urls"],
           "find_stories offline: blocked -> URLs for the agent, nothing invented", fs["fallback"]["json_urls"][0][:70])
        lst = {"kind": "Listing", "data": {"children": [{"kind": "t3", "data": {
            "id": "a1", "title": "My MIL screamed at my wedding and my husband finally cut her off",
            "selftext": "Turns out she planned it with my sister in law.", "score": 900, "num_comments": 400,
            "subreddit": "JUSTNOMIL", "permalink": "/r/JUSTNOMIL/comments/a1/x/"}}]}}
        fs = data(await c.call_tool("find_stories", {"keywords": "wedding", "reddit_json": json.dumps(lst)}))
        ok(fs["count"] == 1 and "in_law" in fs["stories"][0]["engines"] and fs["stories"][0]["drama_score"] > 30,
           "find_stories ranks pasted reddit_json", f"drama {fs['stories'][0]['drama_score']}")
        d = data(await c.call_tool("research_product", {"product": "engraved necklace",
                                                        "url": "https://www.amazon.com/dp/B0ABCDEFGH"}))
        ok(d.get("needs_text") and any("filterByStar=critical" in u["url"] for u in d["urls"]),
           "research_product without text: plan with exact URLs")
        rev = ("5 stars. Bought it for my mom's birthday and she cried. She never takes it off.\n\n"
               "1 star. Looked cheap and broke after two weeks. Not worth the price.\n\n"
               "5 stars. In memory of my grandmother who passed away. I keep her close every day.")
        d = data(await c.call_tool("research_product", {"product": "engraved necklace", "text": rev,
                                                        "project_dir": str(proj)}))
        ok(d.get("facts_path", "").endswith("FACTS.md") and pathlib.Path(d["facts_path"]).is_file()
           and d["gift_occasions"] and d["objections"] and not d["proof_claims"],
           "research_product with text: FACTS draft written, no invented proof", d.get("facts_path", d.get("error")))
        d2 = data(await c.call_tool("research_product", {"product": "engraved necklace", "text": rev,
                                                         "project_dir": str(proj)}))
        ok(d2["facts_path"].endswith("FACTS.draft.md"), "existing FACTS.md is never overwritten")
        ref_vid = proj / "refs-src" / "ref.mp4"
        ref_vid.parent.mkdir(parents=True)
        parts = []
        for i, (src, du) in enumerate((("testsrc=s=360x640:r=24", 2), ("color=c=blue:s=360x640:r=24", 2),
                                       ("testsrc2=s=360x640:r=24", 2))):
            pp = ref_vid.parent / f"p{i}.mp4"
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"{src}:d={du}", "-f",
                            "lavfi", "-i", f"sine=f=300:d={du}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a",
                            "aac", "-ar", "44100", "-shortest", str(pp)], check=True)
            parts.append(pp)
        (ref_vid.parent / "l.txt").write_text("".join(f"file '{x}'\n" for x in parts))
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i",
                        str(ref_vid.parent / "l.txt"), "-c", "copy", str(ref_vid)], check=True)
        b = data(await c.call_tool("breakdown_ad", {"source": str(ref_vid), "project_dir": str(proj)}))
        print("[breakdown_ad]", b.get("stats"), b.get("error", ""))
        ok(b.get("shots") == 3 and pathlib.Path(b["breakdown_md"]).is_file() and pathlib.Path(b["shots_sheet"]).is_file()
           and b["dir"].endswith("research/ref"), "breakdown_ad on a local video: 3 shots, files in research/<slug>/")
        d = data(await c.call_tool("breakdown_ad", {"source": "https://www.tiktok.com/@x/video/7300000000000000002",
                                                    "project_dir": str(proj)}))
        ok("offline" in d.get("error", ""), "breakdown_ad URL: download blocked offline with a clear error")
        rp = data(await c.call_tool("remix_plan", {"breakdown_path": b["breakdown_json"],
                                                   "facts_path": d2["facts_path"], "target_s": 40}))
        ok(len(rp.get("skeleton", [])) == 6 and len({x["engine"] for x in rp["directions"]}) == 3 and rp["rules"],
           "remix_plan: skeleton + 3 directions on different engines", str([x["engine"] for x in rp["directions"]]))
        ref_txt = proj / "refs-src" / "ref.txt"
        ref_txt.write_text("You came to my wedding in white and smiled like you had already won the whole day.")
        oc = data(await c.call_tool("originality_check", {
            "script_text": "BEAT 1: Hall\nMAGGIE: You came to my wedding in white and smiled like you had already won.",
            "reference_path": str(ref_txt)}))
        ok(oc["verdict"] == "too_close" and oc["results"][0]["lines_to_rewrite"], "originality_check: too_close")
        sc = data(await c.call_tool("script_check", {"script_text": script, "facts_text": facts,
                                                     "reference_path": str(ref_txt)}))
        ok(not sc["fails"] and sc["originality"]["verdict"] == "original", "script_check + reference: example is original")
        d = data(await c.call_tool("list_models", {}))
        ok("any model id" in d["note"] and "seedance-2.5" in d["video"], "list_models: recommended + any id", d["note"][:60])
        ok(set(d["image"]) == {"kie", "openai"} and GONE not in json.dumps(d).lower(),
           "list_models: image providers kie + openai only")

        d = data(await c.call_tool("script_check", {"script_text": script, "facts_text": facts}))
        ok(d["ok"] and not d["fails"], "script_check on the example: no FAIL")
        e = data(await c.call_tool("estimate", {"script_text": script}))
        print("\n[estimate]\n" + e["text"])
        ok(e["budget_credits"] > 0 and e["slug"] == "the-toast" and not e["cost_unknown"], "estimate (Stop 1)")
        ok(not any(GONE in k.lower() for k in e) and GONE not in (e["text"] + e["stop1_md"]).lower()
           and e["budget_credits"] == -(-e["kie_credits"] // 10) * 10, "estimate has no extra review line; budget = Kie total",
           f"{e['kie_credits']} -> {e['budget_credits']} cr")
        budget_cr = e["budget_credits"]
        u = data(await c.call_tool("estimate", {"script_text": script, "dialogue_model": "acme/talker-9"}))
        ok(u["cost_unknown"] == ["acme/talker-9"] and u["warnings"] and "COST UNKNOWN" in u["text"]
           and "WARNING" in u["stop1_md"], "estimate with an unknown model: allowed, warns cost unknown",
           u["warnings"][0][:70])
        u2 = data(await c.call_tool("estimate", {"script_text": script, "dialogue_model": "acme/talker-9",
                                                 "credits_per_second": {"acme/talker-9": 20}}))
        ok(not u2["cost_unknown"] and u2["budget_credits"] > 0
           and any(t["model"] == "acme/talker-9" and t["credits"] for t in u2["takes"]),
           "estimate with credits_per_second prices the unknown model", f"{u2['budget_credits']} cr")

        clip = {"slug": "the-toast", "clip_id": "T6", "model": "seedance-2.5", "duration": 15, "resolution": "480p",
                "prompt": "Dining room, night. Dad opens the small box...", "image_urls": [str(face)]}
        d = data(await c.call_tool("render_clip", clip))
        ok(d["dry_run"] and d["budget_ok"] is False and "no approved budget" in d["budget_reason"],
           "render_clip dry_run before Stop 1: budget_ok false")
        d = data(await c.call_tool("budget", {"action": "approve", "slug": "the-toast", "credits": budget_cr}))
        ok(d.get("error") == "refused", "budget approve refuses without member_confirmed")
        d = data(await c.call_tool("budget", {"action": "approve", "slug": "the-toast", "credits": budget_cr,
                                              "member_confirmed": True}))
        ok(d["approved"] and d["left_credits"] == budget_cr, "budget approve with member_confirmed=true", f"{budget_cr} cr")

        d = data(await c.call_tool("render_clip", clip))
        print("[render_clip dry_run]", json.dumps({k: d["plan"][k] for k in ("credits", "billing", "pad_url", "image_urls")}))
        ok(d["dry_run"] and d["budget_ok"] is True and d["plan"]["image_urls"] == [str(face.resolve())],
           "render_clip dry_run inside the budget, local path accepted as a ref")
        d = data(await c.call_tool("render_clip", {**clip, "dry_run": False}))
        ok(d.get("error") == "refused" and "KIE_API_KEY" in d["reason"], "render_clip live refuses without KIE_API_KEY",
           d["reason"][:60])
        d = data(await c.call_tool("render_clip", {**clip, "image_urls": [str(tmp / "nope.png")]}))
        ok("no such file" in d.get("error", ""), "render_clip rejects a missing local file")

        unk = {**clip, "clip_id": "T7", "model": "acme/video-x", "duration": 10}
        d = data(await c.call_tool("render_clip", unk))
        ok(d["dry_run"] and d["plan"]["credits"] is None and d["budget_ok"] is None and "cost unknown" in d["warning"]
           and d["plan"]["kie_model"] == "acme/video-x" and "extra_input" in d["model_note"],
           "unknown model dry_run: allowed, warns cost unknown", d["warning"][:60])
        d = data(await c.call_tool("render_clip", {**unk, "dry_run": False}))
        ok(d.get("error") == "refused" and "cost unknown" in d["reason"] and "credits_per_second" in d["reason"],
           "unknown model live refuses without a price")
        d = data(await c.call_tool("render_clip", {**unk, "credits_per_second": 10, "extra_input": {"seed": 7}}))
        ok(d["dry_run"] and d["plan"]["credits"] == 100 and d["budget_ok"] is True and d["plan"]["extra_input"] == {"seed": 7},
           "unknown model + credits_per_second passes the budget check (dry run)", d["plan"]["billing"])
        d = data(await c.call_tool("render_clip", {**unk, "credits_per_second": 10, "dry_run": False}))
        ok(d.get("error") == "refused" and "KIE_API_KEY" in d["reason"], "...and live then only stops at the missing key")
        d = data(await c.call_tool("render_clip", {**unk, "credits_per_second": 1000}))
        ok(d["budget_ok"] is False and "over budget" in d["budget_reason"], "unknown model priced over budget: budget_ok false")

        d = data(await c.call_tool("make_image", {"provider": "manual", "prompt": "portrait", "image_urls": [str(face)]}))
        ok(d["provider"] == "manual" and d["attach"] == [str(face.resolve())] and d["credits"] == 0,
           "make_image manual: free, local ref path accepted")
        img = {"slug": "the-toast", "ref_id": "maya-face", "prompt": "portrait of Maya", "image_urls": [str(face)],
               "project_dir": str(proj)}
        for prov, env_name in (("kie", "KIE_API_KEY"), ("openai", "OPENAI_API_KEY")):
            d = data(await c.call_tool("make_image", {**img, "provider": prov}))
            ok(d["dry_run"] and d["budget_ok"] is True and d["key_present"] is False, f"make_image {prov} dry_run",
               f"{d['plan']['model']}: {d['plan']['credits']} cr")
            d = data(await c.call_tool("make_image", {**img, "provider": prov, "dry_run": False}))
            ok(d.get("error") == "refused" and env_name in d["reason"], f"make_image {prov} live refuses without {env_name}")
        d = data(await c.call_tool("make_image", {**img, "provider": GONE}))
        ok("unknown provider" in d.get("error", "") and "kie, openai, manual" in d["error"],
           f"make_image provider={GONE} rejected as unknown", d.get("error", "")[:70])
        d = data(await c.call_tool("make_image", {**img, "provider": "openai", "model": "acme-image-9"}))
        ok(d["plan"]["credits"] is None and "usd_per_image" in d["warning"], "make_image unknown openai model warns")
        d = data(await c.call_tool("make_image", {**img, "provider": "openai", "model": "acme-image-9",
                                                  "dry_run": False}))
        ok(d.get("error") == "refused" and "cost unknown" in d["reason"], "make_image unknown model live refuses w/o price")
        d = data(await c.call_tool("make_image", {**img, "provider": "openai", "model": "acme-image-9",
                                                  "usd_per_image": 0.1}))
        ok(d["plan"]["credits"] == 22 and d["budget_ok"] is True, "make_image usd_per_image override priced",
           d["plan"]["billing"])
        d = data(await c.call_tool("make_image", {**img, "provider": "kie", "model": "acme/image-z", "credits": 6}))
        ok(d["plan"]["credits"] == 6 and d["plan"]["kie_model"] == "acme/image-z", "make_image kie any model id + credits")

        cut_out = proj / "ads" / "the-toast" / "edit" / "clean.mp4"
        ok(not any(GONE in t for t in tools), f"no {GONE}_review tool")

        # ---------------- edit tools on synthetic ffmpeg clips
        edl = proj / "ads" / "the-toast" / "edit" / "edl.json"
        edl.parent.mkdir(parents=True, exist_ok=True)
        edl.write_text(json.dumps({"canvas": {"w": 480, "h": 854, "fps": 24}, "main": [
            {"id": "T1", "src": "../clips/T1.mp4", "in": 0.5, "out": 3.0},
            {"id": "T2", "src": "../clips/T2.mp4", "in": 0.0, "out": 2.5}]}))
        d = data(await c.call_tool("cut", {"edl_path": str(edl)}))
        ok(d.get("clips") == 2 and pathlib.Path(d["out"]).resolve() == cut_out.resolve() and cut_out.is_file(), "cut tool",
           f"{d.get('duration_s')}s {d.get('error', '')}")
        d = data(await c.call_tool("sync_check", {"video": str(cut_out)}))
        print("[sync_check]", [(x["id"], x.get("vid_off"), x.get("aud_off")) for x in d["clips"]])
        ok(d["in_sync"] and "drama://guide/review" in d["next"], "sync_check tool: every clip 0.00, next = agent review")
        fin = proj / "out" / "final.mp4"
        d = data(await c.call_tool("captions", {"video": str(cut_out), "out": str(fin),
                                                "cues": [{"at": 0.2, "end": 1.4, "text": "You came empty-handed."},
                                                         {"at": 1.6, "end": 3.0, "text": "Again."}]}))
        ok(fin.is_file() and "error" not in d, "captions tool (burn)", json.dumps(d)[:300])
        d = data(await c.call_tool("review_pack", {"video": str(fin)}))
        ok("error" not in d and d.get("windows", 0) >= 1, "review_pack tool", f"{d.get('windows')} windows")
        # ---------------- agent-led editing helpers: words, frames (local paths the agent opens)
        t3 = clips / "T3.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=480x854:r=24:d=4",
                        "-f", "lavfi", "-i", "sine=f=500:d=4,volume='between(t,1,2.5)':eval=frame", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(t3)], check=True)
        d = data(await c.call_tool("words", {"video": str(t3), "engine": "silence"}))
        sp = d.get("spans", [])
        print("[words silence]", sp)
        ok(d.get("mode") == "silencedetect" and len(sp) == 1 and abs(sp[0]["s"] - 1.0) < 0.15
           and abs(sp[0]["e"] - 2.5) < 0.15 and pathlib.Path(d["out"]).is_file(),
           "words (silencedetect): one speech span ~1.0-2.5 s, json path returned", d.get("out", d.get("error", "")))
        d = data(await c.call_tool("words", {"video": str(t3)}))
        ok(d.get("mode") in ("silencedetect", "faster-whisper") and "error" not in d, "words engine=auto", d.get("mode"))
        d = data(await c.call_tool("frames", {"edl_path": str(edl)}))
        pngs = [x[k] for x in d.get("clips", []) for k in ("in_frame", "out_frame")]
        ok(len(pngs) == 4 and all(pathlib.Path(x).is_absolute() and pathlib.Path(x).is_file() for x in pngs),
           "frames edl_path: in/out frame per clip, absolute PNG paths", d.get("error", d.get("outdir", "")))
        d = data(await c.call_tool("frames", {"video": str(cut_out), "cuts": True}))
        cs = d.get("cuts", [])
        print("[frames cuts]", [(x["t"], x["from"], x["to"]) for x in cs])
        ok(d.get("cut_source") == "log" and len(cs) == 1 and abs(cs[0]["t"] - 2.5) < 0.05 and cs[0]["from"] == "T1"
           and all(pathlib.Path(cs[0][k]).is_file() for k in ("last_before", "first_after", "strip")),
           "frames cuts=true: last/first frame + strip at the cut from the timeline log", d.get("error", ""))
        d = data(await c.call_tool("frames", {"video": str(fin), "times": [0.5, 1.0, 99]}))
        fr = d.get("frames", [])
        ok(len(fr) == 3 and all(pathlib.Path(x["png"]).is_file() for x in fr), "frames times (clamped past the end)",
           str([x["t"] for x in fr]))
        d = data(await c.call_tool("frames", {"video": str(fin)}))
        ok("times" in d.get("error", ""), "frames without times/cuts/edl: clear error")
        d = data(await c.call_tool("review_pack", {"video": str(cut_out)}))
        ok(d.get("sheets") and all(pathlib.Path(x).is_absolute() and pathlib.Path(x).is_file() for x in d["sheets"]),
           "review_pack returns absolute sheet paths to open")

        d = data(await c.call_tool("cut", {"edl_path": str(tmp / "missing.json")}))
        ok("not found" in d.get("error", ""), "cut reports a missing EDL as an error (never raises)")
        d = data(await c.call_tool("download", {"url": "https://example.com/x.mp4", "out": str(tmp / "x.mp4")}))
        ok("offline" in d.get("error", ""), "download blocked offline")

    # ---------------- fake keys present: gates still hold, offline guard stops network, keys never echoed
    async with server(home, FAKE) as c:
        d = data(await c.call_tool("start_here", {"stage": "refs"}))
        ok(d["keys"] == {"kie": True, "openai": True}, "keys from env are seen (not echoed)")
        d = data(await c.call_tool("budget", {"action": "status", "slug": "the-toast"}))
        ok(d["approved"] and d["approved_credits"] == budget_cr, "budget persists in DRAMA_STUDIO_HOME across restarts")
        d = data(await c.call_tool("render_clip", {**clip, "dry_run": False}))
        ok("not billed" in d.get("error", "") and "offline" in d.get("reason", ""),
           "render_clip live with local ref: upload blocked offline, not billed", d.get("reason", "")[:60])
        d = data(await c.call_tool("render_clip", {**clip, "image_urls": [], "dry_run": False, "duration": 30,
                                                   "resolution": "1080p"}))
        ok(d.get("error") == "refused" and "over budget" in d["reason"], "render_clip over budget refused")
        d2 = data(await c.call_tool("make_image", {**img, "provider": "openai", "dry_run": False}))
        ok("not billed" in d2.get("error", ""), "make_image openai live: offline guard, not billed")
        d3 = data(await c.call_tool("budget", {"action": "kie_credits"}))
        ok("offline" in d3.get("error", ""), "kie_credits blocked offline")
        blob = json.dumps([d, d2, d3])
        ok(not any(v in blob for v in FAKE.values()), "provider keys never echoed")
        d = data(await c.call_tool("budget", {"action": "status", "slug": "the-toast"}))
        ok(d["spent_credits"] == 0, "nothing billed")

    db = home / "studio.db"
    ok(db.is_file(), "ledger lives in DRAMA_STUDIO_HOME/studio.db")
    raw = b"".join(p.read_bytes() for p in home.glob("studio.db*"))
    ok(not any(v.encode() in raw for v in FAKE.values()), "DB holds no provider keys")
    con = sqlite3.connect(db)
    rows = con.execute("SELECT status, SUM(credits) FROM ledger GROUP BY status").fetchall()
    members = {r[0] for r in con.execute("SELECT DISTINCT member FROM usage")}
    con.close()
    print("[ledger]", rows, "[usage members]", members)
    ok(all(st == "failed" and cr == 0 for st, cr in rows) and members == {"local"}, "ledger: no billed/reserved calls")
    print(f"\nALL STDIO TESTS PASSED (no paid calls; temp dir {tmp})")


if __name__ == "__main__":
    asyncio.run(main())
