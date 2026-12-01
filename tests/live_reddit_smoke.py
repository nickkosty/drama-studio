"""OPTIONAL live smoke test of find_stories against Reddit's public JSON (free, no keys). Not part of CI: Reddit
blocks many cloud/VPN IPs (403) and rate-limits (429); then the tool must return its fallback (URLs for the agent's
own browser) instead of stories. Either outcome is a pass as long as nothing is invented.

  uv run python tests/live_reddit_smoke.py
"""
import json, os, sys, tempfile

os.environ.pop("DRAMA_STUDIO_OFFLINE", None)
from drama_studio.engine import stories  # noqa: E402

r = stories.find("gift, inheritance, wedding", min_score=100, limit=5, timeframe="year",
                 cache_base=tempfile.mkdtemp(prefix="ds-live-"), use_cache=False)
if r.get("blocked"):
    print("LIVE RESULT: blocked ->", r["reason"])
    print("fallback json_urls:", json.dumps(r["fallback"]["json_urls"], indent=1))
    ok = r["stories"] == [] and r["fallback"]["json_urls"]
else:
    print(f"LIVE RESULT: fetched {r['fetched']} posts, {r['count']} ranked")
    for s in r["stories"]:
        print(f"- [{s['drama_score']}] r/{s['sub']} {s['score']}^ {s['comments']}c {s['title'][:80]}\n  {s['url']}\n"
              f"  engines: {s['engines']}  why: {s['why_it_fits'][:120]}")
    ok = r["count"] > 0 and all(s["url"].startswith("https://www.reddit.com/") for s in r["stories"])
print("SMOKE", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
