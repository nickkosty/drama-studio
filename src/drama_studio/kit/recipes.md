# Local kit: install + exact ffmpeg recipes

Everything here runs on YOUR machine with YOUR files. Running drama-studio locally (the default install), the MCP
tools `cut`, `sync_check`, `captions`, `review_pack` and `download` run this same code for you; the kit below is for
a hosted server or for the shell.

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
python -m drama_kit cues ads/<slug>/edit/clean.words.json --script ads/<slug>/SCRIPT.md
python -m drama_kit burn ads/<slug>/edit/clean.mp4 ads/<slug>/edit/cues.json ads/<slug>/out/final.mp4
python -m drama_kit pack ads/<slug>/out/final.mp4 --script ads/<slug>/SCRIPT.md --facts FACTS.md
```

## Recipes (copy exactly; every command has -nostdin so it can't stall in the background)

Voice reference from the pilot (one speaker, a calm line, 5-15 s):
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

Music bed under the voices, ducked by the dialogue (mix on clean.mp4 BEFORE captions):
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

Small proxy to upload for gemini_review (640 tall, mono audio):
```
ffmpeg -nostdin -y -i edit/clean.mp4 -vf scale=-2:640 -r 24 -c:v libx264 -crf 28 -c:a aac -b:a 96k -ac 1 qc/review-proxy.mp4
```

Plain 1080 by 1920 resize without captions (lanczos, never an AI upscale by default):
```
ffmpeg -nostdin -y -i edit/clean.mp4 -vf scale=1080:1920:flags=lanczos -c:v libx264 -crf 18 -c:a copy out/final-nocap.mp4
```

Cut a product close-up insert at ~3 s (details clump after that):
```
ffmpeg -nostdin -y -i clips/T3.mp4 -t 3 -c:v libx264 -crf 18 -c:a aac clips/T3-3s.mp4
```

## Rules that matter
- Never cut by rendering segments separately and joining them: picture drifts 0.1-0.25 s off the voices after ~20 s.
  The kit cuts every clip's video+audio in one ffmpeg graph and snaps trims to the source frame grid.
- Never splice processed audio over part of a line (filters clip words).
- Captions: drawn at 1080 wide, white with a thin dark outline, one bottom lane, 2-4 words per cue, none under 0.7 s.
