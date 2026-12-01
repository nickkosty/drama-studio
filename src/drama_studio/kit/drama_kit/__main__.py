"""python -m drama_kit <command> ...   (run from your project folder)

  cut    <edl.json> [out.mp4]                  sync-safe cut (default out: <edl dir>/clean.mp4) + timeline log
  sync   <clean.mp4>                           lip-sync check of a cut: every clip must read 0.00
  words  <video> [out.words.json]              word times via faster-whisper (pip install faster-whisper)
  speech <video> [out.speech.json]             speech spans + silences via ffmpeg silencedetect (no transcriber needed)
  frames <video> [--at 1.2 3.4 ...] [--cuts] [--edl edl.json] [--outdir DIR]   PNG stills to look at
  cues   <words.json> [--script SCRIPT.md] [out.json]   caption cues (2-4 words, none under 0.7 s)
  music  <clean.mp4> <song> <out.mp4> [--level -13] [--no-duck] [--fade-in 1.5] [--fade-out 1.5] [--start-at 0]
         [--section 2 9 --section 20 26] [--payoff-at 24]   music bed under the dialogue (before captions)
  music  <clean.mp4> <out.mp4> --preset story-ill-tell [--payoff-at 24]   a bundled track instead of your own
  music  --list                                the bundled tracks (id, mood, best for, length)
  burn   <video> <cues.json> <out.mp4> [--y 0.72] [--font path.ttf]   burn captions at 1080 wide
  pack   <video> [outdir] [--script SCRIPT.md] [--facts FACTS.md] [--words words.json]   frame-by-frame review pack
  upload <file>                                temporary public URL on Kie's file host (needs KIE_API_KEY env)
  download <url> <out>                         save a rendered clip
"""
import argparse, json, pathlib, sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m drama_kit", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("cut"); s.add_argument("edl"); s.add_argument("out", nargs="?")
    s = sub.add_parser("sync"); s.add_argument("video")
    s = sub.add_parser("words"); s.add_argument("video"); s.add_argument("out", nargs="?"); s.add_argument("--model", default="small.en")
    s = sub.add_parser("speech"); s.add_argument("video"); s.add_argument("out", nargs="?")
    s = sub.add_parser("frames"); s.add_argument("video", nargs="?"); s.add_argument("--at", nargs="*", type=float)
    s.add_argument("--cuts", action="store_true"); s.add_argument("--edl"); s.add_argument("--outdir")
    s = sub.add_parser("cues"); s.add_argument("words"); s.add_argument("out", nargs="?"); s.add_argument("--script")
    s = sub.add_parser("music"); s.add_argument("files", nargs="*", help="<video> <song> <out>, or <video> <out> with --preset")
    s.add_argument("--preset"); s.add_argument("--list", action="store_true"); s.add_argument("--payoff-at", type=float)
    s.add_argument("--level", type=float); s.add_argument("--no-duck", action="store_true")
    s.add_argument("--fade-in", type=float); s.add_argument("--fade-out", type=float)
    s.add_argument("--start-at", type=float); s.add_argument("--section", nargs=2, type=float, action="append")
    s = sub.add_parser("burn"); s.add_argument("video"); s.add_argument("cues"); s.add_argument("out")
    s.add_argument("--y", type=float, default=0.72); s.add_argument("--font"); s.add_argument("--font-name", default="TikTok Sans")
    s = sub.add_parser("pack"); s.add_argument("video"); s.add_argument("outdir", nargs="?"); s.add_argument("--script")
    s.add_argument("--facts"); s.add_argument("--words"); s.add_argument("--fps", type=float, default=4.0); s.add_argument("--window", type=float, default=5.0)
    s = sub.add_parser("upload"); s.add_argument("file")
    s = sub.add_parser("download"); s.add_argument("url"); s.add_argument("out")
    a = ap.parse_args(argv)
    rd = lambda p: pathlib.Path(p).read_text(encoding="utf-8") if p else None
    if a.cmd == "cut":
        from . import cut
        edl = pathlib.Path(a.edl)
        r = cut.cut(edl, pathlib.Path(a.out) if a.out else edl.parent / "clean.mp4")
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
        out = pathlib.Path(a.out) if a.out else pathlib.Path(a.words).with_name("cues.json")
        out.write_text(json.dumps(c, indent=1))
        r = {"out": str(out), "cues": len(c["cues"]), "preview": c["cues"][:6]}
    elif a.cmd == "music":
        from . import music
        if a.list:
            r = {"presets": music.list_presets()}
        else:
            want = 2 if a.preset else 3
            if len(a.files) != want:
                ap.error("music: <video> <song> <out>, or <video> <out> --preset <id>, or --list")
            video, out = a.files[0], a.files[-1]
            r = music.mix_preset(video, out, None if a.preset else a.files[1], a.preset, a.payoff_at, a.level,
                                 not a.no_duck, a.fade_in, a.fade_out, a.start_at, a.section)
    elif a.cmd == "burn":
        from . import captions
        r = captions.burn(a.video, a.cues, a.out, a.y, a.font, a.font_name)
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


if __name__ == "__main__":
    sys.exit(main())
