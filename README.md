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

### Claude Code
```bash
claude mcp add drama-studio -e KIE_API_KEY=your-kie-key -e GEMINI_API_KEY=your-gemini-key \
  -- uvx --from git+https://github.com/nickkosty/drama-studio drama-studio
```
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
If Claude Desktop can't find `uvx`, put its full path in `command` (`which uvx` on macOS, `where uvx` on Windows).

### Cursor
`~/.cursor/mcp.json` (all projects) or `.cursor/mcp.json` (one project):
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
| `cut` | Sync-safe cut from an `edl.json` (one ffmpeg graph, -14 LUFS) | free |
| `sync_check` | Lip-sync check of the cut: every clip must read 0.00 | free |
| `captions` | Burn caption cues at 1080 by 1920 | free |
| `review_pack` | Frame-by-frame contact sheets + reviewer checklist | free |
| `download` | Save a result URL to a local file before it expires | free |
| `local_kit` | The same edit kit as a standalone Python package for your shell | free |

**Prompts:** `start_here`, `write_script`, `stop1_approval`, `video_prompt_rules`.
**Resources:** `drama://method`, `drama://playbook`, `drama://rules/{concept-and-script,video-prompting,production}`,
`drama://templates/{script,facts,edl}`, `drama://examples/{script,facts}`, `drama://kit/recipes`,
`drama://kit/files`, `drama://kit/file/{name}`.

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
  content/         method, playbook, rules, templates, fictional example
  kit/             drama_kit edit kit (cut, sync, captions, review pack, upload/download) + ffmpeg recipes
  assets/pad-2s.mp4  neutral 2 s clip for the cheaper with-video billing rate
tests/stdio_test.py  local mode over the mcp stdio client
tests/e2e_test.py    hosted mode over streamable HTTP
```
