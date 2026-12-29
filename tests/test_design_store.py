"""Unit tests for the local JSON antenna design store (predefined + custom CRUD)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from scripts.antenna_catalog import DataFormatError, ValidationError, validate_config
from scripts.em_physics import simulate_antenna
from scripts.design_store import (
    DesignConflictError,
    DesignNotFoundError,
    DesignReadOnlyError,
    build_bundle_export,
    delete_custom_design,
    duplicate_design,
    get_design,
    import_designs,
    list_designs,
    list_predefined_designs,
    normalize_import_payload,
    save_custom_design,
    slugify_id,
)


def _sample_record(design_id: str = "my-40m-dipole", name: str = "My 40m Dipole") -> dict[str, Any]:
    return {
        "schema_version": "1.0.0",
        "kind": "antenna-design",
        "id": design_id,
        "name": name,
        "description": "Synthetic custom 40m dipole for portable operation.",
        "tags": ["hf", "40m", "portable"],
        "derived_from": None,
        "config": {
            "station_label": "SYNTH-MY-40M",
            "antenna_type": "dipole",
            "band": "40m",
            "frequency_mhz": 7.074,
            "height_m": 12.0,
            "power_watts": 20.0,
            "mode": "FT8",
            "ground_type": "average",
            "propagation_mode": "nvis",
            "feedline_type": "RG-8X",
            "feedline_length_m": 15.0,
            "wire_gauge": "AWG_18",
        },
    }


def test_predefined_designs_load_and_are_readonly(catalog: dict[str, Any]) -> None:
    pre = list_predefined_designs(catalog)
    assert len(pre) == 74
    ids = {r["id"] for r in pre}
    for orig in (
        "dipole-40m-ref", "inverted-v-40m-ref", "vertical-20m-ref", "efhw-40m-ref",
        "nvis-80m-ref", "yagi-20m-3el-ref", "ocfd-40m-ref", "delta-loop-40m-ref",
    ):
        assert orig in ids, f"Missing original predefined ID {orig}"
    topos = {r["config"]["antenna_type"] for r in pre}
    assert topos == set(catalog["antennas"].keys())
    bands = {r["config"]["band"] for r in pre}
    assert {"10m", "12m", "15m", "17m", "20m", "30m", "40m", "60m", "80m", "160m"}.issubset(bands)
    for rec in pre:
        assert rec["source"] == "predefined"
        assert rec["readonly"] is True
        assert rec["kind"] == "antenna-design"
        cfg, _ = validate_config({**rec["config"], "grid_step_deg": 10, "sweep_points": 21}, catalog)
        sim = simulate_antenna(cfg, catalog, include_exports=False)
        reg_warns = [d["code"] for d in sim["diagnostics"] if d["code"].startswith("REG_")]
        assert not reg_warns, f"{rec['id']} triggered regulatory warnings: {reg_warns}"


def test_custom_save_duplicate_update_and_delete(tmp_path: Path, catalog: dict[str, Any]) -> None:
    d_dir = tmp_path / "designs"
    saved = save_custom_design(_sample_record(), catalog, designs_dir=d_dir)
    assert saved["source"] == "custom" and saved["readonly"] is False
    assert (d_dir / "my-40m-dipole.json").is_file()

    # Spoofed readonly/source flags in input are ignored on disk and on reload.
    spoof = {**_sample_record("spoof-test", "Spoof Test"), "readonly": True, "source": "predefined"}
    reloaded = save_custom_design(spoof, catalog, designs_dir=d_dir)
    assert reloaded["readonly"] is False and reloaded["source"] == "custom"
    raw_disk = json.loads((d_dir / "spoof-test.json").read_text(encoding="utf-8"))
    assert "readonly" not in raw_disk and "source" not in raw_disk

    # Duplicate a predefined design with overrides.
    dup = duplicate_design(
        "yagi-20m-3el-ref",
        catalog,
        new_id="yagi-20m-5el-dx",
        new_name="20m 5-Element DX Yagi",
        config_overrides={"yagi_elements": 5, "power_watts": 500.0},
        designs_dir=d_dir,
    )
    assert dup["derived_from"] == "yagi-20m-3el-ref"
    assert dup["config"]["yagi_elements"] == 5
    assert dup["config"]["power_watts"] == 500.0

    # List contains 74 predefined + 3 custom.
    all_recs = list_designs(catalog, designs_dir=d_dir)
    assert len(all_recs) == 77
    assert get_design("yagi-20m-5el-dx", catalog, designs_dir=d_dir)["name"] == "20m 5-Element DX Yagi"

    # Overwrite rejected by default, allowed with overwrite=True, preserving created_utc.
    with pytest.raises(DesignConflictError):
        save_custom_design(_sample_record("my-40m-dipole", "Changed"), catalog, designs_dir=d_dir)
    updated = save_custom_design(
        _sample_record("my-40m-dipole", "My Updated Dipole"), catalog, designs_dir=d_dir, overwrite=True
    )
    assert updated["name"] == "My Updated Dipole"
    assert updated["created_utc"] == saved["created_utc"]

    # Delete removes the file on disk.
    removed = delete_custom_design("my-40m-dipole", catalog, designs_dir=d_dir)
    assert not removed.exists()
    with pytest.raises(DesignNotFoundError):
        get_design("my-40m-dipole", catalog, designs_dir=d_dir)


def test_predefined_cannot_be_overwritten_or_deleted(tmp_path: Path, catalog: dict[str, Any]) -> None:
    d_dir = tmp_path / "designs"
    with pytest.raises(DesignReadOnlyError):
        save_custom_design(_sample_record("dipole-40m-ref", "Override"), catalog, designs_dir=d_dir, overwrite=True)
    with pytest.raises(DesignReadOnlyError):
        delete_custom_design("dipole-40m-ref", catalog, designs_dir=d_dir)


@pytest.mark.parametrize("bad_id", ["../evil", "a/b", "UpperCase", "-leading", "has.dot", "has space", ""])
def test_invalid_and_traversal_ids_rejected(tmp_path: Path, catalog: dict[str, Any], bad_id: str) -> None:
    with pytest.raises(ValidationError):
        save_custom_design(_sample_record(bad_id, "Bad ID"), catalog, designs_dir=tmp_path)
    with pytest.raises(ValidationError):
        get_design(bad_id, catalog, designs_dir=tmp_path)


def test_hostile_name_and_mismatched_stem_rejected(tmp_path: Path, catalog: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        save_custom_design(_sample_record("xss-test", "<script>alert(1)</script>"), catalog, designs_dir=tmp_path)

    # Manual drop with id != filename stem fails closed.
    bad_file = tmp_path / "wrong-name.json"
    bad_file.write_text(json.dumps(_sample_record("different-id", "Mismatch")), encoding="utf-8")
    with pytest.raises(DataFormatError):
        list_designs(catalog, designs_dir=tmp_path)


def test_import_single_bundle_and_legacy_sample(repo_root: Path, tmp_path: Path, catalog: dict[str, Any]) -> None:
    d_dir = tmp_path / "designs"

    # Legacy flat sample file.
    legacy = json.loads((repo_root / "assets" / "samples" / "vertical_20m_qrp.json").read_text(encoding="utf-8"))
    norm = normalize_import_payload(legacy, catalog, fallback_stem="vertical_20m_qrp")
    assert len(norm) == 1 and norm[0]["id"] == "vertical-20m-qrp"

    saved_legacy = import_designs(legacy, catalog, fallback_stem="vertical_20m_qrp", designs_dir=d_dir)
    assert len(saved_legacy) == 1 and (d_dir / "vertical-20m-qrp.json").is_file()

    # Export bundle and re-import with rename conflict policy.
    bundle = build_bundle_export([get_design("dipole-40m-ref", catalog, designs_dir=d_dir), saved_legacy[0]])
    assert bundle["kind"] == "antenna-design-bundle" and len(bundle["designs"]) == 2
    reimported = import_designs(bundle, catalog, conflict="rename", designs_dir=d_dir)
    assert len(reimported) == 2
    assert all(r["id"] not in ("dipole-40m-ref", "vertical-20m-qrp") for r in reimported)

    # Reject policy raises on collision.
    with pytest.raises(DesignConflictError):
        import_designs(bundle, catalog, conflict="reject", designs_dir=d_dir)


def test_slugify_collision_resolution() -> None:
    taken = {"field-dipole", "field-dipole-2"}
    assert slugify_id("Field Dipole!", taken) == "field-dipole-3"


def test_roundtrip_linked_wire_and_custom_yagi(tmp_path: Path, catalog: dict[str, Any]) -> None:
    d_dir = tmp_path / "designs"
    lw_dup = duplicate_design(
        "linked-wire-40m-ref",
        catalog,
        new_id="my-linked-wire",
        new_name="My Linked Wire",
        config_overrides={"linked_feed_mode": "center_fed", "linked_active_length_m": 10.0},
        designs_dir=d_dir,
    )
    lw_re = get_design("my-linked-wire", catalog, designs_dir=d_dir)
    assert lw_re["config"]["linked_feed_mode"] == "center_fed"
    assert lw_re["config"]["linked_total_length_m"] == lw_dup["config"]["linked_total_length_m"]
    assert lw_re["config"]["linked_active_length_m"] == 10.0

    yagi_dup = duplicate_design(
        "yagi-20m-dual-driven-ref",
        catalog,
        new_id="my-dual-yagi",
        new_name="My Dual Yagi",
        designs_dir=d_dir,
    )
    yagi_re = get_design("my-dual-yagi", catalog, designs_dir=d_dir)
    assert len(yagi_re["config"]["yagi_custom_elements"]) == len(yagi_dup["config"]["yagi_custom_elements"]) == 4
    assert yagi_re["config"]["yagi_match_ratio"] == "auto"


@pytest.mark.parametrize("bad_ts", ["", "not-a-date", "2026-02-30T12:00:00Z", "2026-01-01T00:00:00+00:00", 123, "2026-01-01T00:00:00Z\n"])
def test_invalid_timestamps_rejected(tmp_path: Path, catalog: dict[str, Any], bad_ts: Any) -> None:
    rec = {**_sample_record("ts-test", "TS Test"), "created_utc": bad_ts}
    with pytest.raises(ValidationError):
        save_custom_design(rec, catalog, designs_dir=tmp_path)


def test_custom_design_cap_symlinks_and_strict_json(tmp_path: Path, catalog: dict[str, Any]) -> None:
    from scripts.design_store import load_json_file

    d_dir = tmp_path / "designs"
    save_custom_design(_sample_record("cap-1", "Cap 1"), catalog, designs_dir=d_dir, max_custom_designs=2)
    save_custom_design(_sample_record("cap-2", "Cap 2"), catalog, designs_dir=d_dir, max_custom_designs=2)
    with pytest.raises(ValidationError):
        save_custom_design(_sample_record("cap-3", "Cap 3"), catalog, designs_dir=d_dir, max_custom_designs=2)
    # Overwrite of existing entry still succeeds at the cap.
    save_custom_design(_sample_record("cap-2", "Cap 2 Upd"), catalog, designs_dir=d_dir, overwrite=True, max_custom_designs=2)

    # Non-dict existing file during overwrite does not crash with AttributeError.
    (d_dir / "cap-2.json").write_text("[1, 2, 3]", encoding="utf-8")
    upd = save_custom_design(_sample_record("cap-2", "Cap 2 Fixed"), catalog, designs_dir=d_dir, overwrite=True, max_custom_designs=2)
    assert upd["name"] == "Cap 2 Fixed"

    # Batch import exceeding cap fails before writing any file.
    d_dir2 = tmp_path / "designs_batch"
    bundle = {
        "schema_version": "1.0.0",
        "kind": "antenna-design-bundle",
        "designs": [_sample_record("b-1", "B 1"), _sample_record("b-2", "B 2"), _sample_record("b-3", "B 3")],
    }
    with pytest.raises(ValidationError):
        import_designs(bundle, catalog, designs_dir=d_dir2, max_custom_designs=2)
    assert not d_dir2.exists() or list(d_dir2.glob("*.json")) == []

    # Symlinks inside designs/ are rejected without leaking target contents.
    secret = tmp_path / "secret.json"
    secret.write_text('{"top_secret_key": 1}', encoding="utf-8")
    d_sym = tmp_path / "designs_sym"
    d_sym.mkdir()
    (d_sym / "evil-link.json").symlink_to(secret)
    with pytest.raises(DataFormatError) as exc_sym:
        get_design("evil-link", catalog, designs_dir=d_sym)
    assert "top_secret_key" not in str(exc_sym.value)
    with pytest.raises(DataFormatError):
        list_designs(catalog, designs_dir=d_sym)
    with pytest.raises(DataFormatError):
        save_custom_design(_sample_record("evil-link", "Evil"), catalog, designs_dir=d_sym, overwrite=True)
    with pytest.raises(DataFormatError):
        delete_custom_design("evil-link", catalog, designs_dir=d_sym)

    # Strict JSON rejects NaN, deep nesting, oversized files, and huge integer literals.
    for name, raw in (
        ("nan.json", '{"x": NaN}'),
        ("deep.json", "[" * 1500 + "]" * 1500),
        ("bigint.json", '{"x": ' + "9" * 5000 + "}"),
    ):
        p = tmp_path / name
        p.write_text(raw, encoding="utf-8")
        with pytest.raises(ValidationError):
            load_json_file(p)
    big = tmp_path / "big.json"
    big.write_text('{"a": "' + "x" * 1024 + '"}', encoding="utf-8")
    with pytest.raises(DataFormatError):
        load_json_file(big, max_bytes=128)
