"""End-to-end local test. ZERO paid calls: the server runs with DRAMA_STUDIO_OFFLINE=1 (the Kie/Gemini clients refuse
any network call) and the test never sends a request that could reach createTask/generateContent anyway.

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
FAKE_GEM = "test-fake-gemini-key-0000"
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


def client(url, key=None, kie=None, gem=None):
    h = {}
    if key:
        h["Authorization"] = f"Bearer {key}"
    if kie:
        h["X-Kie-Key"] = kie
    if gem:
        h["X-Gemini-Key"] = gem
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
    env.pop("GEMINI_API_KEY", None)
    rc, out = admin(env, "add", "test-member")
    ok(rc == 0 and "ds_" in out, "admin add prints a key once")
    key = next(line.split()[-1] for line in out.splitlines() if line.startswith("key:"))
    rc, out = admin(env, "add", "other-member")
    other_key = next(line.split()[-1] for line in out.splitlines() if line.startswith("key:"))
    srv = subprocess.Popen([PY, "-m", "drama_studio"], env=env, cwd=ROOT)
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
            m = await c.read_resource("drama://method")
            ok("STOP 1" in m.contents[0].text, "read drama://method")
            kf = await c.read_resource("drama://kit/file/cut.py")
            ok("def cut" in kf.contents[0].text, "read template resource drama://kit/file/cut.py")
            gp = await c.get_prompt("write_script", {"concept": "a found letter changes a family dinner"})
            ok("script_check" in gp.messages[0].content.text, "get_prompt write_script")

            d = data(await c.call_tool("start_here", {}))
            ok(d["next"]["stage"] == "setup" and "method" in d, "start_here", f"workflow: {d['workflow']}")
            ok(d["keys"] == {"kie": False, "gemini": False}, "start_here sees no provider keys", d.get("note", ""))
            d = data(await c.call_tool("start_here", {"stage": "script"}))
            ok(d["next"]["stage"] == "stop1", "start_here stage=script -> next stop1", str(d["next"]["tools"]))

            d = data(await c.call_tool("script_check", {"script_text": script, "facts_text": facts}))
            print("\n[script_check]\n" + d["text"])
            ok(d["ok"] and not d["fails"], "script_check on the example: no FAIL")
            bad = "BEAT 1: Kitchen\nANNA: Hollis Lane bracelets are buy 2 get 1 free!\n"
            d = data(await c.call_tool("script_check", {"script_text": bad, "facts_text": facts}))
            ok(not d["ok"] and any("ad hook" in f for f in d["fails"]), "script_check catches an ad-sounding hook")

            e = data(await c.call_tool("estimate", {"script_text": script}))
            print("\n[estimate]\n" + e["text"])
            ok(e["budget_credits"] > 0 and e["slug"] == "the-toast" and "Every spoken line" in e["stop1_md"], "estimate (Stop 1)")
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
            d = data(await c.call_tool("gemini_review", {"slug": "the-toast", "video_url": "https://example.com/cut.mp4",
                                                          "duration_s": 60, "dry_run": False}))
            ok(d.get("error") == "refused" and "X-Gemini-Key" in d["reason"], "gemini_review live refuses without X-Gemini-Key")
            d = data(await c.call_tool("gemini_review", {"slug": "the-toast", "video_url": "https://example.com/cut.mp4",
                                                          "duration_s": 60}))
            ok(d["dry_run"] and d["credits_equiv"] > 0, "gemini_review dry_run prices it", f"~${d['est_usd']} = {d['credits_equiv']} cr")

            d = data(await c.call_tool("build_character_prompt", {"name": "Maya", "description": "a woman in her early 30s, "
                                       "shoulder-length dark hair, tired eyes", "wardrobe": "gray knit sweater"}))
            ok(set(d["prompts"]) == {"face_lock", "full_body", "sheet"}, "build_character_prompt (face lock / full body / sheet)")
            d = data(await c.call_tool("build_room_prompt", {"room": "dining room", "time_of_day": "night"}))
            ok("windows black" in d["prompts"]["master"]["prompt"], "build_room_prompt (night master)")
            beat = script.split("BEAT 4:")[1].split("BEAT 5:")[0]
            d = data(await c.call_tool("build_video_prompt", {"beat_text": "BEAT 4:" + beat, "room": "dining room, night",
                "characters": [{"name": "Maya", "look": "early 30s, dark hair", "position": "standing by the door",
                                "intention": "make peace without saying sorry", "voice_ref": True},
                               {"name": "Renee", "look": "late 30s, sharp bob", "position": "seat left of Dad",
                                "intention": "prove she was the good daughter"}]}))
            print("[build_video_prompt]", d["model"], d["duration"], "s | warnings:", d["warnings"])
            ok(d["model"] == "seedance-2.5" and "silent beat" in d["prompt"], "build_video_prompt applies the rules")
            d = data(await c.call_tool("caption_cues", {"script_text": script, "words": [
                {"w": w, "s": 0.3 * i, "e": 0.3 * i + 0.25} for i, w in enumerate("you came empty handed again i brought something later".split())]}))
            print("[caption_cues]", " / ".join(x["text"] for x in d["cues"]))
            ok(d["count"] > 0 and d["cues"][0]["text"].startswith("You"), "caption_cues takes spelling from the script")
            kit = data(await c.call_tool("local_kit", {}))
            ok("drama_kit/cut.py" in kit["files"] and "ffmpeg" in kit["recipes_md"], f"local_kit ({len(kit['files'])} files)")

        # ---------------- member with a (fake) Kie key: budget gates fire BEFORE any network call
        async with client(url, key, kie=FAKE_KIE, gem=FAKE_GEM) as c:
            d = data(await c.call_tool("render_clip", {**clip, "dry_run": False}))
            ok(d.get("error") == "refused" and "no approved budget" in d["reason"], "render_clip live refuses without a budget",
               d["reason"][:60])
            d = data(await c.call_tool("kie_image", {"slug": "the-toast", "ref_id": "maya-face", "prompt": "portrait",
                                                      "dry_run": False}))
            ok(d.get("error") == "refused" and "no approved budget" in d["reason"], "kie_image live refuses without a budget")
            d = data(await c.call_tool("gemini_review", {"slug": "the-toast", "video_url": "https://example.com/cut.mp4",
                                                          "duration_s": 60, "dry_run": False}))
            ok(d.get("error") == "refused" and "no approved budget" in d["reason"], "gemini_review live refuses without a budget")
            d = data(await c.call_tool("budget", {"action": "approve", "slug": "the-toast", "credits": budget_cr}))
            ok(d.get("error") == "refused", "budget approve refuses without member_confirmed")
            d = data(await c.call_tool("budget", {"action": "approve", "slug": "the-toast", "credits": budget_cr,
                                                   "member_confirmed": True}))
            ok(d["approved"] and d["left_credits"] == budget_cr, "budget approve with member_confirmed=true",
               f"{budget_cr} cr (~${d['approved_usd']})")
            d = data(await c.call_tool("render_clip", clip))
            ok(d["dry_run"] and d["budget_ok"] is True and d["kie_key_present"], "render_clip dry_run inside the budget")
            big = {**clip, "duration": 30, "resolution": "1080p", "dry_run": False}
            d = data(await c.call_tool("render_clip", big))
            ok(d.get("error") == "refused" and "over budget" in d["reason"], "render_clip live over budget refused (no network)",
               d["reason"][:70])
            d = data(await c.call_tool("task_status", {"task_id": "nope"}))
            ok("error" in d, "task_status rejects tasks not in your ledger")
            s = json.dumps(d)
            ok(FAKE_KIE not in s, "provider key never echoed")

        # ---------------- isolation: another member sees no budget for the same slug
        async with client(url, other_key) as c:
            d = data(await c.call_tool("budget", {"action": "status", "slug": "the-toast"}))
            ok(d["approved"] is False, "budgets are per member")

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
        ok(FAKE_KIE.encode() not in raw and FAKE_GEM.encode() not in raw and key.encode() not in raw,
           "DB holds no provider keys and no plaintext member key")
        con = sqlite3.connect(tmp / "data" / "studio.db")
        print("[ledger rows]", con.execute("SELECT COUNT(*) FROM ledger").fetchone()[0], "(no paid call was ever reserved)")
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
    r = kit_run("burn", str(edl.parent / "clean.mp4"), str(edl.parent / "cues.json"), str(proj / "final.mp4"))
    print("[kit burn]", r["size"], r["renderer"])
    r = kit_run("pack", str(proj / "final.mp4"))
    print(f"[kit pack] {r['windows']} windows, {r['shots']} shots")
    print(f"\nALL TESTS PASSED (no paid calls; temp dir {tmp})")


if __name__ == "__main__":
    asyncio.run(main())
