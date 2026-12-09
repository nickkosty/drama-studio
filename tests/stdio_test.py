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


def ff(*a):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, a)], check=True)


def luma(video, t):
    """mean luma of one frame (0-255)."""
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t}", "-i", str(video), "-frames:v", "1", "-vf",
                        "scale=1:1,format=gray", "-f", "rawvideo", "-"], capture_output=True)
    return r.stdout[0] if r.stdout else None


def nframes(video):
    r = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_frames", "-of", "csv=p=0", str(video)], capture_output=True, text=True)
    return int(r.stdout.strip())


async def production_checks(c, d):
    """phone_insert / deflash / voice_clip / roomtone / final_check on synthetic media (ffmpeg testsrc + sine)."""
    import shutil as _sh
    from PIL import Image, ImageDraw
    d.mkdir(parents=True, exist_ok=True)
    # --- phone_insert: pre-rendered screen PNG on the built-in mock, then on a synthetic green-screen hand plate
    scr = d / "screen.png"
    im = Image.new("RGB", (1170, 2532), (255, 255, 255))
    ImageDraw.Draw(im).rectangle([90, 900, 1080, 1060], outline=(0, 0, 0), width=6)
    im.save(scr)
    r = data(await c.call_tool("phone_insert", {"out": str(d / "phone-mock.mp4"), "screens": [str(scr)], "w": 480,
                                                "h": 854, "fps": 24, "secs": 2}))
    ok(r.get("plate") == "mock" and r.get("frames") == 48 and nframes(d / "phone-mock.mp4") == 48,
       "phone_insert: built-in mock, 2 s @ 24 fps at the canvas size", r.get("error", r.get("size", "")))
    plate = d / "hand-green.png"
    im = Image.new("RGB", (900, 1600), (120, 96, 80))
    dr = ImageDraw.Draw(im)
    dr.polygon([(300, 420), (640, 470), (600, 1180), (250, 1120)], fill=(20, 20, 20))
    dr.polygon([(318, 445), (622, 490), (585, 1155), (268, 1097)], fill=(20, 200, 60))
    dr.ellipse([200, 1000, 520, 1400], fill=(205, 160, 130))     # a thumb over the bottom-left corner
    im.save(plate)
    r = data(await c.call_tool("phone_insert", {"out": str(d / "phone-plate.mp4"), "screens": [str(scr)],
                                                "plate": str(plate), "w": 480, "h": 854, "fps": 24}))
    want = [[318, 445], [622, 490], [585, 1155], [268, 1097]]
    got = r.get("corners") or []
    print("[phone_insert plate]", got, r.get("key_color"), "zoom", r.get("zoom"))
    ok(r.get("plate") == "plate" and len(got) == 4 and (d / "phone-plate.mp4").is_file(),
       "phone_insert: green plate keyed, 4 corners found (thumb over a corner)", r.get("error", ""))
    sc = 1366 / 1600   # plate cover-fit onto the 768x1366 working size (1.6x the 480x854 canvas)
    ox = (900 * sc - 768) / 2
    dev = max(abs(g[0] - (w[0] * sc - ox)) + abs(g[1] - w[1] * sc) for g, w in zip(got, want))
    ok(dev < 14, f"phone_insert: corners within {dev:.1f} px of the drawn screen (occluded corner rebuilt)")
    mid = luma(d / "phone-plate.mp4", 1.5)
    ok(mid is not None and mid > 60, "phone_insert: the screen (white page) shows in the plate", str(mid))
    # page HTML: generic + the tulas pack template (Morse beads, no price)
    import importlib
    pi = importlib.import_module("drama_studio.kit.drama_kit.phone_insert")
    from drama_studio.engine import packs as packs_mod
    html = pi.page_html(brand="Acme", product="Name Bracelet", text="Anne", options=["Color: Gold"])
    ok("Anne" in html and "Color" in html and "price" not in html.split("</style>")[1], "page_html: no price unless passed")
    ok('class="price">$49' in pi.page_html(product="x", price="$49"), "page_html: price only when passed")
    ok(pi.morse("Anne") == ".- -. -. ." and pi.morse("SOS hi") == "... --- ... / .... ..", "morse table")
    page = pi.build_page(packs_mod._dir("tulas"), None, text="Margaret")
    th = pi.page_html(**page)
    ok("Margaret" in th and th.count('class="mh"') == 9 and th.count('class="md"') == 8 and "$" not in th
       and "Morse Code Necklace" in th, "tulas pack page: the name + its Morse beads (9 dashes, 8 dots), no price")
    chrome = pi.find_chrome()
    if chrome:
        r = data(await c.call_tool("phone_insert", {"out": str(d / "phone-tulas.mp4"), "pack": "tulas", "mode": "page",
                                                    "text": "Ann", "w": 480, "h": 854, "fps": 24, "secs": 2}))
        ok(len(r.get("screens", [])) == 4 and (d / "phone-tulas.mp4").is_file(),
           f"phone_insert mode=page: real Chrome path ({pathlib.Path(chrome).name}), typing states 0..3",
           r.get("error", ""))
    else:
        print("SKIP phone_insert Chrome path (no Chrome/Chromium on this machine)")
    # --- deflash: 2 white frames injected at a cut
    fl = d / "flash.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=480x854:r=24:d=2", "-f", "lavfi", "-i", "color=white:s=480x854:r=24:d=1",
       "-f", "lavfi", "-i", "smptebars=s=480x854:r=24:d=2", "-f", "lavfi", "-i", "sine=f=330:d=5", "-filter_complex",
       "[1:v]trim=end_frame=2,setpts=PTS-STARTPTS[w];[0:v][w][2:v]concat=n=3:v=1:a=0,format=yuv420p[v]",
       "-map", "[v]", "-map", "3:a", "-shortest", "-c:v", "libx264", "-c:a", "aac", fl)
    n0 = nframes(fl)
    r = data(await c.call_tool("deflash", {"video": str(fl), "out": str(d / "flash-fixed.mp4")}))
    print("[deflash]", r.get("fixed"))
    ok(r.get("flash_frames") == [48, 49] and nframes(d / "flash-fixed.mp4") == n0,
       "deflash: the 2 injected white frames found, frame count unchanged", str(r.get("error", r.get("flash_frames"))))
    ok(luma(d / "flash-fixed.mp4", 48.5 / 24) < 200 and luma(fl, 48.5 / 24) > 230, "deflash: white frames replaced")
    a0 = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "packet=data", "-show_data",
                         "-of", "csv=p=0", str(fl)], capture_output=True, text=True).stdout
    a1 = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "packet=data", "-show_data",
                         "-of", "csv=p=0", str(d / "flash-fixed.mp4")], capture_output=True, text=True).stdout
    ok(a0 and a0 == a1, "deflash: audio packets bit-identical (stream copied)")
    r = data(await c.call_tool("deflash", {"video": str(d / "flash-fixed.mp4"), "report_only": True}))
    ok(r.get("fixed") == [], "deflash: nothing left on the fixed file")
    # --- voice_clip: 24 s synthetic take, loud + uneven first 8 s (shouting), calm after
    ws, t = [], 0.2
    while t + 0.45 < 24:
        ws.append({"w": f"w{len(ws)}", "s": round(t, 3), "e": round(t + 0.45, 3)})
        t += 0.6 + (0.5 if len(ws) % 9 == 0 else 0)
    vol = "+".join(f"between(t,{w['s']},{w['e']})*{(3.5 if i % 2 else 1.5) if w['s'] < 8 else 0.6}"
                   for i, w in enumerate(ws))
    take = d / "take.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=320x568:r=24:d=24", "-f", "lavfi", "-i", "sine=f=220:d=24", "-f", "lavfi",
       "-i", "anoisesrc=color=pink:amplitude=0.003:d=24:sample_rate=48000:seed=7", "-filter_complex",
       f"[1:a]volume='{vol}':eval=frame[s];[s][2:a]amix=inputs=2:normalize=0[a]", "-map", "0:v", "-map", "[a]",
       "-c:v", "libx264", "-c:a", "aac", take)
    (d / "take.words.json").write_text(json.dumps({"words": ws}))
    r = data(await c.call_tool("voice_clip", {"video": str(take), "out": str(d / "voice.wav"),
                                              "words_path": str(d / "take.words.json")}))
    print("[voice_clip]", r.get("start"), r.get("end"), r.get("duration_s"), r.get("loudness_spread_db"))
    ok(6.0 <= (r.get("duration_s") or 0) <= 9.05 and r.get("start", 0) >= 7.9 and (d / "voice.wav").is_file(),
       "voice_clip: 6-9 s wav from the calm part (skips the shouting)", r.get("error", ""))
    r = data(await c.call_tool("voice_clip", {"video": str(take), "out": str(d / "voice2.wav"),
                                              "words_path": str(d / "take.words.json"), "within": [[14, 24]]}))
    ok(r.get("start", 0) >= 13.9 and 6.0 <= r.get("duration_s", 0) <= 9.05, "voice_clip: within= picks the speaker's span")
    # --- roomtone: a 1 s digital-silence gap in a take with room noise
    gap = d / "gap.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=320x568:r=24:d=4", "-f", "lavfi", "-i",
       "anoisesrc=color=pink:amplitude=0.01:d=4:sample_rate=48000", "-f", "lavfi", "-i", "sine=f=300:d=4",
       "-filter_complex", "[2:a]volume='if(lt(mod(t,0.8),0.4),0.5,0)':eval=frame[s];[1:a][s]amix=inputs=2:normalize=0,"
       "volume='if(between(t,1.5,2.5),0,1)':eval=frame[a]", "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-c:a",
       "aac", gap)
    r = data(await c.call_tool("roomtone", {"video": str(gap), "out": str(d / "gap-filled.mp4")}))
    rt = importlib.import_module("drama_studio.kit.drama_kit.roomtone")
    lvl = rt._rms_db(rt._pcm(d / "gap-filled.mp4", start=1.7, dur=0.6))
    print("[roomtone]", r.get("gaps"), r.get("tone"), f"gap now {lvl:.1f} dB")
    ok(r.get("filled") == 1 and -70 < lvl < -40 and not rt.gaps(d / "gap-filled.mp4"),
       "roomtone: the silent gap now holds low room tone (not silence, not loud)", r.get("error", ""))
    ok(abs(nframes(d / "gap-filled.mp4") - nframes(gap)) == 0, "roomtone: video untouched (same frames)")
    # --- final_check: a deliberately bad file (flash frames, quiet, 480 wide, dropout) vs the fixed one
    bad = d / "bad.mp4"
    ff("-i", str(fl), "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-filter_complex",
       "[0:a]volume='if(between(t,1,2),0,1)':eval=frame[a]", "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a",
       "aac", bad)
    r = data(await c.call_tool("final_check", {"video": str(bad), "caption_y": 0.9}))
    print("[final_check bad]\n  " + "\n  ".join(r.get("lines", [])))
    st = {x["check"]: x["status"] for x in r.get("checks", [])}
    ok(r.get("verdict") == "FAIL" and st.get("flash") == "FAIL" and st.get("loudness") == "FAIL"
       and st.get("dropouts") == "WARN" and st.get("format") == "WARN" and st.get("caption_zone") == "WARN",
       "final_check flags the bad file (flash, loudness, dropout, size, caption zone)", str(st))
    good = d / "good.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=30:d=6", "-f", "lavfi", "-i",
       "anoisesrc=color=pink:amplitude=0.3:d=6:sample_rate=48000", "-af", "loudnorm=I=-14:TP=-1.5",
       "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-shortest", good)
    (d / "cues.json").write_text(json.dumps({"cues": [{"at": 0.2, "end": 1.4, "text": "Hi"}]}))
    r = data(await c.call_tool("final_check", {"video": str(good), "cues_path": str(d / "cues.json"), "caption_y": 0.72}))
    st = {x["check"]: x["status"] for x in r.get("checks", [])}
    ok(st.get("flash") == "PASS" and st.get("format") == "PASS" and st.get("captions") == "PASS"
       and st.get("dropouts") == "PASS" and st.get("loudness") in ("PASS", "WARN"), "final_check: a clean file passes",
       str(r.get("lines")))
    # --- cut: cover insert over a clip (audio kept) + roomtone on a muted clip + deflash on by default
    clips = d / "clips"
    clips.mkdir(exist_ok=True)
    _sh.copy(d / "phone-mock.mp4", clips / "phone.mp4")
    ff("-f", "lavfi", "-i", "testsrc2=s=480x854:r=24:d=4", "-f", "lavfi", "-i",
       "anoisesrc=color=pink:amplitude=0.01:d=4:sample_rate=48000", "-f", "lavfi", "-i", "sine=f=300:d=4",
       "-filter_complex", "[2:a]volume='if(lt(mod(t,0.8),0.4),0.5,0)':eval=frame[s];[1:a][s]amix=inputs=2:normalize=0[a]",
       "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", clips / "T1.mp4")
    edl = d / "edit" / "edl.json"
    edl.parent.mkdir(exist_ok=True)
    edl.write_text(json.dumps({"canvas": {"w": 480, "h": 854, "fps": 24}, "main": [
        {"id": "T1", "src": "../clips/T1.mp4", "in": 0.0, "out": 3.5,
         "cover": [{"src": "../clips/phone.mp4", "at": 1.0, "dur": 1.5}]},
        {"id": "INS", "src": "../clips/phone.mp4", "in": 0.0, "out": 1.0, "mute": True},
        {"id": "T1b", "src": "../clips/T1.mp4", "in": 0.0, "out": 2.0}]}))
    r = data(await c.call_tool("cut", {"edl_path": str(edl)}))
    print("[cut cover+roomtone]", r.get("deflash"), r.get("roomtone"))
    ok(isinstance(r.get("roomtone"), dict) and r["roomtone"]["filled"] and r.get("deflash") == "no stray frames",
       "cut: muted insert gap filled with room tone, deflash ran", r.get("error", ""))
    sc = data(await c.call_tool("sync_check", {"video": r["out"]}))
    ok(sc.get("in_sync"), "cut: sync_check clean with a cover insert (covered picture skipped)", str(sc.get("off")))
    ok(abs(luma(r["out"], 1.8) - luma(d / "phone-mock.mp4", 0.8)) < 25, "cut: cover shows the insert over T1")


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
    ok(r.returncode == 0 and line.startswith("Keys: kie set, openai missing, scrapecreators missing, elevenlabs missing, "
                                             "higgsfield missing")
       and line.count(",") == 4, "keys: kie, openai, scrapecreators + elevenlabs + higgsfield (optional); old extra key "
       "line ignored",
       line[:90])
    r = cli(kh, "setup", stdin="\ntest-file-openai-4444\ntest-file-sc-5555\n")
    out = r.stdout + r.stderr
    ok(r.returncode == 0 and "KIE_API_KEY" in out and "OPENAI_API_KEY" in out and "SCRAPECREATORS_API_KEY" in out
       and "ELEVENLABS_API_KEY" in out and "optional" in out and out.count("[saved]") + out.count("[not set]") == 4
       and GONE not in out.lower() and "test-file-sc-5555" not in out,
       "setup prompts for kie, openai and the optional scrapecreators + elevenlabs keys (hidden)",
       out.strip().splitlines()[-1][:70])
    saved = (kh / "keys.env").read_text()
    ok("KIE_API_KEY=test-file-kie-3333" in saved and "OPENAI_API_KEY=test-file-openai-4444" in saved
       and "SCRAPECREATORS_API_KEY=test-file-sc-5555" in saved and OLD_KEY not in saved,
       "setup keeps kie, adds openai + scrapecreators, drops the unused old line")
    r = cli(kh, "setup", stdin="\n")
    ok(r.returncode == 0 and "SCRAPECREATORS_API_KEY=test-file-sc-5555" in (kh / "keys.env").read_text(),
       "setup with short input keeps every saved key (no crash at end of input)")
    r = cli(kh, "keys")
    ok("scrapecreators set" in r.stdout and "test-file-sc-5555" not in r.stdout, "keys: scrapecreators set, never printed")


def update_checks(tmp):
    """Update check: newer version on main -> {installed, latest, how}; same/older -> nothing; offline -> skipped
    (no fetch at all); fetch errors never raise and are cached 6 h; versions and CHANGELOG copies stay in sync."""
    from drama_studio import __version__, updates
    import re, time
    pyver = re.search(r'(?m)^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text()).group(1)
    ok(pyver == __version__, "version matches in pyproject.toml and __init__.py", pyver)
    ok((ROOT / "CHANGELOG.md").read_text() == (CONTENT / "CHANGELOG.md").read_text(),
       "CHANGELOG.md copied into the package (cp CHANGELOG.md src/drama_studio/content/CHANGELOG.md)")
    ok(updates.whats_new().startswith(f"v{__version__}: "), "top CHANGELOG entry is the current version",
       updates.whats_new()[:50])
    ok(updates.newer("0.10.0", "0.9.9") and updates.newer("1.0", "0.9") and not updates.newer("0.4.1", "0.4.1")
       and not updates.newer("0.4.0", "0.4.1") and not updates.newer("junk", "0.4.1"), "version compare")
    from drama_studio import server as srv
    ok(all("`update`" in t and "once" in t for t in (srv.INSTRUCTIONS, srv.LOCAL_INSTRUCTIONS)),
       "server instructions: mention an update to the member once")
    calls = []

    def fetch_newer():
        calls.append(1)
        return '[project]\nname = "drama-studio"\nversion = "9.9.9"\n'

    old = os.environ.pop("DRAMA_STUDIO_OFFLINE", None)
    try:
        d = tmp / "upd-newer"
        u = updates.check(d, "0.4.1", fetch=fetch_newer)
        ok(u and u["installed"] == "0.4.1" and u["latest"] == "9.9.9" and "Restart" in u["how"],
           "mock newer version -> update {installed, latest, how}", str(u)[:70])
        ok(set(u) == {"installed", "latest", "how"}, "update has exactly installed/latest/how")
        updates.check(d, "0.4.1", fetch=fetch_newer)
        ok(len(calls) == 1 and (d / updates.CACHE_FILE).is_file(), "result cached in the data dir (one fetch)")
        updates.check(d, "0.4.1", fetch=fetch_newer, now=time.time() + updates.CACHE_TTL_S + 5)
        ok(len(calls) == 2, "cache expires after 6 h")
        ok(updates.check(tmp / "upd-same", "9.9.9", fetch=fetch_newer) is None, "same version -> no update")
        ok("redeploy" in updates.check(tmp / "upd-host", "0.4.1", local=False, fetch=fetch_newer)["how"],
           "hosted mode: how = redeploy")

        def boom():
            raise OSError("network down")
        ok(updates.check(tmp / "upd-err", "0.4.1", fetch=boom) is None, "fetch error never raises")
        ok(updates.check(tmp / "upd-err", "0.4.1", fetch=fetch_newer) is None, "failed fetch cached (no 3 s retry)")
        os.environ["DRAMA_STUDIO_OFFLINE"] = "1"
        n = len(calls)
        ok(updates.check(tmp / "upd-off", "0.4.1", fetch=fetch_newer) is None and len(calls) == n
           and not (tmp / "upd-off").exists(), "DRAMA_STUDIO_OFFLINE=1 skips the check (no fetch, no cache)")
    finally:
        os.environ.pop("DRAMA_STUDIO_OFFLINE", None)
        if old is not None:
            os.environ["DRAMA_STUDIO_OFFLINE"] = old


async def update_server_checks(tmp):
    """Through the real stdio server: offline -> no update; a fresh cache saying 9.9.9 -> start_here shows it."""
    from drama_studio import __version__
    import time
    async with server(tmp / "upd-home-off") as c:
        d = data(await c.call_tool("start_here", {}))
        ok("update" not in d and d["version"] == __version__ and d["whats_new"].startswith(f"v{__version__}"),
           "start_here offline: version + whats_new, no update", d["whats_new"][:50])
    home = tmp / "upd-home"
    home.mkdir()
    (home / "update_check.json").write_text(json.dumps({"checked": time.time(), "latest": "9.9.9"}))
    async with server(home, {"DRAMA_STUDIO_OFFLINE": "0"}) as c:
        d = data(await c.call_tool("start_here", {"stage": "script"}))
        ok(d.get("update", {}).get("latest") == "9.9.9" and d["update"]["installed"] == __version__,
           "start_here shows update when a newer version exists", str(d.get("update"))[:70])
    (home / "update_check.json").write_text(json.dumps({"checked": time.time(), "latest": __version__}))
    async with server(home, {"DRAMA_STUDIO_OFFLINE": "0"}) as c:
        d = data(await c.call_tool("start_here", {"stage": "script"}))
        ok("update" not in d, "start_here: no update key when up to date")


async def research_v2_checks(tmp):
    """Research v2 over stdio: scrape_ads dry run + refusal without key + fallback URLs, manual paste, a 'live' run
    with a fake key that the offline guard stops (no network), competitors, find_stories saving, digest citations,
    import_results, the ideas loop, review decisions, and start_here stage=script showing the approved idea."""
    import research_v2_fixtures as fx
    home = tmp / "v2-home"
    proj = tmp / "v2-project"
    async with server(home) as c:
        tools = {t.name for t in (await c.list_tools()).tools}
        ok({"scrape_ads", "competitors", "research_digest", "import_results", "generate_ideas", "save_ideas",
            "review_ideas"} <= tools, "stdio list_tools has the research v2 tools")
        d = data(await c.call_tool("scrape_ads", {"project_dir": str(proj)}))
        ok(d.get("needs_competitors") and "3-6 competitor brand names" in d["message"] and "competitors" in d["message"]
           and d["credits"] == 0 and "plan" not in d, "scrape_ads no query + no competitor brands: asks the member "
           "for 3-6 brands (no keyword search)", d.get("message", "")[:60])
        d = data(await c.call_tool("scrape_ads", {"query": "memorial gift", "project_dir": str(proj), "pages": 3,
                                                  "max_pages": 2}))
        ok(d["mode"] == "brand" and d["plan"]["requests"][0]["params"].get("query") == "memorial gift"
           and d["plan"]["requests"][0]["endpoint"].endswith("/search/ads"),
           "scrape_ads: brand search is the default mode (ad search by name, filtered to the brand)")
        ok(d["dry_run"] and d["plan"]["est_credits"] == 2 and not d["key_present"] and "fallback" in d
           and "facebook.com/ads/library" in d["fallback"]["urls"][0]["url"] and "credits" in d["note"],
           "scrape_ads meta: dry run by default, credit estimate, no key -> free Ad Library URLs",
           d["fallback"]["urls"][0]["url"][:80])
        d = data(await c.call_tool("scrape_ads", {"query": "memorial gift", "project_dir": str(proj), "dry_run": False}))
        ok(d.get("error") == "refused" and "drama-studio setup" in d["reason"] and d["fallback"]["urls"],
           "scrape_ads live without key: refused, points at setup + the free path")
        d = data(await c.call_tool("scrape_ads", {"source": "tiktok", "query": "gift", "project_dir": str(proj)}))
        ok(any("creativecenter" in u["url"] for u in d["urls"]) and d["credits"] == 0, "scrape_ads tiktok: URLs only")
        d = data(await c.call_tool("scrape_ads", {"source": "manual", "pasted": fx.PASTED_CARDS, "name": "pasted",
                                                  "project_dir": str(proj)}))
        board = proj / "research" / "ads" / "manual" / "pasted" / "board.md"
        ok(d["count"] == 3 and board.is_file() and d["top"][0]["why"] and any(
            "new_and_scaling" in t["flags"] for t in d["top"]), "scrape_ads manual: pasted cards ranked + board.md saved")
        d = data(await c.call_tool("scrape_ads", {"source": "manual", "pasted": json.dumps(fx.SEARCH_PAGE),
                                                  "name": "gift search", "project_dir": str(proj)}))
        ok(d["count"] == 3 and d["top"][0]["id"] == "2001", "scrape_ads manual: pasted ScrapeCreators JSON")
        d = data(await c.call_tool("competitors", {"product": "engraved necklace", "project_dir": str(proj)}))
        ok("engraved necklace gift" in d["keywords"] and any(p["page"] == "Other Gift Shop" for p in d["advertisers_seen"])
           and d["free_urls"], "competitors suggest: keywords + advertisers seen in saved boards")
        d = data(await c.call_tool("competitors", {"action": "save", "brands": ["Other Gift Shop",
                                                   {"name": "Third Store", "page_id": "333"}],
                                                   "keywords": ["engraved necklace"], "project_dir": str(proj)}))
        st = (proj / "STYLE.md").read_text()
        ok(d["ok"] and (proj / "research" / "competitors.json").is_file() and "Competitors to watch: Other Gift Shop, "
           "Third Store" in st and "mode=page_id query='333'" in " ".join(d["next"]),
           "competitors save: research/competitors.json + STYLE.md line")
        d = data(await c.call_tool("scrape_ads", {"project_dir": str(proj)}))
        rq = d["plan"]["requests"]
        ok(d["dry_run"] and d.get("brands_from") == "research/competitors.json"
           and d["queries"] == ["Other Gift Shop", "Third Store"] and rq[0]["params"].get("query") == "Other Gift Shop"
           and rq[1]["params"].get("pageId") == "333" and d["plan"]["est_credits"] == 4,
           "scrape_ads no query: scrapes the saved competitor brands (page_id when saved), cost = pages x brands")
        projp = tmp / "v2-pack"
        await c.call_tool("use_pack", {"pack": "tulas", "project_dir": str(projp)})
        tb = ["Resilia", "Lymphoria", "Avera", "Ryze", "Vera's Copper"]
        d = data(await c.call_tool("scrape_ads", {"project_dir": str(projp)}))
        ok(d.get("brands_from") == "brand pack" and d["queries"] == tb and d["mode"] == "brand"
           and d["own_brand_excluded"] == ["Tulas"] and d["plan"]["est_credits"] == 10 and "2 pages x 5 brands" in d["note"],
           "scrape_ads no query + tulas pack: the 5 pack competitor brands, own brand excluded", d.get("note", "")[:90])
        d = data(await c.call_tool("scrape_ads", {"brands": ["A Co", "B Co", "C Co"], "pages": 3, "max_pages": 3,
                                                  "project_dir": str(projp)}))
        ok(len(d["plan"]["requests"]) == 3 and d["plan"]["est_credits"] == 9 and d["queries"] == ["A Co", "B Co", "C Co"],
           "scrape_ads brands=[3]: one query per brand, cost = 3 pages x 3 brands")
        d = data(await c.call_tool("scrape_ads", {"query": "Tulas", "project_dir": str(projp)}))
        ok(d["own_brand_excluded"] == [] and d["queries"] == ["Tulas"], "scrape_ads query=<own brand>: allowed explicitly")
        d = data(await c.call_tool("competitors", {"project_dir": str(projp)}))
        ok(d["brands"][:5] == tb and d["from_pack"]["brands"] == tb and "morse code necklace" in d["keywords"]
           and "brand" in d["how"][0].lower(), "competitors suggest: pack brands first, keywords secondary")
        lst = {"kind": "Listing", "data": {"children": [{"kind": "t3", "data": {
            "id": "s1", "title": "My sister called my gift cheap at the family dinner and then read the note",
            "selftext": "Turns out she had been jealous for years.", "score": 900, "num_comments": 400,
            "subreddit": "TrueOffMyChest", "permalink": "/r/TrueOffMyChest/comments/s1/x/"}}]}}
        d = data(await c.call_tool("find_stories", {"keywords": "gift", "reddit_json": json.dumps(lst),
                                                    "project_dir": str(proj)}))
        ok(d["count"] == 1 and (proj / "research" / "stories" / "stories.json").is_file(),
           "find_stories with project_dir saves research/stories/stories.json")
        await c.call_tool("research_product", {"product": "engraved necklace", "project_dir": str(proj), "text":
                          "5 stars. She never takes it off.\n\n1 star. Too pricey for what it is.\n\n"
                          "5 stars. I cried when I read the message."})
        (proj / "ads" / "the-toast").mkdir(parents=True)
        (proj / "ads" / "the-toast" / "SCRIPT.md").write_text("TITLE: The Toast\n\nBEAT 1: Kitchen\nA: Hi.\n")
        r = data(await c.call_tool("import_results", {"pasted": fx.ADS_MANAGER_CSV, "source": "ads manager",
                                                      "project_dir": str(proj)}))
        ok(r["rank_by"] == "roas" and r["ads"][0]["linked"]["slug"] == "the-toast" and r["log_offer"]
           and (proj / "research" / "results" / "results.json").is_file() and "logged" not in r,
           "import_results: mapped, ranked, linked to ads/the-toast, offers to log (does not log yet)")
        r = data(await c.call_tool("import_results", {"pasted": fx.ADS_MANAGER_CSV, "log_to_style": ["the-toast hook A"],
                                                      "project_dir": str(proj)}))
        st = (proj / "STYLE.md").read_text()
        ok(len(r["logged"]) == 1 and "[the-toast hook A]" in st and "ROAS 2.67" in st,
           "import_results log_to_style: logged to STYLE.md 'Hooks that worked FOR ME'")
        dg = data(await c.call_tool("research_digest", {"project_dir": str(proj)}))
        ok({"ad", "story", "buyer_quote", "result"} <= set(dg["counts"]) and "**A1**" in dg["digest_md"]
           and (proj / "research" / "DIGEST.md").is_file() and "source:" in dg["digest_md"],
           "research_digest: cited brief written to research/DIGEST.md", str(dg["counts"]))
        g = data(await c.call_tool("generate_ideas", {"n": 5, "project_dir": str(proj)}))
        ok(g["n"] == 5 and "stranger gets the hook" in g["brief"] and "hooks" in g["schema"]["fields"] and g["evidence"]
           and "save_ideas" in " ".join(g["instructions"]), "generate_ideas: evidence + schema + short brief")
        eids = [e["id"] for e in g["evidence"]]
        base = {"product_role": "the proof", "cast": "two cousins, 40s", "setting": "a moving day", "length_s": 70,
                "risk": "none", "buyer": "women 35-55 buying for a cousin or herself",
                "purchase_trigger": "she gives the matching one away", "who_it_is_for": "self + gift: a cousin",
                "product_is_plot": True}
        cards = [{**base, "title": f"Card {i}", "engine": e, "logline": f"Fresh plot {i} about a borrowed coat and a "
                  f"missing photo album {i}", "hooks": [{"line": f"That is MY coat{i}!", "action": f"she rips the coat {i} off the hanger"}, f"h2 {i} he throws the album", f"h3 {i} question?"],
                  "why": [{"point": "proof", "cite": [eids[i % len(eids)]]}]}
                 for i, e in enumerate(["betrayal", "betrayal", "rivalry", "grief_loss", "class_clash"])]
        bad = [dict(x) for x in cards]
        bad[2] = {**bad[2], "logline": ""}
        d = data(await c.call_tool("save_ideas", {"cards": bad, "project_dir": str(proj)}))
        ok(d.get("error") == "cards rejected" and "logline" in json.dumps(d["problems"])
           and not (proj / "research" / "IDEAS.md").exists(), "save_ideas: a card without a logline rejected, nothing saved")
        d = data(await c.call_tool("save_ideas", {"cards": cards, "project_dir": str(proj)}))
        ok(d.get("ok") and [x["id"] for x in d["saved"]] == ["I1", "I2", "I3", "I4", "I5"], "save_ideas: valid cards saved",
           str(d)[:120])
        rv = data(await c.call_tool("review_ideas", {"project_dir": str(proj)}))
        ok(len(rv["ask"]) == 5 and rv["ask"][0]["choices"][0] == "approve" and rv["shortcut"]["max"] == 3
           and "clarify" in rv["how"], "review_ideas show: cards + buttons per card + top-3 shortcut")
        ok(rv["cards"][0]["buyer"] and rv["cards"][0]["purchase_trigger"] and "buys when:" in rv["ask"][0]["question"]
           and "- Buyer:" in rv["cards_md"], "review_ideas show: buyer + purchase trigger on every card")
        # 0.8.0 e2e fixes through the MCP server
        ms = data(await c.call_tool("my_style", {"action": "show", "project_dir": str(proj)}))
        ok(ms.get("exists") is not None and "error" not in ms, "my_style action=show = get")
        me = await c.call_tool("my_style", {"action": "explode", "project_dir": str(proj)})
        etxt = json.dumps([x.text for x in me.content])
        ok("show" in etxt and "questions" in etxt and "audience" in etxt and "pacing" in etxt,
           "my_style unknown action: error lists the actions and the section keys for update", etxt[:120])
        vsrc = tmp / "board-ad.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=360x640:r=24:d=3",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(vsrc)], check=True)
        d = data(await c.call_tool("scrape_ads", {"source": "manual", "name": "inspo", "project_dir": str(proj),
                                                  "pasted": json.dumps([{"id": "7777001", "page": "Story Brand",
                                                                         "days": 40, "copies": 3, "video_url": str(vsrc),
                                                                         "duration_s": 3}])}))
        d = data(await c.call_tool("scrape_ads", {"source": "meta", "fetch_top": 1, "format": "all",
                                                  "project_dir": str(proj)}))
        ok(d.get("from_board", "").endswith("manual/inspo/ads.json") and d["note"].startswith("fetched from the saved")
           and d["fetched"][0]["id"] == "7777001", "scrape_ads fetch_top without name: uses the board saved last, no "
           "scrape", str(d)[:160])
        bdx = data(await c.call_tool("breakdown_ad", {"source": "https://www.facebook.com/ads/library/?id=7777001",
                                                       "project_dir": str(proj), "transcribe": "none"}))
        bmd = pathlib.Path(bdx["breakdown_md"]).read_text()
        ok("/research/breakdowns/ad-7777001/" in bdx["breakdown_md"] and bmd.startswith("# Breakdown: Story Brand, ad "
           "7777001") and "40 days live" in bmd, "breakdown_ad on a board ad: research/breakdowns/ad-<id>/ + board "
           "metadata", bdx["breakdown_md"])
        rv = data(await c.call_tool("review_ideas", {"action": "decide", "project_dir": str(proj), "decisions": [
            {"id": "I3", "decision": "approve", "note": "yes, this one"}, {"id": "I1", "decision": "reject"}]}))
        ok([x["id"] for x in rv["approved"]] == ["I3"] and "Decision: **approve**: yes, this one" in
           (proj / "research" / "IDEAS.md").read_text(), "review_ideas decide: persisted to IDEAS.md")
        sh = data(await c.call_tool("start_here", {"stage": "script", "project_dir": str(proj)}))
        ok([x["id"] for x in sh["approved_ideas"]] == ["I3"] and "approved idea" in sh["current"]["do"],
           "start_here stage=script reads the approved ideas")
        rr = (await c.read_resource("drama://guide/ideation")).contents[0].text
        pi = (await c.get_prompt("ideas", {"n": "8"})).messages[0].content.text
        ok("# Ideation guide" in rr and "generate_ideas n=8" in pi and "review_ideas" in pi,
           "resource drama://guide/ideation + prompt ideas")
    async with server(home, {"SCRAPECREATORS_API_KEY": "test-fake-sc-key-7777"}) as c:
        d = data(await c.call_tool("scrape_ads", {"query": "memorial gift", "project_dir": str(proj)}))
        ok(d["key_present"] and "fallback" not in d, "scrape_ads dry run sees the saved key (not echoed)")
        d = data(await c.call_tool("scrape_ads", {"query": "memorial gift", "project_dir": str(proj), "dry_run": False}))
        ok(d.get("calls") == 0 and d["count"] == 0 and any("offline" in e for e in d["errors"]),
           "scrape_ads live with a key: offline guard stops the call (no network in tests)", str(d.get("errors"))[:80])
        sh = data(await c.call_tool("start_here", {}))
        ok(sh["optional_keys"]["scrapecreators"] is True and sh["keys"] == {"kie": False, "openai": False},
           "start_here: optional ScrapeCreators key shown separately")
        ok("test-fake-sc-key-7777" not in json.dumps([d, sh]), "ScrapeCreators key never echoed")


async def main():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="drama-studio-stdio-"))
    keys_cli_checks(tmp)
    update_checks(tmp)
    await update_server_checks(tmp)
    await research_v2_checks(tmp)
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
        ok({"cut", "sync_check", "captions", "review_pack", "download", "words", "frames", "list_models", "render_clip", "make_image", "music", "list_music", "my_style",
            "start_here", "estimate", "budget", "find_stories", "research_product", "breakdown_ad", "remix_plan",
            "originality_check", "phone_insert", "deflash", "voice_clip", "roomtone", "final_check"} <= set(tools),
           f"stdio list_tools ({len(tools)}) incl. local edit + research tools")
        d = data(await c.call_tool("start_here", {}))
        ok(d["mode"] == "local" and d["member"] == "local" and d["next"]["stage"] == "setup"
           and d["workflow"].startswith("setup -> research")
           and len(d["stages"][0]["tools"]) == len(set(d["stages"][0]["tools"])), "start_here (local mode): setup -> "
           "research, no duplicate tools",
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
        ok(rs["current"]["tools"][:3] == ["research_product", "competitors", "scrape_ads"]
           and {"breakdown_ad", "find_stories", "research_digest", "generate_ideas", "save_ideas", "review_ideas",
                "import_results"} <= set(rs["current"]["tools"])
           and rs["next"]["stage"] == "concept" and rs["workflow"].startswith("setup -> research")
           and "use_pack" in rs["current"]["do"] and "review_ideas" in rs["current"]["do"]
           and "drama://guide/ideation" in rs["current"]["read"],
           "start_here: research stage = the v2 flow (pack -> product -> ads -> breakdowns -> stories -> digest -> "
           "ideas -> review)", rs["workflow"][:40])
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

        # ---------------- structured video prompt + render_clip final prompt (pad ignore line, ref scoping)
        import re as _re
        beat4 = "BEAT 4:" + script.split("BEAT 4:")[1].split("BEAT 5:")[0]
        cast = [{"name": "Maya", "look": "early 30s, dark hair", "wardrobe": "gray knit sweater", "position":
                 "standing at the end of the table", "face_ref": True, "voice_ref": True},
                {"name": "Renee", "look": "late 30s, sharp bob", "wardrobe": "black blouse", "position": "seated left of Dad",
                 "face_ref": True, "voice_ref": True},
                {"name": "Dad", "look": "60, gray beard", "wardrobe": "blue shirt", "position": "head of the table",
                 "face_ref": True}]
        vp = data(await c.call_tool("build_video_prompt", {"beat_text": beat4, "characters": cast, "room": "dining room",
                                                           "time_of_day": "night", "room_ref": "true"}))
        P = vp["prompt"]
        print("\n[build_video_prompt BEAT 4]\n" + P + "\n")
        heads = [h for h in ("REFERENCES:", "STYLE:", "SCENE:", "SHOTS:", "RULES:", "CONTINUITY:", "PACE:")]
        pos = [P.find(h) for h in heads]
        ok(all(x >= 0 for x in pos) and pos == sorted(pos), "build_video_prompt: 7 labeled blocks in order")
        shots = _re.findall(r"^SHOT (\d+) \((\d+)-(\d+)s\), ([^:]+): (.*)$", P, _re.M)
        ok(shots and int(shots[0][1]) == 0 and int(shots[-1][2]) == vp["duration"]
           and all(int(shots[i][2]) == int(shots[i + 1][1]) for i in range(len(shots) - 1))
           and all(len(set(_re.findall(r"([A-Z]+) says:", s[4]))) <= 1 for s in shots)
           and (len(shots) <= -(-vp["duration"] * 4 // 15) or any("split the beat" in w for w in vp["warnings"])),
           "SHOT timings cover the duration, one speaker per shot, over ~4 per 15 s warns to split",
           f"{len(shots)} shots / {vp['duration']}s")
        last = shots[-1]
        ok("single on RENEE" in last[3] and last[4].count(" says:") == 1 and "I'm sorry, Maya." in last[4],
           "the last line gets its own single on the speaker", last[3])
        att = vp["attach"]
        ok(len(att["image_urls"]) == 4 and len(att["audio_urls"]) == 2 and att["video_urls"] == []
           and "@Image1 only for the room" in P and "@Image2 only for MAYA's face" in P and "@Image4 only for DAD's face" in P
           and "@Audio1 only for MAYA's voice" in P and "@Audio2 only for RENEE's voice" in P
           and "RENEE" in att["image_urls"][2] and "RENEE" in att["audio_urls"][1],
           "scoped @Image/@Audio indices match the attach order")
        ok(vp["pace"] == "heavy" and "silent beat" in P and "windows black" in P, "pilot beat -> heavy pace auto")
        b1 = data(await c.call_tool("build_video_prompt", {"beat_text": "BEAT 1:" + script.split("BEAT 1:")[1].split("BEAT 2:")[0],
                                                           "characters": cast}))
        ok(b1["pace"] == "brisk" and "Brisk" in b1["prompt"], "non-payoff beat -> brisk pace auto")
        ok(not any(w in P.lower() for w in ("cinematic", "bokeh", "shallow depth")), "no glossy-film words in the prompt")
        imgs = [f"https://example.com/refs/{i}.png" for i in range(4)]
        auds = ["https://example.com/refs/maya.mp3", "https://example.com/refs/renee.mp3"]
        rc = {"slug": "the-toast", "clip_id": "T4", "model": "seedance-2.5", "duration": vp["duration"],
              "prompt": P, "image_urls": imgs, "audio_urls": auds}
        d = data(await c.call_tool("render_clip", rc))
        fp = d["plan"]["prompt"]
        print("[render_clip final prompt tail]", fp[-120:].replace("\n", " | "))
        ok(d["plan"]["pad_ref_video"] and d["plan"]["pad_ref"] == "@Video1" and fp.startswith(P) and
           fp.endswith("Ignore the reference video @Video1 entirely (it is only a technical placeholder).")
           and not d.get("ref_warnings"), "render_clip dry run: final prompt with the pad @Video1 ignore line, no warnings")
        d = data(await c.call_tool("render_clip", {**rc, "prompt": P + "\nIgnore the reference video @Video1."}))
        ok(d["plan"]["prompt"].count("@Video1") == 1, "pad line not added twice when the prompt already names it")
        own = {**rc, "video_urls": ["https://example.com/refs/move.mp4"], "ref_video_seconds": 3, "pad_ref_video": True}
        d = data(await c.call_tool("render_clip", own))
        fp = d["plan"]["prompt"]
        ok(d["plan"]["pad_ref"] == "@Video2" and "Ignore the reference video @Video2 entirely" in fp
           and "@Video1" not in fp.replace(P, "") and any("scope each one" in w for w in d.get("ref_warnings", []))
           and any("@Video1" in w and "never mentioned" in w for w in d["ref_warnings"])
           and "+5s ref" in d["plan"]["billing"], "own video + pad: pad becomes @Video2, own video must be scoped",
           d["plan"]["billing"])
        d = data(await c.call_tool("render_clip", {**own, "pad_ref_video": None}))
        ok(d["plan"]["pad_ref_video"] is False and "Ignore the reference video" not in d["plan"]["prompt"],
           "pad auto: off when you attach your own video")
        d = data(await c.call_tool("render_clip", {**rc, "image_urls": imgs + ["https://example.com/refs/extra.png"],
                                                   "audio_urls": auds + ["https://example.com/refs/x.mp3"]}))
        w = " ".join(d.get("ref_warnings", []))
        ok("@Image5" in w and "@Audio3" in w and d["dry_run"], "attached refs never mentioned -> warning, not failure", w[:90])

        d = data(await c.call_tool("make_image", {"provider": "manual", "prompt": "portrait", "image_urls": [str(face)]}))
        ok(d["provider"] == "manual" and d["attach"] == [str(face.resolve())] and d["credits"] == 0,
           "make_image manual: free, local ref path accepted")
        d = data(await c.call_tool("make_image", {"provider": "hermes", "prompt": "portrait", "slug": "toast",
                                                  "ref_id": "maya-face", "image_urls": [str(face)]}))
        ok(d["provider"] == "hermes" and d["credits"] == 0 and d["save_to"].endswith("ads/toast/refs/maya-face.png")
           and "image_generate" in d["steps"][0] and "openai-codex" in d["note"],
           "make_image hermes: free, agent's own image tool, save path + ChatGPT setup note")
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

        # ---------------- music bed on synthetic audio: sine "dialogue" bursts + a short tone "song" (loops)
        mv = proj / "ads" / "the-toast" / "edit" / "dlg.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=360x640:r=24:d=8",
                        "-f", "lavfi", "-i", "sine=f=440:d=8,volume='if(lt(mod(t,2),1.3),1,0)':eval=frame",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(mv)], check=True)
        song = proj / "music" / "song.wav"
        song.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:d=3", "-af",
                        "volume=0.8", str(song)], check=True)
        mo = proj / "ads" / "the-toast" / "edit" / "dlg-music.mp4"
        d = data(await c.call_tool("music", {"video": str(mv), "music_path": str(song), "out": str(mo)}))
        print("[music]", json.dumps({k: d.get(k) for k in ("duration_s", "video_s", "looped", "ducked", "loudness")}))
        L = d.get("loudness", {})
        ok(mo.is_file() and abs(d["duration_s"] - d["video_s"]) < 0.05 and d["looped"] and d["ducked"]
           and L["music_bed_lufs"] < L["dialogue_lufs"] and L["music_under_dialogue_db"] >= 10
           and abs(L["final_lufs"] + 14) <= 1.5, "music tool: output exists, length = video, music under dialogue, -14 LUFS",
           d.get("error", ""))
        d = data(await c.call_tool("music", {"video": str(mv), "music_path": str(song), "out": str(mo),
                                             "sections": [[2, 5]], "duck": False, "start_at": 1}))
        ok(d.get("sections") == [[2.0, 5.0]] and abs(d["duration_s"] - d["video_s"]) < 0.05
           and d["loudness"]["music_bed_lufs"] < d["loudness"]["dialogue_lufs"], "music tool: sections only, no duck")
        d = data(await c.call_tool("music", {"video": str(mv), "music_path": str(tmp / "none.mp3")}))
        ok("not found" in d.get("error", ""), "music tool: missing song -> clear error")

        await production_checks(c, tmp / "prod")

        d = data(await c.call_tool("cut", {"edl_path": str(tmp / "missing.json")}))
        ok("not found" in d.get("error", ""), "cut reports a missing EDL as an error (never raises)")
        d = data(await c.call_tool("download", {"url": "https://example.com/x.mp4", "out": str(tmp / "x.mp4")}))
        ok("offline" in d.get("error", ""), "download blocked offline")

    # ---------------- music presets + the member's STYLE.md (own DRAMA_STUDIO_HOME, own project folder)
    home2, proj2 = tmp / "home2", tmp / "project2"
    proj2.mkdir()
    async with server(home2) as c:
        tools = sorted(t.name for t in (await c.list_tools()).tools)
        ok({"list_music", "my_style"} <= set(tools), "stdio list_tools has list_music + my_style")
        lm = data(await c.call_tool("list_music", {}))
        ids = [p["id"] for p in lm["presets"]]
        print("[list_music]", [(p["id"], p["duration"], p["start_at"]) for p in lm["presets"]])
        ok(lm["count"] == 6 and {"story-ill-tell", "storytelling", "sad", "a-close-friend", "letter-to-my-younger-self",
                                 "je-te-laisserai-des-mots"} == set(ids)
           and all(p["mood"] and p["best_for"] and p["duration"] > 30 for p in lm["presets"]),
           "list_music (stdio): 6 presets with mood, best_for, duration")
        d = data(await c.call_tool("music", {"video": str(mv), "preset": "storytelling", "out": str(mo)}))
        L = d.get("loudness", {})
        ok(mo.is_file() and abs(d["duration_s"] - d["video_s"]) < 0.05 and d["preset"]["id"] == "storytelling"
           and L["music_under_dialogue_db"] >= 10 and abs(L["final_lufs"] + 14) <= 1.5,
           "music preset on a synthetic video: length = video, bed under the dialogue, -14 LUFS",
           d.get("error", f"under {L.get('music_under_dialogue_db')} dB"))
        d = data(await c.call_tool("music", {"video": str(mv), "preset": "sad", "payoff_at": 5, "out": str(mo)}))
        ok(d["payoff"]["landed"] and d["start_at"] == 31.0 and d["payoff"]["swell_at_in_song"] == 36.0
           and abs(d["duration_s"] - d["video_s"]) < 0.05, "payoff_at picks start_at so the swell lands on it",
           d["payoff"]["note"])
        d = data(await c.call_tool("music", {"video": str(mv), "preset": "nope", "out": str(mo)}))
        ok("unknown music preset" in d.get("error", ""), "unknown preset -> clear error")
        d = data(await c.call_tool("music", {"video": str(mv), "out": str(mo)}))
        ok("preset" in d.get("error", ""), "music without a track or STYLE -> asks for preset or music_path")

        # STYLE.md round trip
        d = data(await c.call_tool("my_style", {"project_dir": str(proj2)}))
        ok(d["exists"] is False and "## Audience" in d["template"] and d["questions"], "my_style get: none yet -> template + interview")
        q = data(await c.call_tool("my_style", {"action": "questions"}))
        ok(len(q["questions"]) >= 10 and any(x["choices"] for x in q["questions"]), "my_style questions: short interview, multiple choice")
        st0 = data(await c.call_tool("start_here", {"stage": "setup"}))
        ok("my_style" in st0["current"]["tools"] and "STYLE.md" in st0["current"]["do"] and st0["style"]["exists"] is False,
           "start_here setup stage: fill STYLE.md with the member")
        d = data(await c.call_tool("my_style", {"action": "set", "project_dir": str(proj2), "fields": {
            "brand_product": {"Brand": "Lumen", "Product": "weighted blanket"},
            "audience": {"Age": "30-50", "Gender": "women"},
            "offer_claims": {"Offer": "buy 2 get 1 free", "Allowed claims": "handmade | ships in 2 days"},
            "engines": {"Prefer": "grief_loss, second_chance, sacrifice_unnoticed"},
            "pacing": {"Default pace": "heavy", "Target length": "45"},
            "look": {"Settings": "lived-in homes", "Wardrobe": "muted everyday clothes", "Cast age range": "30-50"},
            "music": {"Preset": "sad", "Level dB": "-15"}}}))
        sf = proj2 / "STYLE.md"
        ok(d.get("ok") and sf.is_file() and d["summary"]["pace"] == "heavy" and d["summary"]["music_preset"] == "sad",
           "my_style set -> <project>/STYLE.md", d.get("where", d.get("error")))
        g = data(await c.call_tool("my_style", {}))
        ok(g["exists"] and g["where"] == str(sf.resolve()) and g["summary"]["brand"] == "Lumen"
           and g["summary"]["allowed_claims"] == ["handmade", "ships in 2 days"], "my_style get round trip (project remembered)")
        d = data(await c.call_tool("my_style", {"action": "update", "fields": {"tone": "quiet and real, no shouting"}}))
        ok("quiet and real" in sf.read_text() and "Lumen" in sf.read_text(), "my_style update keeps the rest")
        d = data(await c.call_tool("my_style", {"action": "log_result", "ad": "blanket-01", "hook": "You kept her blanket?",
                                                "result": "2.8% CTR, 3 sales day one", "worked": True}))
        d2 = data(await c.call_tool("my_style", {"action": "log_result", "ad": "blanket-02", "hook": "Mom, sit down",
                                                 "result": "flopped, no sales"}))
        txt = sf.read_text()
        ok(d["logged_to"] == "Hooks that worked FOR ME" and d2["logged_to"] == "What failed FOR ME"
           and "You kept her blanket?" in txt.split("## What failed FOR ME")[0] and "Mom, sit down" in
           txt.split("## What failed FOR ME")[1], "my_style log_result -> worked / failed sections")
        sh = data(await c.call_tool("start_here", {}))
        ok(sh["style"]["exists"] and sh["style"]["summary"]["brand"] == "Lumen", "start_here returns the style summary")
        b1 = "BEAT 1:" + script.split("BEAT 1:")[1].split("BEAT 2:")[0]
        vp = data(await c.call_tool("build_video_prompt", {"beat_text": b1, "characters": cast[:2]}))
        ok(vp["pace"] == "heavy" and vp["pace_source"] == "STYLE.md" and "Cast ages: 30-50" not in vp["prompt"]
           and "Setting style: lived-in homes" in vp["prompt"], "build_video_prompt takes pace (heavy) + look from STYLE",
           f"{vp['pace']} / {vp['style_used']}")
        vp2 = data(await c.call_tool("build_video_prompt", {"beat_text": b1, "characters": [{"name": "Maya"}], "pace": "brisk"}))
        ok(vp2["pace"] == "brisk" and vp2["pace_source"] == "given" and "Cast ages: 30-50" in vp2["prompt"]
           and "muted everyday clothes" in vp2["prompt"], "explicit pace wins; cast age + wardrobe from STYLE when not given")
        claim = script.replace("BEAT 2:", "MAYA: It's clinically proven to fix your sleep.\n\nBEAT 2:", 1)
        sc = data(await c.call_tool("script_check", {"script_text": claim, "facts_text": facts}))
        ok(sc.get("style_checked") and any("claim not in your allowed claims" in w and "clinically" in w for w in sc["warns"]),
           "script_check warns on a claim outside STYLE allowed claims", next((w for w in sc["warns"] if "STYLE" in w), ""))
        sc2 = data(await c.call_tool("script_check", {"script_text": script, "facts_text": facts}))
        ok(not any("claim not in" in w for w in sc2["warns"]), "...and not on the clean example")
        rp = data(await c.call_tool("remix_plan", {"breakdown_path": b["breakdown_json"], "facts_text": facts}))
        es = [x["engine"] for x in rp["directions"]]
        pref = {"grief_loss", "second_chance", "sacrifice_unnoticed"}
        ok(len(set(es)) == 3 and sum(e in pref for e in es) == 2 and sum(e not in pref for e in es) == 1
           and any(x.get("outside_your_style") for x in rp["directions"]),
           "remix_plan prefers STYLE engines and includes one direction outside them", str(es))
        d = data(await c.call_tool("music", {"video": str(mv), "out": str(mo)}))
        ok(d.get("preset", {}).get("id") == "sad" and d["level_db"] == -15.0 and "STYLE" in d.get("style", ""),
           "music uses the STYLE preset + level by default", d.get("style", d.get("error", "")))

        # ---------------- brand packs (local): list, start_here pack, use_pack never overwrites, STYLE merge, rules
        lp = data(await c.call_tool("list_packs", {}))
        ok(any(p["id"] == "tulas" and p["name"] and p["summary"] for p in lp["packs"]), "list_packs (stdio) has tulas",
           str([p["id"] for p in lp["packs"]]))
        sp = data(await c.call_tool("start_here", {"stage": "setup", "pack": "tulas"}))
        ok(sp["pack"]["id"] == "tulas" and "use_pack" in sp["pack"]["next"] and "use_pack" in sp["current"]["do"]
           and "use_pack" in sp["current"]["tools"] and any(p["id"] == "tulas" for p in sp["packs"]["available"]),
           "start_here pack=tulas + setup stage mentions packs")
        proj3 = tmp / "project3"
        (proj3 / "refs" / "product").mkdir(parents=True)
        (proj3 / "FACTS.md").write_text("# my own facts\n- Brand: Mine\n")
        own = proj3 / "refs" / "product" / "morse-code-alphabet-chart.jpg"
        own.write_bytes(b"my own file")
        await c.call_tool("my_style", {"action": "set", "project_dir": str(proj3), "fields": {
            "tone": "quiet and real", "audience": {"Age": "40-60", "Gender": "women"}}})
        up = data(await c.call_tool("use_pack", {"pack": "tulas", "project_dir": str(proj3)}))
        st3 = (proj3 / "STYLE.md").read_text()
        ok(up.get("ok") and (proj3 / "FACTS.md").read_text().startswith("# my own facts")
           and "- Brand: Tulas" in (proj3 / "FACTS.pack.md").read_text() and up["facts"]["path"].endswith("FACTS.pack.md"),
           "use_pack keeps the member's FACTS.md, writes FACTS.pack.md", up.get("error", ""))
        stat = [p["status"] for p in up["photos"]]
        ok(len(up["photos"]) == 8 and stat.count("copied") == 7 and own.read_bytes() == b"my own file"
           and all(pathlib.Path(p).is_file() for p in up["product_refs"])
           and not any("name-label" in p for p in up["product_refs"]) and len(up["labeled_photos"]["files"]) == 3,
           "use_pack copies photos to refs/product/, never overwrites a file", str(stat))
        ok("quiet and real" in st3 and "- Age: 40-60" in st3 and "- Brand pack: tulas" in st3 and "TOO-lus" in st3
           and "Audience" in up["style"]["kept_your_answers"] and "Brand + product" in up["style"]["filled_from_pack"]
           and "Tone and taste notes" not in up["style"]["still_empty"],
           "use_pack STYLE merge: keeps the member's answers, fills empty sections, records the pack", str(up["style"]))
        g3 = data(await c.call_tool("my_style", {"project_dir": str(proj3)}))
        q3 = data(await c.call_tool("my_style", {"action": "questions", "project_dir": str(proj3)}))
        s3 = data(await c.call_tool("start_here", {}))
        asked3 = {x["section"] for x in q3["questions"]}
        ok("Pacing" not in up["style"]["still_empty"] and "Pacing" not in up["style"]["filled_from_pack"]
           and any(x.startswith("Pacing: default pace still to ask") for x in up["style"]["partly_filled"])
           and any(x.get("confirm") and x["section"] == "angles" for x in q3["questions"])
           and "audience" in q3["update_keys"]
           and "pacing" in asked3 and "tone" not in asked3
           and "audience" not in asked3 and "brand_product" not in asked3 and "look" in asked3
           and {x["section"] for x in g3["still_to_ask"]} == asked3 and "pacing" in g3["summary"]["empty"]
           and "pacing" in s3["style"]["summary"]["empty"] and "angles" in s3["style"]["summary"]["filled"],
           "after use_pack: get/questions/start_here agree; pace still asked, filled sections skipped", str(asked3))
        # an untouched template (placeholders only) counts as empty everywhere
        proj4 = tmp / "project4"
        proj4.mkdir()
        from drama_studio.engine import style as _st
        (proj4 / "STYLE.md").write_text(_st.template())
        g4 = data(await c.call_tool("my_style", {"project_dir": str(proj4)}))
        q4 = data(await c.call_tool("my_style", {"action": "questions", "project_dir": str(proj4)}))
        s4 = data(await c.call_tool("start_here", {"project_dir": str(proj4)}))
        ok(not g4["summary"]["filled"] and "angles" not in g4["summary"] and len(g4["still_to_ask"]) == len(_st.QUESTIONS)
           and len(q4["questions"]) == len(_st.QUESTIONS) and not s4["style"]["summary"]["filled"]
           and "angles" in s4["style"]["summary"]["empty"],
           "untouched STYLE template = empty in my_style get/questions and start_here", str(g4["summary"]))
        await c.call_tool("my_style", {"project_dir": str(proj3)})   # back to project3 for the rest
        up2 = data(await c.call_tool("use_pack", {"pack": "tulas", "project_dir": str(proj3)}))
        ok(not up2["facts"]["written"] and not (proj3 / "FACTS.pack-2.md").exists()
           and all(p["status"] != "copied" for p in up2["photos"]) and (proj3 / "STYLE.md").read_text() == st3,
           "use_pack twice: nothing duplicated or overwritten")
        bad = script.replace("BEAT 2:", "MAYA: It was $36, and the gift box included.\n\nBEAT 2:", 1)
        sc = data(await c.call_tool("script_check", {"script_text": bad, "facts_text": facts, "project_dir": str(proj3)}))
        pw = [w for w in sc["warns"] if w.startswith("PACK tulas")]
        ok(sc.get("pack_checked") == "tulas" and any("$36" in w for w in pw) and any("gift box included" in w for w in pw),
           "script_check with the tulas pack active warns on '$36' and 'gift box included'", str(pw)[:200])
        sc = data(await c.call_tool("script_check", {"script_text": script, "facts_text": facts, "project_dir": str(proj3)}))
        ok(not any(w.startswith("PACK") for w in sc["warns"]), "...and not on the clean example")
        vp = data(await c.call_tool("build_video_prompt", {"beat_text": b1, "characters": cast[:2],
                                                           "project_dir": str(proj3)}))
        ok("'Tulas' as 'TOO-lus'" in vp["prompt"] and vp.get("pronunciation_source") == "STYLE.md",
           "build_video_prompt uses the pack's pronunciation from STYLE.md")
        d = data(await c.call_tool("use_pack", {"pack": "nope", "project_dir": str(proj3)}))
        ok("unknown pack" in d.get("error", ""), "use_pack unknown pack -> clear error")
        d = data(await c.call_tool("use_pack", {"pack": "tulas"}))
        ok("project_dir" in d.get("error", ""), "use_pack local needs project_dir")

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
