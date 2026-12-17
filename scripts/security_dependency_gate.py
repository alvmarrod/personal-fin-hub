#!/usr/bin/env python3
"""Fail the dependency security gate on high/critical OSV-Scanner findings.

Usage: security_dependency_gate.py <osv-scanner.json>

Prints a Markdown table suitable for $GITHUB_STEP_SUMMARY and exits 1 when any
advisory group has a CVSS severity >= 7.0. The scanner itself exits non-zero
whenever any vulnerability (even low) is present, so the workflow captures its
JSON output and uses this gate for the high/critical policy.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HIGH_CRITICAL_THRESHOLD = 7.0


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: security_dependency_gate.py <osv-scanner.json>", file=sys.stderr)
        return 2
    path = Path(sys.argv[1])
    if not path.is_file():
        print(f"OSV result file not found: {path}", file=sys.stderr)
        return 2

    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        print(f"Invalid OSV JSON: {exc}", file=sys.stderr)
        return 2

    rows: list[tuple[float, str, str, str, str]] = []
    for result in data.get("results", []):
        source = str(result.get("source", {}).get("path", ""))
        for package in result.get("packages", []):
            pkg = package.get("package", {})
            for group in package.get("groups", []):
                try:
                    severity = float(group.get("max_severity") or 0)
                except (TypeError, ValueError):
                    severity = 0.0
                if severity < HIGH_CRITICAL_THRESHOLD:
                    continue
                aliases = group.get("aliases") or group.get("ids") or []
                advisory = ", ".join(str(a) for a in aliases[:2])
                rows.append(
                    (
                        severity,
                        str(pkg.get("name", "")),
                        str(pkg.get("version", "")),
                        advisory,
                        Path(source).name or source,
                    )
                )

    if not rows:
        print("### High/critical dependencies\n\nNone found.")
        return 0

    rows.sort(key=lambda row: (-row[0], row[1], row[2]))
    print("### High/critical dependencies\n")
    print("| Severity | Package | Version | Advisory | Source |")
    print("|---|---|---|---|---|")
    for severity, name, version, advisory, source in rows:
        print(f"| {severity:.1f} | {name} | {version} | {advisory} | {source} |")
    print(f"\nFound {len(rows)} high/critical dependency advisory groups.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
