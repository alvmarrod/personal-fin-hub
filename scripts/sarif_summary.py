#!/usr/bin/env python3
"""Render SARIF findings as a compact Markdown section for the PR security report.

Usage: sarif_summary.py <title> <file1> [file2 ...]

Never fails on a missing or invalid report; prints a note instead.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

MAX_FINDINGS = 40


def location(result: dict) -> str:
    try:
        loc = result["locations"][0]["physicalLocation"]
        uri = loc.get("artifactLocation", {}).get("uri", "")
        uri = uri.replace("file:///src/", "").replace("file:///repo/", "")
        line = loc.get("region", {}).get("startLine")
        return f"{uri}:{line}" if line else uri
    except (KeyError, IndexError, TypeError):
        return ""


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: sarif_summary.py <title> <file1> [file2 ...]", file=sys.stderr)
        return 2
    title = sys.argv[1]
    files = [Path(arg) for arg in sys.argv[2:]]
    print(f"### {title}\n")

    rendered = 0
    total = 0
    missing: list[str] = []
    for path in files:
        if not path.is_file():
            missing.append(path.name)
            continue
        try:
            data = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            missing.append(path.name)
            continue
        for run in data.get("runs", []):
            for result in run.get("results", []):
                total += 1
                if rendered >= MAX_FINDINGS:
                    continue
                rule = result.get("ruleId") or "finding"
                level = (result.get("level") or "warning").upper()
                message = (result.get("message") or {}).get("text", "").splitlines()[0][:240]
                where = location(result)
                print(f"- **{level}** `{rule}`" + (f" at `{where}`" if where else "") + (f" — {message}" if message else ""))
                rendered += 1

    if total == 0:
        print("No findings.")
    elif total > rendered:
        print(f"\n_+{total - rendered} more findings (see the workflow run / Security tab)._")
    if missing:
        print(f"\n_Report file not available: {', '.join(missing)}._")
    return 0


if __name__ == "__main__":
    sys.exit(main())
