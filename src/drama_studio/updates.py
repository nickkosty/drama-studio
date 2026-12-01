"""Update check and "what's new" for start_here.

check(): reads the latest version from the public repo's pyproject.toml (3 s timeout), caches the answer for 6 h in the
data dir, never raises, and is skipped entirely when DRAMA_STUDIO_OFFLINE=1. Returns {installed, latest, how} only when
a newer version exists, else None.
"""
import json, os, pathlib, re, time, urllib.request

from . import __version__

URL = "https://raw.githubusercontent.com/nickkosty/drama-studio/main/pyproject.toml"
TIMEOUT_S = 3
CACHE_TTL_S = 6 * 3600
CACHE_FILE = "update_check.json"
CHANGELOG = pathlib.Path(__file__).resolve().parent / "content" / "CHANGELOG.md"
REFRESH_CMD = "uvx --refresh --from git+https://github.com/nickkosty/drama-studio drama-studio --version"
HOW_LOCAL = ("Restart Hermes (or your MCP app); it updates itself. If it still shows the old version, run once in a "
             f"terminal: {REFRESH_CMD} (Hermes: ~/.hermes/bin/{REFRESH_CMD}), then restart.")
HOW_HOSTED = "The host redeploys the server from the repo's main branch."


def _ver(s):
    """'0.4.1' -> (0, 4, 1); anything unparsable -> None."""
    m = re.match(r"\s*v?(\d+(?:\.\d+)*)", str(s or ""))
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def newer(latest, installed):
    a, b = _ver(latest), _ver(installed)
    if not a or not b:
        return False
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def parse_version(pyproject_text):
    m = re.search(r'(?m)^\s*version\s*=\s*["\']([^"\']+)["\']', pyproject_text or "")
    return m.group(1).strip() if m else None


def _fetch():
    req = urllib.request.Request(URL, headers={"User-Agent": f"drama-studio/{__version__}"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:  # noqa: S310 - fixed https URL
        return r.read(65536).decode("utf-8", "replace")


def latest_version(data_dir, fetch=None, now=None):
    """Latest version on main (cached 6 h in data_dir/update_check.json; a failed fetch is cached too so a member
    offline doesn't wait 3 s on every call). None when unknown."""
    now = time.time() if now is None else now
    cache = pathlib.Path(data_dir) / CACHE_FILE
    try:
        c = json.loads(cache.read_text())
        if 0 <= now - float(c.get("checked", 0)) < CACHE_TTL_S:
            return c.get("latest")
    except Exception:  # noqa: BLE001 - missing/corrupt cache = check again
        pass
    try:
        latest = parse_version((fetch or _fetch)())
    except Exception:  # noqa: BLE001 - network errors never reach the member
        latest = None
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"checked": now, "latest": latest}))
    except Exception:  # noqa: BLE001
        pass
    return latest


def check(data_dir, installed=None, local=True, fetch=None, now=None):
    """{installed, latest, how} when a newer version is on main, else None. Never raises."""
    try:
        if os.environ.get("DRAMA_STUDIO_OFFLINE") == "1":
            return None
        installed = installed or __version__
        latest = latest_version(data_dir, fetch=fetch, now=now)
        if latest and newer(latest, installed):
            return {"installed": installed, "latest": latest, "how": HOW_LOCAL if local else HOW_HOSTED}
    except Exception:  # noqa: BLE001
        pass
    return None


def whats_new(path=None):
    """One line from the newest CHANGELOG entry: 'v0.4.1: ...'. Empty string if the file is missing."""
    try:
        text = pathlib.Path(path or CHANGELOG).read_text(encoding="utf-8")
    except Exception:  # noqa: BLE001
        return ""
    m = re.search(r"(?m)^##\s+\[?v?([\d.]+)\]?[^\n]*\n(.*?)(?=^##\s|\Z)", text, re.S)
    if not m:
        return ""
    items = [re.sub(r"^\s*[-*]\s+", "", ln).strip() for ln in m.group(2).splitlines() if ln.strip()]
    return f"v{m.group(1)}: " + " ".join(i.rstrip(".") + "." for i in items)
