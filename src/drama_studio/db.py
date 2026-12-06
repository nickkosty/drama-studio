"""SQLite store at <data dir>/studio.db (hosted: $DATA_DIR, default ./data; local stdio mode: $DRAMA_STUDIO_HOME,
default ~/.drama-studio, single member "local"): member keys (sha256 only), usage log, per-member per-ad budgets + ledger.

Never stores Kie/OpenAI keys. Ledger status: reserved (task submitted, not settled) and billed count as spent;
failed counts 0 (Kie doesn't bill failed tasks). OpenAI images are recorded in credit-equivalents so one
number covers the whole ad.
"""
import datetime, hashlib, json, os, pathlib, re, secrets, sqlite3, threading, uuid

SPENT = ("reserved", "billed")
_LOCK = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, key_hash TEXT UNIQUE NOT NULL, key_hint TEXT,
  created_at TEXT NOT NULL, revoked_at TEXT);
CREATE TABLE IF NOT EXISTS usage (
  id INTEGER PRIMARY KEY, member TEXT NOT NULL, tool TEXT NOT NULL, at TEXT NOT NULL, ok INTEGER NOT NULL,
  est_credits INTEGER NOT NULL DEFAULT 0, spent_credits INTEGER NOT NULL DEFAULT 0, dry_run INTEGER NOT NULL DEFAULT 0,
  error TEXT);
CREATE INDEX IF NOT EXISTS usage_member ON usage(member, at);
CREATE TABLE IF NOT EXISTS budgets (
  member TEXT NOT NULL, slug TEXT NOT NULL, approved_credits INTEGER NOT NULL, approved_at TEXT NOT NULL,
  PRIMARY KEY (member, slug));
CREATE TABLE IF NOT EXISTS budget_history (
  id INTEGER PRIMARY KEY, member TEXT NOT NULL, slug TEXT NOT NULL, at TEXT NOT NULL,
  from_credits INTEGER, to_credits INTEGER, note TEXT);
CREATE TABLE IF NOT EXISTS ledger (
  id TEXT PRIMARY KEY, member TEXT NOT NULL, slug TEXT NOT NULL, kind TEXT NOT NULL, clip TEXT, model TEXT,
  credits INTEGER NOT NULL, status TEXT NOT NULL, task_id TEXT, result_url TEXT, error TEXT, extra TEXT,
  at TEXT NOT NULL, updated_at TEXT);
CREATE INDEX IF NOT EXISTS ledger_ad ON ledger(member, slug);
"""


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def slugify(s):
    s = re.sub(r"[^a-z0-9]+", "-", str(s or "").lower()).strip("-")
    return s[:60] or "ad"


_HOME = [None]   # set by use_local_home() in local stdio mode


def local_home():
    return pathlib.Path(os.environ.get("DRAMA_STUDIO_HOME", "").strip() or "~/.drama-studio").expanduser()


def use_local_home():
    _HOME[0] = local_home()
    return data_dir()


def data_dir():
    d = _HOME[0] or pathlib.Path(os.environ.get("DATA_DIR", "./data")).expanduser()
    d.mkdir(parents=True, exist_ok=True)
    return d


def connect():
    c = sqlite3.connect(str(data_dir() / "studio.db"), timeout=30, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript(SCHEMA)
    if "provider" not in {r[1] for r in c.execute("PRAGMA table_info(usage)")}:
        try:
            c.execute("ALTER TABLE usage ADD COLUMN provider TEXT")  # migrate older databases
            c.commit()
        except sqlite3.OperationalError:  # another connection added it first
            pass
    return c


def _q(sql, args=(), one=False, write=False):
    with _LOCK:
        c = connect()
        try:
            cur = c.execute(sql, args)
            rows = [dict(r) for r in cur.fetchall()]
            if write:
                c.commit()
            return (rows[0] if rows else None) if one else rows
        finally:
            c.close()


def hash_key(key):
    return hashlib.sha256(key.strip().encode()).hexdigest()


# ---------------------------------------------------------------- members

def add_member(name):
    name = name.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.@-]{1,64}", name):
        raise ValueError("name: 1-64 chars of letters, digits, _ . @ -")
    if _q("SELECT 1 FROM members WHERE name=?", (name,), one=True):
        raise ValueError(f"member '{name}' already exists (revoke it first to issue a new key)")
    key = "ds_" + secrets.token_urlsafe(32)
    _q("INSERT INTO members(name, key_hash, key_hint, created_at) VALUES (?,?,?,?)",
       (name, hash_key(key), key[:7] + "...", now()), write=True)
    return key


def revoke_member(name):
    rows = _q("SELECT id FROM members WHERE name=? AND revoked_at IS NULL", (name,))
    if not rows:
        raise ValueError(f"no active member '{name}'")
    # rename so the name can be reused with a fresh key later; history stays in usage/ledger by name
    _q("UPDATE members SET revoked_at=?, name=? WHERE id=?", (now(), f"{name}#revoked-{rows[0]['id']}", rows[0]["id"]),
       write=True)
    return True


def list_members():
    return _q("SELECT name, key_hint, created_at, revoked_at FROM members ORDER BY id")


def member_for_key(key):
    if not key:
        return None
    r = _q("SELECT name FROM members WHERE key_hash=? AND revoked_at IS NULL", (hash_key(key),), one=True)
    return r["name"] if r else None


# ---------------------------------------------------------------- usage

def log_usage(member, tool, ok, est_credits=0, spent_credits=0, dry_run=False, error=None, provider=None):
    """est_credits: what the call costs or would cost (dry runs and refusals too); spent_credits: actually reserved.
    provider: kie | openai | manual for image calls (None otherwise)."""
    _q("INSERT INTO usage(member, tool, at, ok, est_credits, spent_credits, dry_run, error, provider) "
       "VALUES (?,?,?,?,?,?,?,?,?)",
       (member, tool, now(), 1 if ok else 0, int(est_credits or 0), int(spent_credits or 0), 1 if dry_run else 0,
        (error or "")[:300] or None, provider), write=True)


def usage(member=None, limit=50):
    where, args = ("WHERE member=?", (member,)) if member else ("", ())
    summary = _q(f"SELECT member, COUNT(*) calls, SUM(ok) ok, SUM(1-ok) errors, SUM(est_credits) est_credits, "
                 f"SUM(spent_credits) spent_credits, MAX(at) last_at FROM usage {where} GROUP BY member ORDER BY member", args)
    recent = _q(f"SELECT member, tool, provider, at, ok, est_credits, spent_credits, dry_run, error FROM usage {where} ORDER BY id DESC LIMIT ?",
                args + (limit,))
    return {"summary": summary, "recent": recent}


# ---------------------------------------------------------------- budget ledger

def budget_status(member, slug=None):
    def one(s):
        b = _q("SELECT approved_credits, approved_at FROM budgets WHERE member=? AND slug=?", (member, s), one=True)
        ents = _q("SELECT * FROM ledger WHERE member=? AND slug=? ORDER BY at", (member, s))
        approved = b["approved_credits"] if b else 0
        spent = sum(e["credits"] for e in ents if e["status"] in SPENT)
        return {"slug": s, "approved_credits": approved, "approved": approved > 0, "spent_credits": spent,
                "left_credits": approved - spent, "billed": sum(1 for e in ents if e["status"] == "billed"),
                "pending": [{k: e[k] for k in ("id", "kind", "clip", "model", "credits", "task_id", "at")}
                            for e in ents if e["status"] == "reserved"]}
    if slug:
        return one(slugify(slug))
    slugs = {r["slug"] for r in _q("SELECT slug FROM budgets WHERE member=?", (member,))}
    slugs |= {r["slug"] for r in _q("SELECT DISTINCT slug FROM ledger WHERE member=?", (member,))}
    return {"ads": [one(s) for s in sorted(slugs)]}


def approve(member, slug, credits, note=""):
    credits, slug = int(credits), slugify(slug)
    if credits <= 0:
        raise ValueError("credits must be > 0")
    cap = int(os.environ.get("MAX_BUDGET_CREDITS", "20000"))
    if credits > cap:
        raise ValueError(f"credits over the server cap of {cap} per ad")
    old = _q("SELECT approved_credits FROM budgets WHERE member=? AND slug=?", (member, slug), one=True)
    _q("INSERT INTO budget_history(member, slug, at, from_credits, to_credits, note) VALUES (?,?,?,?,?,?)",
       (member, slug, now(), old["approved_credits"] if old else 0, credits, note[:300]), write=True)
    _q("INSERT INTO budgets(member, slug, approved_credits, approved_at) VALUES (?,?,?,?) "
       "ON CONFLICT(member, slug) DO UPDATE SET approved_credits=excluded.approved_credits, approved_at=excluded.approved_at",
       (member, slug, credits, now()), write=True)
    return budget_status(member, slug)


def check(member, slug, cost):
    """(ok, reason). Paid steps run only inside an approved budget."""
    st = budget_status(member, slug)
    if not st["approved"]:
        return False, (f"no approved budget for ad '{slugify(slug)}': run estimate, show the member every spoken line "
                       f"+ the budget, get their yes, then budget action=approve member_confirmed=true")
    if cost > st["left_credits"]:
        return False, (f"over budget: this step costs ~{cost} credits, {st['left_credits']} left of "
                       f"{st['approved_credits']}. Stop and ask the member to raise the budget.")
    return True, "ok"


def reserve(member, slug, kind, credits, clip=None, model=None, extra=None):
    eid = uuid.uuid4().hex[:10]
    _q("INSERT INTO ledger(id, member, slug, kind, clip, model, credits, status, extra, at) VALUES (?,?,?,?,?,?,?,?,?,?)",
       (eid, member, slugify(slug), kind, clip, model, int(credits), "reserved", json.dumps(extra or {}), now()), write=True)
    return eid


def update(member, entry_id, **fields):
    allowed = {"status", "credits", "task_id", "result_url", "error", "model", "extra"}
    sets = {k: v for k, v in fields.items() if k in allowed}
    if isinstance(sets.get("extra"), dict):   # merged into what reserve() stored, kept as JSON
        old = _q("SELECT extra FROM ledger WHERE id=? AND member=?", (entry_id, member), one=True)
        try:
            base = json.loads((old or {}).get("extra") or "{}")
        except ValueError:
            base = {}
        sets["extra"] = json.dumps({**base, **sets["extra"]})
    if not sets:
        raise ValueError("nothing to update")
    cols = ", ".join(f"{k}=?" for k in sets) + ", updated_at=?"
    _q(f"UPDATE ledger SET {cols} WHERE id=? AND member=?", (*sets.values(), now(), entry_id, member), write=True)
    e = _q("SELECT * FROM ledger WHERE id=? AND member=?", (entry_id, member), one=True)
    if not e:
        raise KeyError(f"no ledger entry {entry_id}")
    return e


def find(member, slug, clip, statuses=SPENT):
    rows = _q("SELECT * FROM ledger WHERE member=? AND slug=? AND clip=? ORDER BY at", (member, slugify(slug), clip))
    return [r for r in rows if r["status"] in statuses]


def entry_by_task(member, task_id):
    return _q("SELECT * FROM ledger WHERE member=? AND task_id=?", (member, task_id), one=True)
