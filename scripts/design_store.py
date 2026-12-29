"""Local JSON design store for predefined and user-created antenna designs.

Each design is stored as a single plain UTF-8 JSON file (`<id>.json`):
- Predefined (read-only): `assets/designs/predefined/<id>.json`
- Custom (read/write):    `designs/<id>.json` (overrideable via `--designs-dir`
                          or `ANTENNA_DESIGNER_DESIGNS_DIR`)
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.antenna_catalog import (
    AntennaDesignerError,
    AssetError,
    DataFormatError,
    OutputError,
    ValidationError,
    get_project_root,
    loads_strict_json,
    read_bounded_bytes,
    sanitize_token,
    validate_config,
)
from scripts.exporters import write_text_file

DESIGN_SCHEMA_VERSION = "1.0.0"
KIND_DESIGN = "antenna-design"
KIND_BUNDLE = "antenna-design-bundle"
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
TAG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,23}$")
NAME_PATTERN = re.compile(r"^[ -;=?-~]{1,80}$")
UTC_TIMESTAMP_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
MAX_DESCRIPTION_LEN = 500
MAX_TAGS = 12
MAX_BUNDLE_ITEMS = 100
MAX_CUSTOM_DESIGNS = 250
MAX_IMPORT_BYTES = 256 * 1024
ALLOWED_RECORD_KEYS = frozenset(
    {
        "schema_version",
        "kind",
        "id",
        "name",
        "description",
        "tags",
        "derived_from",
        "created_utc",
        "updated_utc",
        "config",
        "source",
        "readonly",
    }
)


class DesignNotFoundError(ValidationError):
    """Raised when a requested design ID does not exist."""


class DesignConflictError(ValidationError):
    """Raised when saving collides with an existing design ID."""


class DesignReadOnlyError(ValidationError):
    """Raised when attempting to modify or delete a predefined design."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_predefined_dir(root: Path | None = None) -> Path:
    return (root or get_project_root()) / "assets" / "designs" / "predefined"


def resolve_designs_dir(override: Path | None = None, *, root: Path | None = None) -> Path:
    if override is not None:
        return override.expanduser().resolve()
    env_dir = os.environ.get("ANTENNA_DESIGNER_DESIGNS_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return (root or get_project_root()) / "designs"


RESERVED_DESIGN_IDS = frozenset({"__proto__", "constructor", "prototype"})


def validate_design_id(design_id: Any) -> str:
    if not isinstance(design_id, str) or not ID_PATTERN.fullmatch(design_id) or design_id in RESERVED_DESIGN_IDS:
        raise ValidationError(
            "Field 'id' must be a lowercase slug (1 to 63 chars, [a-z0-9-], starting with a letter or digit)."
        )
    return design_id


def slugify_id(text: str, existing: set[str] | None = None) -> str:
    """Convert arbitrary text into a unique, valid lowercase design ID slug."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    base = (cleaned or "custom-antenna")[:58].rstrip("-") or "custom-antenna"
    if base in RESERVED_DESIGN_IDS:
        base = f"custom-{base}"
    taken = existing or set()
    if base not in taken:
        return base
    suffix = 2
    while True:
        cand = f"{base[: 62 - len(str(suffix))]}-{suffix}"
        if cand not in taken:
            return cand
        suffix += 1


def _validate_utc_timestamp(value: Any, field: str, default: str) -> str:
    if value is None:
        return default
    if not isinstance(value, str) or not UTC_TIMESTAMP_PATTERN.fullmatch(value):
        raise ValidationError(f"Field '{field}' must be a UTC ISO-8601 timestamp (YYYY-MM-DDTHH:MM:SSZ).")
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise ValidationError(f"Field '{field}' is not a valid UTC calendar timestamp.") from exc
    return value


def _validate_tags(raw_tags: Any) -> list[str]:
    if raw_tags is None:
        return []
    if not isinstance(raw_tags, list):
        raise ValidationError("Field 'tags' must be a list of strings.")
    if len(raw_tags) > MAX_TAGS:
        raise ValidationError(f"Field 'tags' supports at most {MAX_TAGS} items.")
    seen: set[str] = set()
    out: list[str] = []
    for item in raw_tags:
        if not isinstance(item, str) or not TAG_PATTERN.fullmatch(item):
            raise ValidationError(
                f"Invalid tag '{sanitize_token(item)}'. Tags must match [a-z0-9-] (1 to 24 chars, starting with a letter or digit)."
            )
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def validate_design_record(raw: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a single antenna-design JSON record (strips source/readonly)."""
    if not isinstance(raw, dict):
        raise ValidationError("Design record must be a JSON object.")
    unknown = sorted(set(raw.keys()) - ALLOWED_RECORD_KEYS)
    if unknown:
        shown = ", ".join(sanitize_token(k) for k in unknown[:8])
        raise ValidationError(f"Unrecognized design field(s): {shown}")

    kind = raw.get("kind", KIND_DESIGN)
    if kind != KIND_DESIGN:
        raise ValidationError(f"Expected design kind '{KIND_DESIGN}', got '{sanitize_token(kind)}'.")

    version = raw.get("schema_version", DESIGN_SCHEMA_VERSION)
    if version != DESIGN_SCHEMA_VERSION:
        raise ValidationError(f"Unsupported design schema_version '{sanitize_token(version)}'.")

    design_id = validate_design_id(raw.get("id"))
    name = raw.get("name")
    if not isinstance(name, str) or not NAME_PATTERN.fullmatch(name.strip()):
        raise ValidationError(
            "Field 'name' must be 1 to 80 printable ASCII characters (excluding '<' and '>')."
        )
    name = name.strip()

    desc = raw.get("description", "")
    if not isinstance(desc, str):
        raise ValidationError("Field 'description' must be a string.")
    if len(desc) > MAX_DESCRIPTION_LEN or any(ord(ch) > 126 or (ord(ch) < 32 and ch not in "\n\t") for ch in desc):
        raise ValidationError(
            f"Field 'description' must be printable ASCII up to {MAX_DESCRIPTION_LEN} characters."
        )

    tags = _validate_tags(raw.get("tags", []))

    derived_from = raw.get("derived_from")
    if derived_from is not None:
        derived_from = validate_design_id(derived_from)

    raw_cfg = raw.get("config")
    if not isinstance(raw_cfg, dict):
        raise ValidationError("Design field 'config' must be a JSON object.")
    cfg_clean = {k: v for k, v in raw_cfg.items() if k != "compare"}
    validated_cfg, _ = validate_config(cfg_clean, catalog)
    cfg_dict = validated_cfg.to_dict()
    if "compare" in raw_cfg and raw_cfg["compare"] is not None:
        _, comp_raw = validate_config(raw_cfg, catalog)
        if comp_raw is not None:
            comp_merged = {**cfg_dict, **comp_raw}
            comp_cfg, _ = validate_config(comp_merged, catalog)
            cfg_dict["compare"] = {k: comp_cfg.to_dict()[k] for k in comp_raw}

    now = _utc_now()
    created_utc = _validate_utc_timestamp(raw.get("created_utc"), "created_utc", now)
    updated_utc = _validate_utc_timestamp(raw.get("updated_utc"), "updated_utc", now)

    return {
        "schema_version": DESIGN_SCHEMA_VERSION,
        "kind": KIND_DESIGN,
        "id": design_id,
        "name": name,
        "description": desc,
        "tags": tags,
        "derived_from": derived_from,
        "created_utc": created_utc,
        "updated_utc": updated_utc,
        "config": cfg_dict,
    }


def strip_runtime_fields(record: dict[str, Any]) -> dict[str, Any]:
    """Return a clean shareable copy without directory-derived runtime flags."""
    return {k: v for k, v in record.items() if k not in ("source", "readonly")}


def _attach_origin(record: dict[str, Any], *, is_predefined: bool) -> dict[str, Any]:
    return {**record, "source": "predefined" if is_predefined else "custom", "readonly": is_predefined}


def _read_store_json(path: Path, allowed_dir: Path) -> Any:
    raw_bytes = read_bounded_bytes(path, MAX_IMPORT_BYTES, nofollow=True, allowed_dir=allowed_dir)
    return loads_strict_json(raw_bytes.decode("utf-8"))


def _load_design_file(
    path: Path, catalog: dict[str, Any], *, is_predefined: bool, allowed_dir: Path
) -> dict[str, Any]:
    err_cls = AssetError if is_predefined else DataFormatError
    try:
        raw = _read_store_json(path, allowed_dir)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError, DataFormatError) as exc:
        raise err_cls(f"Failed to parse design file {path.name}: {exc}") from exc
    try:
        record = validate_design_record(raw, catalog)
    except ValidationError as exc:
        raise err_cls(f"Invalid design file {path.name}: {exc}") from exc
    if record["id"] != path.stem:
        raise err_cls(
            f"Design file {path.name} has id '{record['id']}', which must match filename stem '{path.stem}'."
        )
    return _attach_origin(record, is_predefined=is_predefined)


def list_predefined_designs(catalog: dict[str, Any], *, root: Path | None = None) -> list[dict[str, Any]]:
    pre_dir = get_predefined_dir(root)
    if not pre_dir.is_dir():
        return []
    records = [_load_design_file(p, catalog, is_predefined=True, allowed_dir=pre_dir) for p in sorted(pre_dir.glob("*.json"))]
    order = {ant_id: idx for idx, ant_id in enumerate(catalog["antennas"].keys())}
    records.sort(key=lambda r: (order.get(r["config"]["antenna_type"], 999), r["name"].lower()))
    return records


def list_designs(
    catalog: dict[str, Any], *, designs_dir: Path | None = None, root: Path | None = None
) -> list[dict[str, Any]]:
    """Return merged predefined (read-only) and custom designs from disk."""
    predefined = list_predefined_designs(catalog, root=root)
    pre_ids = {r["id"] for r in predefined}

    custom_dir = resolve_designs_dir(designs_dir, root=root)
    custom: list[dict[str, Any]] = []
    if custom_dir.is_dir():
        for path in sorted(custom_dir.glob("*.json")):
            rec = _load_design_file(path, catalog, is_predefined=False, allowed_dir=custom_dir)
            if rec["id"] in pre_ids:
                raise DataFormatError(
                    f"Custom design {path.name} uses reserved predefined id '{rec['id']}'. Rename the file or import with a new id."
                )
            custom.append(rec)
    custom.sort(key=lambda r: r["name"].lower())
    return predefined + custom


def get_design(
    design_id: str, catalog: dict[str, Any], *, designs_dir: Path | None = None, root: Path | None = None
) -> dict[str, Any]:
    """Fetch a single predefined or custom design by validated slug ID."""
    clean_id = validate_design_id(design_id)
    pre_dir = get_predefined_dir(root)
    pre_path = pre_dir / f"{clean_id}.json"
    if pre_path.is_symlink() or pre_path.is_file():
        return _load_design_file(pre_path, catalog, is_predefined=True, allowed_dir=pre_dir)
    custom_dir = resolve_designs_dir(designs_dir, root=root)
    custom_path = custom_dir / f"{clean_id}.json"
    if custom_path.is_symlink() or custom_path.is_file():
        return _load_design_file(custom_path, catalog, is_predefined=False, allowed_dir=custom_dir)
    raise DesignNotFoundError(f"Design '{clean_id}' not found.")


def _count_custom_files(custom_dir: Path) -> int:
    if not custom_dir.is_dir():
        return 0
    return sum(1 for _ in custom_dir.glob("*.json"))


def _atomic_write_json(path: Path, obj: dict[str, Any], *, exclusive: bool = False) -> None:
    try:
        payload = json.dumps(obj, indent=2, ensure_ascii=True, allow_nan=False) + "\n"
    except (TypeError, ValueError) as exc:
        raise OutputError(f"Failed to serialize design file {path.name}: {exc}") from exc
    write_text_file(path, payload, exclusive=exclusive)


def save_custom_design(
    raw_record: dict[str, Any],
    catalog: dict[str, Any],
    *,
    designs_dir: Path | None = None,
    overwrite: bool = False,
    root: Path | None = None,
    max_custom_designs: int | None = None,
    reset_created_utc: bool = False,
) -> dict[str, Any]:
    """Validate and atomically write a custom design to `designs/<id>.json`."""
    record = validate_design_record(raw_record, catalog)
    design_id = record["id"]

    pre_path = get_predefined_dir(root) / f"{design_id}.json"
    if pre_path.is_symlink() or pre_path.is_file():
        raise DesignReadOnlyError(
            f"Design '{design_id}' is a read-only predefined design. Duplicate it with a new id to save changes."
        )

    custom_dir = resolve_designs_dir(designs_dir, root=root)
    target = custom_dir / f"{design_id}.json"
    if target.is_symlink():
        raise DataFormatError(f"Design file {target.name} is a symlink and cannot be accessed.")

    limit = MAX_CUSTOM_DESIGNS if max_custom_designs is None else max_custom_designs
    now = _utc_now()
    if target.is_file():
        if not overwrite:
            raise DesignConflictError(f"Custom design '{design_id}' already exists.")
        try:
            prev = _read_store_json(target, custom_dir)
            if isinstance(prev, dict) and prev.get("created_utc") is not None:
                record["created_utc"] = _validate_utc_timestamp(prev["created_utc"], "created_utc", record["created_utc"])
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError, AntennaDesignerError):
            pass
    else:
        if _count_custom_files(custom_dir) >= limit:
            raise ValidationError(f"Custom design limit ({limit}) reached. Delete unused designs before adding more.")
        if reset_created_utc:
            record["created_utc"] = now

    record["updated_utc"] = now
    try:
        _atomic_write_json(target, strip_runtime_fields(record), exclusive=not overwrite)
    except FileExistsError as exc:
        raise DesignConflictError(f"Custom design '{design_id}' already exists.") from exc
    return _attach_origin(record, is_predefined=False)


def duplicate_design(
    source_id: str,
    catalog: dict[str, Any],
    *,
    new_id: str | None = None,
    new_name: str | None = None,
    config_overrides: dict[str, Any] | None = None,
    designs_dir: Path | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Clone an existing predefined or custom design into a new custom JSON file."""
    src = get_design(source_id, catalog, designs_dir=designs_dir, root=root)
    existing_ids = {r["id"] for r in list_designs(catalog, designs_dir=designs_dir, root=root)}
    target_name = (new_name or f"{src['name'][:72]} (Copy)").strip()
    target_id = validate_design_id(new_id) if new_id else slugify_id(f"{src['id']}-copy", existing_ids)
    merged_cfg = {**src["config"], **(config_overrides or {})}
    if not config_overrides or "station_label" not in config_overrides:
        merged_cfg["station_label"] = f"SYNTH-{target_id.upper()[:48]}"
    now = _utc_now()
    clone = {
        "schema_version": DESIGN_SCHEMA_VERSION,
        "kind": KIND_DESIGN,
        "id": target_id,
        "name": target_name,
        "description": src.get("description", ""),
        "tags": list(src.get("tags", [])),
        "derived_from": src["id"],
        "created_utc": now,
        "updated_utc": now,
        "config": merged_cfg,
    }
    return save_custom_design(clone, catalog, designs_dir=designs_dir, overwrite=False, root=root)


def delete_custom_design(
    design_id: str, catalog: dict[str, Any], *, designs_dir: Path | None = None, root: Path | None = None
) -> Path:
    """Delete a custom `designs/<id>.json` file; refuses predefined designs."""
    clean_id = validate_design_id(design_id)
    pre_path = get_predefined_dir(root) / f"{clean_id}.json"
    if pre_path.is_symlink() or pre_path.is_file():
        raise DesignReadOnlyError(f"Design '{clean_id}' is a read-only predefined design and cannot be deleted.")
    target = resolve_designs_dir(designs_dir, root=root) / f"{clean_id}.json"
    if target.is_symlink():
        raise DataFormatError(f"Design file {target.name} is a symlink and cannot be deleted.")
    if not target.is_file():
        raise DesignNotFoundError(f"Custom design '{clean_id}' not found.")
    try:
        target.unlink()
    except OSError as exc:
        raise OutputError(f"Failed to delete design file {target.name}: {exc.strerror or exc}") from exc
    return target


def normalize_import_payload(
    raw: Any, catalog: dict[str, Any], *, fallback_stem: str = "imported-design"
) -> list[dict[str, Any]]:
    """Accept an antenna-design, antenna-design-bundle, or legacy flat DesignConfig dict."""
    if not isinstance(raw, dict):
        raise ValidationError("Imported JSON must be an object.")
    kind = raw.get("kind")
    if kind == KIND_BUNDLE:
        items = raw.get("designs")
        if not isinstance(items, list) or not items:
            raise ValidationError("Bundle field 'designs' must be a non-empty list.")
        if len(items) > MAX_BUNDLE_ITEMS:
            raise ValidationError(f"Bundle exceeds maximum of {MAX_BUNDLE_ITEMS} designs.")
        return [validate_design_record(item, catalog) for item in items]
    if kind == KIND_DESIGN or "config" in raw:
        return [validate_design_record(raw, catalog)]
    # Legacy flat DesignConfig (such as assets/samples/*.json).
    cfg, _ = validate_config(raw, catalog)
    label = cfg.station_label or fallback_stem
    wrapped = {
        "schema_version": DESIGN_SCHEMA_VERSION,
        "kind": KIND_DESIGN,
        "id": slugify_id(fallback_stem),
        "name": label[:80],
        "description": f"Imported {cfg.band} {cfg.antenna_type} design.",
        "tags": [cfg.band.lower().replace(".", "-"), "imported"],
        "derived_from": None,
        "config": raw,
    }
    return [validate_design_record(wrapped, catalog)]


def import_designs(
    raw: Any,
    catalog: dict[str, Any],
    *,
    conflict: str = "rename",
    fallback_stem: str = "imported-design",
    designs_dir: Path | None = None,
    root: Path | None = None,
    max_custom_designs: int | None = None,
) -> list[dict[str, Any]]:
    """Validate and import one or more designs into `designs/`."""
    if conflict not in ("rename", "reject", "overwrite"):
        raise ValidationError("Import conflict policy must be 'rename', 'reject', or 'overwrite'.")
    incoming = normalize_import_payload(raw, catalog, fallback_stem=fallback_stem)
    existing = list_designs(catalog, designs_dir=designs_dir, root=root)
    existing_ids = {r["id"] for r in existing}
    pre_ids = {r["id"] for r in existing if r["readonly"]}

    # Plan resolutions and enforce the cumulative custom-design cap before writing any file.
    planned: list[tuple[dict[str, Any], bool]] = []
    planned_ids = set(existing_ids)
    new_count = 0
    for rec in incoming:
        cand = dict(rec)
        overwrite = False
        if cand["id"] in planned_ids:
            if conflict == "reject":
                raise DesignConflictError(f"Import collision on design id '{cand['id']}'.")
            if conflict == "overwrite" and cand["id"] not in pre_ids:
                overwrite = True
            else:
                new_id = slugify_id(cand["id"], planned_ids)
                cand["id"] = new_id
                cand["name"] = f"{cand['name'][:70]} (Import)"
        if not overwrite:
            new_count += 1
        planned_ids.add(cand["id"])
        planned.append((cand, overwrite))

    limit = MAX_CUSTOM_DESIGNS if max_custom_designs is None else max_custom_designs
    current_custom = _count_custom_files(resolve_designs_dir(designs_dir, root=root))
    if current_custom + new_count > limit:
        raise ValidationError(
            f"Import would exceed custom design limit ({limit}): {current_custom} existing + {new_count} new."
        )

    saved: list[dict[str, Any]] = []
    for cand, overwrite in planned:
        saved.append(
            save_custom_design(
                cand,
                catalog,
                designs_dir=designs_dir,
                overwrite=overwrite,
                root=root,
                max_custom_designs=limit,
            )
        )
    return saved


def build_bundle_export(designs: list[dict[str, Any]]) -> dict[str, Any]:
    """Serialize a list of designs into a shareable antenna-design-bundle object."""
    return {
        "schema_version": DESIGN_SCHEMA_VERSION,
        "kind": KIND_BUNDLE,
        "exported_utc": _utc_now(),
        "designs": [strip_runtime_fields(d) for d in designs],
    }


def load_json_file(path: Path, *, max_bytes: int = MAX_IMPORT_BYTES, nofollow: bool = False) -> Any:
    """Read and parse a UTF-8 RFC 8259 JSON file with a single-open size guard."""
    try:
        raw_bytes = read_bounded_bytes(path, max_bytes, nofollow=nofollow)
        return loads_strict_json(raw_bytes.decode("utf-8"))
    except FileNotFoundError as exc:
        raise ValidationError(f"JSON file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValidationError(
            f"Malformed JSON in {path.name} (line {exc.lineno}, col {exc.colno}): {exc.msg}"
        ) from exc
    except (ValueError, RecursionError) as exc:
        raise ValidationError(f"Invalid JSON in {path.name}: {exc}") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise ValidationError(f"Unable to read JSON file {path.name}: {exc}") from exc
