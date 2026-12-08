# Local kit: install + exact ffmpeg recipes

Everything here runs on YOUR machine with YOUR files. Running drama-studio locally (the default install), the MCP
tools `words`, `frames`, `cut`, `sync_check`, `captions`, `review_pack`, `phone_insert`, `deflash`, `voice_clip`,
`roomtone`, `final_check` and `download` run this same code for you; the
kit below is for a hosted server or for the shell. Your AI edits the video (`drama://guide/editing`); when the tools
don't cover an effect it writes its own ffmpeg from these recipes.

## Install the kit (once)
1. Install ffmpeg (macOS: `brew install ffmpeg`; Windows: `winget install ffmpeg`; Linux: your package manager).
2. Call the `local_kit` tool (or read `drama://kit/files`) and write every file it returns under
   `<project>/drama_kit/` exactly as named. Your agent can do this for you.
3. Optional: `pip install pillow` (nicer captions), `pip install faster-whisper` (word times).
4. Check: `python -m drama_kit --help` from the project folder.

## Kit commands
```
python -m drama_kit upload refs/maya-sheet.png          # -> temporary public URL (needs KIE_API_KEY in your shell)
python -m drama_kit download <video URL> ads/<slug>/clips/T6.mp4
python -m drama_kit cut ads/<slug>/edit/edl.json        # -> edit/clean.mp4 + clean.mp4.log.json
python -m drama_kit sync ads/<slug>/edit/clean.mp4      # every clip must read 0.00
python -m drama_kit words ads/<slug>/edit/clean.mp4     # -> clean.words.json (faster-whisper)
python -m drama_kit speech ads/<slug>/clips/T1.mp4      # -> T1.speech.json (speech spans, ffmpeg only)
python -m drama_kit frames ads/<slug>/edit/clean.mp4 --cuts          # PNGs at every cut + a strip around it
python -m drama_kit frames --edl ads/<slug>/edit/edl.json            # in/out frame of every clip, before cutting
python -m drama_kit frames ads/<slug>/clips/T2.mp4 --at 7.9 8.0 8.1  # stills at given times
python -m drama_kit cues ads/<slug>/edit/clean.words.json --script ads/<slug>/SCRIPT.md
python -m drama_kit burn ads/<slug>/edit/clean.mp4 ads/<slug>/edit/cues.json ads/<slug>/out/final.mp4
python -m drama_kit pack ads/<slug>/out/final.mp4 --script ads/<slug>/SCRIPT.md --facts FACTS.md
python -m drama_kit voice ads/<slug>/clips/T6.mp4 voices/MAYA.wav --words ads/<slug>/clips/T6.words.json --text "her line"
python -m drama_kit phone ads/<slug>/inserts/phone.mp4 --brand Acme --product "Name Bracelet" --text Margaret \
    --option "Color: Gold" --qty 2 --photo refs/product/bracelet.jpg --edl ads/<slug>/edit/edl.json [--plate refs/hand-green.png]
    # whole order as a screen recording; --mode in_hand --take hold.mp4 keys it onto a green-screen hold take
python -m drama_kit deflash ads/<slug>/edit/clean.mp4 --report        # stray 1-3 frame flashes at cuts (cut runs it)
python -m drama_kit roomtone ads/<slug>/edit/clean.mp4                # fill dead-silence gaps (cut runs it)
python -m drama_kit check ads/<slug>/out/final.mp4 --cues ads/<slug>/edit/cues.json --caption-y 0.72 --edit ads/<slug>/edit/clean.mp4
```
`[phone in-hand]` on Wan (her hand + phone + the real page rendered together):
```bash
python -m drama_kit phone-wan ads/<slug>/phone_wan --brand Acme --product "Name Bracelet" --text Margaret \
    --option "Color: Gold" --name June --hand "her hands, oatmeal cardigan cuff, short nails, thin gold band" \
    --room "dark guest bedroom, lamp glow" [--cart] [--secs 5] [--mode r2v|i2v]
    # 1st run: screen-product.png + still_prompt.txt -> make the green still, save it as hand-green.png
    # 2nd run: in-hand-product.png + prompt.txt + request.json -> render_clip model=wan-3.0 resolution=720p
    #          duration=5 extra_input={"audio": false} with the refs in request.json (dry run first)
```
The phone insert needs Chrome/Chromium/Edge to render the pages (or `--mode page --screen your.png`) and Pillow.

## Recipes (copy exactly; every command has -nostdin so it can't stall in the background)

Voice reference by hand (one speaker, a calm line, 6-9 s; `python -m drama_kit voice` picks it for you):
```
ffmpeg -nostdin -y -ss 3.2 -t 8 -i clips/T6.mp4 -vn -ac 1 -ar 48000 voices/MAYA.wav
```

Inspect a clip (fps, size, duration):
```
ffprobe -v error -show_entries stream=codec_type,width,height,r_frame_rate:format=duration -of json clips/T1.mp4
```

Step through a cut point frame by frame (stray frames from another shot hide at take boundaries):
```
ffmpeg -nostdin -y -ss 9.4 -t 0.5 -i edit/clean.mp4 -vf "fps=24,scale=240:-2,tile=12x1" -frames:v 1 qc/cut-9.4.jpg
```

Grab a still (e.g. a hand frame for a screen insert):
```
ffmpeg -nostdin -y -ss 4.0 -i clips/T3.mp4 -frames:v 1 refs/hand-still.png
```

Music bed under the voices, ducked by the dialogue (mix on clean.mp4 BEFORE captions). Easiest: pick a preset or
bring your own track with the kit: `python -m drama_kit music --list`, then
`python -m drama_kit music edit/clean.mp4 edit/clean-music.mp4 --preset storytelling [--payoff-at 24]` (presets come
with an installed drama-studio, or set DRAMA_MUSIC_DIR), or `python -m drama_kit music edit/clean.mp4 song.mp3
edit/clean-music.mp4`. By hand:
```
ffmpeg -nostdin -y -i edit/clean.mp4 -i music.mp3 -filter_complex \
 "[1:a]volume=0.25,aresample=48000[m];[m][0:a]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[d];\
  [0:a][d]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.0:LRA=11[a]" \
 -map 0:v -map "[a]" -c:v copy -c:a aac -b:a 192k edit/clean-music.mp4
```

Loudness only (-14 LUFS; the kit's cut already does this):
```
ffmpeg -nostdin -y -i in.mp4 -af loudnorm=I=-14:TP=-1.0:LRA=11 -c:v copy -c:a aac -b:a 192k out.mp4
```

Size, fps, duration and loudness of a cut (for the review, drama://guide/review):
```
ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate -show_entries format=duration -of json out/final.mp4
ffmpeg -nostdin -hide_banner -i out/final.mp4 -af ebur128=peak=true -f null - 2>&1 | tail -12
```

Plain 1080 by 1920 resize without captions (lanczos, never an AI upscale by default):
```
ffmpeg -nostdin -y -i edit/clean.mp4 -vf scale=1080:1920:flags=lanczos -c:v libx264 -crf 18 -c:a copy out/final-nocap.mp4
```

Cut a product close-up insert at ~3 s (details clump after that):
```
ffmpeg -nostdin -y -i clips/T3.mp4 -t 3 -c:v libx264 -crf 18 -c:a aac clips/T3-3s.mp4
```

## Editor's recipes (write your own when the tools don't cover it)
Encoder: replace `-c:v libx264 -crf 18` with the hardware encoder when ffmpeg has one
(`ffmpeg -hide_banner -encoders | grep h264_`): `-c:v h264_videotoolbox -b:v 14M` on macOS, `-c:v h264_nvenc -cq 19`
on NVIDIA. Work on `clean.mp4` or one clip; keep picture and sound in the same graph; look at the result with `frames`.

Punch-in on part of a clip (1.2x toward a point, rest untouched) is best done in the EDL (`zoom`, `focus`). Animated
push-in (1.0x -> 1.2x over the first 2 s at 24 fps, centered) on one clip:
```
ffmpeg -nostdin -y -i clips/T4.mp4 -vf "scale=960:-2,zoompan=z='min(1+0.2*in/48\,1.2)':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=480x854:fps=24,setsar=1" \
 -c:v libx264 -crf 18 -c:a copy clips/T4-push.mp4
```

Speed ramp on a silent insert (2x, no dialogue in it):
```
ffmpeg -nostdin -y -i clips/T3.mp4 -vf "setpts=0.5*PTS" -an -c:v libx264 -crf 18 clips/T3-fast.mp4
```
Slow-mo with sound (0.8x, pitch kept): `-filter_complex "[0:v]setpts=1.25*PTS[v];[0:a]atempo=0.8[a]" -map "[v]" -map "[a]"`.

Insert over dialogue (cutaway at 6.0-8.0 s of clean.mp4, the voices keep running):
```
ffmpeg -nostdin -y -i edit/clean.mp4 -i clips/T3-3s.mp4 -filter_complex \
 "[1:v]scale=480:854,setsar=1,setpts=PTS-STARTPTS+6.0/TB[ins];[0:v][ins]overlay=enable='between(t,6.0,8.0)':eof_action=pass[v]" \
 -map "[v]" -map 0:a -c:v libx264 -crf 18 -c:a copy edit/clean-ins.mp4
```

Overlay (a real phone screen or logo, PNG with alpha, 2.0-5.0 s):
```
ffmpeg -nostdin -y -i edit/clean.mp4 -i refs/screen.png -filter_complex \
 "[1:v]scale=300:-2[o];[0:v][o]overlay=(W-w)/2:H*0.25:enable='between(t,2.0,5.0)'[v]" -map "[v]" -map 0:a -c:v libx264 -crf 18 -c:a copy edit/clean-ovl.mp4
```

Crossfade between two scene clips (0.3 s, only between scenes, never inside dialogue):
```
ffmpeg -nostdin -y -i a.mp4 -i b.mp4 -filter_complex \
 "[0:v][1:v]xfade=transition=fade:duration=0.3:offset=<len(a)-0.3>[v];[0:a][1:a]acrossfade=d=0.3[a]" -map "[v]" -map "[a]" \
 -c:v libx264 -crf 18 -c:a aac -b:a 192k ab.mp4
```

Freeze frame (hold the last frame of a clip 0.6 s):
```
ffmpeg -nostdin -y -i clips/T6.mp4 -vf "tpad=stop_mode=clone:stop_duration=0.6" -af "apad=pad_dur=0.6" -c:v libx264 -crf 18 -c:a aac clips/T6-hold.mp4
```

Check loudness and size of a final:
```
ffmpeg -nostdin -i out/final.mp4 -af loudnorm=print_format=summary -f null - 2>&1 | grep "Input Integrated"
ffprobe -v error -show_entries stream=width,height -of csv=p=0 out/final.mp4
```

## Rules that matter
- Never cut by rendering segments separately and joining them: picture drifts 0.1-0.25 s off the voices after ~20 s.
  The kit cuts every clip's video+audio in one ffmpeg graph and snaps trims to the source frame grid.
- Never splice processed audio over part of a line (filters clip words).
- Captions: drawn at 1080 wide, white with a thin dark outline, one bottom lane, 2-4 words per cue, on while spoken, off in
  pauses, no minimum length.
