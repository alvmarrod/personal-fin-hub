# Security Workflow

`.github/workflows/security.yml` runs a full-repository security audit as a PR gate.

## Trigger policy

- Runs on pull requests to `main` when the PR is **ready for review** (`draft == false`).
- `opened`, `synchronize`, `reopened` and `ready_for_review` events are covered.
- Draft PRs skip every job; marking a PR ready runs the audit. Pushes to a ready PR re-run it; older runs for the same PR are cancelled.
- There is no scheduled or push-to-main run.

## Blocking checks (high/critical policy)

| Job | Tool | Fails when |
|---|---|---|
| Secrets | Gitleaks (full history) | Any finding not explicitly allowlisted in `.gitleaks.toml` |
| Dependencies | OSV-Scanner (`backend/uv.lock`, `frontend/bun.lock`) + `scripts/security_dependency_gate.py` | Any advisory group with CVSS `max_severity >= 7.0` |
| SAST | Semgrep (`p/security-audit`, `p/python`, `p/javascript`) | Any `ERROR` finding |
| Containers | Trivy config + built backend/frontend images, Hadolint | Fixed high/critical CVEs, high/critical misconfig, Hadolint errors |
| Workflow hygiene | `actionlint`, `zizmor` | Actionlint errors, zizmor high findings |

The aggregate job is **`Security gate`**. To block merges, configure branch protection/ruleset on `main` and require the `Security gate` check.

## PR report comment

Every ready PR run also posts/updates one sticky comment on the PR (`scripts/post_security_report.py`, marker `<!-- security-report -->`). It contains:

- pass/fail status for every blocking and advisory job;
- the OSV dependency tables (high/critical blocking + moderate/low advisory);
- SARIF-derived findings for Gitleaks, Semgrep, Trivy and zizmor, plus Hadolint output;
- the crypto/EOL/PQC advisory report and SBOM artifact reference.

Job summaries live only in the Actions run; the PR comment is the actionable view. It is updated in place on each push, so the PR does not fill with duplicate comments.

Dependency Review was removed from the blocking gate because the repository dependency-graph API returns 403 until Dependency Graph is enabled in the repository settings. OSV-Scanner still scans both lockfiles on every ready PR and fails on high/critical advisories.

## Advisory checks (never block)

- **Crypto policy** (`crypto-policy`): custom Semgrep rules in `.semgrep/crypto.yml` (weak hashes/ciphers, ECB, weak RSA, disabled TLS verification, deprecated TLS, insecure randomness) plus `scripts/security_advisory.py` reporting base-image tags, runtime EOL status, crypto inventory and PQC notes. Uploaded as SARIF category `crypto-advisory`.
- **SBOM** (`sbom`): CycloneDX SBOM via Anchore Syft, uploaded as a workflow artifact.
- **State-of-the-art warnings**: PBKDF2 → Argon2id recommendation, mutable base tags, PQC readiness (ML-KEM FIPS 203 / ML-DSA FIPS 204), external TLS terminator checks. These are advisory by design.

## Runtime security defaults

- API responses send `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` and `Referrer-Policy: no-referrer`. `/api/*` responses also send `Cache-Control: no-store`.
- Frontend static responses send the same security headers and hide the nginx version token.
- FastAPI interactive docs (`/docs`, `/redoc`, `/openapi.json`) are disabled by default and can be enabled with `ENABLE_API_DOCS=true`.

## Current crypto / PQC checklist

- Passwords: PBKDF2-HMAC-SHA256 in `backend/services/profile_svc.py`. Acceptable with strong parameters; prefer Argon2id or scrypt for new password-hashing code. PQC does not replace password hashing.
- Application asymmetric crypto: none found. If JWT signing, encryption keys or signatures are added, record key types/sizes and a migration plan to ML-DSA (signing) / ML-KEM (key exchange).
- TLS: terminated by the external shared reverse proxy, outside this repository. Run `testssl.sh` or `sslyze` from a network position that can reach the deployed endpoint; verify TLS 1.2+, modern cipher suites, certificate key type and hybrid X25519+ML-KEM support when the proxy stack supports it.
- SSH, code-signing and external certificate keys: track outside the repo and migrate to hybrid/PQC algorithms as vendor support lands.
- Base images: pin versions/digests (`python:3.13-slim`, `nginxinc/nginx-unprivileged:1.31-alpine`, `oven/bun:1.4.5`). Runtime images apply OS security upgrades at build time.

## Reproducing locally

```bash
# Secrets
docker run --rm -v "$PWD:/repo" -w /repo ghcr.io/gitleaks/gitleaks:v8.30.1 git \
  --config /repo/.gitleaks.toml --no-banner --redact --exit-code 1

# Dependencies
mkdir -p /tmp/sec && docker run --rm -v "$PWD:/src" -v /tmp/sec:/out -w /src \
  ghcr.io/google/osv-scanner-action:v2.7.1 scan source \
  --lockfile backend/uv.lock --lockfile frontend/bun.lock \
  --format json --output-file /out/osv.json
python3 scripts/security_dependency_gate.py /tmp/sec/osv.json

# SAST
docker run --rm -v "$PWD:/src" -w /src semgrep/semgrep:1.189.0 semgrep scan \
  --config p/security-audit --config p/python --config p/javascript \
  --metrics=off --severity ERROR --error backend frontend

# Containers
docker run --rm -v "$PWD:/src" -w /src ghcr.io/aquasecurity/trivy:0.77.0 config \
  --severity HIGH,CRITICAL --exit-code 1 /src
docker run --rm -v "$PWD:/src" -w /src hadolint/hadolint:v2.16.1 hadolint \
  --failure-threshold error backend/Dockerfile frontend/Dockerfile

# Advisory report
python3 scripts/security_advisory.py
```

## Allowlists and exceptions

- `.gitleaks.toml`: allows the `key: 'identifier'` metadata lines in the screener files (false positives for `generic-api-key`).
- `.github/zizmor.yml`: ignores `dangerous-triggers` for `release.yml`, which triggers on CI success for `main`, validates the source repo/branch and checks out the verified head SHA.
- Do not broaden these allowlists to suppress findings without a written reason and an expiry date where supported.
