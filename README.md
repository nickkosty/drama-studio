# drama-studio

Make AI drama ads with your AI, step by step: idea, script, budget, characters, video, editing and captions.
You talk to your AI like normal. It uses these tools and walks you through every step.

**You need:** a Mac or Windows PC, a **Claude** (Pro or Max) or **ChatGPT** subscription, and a
[Kie.ai](https://kie.ai) account with credits ($10 is plenty to start). Other AI apps work too (see [Other apps](#other-apps)).

## Easiest setup: let your AI do it

Open **Claude Code** (or ChatGPT/Codex, or any AI that can use your Terminal) and paste this:

```
Set me up with drama-studio: https://github.com/nickkosty/drama-studio
Follow SETUP_FOR_AI.md in that repo and guide me step by step.
```

It checks what you already have, installs the rest, and tells you when you need to click or log in. Never paste your
keys into the chat; it will have you type the Kie key into a hidden prompt.

**Already have my old ad kit?** Paste the same thing. It finds your kit, keeps your scripts and research, reuses
your Kie key and only adds what's new.

Prefer doing it yourself? Follow the steps below.

## Setup by hand (about 10 minutes)

Do these in order. Every command goes in **Terminal** (Mac: press Cmd+Space, type Terminal). Paste one at a time
and press Enter. Copy commands from this page, not from Discord (Discord breaks the links).

### Step 1. Install Hermes
Download the Hermes app from [hermes-agent.nousresearch.com](https://hermes-agent.nousresearch.com) (Windows: Microsoft
Store), open it and click through the welcome screens. Then **close and reopen Terminal** so the `hermes` command works.

### Step 2. Connect your AI (pick one)

**A. Claude (what I use)**
1. Install Claude Code:
   ```bash
   curl -fsSL https://claude.ai/install.sh | bash
   ```
   Windows (PowerShell): `irm https://claude.ai/install.ps1 | iex`
2. Log in with your Claude account (a browser opens, click Authorize):
   ```bash
   ~/.local/bin/claude auth login
   ```
3. Add the Claude plugin to Hermes:
   ```bash
   hermes plugins install claude-subscription-directsdk
   ```
4. Pick Claude as your model:
   ```bash
   hermes model
   ```
   Choose **Claude Subscription DirectSDK (Experimental)**, then **opus** (best) or **sonnet** (faster).

**B. ChatGPT (simplest)**
```bash
hermes model
```
Choose **ChatGPT or Codex Subscription**, open the link it shows and enter the code to sign in with your ChatGPT account.

### Step 3. Images on your ChatGPT subscription (recommended)
Your AI (Claude) runs the show, and ChatGPT makes the character and room images on your ChatGPT plan, so you
don't pay per image. Skip this if you picked ChatGPT in step 2B and already signed in, just run the second line.
```bash
hermes auth add openai-codex
```
Open the link it shows and enter the code to sign in with your ChatGPT account. Then:
```bash
hermes config set image_gen.provider openai-codex
```
No ChatGPT? Images can also run on Kie (paid per image) or any image app you like. Your AI will ask.

### Step 4. Install ffmpeg (does the editing)
```bash
brew install ffmpeg
```
No `brew`? Install it first from [brew.sh](https://brew.sh). Windows: `winget install ffmpeg`.

### Step 5. Add drama-studio
```bash
hermes mcp add drama-studio --command uvx --args --refresh-package drama-studio --from git+https://github.com/nickkosty/drama-studio drama-studio
```
The first time takes up to a minute. When it lists the tools and asks to enable them, press **Enter**.
It updates itself every time Hermes starts.

### Step 6. Save your Kie key
Get your key at [kie.ai/api-key](https://kie.ai/api-key), then run:
```bash
~/.hermes/bin/uvx --from git+https://github.com/nickkosty/drama-studio drama-studio setup
```
Paste your key and press Enter. **The typing is hidden, so you won't see it.** Press Enter again to skip OpenAI
(optional), ScrapeCreators (optional), ElevenLabs (optional) and Higgsfield (optional). Your key stays on your computer. Never paste it in a
chat. `drama-studio keys` shows which keys are set.

ElevenLabs is only for members who want it: voiceover takes work without it (Wan speaks the narration in the
character's own voice from their voice clip). With your own ElevenLabs account you can also clone a character's voice
for cleaner narration over any footage, or fix a to-camera close that came out in a different voice. Voice cloning
needs a paid ElevenLabs plan (Starter or higher), and the API key needs Voices read+write, Text to Speech and Speech
to Speech permissions. It bills characters on your ElevenLabs plan, never Kie credits.

Higgsfield is optional too. Its Soul model makes the most real-looking face photos, so when your key is saved
drama-studio uses it for every face lock (and the calm / happy "end state" version of each face). Bodies, outfits and
character sheets stay on ChatGPT, which is better at those. Get an API key at
[console.higgsfield.ai](https://console.higgsfield.ai): it has two parts (a key ID and a secret). In `drama-studio
setup`, paste them joined by a colon: `KEY_ID:KEY_SECRET`. Soul images bill your Higgsfield account, never Kie
credits, and your AI asks you once before making them.

Researching an Amazon product? Amazon only shows full reviews to signed-in shoppers. Your AI opens a Chrome window
on your computer at Amazon's sign-in page; sign in there yourself (it never sees your password), say "done", and it
reads all the reviews from that window.

### Step 7. Start
**Quit Hermes and open it again**, start a new chat and type:
```
Call drama-studio start_here and walk me through making my first ad.
```

## How it works

1. **Research and idea:** your AI reads real reviews of your product, finds the drama ads your competitors are
   running and breaks them down for inspo, finds real stories, then writes idea cards with the proof behind each one
   (including who buys and why). You pick.
2. **Script:** it writes the script with you and checks it.
3. **Stop 1, budget:** it shows every line and what the ad will cost. **Nothing is spent until you say yes.**
4. **Characters and rooms:** it makes the reference images (on your ChatGPT plan through Hermes, on Kie, or in any image app).
5. **Pilot, Stop 2:** it renders one scene first. You watch it and approve.
6. **Video:** it renders the rest, inside your budget.
7. **Edit and review:** your AI cuts the video, checks every cut and the sync, writes a fix list and makes a v2.
8. **Captions:** burned in, ready to post.

A full ad usually costs **$8 to $13** in Kie credits, billed to your own Kie account.

**Make it yours.** The tools are the workflow; your `STYLE.md` is your taste. At setup your AI asks you a few
questions (who buys, what you may claim, the angles you run, pace, look, music) and saves them with `my_style`. From
then on the tools follow it, always adding one idea outside your usual so you stay broad. Log each ad's result
(`my_style action=log_result`) and the profile learns from what worked for you.

## Brand packs

Make ads for Tulas? Say: **Set me up with the Tulas pack.** It loads the product facts, offer, rules and real product
photos, plus the competitor brands whose drama ads to scrape. You still pick your own story.

(`list_packs` shows the packs; `use_pack` loads one into your project folder: it never overwrites your files and keeps
every STYLE.md answer you already gave.)

## Research

Free. One optional key makes one step faster and costs very little. The point: every ad gets its own story, built
on proof, not a copy of someone else's ad. Everything is saved in your project's `research/` folder.

**It finds the drama ads your competitors are running and breaks them down for inspo.**

Best results: scrape your competitors by brand name, and plug in your own inspo (paste links to ads you love; breakdown_ad / scrape_ads source=manual). The tool learns structure from them, you keep your own story.

1. **Your buyers' words:** `research_product` gives your AI the links to collect real reviews and comments, then pulls
   out the words buyers use, their complaints, the occasions they buy for, and drafts your FACTS.
2. **Competitor drama ads that are working:** `competitors` suggests the brands to watch (and search words).
   `scrape_ads` searches by brand name by default (your saved competitor list, or a brand pack's), finds every live
   ad the brand runs in the Meta Ad Library (persona pages too: it matches the brand's own landing domain and saves the
   page ids it finds) and keeps the story/drama video ads (`format=drama`, the default: 60 s+, 3 min+ preferred,
   story signals; short promos, sale graphics and image ads are counted, not shown; `format=all` shows everything).
   It ranks them: an ad that has run for weeks, or that the brand copied many times, is making money. It flags ads
   that are **new and scaling** (launched in the last 2 weeks and already copied a lot) and explains every score.
   - **Free:** your AI opens the Ad Library links it gets and pastes what it finds back (`source=manual`).
   - **Faster, optional:** add a [ScrapeCreators](https://scrapecreators.com) key in `drama-studio setup` and it pulls
     the ads for you (about 1 credit per 30 ads; it always shows the cost first).
   - TikTok: it gives your AI the TikTok Creative Center and search links to look through.
3. **Break the best ones down:** `scrape_ads fetch_top=3` (the board you saved last, no new scrape; or
   `breakdown_ad` with any ad link) downloads the top drama ads across brands, splits each into shots, saves frames
   and a transcript, measures the pacing, and drops any that turn out not to be a story. Your AI looks at it and writes down
   the hook, the turn, where the product comes in, and the close.
4. **Real stories:** `find_stories` searches Reddit (or a free Reddit archive when Reddit blocks it) for real drama
   stories that fit your product. Inspiration only: new names, new details, new setting.
5. **Your results:** paste a results table from any dashboard (your ads manager, TikTok, a creator or affiliate
   dashboard: open it yourself and copy or export the table) into `import_results`. It ranks your ads and can save
   what worked and what flopped to your `STYLE.md`.
6. **Digest and ideas:** `research_digest` puts it all on one page, with a source for every item. `generate_ideas`
   has your AI write 10 idea cards (each one cites its proof, different story engines, a few outside your usual),
   `save_ideas` checks them, and `review_ideas` lets you approve, tweak or reject each card with buttons.
7. **Script:** the idea you approve becomes the script. `remix_plan` keeps only the structure and pacing of the ads
   you studied, and `originality_check` tells you if your script is too close to one of them.

Ask your AI: "Do the research stage for my product." Guides: `drama://guide/research`, `drama://guide/ideation`.

## Common questions

- **"command not found: uvx"** in step 6: copy the command exactly as written, starting with `~/.hermes/bin/uvx`.
- **"command not found: hermes":** install Hermes first, then close and reopen Terminal.
- **"command not found: claude"** or `hermes model` says Claude Code is missing: run step 2A.1 again, close and reopen
  Terminal, then `~/.local/bin/claude auth login`.
- **Claude says "does not support this model":** run `~/.local/bin/claude update`.
- **Check your key is saved:** `~/.hermes/bin/uvx --from git+https://github.com/nickkosty/drama-studio drama-studio keys`
- **Change your key:** run step 6 again.
- **Update to the newest version:** restart Hermes (or your app) and it updates itself. Installed before
  auto-updates? Run `~/.hermes/bin/uvx --refresh --from git+https://github.com/nickkosty/drama-studio drama-studio --version` once, then restart, or
  re-run the step 2 command. What changed: [CHANGELOG.md](CHANGELOG.md).
- **Can it spend money by itself?** No. Every paid step needs the budget you approved at Stop 1, and it stops if
  something would go over.
- **Which video models?** Any you want. It suggests ones that work well today, but you can use any model on Kie.

## Other apps

Any MCP client: command `uvx`, args `--refresh-package drama-studio --from git+https://github.com/nickkosty/drama-studio drama-studio` (stdio). If the client can't find `uvx`, put its full
path in `command` (`which uvx` on macOS/Linux, `where uvx` on Windows). The first launch downloads the package, so give
the client a generous startup timeout where it has one.

### Claude Code
```bash
claude mcp add drama-studio --scope user -- uvx --refresh-package drama-studio --from git+https://github.com/nickkosty/drama-studio drama-studio
```
docs: https://code.claude.com/docs/en/mcp

### Claude Desktop, Cursor, Windsurf, Grok Build Agents Window, Gemini CLI
Same JSON in each app's MCP config (`claude_desktop_config.json` via Settings -> Developer -> Edit Config;
`~/.cursor/mcp.json`; Windsurf's Cascade MCP menu -> Open MCP config file; Grok Build `mcp.json`; `~/.gemini/settings.json`):
```json
{
  "mcpServers": {
    "drama-studio": {
      "command": "uvx",
      "args": ["--refresh-package", "drama-studio", "--from", "git+https://github.com/nickkosty/drama-studio", "drama-studio"]
    }
  }
}
```
docs: https://modelcontextprotocol.io/docs/develop/connect-local-servers, https://cursor.com/docs/mcp,
https://docs.devin.ai/windsurf/plugins/cascade/mcp, https://docs.grok.com/build/agents-window/mcp,
https://github.com/google-gemini/gemini-cli/blob/main/docs/tools/mcp-server.md

### OpenAI Codex (CLI and IDE extension)
```bash
codex mcp add drama-studio -- uvx --refresh-package drama-studio --from git+https://github.com/nickkosty/drama-studio drama-studio
```
Then in `~/.codex/config.toml` under `[mcp_servers.drama-studio]` add `startup_timeout_sec = 120` (default is 10 s;
the first launch downloads the package). Check with `/mcp`.
docs: https://developers.openai.com/codex/mcp

### Grok Build (terminal)
```bash
grok mcp add drama-studio -- uvx --refresh-package drama-studio --from git+https://github.com/nickkosty/drama-studio drama-studio
```
`grok mcp doctor drama-studio` checks it. Grok Build also reads `~/.claude.json`, `.cursor/mcp.json` and `.mcp.json`,
so a Claude Code or Cursor setup is picked up as is.
docs: https://docs.x.ai/build/features/mcp-servers

**Grok app (grok.com) and the xAI API** only connect to servers on the internet by URL, so they need the optional
hosted mode (`drama-studio serve`, see "Optional: host it").
docs: https://docs.x.ai/grok/connectors, https://docs.x.ai/developers/tools/remote-mcp

### T3 Code
T3 Code runs agents (Claude Code, Codex, Grok Build, OpenCode and others) and each one loads its own MCP config, so the
setup for that agent above works inside T3 Code. To add it for every agent, add the same `mcpServers` JSON to
`~/.t3/userdata/settings.json`.
docs: https://github.com/pingdotgg/t3code/blob/main/docs/user/tools.md

### OpenCode
```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": { "servers": { "drama-studio": {
    "type": "local",
    "command": ["uvx", "--refresh-package", "drama-studio", "--from", "git+https://github.com/nickkosty/drama-studio", "drama-studio"]
  } } }
}
```
docs: https://opencode.ai/docs/mcp-servers (older versions put the server directly under `mcp`)

### VS Code (GitHub Copilot)
`~/.copilot/mcp-config.json` or `.mcp.json` at the workspace root:
```json
{
  "mcpServers": {
    "drama-studio": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--refresh-package", "drama-studio", "--from", "git+https://github.com/nickkosty/drama-studio", "drama-studio"],
      "tools": ["*"]
    }
  }
}
```
docs: https://code.visualstudio.com/docs/agents/reference/mcp-configuration

Then ask your agent: "Call drama-studio start_here and walk me through making my first ad."

Updates: `--refresh-package drama-studio` makes each client restart pull the newest version (about half a second
when nothing changed). Older setups without it: run `uvx --refresh --from git+https://github.com/nickkosty/drama-studio drama-studio --version` once,
then restart your client, or re-add it with the command above.

## Details (for the curious)

### All tools

| Tool | What it does | Cost |
|---|---|---|
| `start_here` | Workflow + rules + which tool to call next (`stage=` for one stage); shows your style when set | free |
| `my_style` | Your `STYLE.md` (your taste): setup interview, get / set / update, `log_result` to learn from your ads | free |
| `list_packs` | Brand packs that ship with drama-studio (e.g. `tulas`): id, name, summary | free |
| `use_pack` | Load a brand pack: FACTS.md (or FACTS.pack.md), STYLE.md seed (only empty sections), real product photos into `refs/product/`; script_check then also checks the brand's never-say list | free |
| `research_product` | Links to collect reviews, then buyer words, complaints, occasions, angles + a FACTS draft; `reviews_path=` reads a reviews file (e.g. from `amazon_reviews`). Amazon product: it asks you to sign in first | free |
| `amazon_reviews` | Amazon full reviews from your own signed-in Chrome window (`action=signin` opens it, you sign in, `action=pull` reads every star level into `research/amazon_reviews.json`) | free |
| `find_stories` | Real Reddit drama stories ranked by drama score and fit to your product | free |
| `competitors` | Competitor brands to scrape (pack brands first) + search keywords; saves your competitor list (the `scrape_ads` default) | free |
| `scrape_ads` | Competitor DRAMA ads by brand name (format=drama default, format=all for every ad; your own brand left out): Meta Ad Library (your optional ScrapeCreators key, dry run + cost first; or free links + paste), TikTok links, or pasted links/JSON -> ranked board with reasons; `fetch_top` breaks the best down | free / ScrapeCreators credits (your key) |
| `breakdown_ad` | Any ad link or file -> shots, frames, transcript, pacing + a breakdown to fill (runs locally) | free |
| `research_digest` | One evidence brief from your research folder (top ads, breakdowns, stories, buyer words, your results), every item cited | free |
| `import_results` | Paste a results table from any platform -> per-ad metrics, ranking, links to your ads, optional log to STYLE.md | free |
| `generate_ideas` | Evidence pack + rules for your AI to write N idea cards | free |
| `save_ideas` | Checks the cards (schema, citations, engine spread, originality) and saves IDEAS.md | free |
| `review_ideas` | You approve / tweak / reject each card with buttons; approved ideas feed the script | free |
| `remix_plan` | Structure + timing from a breakdown, and 3 new story directions on different engines | free |
| `originality_check` | Is your script too close to a reference ad? Overlap, copied phrases, shared names | free |
| `list_models` | Recommended models + prices, and how to use any other model id | free |
| `script_check` | Lint a script (talk runs, non-events, long lines, narration, ad-sounding hook, close, hard words; optional originality vs a reference) | free |
| `estimate` | Stop 1: takes, models, seconds, credits, re-roll room, total + `stop1_md`; `[vo NAME]` beats priced as Wan VO takes (ElevenLabs characters on a separate line with `vo_provider=elevenlabs`) | free |
| `budget` | `status` / `approve` (needs `member_confirmed=true`) / `mark_failed` / `kie_credits` | free |
| `build_character_prompt` | Face lock as a candid phone photo in the character's own place (pass `setting`), then profile, outfit, full body or sheet from it; `states=[...]` adds one face per story state (e.g. worn out at the start, calm at the end) so a happy ending never shows a teary face | free |
| `build_room_prompt` | Empty room master + derived angles | free |
| `build_video_prompt` | Take prompt from one script beat + character/room notes, model + duration + warnings | free |
| `build_vo_prompt` | Prompt for a VO take from a `[vo NAME]` beat: one Wan 3.0 take that renders the shots AND speaks the narration in NAME's voice (voice clip as Audio1); render_clip args in order + a silent companion | free |
| `build_phone_hold_prompt` | Fallback for `[phone in-hand]`: prompt for a take where the character holds a phone with a solid green screen (then `phone_composite`) | free |
| `make_image` | Reference still: `provider=auto` (faces on Higgsfield Soul when your key is saved, everything else on your AI app's image tool) / `higgsfield` (Soul: most real faces) / `hermes` (your AI app's own image tool, e.g. ChatGPT plan) / `kie` / `openai` / `manual` (prompt + steps for any image app) | hermes + manual free / kie + openai paid (your key) / higgsfield (your Higgsfield account) |
| `kie_image` | Alias of `make_image provider=kie` | paid (your key) |
| `render_clip` | One video take on Kie, any model id, returns `task_id`; every dry run includes the preflight warnings for that take | paid (your key) |
| `preflight` | Before you pay: checks every take of an ad for wrong ref order, a speaker with no voice bound (or a voice in a different slot or file than in other takes), an on-screen character with no face ref, a product shot with no real product photo, night scenes without dark windows, takes over the model's max length. Warns only, never blocks | free |
| `task_status` | Poll a Kie task, settle the ledger, return the result URL | free |
| `caption_cues` | Script text + word timings -> 2-4 word caption cues; pass `video` and each cue is lined up with the words actually spoken (frame-accurate; the aligner ships in the standard install) | free |
| `words` | Word times per clip (faster-whisper when installed) or speech spans (ffmpeg silencedetect) | free |

Transcription and frame-accurate captions are part of the standard install (since 0.9.4): faster-whisper (with
`av<18` pinned; PyAV 19 removed an argument faster-whisper uses) for word-level transcripts, and torch + torchaudio
(CPU is fine) to line each caption up with the cut's audio on the exact frame the line starts. The first transcription
downloads a ~150 MB speech model and the first aligned caption a ~1.2 GB one. These need Python 3.12 or 3.13
(torch<2.9 has no 3.14 build); `uvx` picks or downloads a matching Python on its own. If transcription fails at runtime,
breakdowns still finish with speech spans and a clear note; without the aligner captions still burn, on the
transcriber's times, and the result says so. Very long ads are transcribed for the first 6 min + last 2 min
(configurable), with a smaller model over 10 min. Older install lines with `drama-studio[transcribe]` or
`drama-studio[transcribe,align]` still work (the `[transcribe]` and `[align]` extras are now empty aliases), e.g.
`uvx --refresh-package drama-studio --with "av<18" --from "drama-studio[transcribe] @ git+https://github.com/nickkosty/drama-studio" drama-studio`.
| `frames` | PNG stills for your AI to look at: given times, every cut of a cut, or every in/out of an EDL | free |
| `cut` | Sync-safe cut from an `edl.json` (one ffmpeg graph, -14 LUFS); `cover` inserts over a line; per-clip `audio` plays another take's sound (a VO take's narration) under the picture; top-level `vo` lays a narration track with the takes ducked under it; removes stray flash frames and fills dead silence with room tone | free |
| `sync_check` | Lip-sync check of the cut: every clip must read 0.00 | free |
| `list_music` | Music presets that ship with drama-studio: mood, best for, length, start, swells | free |
| `music` | Pick a preset or bring your own track: bed under a cut (ducked under dialogue, -14 LUFS), `payoff_at` lands the swell, `sfx=[{path, at}]` adds sound effects in the same mix, before captions | free |
| `make_music` | Optional: a music bed made for this ad (instrumental, from your AI's description of the story) on your Kie key; 2 takes, both measured, the one whose swell lands on the payoff is picked | ~12 credits |
| `make_sfx` | Optional: one short sound effect (door slam, glass, a phone buzz) on your Kie key | ~2.5 credits (3 in the ledger) |
| `sfx` | Place sound effects at timestamps under and around the dialogue (ducked under lines, -14 LUFS) | free |
| `captions` | Burn caption cues at 1080 by 1920; each cue starts on the frame its first word is spoken (`align_audio` = the cut before music; `report=true` lists every cue's shift) | free |
| `hook_check` | Several hook versions of one ad? Flags pairs that open on near-identical frames (platforms can treat those as one ad), so each opens visibly different | free |
| `review_pack` | Frame-by-frame contact sheets + reviewer checklist | free |
| `phone_insert` | Phone order as one screen recording: pick the color, type the name, quantity, Add to cart, cart, Checkout, Place order, Order confirmed (headless Chrome, no invented price), on a phone mock, your green-screen hand still or full screen; `mode=in_hand` keys it onto a green-screen take; `pack=<id>` = a brand pack's page | free |
| `build_phone_wan` | **The phone-screen insert (default)**: her own hand, the phone and the REAL screen rendered together on Wan 3.0 from sharp flat screen references and a frame of the scene. No green screen. Product page: renders the real page PNG (+ cart). Any other screen (a post with comments popping in, a text thread): `screens=[...]` one flat screenshot per state, in order. Prompt names every word on screen, "Do not invent any other website", silent, 720p, <= 5 s. Green-screen still + `mode=i2v` is only the fallback. Renders through `render_clip`'s budget + ledger | free build / ~80 credits per 5 s take (your key) |
| `phone_composite` | Fallback for `[phone in-hand]`: key a take's green phone screen and lay the order recording in (tracked, perspective, blur + glare match) | free |
| `deflash` | Find and replace 1-3 frame stray flashes at cuts (same length, audio untouched) | free |
| `voice_clip` | Clean 6-9 s calm voice reference for one character from a take (word boundaries, denoised, normalised) | free |
| `voice_clone` | Optional: instant ElevenLabs clone of a character's voice from their calm on-screen lines; voice_id saved in the project | your ElevenLabs plan |
| `voiceover` | Narration in a character's voice: `provider=wan` (default) = the VO-take steps; `provider=elevenlabs` = text to speech into the project (EDL `vo` track), or `take=` speech to speech to fix a close's voice (same timing, lip sync holds) | free / your ElevenLabs plan (characters) |
| `roomtone` | Fill dead digital-silence gaps with the takes' own room tone | free |
| `final_check` | Before posting: size/fps, loudness + true peak, black/frozen/flash frames, dropouts, captions, sync; with the cut log + script also words cut off at a cut, dead air after a hard cut, script lines missing from the captions or not heard, runtime vs the script (each with its timestamp) -> PASS/WARN/FAIL | free |
| `download` | Save a result URL to a local file before it expires | free |
| `local_kit` | The same edit kit as a standalone Python package for your shell | free |

**Prompts:** `start_here`, `brand_pack`, `research`, `remix_plan`, `write_script`, `stop1_approval`, `edit_video`, `review_video`, `video_prompt_rules`.
**Resources:** `drama://method`, `drama://guide/research`, `drama://story-engines`, `drama://guide/editing`, `drama://guide/review`, `drama://playbook`, `drama://rules/{concept-and-script,video-prompting,production}`,
`drama://templates/{script,facts,edl}`, `drama://examples/{script,facts}`, `drama://kit/recipes`,
`drama://kit/files`, `drama://kit/file/{name}`.

### Editing and review
Your AI edits like a human editor: it reads the timings, looks at the frames, picks every cut with a reason (`edit/edl.json`), and the tools do the precise parts (`words`, `frames`, `cut`, `sync_check`, `music`, `sfx`, `captions`, `hook_check`; its own ffmpeg from `drama://kit/recipes` for anything extra). Guide: `drama://guide/editing`.

Then it reviews like a senior editor checking a cut before it runs: your AI builds the review pack and
opens every frame sheet, looks at the frames at every cut, reads the transcript against the script line by line,
runs `sync_check`, checks size, fps, duration and loudness, and goes through a checklist of AI-video failures (faces
drifting, people fading in, stray frames, garbled screens, wrong product details, hands, eyelines, lighting jumps,
captions on the product, dead air). It writes a timestamped BLOCKER / MAJOR / MINOR fix list with the smallest fix
for each, fixes it (re-cut, trim, insert, or re-render one take inside the budget) and makes a v2. With subagents it
runs 2-3 reviewers in parallel on separate sheets and merges them. It checks words through the transcript, so voice,
tone and music are yours to judge when you watch. Guide: `drama://guide/review`, or the `review_video` prompt. No key
and no cost.

### Budget safety
One budget per ad, approved at Stop 1 (`budget action=approve member_confirmed=true`, only after you said yes to
the lines and the number). Paid tools default to `dry_run=true` and refuse without the key, without an approved
budget, over budget, or for a clip already rendered (unless `reroll=true`). Failed provider calls cost 0 in the ledger.

### Models are your choice
Every model parameter takes any model id your provider supports. The built-in price table covers the models that
work well today (`list_models`): `seedance-2.5` for people talking to each other, `wan-3.0` for inserts and the
to-camera close, `seedance-2-fast` for drafts, `nano-banana` / `nano-banana-edit` on Kie and the default OpenAI image
models. For anything else:

- `render_clip model=<any Kie video id> credits_per_second=<your price>`. Ids outside the table go to Kie as-is with
  a generic input (`prompt`, `duration`, `resolution`, `aspect_ratio`, `image_urls`, ...); add or override fields
  with `extra_input={...}` from the model's page on kie.ai.
- `estimate dialogue_model=<id> credits_per_second={"<id>": <price>}` (or tag a beat `[model:<id>]`).
- `make_image provider=kie model=<id> credits=<price>`, or `provider=openai model=<id> usd_per_image=<price>`.

Without a price an unknown model still dry-runs (with a "cost unknown" warning); live runs refuse until you pass one.

### Local files
Refs (`image_urls`, `audio_urls`, `video_urls`, `first_frame_url`) can be local file paths. At a live Kie call they
are uploaded to Kie's file host with your key (free, kept ~24 h). OpenAI images are saved to
`<project_dir>/ads/<slug>/refs/<ref_id>.png` (pass `project_dir`) or `~/.drama-studio/files/<slug>/`, and also
uploaded to Kie's file host when `KIE_API_KEY` is set, so the result works straight away as a render reference.

## Run from a checkout
```bash
uv sync
uv run drama-studio --help
uv run python tests/stdio_test.py        # local stdio mode, zero paid calls
uv run python tests/e2e_test.py          # hosted mode, zero paid calls
uv run python tests/research_test.py     # research tools offline (fixtures + synthetic video)
uv run python tests/live_reddit_smoke.py # optional, live Reddit (not part of CI)
```
`DRAMA_STUDIO_OFFLINE=1` makes every Kie/OpenAI call and upload refuse (the tests use it).

## Optional: host it
`drama-studio serve` runs the same tools as a hosted server over streamable HTTP at `/mcp` for a group:
per-member bearer keys (stored as sha256 in `$DATA_DIR/studio.db`), provider keys per request in `X-Kie-Key` /
`X-OpenAI-Key` headers, media URL-in/URL-out (editing stays on members' machines via `local_kit`),
OpenAI images served from `/files/<uuid>.png` for 48 h, and a usage log.

- Run: `PORT=8000 DATA_DIR=./data uv run drama-studio serve` (settings in `.env.example`).
- Members: `uv run drama-studio-admin add <name>` prints the key once; also `list`, `revoke <name>`, `usage [name]`.
- Deploy: the `Dockerfile` (python slim + ffmpeg) and `railway.json` work on Railway or any container host; mount a
  volume at `/data`, set `PUBLIC_BASE_URL=https://<your-domain>`, keep one replica.
- Members connect over HTTP with headers, e.g. Claude Code:
  `claude mcp add --transport http drama-studio https://<host>/mcp --header "Authorization: Bearer ***" --header "X-Kie-Key: KIE_KEY"`
  (Cursor / Hermes: `url` + `headers`).

## Prices
`src/drama_studio/engine/prices.py` holds the rates for the recommended models (lines marked `verify`). Verify at
https://kie.ai/pricing and https://developers.openai.com/api/docs/pricing.

Music: the bundled presets are free. A custom bed (`make_music`) is about 12 credits (~$0.06) for 2 takes; a sound
effect (`make_sfx`) is about 2.5 credits (~$0.0125), kept as 3 in the ledger because it counts whole credits. Both
are optional lines in the Stop 1 estimate (`custom_music=true`, `sfx=<n>`) and count against the same budget.

## Layout
```
src/drama_studio/
  __main__.py      entry point: `drama-studio` (stdio) / `drama-studio serve` (HTTP)
  server.py        MCP tools, prompts, resources; local mode (env keys, local files, edit tools) + hosted auth/routes
  db.py            SQLite: budgets, ledger, usage (+ member keys in hosted mode)
  admin.py         hosted member admin CLI
  builders.py      character / room / video prompt builders
  engine/          script lint, estimate, prices, caption cues, Kie client, images (OpenAI stills), style (STYLE.md),
                   research: stories (engines + Reddit), product, breakdown (+ remix), originality,
                   adlib (competitor ads), results (results import), ideas (digest + idea cards)
  research_v2.py   research tools: scrape_ads, competitors, research_digest, import_results, ideas loop
  content/         method, editing + review guides, playbook, rules, templates, fictional example
  music/           preset music beds (mp3) + presets.json (mood, swells, start, level)
  packs/<id>/      brand packs: pack.json, FACTS.md, STYLE.seed.md, RULES.md, photos/ (loader: engine/packs.py)
  kit/             drama_kit edit kit (cut, sync, words/speech, frames, music, captions, review pack, phone insert, deflash,
                   voice clip, room tone, final check, upload/download) + ffmpeg recipes
  assets/pad-2s.mp4  neutral 2 s clip for the cheaper with-video billing rate
tests/stdio_test.py  local mode over the mcp stdio client
tests/e2e_test.py    hosted mode over streamable HTTP
```