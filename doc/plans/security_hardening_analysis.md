# Security Hardening Analysis

> **Temporary working document.** Delete this file once the hardening work is implemented or abandoned.

## Executive summary

The application is reasonable for a private, single-host personal deployment behind a trusted network. It is not a real authentication or authorization system.

- Per-profile passwords are only a UI unlock step.
- The API trusts the client-supplied `X-Profile-ID` header.
- Data is stored unencrypted at rest.
- Backups contain every profile and can be downloaded or restored without authentication.

## Attack surface today

| Area | Current control | Assessment |
|---|---|---|
| Password storage | PBKDF2-HMAC-SHA256, 600k iterations, random salt, constant-time compare | Good hashing; no password change flow or rate limit |
| Profile selection | `POST /profiles/{id}/unlock` verifies password in the frontend flow | No session or token; API trusts `X-Profile-ID` |
| Data isolation | Route→service→query scoping by `profile_id` with isolation tests | Good once a profile is selected; selection is unauthenticated |
| Profile management | Public list, create, rename, update and delete routes | No authorization on rename/update/delete |
| Backups | Backups verified and pruned; UI lists, downloads, creates and restores | No authentication; full database exposure |
| Data at rest | Plaintext SQLite file and plaintext `.bak` files | No encryption |
| Data in transit | External reverse proxy is expected to terminate TLS | Not enforced by this repository |
| Secrets | No application secrets in `config.json` | Password hashes live in the same plaintext database |
| Frontend storage | Preferences and tutorial state in `localStorage`; active profile ID in `sessionStorage` | No financial records stored, but profile ID is not a credential |

## Password storage

Passwords are stored correctly as **hashes**, not plaintext or reversible encryption.

- `backend/services/profile_svc.py` uses `hashlib.pbkdf2_hmac("sha256", ...)`.
- Iterations: `600_000`.
- Salt: 16 random bytes from `os.urandom`, unique per password.
- Format: `pbkdf2_sha256$<iterations>$<salt_b64>$<hash_b64>`.
- Verification uses `hmac.compare_digest` and fails closed for malformed hashes.
- The API returns only `has_password`; `password_hash` is never returned.

Gaps:

- No change-password endpoint or UI.
- No throttling or lockout on `/profiles/{id}/unlock`.
- PBKDF2 is acceptable, but Argon2id or scrypt is preferred for new code.
- The password does not protect API access.

## Access control gaps

- The frontend stores the active profile ID in `sessionStorage` and sends it as `X-Profile-ID`.
- `backend/routes/deps.py` only checks that the header names an existing profile.
- It does not verify that the caller unlocked that profile.
- `GET /api/v1/profiles` lists profile IDs and names without authentication.
- Profile `PATCH` and `DELETE` routes do not require a password.
- `GET /api/v1/backups/{name}` and restore endpoints require no authentication and accept or return full SQLite databases.
- `POST /profiles/{id}/unlock` returns only the profile and issues no session or token.
- On reload, the frontend restores the active profile ID from `sessionStorage` without asking for the password again.

`doc/architecture_overview.md` already records the core limitation:

> Identification only, no authorization: per-profile passwords are a client-side unlock UX, not an API-level auth barrier. There is no login/session management — revisit before any internet exposure.

## Data at rest and in transit

### At rest

- Live database: `backend/data/finhub.db` is plaintext SQLite.
- Backups: `finhub.db-*.bak` files are plaintext SQLite copies and contain every profile.
- Older local backup files (`finhub.db.pre-*`, `finhub.db.bak-*`) are also plaintext.
- Observed local permissions: database `0644`, data directory `0755`.
- The local database currently contains one passwordless profile.

### In transit

- Browser to nginx is HTTP inside the app.
- TLS depends on the external reverse proxy and is outside this repository.
- Production compose publishes the frontend on port `40080`. The backend should stay internal, but this protects transport only, not API authorization.

### Encryption recommendation

Do not start with application-level database encryption.

1. Fix access control first. Encryption does not help if `/backups/{name}` lets an unauthenticated caller download the database.
2. Use OS or volume encryption (FileVault/LUKS) for the host and volume.
3. Restrict permissions: data and backup directories `0700`, database and backup files `0600`, and align the container user with host ownership.
4. Encrypt offsite backups with a separate key or passphrase.
5. If database-file theft is in scope, use SQLCipher or encrypted backup archives with a key stored outside the data volume.
6. Keep passwords hashed with Argon2id or scrypt; never encrypt them reversibly.
7. Do not derive the database key solely from a profile password unless losing the password may permanently destroy the data.

## Recommended hardening plan

### Priority 1: authentication and authorization

- Add server-side sessions or signed HttpOnly, Secure, SameSite cookies.
- Verify the password in `unlock` and create a session.
- Derive the active profile from the session, not from `X-Profile-ID`.
- Require authentication for profile rename, update, delete and password change.
- Protect backup list, download, create and restore with admin-level authentication or restrict them to local CLI or private network access.
- Add unlock rate limiting and optional lockout.
- Add CSRF protection if cookie sessions are used.
- Define a safe model for passwordless profiles.

### Priority 2: data-at-rest and deployment hygiene

- Restrict permissions for `backend/data` and backup directories.
- Verify that the reverse proxy enforces TLS and authentication.
- Confirm that frontend port `40080` is not reachable from untrusted networks.
- Move or remove old plaintext backups according to the retention policy.
- Document the threat model: trusted private deployment versus internet-facing deployment.

### Priority 3: encryption and password hashing upgrades

- Enable FileVault, LUKS or equivalent volume encryption.
- Encrypt offsite backups with a separate key.
- Migrate password hashes to Argon2id or scrypt with transparent rehash on successful login.

## Key references

- `backend/services/profile_svc.py`
- `backend/routes/profiles.py`
- `backend/routes/deps.py`
- `backend/routes/backups.py`
- `backend/services/backup_svc.py`
- `backend/db/connection.py`
- `frontend/src/lib/api/client.js`
- `frontend/src/lib/stores/profile.svelte.js`
- `doc/architecture_overview.md`
- `doc/subsystems/backups.md`
- `doc/subsystems/api_endpoints.md`
- `doc/security.md`
