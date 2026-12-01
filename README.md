# drama-studio

A hosted MCP server that **teaches the drama-ad method** and gives members **production tools** so each member
builds their OWN AI drama-style video ads. It ships the method, generic rules, templates and one fictional worked
example. It does not ship anyone's winning scripts, hook rankings or private patterns.

- Remote MCP over **streamable HTTP** at `/mcp` (official `mcp` Python SDK 2.x, `MCPServer`).
- **Member keys**: every request needs `Authorization: Bearer <member key>`. Keys are stored only as sha256 in
  SQLite (`$DATA_DIR/studio.db`). Unknown or revoked key = HTTP 401.
- **Bring your own provider keys**: members send their own Kie and Gemini keys per request as `X-Kie-Key` /
  `X-Gemini-Key` headers. The server never stores, logs or echoes them and has no provider keys of its own.
- **Budget safety**: one budget per ad, approved at Stop 1 (`budget action=approve member_confirmed=true`). Paid tools
  default to `dry_run=true`, refuse without an approved budget, over budget, or for a clip already rendered (unless
  `reroll=true`). Ledger per member + ad in SQLite.
- **URL-in / URL-out**: the server never touches member files. Kie returns video URLs; tools that need media take
  public URLs. Editing (cut, lip-sync check, captions, review pack) runs on the member's machine with the **local
  kit** (`local_kit` tool / `drama://kit/*` resources), which their own agent installs and runs.
- **Usage log**: every tool call is logged (member, tool, time, ok/err, est credits, spent credits, dry run). No secrets.

## Tools (13)

| Tool | What it does | Cost |
|---|---|---|
| `start_here` | Workflow + rules + which tool to call next (`stage=` for one stage) | free |
| `script_check` | Lint a script (talk runs, non-events, long lines, narration, ad-sounding hook, close, hard words) | free |
| `estimate` | Stop 1: takes, models, seconds, credits, re-roll room, Gemini, total + `stop1_md` | free |
| `budget` | `status` / `approve` (needs `member_confirmed=true`) / `mark_failed` / `kie_credits` | free |
| `build_character_prompt` | Face lock -> full body -> 3-panel sheet prompts | free |
| `build_room_prompt` | Empty room master + derived angles | free |
| `build_video_prompt` | Take prompt from one script beat + character/room notes, model + duration + warnings | free |
| `kie_image` | Reference still via Kie (member key), `dry_run` default | paid (member) |
| `render_clip` | Video take via Kie Seedance / Wan (member key), `dry_run` default, returns `task_id` | paid (member) |
| `task_status` | Poll a Kie task, settle the ledger, return the result URL | free |
| `gemini_review` | Gemini watches a video URL: `breakdown` (shot map) or `review` (fix list) | paid (member) |
| `caption_cues` | Script text + word timings -> 2-4 word caption cues | free |
| `local_kit` | The member-side `drama_kit` package + exact ffmpeg recipes | free |

**Prompts:** `start_here`, `write_script`, `stop1_approval`, `video_prompt_rules`.
**Resources:** `drama://method`, `drama://playbook`, `drama://rules/{concept-and-script,video-prompting,production}`,
`drama://templates/{script,facts,edl}`, `drama://examples/{script,facts}`, `drama://kit/recipes`,
`drama://kit/files`, `drama://kit/file/{name}`.

## How a member connects

You get a member key from the admin. Your Kie key (https://kie.ai) and Gemini key (https://aistudio.google.com) are
your own; they go in your client config, never in chat. Free tools work without them.

**Claude Code**
```bash
claude mcp add --transport http drama-studio https://<host>/mcp \
  --header 'Authorization: Bearer <MEMBER_KEY>' \
  --header 'X-Kie-Key: <YOUR_KIE_KEY>' \
  --header 'X-Gemini-Key: <YOUR_GEMINI_KEY>'
```

**Cursor** (`~/.cursor/mcp.json` or `.cursor/mcp.json`)
```json
{
  "mcpServers": {
    "drama-studio": {
      "url": "https://<host>/mcp",
      "headers": {
        "Authorization": "Bearer <MEMBER_KEY>",
        "X-Kie-Key": "<YOUR_KIE_KEY>",
        "X-Gemini-Key": "<YOUR_GEMINI_KEY>"
      }
    }
  }
}
```

**Claude Desktop** (`claude_desktop_config.json`; uses the `mcp-remote` bridge because custom headers are needed)
```json
{
  "mcpServers": {
    "drama-studio": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "https://<host>/mcp",
               "--header", "Authorization:${DS_AUTH}",
               "--header", "X-Kie-Key:${KIE_KEY}",
               "--header", "X-Gemini-Key:${GEMINI_KEY}"],
      "env": {"DS_AUTH": "Bearer <MEMBER_KEY>", "KIE_KEY": "<YOUR_KIE_KEY>", "GEMINI_KEY": "<YOUR_GEMINI_KEY>"}
    }
  }
}
```

**Hermes** (`~/.hermes/config.yaml`)
```yaml
mcp_servers:
  drama-studio:
    url: "https://<host>/mcp"
    headers:
      Authorization: "Bearer <MEMBER_KEY>"
      X-Kie-Key: "<YOUR_KIE_KEY>"
      X-Gemini-Key: "<YOUR_GEMINI_KEY>"
```

Then ask your agent: "Call drama-studio start_here and walk me through making my first ad."

### The local kit (member side)
Call `local_kit`, write the returned files under `<project>/drama_kit/`, install ffmpeg (optional: `pip install
pillow faster-whisper`), then `python -m drama_kit --help`. Commands: `upload` (local file -> temporary Kie URL with
your `KIE_API_KEY` env), `download`, `cut` (sync-safe, one ffmpeg graph, -14 LUFS), `sync` (every clip must read
0.00), `words`, `cues`, `burn` (1080 by 1920 captions), `pack` (frame-by-frame review sheets + reviewer checklist).

## Admin

Run where the database lives (locally, or on Railway via `railway ssh` / `railway run`):
```bash
python -m drama_studio.admin add <name>      # prints the new key ONCE; only its sha256 is stored
python -m drama_studio.admin list
python -m drama_studio.admin revoke <name>   # their next request gets 401
python -m drama_studio.admin usage [name]    # calls, errors, est/spent credits, recent calls
```
Locally with uv: `uv run python -m drama_studio.admin add alice`.

## Run locally
```bash
uv sync
uv run python -m drama_studio            # PORT=8000, DATA_DIR=./data by default
uv run python tests/e2e_test.py          # full local test, zero paid calls
```
`DRAMA_STUDIO_OFFLINE=1` makes the Kie/Gemini clients refuse every network call (the test uses it).

## Deploy to Railway
1. Push this folder to a private GitHub repo (or use `railway up` from the folder).
2. Railway -> New Project -> Deploy from GitHub repo (or `railway init && railway up`). It builds the `Dockerfile`
   (python slim + ffmpeg); `railway.json` sets the start command and the `/health` healthcheck.
3. Add a **Volume** to the service mounted at `/data`.
4. Variables: `DATA_DIR=/data`. Optional: `PUBLIC_BASE_URL=https://<your-domain>`, `ALLOWED_HOSTS=<your-domain>`,
   `MAX_BUDGET_CREDITS`, `MAX_VIDEO_MB`, `GEMINI_MODEL` (see `.env.example`). Railway sets `PORT`. Do NOT add any
   Kie/Gemini keys: members bring their own.
5. Settings -> Networking -> Generate Domain. Check `https://<domain>/health`.
6. Create members: `railway ssh` then `python -m drama_studio.admin add <name>`; send each key privately.
7. Keep one replica (SQLite on a volume). Back up `/data/studio.db` occasionally.

## Prices
`src/drama_studio/engine/prices.py` holds the Kie video/image and Gemini rates used by `estimate` and the ledger.
Verify at https://kie.ai/pricing and https://ai.google.dev/gemini-api/docs/pricing and update when they change.

## Layout
```
src/drama_studio/
  server.py        MCP tools, prompts, resources, auth middleware, /health, /assets/pad-2s.mp4
  db.py            SQLite: members (sha256 keys), usage, budgets, ledger
  admin.py         admin CLI
  builders.py      character / room / video prompt builders
  engine/          script lint, estimate, prices, caption cues, Kie + Gemini clients (member keys only)
  content/         method, playbook, rules, templates, fictional example
  kit/             drama_kit (member-side edit kit) + ffmpeg recipes
  assets/pad-2s.mp4  neutral 2 s gray clip for the cheaper with-video billing rate
tests/e2e_test.py  end-to-end test over streamable HTTP
```
