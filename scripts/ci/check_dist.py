"""Checks that the built frontend contains everything its pages need.

Fails unless frontend/dist has every HTML page listed in vite.config.ts, the
shared plain scripts that Vite does not bundle, and every local script or
stylesheet that the built pages refer to.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
DIST = FRONTEND / "dist"
REQUIRED_SCRIPTS = ("auth-session.js", "support.js", "tailwind-theme.js")


def main() -> int:
    config = (FRONTEND / "vite.config.ts").read_text(encoding="utf-8")
    pages = re.findall(r"resolve\(__dirname,\s*['\"]([^'\"]+\.html)['\"]\)", config)
    if not pages:
        print("FAIL: no HTML pages found in vite.config.ts")
        return 1

    missing = [name for name in (*pages, *REQUIRED_SCRIPTS) if not (DIST / name).is_file()]
    for page in pages:
        built = DIST / page
        if not built.is_file():
            continue
        html = built.read_text(encoding="utf-8")
        refs = re.findall(r"<script\b[^>]*\bsrc=[\"']([^\"']+)", html)
        refs += re.findall(r"<link\b[^>]*\bhref=[\"']([^\"']+\.css[^\"']*)", html)
        for ref in refs:
            if re.match(r"(?:[a-z]+:)?//|data:", ref):
                continue
            target = ref.split("?")[0].split("#")[0].lstrip("/")
            if not (DIST / target).is_file():
                missing.append(f"{target} (used by {page})")

    for name in missing:
        print(f"FAIL: missing from frontend/dist: {name}")
    if missing:
        return 1
    print(f"OK: {len(pages)} pages and {len(REQUIRED_SCRIPTS)} shared scripts are in frontend/dist")
    return 0


if __name__ == "__main__":
    sys.exit(main())
