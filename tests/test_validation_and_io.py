"""Unit tests for configuration validation, environment overrides, NEC-2, and S1P I/O."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from scripts.antenna_catalog import (
    AssetError,
    DataFormatError,
    ValidationError,
    load_catalog,
    load_env_defaults,
    validate_config,
)
from scripts.em_physics import simulate_antenna
from scripts.exporters import generate_nec2_deck, generate_s1p, parse_s1p
from scripts.theme_detect import detect_system_theme


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"antenna_type": "rhombic"},
        {"band": "2200m"},
        {"ground_type": "lunar_regolith"},
        {"feedline_type": "barbed_wire"},
        {"wire_gauge": "AWG_0"},
        {"mode": "JT99"},
        {"propagation_mode": "moonbounce"},
        {"unknown_extra_key": 123},
        {"power_watts": 0},
        {"power_watts": -10},
        {"power_watts": 2000},
        {"power_watts": float("nan")},
        {"power_watts": True},
        {"height_m": -1.0},
        {"height_m": 0.0, "antenna_type": "dipole", "ground_type": "average"},
        {"height_m": 500.0},
        {"yagi_elements": 1},
        {"yagi_elements": 9},
        {"yagi_match_ratio": "99:1"},
        {"antenna_type": "linked_wire", "linked_feed_mode": "side_fed"},
        {"antenna_type": "linked_wire", "linked_total_length_m": 10.0, "linked_active_length_m": 11.0},
        {"antenna_type": "linked_wire", "linked_total_length_m": 20.0, "linked_tap_positions_m": [10.0, 5.0]},
        {"radial_count": 0},
        {"apex_angle_deg": 30.0},
        {"grid_step_deg": 4},
        {"sweep_points": 5},
        {"frequency_mhz": 50.0, "band": "40m"},
        {"station_label": "<script>alert(1)</script>"},
        {"station_label": ""},
        {"compare": "dipole"},
        {"compare": {"compare": {"antenna_type": "dipole"}}},
        {"velocity_factor": 1.2},
        {"loop_orientation": "diagonal"},
    ],
)
def test_invalid_configs_fail_closed(catalog: dict[str, Any], bad_payload: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        validate_config(bad_payload, catalog)


def test_strict_regulatory_enforcement(catalog: dict[str, Any]) -> None:
    # Default allows 500 W on 30m with a warning.
    cfg, _ = validate_config({"band": "30m", "power_watts": 500, "mode": "SSB"}, catalog)
    res = simulate_antenna(cfg, catalog, include_exports=False)
    codes = {d["code"] for d in res["diagnostics"]}
    assert "REG_POWER_LIMIT" in codes
    assert "REG_30M_MODE" in codes

    # Strict rejects both.
    with pytest.raises(ValidationError):
        validate_config({"band": "30m", "power_watts": 500, "mode": "CW"}, catalog, strict_regulatory=True)
    with pytest.raises(ValidationError):
        validate_config({"band": "30m", "power_watts": 100, "mode": "SSB"}, catalog, strict_regulatory=True)
    with pytest.raises(ValidationError):
        validate_config({"band": "60m", "power_watts": 150, "mode": "SSB"}, catalog, strict_regulatory=True)


def test_env_defaults_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTENNA_DESIGNER_BAND", "20m")
    monkeypatch.setenv("ANTENNA_DESIGNER_POWER_WATTS", "250")
    monkeypatch.setenv("ANTENNA_DESIGNER_YAGI_ELEMENTS", "4")
    monkeypatch.setenv("ANTENNA_DESIGNER_NVIS_REFLECTOR", "true")
    env = load_env_defaults()
    assert env["band"] == "20m"
    assert env["power_watts"] == 250.0
    assert env["yagi_elements"] == 4
    assert env["nvis_reflector"] is True

    monkeypatch.setenv("ANTENNA_DESIGNER_POWER_WATTS", "not_a_number")
    with pytest.raises(ValidationError):
        load_env_defaults()


def test_missing_or_corrupted_catalog(tmp_path: Path) -> None:
    with pytest.raises(AssetError):
        load_catalog(tmp_path / "does_not_exist.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(AssetError):
        load_catalog(bad)
    incomplete = tmp_path / "incomplete.json"
    incomplete.write_text('{"catalog_version": "1.0"}', encoding="utf-8")
    with pytest.raises(AssetError):
        load_catalog(incomplete)


def test_nec2_export_cards(catalog: dict[str, Any]) -> None:
    for gnd, expected_ge, expected_gn in (
        ("free_space", "GE 0", None),
        ("perfect", "GE 1", "GN 1"),
        ("average", "GE 1", "GN 2"),
    ):
        cfg, _ = validate_config({"antenna_type": "yagi", "band": "20m", "ground_type": gnd, "yagi_elements": 3}, catalog)
        res = simulate_antenna(cfg, catalog, include_exports=False)
        deck = generate_nec2_deck(res, catalog)
        assert "CM " in deck and "CE\n" in deck
        assert deck.count("\nGW ") == 3
        assert f"\n{expected_ge}\n" in deck
        if expected_gn:
            assert expected_gn in deck
        assert "\nEX 0 " in deck and "\nFR 0 " in deck and "\nRP 0 " in deck and deck.endswith("\nEN\n")


def test_s1p_roundtrip_and_formats(repo_root: Path, tmp_path: Path, catalog: dict[str, Any]) -> None:
    sample = parse_s1p(repo_root / "assets" / "samples" / "synthetic_dipole_40m.s1p")
    assert sample["point_count"] == 21
    assert sample["z0_ohm"] == 50.0
    assert all(v >= 1.0 for v in sample["vswr"])

    cfg, _ = validate_config({"antenna_type": "dipole", "band": "40m", "sweep_points": 21, "grid_step_deg": 10}, catalog)
    res = simulate_antenna(cfg, catalog, include_exports=False)
    s1p_path = tmp_path / "out.s1p"
    s1p_path.write_text(generate_s1p(res), encoding="utf-8")
    parsed = parse_s1p(s1p_path)
    assert parsed["point_count"] == 21
    assert parsed["freq_mhz"][0] == pytest.approx(res["sweep"]["freq_mhz"][0], abs=1e-5)

    # Test MA and KHZ format.
    ma_path = tmp_path / "ma.s1p"
    ma_path.write_text("! test\n# KHZ S MA R 50\n7150 0.2 0.0\n", encoding="utf-8")
    ma = parse_s1p(ma_path)
    assert ma["freq_mhz"][0] == pytest.approx(7.15)
    assert ma["vswr"][0] == pytest.approx(1.5, abs=1e-3)

    # Test DB format.
    db_path = tmp_path / "db.s1p"
    db_path.write_text("# MHZ S DB R 50\n14.0 -20.0 0.0\n", encoding="utf-8")
    db = parse_s1p(db_path)
    assert db["return_loss_db"][0] == pytest.approx(20.0, abs=0.05)


@pytest.mark.parametrize(
    "content",
    [
        "",
        "! only comments\n# MHZ S RI R 50\n",
        "# MHZ S RI R 50\n# MHZ S RI R 50\n7.0 0.1 0.1\n",
        "# MHZ Z RI R 50\n7.0 50.0 0.0\n",
        "# MHZ S RI R -50\n7.0 0.1 0.0\n",
        "# MHZ S RI R\n7.0 0.1 0.0\n",
        "# MHZ S RI R 50\n7.0 0.1\n",
        "# MHZ S RI R 50\n7.0 abc 0.0\n",
        "# MHZ S MA R 50\n7.0 -0.2 0.0\n",
        "# MHZ S RI R 50\n-7.0 0.1 0.0\n",
        "# MHZ S DB R 50\n7.0 10000 0.0\n",
        "# GHZ S RI R 50\n1e308 0.0 0.0\n",
        "# MHZ S RI R 50\n7.0 1e308 1e308\n",
    ],
)
def test_s1p_malformed_rejected(tmp_path: Path, content: str) -> None:
    p = tmp_path / "bad.s1p"
    p.write_text(content, encoding="utf-8")
    with pytest.raises(DataFormatError):
        parse_s1p(p)


def test_s1p_point_cap_and_write_text_file_symlink(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts import exporters
    from scripts.antenna_catalog import OutputError, sanitize_token

    monkeypatch.setattr(exporters, "MAX_S1P_POINTS", 3)
    p = tmp_path / "many.s1p"
    p.write_text("# MHZ S RI R 50\n7.0 0 0\n7.1 0 0\n7.2 0 0\n7.3 0 0\n", encoding="utf-8")
    with pytest.raises(DataFormatError):
        exporters.parse_s1p(p)

    # Reflected option token is escaped and bounded.
    bad_tok = tmp_path / "tok.s1p"
    bad_tok.write_text("# MHZ S RI " + ("X" * 200) + "\n7.0 0 0\n", encoding="utf-8")
    with pytest.raises(DataFormatError) as exc:
        exporters.parse_s1p(bad_tok)
    assert "X" * 100 not in str(exc.value)
    assert "\n" not in sanitize_token("a\nb\x1b[31m")

    # write_text_file refuses symlinks and writes atomically (no leftover .tmp files).
    target = tmp_path / "victim.txt"
    target.write_text("keep", encoding="utf-8")
    link = tmp_path / "out.txt"
    link.symlink_to(target)
    with pytest.raises(OutputError):
        exporters.write_text_file(link, "overwrite")
    assert target.read_text(encoding="utf-8") == "keep"

    real_out = tmp_path / "atomic.txt"
    exporters.write_text_file(real_out, "hello", exclusive=True)
    with pytest.raises(FileExistsError):
        exporters.write_text_file(real_out, "dup", exclusive=True)
    assert list(tmp_path.glob("*.tmp")) == []


def test_theme_detect_override_and_bounded_paths(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from scripts import theme_detect

    monkeypatch.setenv("ANTENNA_DESIGNER_SYSTEM_THEME", "dark")
    assert detect_system_theme() == "dark"
    monkeypatch.setenv("ANTENNA_DESIGNER_SYSTEM_THEME", "light")
    assert detect_system_theme() == "light"

    monkeypatch.delenv("ANTENNA_DESIGNER_SYSTEM_THEME", raising=False)
    monkeypatch.delenv("GTK_THEME", raising=False)
    seen: list[list[str]] = []

    def fake_run(cmd: list[str], **_: Any) -> Any:
        seen.append(cmd)
        return type("R", (), {"returncode": 1, "stdout": ""})()

    monkeypatch.setattr(theme_detect.subprocess, "run", fake_run)
    monkeypatch.setattr(theme_detect.shutil, "which", lambda name, path=None: "/usr/bin/gsettings" if path == theme_detect.TRUSTED_LINUX_PATH else None)
    monkeypatch.setattr(theme_detect.Path, "home", staticmethod(lambda: tmp_path))
    kde = tmp_path / ".config" / "kdeglobals"
    kde.parent.mkdir(parents=True)
    # Place ColorScheme past MAX_KDEGLOBALS_BYTES so bounded read ignores it.
    kde.write_text("#" * (theme_detect.MAX_KDEGLOBALS_BYTES + 100) + "\nColorScheme=BreezeDark\n", encoding="utf-8")
    assert theme_detect._detect_linux() == "light"
    assert seen and seen[0][0] == "/usr/bin/gsettings"
    theme_detect._detect_macos()
    assert seen[-1][0] == "/usr/bin/defaults"
