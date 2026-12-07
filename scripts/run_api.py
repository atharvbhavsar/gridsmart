"""CLI entrypoint to launch the GridSmart FastAPI backend with Uvicorn."""

from __future__ import annotations

import argparse
import os
import sys

import uvicorn
from backend.config import load_api_settings

from gridsmart.exceptions import GridSmartError


def main(argv: list[str] | None = None) -> int:
    """Validate configuration and start Uvicorn ASGI server."""
    parser = argparse.ArgumentParser(description="Start GridSmart FastAPI backend server.")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Bind host address.")
    parser.add_argument("--port", type=int, default=8000, help="Bind port number.")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload in dev.")
    parser.add_argument("--config", type=str, default=None, help="Optional API YAML path.")
    args = parser.parse_args(argv)

    if args.config:
        os.environ["GRIDSMART_API_CONFIG"] = args.config

    try:
        load_api_settings(args.config)
    except GridSmartError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    uvicorn.run(
        "backend.app:create_app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        factory=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
