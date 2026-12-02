"""Brand packs: plug-and-play context for members who make ads for one brand.

A pack lives in src/drama_studio/packs/<id>/ (shipped in the wheel):
  pack.json       id, name, product, summary, version, photos [{file, shows}]
  FACTS.md        the product facts (drama://templates/facts format)
  STYLE.seed.md   pre-filled STYLE.md sections (merged into the member's STYLE.md: their answers win)
  RULES.md        brand do / don't + a `## Never say` list that script_check warns on
  photos/         real product photos (refs for every shot that shows the product)
The pack gives facts, offer, rules and photos; the story stays the member's own.
"""
import hashlib, json, pathlib, re, shutil

from . import style as style_mod

PACKS_DIR = pathlib.Path(__file__).resolve().parent.parent / "packs"
ID_RX = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
PHOTO_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}\.(?:jpe?g|png|webp)$")


def _dir(pid):
    pid = str(pid or "").strip().lower()
    d = PACKS_DIR / pid
    if not ID_RX.match(pid) or not (d / "pack.json").is_file():
        raise ValueError(f"unknown pack '{pid}' (packs: {', '.join(ids()) or 'none'}; list_packs shows them)")
    return d


def ids():
    if not PACKS_DIR.is_dir():
        return []
    return sorted(p.name for p in PACKS_DIR.iterdir() if (p / "pack.json").is_file() and ID_RX.match(p.name))


def meta(pid):
    return json.loads((_dir(pid) / "pack.json").read_text(encoding="utf-8"))


def list_packs():
    out = []
    for pid in ids():
        m = meta(pid)
        out.append({"id": m["id"], "name": m["name"], "product": m.get("product", ""), "summary": m["summary"],
                    "version": m.get("version", "")})
    return out


def texts(pid):
    d = _dir(pid)
    rd = lambda n: (d / n).read_text(encoding="utf-8") if (d / n).is_file() else ""  # noqa: E731
    return {"facts": rd("FACTS.md"), "style_seed": rd("STYLE.seed.md"), "rules": rd("RULES.md")}


def photos(pid):
    """Photos listed in pack.json that exist on disk: [{file, shows, path, labeled}], clean (unlabeled) ones first.
    labeled = text printed on the photo (e.g. a name label): fine to look at, never attach as a ref."""
    d = _dir(pid)
    out = []
    for p in meta(pid).get("photos", []):
        f = d / "photos" / p["file"]
        if PHOTO_RX.match(p["file"]) and f.is_file():
            out.append({"file": p["file"], "shows": p.get("shows", ""), "path": f, "labeled": bool(p.get("labeled"))})
    return sorted(out, key=lambda p: p["labeled"])


def photo_path(pid, name):
    """Public route helper: only files listed in pack.json, never anything else."""
    try:
        return next((p["path"] for p in photos(pid) if p["file"] == name), None)
    except ValueError:
        return None


# ---------------------------------------------------------------- RULES.md never-say list

def never_say(rules_text):
    """`## Never say` bullets -> [(label, compiled regex)]. A bullet's `pattern: \\`regex\\`` is what gets checked;
    without one the bullet text itself is matched as a phrase."""
    out, on = [], False
    for line in (rules_text or "").splitlines():
        h = re.match(r"^##\s+(.+?)\s*$", line)
        if h:
            on = h.group(1).strip().lower().startswith("never say")
            continue
        m = re.match(r"^\s*[-*]\s+(.*)$", line) if on else None
        if not m:
            continue
        body = m.group(1)
        pm = re.search(r"pattern:\s*`([^`]+)`", body, re.I)
        label = re.sub(r"\s*pattern:.*$", "", body, flags=re.I).strip().rstrip(".").strip()
        if pm:
            out.append((label, re.compile(pm.group(1), re.I)))
        elif label:
            out.append((label, re.compile(r"\b" + re.escape(label.strip('"\'')) + r"\b", re.I)))
    return out


def check_rules(script_text, pid):
    """WARN lines for spoken / VO / on-screen text that hits the pack's never-say list."""
    from .scriptfmt import parse_script
    rules = never_say(texts(pid)["rules"])
    _, beats = parse_script(script_text or "")
    warns = []
    for b in beats:
        for it in b["items"]:
            if it["kind"] not in ("say", "vo", "card"):
                continue
            for label, rx in rules:
                m = rx.search(it["text"])
                if m:
                    warns.append(f"PACK {pid}: never say {label.lower()} (\"{m.group(0)}\") in \"{it['raw']}\" "
                                 f"- cut it (RULES.md of the {pid} pack)")
    return warns


def active(style_text):
    """The pack recorded in STYLE.md (`- Brand pack: <id>`), if it exists; else ''."""
    pid = (style_mod.defaults(style_text or "").get("brand_pack") or "").strip().lower()
    return pid if pid in ids() else ""


# ---------------------------------------------------------------- STYLE.md merge

# One emptiness check for everything (summary, start_here, interview, use_pack): it lives in style.py.
section_empty = style_mod.section_empty
empty_sections = style_mod.empty_sections


def merge_style(existing, seed, pid):
    """Fill only the member's empty sections from the pack seed; keep every answer they already gave. Always records
    `- Brand pack: <id>` in Brand + product. Returns (text, filled sections, kept sections)."""
    cur = style_mod.parse(existing or style_mod.template())
    sd = style_mod.parse(seed or "")
    filled, kept = [], []
    for k, body in sd.items():
        if not body.strip():
            continue
        if section_empty(k, cur.get(k, "")):
            cur[k] = style_mod.strip_edit_hints(body)
            filled.append(k)
        else:
            kept.append(k)
    text = style_mod.update(style_mod.render(cur), {"brand_product": {"Brand pack": pid}})
    return text, filled, kept


def seed_sections(pid):
    """The pack's STYLE seed as {section key: body} ('<edit: ...>' hints removed), for 'confirm or change' questions."""
    try:
        out = {k: style_mod.strip_edit_hints(v) for k, v in style_mod.parse(texts(pid)["style_seed"]).items()}
        menu = meta(pid).get("angle_menu")
        if menu:
            out["_angle_menu"] = list(menu)   # angles are a menu: the member picks (questions_to_ask)
        return out
    except ValueError:
        return {}


# ---------------------------------------------------------------- local install into a project folder

def _same(a, b):
    return a.stat().st_size == b.stat().st_size and hashlib.sha1(a.read_bytes()).digest() == \
        hashlib.sha1(b.read_bytes()).digest()


def install_facts(pid, project_dir):
    """FACTS.md -> <project>/FACTS.md, or FACTS.pack.md when FACTS.md exists. Never overwrites a file."""
    d = pathlib.Path(project_dir)
    src = texts(pid)["facts"]
    for name in ("FACTS.md", "FACTS.pack.md") + tuple(f"FACTS.pack-{i}.md" for i in range(2, 20)):
        f = d / name
        if f.is_file() and f.read_text(encoding="utf-8") == src:
            return {"path": str(f), "written": False, "note": f"{name} already holds this pack's facts"}
        if not f.exists():
            f.write_text(src, encoding="utf-8")
            note = ("written" if name == "FACTS.md" else
                    "your FACTS.md was kept; the pack's facts are next to it: merge what you need into FACTS.md")
            return {"path": str(f), "written": True, "note": note}
    raise RuntimeError("too many FACTS.pack-*.md files: clean up the project folder")


def install_photos(pid, project_dir):
    """Photos -> <project>/refs/product/. Same file already there: skipped; a different file with the name: kept."""
    dest = pathlib.Path(project_dir) / "refs" / "product"
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    for p in photos(pid):
        f = dest / p["file"]
        if not f.exists():
            shutil.copyfile(p["path"], f)
            st = "copied"
        elif _same(f, p["path"]):
            st = "already there"
        else:
            st = "kept your own file with this name (not overwritten)"
        out.append({"file": p["file"], "shows": p["shows"], "path": str(f.resolve()), "status": st,
                    **({"labeled": True} if p["labeled"] else {})})
    return out
