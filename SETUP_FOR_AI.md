# Setup instructions for the AI

You are helping a member set up drama-studio. They may not be technical. Go one step at a time and keep messages short.
Check what is already installed before installing anything, and skip steps that are done. If you can run terminal
commands, run them yourself. If you can't, give the member one command at a time to paste into Terminal (Mac: Cmd+Space,
type Terminal) and wait for them to say it worked.

**Never ask for an API key, password or login code in the chat.** Logins happen in the browser, and the Kie key is typed
by the member into a hidden prompt (step 6).

## The setup we're aiming for
- **Hermes** is the AI app everything runs in.
- **Claude** (Pro or Max) is the brain, through the Claude plugin. If they have no Claude plan, ChatGPT works instead.
- **ChatGPT** (any paid plan) makes the images on their plan, so there's no cost per image. Optional.
- **Kie.ai** makes the videos, paid per render from their own Kie credits.
- **drama-studio** is the toolset, added to Hermes.
- **ScrapeCreators** (optional, cheap) pulls competitor ads from the Meta Ad Library for the research. Skip it if the
  member wants: the free path is your browser + pasting Ad Library links.

Ask once at the start: "Do you have Claude Pro/Max, ChatGPT, or both? Mac or Windows?"

## If they already have the old ad kit
Some members set up an earlier kit: an unzipped folder with `SETUP.md`, `skill/ai-video-production/`, `tools/`,
`scripts/` and a `.env` holding `KIE_API_KEY`. To check, search their Desktop, Downloads and Documents for a folder
containing `skill/ai-video-production`. If you find it:
- **Keep the folder.** Their scripts, research and product photos are still useful. Don't delete anything.
- ffmpeg, and often Hermes and Claude, are already installed, so those steps get skipped.
- **Kie key:** use the same key. Have the member open `.env` themselves and copy it, then do step 6. Never print the
  `.env` or read the key out.
- **Old skill:** if `ai-video-production` is installed as a skill in Hermes (`~/.hermes/skills/`) or Claude
  (`~/.claude/skills/`), ask the member whether to switch it off so the AI doesn't mix two workflows. Recommend
  switching it off by renaming the folder to `ai-video-production.off`, not deleting it. drama-studio covers the same steps.
- Once it's set up, tell them their old scripts can go straight into the new flow: "paste a script and say run
  script_check".

## Steps

1. **Hermes.** Check with `hermes --version`. If it's missing, have them download the app from
   https://hermes-agent.nousresearch.com (Windows: Microsoft Store), open it, click through, then reopen Terminal.

2. **Brain.**
   - Claude: check `claude --version` or `~/.local/bin/claude --version`. If missing, install with
     `curl -fsSL https://claude.ai/install.sh | bash` (Windows PowerShell: `irm https://claude.ai/install.ps1 | iex`).
     The member runs `~/.local/bin/claude auth login` and clicks Authorize in the browser. Then run
     `hermes plugins install claude-subscription-directsdk`, then the member runs `hermes model` and picks
     **Claude Subscription DirectSDK (Experimental)** → **opus**.
   - ChatGPT only: the member runs `hermes model` → **ChatGPT or Codex Subscription** and signs in with the code it shows.
   - If Claude says "does not support this model", run `~/.local/bin/claude update`.

3. **Images on ChatGPT (if they have ChatGPT).** The member runs `hermes auth add openai-codex` and signs in with the
   code. Skip this if they already signed in with ChatGPT in step 2. Then run
   `hermes config set image_gen.provider openai-codex`.

4. **ffmpeg.** Check with `ffmpeg -version`. Mac: `brew install ffmpeg` (if there's no brew, install it from https://brew.sh
   first). Windows: `winget install ffmpeg`.

5. **drama-studio.**
   ```
   hermes mcp add drama-studio --command uvx --args --refresh-package drama-studio --from git+https://github.com/nickkosty/drama-studio drama-studio
   ```
   This is interactive: when it lists the tools, the member presses Enter. The first run takes up to a minute.
   If `uvx` isn't found, use `~/.hermes/bin/uvx`.

   **Transcription and caption timing are included** (since 0.9.4): faster-whisper (word-level transcripts for
   `breakdown_ad`, `words` and captions; the first transcription downloads a ~150 MB speech model) and the aligner
   (torch + torchaudio, frame-accurate captions; first use downloads a ~1.2 GB model). The first install takes a few
   minutes longer because of torch. They need Python 3.12 or 3.13; `uvx` picks or downloads one by itself.
   Older setup lines that use the `drama-studio[transcribe]` extra still work, e.g.
   ```
   hermes mcp add drama-studio --command uvx --args --refresh-package drama-studio --with "av<18" --from "drama-studio[transcribe] @ git+https://github.com/nickkosty/drama-studio" drama-studio
   ```
   If transcription ever fails, breakdowns still finish with speech spans and say why. `start_here` says
   whether transcription is installed.

6. **Kie key.** The member signs up at https://kie.ai, adds credits ($10 is plenty to start), copies their key from
   https://kie.ai/api-key, and runs this **themselves**:
   ```
   ~/.hermes/bin/uvx --from git+https://github.com/nickkosty/drama-studio drama-studio setup
   ```
   They paste the key (it stays hidden) and press Enter, then Enter again to skip OpenAI, and Enter again to skip
   ScrapeCreators (or paste that key: see below). To check it worked:
   `~/.hermes/bin/uvx --from git+https://github.com/nickkosty/drama-studio drama-studio keys`

   **Optional: ScrapeCreators key** (competitor ad research). It's optional and cheap: about 1 credit per 30 ads, and
   drama-studio always shows the cost before it spends anything. Without it the research still works for free: your AI
   opens the Meta Ad Library links and pastes what it finds. If the member wants it: they sign up at
   https://scrapecreators.com, copy their API key, run the same `drama-studio setup` command and paste it at the
   ScrapeCreators prompt (Enter skips the others and keeps them). Hosted servers take it as an `X-ScrapeCreators-Key`
   header instead.

7. **Done.** Tell them to quit Hermes, open it again, start a new chat and type:
   `Call drama-studio start_here and walk me through making my first ad.`

8. **Brand pack.** If the member makes Tulas ads, run `use_pack tulas` (with their project folder as `project_dir`) in
   that first chat: it loads the Tulas facts, offer, rules and product photos. Their story stays their own.

## When something fails
Read the error, fix it, and try again. Only ask the member to do something when it needs them: a browser login, the hidden
key prompt, or pressing Enter. Keep it to one action at a time.
