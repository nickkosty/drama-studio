"""Run the server: python -m drama_studio   (PORT env, default 8000; DATA_DIR env, default ./data)."""
import os


def main():
    import uvicorn
    from .server import build_app
    uvicorn.run(build_app(), host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", "8000")),
                proxy_headers=True, forwarded_allow_ips="*", log_level=os.environ.get("LOG_LEVEL", "info"))


if __name__ == "__main__":
    main()
