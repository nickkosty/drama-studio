"""python -m drama_kit <command> ...   (run from your project folder)

  cut    <edl.json> [out.mp4] [--no-deflash] [--no-roomtone]   sync-safe cut (default out: <edl dir>/clean.mp4) + timeline
         log; then removes stray flash frames at cuts and fills dead-silence gaps with room tone
  sync   <clean.mp4>                           lip-sync check of a cut: every clip must read 0.00
  words  <video> [out.words.json]              word times via faster-whisper (pip install faster-whisper)
  speech <video> [out.speech.json]             speech spans + silences via ffmpeg silencedetect (no transcriber needed)
  frames <video> [--at 1.2 3.4 ...] [--cuts] [--edl edl.json] [--outdir DIR]   PNG stills to look at
  cues   <words.json> [--script SCRIPT.md] [out.json] [--video clean.mp4] [--report]
                                               caption cues (2-4 words, on while spoken, off in pauses); with --video each cue is
                                               forced-aligned to that audio + snapped to its frame grid
  align  <video|audio> <cues.json> [out.json] [--fps 24] [--lead 0] [--report]
                                               frame-accurate cue times: forced alignment of the cue text to the audio
                                               (needs pip install 'drama-studio[align]'; else keeps times + says so)
  music  <clean.mp4> <song> <out.mp4> [--level -18 (default: measured to ~18 dB under the voices)] [--no-duck] [--fade-in 1.5] [--fade-out 1.5] [--start-at 0]
         [--section 2 9 --section 20 26] [--payoff-at 24]   music bed under the dialogue (before captions)
  music  <clean.mp4> <out.mp4> --preset story-ill-tell [--payoff-at 24]   a bundled track instead of your own
  music  --list                                the bundled tracks (id, mood, best for, length)
  music  <clean.mp4> <song> <out.mp4> --sfx slam.mp3 12.4 [--sfx door.mp3 3.0]   sound effects in the same mix
  takes  <take1.mp3> <take2.mp3> [--payoff-at 24 --video-s 40]   measure custom-bed takes, pick the best swell
  sfx    <clean.mp4> <out.mp4> --sfx slam.mp3 12.4 [--sfx glass.mp3 20.1] [--level -3] [--no-duck]
                                               sound effects at timestamps, under the dialogue
  burn   <video> <cues.json> <out.mp4> [--y 0.72] [--font path.ttf] [--align-audio clean.mp4] [--no-align] [--report]
                                               burn captions at 1080 wide; cue times forced-aligned first when the
                                               aligner is installed (use the pre-music cut as --align-audio)
  hook   <a.mp4> <b.mp4> [c.mp4 ...] [--secs 0.3 1.0 2.0] [--max 40]
                                               near-duplicate check of hook variations: flags pairs that open on
                                               near-identical frames (exit 1 when any pair is too similar)
  pack   <video> [outdir] [--script SCRIPT.md] [--facts FACTS.md] [--words words.json]   frame-by-frame review pack
  phone  <out.mp4> --text Margaret [--brand B --product P --field-label L --option "Color: Gold" --photo img
         --price "$X" (only if real) --badge --note --sub] [--pack <id> | --template page.html] [--plate hand.png
         [--corners x,y x,y x,y x,y]] [--edl edl.json | --w 1080 --h 1920 --fps 30] [--qty 3] [--secs 7]
         [--mode flow|page|in_hand --take hold.mp4 --at 0.5] [--full-screen] [--screen shot.png ...]
                                               phone order: the whole order as a screen recording (flow), typing
                                               only (page), or keyed onto a green-screen hold take (in_hand)
  phone-wan <dir> --text Margaret [--pack <id> | --brand B --product P --option "Color: Gold" ...] --hand "her
         hands, cardigan cuff, short nails, thin gold band" [--name June] [--room "dark bedroom, lamp"] [--green
         hand-green.png] [--screen shot.png] [--cart] [--secs 5] [--mode r2v|i2v]
                                               [phone in-hand] on Wan 3.0: real page PNG, the green start-frame still
                                               prompt, the composite, prompt.txt + request.json (render: render_clip)
  deflash <video> [out] [--report]             replace 1-3 frame stray flashes at cuts (same length, audio untouched)
  voice  <video> <out.wav> [--words words.json] [--text "her line" ...] [--within 3.2 9.8 ...] [--min 6 --max 9]
                                               raw 6-9 s calm voice reference for one character (--denoise: off)
  roomtone <video> [out] [--tone-only out.wav --secs 10] [--from other.mp4] [--words words.json]
                                               fill digital-silence gaps with the takes' own room tone
  check  <final.mp4> [--cues cues.json] [--caption-y 0.72] [--edit clean.mp4] [--script SCRIPT.md] [--words w.json]
                                               PASS/WARN/FAIL before posting (clipped words, dead air, captions
                                               and heard words vs the script with --edit/--words/--script)
  upload <file>                                temporary public URL on Kie's file host (needs KIE_API_KEY env)
  download <url> <out>                         save a rendered clip
"""
import argparse, json, pathlib, sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m drama_kit", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("cut"); s.add_argument("edl"); s.add_argument("out", nargs="?")
    s.add_argument("--no-deflash", action="store_true"); s.add_argument("--no-roomtone", action="store_true")
    s = sub.add_parser("phone"); s.add_argument("out"); s.add_argument("--text", default="")
    for k in ("brand", "product", "field-label", "photo", "price", "badge", "note", "sub", "button", "pack",
              "template", "plate", "edl", "html"):
        s.add_argument("--" + k)
    s.add_argument("--option", action="append"); s.add_argument("--corners", nargs=4)
    s.add_argument("--screen", action="append"); s.add_argument("--w", type=int); s.add_argument("--h", type=int)
    s.add_argument("--fps", type=float); s.add_argument("--secs", type=float)
    s.add_argument("--no-typing", action="store_true"); s.add_argument("--push", type=float, default=0.05)
    s.add_argument("--mode", choices=("flow", "page", "in_hand"), default="flow"); s.add_argument("--qty", type=int, default=1)
    s.add_argument("--take"); s.add_argument("--at", type=float, default=0.0); s.add_argument("--full-screen", action="store_true")
    s = sub.add_parser("phone-wan"); s.add_argument("dir"); s.add_argument("--text", default="")
    for k in ("brand", "product", "field-label", "photo", "price", "badge", "note", "sub", "button", "pack",
              "template", "name", "hand", "wardrobe", "room", "room-ref", "face-ref", "green", "screen", "action"):
        s.add_argument("--" + k, default="")
    s.add_argument("--option", action="append"); s.add_argument("--corners", nargs=4); s.add_argument("--qty", type=int)
    s.add_argument("--cart", action="store_true"); s.add_argument("--secs", type=int, default=5)
    s.add_argument("--mode", choices=("r2v", "i2v"), default="r2v")
    s = sub.add_parser("deflash"); s.add_argument("video"); s.add_argument("out", nargs="?")
    s.add_argument("--report", action="store_true")
    s = sub.add_parser("voice"); s.add_argument("video"); s.add_argument("out"); s.add_argument("--words")
    s.add_argument("--text", action="append"); s.add_argument("--within", nargs=2, type=float, action="append")
    s.add_argument("--min", type=float, default=6.0); s.add_argument("--max", type=float, default=9.0)
    s.add_argument("--denoise", action="store_true", help="off by default: raw audio clones better")
    s.add_argument("--no-denoise", action="store_true", help=argparse.SUPPRESS)   # old flag: raw is the default now
    s = sub.add_parser("roomtone"); s.add_argument("video"); s.add_argument("out", nargs="?")
    s.add_argument("--tone-only"); s.add_argument("--secs", type=float, default=10.0); s.add_argument("--from", dest="tone_from")
    s.add_argument("--words")
    s = sub.add_parser("check"); s.add_argument("video"); s.add_argument("--cues"); s.add_argument("--caption-y", type=float)
    s.add_argument("--edit"); s.add_argument("--script"); s.add_argument("--words"); s.add_argument("--brand")
    s = sub.add_parser("sync"); s.add_argument("video")
    s = sub.add_parser("words"); s.add_argument("video"); s.add_argument("out", nargs="?"); s.add_argument("--model", default="small.en")
    s = sub.add_parser("speech"); s.add_argument("video"); s.add_argument("out", nargs="?")
    s = sub.add_parser("frames"); s.add_argument("video", nargs="?"); s.add_argument("--at", nargs="*", type=float)
    s.add_argument("--cuts", action="store_true"); s.add_argument("--edl"); s.add_argument("--outdir")
    s = sub.add_parser("cues"); s.add_argument("words"); s.add_argument("out", nargs="?"); s.add_argument("--script")
    s.add_argument("--video"); s.add_argument("--report", action="store_true")
    s = sub.add_parser("align"); s.add_argument("video"); s.add_argument("cues"); s.add_argument("out", nargs="?")
    s.add_argument("--fps", type=float); s.add_argument("--lead", type=float, default=0.0)
    s.add_argument("--report", action="store_true")
    s = sub.add_parser("hook"); s.add_argument("videos", nargs="+"); s.add_argument("--secs", nargs="+", type=float)
    s.add_argument("--max", type=float, default=40.0)
    s = sub.add_parser("music"); s.add_argument("files", nargs="*", help="<video> <song> <out>, or <video> <out> with --preset")
    s.add_argument("--preset"); s.add_argument("--list", action="store_true"); s.add_argument("--payoff-at", type=float)
    s.add_argument("--level", type=float); s.add_argument("--no-duck", action="store_true")
    s.add_argument("--fade-in", type=float); s.add_argument("--fade-out", type=float)
    s.add_argument("--start-at", type=float); s.add_argument("--section", nargs=2, type=float, action="append")
    s.add_argument("--sfx", nargs=2, action="append", metavar=("FILE", "AT"))
    s = sub.add_parser("takes"); s.add_argument("files", nargs="+"); s.add_argument("--payoff-at", type=float)
    s.add_argument("--video-s", type=float)
    s = sub.add_parser("sfx"); s.add_argument("video"); s.add_argument("out")
    s.add_argument("--sfx", nargs=2, action="append", metavar=("FILE", "AT"), required=True)
    s.add_argument("--level", type=float, default=-3.0); s.add_argument("--no-duck", action="store_true")
    s = sub.add_parser("burn"); s.add_argument("video"); s.add_argument("cues"); s.add_argument("out")
    s.add_argument("--y", type=float, default=0.72); s.add_argument("--font"); s.add_argument("--font-name", default="TikTok Sans")
    s.add_argument("--align-audio"); s.add_argument("--no-align", action="store_true"); s.add_argument("--report", action="store_true")
    s = sub.add_parser("pack"); s.add_argument("video"); s.add_argument("outdir", nargs="?"); s.add_argument("--script")
    s.add_argument("--facts"); s.add_argument("--words"); s.add_argument("--fps", type=float, default=4.0); s.add_argument("--window", type=float, default=5.0)
    s = sub.add_parser("upload"); s.add_argument("file")
    s = sub.add_parser("download"); s.add_argument("url"); s.add_argument("out")
    a = ap.parse_args(argv)
    rd = lambda p: pathlib.Path(p).read_text(encoding="utf-8") if p else None
    if a.cmd == "cut":
        from . import cut
        edl = pathlib.Path(a.edl)
        r = cut.cut(edl, pathlib.Path(a.out) if a.out else edl.parent / "clean.mp4", not a.no_deflash, not a.no_roomtone)
    elif a.cmd == "phone":
        from . import phone_insert as pi
        r = phone(pi, a)
    elif a.cmd == "phone-wan":
        r = phone_wan(a)
    elif a.cmd == "deflash":
        from . import deflash
        v = pathlib.Path(a.video)
        r = deflash.fix(v, pathlib.Path(a.out) if a.out else v.with_name(v.stem + "-deflash" + v.suffix), a.report)
    elif a.cmd == "voice":
        from . import voice_clip
        r = voice_clip.extract(a.video, a.out, words_path=a.words, text=a.text, within=a.within, min_s=a.min,
                               max_s=a.max, denoise=a.denoise and not a.no_denoise)
    elif a.cmd == "roomtone":
        from . import roomtone
        if a.tone_only:
            r = roomtone.make(a.tone_from or a.video, a.tone_only, a.secs, a.words)
        else:
            v = pathlib.Path(a.video)
            r = roomtone.fill(v, pathlib.Path(a.out) if a.out else v.with_name(v.stem + "-tone" + v.suffix),
                              a.words, a.tone_from)
    elif a.cmd == "check":
        from . import final_check
        r = final_check.check(a.video, a.cues, a.caption_y, a.edit, script=a.script, words=a.words, brand=a.brand)
        print("\n".join(r["lines"]) + f"\nVERDICT: {r['verdict']}", file=sys.stderr)
    elif a.cmd == "sync":
        from . import sync_check
        r = sync_check.check(a.video)
    elif a.cmd == "words":
        from . import captions
        r = captions.words(a.video, a.out or str(pathlib.Path(a.video).with_suffix(".words.json")), a.model)
    elif a.cmd == "speech":
        from . import captions
        r = captions.speech(a.video, a.out or str(pathlib.Path(a.video).with_suffix(".speech.json")))
    elif a.cmd == "frames":
        from . import frames
        base = pathlib.Path(a.edl or a.video)
        od = a.outdir or str(base.parent / f"frames-{base.stem}")
        if a.edl:
            r = frames.edl(a.edl, od)
        elif a.cuts:
            r = frames.cuts(a.video, od)
        else:
            r = frames.at(a.video, a.at or [0.0], od)
    elif a.cmd == "cues":
        from . import captions
        ws = json.loads(pathlib.Path(a.words).read_text())["words"]
        c = captions.cues(ws, rd(a.script))
        timing = None
        if a.video:
            from . import align
            t = align.align(c, a.video, report=a.report)
            c, timing = {"cues": t["cues"]}, t["align"]
        out = pathlib.Path(a.out) if a.out else pathlib.Path(a.words).with_name("cues.json")
        out.write_text(json.dumps(c, indent=1))
        r = {"out": str(out), "cues": len(c["cues"]), "preview": c["cues"][:6]}
        if timing:
            r["timing"] = timing
    elif a.cmd == "align":
        from . import align
        out = a.out or str(pathlib.Path(a.cues).with_name(pathlib.Path(a.cues).stem + ".aligned.json"))
        r = align.align_file(a.video, a.cues, out, fps=a.fps, lead=a.lead, report=a.report)
        print(r.get("note", ""), file=sys.stderr)
    elif a.cmd == "hook":
        from . import hook_check
        r = hook_check.check(a.videos, a.secs or hook_check.SECS, a.max)
        for p in r["pairs"]:
            print(f"{p['verdict']:11s} {p.get('mean_bits', '-')!s:>5} bits  {pathlib.Path(p['a']).name}  vs  "
                  f"{pathlib.Path(p['b']).name}", file=sys.stderr)
        print(json.dumps(r, indent=1, default=str))
        return 1 if r["too_similar"] else 0
    elif a.cmd == "music":
        from . import music
        if a.list:
            r = {"presets": music.list_presets()}
        else:
            want = 2 if a.preset else 3
            if len(a.files) != want:
                ap.error("music: <video> <song> <out>, or <video> <out> --preset <id>, or --list")
            video, out = a.files[0], a.files[-1]
            sfx = [{"path": f, "at": float(t)} for f, t in (a.sfx or [])] or None
            r = music.mix_preset(video, out, None if a.preset else a.files[1], a.preset, a.payoff_at, a.level,
                                 not a.no_duck, a.fade_in, a.fade_out, a.start_at, a.section, sfx)
    elif a.cmd == "takes":
        from . import music
        r = music.pick_take([music.analyze_track(f) for f in a.files], a.payoff_at, a.video_s)
    elif a.cmd == "sfx":
        from . import music
        r = music.place_sfx(a.video, a.out, [{"path": f, "at": float(t)} for f, t in a.sfx], a.level, not a.no_duck)
    elif a.cmd == "burn":
        from . import captions
        r = captions.burn(a.video, a.cues, a.out, a.y, a.font, a.font_name, not a.no_align, a.align_audio, a.report)
        print(r["timing"].get("note", ""), file=sys.stderr)
    elif a.cmd == "pack":
        from . import review_pack
        outdir = a.outdir or str(pathlib.Path(a.video).parent / f"pack-{pathlib.Path(a.video).stem}")
        r = review_pack.build(a.video, outdir, a.fps, a.window, rd(a.script), a.words, rd(a.facts))
    elif a.cmd == "upload":
        from . import upload
        try:
            r = {"url": upload.upload(a.file)}
        except upload.UploadError as e:
            raise SystemExit(str(e))
    else:
        from . import upload
        r = {"out": str(upload.download(a.url, a.out))}
    print(json.dumps(r, indent=1, default=str))
    return 0


def phone(pi, a):
    w, h, fps = a.w, a.h, a.fps
    if a.edl:
        c = json.loads(pathlib.Path(a.edl).read_text()).get("canvas") or {}
        w, h, fps = w or c.get("w"), h or c.get("h"), fps or c.get("fps")
    w, h, fps = int(w or 1080), int(h or 1920), float(fps or 30)
    corners = [[float(v) for v in p.split(",")] for p in a.corners] if a.corners else None
    common = dict(plate=a.plate, corners=corners, w=w, h=h, fps=fps, secs=a.secs or 3.0, typing=not a.no_typing,
                  push=a.push)
    if a.screen:
        return pi.make(a.out, screens=a.screen, **common)
    if a.html:
        return pi.make(a.out, html_text=pathlib.Path(a.html).read_text(encoding="utf-8"), **common)
    pack_dir = None
    if a.pack:
        pack_dir = pi.find_pack_dir(a.pack)
        if not pack_dir:
            raise SystemExit(f"pack '{a.pack}' not found next to this kit: use the phone_insert MCP tool (pack=...) or "
                             "--template <page.html>")
    page = pi.build_page(pack_dir, a.template, brand=a.brand, product=a.product, text=a.text,
                         field_label=a.field_label, options=a.option, photo=a.photo, price=a.price, badge=a.badge,
                         note=a.note, sub=a.sub, button=a.button)
    if a.mode == "page":
        return pi.make(a.out, page=page, **common)
    from . import phone_flow
    out = pathlib.Path(a.out)
    rec = phone_flow.record(out.with_name(out.stem + "-screen.mp4"), page, qty=a.qty, fps=fps, secs=a.secs)
    if a.mode == "in_hand":
        if not a.take:
            raise SystemExit("--mode in_hand needs --take <green-screen hold take> (screen recording saved: "
                             f"{rec['out']})")
        from . import phone_composite
        return phone_composite.composite(a.take, rec["out"], out, corners=corners, at=a.at)
    return pi.place_video(out, rec["out"], plate=a.plate, corners=corners, w=w, h=h, fps=fps, push=a.push,
                          full_screen=a.full_screen)


def phone_wan(a):
    from . import phone_insert as pi, phone_wan as pw
    pack_dir = None
    if a.pack:
        pack_dir = pi.find_pack_dir(a.pack)
        if not pack_dir:
            raise SystemExit(f"pack '{a.pack}' not found next to this kit: use the build_phone_wan MCP tool (pack=...) "
                             "or --template <page.html>")
    page = pi.build_page(pack_dir, a.template or None, brand=a.brand, product=a.product, text=a.text,
                         field_label=a.field_label, options=a.option, photo=a.photo, price=a.price, badge=a.badge,
                         note=a.note, sub=a.sub, button=a.button, qty=a.qty if (a.qty or 1) > 1 else None)
    corners = [[float(v) for v in p.split(",")] for p in a.corners] if a.corners else None
    r = pw.build(a.dir, page, name=a.name, hand=a.hand, wardrobe=a.wardrobe, room=a.room, room_ref=a.room_ref,
                 face_ref=a.face_ref, green=a.green or None, corners=corners, screen=a.screen or None, cart=a.cart,
                 qty=a.qty, secs=a.secs, mode=a.mode, action=a.action)
    r["next"] = ([f"make the start-frame still from {r['dir']}/still_prompt.txt (your image app; attach the room and "
                  f"face refs), save it as {r['green_still']}, run this again"] if not r["composite"] else
                 [f"render_clip model=wan-3.0 resolution=720p duration={r['secs']} prompt=<prompt.txt> "
                  + ("image_urls=<the refs, in order, uploaded>" if r["mode"] == "r2v" else
                     "first_frame_url=<in-hand-product.png uploaded>")
                  + ' extra_input={"audio": false} (dry_run first; inside the Stop 1 budget)'])
    return r


if __name__ == "__main__":
    sys.exit(main())
