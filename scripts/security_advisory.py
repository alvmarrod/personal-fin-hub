#!/usr/bin/env python3
"""Advisory security report: base images, EOL data and crypto/PQC inventory.

Always exits 0 so it never blocks a PR; the workflow appends the output to the
job summary. The blocking checks live in the security workflow's other jobs.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import UTC, datetime
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (file, product, version regex against FROM lines)
BASE_IMAGES = [
    ("backend/Dockerfile", "python", r"python:(\d+\.\d+)"),
    ("frontend/Dockerfile", "nginx", r"nginx[^:]*:(\d+\.\d+)"),
]

CRYPTO_PATTERNS = {
    "pbkdf2": r"pbkdf2|PBKDF2",
    "hashing": r"hashlib\.(md5|sha1|sha256|sha512)|createHash\(",
    "signing/asymmetric": r"\brsa\b|\becdsa\b|\bed25519\b|cryptography\.hazmat|jsonwebtoken|PyJWT|\bjwt\b",
    "tls/ssl": r"\bssl\.|TLS|https?://",
}


def tracked_files() -> list[str]:
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        return [line for line in out.splitlines() if line]
    except Exception:
        return []


def read_text(path: str) -> str:
    try:
        return (ROOT / path).read_text(errors="ignore")
    except OSError:
        return ""


def dockerfile_images() -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for rel, _product, _pattern in BASE_IMAGES:
        text = read_text(rel)
        for line in text.splitlines():
            match = re.match(r"\s*FROM\s+(\S+)", line, re.IGNORECASE)
            if match:
                found.append((rel, match.group(1)))
    return found


def eol_status(product: str, cycle: str) -> str:
    url = f"https://endoflife.date/api/{product}/{cycle}.json"
    try:
        with urllib.request.urlopen(url, timeout=8) as response:  # noqa: S310
            data = json.load(response)
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return "unknown (endoflife.date unavailable)"
    parts = []
    if data.get("support"):
        support = str(data["support"])
        today = datetime.now(UTC).date().isoformat()
        parts.append(f"active support {'ended' if support < today else 'until'} {support}")
    if data.get("eol") is False:
        parts.append("no EOL published")
    elif data.get("eol"):
        parts.append(f"EOL {data['eol']}")
    if data.get("latest"):
        parts.append(f"latest {data['latest']}")
    return "; ".join(parts) if parts else "no EOL data"


def crypto_inventory() -> list[tuple[str, list[str]]]:
    results: list[tuple[str, list[str]]] = []
    for label, pattern in CRYPTO_PATTERNS.items():
        regex = re.compile(pattern, re.IGNORECASE)
        hits = []
        for rel in tracked_files():
            if not (rel.startswith("backend/") or rel.startswith("frontend/src/")):
                continue
            if "/tests/" in rel or rel.endswith(".test.js") or rel.endswith(".test.ts"):
                continue
            if not rel.endswith((".py", ".js", ".ts", ".svelte")):
                continue
            text = read_text(rel)
            if regex.search(text):
                hits.append(rel)
        results.append((label, hits))
    return results


def main() -> int:
    lines: list[str] = ["### Security advisory report", ""]

    lines.append("#### Base images")
    images = dockerfile_images()
    if images:
        for rel, image in images:
            if image.endswith(":latest") or ":" not in image:
                warning = " (mutable tag — pin a version or digest)"
            elif "@sha256:" not in image:
                warning = " (tag only — consider pinning a digest)"
            else:
                warning = ""
            lines.append(f"- `{rel}`: `{image}`{warning}")
    else:
        lines.append("- No Dockerfile base images found.")

    lines.append("")
    lines.append("#### Runtime EOL status")
    for rel, product, pattern in BASE_IMAGES:
        text = read_text(rel)
        match = re.search(pattern, text)
        if match:
            cycle = match.group(1)
            lines.append(f"- {product} {cycle}: {eol_status(product, cycle)}")
    lines.append("- Bun: no endoflife.date cycle found; check bun releases manually (builder image only).")

    lines.append("")
    lines.append("#### Crypto inventory (production source)")
    for label, hits in crypto_inventory():
        if hits:
            listed = ", ".join(f"`{h}`" for h in hits[:8])
            more = f" (+{len(hits) - 8} more)" if len(hits) > 8 else ""
            lines.append(f"- {label}: {listed}{more}")
        else:
            lines.append(f"- {label}: none found")

    lines.append("")
    lines.append("#### State-of-the-art / PQC checks (advisory)")
    lines.append("- Passwords currently use PBKDF2-HMAC-SHA256. This is acceptable with strong parameters; Argon2id or scrypt is the preferred choice for new hashing code.")
    lines.append("- No application-level RSA/ECC key generation was found. If asymmetric signing/encryption is added, record key sizes and a migration path to ML-DSA (FIPS 204) / ML-KEM (FIPS 203).")
    lines.append("- TLS terminates at the external shared reverse proxy, outside this repository. Run `testssl.sh`/`sslyze` against the deployed endpoint to review protocol versions, key exchange and hybrid X25519+ML-KEM readiness.")
    lines.append("- Track external certificates, SSH keys and code-signing keys in the crypto policy checklist (`doc/security.md`).")

    lines.append("")
    lines.append("_Advisory only: this report never fails the security gate._")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
