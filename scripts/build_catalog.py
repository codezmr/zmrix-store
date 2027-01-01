#!/usr/bin/env python3
"""Zero-dependency validator, SHA-256 hasher, and catalog builder for ZMRIX Store.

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
SCHEMA_DIR = REPO_ROOT / "schema"
PLUGINS_DIR = REPO_ROOT / "plugins"
PREVIEWS_DIR = REPO_ROOT / "previews"
CONFIG_DIR = REPO_ROOT / "config"

BASE_URL = "https://codezmr.github.io/zmrix-store"
STORE_ID = "codezmr/zmrix-store"
STORE_NAME = "ZMRIX Official Store"
PUBLISHER = "codezmr"

MAX_PLUGIN_BYTES = 64 * 1024       # 64 KB max per declarative JSON blueprint
MAX_PREVIEW_BYTES = 512 * 1024     # 512 KB max per preview asset
MAX_CONFIG_BYTES = 16 * 1024       # 16 KB max per config file

FORBIDDEN_EXTENSIONS = {
    ".apk",
    ".aab",
    ".aar",
    ".dex",
    ".jar",
    ".so",
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".sh",
    ".bash",
    ".py",
    ".rb",
    ".pl",
    ".php",
    ".exe",
    ".bat",
    ".cmd",
    ".ps1",
    ".wasm",
    ".zip",
}

FORBIDDEN_KEYS = {
    "script",
    "scripts",
    "code",
    "eval",
    "exec",
    "dex",
    "bytecode",
    "javascript",
    "html",
    "webview",
    "command",
    "shell",
    "intent",
    "__proto__",
    "constructor",
    "prototype",
}

UNSAFE_URI_PATTERN = re.compile(r"(?i)(?:javascript|vbscript|data|file|content|intent):")
PLAIN_HTTP_PATTERN = re.compile(r"(?i)^http://")

CATEGORY_MAP = {
    "themes": ("theme", "theme.schema.json"),
    "cards": ("card", "card.schema.json"),
    "panels": ("panel", "panel.schema.json"),
}
CATEGORY_SORT_ORDER = {"theme": 0, "card": 1, "panel": 2}


class ValidationError(Exception):
    """Raised when a store file or blueprint fails validation."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_json(path: Path, max_bytes: int | None = None) -> tuple[Any, bytes]:
    raw = path.read_bytes()
    if max_bytes is not None and len(raw) > max_bytes:
        raise ValidationError(
            f"{path.relative_to(REPO_ROOT)}: file size {len(raw)} bytes exceeds limit {max_bytes} bytes"
        )
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise ValidationError(f"{path.relative_to(REPO_ROOT)}: invalid JSON ({exc})") from exc
    return data, raw


def resolve_ref(ref: str, current_schema: dict[str, Any], schemas: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if "#" in ref:
        file_part, fragment = ref.split("#", 1)
    else:
        file_part, fragment = ref, ""

    target: Any = schemas[file_part] if file_part else current_schema
    if fragment:
        if not fragment.startswith("/"):
            raise ValidationError(f"Unsupported JSON Pointer ref: {ref}")
        for part in fragment[1:].split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or part not in target:
                raise ValidationError(f"Unresolved $ref '{ref}'")
            target = target[part]
    return target


def check_json_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return (isinstance(value, (int, float)) and not isinstance(value, bool))
    if expected == "null":
        return value is None
    return False


def validate_against_schema(
    value: Any,
    schema: dict[str, Any],
    root_schema: dict[str, Any],
    schemas: dict[str, dict[str, Any]],
    path: str = "$",
) -> list[str]:
    errors: list[str] = []

    if "$ref" in schema:
        ref_schema = resolve_ref(schema["$ref"], root_schema, schemas)
        ref_root = (
            schemas[schema["$ref"].split("#", 1)[0]]
            if "#" in schema["$ref"] and schema["$ref"].split("#", 1)[0]
            else root_schema
        )
        return validate_against_schema(value, ref_schema, ref_root, schemas, path)

    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: expected constant {schema['const']!r}, got {value!r}")
        return errors

    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: value {value!r} not in allowed enum {schema['enum']}")
        return errors

    if "type" in schema:
        expected_types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(check_json_type(value, t) for t in expected_types):
            errors.append(f"{path}: expected type {expected_types}, got {type(value).__name__}")
            return errors

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: string length {len(value)} < minLength {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: string length {len(value)} > maxLength {schema['maxLength']}")
        if "pattern" in schema and re.search(schema["pattern"], value) is None:
            errors.append(f"{path}: string {value!r} does not match pattern {schema['pattern']!r}")

    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: value {value} < minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: value {value} > maximum {schema['maximum']}")

    elif isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: array length {len(value)} < minItems {schema['minItems']}")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: array length {len(value)} > maxItems {schema['maxItems']}")
        if "items" in schema:
            for idx, item in enumerate(value):
                errors.extend(
                    validate_against_schema(item, schema["items"], root_schema, schemas, f"{path}[{idx}]")
                )

    elif isinstance(value, dict):
        for req in schema.get("required", []):
            if req not in value:
                errors.append(f"{path}: missing required property '{req}'")
        props = schema.get("properties", {})
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            sub_path = f"{path}.{key}"
            if key in props:
                errors.extend(validate_against_schema(item, props[key], root_schema, schemas, sub_path))
            elif additional is False:
                errors.append(f"{path}: unexpected property '{key}'")
            elif isinstance(additional, dict):
                errors.extend(validate_against_schema(item, additional, root_schema, schemas, sub_path))

    return errors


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
            errors.append(f"{path}: unsafe URI scheme detected in {value!r}")
        if PLAIN_HTTP_PATTERN.match(value.strip()):
            errors.append(f"{path}: insecure plain http:// URL rejected ({value!r})")
    return errors


def scan_forbidden_files() -> list[str]:
    errors: list[str] = []
    allowed_script = (REPO_ROOT / "scripts" / "build_catalog.py").resolve()
    for path in REPO_ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(REPO_ROOT)
        if rel.parts[0] == ".git":
            continue
        if path.resolve() == allowed_script:
            continue
        suffix = path.suffix.lower()
        if suffix in FORBIDDEN_EXTENSIONS:
            errors.append(f"{rel}: forbidden executable/binary extension '{suffix}'")
        if rel.parts[0] == "plugins" and suffix != ".json":
            errors.append(f"{rel}: only declarative .json files are permitted under plugins/")
    return errors


def check_semantic_rules(data: dict[str, Any], rel_path: Path, expected_kind: str) -> list[str]:
    errors: list[str] = []
    expected_id = rel_path.stem
    if data.get("id") != expected_id:
        errors.append(f"{rel_path}: id '{data.get('id')}' must match filename stem '{expected_id}'")
    if data.get("kind") != expected_kind:
        errors.append(f"{rel_path}: kind '{data.get('kind')}' does not match directory kind '{expected_kind}'")

    if expected_kind == "card":
        page_ids: set[str] = set()
        for page in data.get("card", {}).get("pages", []):
            pid = page["id"]
            if pid in page_ids:
                errors.append(f"{rel_path}: duplicate card page id '{pid}'")
            page_ids.add(pid)
            block_ids: set[str] = set()
            for block in page.get("blocks", []):
                bid = block["id"]
                if bid in block_ids:
                    errors.append(f"{rel_path}: duplicate block id '{bid}' in page '{pid}'")
                block_ids.add(bid)

    if expected_kind == "panel":
        win = data.get("panel", {}).get("window", {})
        if win.get("minWidthDp", 0) > win.get("defaultWidthDp", 0):
            errors.append(f"{rel_path}: panel.window.minWidthDp exceeds defaultWidthDp")
        if win.get("minHeightDp", 0) > win.get("defaultHeightDp", 0):
            errors.append(f"{rel_path}: panel.window.minHeightDp exceeds defaultHeightDp")
        section_ids: set[str] = set()
        for sec in data.get("panel", {}).get("sections", []):
            sid = sec["id"]
            if sid in section_ids:
                errors.append(f"{rel_path}: duplicate panel section id '{sid}'")
            section_ids.add(sid)
            block_ids: set[str] = set()
            for block in sec.get("blocks", []):
                bid = block["id"]
                if bid in block_ids:
                    errors.append(f"{rel_path}: duplicate block id '{bid}' in section '{sid}'")
                block_ids.add(bid)

    preview = data.get("metadata", {}).get("preview")
    if preview:
        preview_path = REPO_ROOT / preview
        if not preview_path.is_file():
            errors.append(f"{rel_path}: referenced preview asset missing: '{preview}'")
        elif preview_path.stat().st_size > MAX_PREVIEW_BYTES:
            errors.append(
                f"{rel_path}: preview asset '{preview}' exceeds {MAX_PREVIEW_BYTES} bytes"
            )
    return errors


def load_app_release() -> tuple[dict[str, Any] | None, list[str]]:
    path = CONFIG_DIR / "app-release.json"
    if not path.is_file():
        return None, []
    try:
        data, _ = load_json(path, max_bytes=MAX_CONFIG_BYTES)
    except ValidationError as exc:
        return None, [str(exc)]
    errors = scan_forbidden_keys_and_urls(data)
    if not isinstance(data, dict):
        return None, [f"{path.relative_to(REPO_ROOT)}: must be a JSON object"]
    required = ["latestVersionCode", "latestVersionName", "releaseUrl"]
    for key in required:
        if key not in data:
            errors.append(f"{path.relative_to(REPO_ROOT)}: missing required field '{key}'")
    return data, errors


def build() -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    all_errors: list[str] = []
    all_errors.extend(scan_forbidden_files())

    schemas: dict[str, dict[str, Any]] = {}
    for schema_file in sorted(SCHEMA_DIR.glob("*.json")):
        try:
            schema_data, _ = load_json(schema_file)
            schemas[schema_file.name] = schema_data
        except ValidationError as exc:
            all_errors.append(str(exc))

    if all_errors:
        return {}, {}, all_errors

    seen_ids: dict[str, Path] = {}
    items: list[dict[str, Any]] = []
    checksum_files: dict[str, dict[str, Any]] = {}
    counts = {"total": 0, "themes": 0, "cards": 0, "panels": 0}

    for folder_name, (expected_kind, schema_name) in CATEGORY_MAP.items():
        folder = PLUGINS_DIR / folder_name
        if not folder.is_dir():
            all_errors.append(f"Missing required directory: plugins/{folder_name}")
            continue
        schema = schemas[schema_name]

        for plugin_path in sorted(folder.glob("*.json")):
            rel_path = plugin_path.relative_to(REPO_ROOT)
            try:
                data, raw = load_json(plugin_path, max_bytes=MAX_PLUGIN_BYTES)
            except ValidationError as exc:
                all_errors.append(str(exc))
                continue

            if not isinstance(data, dict):
                all_errors.append(f"{rel_path}: top-level JSON value must be an object")
                continue

            all_errors.extend(
                f"{rel_path}: {err}"
                for err in validate_against_schema(data, schema, schema, schemas)
            )
            all_errors.extend(
                f"{rel_path}: {err}" for err in scan_forbidden_keys_and_urls(data)
            )
            all_errors.extend(check_semantic_rules(data, rel_path, expected_kind))

            plugin_id = data.get("id")
            if isinstance(plugin_id, str):
                if plugin_id in seen_ids:
                    all_errors.append(
                        f"{rel_path}: duplicate plugin id '{plugin_id}' (already used by {seen_ids[plugin_id]})"
                    )
                else:
                    seen_ids[plugin_id] = rel_path

            if any(err.startswith(f"{rel_path}:") for err in all_errors):
                continue

            rel_posix = rel_path.as_posix()
            digest = sha256_bytes(raw)
            size_bytes = len(raw)
            checksum_files[rel_posix] = {"sha256": digest, "sizeBytes": size_bytes}

            meta = data["metadata"]
            entry: dict[str, Any] = {
                "id": data["id"],
                "kind": data["kind"],
                "name": data["name"],
                "version": data["version"],
                "minAppVersionCode": data["minAppVersionCode"],
                "spaceScope": data.get("spaceScope", "both"),
                "author": meta["author"],
                "summary": meta["summary"],
                "tags": meta["tags"],
                "featured": bool(meta.get("featured", False)),
                "priority": int(meta.get("priority", 0)),
                "liteModeCompatible": bool(data["liteMode"]["compatible"]),
                "path": rel_posix,
                "url": f"{BASE_URL}/{rel_posix}",
                "sizeBytes": size_bytes,
                "sha256": digest,
                "updatedAt": meta["updatedAt"],
            }

            if "preview" in meta:
                preview_rel = meta["preview"]
                preview_bytes = (REPO_ROOT / preview_rel).read_bytes()
                preview_digest = sha256_bytes(preview_bytes)
                entry["preview"] = preview_rel
                entry["previewUrl"] = f"{BASE_URL}/{preview_rel}"
                entry["previewSha256"] = preview_digest
                entry["previewSizeBytes"] = len(preview_bytes)
                checksum_files[preview_rel] = {
                    "sha256": preview_digest,
                    "sizeBytes": len(preview_bytes),
                }

            if expected_kind == "theme":
                entry["baseMode"] = data["theme"]["baseMode"]
            elif expected_kind == "card":
                entry["pageCount"] = len(data["card"]["pages"])
            elif expected_kind == "panel":
                entry["sectionCount"] = len(data["panel"]["sections"])

            items.append(entry)
            counts["total"] += 1
            counts[folder_name] += 1

    items.sort(
        key=lambda item: (
            CATEGORY_SORT_ORDER[item["kind"]],
            0 if item["featured"] else 1,
            -item["priority"],
            item["name"].lower(),
        )
    )

    generated_at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    catalog: dict[str, Any] = {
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
        catalog["appRelease"] = {
            "latestVersionCode": app_release["latestVersionCode"],
            "latestVersionName": app_release["latestVersionName"],
            "releaseUrl": app_release["releaseUrl"],
            "changelog": app_release.get("changelog", []),
            "mandatory": bool(app_release.get("mandatory", False)),
        }

    catalog_schema = schemas["catalog.schema.json"]
    all_errors.extend(
        f"catalog.json: {err}"
        for err in validate_against_schema(catalog, catalog_schema, catalog_schema, schemas)
    )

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

    # Add catalog.json's own SHA-256 into checksums.json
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
