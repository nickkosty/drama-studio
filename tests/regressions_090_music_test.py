"""Regression tests for custom music beds (Kie Suno 'ai-music-api/generate') and sound effects ('ai-music-api/sounds'):
createTask body, polling (recordInfo shapes), the budget/ledger (refuse without/over the budget, never double-bill a
resubmit, failed = 0), the estimate line items, swell measurement + take pick on SEEDED synthetic tracks (pink noise
with a loudness step, never a sine tone), and SFX placement in the mix.

All HTTP is mocked (urllib.request.urlopen is replaced; any unexpected URL fails the test). Zero paid calls.

  uv run python tests/regressions_090_music_test.py
"""
import asyncio, io, json, os, pathlib, re, shutil, subprocess, sys, tempfile, urllib.request

TMP = pathlib.Path(tempfile.mkdtemp(prefix="ds-090-"))
os.environ.update({"DRAMA_STUDIO_HOME": str(TMP / "home"), "KIE_API_KEY": "test-fake-kie-key-0900"})
os.environ.pop("OPENAI_API_KEY", None)
os.environ.pop("DRAMA_STUDIO_OFFLINE", None)   # the mock below is the only network; it refuses unknown URLs

from mcp import Client  # noqa: E402
from drama_studio import db, server  # noqa: E402
from drama_studio.engine import estimate as est, kie, prices  # noqa: E402
from drama_studio.kit.drama_kit import media, music  # noqa: E402

N = {"pass": 0}
SCRIPT = ("Title: The Door\nBEAT 1: Kitchen\nLEAH: Who is Sam?\nMARK: Nobody.\nShe slams the door.\n"
          "BEAT 2: Hall\nLEAH: Then why does he call you every night?\n")


def ok(cond, label, extra=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        sys.stdout.flush()
        os._exit(1)
    N["pass"] += 1


def ff(*a):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, a)], check=True)


def res(r):
    if getattr(r, "structured_content", None):
        d = r.structured_content
        return d.get("result", d) if isinstance(d, dict) and set(d) == {"result"} else d
    return json.loads(r.content[0].text)


def mean_db(path, start, length):
    """mean_volume (dB) of a stretch of a file's audio."""
    err = subprocess.run(["ffmpeg", "-nostdin", "-ss", f"{start}", "-t", f"{length}", "-i", str(path), "-af",
                          "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
    m = re.search(r"mean_volume:\s*(-?[\d.]+) dB", err)
    return float(m.group(1)) if m else -200.0


# ------------------------------------------------------------------------------------------------ synthetic media
def track(path, secs, step_at, lo, hi, seed):
    """Seeded pink noise that steps from amplitude lo to hi at step_at seconds: a measurable 'swell'."""
    ff("-f", "lavfi", "-i", f"anoisesrc=d={secs}:c=pink:r=48000:a=0.5:seed={seed}",
       "-af", f"volume='if(lt(t,{step_at}),{lo},{hi})':eval=frame,lowpass=f=4000", "-ac", "2", path)
    return path


def cut_video(path, secs=25):
    """Gray picture + seeded white-noise 'dialogue' bursts (2 s on, 2 s off)."""
    ff("-f", "lavfi", "-i", f"color=c=gray:s=160x284:r=24:d={secs}",
       "-f", "lavfi", "-i", f"anoisesrc=d={secs}:c=white:r=48000:a=0.25:seed=11",
       "-filter_complex", "[1:a]volume='if(lt(mod(t,4),2),1,0)':eval=frame,highpass=f=200,lowpass=f=3500[a]",
       "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", path)
    return path


def sfx_file(path, seed=5):
    """A 0.4 s seeded brown-noise thump with a fast decay (stands in for a door slam)."""
    ff("-f", "lavfi", "-i", f"anoisesrc=d=0.4:c=brown:r=48000:a=0.9:seed={seed}",
       "-af", "afade=t=out:st=0.05:d=0.35", "-ac", "2", path)
    return path


# ------------------------------------------------------------------------------------------------ mocked Kie HTTP
class FakeKie:
    """Stands in for api.kie.ai + its file CDN. Records every request; unknown URLs raise (no real network)."""

    def __init__(self, files):
        self.files, self.calls, self.tasks, self.n = files, [], {}, 0

    def __call__(self, req, timeout=None):
        url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
        method = req.get_method() if isinstance(req, urllib.request.Request) else "GET"
        body = json.loads(req.data) if isinstance(req, urllib.request.Request) and req.data else None
        self.calls.append((method, url, body))
        if url == f"{kie.API}/api/v1/jobs/createTask" and method == "POST":
            self.n += 1
            tid = f"task-{body['model'].split('/')[-1]}-{self.n}"
            self.tasks[tid] = {"model": body["model"], "polls": 0}
            return self._json({"code": 200, "msg": "success", "data": {"taskId": tid}})
        if url.startswith(f"{kie.API}/api/v1/jobs/recordInfo?taskId="):
            tid = url.split("=", 1)[1]
            return self._json({"code": 200, "msg": "success", "data": self.record(tid)})
        if url in self.files:
            return self._bytes(pathlib.Path(self.files[url]).read_bytes())
        raise AssertionError(f"unexpected network call: {method} {url}")

    def record(self, tid):
        t = self.tasks[tid]
        t["polls"] += 1
        if t.get("fail"):
            return {"taskId": tid, "state": "fail", "failCode": "500", "failMsg": "generation failed"}
        if t["model"] == "ai-music-api/generate":
            if t["polls"] == 1:   # Suno's early 'text' stage: stream previews only, no audio_url yet
                return {"taskId": tid, "state": "success", "response": {"data": [
                    {"id": "a1", "audio_url": "", "stream_audio_url": "https://cdn.test/stream/a1"},
                    {"id": "a2", "audio_url": "", "stream_audio_url": "https://cdn.test/stream/a2"}]}}
            return {"taskId": tid, "state": "success", "resultJson": "", "response": {"taskId": tid, "data": [
                {"id": "a1", "audio_url": "https://cdn.test/a1.wav", "stream_audio_url": "https://cdn.test/s/a1",
                 "duration": 40.0, "title": "The Door bed"},
                {"id": "a2", "audio_url": "https://cdn.test/a2.wav", "stream_audio_url": "https://cdn.test/s/a2",
                 "duration": 40.0, "title": "The Door bed"}]}}
        return {"taskId": tid, "state": "success",   # sounds: the clip list as a resultJson string
                "resultJson": json.dumps({"data": [{"id": "s1", "audio_url": "https://cdn.test/slam.wav",
                                                    "duration": 0.4}]})}

    def posts(self):
        return [c for c in self.calls if c[0] == "POST"]

    @staticmethod
    def _json(d):
        return FakeKie._bytes(json.dumps(d).encode())

    @staticmethod
    def _bytes(b):
        class R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.close()
        return R(b)


# ------------------------------------------------------------------------------------------------ engine
def test_engine():
    e0 = est.estimate(SCRIPT)
    e1 = est.estimate(SCRIPT, custom_music=True, sfx=3)
    ok(e0["music_credits"] == 0 and e0["sfx_credits"] == 0 and "free" in e0["music"]["line"]
       and "Music: bundled music preset" in est.render_text(e0), "0.9 estimate: presets are the free default line")
    ok(e1["music_credits"] == 12 and e1["sfx_credits"] == 9 and e1["kie_credits"] == e0["kie_credits"] + 21
       and e1["budget_credits"] >= e1["kie_credits"] and "SFX: 3 x 3 = 9 cr" in est.render_text(e1),
       "0.9 estimate: custom_music=+12, sfx=3 -> +9 (2.5 each, reserved whole), inside the budget",
       est.render_text(e1)[-300:])
    ok(prices.audio_credits("sfx", 4) == 12 and prices.catalog()["audio"]["music"]["kie_model"] ==
       "ai-music-api/generate", "0.9 prices: audio table + per-task rounding (estimate == ledger)")
    st, takes, why = kie.parse_audio({"state": "success", "response": {"data": [
        {"id": "x", "audio_url": "https://a/1.mp3", "duration": "41.2"}, {"id": "y", "source_audio_url": "https://a/2.mp3"}]}})
    ok(st == "success" and [t["url"] for t in takes] == ["https://a/1.mp3", "https://a/2.mp3"]
       and takes[0]["duration"] == 41.2, "0.9 parse_audio: data.response.data[] (audio_url, source_audio_url fallback)")
    st, takes, _ = kie.parse_audio({"state": "success", "resultJson": json.dumps(
        {"sunoData": [{"audioUrl": "https://a/3.mp3"}]})})
    ok(st == "success" and takes[0]["url"] == "https://a/3.mp3", "0.9 parse_audio: resultJson string, camelCase keys")
    st, takes, _ = kie.parse_audio({"state": "success", "resultJson": '{"resultUrls": ["https://a/4.mp3"]}'})
    ok(st == "success" and takes[0]["url"] == "https://a/4.mp3", "0.9 parse_audio: plain resultUrls")
    st, takes, _ = kie.parse_audio({"state": "success", "response": {"data": [{"stream_audio_url": "https://s/1"}]}})
    ok(st == "generating" and takes[0]["streaming_only"], "0.9 parse_audio: stream-only clips = keep polling")
    st, takes, why = kie.parse_audio({"state": "fail", "failMsg": "bad style", "resultJson": None})
    ok(st == "fail" and not takes and why == "bad style", "0.9 parse_audio: fail + reason, null resultJson safe")
    st, takes, _ = kie.parse_audio({"state": "generating", "resultJson": "not json"})
    ok(st == "generating" and takes == [], "0.9 parse_audio: junk resultJson ignored")
    s = server.bed_style("tense family drama, felt piano and low strings", 18, 30)
    ok("no vocals" in s and "around 18 seconds" in s and s.startswith("tense family drama"),
       "0.9 bed_style: the AI's story description + plain bed rules + swell time")
    ok(server.bed_style("warm", rules=False) == "warm." and server.bed_duration(30) == 36
       and server.bed_duration(60) == 69 and server.bed_duration(2) == 10 and server.bed_duration(999) == 360,
       "0.9 bed_duration: a bit longer than the cut (+15%, >= 6 s), 10-360 s")
    try:
        server.bed_style("")
        ok(False, "0.9 bed_style empty")
    except ValueError as e:
        ok("style is required" in str(e), "0.9 bed_style: empty style -> clear error")


# ------------------------------------------------------------------------------------------------ kit: swells, pick, sfx
def test_kit():
    d = TMP / "kit"
    d.mkdir(parents=True)
    t1 = track(d / "t1.wav", 40, 20, 0.08, 0.6, seed=7)
    t2 = track(d / "t2.wav", 40, 30, 0.08, 0.2, seed=8)
    a1, a2 = music.analyze_track(t1), music.analyze_track(t2)
    print("[swells]", a1["swells"], a2["swells"], a1["lufs"], a2["lufs"])
    ok(len(a1["swells"]) == 1 and abs(a1["swells"][0]["at"] - 20) <= 2 and a1["swells"][0]["rise_lu"] >= 8,
       "0.9 analyze_track: the step at 20 s is found as one swell (ebur128, like the presets)", str(a1["swells"]))
    ok(len(a2["swells"]) == 1 and abs(a2["swells"][0]["at"] - 30) <= 2 and abs(a1["duration"] - 40) < 0.2
       and a1["lufs"] is not None and a2["peak_at"] >= 29, "0.9 analyze_track: take 2 swell at 30 s, duration, LUFS, "
       "loudest second", str(a2))
    p = music.pick_take([a1, a2], payoff_at=18, video_s=25)
    ok(p["pick"] == 1 and p["landed"] and 1 <= p["start_at"] <= 4 and "lands on the payoff" in p["why"],
       "0.9 pick_take: payoff at 18 s -> take 1 (its swell lands with a small start_at)", json.dumps(p)[:400])
    p = music.pick_take([a1, a2], payoff_at=28, video_s=10)
    ok(p["pick"] == 2 and p["landed"] and p["takes"][0]["landed"] is False,
       "0.9 pick_take: payoff at 28 s -> take 2 (take 1's swell comes too early)", json.dumps(p)[:400])
    p = music.pick_take([a2, a1])
    ok(p["pick"] == 2 and p["landed"] is None, "0.9 pick_take: no payoff -> the biggest swell")
    # sfx placement
    v = cut_video(d / "cut.mp4", 12)
    slam = sfx_file(d / "slam.wav")
    base = mean_db(v, 2.2, 0.4)   # a gap between dialogue bursts (2-4 s)
    r = music.place_sfx(v, d / "cut-sfx.mp4", [{"path": str(slam), "at": 2.2}, {"path": str(slam), "at": 9.5,
                                                                              "level_db": -8}])
    print("[sfx]", r["placed"], r["loudness"])
    after = mean_db(r["out"], 2.2, 0.4)
    ok(abs(r["duration_s"] - r["video_s"]) < 0.1 and len(r["placed"]) == 2 and r["ducked"]
       and r["placed"][1]["level_db"] == -8 and abs(r["loudness"]["final_lufs"] + 14) <= 1.5,
       "0.9 place_sfx: two effects placed, same length, ducked, -14 LUFS", str(r))
    ok(after > base + 6, "0.9 place_sfx: the slam is audible at its timestamp (gap gets louder)", f"{base} -> {after}")
    try:
        music.place_sfx(v, d / "x.mp4", [{"path": str(slam), "at": 99}])
        ok(False, "0.9 place_sfx outside")
    except media.MediaError as e:
        ok("outside the video" in str(e), "0.9 place_sfx: a timestamp past the end -> clear error")
    return {"t1": t1, "t2": t2, "cut": v, "slam": slam}


# ------------------------------------------------------------------------------------------------ MCP tools, mocked HTTP
async def test_tools(media_):
    fake = FakeKie({"https://cdn.test/a1.wav": media_["t1"], "https://cdn.test/a2.wav": media_["t2"],
                    "https://cdn.test/slam.wav": media_["slam"]})
    real = urllib.request.urlopen
    urllib.request.urlopen = fake
    proj = TMP / "proj"
    try:
        server.enable_local_mode()
        async with Client(server.mcp) as c:
            call = lambda n, a: c.call_tool(n, a)  # noqa: E731
            tools = {t.name for t in (await c.list_tools()).tools}
            ok({"make_music", "make_sfx", "sfx", "music", "list_music", "task_status"} <= tools,
               "0.9 tools: make_music, make_sfx, sfx registered (local)")
            e = res(await call("estimate", {"script_text": SCRIPT, "slug": "door", "custom_music": True, "sfx": 2}))
            ok(e["music_credits"] == 12 and e["sfx_credits"] == 6 and "Music: custom music bed" in e["stop1_md"],
               "0.9 estimate tool: optional music + sfx lines in stop1_md")
            args = {"slug": "door", "style": "quiet tense family drama, felt piano and low cello, warm release",
                    "cut_seconds": 25, "payoff_at": 18, "project_dir": str(proj)}
            dry = res(await call("make_music", args))
            inp = dry["plan"]["input"]
            ok(dry["dry_run"] and not fake.calls and inp["custom_mode"] is True and inp["instrumental"] is True
               and inp["model"] == "V6" and inp["duration"] == 31 and inp["style_weight"] == 0.8
               and "vocals" in inp["negative_tags"] and "around 18 seconds" in inp["style"] and inp["title"]
               and dry["plan"]["credits"] == 12 and dry["budget_ok"] is False,
               "0.9 make_music dry run: Suno custom instrumental body, duration > cut, no network", json.dumps(dry)[:500])
            r = await call("make_music", {**args, "dry_run": False})
            ok(r.is_error and "no approved budget" in res(r)["reason"] and not fake.calls,
               "0.9 make_music: refused without an approved budget, nothing sent")
            await call("budget", {"action": "approve", "slug": "door", "credits": 20, "member_confirmed": True})
            sub = res(await call("make_music", {**args, "dry_run": False}))
            posts = fake.posts()
            ok(sub.get("ok") and len(posts) == 1 and posts[0][2]["model"] == "ai-music-api/generate"
               and posts[0][2]["input"] == inp and sub["credits"] == 12,
               "0.9 make_music live: one createTask with the planned body", json.dumps(sub)[:300])
            tid = sub["submitted"]
            bs = db.budget_status(server.LOCAL_MEMBER, "door")
            ok(bs["spent_credits"] == 12 and bs["pending"][0]["kind"] == "music", "0.9 ledger: 12 reserved as music")
            again = res(await call("make_music", {**args, "dry_run": False}))
            ok(again.get("already_submitted") and again["task_id"] == tid and len(fake.posts()) == 1
               and db.budget_status(server.LOCAL_MEMBER, "door")["spent_credits"] == 12,
               "0.9 make_music resubmit: no second createTask, no double bill")
            sx = await call("make_sfx", {"slug": "door", "sfx_id": "slam", "prompt": "a heavy door slams",
                                         "dry_run": False, "project_dir": str(proj)})
            ok(not sx.is_error and res(sx)["credits"] == 3, "0.9 make_sfx: 3 cr fits (20 - 12 = 8 left)")
            sx2 = await call("make_sfx", {"slug": "door", "sfx_id": "glass", "prompt": "glass breaks",
                                          "dry_run": False})
            sx3 = await call("make_sfx", {"slug": "door", "sfx_id": "door2", "prompt": "a door creaks",
                                          "dry_run": False})
            ok(not sx2.is_error and sx3.is_error and "over budget" in res(sx3)["reason"] and len(fake.posts()) == 3,
               "0.9 budget: the 3rd effect (12+3+3+3 > 20) is refused before any request", str(res(sx3)))
            sbody = fake.posts()[1][2]
            ok(sbody["model"] == "ai-music-api/sounds" and sbody["input"]["model"] == "V6"
               and "no music" in sbody["input"]["prompt"] and sbody["input"]["sound_loop"] is False,
               "0.9 make_sfx body: sounds model, one-shot prompt", json.dumps(sbody))
            # poll the bed: stream-only first, then two takes
            p1 = res(await call("make_music", {"slug": "door", "task_id": tid, "cut_seconds": 25, "payoff_at": 18,
                                               "project_dir": str(proj)}))
            ok(p1["state"] == "generating" and not p1["urls"] and "poll again" in p1["next"]
               and db.entry_by_task(server.LOCAL_MEMBER, tid)["status"] == "reserved",
               "0.9 make_music poll: stream previews only -> still generating, ledger untouched", json.dumps(p1)[:300])
            p2 = res(await call("make_music", {"slug": "door", "task_id": tid, "cut_seconds": 25, "payoff_at": 18,
                                               "project_dir": str(proj)}))
            print("[make_music pick]", p2.get("why"), p2.get("start_at"))
            ok(p2["state"] == "success" and len(p2["downloaded"]) == 2 and p2["pick"] == 1
               and all(pathlib.Path(x).is_file() for x in p2["downloaded"])
               and str(proj / "ads" / "door" / "music") in p2["downloaded"][0]
               and len(p2["takes"]) == 2 and p2["takes"][0]["swells"] and "music_path=" in p2["next"],
               "0.9 make_music poll: both takes downloaded, measured, take 1 picked for the payoff",
               json.dumps(p2)[:600])
            ent = db.entry_by_task(server.LOCAL_MEMBER, tid)
            ok(ent["status"] == "billed" and json.loads(ent["extra"])["urls"] == ["https://cdn.test/a1.wav",
                                                                                  "https://cdn.test/a2.wav"],
               "0.9 ledger: billed, both take URLs kept")
            n_rec = sum(1 for x in fake.calls if "recordInfo" in x[1])
            ts = res(await call("task_status", {"task_id": tid}))
            ok(ts["state"] == "success" and len(ts["urls"]) == 2
               and sum(1 for x in fake.calls if "recordInfo" in x[1]) == n_rec
               and db.budget_status(server.LOCAL_MEMBER, "door")["spent_credits"] == 18,
               "0.9 task_status on a settled music task: both URLs, no new Kie call, no re-bill", str(ts))
            # sfx: one fails (zeroed), one succeeds and is placed in the mix
            gl = db.find(server.LOCAL_MEMBER, "door", "sfx:glass")[-1]["task_id"]
            fake.tasks[gl]["fail"] = True
            pf = res(await call("task_status", {"task_id": gl}))
            ok(pf["state"] == "fail" and db.budget_status(server.LOCAL_MEMBER, "door")["spent_credits"] == 15,
               "0.9 failed sfx task: ledger zeroed (15 spent)", str(pf))
            sl = db.find(server.LOCAL_MEMBER, "door", "sfx:slam")[-1]["task_id"]
            ps = res(await call("make_sfx", {"slug": "door", "sfx_id": "slam", "task_id": sl, "at": 2.2,
                                             "project_dir": str(proj)}))
            ok(ps["state"] == "success" and pathlib.Path(ps["path"]).is_file()
               and str(proj / "ads" / "door" / "sfx") in ps["path"] and '"at": 2.2' in ps["next"],
               "0.9 make_sfx poll: downloaded to ads/<slug>/sfx/ + where to place it", json.dumps(ps)[:300])
            pr = await call("make_sfx", {"slug": "door", "sfx_id": "slam", "prompt": "x", "dry_run": False})
            ok(res(pr).get("already_rendered") and len(fake.posts()) == 3,
               "0.9 make_sfx resubmit of a finished effect: nothing sent (reroll=true for a new one)")
            out = proj / "ads" / "door" / "edit" / "clean-music.mp4"
            m = res(await call("music", {"video": str(media_["cut"]), "music_path": p2["path"],
                                         "start_at": p2["start_at"], "out": str(out),
                                         "sfx": [{"path": ps["path"], "at": 2.2}]}))
            L = m.get("loudness", {})
            ok(out.is_file() and m.get("sfx") and m["sfx"][0]["at"] == 2.2 and abs(m["duration_s"] - m["video_s"]) < 0.1
               and L["music_under_dialogue_db"] >= 10 and abs(L["final_lufs"] + 14) <= 1.5,
               "0.9 music with the picked take + sfx in one mix: bed under dialogue, -14 LUFS", json.dumps(m)[:500])
            sf = res(await call("sfx", {"video": str(media_["cut"]), "sfx": [{"path": ps["path"], "at": 6.1}],
                                        "out": str(proj / "sfx-only.mp4")}))
            ok(pathlib.Path(sf["out"]).is_file() and sf["placed"][0]["at"] == 6.1, "0.9 sfx tool: standalone placement")
            bad = await call("sfx", {"video": str(media_["cut"]), "sfx": [{"at": 1}]})
            ok(bad.is_error and "path, at" in res(bad)["error"], "0.9 sfx tool: missing path -> clear error")
            mm = await call("make_music", {"slug": "door", "style": "", "cut_seconds": 25})
            ok(mm.is_error and "style is required" in res(mm)["error"], "0.9 make_music: style is required")
            lm = res(await call("list_models", {}))
            ok(lm["audio"]["sfx"]["kie_model"] == "ai-music-api/sounds", "0.9 list_models: audio prices listed")
            ok(not any(x[1].startswith("https://api.kie.ai") and "test-fake" in json.dumps(x[2] or {})
                       for x in fake.calls), "0.9 the key never goes in a request body")
    finally:
        urllib.request.urlopen = real


def main():
    test_engine()
    m = test_kit()
    asyncio.run(test_tools(m))
    print(f"ALL PASS ({N['pass']} checks)")
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
