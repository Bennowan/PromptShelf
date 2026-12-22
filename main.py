#!/usr/bin/env python3
"""PromptShelf v2 entry point.

Usage:
    python3 main.py [--port 8765] [--no-browser]

No third-party dependencies. Data stays in ./model_sessions and ./tags.json.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from promptshelf.server import serve  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="PromptShelf v2")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PROMPTSHELF_PORT", "8765")))
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--root", default=None, help="Data directory (default: this repository)")
    args = parser.parse_args()
    serve(port=args.port, open_browser=not args.no_browser, root=args.root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
