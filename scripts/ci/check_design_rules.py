"""Checks the design rules on every frontend and admin file.

Every file must follow every rule. Files that are not converted yet are listed
in NOT_CONVERTED with the rules they still break. An entry that is no longer
needed also fails, so the list can only get shorter.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ("frontend/*.html", "frontend/src/**/*.ts", "frontend/src/**/*.css", "frontend/public/*.js", "admin/*.html")

# Scripts may have a real log out function. A page with one has its own sidebar.
PAGES_ONLY = {"copied-sidebar"}

# The only files that may hold raw colours.
COLOUR_FILES = {"frontend/src/styles/tokens.css", "frontend/public/tailwind-theme.js"}

RULES = {
    "raw-hex": re.compile(r"(?<![&\w])#(?:[0-9a-f]{8}|[0-9a-f]{6}|[0-9a-f]{3,4})\b", re.IGNORECASE),
    "copied-sidebar": re.compile(r"<(?:nav|aside)\b|toggleSidebar|function logout\b"),
    "emoji": re.compile("[\u231a-\u23ff\u2600-\u27bf\u2b00-\u2bff\ufe0f\U0001f000-\U0001faff]"),
    "outside-font": re.compile(
        r"fonts\.(?:googleapis|gstatic)\.com|use\.typekit|fonts\.bunny|kit\.fontawesome"
        r"|@import\s+(?:url\()?['\"]?(?:https?:)?//|url\(['\"]?(?:https?:)?//[^)]*\.(?:woff2?|ttf|otf)",
        re.IGNORECASE,
    ),
}

NOT_CONVERTED: dict[str, set[str]] = {
    "admin/dashboard.html": {"copied-sidebar", "emoji", "outside-font"},
    "admin/index.html": {"emoji", "outside-font"},
    "admin/logs.html": {"copied-sidebar", "emoji", "outside-font"},
    "frontend/analysis-board.html": {"emoji"},
    "frontend/auth.html": {"emoji"},
    "frontend/game-review.html": {"emoji"},
    "frontend/index.html": {"emoji"},
    "frontend/live-game.html": {"emoji"},
    "frontend/puzzles.html": {"emoji"},
    "frontend/room.html": {"emoji"},
    "frontend/sparring.html": {"emoji"},
    "frontend/src/pages/analysis.ts": {"emoji"},
    "frontend/src/pages/gameReview.ts": {"emoji"},
    "frontend/src/pages/puzzles.ts": {"emoji"},
    "frontend/src/pages/sparring.ts": {"emoji"},
}


def problems_in(text: str) -> dict[str, list[int]]:
    """Line numbers that break each rule."""
    found: dict[str, list[int]] = {}
    for number, line in enumerate(text.splitlines(), 1):
        for rule, pattern in RULES.items():
            if pattern.search(line):
                found.setdefault(rule, []).append(number)
    return found


def main() -> int:
    files = {path.relative_to(ROOT).as_posix(): path for glob in SOURCES for path in ROOT.glob(glob)}
    failures = [f"{name} is in NOT_CONVERTED but does not exist" for name in NOT_CONVERTED if name not in files]

    for name, path in sorted(files.items()):
        found = problems_in(path.read_text(encoding="utf-8"))
        if name in COLOUR_FILES:
            found.pop("raw-hex", None)
        if not name.endswith(".html"):
            found = {rule: lines for rule, lines in found.items() if rule not in PAGES_ONLY}
        allowed = NOT_CONVERTED.get(name, set())
        for rule, lines in found.items():
            if rule not in allowed:
                failures.append(f"{name}:{lines[0]} breaks {rule} (lines {', '.join(map(str, lines[:8]))})")
        for rule in sorted(allowed - set(found)):
            failures.append(f"{name} now follows {rule}: remove that from NOT_CONVERTED")

    for failure in failures:
        print(f"FAIL: {failure}")
    if failures:
        return 1
    converted = len(files) - len(NOT_CONVERTED)
    print(f"OK: {converted} files follow every rule, {len(NOT_CONVERTED)} are not converted yet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
