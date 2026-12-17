#!/usr/bin/env python3
"""Report OSV-Scanner findings and fail the gate on high/critical advisories.

Usage: security_dependency_gate.py <osv-scanner.json>

Prints Markdown suitable for the PR security comment / $GITHUB_STEP_SUMMARY.
High/critical means an advisory group with CVSS ``max_severity >= 7.0``.
The scanner exits non-zero whenever any vulnerability is present, so the
workflow captures JSON and applies this policy here.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HIGH_CRITICAL_THRESHOLD = 7.0


def severity_label(score: float) -> str:
    if score >= 9.0:
        return "critical"
    if score >= 7.0:
        return "high"
    if score >= 4.0:
        return "moderate"
    return "low"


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

    blocking: list[tuple[float, str, str, str, str]] = []
    other: list[tuple[float, str, str, str, str]] = []
    counts = {"critical": 0, "high": 0, "moderate": 0, "low": 0}
    for result in data.get("results", []):
        source = str(result.get("source", {}).get("path", ""))
        for package in result.get("packages", []):
            pkg = package.get("package", {})
            for group in package.get("groups", []):
                try:
                    severity = float(group.get("max_severity") or 0)
                except (TypeError, ValueError):
                    severity = 0.0
                counts[severity_label(severity)] += 1
                aliases = group.get("aliases") or group.get("ids") or []
                advisory = ", ".join(str(a) for a in aliases[:2])
                row = (severity, str(pkg.get("name", "")), str(pkg.get("version", "")), advisory, Path(source).name or source)
                if severity >= HIGH_CRITICAL_THRESHOLD:
                    blocking.append(row)
                else:
                    other.append(row)

    print("### Dependencies (OSV-Scanner)\n")
    if blocking:
        blocking.sort(key=lambda row: (-row[0], row[1], row[2]))
        print("| Severity | Package | Version | Advisory | Source |")
        print("|---|---|---|---|---|")
        for severity, name, version, advisory, source in blocking:
            print(f"| {severity:.1f} {severity_label(severity)} | {name} | {version} | {advisory} | {source} |")
        print(f"\n**Blocking:** {len(blocking)} high/critical advisory group(s).")
    else:
        print("**Blocking:** no high/critical advisories found.")

    if other:
        other.sort(key=lambda row: (-row[0], row[1], row[2]))
        print("\nOther advisories (advisory, non-blocking):")
        print("\n| Severity | Package | Version | Advisory | Source |")
        print("|---|---|---|---|---|")
        for severity, name, version, advisory, source in other[:25]:
            print(f"| {severity:.1f} {severity_label(severity)} | {name} | {version} | {advisory} | {source} |")
        if len(other) > 25:
            print(f"\n_+{len(other) - 25} more in the OSV JSON artifact._")
        print(f"\n_Counts: {counts['critical']} critical, {counts['high']} high, {counts['moderate']} moderate, {counts['low']} low._")
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
