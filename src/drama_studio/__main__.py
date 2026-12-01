"""drama-studio entry point.

  drama-studio            local MCP server over stdio (default; what MCP clients launch)
  drama-studio serve      hosted MCP server over streamable HTTP at /mcp (member keys; PORT, HOST, DATA_DIR env)
  drama-studio --version
"""
import argparse, os, sys

from . import __version__

EPILOG = """local mode (default):
  Provider keys: run `drama-studio setup` once (hidden prompt, saved to ~/.drama-studio/keys.env). Env vars
  KIE_API_KEY / OPENAI_API_KEY also work. Free tools work without any keys.
  Data (budgets, ledger, images): ~/.drama-studio (override with DRAMA_STUDIO_HOME).
  The edit tools (cut, sync_check, captions, review_pack) need ffmpeg on PATH.

install:
  uvx --refresh-package drama-studio --from git+https://github.com/nickkosty/drama-studio drama-studio
"""


def serve():
    import uvicorn
    from .server import build_app
    uvicorn.run(build_app(), host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", "8000")),
                proxy_headers=True, forwarded_allow_ips="*", log_level=os.environ.get("LOG_LEVEL", "info"))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="drama-studio", description="Drama Studio MCP server: learn and produce AI "
                                 "drama-style video ads with your own provider keys.", epilog=EPILOG,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"drama-studio {__version__}")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("stdio", help="local MCP server over stdio (the default)")
    sub.add_parser("setup", help="save your provider keys once (hidden prompt)")
    sub.add_parser("keys", help="show which provider keys are set")
    sub.add_parser("serve", help="hosted MCP server over streamable HTTP at /mcp (member keys, see README)")
    a = ap.parse_args(argv)
    if a.cmd == "setup":
        from .keys import setup
        return setup()
    if a.cmd == "keys":
        from .keys import status_line, path
        print(status_line(), f"({path()})")
        return 0
    if a.cmd == "serve":
        serve()
    else:
        from .server import run_stdio
        run_stdio()
    return 0


if __name__ == "__main__":
    sys.exit(main())
