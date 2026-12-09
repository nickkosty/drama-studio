"""Local provider keys: saved once with `drama-studio setup` (hidden prompt) to ~/.drama-studio/keys.env (chmod 600).

Env vars (KIE_API_KEY, OPENAI_API_KEY, SCRAPECREATORS_API_KEY, ELEVENLABS_API_KEY, HIGGSFIELD_API_KEY) still work and win
over the file.
Keys are read fresh on every call, so a key added later works without restarting the MCP client.
"""
import getpass, os, pathlib

NAMES = {"kie": "KIE_API_KEY", "openai": "OPENAI_API_KEY", "scrapecreators": "SCRAPECREATORS_API_KEY",
         "elevenlabs": "ELEVENLABS_API_KEY", "higgsfield": "HIGGSFIELD_API_KEY"}
LABELS = {"kie": "Kie.ai (renders, Kie images)  https://kie.ai/api-key",
          "openai": "OpenAI (optional, OpenAI images)  https://platform.openai.com/api-keys",
          "scrapecreators": ("ScrapeCreators (optional, cheap: competitor ads from the Meta Ad Library, ~1 credit per "
                             "30 ads; free path = paste Ad Library links)  https://scrapecreators.com"),
          "elevenlabs": ("ElevenLabs (optional: cloned-voice narration + fixing a close's voice; needs a paid plan, "
                         "Starter or higher, and a key with Voices read+write, Text to Speech and Speech to Speech "
                         "permissions; the default VO take needs no extra account)  "
                         "https://elevenlabs.io/app/settings/api-keys"),
          "higgsfield": ("Higgsfield (optional: Soul makes the most real-looking FACE stills; used for face locks and "
                         "their story-state variants when set; billed on your Higgsfield account). Paste KEY_ID:KEY_SECRET "
                         "(both parts, joined by a colon)  https://console.higgsfield.ai")}
ALIASES = {"scrapecreators": ("SCRAPE_CREATORS_API_KEY",), "elevenlabs": ("XI_API_KEY",)}   # other spellings people already have in their env
SETUP_CMD = "uvx --from git+https://github.com/nickkosty/drama-studio drama-studio setup"


def path() -> pathlib.Path:
    home = pathlib.Path(os.environ.get("DRAMA_STUDIO_HOME", "").strip() or "~/.drama-studio").expanduser()
    return home / "keys.env"


def _file() -> dict:
    p = path()
    out = {}
    if p.is_file():
        for line in p.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"')
    return out


def get(prov: str) -> str:
    name = NAMES[prov]
    v = os.environ.get(name, "").strip()
    for alt in ALIASES.get(prov, ()):
        v = v or os.environ.get(alt, "").strip()
    return (v or _file().get(name, "")).strip()


def save(values: dict) -> pathlib.Path:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    cur = _file()
    cur.update({k: v for k, v in values.items() if v})
    tmp = p.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("# drama-studio provider keys (edit with: drama-studio setup)\n")
        for k in NAMES.values():
            if cur.get(k):
                f.write(f"{k}={cur[k]}\n")
    os.replace(tmp, p)
    os.chmod(p, 0o600)
    return p


def setup() -> int:
    print("drama-studio setup: paste each key (input is hidden). Press Enter to skip or keep the current one.\n")
    vals = {}
    for prov, name in NAMES.items():
        have = "saved" if get(prov) else "not set"
        try:
            v = getpass.getpass(f"{LABELS[prov]}\n  {name} [{have}]: ").strip()
        except EOFError:   # no more input (piped setup): keep the rest as they are
            break
        if v:
            vals[name] = v
    p = save(vals)
    print(f"\nSaved to {p} (only you can read it). " + status_line())
    print("No restart needed: your AI picks the keys up on its next paid step.")
    return 0


def status_line() -> str:
    return "Keys: " + ", ".join(f"{prov} {'set' if get(prov) else 'missing'}" for prov in NAMES)
