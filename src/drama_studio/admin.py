"""Admin CLI (run on the server, e.g. `railway run` or `railway ssh`):

  python -m drama_studio.admin add <name>       create a member; prints the new key ONCE (only its sha256 is stored)
  python -m drama_studio.admin list             members, key hints, created/revoked
  python -m drama_studio.admin revoke <name>    revoke a member's key (their requests get 401)
  python -m drama_studio.admin usage [name]     calls per member + the most recent calls
"""
import argparse, json, sys
from . import db


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m drama_studio.admin", description="drama-studio member admin")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="add a member and print their key once")
    a.add_argument("name")
    sub.add_parser("list", help="list members")
    r = sub.add_parser("revoke", help="revoke a member's key")
    r.add_argument("name")
    u = sub.add_parser("usage", help="usage per member")
    u.add_argument("name", nargs="?")
    u.add_argument("--limit", type=int, default=30)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "add":
            key = db.add_member(args.name)
            print(f"member: {args.name}\nkey:    {key}\n(shown once; only its sha256 is stored. Send it to the member privately.)")
        elif args.cmd == "list":
            rows = db.list_members()
            if not rows:
                print("no members")
            for m in rows:
                state = f"REVOKED {m['revoked_at']}" if m["revoked_at"] else "active"
                print(f"{m['name']:32} {m['key_hint']:12} created {m['created_at']}  {state}")
        elif args.cmd == "revoke":
            db.revoke_member(args.name)
            print(f"revoked: {args.name}")
        elif args.cmd == "usage":
            print(json.dumps(db.usage(args.name, args.limit), indent=1))
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
