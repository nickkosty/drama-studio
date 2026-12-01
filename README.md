# drama-studio

An MCP server that **teaches the drama-ad method** and gives you **production tools** to build your own AI
drama-style video ads: method, production rules, templates, a fictional worked example, and tools for every step
from script lint and the Stop 1 budget to reference stills, renders, review, editing and captions. It runs on your
machine with your own provider keys.

## Install (one command)

```bash
uvx --from git+https://github.com/nickkosty/drama-studio drama-studio
```

That's the command your MCP client runs (stdio). You need [uv](https://docs.astral.sh/uv/getting-started/installation/)
(`curl -LsSf https://astral.sh/uv/install.sh | sh` on macOS/Linux, `powershell -c "irm https://astral.sh/uv/install.ps1 | iex"`
on Windows) and, for the editing tools, **ffmpeg** on your PATH:

- macOS: `brew install ffmpeg`
- Windows: `winget install ffmpeg` (or `choco install ffmpeg`), then open a new terminal
- Linux: `sudo apt install ffmpeg` (or your package manager)

Your keys go in the client config's env block, never in chat:

| Env var | Used for | Get one |
|---|---|---|
| `KIE_API_KEY` | video renders, Kie images, uploading local refs to Kie's file host | https://kie.ai |
| `GEMINI_API_KEY` | video review, Gemini images | https://aistudio.google.com |
| `OPENAI_API_KEY` | OpenAI images (optional) | https://platform.openai.com |

Free tools work with no keys at all. Budgets, the ledger and generated images live in `~/.drama-studio`
(override with `DRAMA_STUDIO_HOME`).

## Connect your AI

Any MCP client: command `uvx`, args `--from git+https://github.com/nickkosty/drama-studio drama-studio`, env
`KIE_API_KEY`, `GEMINI_API_KEY`, optional `OPENAI_API_KEY` (stdio transport). If the client can't find `uvx`, put
its full path in `command` (`which uvx` on macOS/Linux, `where uvx` on Windows). The first launch downloads the
package, so give the client a generous startup timeout where it has one.

### Claude Code
```bash
claude mcp add drama-studio -e KIE_API_KEY=your-kie-key -e GEMINI_API_KEY=your-gemini-key \
  -- uvx --from git+https://github.com/nickkosty/drama-studio drama-studio
```
docs: https://code.claude.com/docs/en/mcp

Add `-e OPENAI_API_KEY=your-openai-key` for OpenAI images. Add `--scope user` to have it in every project.

### Claude Desktop
`claude_desktop_config.json` (Settings -> Developer -> Edit Config):
```json
{
  "mcpServers": {
    "drama-studio": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/nickkosty/drama-studio", "drama-studio"],
      "env": {
        "KIE_API_KEY": "your-kie-key",
        "GEMINI_API_KEY": "your-gemini-key",
        "OPENAI_API_KEY": "your-openai-key (optional)"
      }
    }
  }
}
```
docs: https://modelcontextprotocol.io/docs/develop/connect-local-servers

### Cursor
`~/.cursor/mcp.json` (all projects) or `.cursor/mcp.json` (one project): same JSON as Claude Desktop above
(`mcpServers` -> `drama-studio` -> `command`, `args`, `env`).
docs: https://cursor.com/docs/mcp

### Hermes
`~/.hermes/config.yaml`:
```yaml
mcp_servers:
  drama-studio:
    command: "uvx"
    args: ["--from", "git+https://github.com/nickkosty/drama-studio", "drama-studio"]
    env:
      KIE_API_KEY: "your-kie-key"
      GEMINI_API_KEY: "your-gemini-key"
      OPENAI_API_KEY: "your-openai-key"   # optional, for make_image provider=openai
```
docs: https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp

### OpenAI Codex (CLI and IDE extension)
`~/.codex/config.toml` (or `.codex/config.toml` in a project):
```toml
[mcp_servers.drama-studio]
command = "uvx"
args = ["--from", "git+https://github.com/nickkosty/drama-studio", "drama-studio"]
env = { KIE_API_KEY = "your-kie-key", GEMINI_API_KEY = "your-gemini-key" }
startup_timeout_sec = 120   # default 10 s; the first uvx launch downloads the package
```
docs: https://developers.openai.com/codex/mcp

Or: `codex mcp add drama-studio --env KIE_API_KEY=your-kie-key --env GEMINI_API_KEY=your-gemini-key -- uvx --from git+https://github.com/nickkosty/drama-studio drama-studio`.
Check with `/mcp` in the Codex TUI.

### T3 Code
T3 Code runs agents (Claude Code, Codex, Grok Build, OpenCode and others), and each agent keeps loading the MCP
servers from its own config, so the setup for that agent above already works inside T3 Code. To add drama-studio for
every agent on a T3 Code environment, ask an agent in T3 Code to add the server (it asks for the keys in a private
card and keeps them in T3 Code's secret store), or edit `~/.t3/userdata/settings.json`. Keys never go in that file:
name environment variables instead, and export them in your shell profile.
```json
{
  "mcpServers": {
    "drama-studio": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/nickkosty/drama-studio", "drama-studio"],
      "env": { "KIE_API_KEY": "${KIE_API_KEY}", "GEMINI_API_KEY": "${GEMINI_API_KEY}" }
    }
  }
}
```
docs: https://github.com/pingdotgg/t3code/blob/main/docs/user/tools.md

A server that names a variable that isn't set is left out of the session, so only list the keys you have.

### Grok
**Grok Build (terminal)**: `~/.grok/config.toml` (or `.grok/config.toml` in a project):
```toml
[mcp_servers.drama-studio]
command = "uvx"
args = ["--from", "git+https://github.com/nickkosty/drama-studio", "drama-studio"]
env = { KIE_API_KEY = "${KIE_API_KEY}", GEMINI_API_KEY = "${GEMINI_API_KEY}" }   # ${VAR} expands at load time
startup_timeout_sec = 120
```
docs: https://docs.x.ai/build/features/mcp-servers

Or `grok mcp add drama-studio -- uvx --from git+https://github.com/nickkosty/drama-studio drama-studio` (keys then
come from your environment), and `grok mcp doctor drama-studio` to check it. Grok Build also reads `~/.claude.json`,
`.cursor/mcp.json` and project `.mcp.json`, so a Claude Code or Cursor setup is picked up as is.

**Grok Build Agents Window**: `mcp.json` with the same JSON as Claude Desktop above.
docs: https://docs.grok.com/build/agents-window/mcp

**Grok app (grok.com) and the xAI API**: custom MCP connectors and Remote MCP tools take a server URL only (Streamable
HTTP or SSE, reachable from the public internet); they can't start a local stdio server. Use the optional hosted mode
(`drama-studio serve`, see "Optional: host it"). It expects `Authorization: Bearer <member key>` plus the provider-key
headers on every request: the xAI API takes these as `authorization` and `headers`; for a grok.com connector, check
its connector form for header support.
docs: https://docs.x.ai/grok/connectors, https://docs.x.ai/developers/tools/remote-mcp

### Gemini CLI
`~/.gemini/settings.json` (or `.gemini/settings.json` in a project):
```json
{
  "mcpServers": {
    "drama-studio": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/nickkosty/drama-studio", "drama-studio"],
      "env": {
        "KIE_API_KEY": "your-kie-key",
        "GEMINI_API_KEY": "your-gemini-key"
      }
    }
  }
}
```
docs: https://github.com/google-gemini/gemini-cli/blob/main/docs/tools/mcp-server.md

`env` values can also reference your environment (`"$GEMINI_API_KEY"`). Check with `/mcp`.

### OpenCode
`opencode.json` / `opencode.jsonc` (project) or your global OpenCode config:
```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "drama-studio": {
        "type": "local",
        "command": ["uvx", "--from", "git+https://github.com/nickkosty/drama-studio", "drama-studio"],
        "environment": { "KIE_API_KEY": "your-kie-key", "GEMINI_API_KEY": "your-gemini-key" }
      }
    }
  }
}
```
docs: https://opencode.ai/docs/mcp-servers

Or `opencode mcp add drama-studio --env KIE_API_KEY=your-kie-key -- uvx --from git+https://github.com/nickkosty/drama-studio drama-studio`.
Older OpenCode configs put the server directly under `mcp` (no `servers` level); match what your version's docs show.

### Windsurf (Cascade)
Cascade's MCP menu -> **Open MCP config file** opens `mcp_config.json` (`~/.config/devin/mcp_config.json` on
macOS/Linux, `%AppData%/devin/mcp_config.json` on Windows; older builds: `~/.codeium/windsurf/mcp_config.json`).
Same JSON as Claude Desktop above (`mcpServers` -> `command`, `args`, `env`), then press refresh.
docs: https://docs.devin.ai/windsurf/plugins/cascade/mcp

### VS Code (GitHub Copilot)
`~/.copilot/mcp-config.json` (all workspaces) or `.mcp.json` at the workspace root:
```json
{
  "mcpServers": {
    "drama-studio": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--from", "git+https://github.com/nickkosty/drama-studio", "drama-studio"],
      "env": { "KIE_API_KEY": "your-kie-key", "GEMINI_API_KEY": "your-gemini-key" },
      "tools": ["*"]
    }
  }
}
```
docs: https://code.visualstudio.com/docs/agents/reference/mcp-configuration

The older `.vscode/mcp.json` format (top-level `"servers"` instead of `"mcpServers"`, same `type`/`command`/`args`/`env`)
is for VS Code's Local harness, which the docs mark deprecated.

Then ask your agent: "Call drama-studio start_here and walk me through making my first ad."

To pick up a newer version, run `uvx --refresh --from git+https://github.com/nickkosty/drama-studio drama-studio --version`
once, then restart your client.

## What you get

| Tool | What it does | Cost |
|---|---|---|
| `start_here` | Workflow + rules + which tool to call next (`stage=` for one stage) | free |
| `list_models` | Recommended models + prices, and how to use any other model id | free |
| `script_check` | Lint a script (talk runs, non-events, long lines, narration, ad-sounding hook, close, hard words) | free |
| `estimate` | Stop 1: takes, models, seconds, credits, re-roll room, review, total + `stop1_md` | free |
| `budget` | `status` / `approve` (needs `member_confirmed=true`) / `mark_failed` / `kie_credits` | free |
| `build_character_prompt` | Face lock -> full body -> 3-panel sheet prompts | free |
| `build_room_prompt` | Empty room master + derived angles | free |
| `build_video_prompt` | Take prompt from one script beat + character/room notes, model + duration + warnings | free |
| `make_image` | Reference still: `provider=kie` / `gemini` / `openai` / `manual` (prompt + steps for any image app) | paid (your key) / manual free |
| `kie_image` | Alias of `make_image provider=kie` | paid (your key) |
| `render_clip` | One video take on Kie, any model id, returns `task_id` | paid (your key) |
| `task_status` | Poll a Kie task, settle the ledger, return the result URL | free |
| `gemini_review` | Gemini watches your video (local path or URL): `breakdown` (shot map) or `review` (fix list) | paid (your key) |
| `caption_cues` | Script text + word timings -> 2-4 word caption cues | free |
| `words` | Word times per clip (faster-whisper when installed) or speech spans (ffmpeg silencedetect) | free |
| `frames` | PNG stills for your AI to look at: given times, every cut of a cut, or every in/out of an EDL | free |
| `cut` | Sync-safe cut from an `edl.json` (one ffmpeg graph, -14 LUFS) | free |
| `sync_check` | Lip-sync check of the cut: every clip must read 0.00 | free |
| `captions` | Burn caption cues at 1080 by 1920 | free |
| `review_pack` | Frame-by-frame contact sheets + reviewer checklist | free |
| `download` | Save a result URL to a local file before it expires | free |
| `local_kit` | The same edit kit as a standalone Python package for your shell | free |

**Prompts:** `start_here`, `write_script`, `stop1_approval`, `edit_video`, `video_prompt_rules`.
**Resources:** `drama://method`, `drama://guide/editing`, `drama://playbook`, `drama://rules/{concept-and-script,video-prompting,production}`,
`drama://templates/{script,facts,edl}`, `drama://examples/{script,facts}`, `drama://kit/recipes`,
`drama://kit/files`, `drama://kit/file/{name}`.

### Your AI edits the video
Editing works like a human editor's workflow: your AI watches and reads the takes and makes every creative call
(which take, every in/out point, every hold), writes `edit/edl.json` with a reason per cut, and checks its own work by
looking at frames. The tools do the precise parts: `words` (timing), `review_pack` and `frames` (images it opens),
`cut` (sync-safe), `sync_check`, `captions`. For effects the tools don't cover (speed ramps, inserts, overlays,
crossfades, punch-ins) it writes its own ffmpeg from `drama://kit/recipes`. Guide: `drama://guide/editing`, or the
`edit_video` prompt.

### Budget safety
One budget per ad, approved at Stop 1 (`budget action=approve member_confirmed=true`, only after you said yes to
the lines and the number). Paid tools default to `dry_run=true` and refuse without the key, without an approved
budget, over budget, or for a clip already rendered (unless `reroll=true`). Failed provider calls cost 0 in the ledger.

### Models are your choice
Every model parameter takes any model id your provider supports. The built-in price table covers the models that
work well today (`list_models`): `seedance-2.5` for people talking to each other, `wan-3.0` for inserts and the
to-camera close, `seedance-2-fast` for drafts, `nano-banana` / `nano-banana-edit` on Kie, the default Gemini and
OpenAI image models, and the Gemini review models. For anything else:

- `render_clip model=<any Kie video id> credits_per_second=<your price>`. Ids outside the table go to Kie as-is with
  a generic input (`prompt`, `duration`, `resolution`, `aspect_ratio`, `image_urls`, ...); add or override fields
  with `extra_input={...}` from the model's page on kie.ai.
- `estimate dialogue_model=<id> credits_per_second={"<id>": <price>}` (or tag a beat `[model:<id>]`).
- `make_image provider=kie model=<id> credits=<price>`, or `provider=gemini|openai model=<id> usd_per_image=<price>`.
- `gemini_review model=<id> credits=<credit equivalent>`.

Without a price an unknown model still dry-runs (with a "cost unknown" warning); live runs refuse until you pass one.

### Local files
Refs (`image_urls`, `audio_urls`, `video_urls`, `first_frame_url`) can be local file paths. At a live Kie call they
are uploaded to Kie's file host with your key (free, kept ~24 h). Gemini/OpenAI images are saved to
`<project_dir>/ads/<slug>/refs/<ref_id>.png` (pass `project_dir`) or `~/.drama-studio/files/<slug>/`, and also
uploaded to Kie's file host when `KIE_API_KEY` is set, so the result works straight away as a render reference.

## Run from a checkout
```bash
uv sync
uv run drama-studio --help
uv run python tests/stdio_test.py        # local stdio mode, zero paid calls
uv run python tests/e2e_test.py          # hosted mode, zero paid calls
```
`DRAMA_STUDIO_OFFLINE=1` makes every Kie/Gemini/OpenAI call and upload refuse (the tests use it).

## Optional: host it
`drama-studio serve` runs the same tools as a hosted server over streamable HTTP at `/mcp` for a group:
per-member bearer keys (stored as sha256 in `$DATA_DIR/studio.db`), provider keys per request in `X-Kie-Key` /
`X-Gemini-Key` / `X-OpenAI-Key` headers, media URL-in/URL-out (editing stays on members' machines via `local_kit`),
Gemini/OpenAI images served from `/files/<uuid>.png` for 48 h, and a usage log.

- Run: `PORT=8000 DATA_DIR=./data uv run drama-studio serve` (settings in `.env.example`).
- Members: `uv run drama-studio-admin add <name>` prints the key once; also `list`, `revoke <name>`, `usage [name]`.
- Deploy: the `Dockerfile` (python slim + ffmpeg) and `railway.json` work on Railway or any container host; mount a
  volume at `/data`, set `PUBLIC_BASE_URL=https://<your-domain>`, keep one replica.
- Members connect over HTTP with headers, e.g. Claude Code:
  `claude mcp add --transport http drama-studio https://<host>/mcp --header "Authorization: Bearer MEMBER_KEY" --header "X-Kie-Key: KIE_KEY" --header "X-Gemini-Key: GEMINI_KEY"`
  (Cursor / Hermes: `url` + `headers`).

## Prices
`src/drama_studio/engine/prices.py` holds the rates for the recommended models (lines marked `verify`). Verify at
https://kie.ai/pricing, https://ai.google.dev/gemini-api/docs/pricing and https://developers.openai.com/api/docs/pricing.

## Layout
```
src/drama_studio/
  __main__.py      entry point: `drama-studio` (stdio) / `drama-studio serve` (HTTP)
  server.py        MCP tools, prompts, resources; local mode (env keys, local files, edit tools) + hosted auth/routes
  db.py            SQLite: budgets, ledger, usage (+ member keys in hosted mode)
  admin.py         hosted member admin CLI
  builders.py      character / room / video prompt builders
  engine/          script lint, estimate, prices, caption cues, Kie + Gemini clients, images (Gemini/OpenAI stills)
  content/         method, editing guide, playbook, rules, templates, fictional example
  kit/             drama_kit edit kit (cut, sync, words/speech, frames, captions, review pack, upload/download) + ffmpeg recipes
  assets/pad-2s.mp4  neutral 2 s clip for the cheaper with-video billing rate
tests/stdio_test.py  local mode over the mcp stdio client
tests/e2e_test.py    hosted mode over streamable HTTP
```
