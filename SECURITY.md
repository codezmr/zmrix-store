# Security Policy — `codezmr/zmrix-store`

## Official-Only Publishing Model
`codezmr/zmrix-store` is an **official, read-only** blueprint store maintained exclusively by **Mohammad Zamiruddin (`codezmr`)**.

- No third-party code submissions or open package uploads.
- **No executable payloads:** `.apk`, `.aab`, `.aar`, `.dex`, `.jar`, `.so`, `.js`, `.sh`, `.py`, `.exe`, `.wasm`, and archives are rejected by both `scripts/build_catalog.py` and GitHub Actions.
- **Zero credentials in the APK:** The ZMRIX Android launcher fetches static HTTPS files from GitHub Pages with no embedded GitHub token.
- **Zero tracking / zero cloud accounts:** All blueprint data bindings refer strictly to on-device ZMRIX state.

## Integrity Verification
Every push to `main` runs `.github/workflows/build-and-deploy.yml`:
1. Verifies no forbidden file extensions exist in the repository.
2. Validates every blueprint against its JSON Schema (`schema/*.schema.json`).
3. Rejects forbidden keys, unsafe URI schemes, plain `http://` URLs, duplicate IDs, and oversized files.
4. Computes exact byte sizes and **SHA-256** checksums in `catalog.json` and `checksums.json`.

The ZMRIX Android client must verify the downloaded blueprint's SHA-256 hash against `catalog.json` and validate its JSON structure before rendering.

## Repository Hardening Checklist (Owner)
- [ ] Enable **2FA** (passkey/TOTP) on the `codezmr` GitHub account.
- [ ] Enable **Branch Protection** on `main` (require status check `build` to pass, disallow force-pushes and deletions).
- [ ] Enable **Signed Commits** (SSH or GPG signing).
- [ ] Set **GitHub Pages** source to **GitHub Actions** (not legacy branch publishing).
- [ ] Review Dependabot/Actions pin updates quarterly (`actions/checkout`, `actions/setup-python`, `actions/upload-pages-artifact`, `actions/deploy-pages`).

## Future Roadmap: Ed25519 Signed Catalogs
In a future schema revision (`schemaVersion: 2`), `catalog.json` will be accompanied by a detached `catalog.json.sig` signed with an offline **Ed25519** private key held only by `codezmr`. The ZMRIX APK will pin the corresponding public key so even a compromised CDN or GitHub account without the offline signing key cannot ship tampered catalogs.

## Reporting Issues
If you discover a schema flaw or unexpected security issue, please contact **codezmr** privately via GitHub security advisories (enable Private Vulnerability Reporting in repository settings).
