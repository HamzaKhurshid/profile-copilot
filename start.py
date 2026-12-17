#!/usr/bin/env python3
"""Run the whole project from the repository root.

    python3 start.py              set up (first run), then start the API and the web page
    python3 start.py --build-only fetch and index GitHub again, without starting anything
    python3 start.py --reset      delete everything in backend/data/ (asks first)

This is a thin wrapper: all the work is done by backend/start.py, which can still be used on its own
(`cd backend && python3 start.py`) to run the API without the web page.
Uses only the Python standard library."""

import os
import sys
from pathlib import Path

BACKEND_START = Path(__file__).resolve().parent / "backend" / "start.py"


def main() -> int:
    args = sys.argv[1:]
    if any(a in args for a in ("-h", "--help")):
        print(__doc__)
        return 0
    if not any(a in args for a in ("--web", "--build-only", "--reset")):
        args.append("--web")  # from the root, start everything
    # Replace this process with backend/start.py, so Ctrl+C and `kill` reach it directly.
    os.execv(sys.executable, [sys.executable, str(BACKEND_START), *args])


if __name__ == "__main__":
    sys.exit(main())
