#!/usr/bin/env python3
"""Zero-dependency validator, SHA-256 hasher, and catalog builder for ZMRIX Store.

Matches the exact JSON contract parsed by ZMRIX Launcher's StoreJsonParser.kt
(schemaVersion = 1, catalogVersion = 1).

Usage:
    python3 scripts/build_catalog.py                 # Validate & write catalog.json + checksums.json
    python3 scripts/build_catalog.py --check         # Validate only (no files written)
    python3 scripts/build_catalog.py --out-dir dist  # Write outputs to a custom directory
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGINS_DIR = REPO_ROOT / "plugins"
CONFIG_DIR = REPO_ROOT / "config"

BASE_URL = "https://codezmr.github.io/zmrix-store"
STORE_ID = "codezmr/zmrix-store"
STORE_NAME = "ZMRIX Official Store"
PUBLISHER = "Mohammad Zamiruddin (codezmr)"

MAX_PLUGIN_BYTES = 64 * 1024       # 64 KB max per declarative JSON blueprint
MAX_PREVIEW_BYTES = 512 * 1024     # 512 KB max per preview asset
MAX_CONFIG_BYTES = 16 * 1024       # 16 KB max per config file

ID_REGEX = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
HEX_COLOR_REGEX = re.compile(r"^#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")

FORBIDDEN_EXTENSIONS = {
    ".apk", ".aab", ".aar", ".dex", ".jar", ".so", ".js", ".mjs", ".cjs",
    ".ts", ".sh", ".bash", ".py", ".rb", ".pl", ".php", ".exe", ".bat",
    ".cmd", ".ps1", ".wasm", ".zip",
}

FORBIDDEN_KEYS = {
    "script", "scripts", "code", "eval", "exec", "dex", "bytecode",
    "javascript", "html", "webview", "command", "shell", "intent",
    "__proto__", "constructor", "prototype",
}

UNSAFE_URI_PATTERN = re.compile(r"(?i)(?:javascript|vbscript|data|file|content|intent):")
PLAIN_HTTP_PATTERN = re.compile(r"(?i)^http://")

CATEGORY_MAP = {
    "themes": "theme",
    "cards": "card",
    "panels": "panel",
}
CATEGORY_SORT_ORDER = {"theme": 0, "card": 1, "panel": 2}

ALLOWED_BLOCK_TYPES = {
    "header", "text", "metric_grid", "progress_bar", "ring_gauge",
    "divider", "spacer", "button_row", "checklist", "counter_row",
    "app_shortcuts",
}
ALLOWED_ACTION_KINDS = {
    "open_panel", "switch_profile", "toggle_torch",
    "open_system_settings", "copy_text", "open_url",
}
ALLOWED_PANEL_IDS = {
    "quote", "word", "clipboard", "notes", "tasks",
    "system", "expenses", "wallpapers", "drawer", "settings", "store",
}
ALLOWED_SYSTEM_TARGETS = {"wifi", "bluetooth", "display", "sound", "battery", "storage"}
ALLOWED_PROFILES = {"PERSONAL", "WORK"}

ALLOWED_WALLPAPER_MODES = {"procedural", "image", "preset", "animated"}
ALLOWED_WALLPAPER_PATTERNS = {
    "solid", "horizon", "beam", "nebula", "grid", "eclipse",
    "topo", "aurora", "arc", "monolith", "glass",
}
ALLOWED_ANIMATED_STYLES = {
    "NEON_HORIZON", "AURORA_DRIFT", "TOPO_WAVE",
    "ORBIT_RINGS", "STARFIELD_PULSE", "LIQUID_MESH",
}
ALLOWED_WALLPAPER_KEYS = {
    "mode", "pattern", "startHex", "endHex", "accentHex",
    "imagePath", "presetId", "animatedStyle", "dimAlpha", "isLight",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_json(path: Path, max_bytes: int | None = None) -> tuple[Any, bytes]:
    raw = path.read_bytes()
    if max_bytes is not None and len(raw) > max_bytes:
        raise ValueError(
            f"{path.relative_to(REPO_ROOT)}: file size {len(raw)} bytes exceeds limit {max_bytes}"
        )
    data = json.loads(raw.decode("utf-8"))
    return data, raw


def scan_forbidden_keys_and_urls(value: Any, path: str = "$") -> list[str]:
    errors: list[str] = []
    if isinstance(value, dict):
        for k, v in value.items():
            if k.lower() in FORBIDDEN_KEYS:
                errors.append(f"{path}.{k}: forbidden key '{k}'")
            errors.extend(scan_forbidden_keys_and_urls(v, f"{path}.{k}"))
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            errors.extend(scan_forbidden_keys_and_urls(item, f"{path}[{idx}]"))
    elif isinstance(value, str):
        if UNSAFE_URI_PATTERN.search(value):
            errors.append(f"{path}: unsafe URI scheme in {value!r}")
        if PLAIN_HTTP_PATTERN.match(value.strip()):
            errors.append(f"{path}: insecure http:// URL rejected ({value!r})")
    return errors


def scan_forbidden_files() -> list[str]:
    errors: list[str] = []
    allowed_script = (REPO_ROOT / "scripts" / "build_catalog.py").resolve()
    for path in REPO_ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(REPO_ROOT)
        if rel.parts[0] == ".git" or path.resolve() == allowed_script:
            continue
        suffix = path.suffix.lower()
        if suffix in FORBIDDEN_EXTENSIONS:
            errors.append(f"{rel}: forbidden extension '{suffix}'")
        if rel.parts[0] == "plugins" and suffix != ".json":
            errors.append(f"{rel}: only .json files permitted under plugins/")
    return errors


def validate_blocks(blocks: Any, prefix: str) -> list[str]:
    errors: list[str] = []
    if not isinstance(blocks, list):
        return [f"{prefix}: blocks must be an array"]
    for idx, block in enumerate(blocks):
        bp = f"{prefix}[{idx}]"
        if not isinstance(block, dict):
            errors.append(f"{bp}: block must be an object")
            continue
        btype = block.get("type")
        if btype not in ALLOWED_BLOCK_TYPES:
            errors.append(f"{bp}: unsupported block type '{btype}'")
            continue
        if btype == "button_row":
            items = block.get("items", [])
            if not isinstance(items, list) or len(items) > 4:
                errors.append(f"{bp}.items: must be an array of at most 4 items")
                continue
            for j, btn in enumerate(items):
                action = btn.get("action") if isinstance(btn, dict) else None
                if not isinstance(action, dict):
                    errors.append(f"{bp}.items[{j}]: missing action object")
                    continue
                kind = action.get("kind")
                if kind not in ALLOWED_ACTION_KINDS:
                    errors.append(f"{bp}.items[{j}].action.kind: invalid '{kind}'")
                elif kind == "open_panel" and action.get("panelId") not in ALLOWED_PANEL_IDS:
                    errors.append(f"{bp}.items[{j}].action.panelId: invalid '{action.get('panelId')}'")
                elif kind == "open_system_settings" and action.get("target") not in ALLOWED_SYSTEM_TARGETS:
                    errors.append(f"{bp}.items[{j}].action.target: invalid '{action.get('target')}'")
                elif kind == "switch_profile" and action.get("profile") not in ALLOWED_PROFILES:
                    errors.append(f"{bp}.items[{j}].action.profile: invalid '{action.get('profile')}'")
                elif kind == "open_url" and not str(action.get("url", "")).startswith("https://"):
                    errors.append(f"{bp}.items[{j}].action.url: must be https://")
    return errors


def validate_blueprint(data: dict[str, Any], rel_path: Path, expected_type: str) -> list[str]:
    errors: list[str] = []
    if data.get("schemaVersion") != 1:
        errors.append(f"{rel_path}: schemaVersion must be 1")
    pid = str(data.get("id", ""))
    if not pid or len(pid) > 48 or not ID_REGEX.match(pid):
        errors.append(f"{rel_path}: invalid id '{pid}'")
    elif pid != rel_path.stem:
        errors.append(f"{rel_path}: id '{pid}' must match filename stem '{rel_path.stem}'")
    if data.get("type") != expected_type:
        errors.append(f"{rel_path}: type '{data.get('type')}' must match '{expected_type}'")
    if data.get("official") is not True:
        errors.append(f"{rel_path}: official must be true")
    if not isinstance(data.get("name"), str) or not data["name"].strip():
        errors.append(f"{rel_path}: missing name")
    accent = data.get("accentHex", "")
    if accent and not HEX_COLOR_REGEX.match(str(accent)):
        errors.append(f"{rel_path}: invalid accentHex '{accent}'")

    if expected_type == "theme":
        colors = data.get("colors")
        if not isinstance(colors, dict):
            errors.append(f"{rel_path}: theme missing colors object")
        else:
            for k, v in colors.items():
                if not HEX_COLOR_REGEX.match(str(v)):
                    errors.append(f"{rel_path}: colors.{k} invalid hex '{v}'")
        wp = data.get("wallpaper")
        if not isinstance(wp, dict):
            errors.append(f"{rel_path}: theme missing wallpaper object")
        else:
            extra_keys = set(wp.keys()) - ALLOWED_WALLPAPER_KEYS
            if extra_keys:
                errors.append(f"{rel_path}: wallpaper has unexpected properties: {sorted(extra_keys)}")
            mode = wp.get("mode")
            if mode not in ALLOWED_WALLPAPER_MODES:
                errors.append(f"{rel_path}: wallpaper.mode invalid '{mode}'")
            if "pattern" in wp and wp["pattern"] not in ALLOWED_WALLPAPER_PATTERNS:
                errors.append(f"{rel_path}: wallpaper.pattern invalid '{wp['pattern']}'")
            if "animatedStyle" in wp and wp["animatedStyle"] not in ALLOWED_ANIMATED_STYLES:
                errors.append(f"{rel_path}: wallpaper.animatedStyle invalid '{wp['animatedStyle']}'")
            for ckey in ("startHex", "endHex", "accentHex"):
                if ckey in wp and not HEX_COLOR_REGEX.match(str(wp[ckey])):
                    errors.append(f"{rel_path}: wallpaper.{ckey} invalid hex '{wp[ckey]}'")
            if "dimAlpha" in wp:
                da = wp["dimAlpha"]
                if not isinstance(da, (int, float)) or isinstance(da, bool) or not (0.0 <= float(da) <= 0.65):
                    errors.append(f"{rel_path}: wallpaper.dimAlpha must be between 0.0 and 0.65")
            if "isLight" in wp and not isinstance(wp["isLight"], bool):
                errors.append(f"{rel_path}: wallpaper.isLight must be a boolean")
            if "imagePath" in wp:
                ip = str(wp["imagePath"])
                if not ip or ".." in ip or ip.startswith("/") or ip.startswith("http"):
                    errors.append(f"{rel_path}: wallpaper.imagePath must be a safe relative path")
    elif expected_type == "card":
        pages = data.get("pages")
        if not isinstance(pages, list) or not (1 <= len(pages) <= 4):
            errors.append(f"{rel_path}: card must define 1 to 4 pages")
        else:
            for i, p in enumerate(pages):
                if not isinstance(p, dict):
                    errors.append(f"{rel_path}: pages[{i}] must be an object")
                    continue
                errors.extend(validate_blocks(p.get("blocks"), f"{rel_path}: pages[{i}].blocks"))
    elif expected_type == "panel":
        sections = data.get("sections")
        if not isinstance(sections, list) or not sections:
            errors.append(f"{rel_path}: panel must define at least 1 section")
        else:
            for i, s in enumerate(sections):
                if not isinstance(s, dict):
                    errors.append(f"{rel_path}: sections[{i}] must be an object")
                    continue
                errors.extend(validate_blocks(s.get("blocks"), f"{rel_path}: sections[{i}].blocks"))

    preview = data.get("preview")
    if preview:
        preview_path = REPO_ROOT / preview
        if not preview_path.is_file():
            errors.append(f"{rel_path}: missing preview asset '{preview}'")
        elif preview_path.stat().st_size > MAX_PREVIEW_BYTES:
            errors.append(f"{rel_path}: preview asset '{preview}' exceeds {MAX_PREVIEW_BYTES} bytes")

    return errors


def load_app_release() -> tuple[dict[str, Any] | None, list[str]]:
    path = CONFIG_DIR / "app-release.json"
    if not path.is_file():
        return None, []
    try:
        data, _ = load_json(path, max_bytes=MAX_CONFIG_BYTES)
    except Exception as exc:
        return None, [str(exc)]
    errors = scan_forbidden_keys_and_urls(data)
    if not isinstance(data, dict):
        return None, [f"{path.relative_to(REPO_ROOT)}: must be a JSON object"]
    return data, errors


def build() -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    all_errors: list[str] = []
    all_errors.extend(scan_forbidden_files())
    if all_errors:
        return {}, {}, all_errors

    seen_ids: dict[str, Path] = {}
    items: list[dict[str, Any]] = []
    checksum_files: dict[str, dict[str, Any]] = {}
    counts = {"total": 0, "themes": 0, "cards": 0, "panels": 0}

    for folder_name, expected_type in CATEGORY_MAP.items():
        folder = PLUGINS_DIR / folder_name
        if not folder.is_dir():
            all_errors.append(f"Missing required directory: plugins/{folder_name}")
            continue

        for plugin_path in sorted(folder.glob("*.json")):
            rel_path = plugin_path.relative_to(REPO_ROOT)
            try:
                data, raw = load_json(plugin_path, max_bytes=MAX_PLUGIN_BYTES)
            except Exception as exc:
                all_errors.append(str(exc))
                continue

            if not isinstance(data, dict):
                all_errors.append(f"{rel_path}: top-level JSON must be an object")
                continue

            errs = validate_blueprint(data, rel_path, expected_type)
            errs.extend(f"{rel_path}: {e}" for e in scan_forbidden_keys_and_urls(data))
            pid = data.get("id")
            if isinstance(pid, str):
                if pid in seen_ids:
                    errs.append(f"{rel_path}: duplicate id '{pid}' (used by {seen_ids[pid]})")
                else:
                    seen_ids[pid] = rel_path
            if errs:
                all_errors.extend(errs)
                continue

            rel_posix = rel_path.as_posix()
            digest = sha256_bytes(raw)
            size_bytes = len(raw)
            checksum_files[rel_posix] = {"sha256": digest, "sizeBytes": size_bytes}

            entry: dict[str, Any] = {
                "id": data["id"],
                "type": data["type"],
                "name": data["name"],
                "tagline": data.get("tagline", ""),
                "description": data.get("description", ""),
                "version": data.get("version", "1.0.0"),
                "minAppVersionCode": int(data.get("minAppVersionCode", 6)),
                "updatedAt": data.get("updatedAt", ""),
                "featured": bool(data.get("featured", False)),
                "tags": data.get("tags", []),
                "accentHex": data.get("accentHex", "#FF5C35"),
                "liteModeSafe": bool(data.get("liteModeSafe", True)),
                "requiresNetwork": bool(data.get("requiresNetwork", False)),
                "official": True,
                "downloadPath": rel_posix,
                "downloadUrl": f"{BASE_URL}/{rel_posix}",
                "sizeBytes": size_bytes,
                "sha256": digest,
            }

            preview_rel = data.get("preview")
            if preview_rel:
                preview_bytes = (REPO_ROOT / preview_rel).read_bytes()
                preview_digest = sha256_bytes(preview_bytes)
                entry["previewPath"] = preview_rel
                entry["previewUrl"] = f"{BASE_URL}/{preview_rel}"
                checksum_files[preview_rel] = {
                    "sha256": preview_digest,
                    "sizeBytes": len(preview_bytes),
                }

            items.append(entry)
            counts["total"] += 1
            counts[folder_name] += 1

    items.sort(
        key=lambda item: (
            CATEGORY_SORT_ORDER[item["type"]],
            0 if item["featured"] else 1,
            item["name"].lower(),
        )
    )

    generated_at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    catalog: dict[str, Any] = {
        "catalogVersion": 1,
        "schemaVersion": 1,
        "storeId": STORE_ID,
        "storeName": STORE_NAME,
        "publisher": PUBLISHER,
        "baseUrl": f"{BASE_URL}/",
        "generatedAt": generated_at,
        "counts": counts,
        "items": items,
    }

    app_release, release_errors = load_app_release()
    all_errors.extend(release_errors)
    if app_release is not None and not release_errors:
        apk_url = app_release.get("apkReleaseUrl") or app_release.get("releaseUrl", "")
        notes = app_release.get("releaseNotes") or app_release.get("changelog", [])
        catalog["appRelease"] = {
            "latestVersionCode": int(app_release.get("latestVersionCode", 0)),
            "latestVersionName": str(app_release.get("latestVersionName", "")),
            "releaseDate": str(app_release.get("releaseDate", generated_at[:10])),
            "releaseNotes": notes,
            "apkReleaseUrl": apk_url,
            "mandatory": bool(app_release.get("mandatory", False)),
        }

    checksums = {
        "schemaVersion": 1,
        "storeId": STORE_ID,
        "generatedAt": generated_at,
        "algorithm": "sha256",
        "files": dict(sorted(checksum_files.items())),
    }

    return catalog, checksums, all_errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate blueprints and build ZMRIX Store catalog.")
    parser.add_argument("--check", action="store_true", help="Validate only; do not write output files.")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=REPO_ROOT,
        help="Directory where catalog.json and checksums.json are written.",
    )
    args = parser.parse_args()

    catalog, checksums, errors = build()
    if errors:
        print(f"VALIDATION FAILED ({len(errors)} error(s)):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    counts = catalog["counts"]
    print(
        f"OK: validated {counts['total']} blueprints "
        f"({counts['themes']} themes, {counts['cards']} cards, {counts['panels']} panels)."
    )

    if args.check:
        print("Check-only mode: no files written.")
        return 0

    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    catalog_path = out_dir / "catalog.json"
    checksums_path = out_dir / "checksums.json"

    catalog_json = json.dumps(catalog, indent=2, ensure_ascii=False) + "\n"
    checksums_json = json.dumps(checksums, indent=2, ensure_ascii=False) + "\n"

    catalog_path.write_text(catalog_json, encoding="utf-8")
    checksums_path.write_text(checksums_json, encoding="utf-8")

    checksums["files"]["catalog.json"] = {
        "sha256": sha256_bytes(catalog_json.encode("utf-8")),
        "sizeBytes": len(catalog_json.encode("utf-8")),
    }
    checksums["files"] = dict(sorted(checksums["files"].items()))
    checksums_path.write_text(json.dumps(checksums, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"Wrote {catalog_path}")
    print(f"Wrote {checksums_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
