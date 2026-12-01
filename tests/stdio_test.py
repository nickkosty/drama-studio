"""Local stdio mode test. ZERO paid calls: the server runs with DRAMA_STUDIO_OFFLINE=1 (every Kie/Gemini/OpenAI call and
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
FAKE = {"KIE_API_KEY": "test-fake-kie-key-1111", "GEMINI_API_KEY": "test-fake-gemini-key-1111",
        "OPENAI_API_KEY": "test-fake-openai-key-1111"}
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


async def main():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="drama-studio-stdio-"))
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
            "start_here", "estimate", "budget"} <= set(tools), f"stdio list_tools ({len(tools)}) incl. local edit tools")
        d = data(await c.call_tool("start_here", {}))
        ok(d["mode"] == "local" and d["member"] == "local" and d["next"]["stage"] == "setup", "start_here (local mode)",
           d["workflow"])
        ok(d["keys"] == {"kie": False, "gemini": False, "openai": False} and "KIE_API_KEY" in d["note"],
           "start_here sees no keys, points at the env block", d["note"][:80])
        ok(any("any model id" in r for r in d["hard_rules"]), "start_here: models are your choice")
        ed = data(await c.call_tool("start_here", {"stage": "edit"}))
        ok("cut" in ed["current"]["tools"] and "local_kit" not in ed["current"]["tools"], "edit stage uses the cut tool")
        ok({"words", "frames", "review_pack"} <= set(ed["current"]["tools"]) and "Your AI edits it" in ed["current"]["do"]
           and "drama://guide/editing" in ed["current"]["read"], "edit stage is agent-led and points to the guide")
        prompts = [p.name for p in (await c.list_prompts()).prompts]
        ok("edit_video" in prompts, "edit_video prompt listed", str(prompts))
        gp = await c.get_prompt("edit_video", {"slug": "the-toast"})
        gtxt = gp.messages[0].content.text
        ok("ads/the-toast/" in gtxt and "edl.json" in gtxt and "sync_check" in gtxt and "frames" in gtxt,
           "get_prompt edit_video carries the editing guide")
        g = (await c.read_resource("drama://guide/editing")).contents[0].text
        ok("# Editing guide" in g and "-nostdin" in g and "1080x1920" in g, "resource drama://guide/editing")
        d = data(await c.call_tool("list_models", {}))
        ok("any model id" in d["note"] and "seedance-2.5" in d["video"], "list_models: recommended + any id", d["note"][:60])

        d = data(await c.call_tool("script_check", {"script_text": script, "facts_text": facts}))
        ok(d["ok"] and not d["fails"], "script_check on the example: no FAIL")
        e = data(await c.call_tool("estimate", {"script_text": script}))
        print("\n[estimate]\n" + e["text"])
        ok(e["budget_credits"] > 0 and e["slug"] == "the-toast" and not e["cost_unknown"], "estimate (Stop 1)")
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
        for prov, env_name in (("kie", "KIE_API_KEY"), ("gemini", "GEMINI_API_KEY"), ("openai", "OPENAI_API_KEY")):
            d = data(await c.call_tool("make_image", {**img, "provider": prov}))
            ok(d["dry_run"] and d["budget_ok"] is True and d["key_present"] is False, f"make_image {prov} dry_run",
               f"{d['plan']['model']}: {d['plan']['credits']} cr")
            d = data(await c.call_tool("make_image", {**img, "provider": prov, "dry_run": False}))
            ok(d.get("error") == "refused" and env_name in d["reason"], f"make_image {prov} live refuses without {env_name}")
        d = data(await c.call_tool("make_image", {**img, "provider": "gemini", "model": "gemini-9-ultra-image"}))
        ok(d["plan"]["credits"] is None and "usd_per_image" in d["warning"], "make_image unknown gemini model warns")
        d = data(await c.call_tool("make_image", {**img, "provider": "gemini", "model": "gemini-9-ultra-image",
                                                  "dry_run": False}))
        ok(d.get("error") == "refused" and "cost unknown" in d["reason"], "make_image unknown model live refuses w/o price")
        d = data(await c.call_tool("make_image", {**img, "provider": "gemini", "model": "gemini-9-ultra-image",
                                                  "usd_per_image": 0.1}))
        ok(d["plan"]["credits"] == 21 and d["budget_ok"] is True, "make_image usd_per_image override priced",
           d["plan"]["billing"])
        d = data(await c.call_tool("make_image", {**img, "provider": "kie", "model": "acme/image-z", "credits": 6}))
        ok(d["plan"]["credits"] == 6 and d["plan"]["kie_model"] == "acme/image-z", "make_image kie any model id + credits")

        cut_out = proj / "ads" / "the-toast" / "edit" / "clean.mp4"
        d = data(await c.call_tool("gemini_review", {"slug": "the-toast", "video_url": str(clips / "T1.mp4")}))
        ok(d["dry_run"] and 3.5 < d["video_s"] < 4.5 and d["credits_equiv"] > 0,
           "gemini_review dry_run on a local file (duration read locally)", f"{d['video_s']}s {d['credits_equiv']} cr")
        d = data(await c.call_tool("gemini_review", {"slug": "the-toast", "video_url": str(clips / "T1.mp4"),
                                                     "dry_run": False}))
        ok(d.get("error") == "refused" and "GEMINI_API_KEY" in d["reason"], "gemini_review live refuses without GEMINI_API_KEY")
        d = data(await c.call_tool("gemini_review", {"slug": "the-toast", "video_url": str(clips / "T1.mp4"),
                                                     "model": "gemini-9-pro", "dry_run": False}))
        ok(d.get("error") == "refused" and "cost unknown" in d["reason"], "gemini_review unknown model needs a price")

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
        ok(d["in_sync"], "sync_check tool: every clip 0.00")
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
        ok(d["keys"] == {"kie": True, "gemini": True, "openai": True}, "keys from env are seen (not echoed)")
        d = data(await c.call_tool("budget", {"action": "status", "slug": "the-toast"}))
        ok(d["approved"] and d["approved_credits"] == budget_cr, "budget persists in DRAMA_STUDIO_HOME across restarts")
        d = data(await c.call_tool("render_clip", {**clip, "dry_run": False}))
        ok("not billed" in d.get("error", "") and "offline" in d.get("reason", ""),
           "render_clip live with local ref: upload blocked offline, not billed", d.get("reason", "")[:60])
        d = data(await c.call_tool("render_clip", {**clip, "image_urls": [], "dry_run": False, "duration": 30,
                                                   "resolution": "1080p"}))
        ok(d.get("error") == "refused" and "over budget" in d["reason"], "render_clip over budget refused")
        d2 = data(await c.call_tool("make_image", {**img, "provider": "gemini", "dry_run": False}))
        ok("not billed" in d2.get("error", ""), "make_image gemini live: offline guard, not billed")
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
