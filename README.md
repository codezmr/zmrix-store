# `codezmr/zmrix-store` — Official ZMRIX Launcher Store

Public, read-only, zero-cost static backend for **ZMRIX Launcher** (`com.codezmr.zmrix`, `v3.3` / `versionCode: 11`, `minSdk: 24`, `targetSdk: 37`), published by **Mohammad Zamiruddin (`codezmr`)**.

All store items are **pure declarative JSON blueprints** (`schemaVersion: 1`) — never APKs, `.dex`, `.jar`, `.so`, or executable scripts.

---

## Live Endpoints (GitHub Pages)

| Resource | URL |
|----------|-----|
| Store Landing Page | `https://codezmr.github.io/zmrix-store/` |
| Privacy Policy | `https://codezmr.github.io/zmrix-store/privacy.html` |
| Catalog Manifest | `https://codezmr.github.io/zmrix-store/catalog.json` |
| Full SHA-256 Index | `https://codezmr.github.io/zmrix-store/checksums.json` |
| App Release Metadata | `https://codezmr.github.io/zmrix-store/config/app-release.json` |
| JSON Schemas | `https://codezmr.github.io/zmrix-store/schema/` |

---

## Repository Layout

```text
zmrix-store/
├── .github/workflows/build-and-deploy.yml  # CI validation, SHA-256, catalog build & Pages deploy
├── schema/                                 # Draft 2020-12 JSON Schemas (v1)
├── plugins/
│   ├── themes/                             # MonolithTokens + Material 3 color themes
│   ├── cards/                              # 2D Essentials Deck cards (1..4 horizontal pages)
│   └── panels/                             # Tileable Floating Workspace Panels
├── previews/                               # Lightweight 16:10 SVG/WebP/PNG previews
├── scripts/build_catalog.py                # Zero-dependency Python 3 validator & catalog builder
├── config/app-release.json                 # Optional APK update banner metadata
├── docs/AUTHORING_GUIDE.md                 # Authoring guide + AI prompt template
├── index.html                              # Minimal live catalog viewer
├── SECURITY.md                             # Official-only policy & Ed25519 roadmap
└── README.md
```

---

## Local Validation & Publishing

Run the zero-dependency validator/builder locally:

```bash
python3 scripts/build_catalog.py --check   # Validate only
python3 scripts/build_catalog.py           # Validate + write catalog.json & checksums.json
```

To publish a new official theme, card, or panel:
1. Add a blueprint JSON under `plugins/themes/`, `plugins/cards/`, or `plugins/panels/`.
2. Add its preview under `previews/`.
3. Push to `main` — GitHub Actions validates, builds, hashes, and deploys automatically to GitHub Pages.

See [`docs/AUTHORING_GUIDE.md`](docs/AUTHORING_GUIDE.md) for step-by-step instructions.

---

## Android Integration Contract

1. Fetch `https://codezmr.github.io/zmrix-store/catalog.json` using HTTP `ETag` / `If-None-Match` caching and persist the last valid catalog locally for offline support.
2. Filter items where `minAppVersionCode <= BuildConfig.VERSION_CODE`.
3. Download the selected blueprint from `item.url` (strict `https://`).
4. Verify `SHA-256(downloadedBytes) == item.sha256` and `downloadedBytes.size == item.sizeBytes`.
5. Validate the parsed JSON against the v1 blueprint contract (`schemaVersion == 1`, allowlisted bindings/actions only).
6. Respect `liteMode` automatically when ZMRIX Lite Mode is enabled.
7. Never embed any GitHub token inside the Android APK.
