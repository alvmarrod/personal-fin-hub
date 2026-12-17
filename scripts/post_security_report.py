#!/usr/bin/env python3
"""Create or update the sticky security summary comment on the pull request.

Reads the report fragments downloaded by the workflow from ``reports/`` and
posts one Markdown comment (identified by ``<!-- security-report -->``) with
the blocking/advisory status table and each job's findings.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

MARKER = "<!-- security-report -->"
BLOCKING_JOBS = ["secrets", "dependencies", "sast", "containers", "workflow-hygiene"]
ADVISORY_JOBS = ["crypto-policy", "sbom"]
FRAGMENT_ORDER = [
    "dependencies.md",
    "secrets.md",
    "sast.md",
    "containers.md",
    "workflow-hygiene.md",
    "crypto-policy.md",
    "sbom.md",
]
MAX_BODY = 60000
MAX_FRAGMENT = 12000

STATUS_ICON = {
    "success": "✅ pass",
    "failure": "❌ fail",
    "cancelled": "⚪ cancelled",
    "skipped": "⏭️ skipped",
}


def github_request(method: str, url: str, token: str, payload: dict | None = None) -> object:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "personal-fin-hub-security-report",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        body = response.read().decode()
    return json.loads(body) if body else None


def read_fragments(reports_dir: Path) -> str:
    sections: list[str] = []
    for name in FRAGMENT_ORDER:
        path = reports_dir / name
        if not path.is_file():
            continue
        text = path.read_text(errors="replace").strip()
        if not text:
            continue
        if len(text) > MAX_FRAGMENT:
            text = text[:MAX_FRAGMENT].rstrip() + "\n\n_…truncated (see workflow artifacts)._"
        sections.append(text)
    return "\n\n---\n\n".join(sections)


def main() -> int:
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    pr_number = os.environ.get("PR_NUMBER", "")
    run_url = os.environ.get("RUN_URL", "")
    needs_raw = os.environ.get("NEEDS_JSON", "{}")
    dry_run = "--dry-run" in sys.argv[1:]
    args = [arg for arg in sys.argv[1:] if arg != "--dry-run"]
    reports_dir = Path(args[0] if args else "reports")

    if not token or not repo or not pr_number:
        print("GH_TOKEN, GITHUB_REPOSITORY and PR_NUMBER are required", file=sys.stderr)
        return 2
    try:
        needs = json.loads(needs_raw)
    except json.JSONDecodeError:
        needs = {}

    def row(job: str) -> str:
        result = str(needs.get(job, {}).get("result", "not run"))
        return f"| {job} | {STATUS_ICON.get(result, result)} |"

    blocking_results = [str(needs.get(job, {}).get("result", "failure")) for job in BLOCKING_JOBS]
    gate_result = str(needs.get("security-gate", {}).get("result", "failure"))
    blocking_ok = all(result == "success" for result in blocking_results) and gate_result == "success"

    lines = [
        MARKER,
        f"## Security report — {'✅ passed' if blocking_ok else '❌ failed'}",
        "",
    ]
    if run_url:
        lines.append(f"Workflow run: {run_url}")
        lines.append("")
    lines.append("### Blocking checks")
    lines.append("")
    lines.append("| Check | Result |")
    lines.append("|---|---|")
    lines.extend(row(job) for job in BLOCKING_JOBS)
    lines.append("| **Security gate** | " + STATUS_ICON.get(gate_result, gate_result) + " |")
    lines.append("")
    lines.append("### Advisory checks")
    lines.append("")
    lines.append("| Check | Result |")
    lines.append("|---|---|")
    lines.extend(row(job) for job in ADVISORY_JOBS)
    lines.append("")

    fragments = read_fragments(reports_dir)
    if fragments:
        lines.append("---")
        lines.append("")
        lines.append(fragments)
    else:
        lines.append("_No detailed report fragments were produced — check the workflow run logs._")

    body = "\n".join(lines).strip() + "\n"
    if len(body) > MAX_BODY:
        body = body[: MAX_BODY - 120].rstrip() + "\n\n_…truncated to fit GitHub's comment size limit._\n"

    if dry_run:
        print(body)
        return 0

    api_base = f"https://api.github.com/repos/{repo}"
    comments_url = f"{api_base}/issues/{pr_number}/comments?per_page=100"
    existing_id = None
    try:
        comments = github_request("GET", comments_url, token)
        if isinstance(comments, list):
            for comment in comments:
                if MARKER in (comment.get("body") or ""):
                    existing_id = comment.get("id")
                    break
    except Exception as exc:
        print(f"Warning: could not list PR comments: {exc}", file=sys.stderr)

    if existing_id is not None:
        updated = github_request("PATCH", f"{api_base}/issues/comments/{existing_id}", token, {"body": body})
        url = updated.get("html_url") if isinstance(updated, dict) else ""
        print(f"Updated security report comment: {url}")
    else:
        created = github_request("POST", f"{api_base}/issues/{pr_number}/comments", token, {"body": body})
        url = created.get("html_url") if isinstance(created, dict) else ""
        print(f"Posted security report comment: {url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
