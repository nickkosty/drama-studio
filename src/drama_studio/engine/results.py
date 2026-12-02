"""Results import: pasted tables / CSV / JSON from any ad or creator platform -> per-ad metrics, ranks, links.

Columns are mapped flexibly (ad name, spend, impressions, clicks, CTR, orders/purchases, GMV/revenue, ROAS, views,
earnings, date). Rows for the same ad are summed. Rows are linked to ads made in drama-studio by slug/title fuzzy
match. No login automation: the member opens their dashboard and pastes or exports the table.
"""
import csv, datetime, difflib, io, json, re

FIELDS = {   # field: header aliases (lowercase, punctuation-free), most specific first
    "ad": ["ad name", "ad", "creative name", "creative", "video name", "video title", "video", "post", "title",
           "content", "name", "campaign name", "campaign"],
    "spend": ["amount spent usd", "amount spent", "spend usd", "spend", "cost", "ad spend", "total spend"],
    "impressions": ["impressions", "impr", "imps"],
    "views": ["video views", "views", "plays", "video plays", "3 second video plays"],
    "clicks": ["link clicks", "clicks all", "clicks", "outbound clicks", "product clicks"],
    "ctr": ["ctr link clickthrough rate", "ctr all", "ctr", "click through rate", "clickthrough rate"],
    "orders": ["purchases", "orders", "sales count", "conversions", "items sold", "units sold", "results"],
    "revenue": ["purchases conversion value", "purchase conversion value", "conversion value", "gmv", "revenue",
                "gross revenue", "sales", "total sales", "website purchases conversion value"],
    "roas": ["purchase roas return on ad spend", "purchase roas", "roas", "return on ad spend"],
    "earnings": ["earnings", "commission", "payout", "creator earnings", "est commission", "estimated commission"],
    "date": ["date", "reporting starts", "day", "date range", "posted", "post date", "start date", "published"],
}
NUMERIC = ("spend", "impressions", "views", "clicks", "ctr", "orders", "revenue", "roas", "earnings")


def _key(h):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(h or "").lower())).strip()


def map_columns(headers):
    """{field: header} using exact alias matches first, then 'alias contained in header'."""
    keys = {h: _key(h) for h in headers}
    out, used = {}, set()
    for exact in (True, False):
        for f, aliases in FIELDS.items():
            if f in out:
                continue
            for a in aliases:
                hit = next((h for h, k in keys.items() if h not in used and (k == a if exact else (
                    re.search(rf"\b{re.escape(a)}\b", k) and not (f == "ad" and re.search(r"\bid\b", k))))), None)
                if hit:
                    out[f] = hit
                    used.add(hit)
                    break
    return out


def num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().lower().replace(",", "").replace("$", "").replace("€", "").replace("£", "").replace("usd", "")
    s = s.replace("x", "") if re.fullmatch(r"[\d.]+x", s) else s
    if s in ("", "-", "--", "—", "n/a", "na", "none", "null"):
        return None
    mult = 1.0
    if s.endswith("%"):
        s = s[:-1]
    if s and s[-1] in "km" and re.fullmatch(r"[\d.]+[km]", s):
        mult, s = (1e3 if s[-1] == "k" else 1e6), s[:-1]
    try:
        return float(s) * mult
    except ValueError:
        return None


def parse_table(text):
    """CSV / TSV / markdown table / JSON list -> (headers, rows as dicts)."""
    if isinstance(text, list):
        rows = [r for r in text if isinstance(r, dict)]
        return (list(rows[0].keys()) if rows else []), rows
    s = str(text or "").strip()
    if not s:
        raise ValueError("pasted is empty: paste the table (CSV, tab-separated, markdown) or JSON rows")
    if s[0] in "[{":
        d = json.loads(s)
        if isinstance(d, dict):
            d = d.get("rows") or d.get("data") or d.get("results") or [d]
        return parse_table(d)
    lines = [x for x in s.splitlines() if x.strip()]
    if lines and lines[0].lstrip().startswith("|"):
        cells = [[c.strip() for c in x.strip().strip("|").split("|")] for x in lines
                 if not re.fullmatch(r"\s*\|?[\s:|-]+\|?\s*", x)]
        heads = cells[0]
        return heads, [dict(zip(heads, r)) for r in cells[1:]]
    sample = "\n".join(lines[:5])
    delim = "\t" if sample.count("\t") >= sample.count(",") and "\t" in sample else (
        ";" if sample.count(";") > sample.count(",") else ",")
    rd = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delim)
    rows = [r for r in rd]
    return list(rd.fieldnames or []), rows


def _norm_name(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(s or "").lower())).strip()


def match(name, candidates, threshold=0.6):
    """Fuzzy link a results row to a drama-studio ad. candidates: [{slug, title, ...}] -> (cand, ratio) or (None, 0)."""
    n = _norm_name(name)
    if not n:
        return None, 0.0
    best, br = None, 0.0
    for c in candidates:
        for key in (c.get("slug"), c.get("title"), c.get("id")):
            k = _norm_name(key)
            if not k:
                continue
            r = difflib.SequenceMatcher(None, n, k).ratio()
            if len(k) >= 4 and (k in n or n in k):
                r = max(r, 0.9)
            if r > br:
                best, br = c, r
    return (best, round(br, 2)) if br >= threshold else (None, round(br, 2))


def import_rows(text, source="", candidates=(), target_roas=1.5, column_map=None):
    heads, rows = parse_table(text)
    cols = map_columns(heads)
    for f, h in (column_map or {}).items():
        if f not in FIELDS:
            raise ValueError(f"column_map: unknown field '{f}' (fields: {', '.join(FIELDS)})")
        if h not in heads:
            raise ValueError(f"column_map: no column '{h}' in the table ({heads[:12]})")
        cols = {k: v for k, v in cols.items() if v != h}
        cols[f] = h
    if "ad" not in cols:
        raise ValueError(f"no ad name column found in {heads[:12]}: rename the column with the ad/video name to "
                         "'Ad name' (or pass column_map={'ad': '<your header>'})")
    return _build(rows, cols, heads, source, candidates, target_roas)


def _build(rows, cols, heads, source, candidates, target_roas):
    agg, order = {}, []
    skipped = 0
    for r in rows:
        name = str(r.get(cols["ad"]) or "").strip()
        if not name or _norm_name(name) in ("total", "totals", "results", "grand total"):
            skipped += 1
            continue
        a = agg.get(name)
        if a is None:
            a = agg[name] = {"ad": name, "rows": 0, "dates": [], **{f: None for f in NUMERIC}, "_ctr": [], "_roas": []}
            order.append(name)
        a["rows"] += 1
        for f in NUMERIC:
            if f not in cols:
                continue
            v = num(r.get(cols[f]))
            if v is None:
                continue
            if f == "ctr":
                a["_ctr"].append(v)
            elif f == "roas":
                a["_roas"].append(v)
            else:
                a[f] = (a[f] or 0) + v
        if "date" in cols and str(r.get(cols["date"]) or "").strip():
            a["dates"].append(str(r.get(cols["date"])).strip())
    ads = []
    for name in order:
        a = agg[name]
        m = {"ad": name, "rows": a["rows"]}
        for f in ("spend", "impressions", "views", "clicks", "orders", "revenue", "earnings"):
            if a[f] is not None:
                m[f] = round(a[f], 2)
        imp = a["impressions"] or None
        if a["clicks"] is not None and imp:
            m["ctr_pct"] = round(100 * a["clicks"] / imp, 2)
        elif a["_ctr"]:
            m["ctr_pct"] = round(sum(a["_ctr"]) / len(a["_ctr"]), 2)
        if a["spend"]:
            if a["revenue"] is not None:
                m["roas"] = round(a["revenue"] / a["spend"], 2)
            elif a["_roas"]:
                m["roas"] = round(sum(a["_roas"]) / len(a["_roas"]), 2)
            if a["orders"]:
                m["cpa"] = round(a["spend"] / a["orders"], 2)
            if a["clicks"]:
                m["cpc"] = round(a["spend"] / a["clicks"], 2)
            if imp:
                m["cpm"] = round(1000 * a["spend"] / imp, 2)
        elif a["_roas"]:
            m["roas"] = round(sum(a["_roas"]) / len(a["_roas"]), 2)
        if a["orders"] and a["revenue"]:
            m["aov"] = round(a["revenue"] / a["orders"], 2)
        reach = a["views"] or a["impressions"]
        if reach and a["revenue"]:
            m["revenue_per_1k_views"] = round(1000 * a["revenue"] / reach, 2)
        if a["dates"]:
            m["dates"] = sorted(set(a["dates"]))[:1] + (sorted(set(a["dates"]))[-1:] if len(set(a["dates"])) > 1 else [])
        c, ratio = match(name, candidates)
        if c:
            m["linked"] = {"slug": c.get("slug"), "title": c.get("title"), "kind": c.get("kind", "ad"),
                           "match": ratio}
        ads.append(m)
    metric = next((k for k in ("roas", "revenue", "orders", "earnings", "views") if any(k in a for a in ads)), None)
    if metric:
        ads.sort(key=lambda a: -(a.get(metric) or 0))
    for i, a in enumerate(ads, 1):
        a["rank"] = i
    n = len(ads)
    for a in ads:
        if metric == "roas" and "roas" in a:
            a["verdict"] = "worked" if a["roas"] >= target_roas else "failed"
            a["verdict_why"] = f"ROAS {a['roas']} vs target {target_roas}"
        elif metric and n >= 3:
            third = max(1, n // 3)
            a["verdict"] = "worked" if a["rank"] <= third else "failed" if a["rank"] > n - third else "middle"
            a["verdict_why"] = f"rank {a['rank']} of {n} by {metric}"
        else:
            a["verdict"] = "unknown"
            a["verdict_why"] = "not enough rows to compare"
    return {"source": source or "pasted", "imported": datetime.date.today().isoformat(), "columns": cols,
            "unmapped_headers": [h for h in heads if h not in cols.values()], "rank_by": metric, "ads": ads,
            "rows_in": len(rows), "rows_skipped": skipped}


def summary_line(a, metric):
    bits = []
    for k, lab in (("spend", "spend $"), ("revenue", "revenue $"), ("roas", "ROAS "), ("orders", "orders "),
                   ("ctr_pct", "CTR %"), ("views", "views "), ("earnings", "earned $")):
        if a.get(k) is not None:
            v = a[k]
            bits.append(f"{lab}{v:g}" if isinstance(v, (int, float)) else f"{lab}{v}")
    return ", ".join(bits) + (f" (rank {a['rank']} by {metric})" if metric else "")


def merge(prev, new):
    """Keep earlier imports (by source + date) and add this one; the latest import per source wins in `latest`."""
    imports = [x for x in (prev or {}).get("imports", []) if not (x.get("source") == new["source"]
                                                                  and x.get("imported") == new["imported"])]
    imports.append(new)
    return {"imports": imports, "latest": new}
