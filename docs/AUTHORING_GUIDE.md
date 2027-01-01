# ZMRIX Store Authoring Guide

This guide explains how to add or update official **Themes**, **Essentials Deck Cards**, and **Floating Workspace Panels** in `codezmr/zmrix-store`.

> **Core rule:** Everything in this repository is a **pure declarative JSON blueprint** (`schemaVersion: 1`). Never commit `.apk`, `.dex`, `.jar`, `.so`, `.js`, `.sh`, or other executable files.

---

## 1. Quick Workflow (5 Steps)

1. Pick the right folder:
   - Theme → `plugins/themes/<id>.json`
   - Essentials Deck Card → `plugins/cards/<id>.json`
   - Floating Workspace Panel → `plugins/panels/<id>.json`
2. Make sure `<id>` is lowercase kebab-case (e.g. `nordic-dusk`) and matches `"id": "<id>"` inside the JSON file.
3. Add a lightweight `16:10` preview image (`previews/<id>.svg`, `.webp`, or `.png`, max 512 KB) and set `"metadata.preview": "previews/<id>.svg"`.
4. Validate locally:
   ```bash
   python3 scripts/build_catalog.py
   ```
5. Commit and push to `main`. GitHub Actions will automatically validate every file, compute SHA-256 hashes, regenerate `catalog.json` + `checksums.json`, and deploy to `https://codezmr.github.io/zmrix-store/`.

---

## 2. Blueprint Types & Constraints

| Type | Schema | Key Limits |
|------|--------|------------|
| `theme` | `schema/theme.schema.json` | Maps directly to `MonolithTokens` + Material 3 color slots. `baseMode` must be `OBSIDIAN`, `AMOLED`, `TERMINAL`, `PAPER`, `NORDIC`, or `SYSTEM`. |
| `card` | `schema/card.schema.json` | `1..4` horizontal pages, `1..10` blocks per page. Uses only allowlisted local `binding.source` keys and safe `action.type` values. |
| `panel` | `schema/panel.schema.json` | `1..6` sections, `minWidthDp <= defaultWidthDp`, `minHeightDp <= defaultHeightDp`. Supports `stack`, `two_column`, or `tabs` layouts and tileable windows. |

All three types **must** declare a `liteMode` policy object:
```json
"liteMode": {
  "compatible": true,
  "disableBlur": true,
  "disableMotion": true,
  "reducePolling": true
}
```

### Size & Security Limits
- Max blueprint JSON size: **64 KB**
- Max preview image size: **512 KB**
- Only `https://` URLs allowed (no `http://`, `javascript:`, `data:`, `file:`, or `intent:`).
- Forbidden keys rejected automatically: `script`, `code`, `eval`, `exec`, `dex`, `bytecode`, `javascript`, `html`, `webview`, `command`, `shell`, `intent`, `__proto__`, `constructor`, `prototype`.

---

## 3. Ready-to-Use AI Authoring Prompt (Future Local AI / MCP Compatible)

Copy and paste this prompt into any AI assistant when drafting a new ZMRIX blueprint:

```text
Create a valid ZMRIX Store v1 declarative JSON blueprint for a <theme | card | panel>.

Requirements:
- Follow schemaVersion: 1 and match the filename slug to "id".
- Include complete "metadata" (author: "Mohammad Zamiruddin (codezmr)", summary, tags, preview path, createdAt, updatedAt).
- Include "liteMode" with compatible: true, disableBlur: true, disableMotion: true, reducePolling: true.
- For themes: provide all 12 MonolithTokens fields + all 10 Material 3 hex color slots (#RRGGBB or #AARRGGBB).
- For cards: provide 1 to 4 horizontal pages using only safe blocks (header, text, stat, stat_row, progress, list, divider, spacer, chip_row, action_button, action_grid, panel_embed, quote_box, media_strip).
- For panels: provide window defaults (resizable, minimizable, tileable) and 1 to 6 sections.
- Use only local on-device bindings (time.*, device.*, space.*, tasks.*, notes.*, expenses.*, clipboard.*, quote.daily, word.daily, media.nowPlaying, controls.*, launcher.*).
- Never include executable code, scripts, HTML, WebViews, or plain http:// URLs.
Output only valid JSON.
```
