# drama-studio

An MCP server that **teaches the drama-ad method** and gives you **production tools** to build your own AI
drama-style video ads: method, production rules, templates, a fictional worked example, and tools for every step
from script lint and the Stop 1 budget to reference stills, renders, review, editing and captions. It runs on your
machine with your own provider keys.

## Setup (3 steps)

**1. Install uv and ffmpeg** (once):
- uv: `curl -LsSf https://astral.sh/uv/install.sh | sh` (macOS/Linux) or `powershell -c "irm https://astral.sh/uv/install.ps1 | iex"` (Windows)
- ffmpeg: `brew install ffmpeg` (macOS), `winget install ffmpeg` (Windows, then open a new terminal), `sudo apt install ffmpeg` (Linux)

**2. Add it to your AI** (no keys needed here). Recommended: **Hermes**.
```bash
hermes mcp add drama-studio --connect-timeout 120 --command uvx --args --from git+https://github.com/nickkosty/drama-studio drama-studio
```
It connects, lists the 21 tools and asks to enable them: press Enter (yes). Other apps are below.

**3. Save your keys once** in your own terminal (hidden prompt, never pasted in chat). Hermes users already have uv: if Terminal says `uvx: command not found`, use `~/.hermes/bin/uvx` instead of `uvx`:
```bash
uvx --from git+https://github.com/nickkosty/drama-studio drama-studio setup
```

| Key | Used for | Get one |
|---|---|---|
| Kie.ai | video renders, Kie images, uploading local refs | https://kie.ai/api-key |
| OpenAI (optional) | OpenAI images | https://platform.openai.com/api-keys |

Keys are saved to `~/.drama-studio/keys.env` (only you can read it) and picked up without restarting your AI.
Skip any you don't have: the free tools work with no keys. `drama-studio keys` shows which are set. If you prefer env
vars, `KIE_API_KEY` / `OPENAI_API_KEY` work too.

## Other apps

Any MCP client: command `uvx`, args `--from git+https://github.com/nickkosty/drama-studio drama-studio` (stdio). If the client can't find `uvx`, put its full
path in `command` (`which uvx` on macOS/Linux, `where uvx` on Windows). The first launch downloads the package, so give
the client a generous startup timeout where it has one.

### Claude Code
```bash
claude mcp add drama-studio --scope user -- uvx --from git+https://github.com/nickkosty/drama-studio drama-studio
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
      "args": ["--from", "git+https://github.com/nickkosty/drama-studio", "drama-studio"]
    }
  }
}
```
docs: https://modelcontextprotocol.io/docs/develop/connect-local-servers, https://cursor.com/docs/mcp,
https://docs.devin.ai/windsurf/plugins/cascade/mcp, https://docs.grok.com/build/agents-window/mcp,
https://github.com/google-gemini/gemini-cli/blob/main/docs/tools/mcp-server.md

### OpenAI Codex (CLI and IDE extension)
```bash
codex mcp add drama-studio -- uvx --from git+https://github.com/nickkosty/drama-studio drama-studio
```
Then in `~/.codex/config.toml` under `[mcp_servers.drama-studio]` add `startup_timeout_sec = 120` (default is 10 s;
the first launch downloads the package). Check with `/mcp`.
docs: https://developers.openai.com/codex/mcp

### Grok Build (terminal)
```bash
grok mcp add drama-studio -- uvx --from git+https://github.com/nickkosty/drama-studio drama-studio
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
    "command": ["uvx", "--from", "git+https://github.com/nickkosty/drama-studio", "drama-studio"]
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
      "args": ["--from", "git+https://github.com/nickkosty/drama-studio", "drama-studio"],
      "tools": ["*"]
    }
  }
}
```
docs: https://code.visualstudio.com/docs/agents/reference/mcp-configuration

Then ask your agent: "Call drama-studio start_here and walk me through making my first ad."

To pick up a newer version, run `uvx --refresh --from git+https://github.com/nickkosty/drama-studio drama-studio --version`
once, then restart your client.

## What you get

| Tool | What it does | Cost |
|---|---|---|
| `start_here` | Workflow + rules + which tool to call next (`stage=` for one stage) | free |
| `list_models` | Recommended models + prices, and how to use any other model id | free |
| `script_check` | Lint a script (talk runs, non-events, long lines, narration, ad-sounding hook, close, hard words) | free |
| `estimate` | Stop 1: takes, models, seconds, credits, re-roll room, total + `stop1_md` | free |
| `budget` | `status` / `approve` (needs `member_confirmed=true`) / `mark_failed` / `kie_credits` | free |
| `build_character_prompt` | Face lock -> full body -> 3-panel sheet prompts | free |
| `build_room_prompt` | Empty room master + derived angles | free |
| `build_video_prompt` | Take prompt from one script beat + character/room notes, model + duration + warnings | free |
| `make_image` | Reference still: `provider=kie` / `openai` / `manual` (prompt + steps for any image app) | paid (your key) / manual free |
| `kie_image` | Alias of `make_image provider=kie` | paid (your key) |
| `render_clip` | One video take on Kie, any model id, returns `task_id` | paid (your key) |
| `task_status` | Poll a Kie task, settle the ledger, return the result URL | free |
| `caption_cues` | Script text + word timings -> 2-4 word caption cues | free |
| `words` | Word times per clip (faster-whisper when installed) or speech spans (ffmpeg silencedetect) | free |
| `frames` | PNG stills for your AI to look at: given times, every cut of a cut, or every in/out of an EDL | free |
| `cut` | Sync-safe cut from an `edl.json` (one ffmpeg graph, -14 LUFS) | free |
| `sync_check` | Lip-sync check of the cut: every clip must read 0.00 | free |
| `captions` | Burn caption cues at 1080 by 1920 | free |
| `review_pack` | Frame-by-frame contact sheets + reviewer checklist | free |
| `download` | Save a result URL to a local file before it expires | free |
| `local_kit` | The same edit kit as a standalone Python package for your shell | free |

**Prompts:** `start_here`, `write_script`, `stop1_approval`, `edit_video`, `review_video`, `video_prompt_rules`.
**Resources:** `drama://method`, `drama://guide/editing`, `drama://guide/review`, `drama://playbook`, `drama://rules/{concept-and-script,video-prompting,production}`,
`drama://templates/{script,facts,edl}`, `drama://examples/{script,facts}`, `drama://kit/recipes`,
`drama://kit/files`, `drama://kit/file/{name}`.

### Your AI edits the video
Editing works like a human editor's workflow: your AI watches and reads the takes and makes every creative call
(which take, every in/out point, every hold), writes `edit/edl.json` with a reason per cut, and checks its own work by
looking at frames. The tools do the precise parts: `words` (timing), `review_pack` and `frames` (images it opens),
`cut` (sync-safe), `sync_check`, `captions`. For effects the tools don't cover (speed ramps, inserts, overlays,
crossfades, punch-ins) it writes its own ffmpeg from `drama://kit/recipes`. Guide: `drama://guide/editing`, or the
`edit_video` prompt.

### Your AI reviews and edits the video
Review works the same way, like a senior editor checking a cut before it runs: your AI builds the review pack and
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
  `claude mcp add --transport http drama-studio https://<host>/mcp --header "Authorization: Bearer MEMBER_KEY" --header "X-Kie-Key: KIE_KEY"`
  (Cursor / Hermes: `url` + `headers`).

## Prices
`src/drama_studio/engine/prices.py` holds the rates for the recommended models (lines marked `verify`). Verify at
https://kie.ai/pricing and https://developers.openai.com/api/docs/pricing.

## Layout
```
src/drama_studio/
  __main__.py      entry point: `drama-studio` (stdio) / `drama-studio serve` (HTTP)
  server.py        MCP tools, prompts, resources; local mode (env keys, local files, edit tools) + hosted auth/routes
  db.py            SQLite: budgets, ledger, usage (+ member keys in hosted mode)
  admin.py         hosted member admin CLI
  builders.py      character / room / video prompt builders
  engine/          script lint, estimate, prices, caption cues, Kie client, images (OpenAI stills)
  content/         method, editing + review guides, playbook, rules, templates, fictional example
  kit/             drama_kit edit kit (cut, sync, words/speech, frames, captions, review pack, upload/download) + ffmpeg recipes
  assets/pad-2s.mp4  neutral 2 s clip for the cheaper with-video billing rate
tests/stdio_test.py  local mode over the mcp stdio client
tests/e2e_test.py    hosted mode over streamable HTTP
```
