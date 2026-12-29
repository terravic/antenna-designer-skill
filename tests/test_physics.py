"""Unit tests verifying electromagnetic physics against canonical RF benchmarks."""

from __future__ import annotations

import json
import math
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from scripts.antenna_catalog import ValidationError, validate_config
from scripts.design_store import list_predefined_designs
from scripts.em_physics import (
    EULER_GAMMA,
    _compute_l_network,
    _compute_rf_safety,
    _feedline_loss_and_input_vswr,
    build_designs_bundle,
    compute_height_sweep,
    fresnel_reflection,
    si_ci,
    simulate_antenna,
)


def _run(catalog: dict[str, Any], raw: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    cfg, _ = validate_config(raw, catalog)
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        return simulate_antenna(cfg, catalog, include_exports=False, **kwargs)


def test_si_ci_known_values_and_continuity() -> None:
    si_2pi, ci_2pi = si_ci(2.0 * math.pi)
    r11 = 30.0 * (EULER_GAMMA + math.log(2.0 * math.pi) - ci_2pi)
    x11 = 30.0 * si_2pi
    assert r11 == pytest.approx(73.130, abs=0.01)
    assert x11 == pytest.approx(42.545, abs=0.01)
    # Odd symmetry of Si.
    si_neg, _ = si_ci(-2.0)
    si_pos, _ = si_ci(2.0)
    assert si_neg == pytest.approx(-si_pos, abs=1e-10)
    # Continuity across the quadrature-to-asymptotic boundary (x = 30).
    s_lo, c_lo = si_ci(29.999)
    s_hi, c_hi = si_ci(30.001)
    assert abs(s_hi - s_lo) < 1e-3
    assert abs(c_hi - c_lo) < 1e-3


def test_fresnel_reflection_limits(catalog: dict[str, Any]) -> None:
    elev = np.radians(np.array([0.0, 15.0, 30.0, 60.0, 90.0]))
    gh_fs, gv_fs = fresnel_reflection(elev, 14.0, catalog["grounds"]["free_space"])
    assert np.allclose(gh_fs, 0.0)
    assert np.allclose(gv_fs, 0.0)

    gh_pec, gv_pec = fresnel_reflection(elev, 14.0, catalog["grounds"]["perfect"])
    assert np.allclose(gh_pec, -1.0)
    assert np.allclose(gv_pec, 1.0)

    gh_avg, gv_avg = fresnel_reflection(elev, 14.0, catalog["grounds"]["average"])
    assert np.all(np.abs(gh_avg) <= 1.0 + 1e-12)
    assert np.all(np.abs(gv_avg) <= 1.0 + 1e-12)
    # Grazing incidence over finite ground: Gamma_V(0) = -1 (horizon null).
    assert gv_avg[0] == pytest.approx(-1.0 + 0.0j, abs=1e-6)
    # Normal incidence (zenith): 1 + Gamma_H == 1 - Gamma_V.
    assert (1.0 + gh_avg[-1]) == pytest.approx(1.0 - gv_avg[-1], abs=1e-6)


def test_dipole_benchmarks(catalog: dict[str, Any]) -> None:
    fs = _run(catalog, {"antenna_type": "dipole", "band": "20m", "ground_type": "free_space"})
    s_fs = fs["summary"]
    assert 1.8 <= s_fs["peak_gain_dbi"] <= 2.2
    assert s_fs["takeoff_angle_deg"] == 0.0
    assert 65.0 <= s_fs["feed_r_ohm"] <= 75.0
    assert abs(s_fs["feed_x_ohm"]) < 2.0

    half_wl = _run(
        catalog,
        {
            "antenna_type": "dipole",
            "band": "40m",
            "frequency_mhz": 7.15,
            "height_m": 20.96,
            "ground_type": "average",
        },
    )
    assert half_wl["summary"]["takeoff_angle_deg"] == pytest.approx(30.0, abs=5.0)
    assert 6.5 <= half_wl["summary"]["peak_gain_dbi"] <= 8.0


def test_vertical_benchmarks(catalog: dict[str, Any]) -> None:
    pec = _run(catalog, {"antenna_type": "vertical", "band": "20m", "ground_type": "perfect", "height_m": 0.0})
    salt = _run(catalog, {"antenna_type": "vertical", "band": "20m", "ground_type": "salt_water", "height_m": 0.0, "radial_count": 32})
    avg16 = _run(catalog, {"antenna_type": "vertical", "band": "20m", "ground_type": "average", "height_m": 0.0, "radial_count": 16})
    avg2 = _run(catalog, {"antenna_type": "vertical", "band": "20m", "ground_type": "average", "height_m": 0.0, "radial_count": 2})

    assert pec["summary"]["peak_gain_dbi"] == pytest.approx(5.15, abs=0.25)
    assert pec["summary"]["takeoff_angle_deg"] == 0.0
    assert pec["summary"]["peak_gain_dbi"] > salt["summary"]["peak_gain_dbi"] > avg16["summary"]["peak_gain_dbi"]
    assert salt["summary"]["takeoff_angle_deg"] < avg16["summary"]["takeoff_angle_deg"]
    assert avg16["summary"]["radiation_efficiency_pct"] > avg2["summary"]["radiation_efficiency_pct"]
    assert any(d["code"] == "PHYS_FEW_RADIALS" for d in avg2["diagnostics"])


def test_efhw_and_high_voltage_warning(catalog: dict[str, Any]) -> None:
    res = _run(catalog, {"antenna_type": "efhw", "band": "40m", "height_m": 14.0, "power_watts": 1500.0})
    s = res["summary"]
    assert 1800.0 <= s["raw_feed_r_ohm"] <= 4000.0
    assert 35.0 <= s["feed_r_ohm"] <= 85.0
    assert s["radiation_efficiency_pct"] >= 75.0
    assert res["current_profile"]["max_voltage_peak_v"] > 2000.0
    assert any(d["code"] in ("SAFE_HIGH_VOLTAGE", "SAFE_EXTREME_VOLTAGE") for d in res["diagnostics"])
    assert [h["order"] for h in res["harmonics"]] == [1, 2, 3, 4]


def test_nvis_benchmarks_and_frequency_warning(catalog: dict[str, Any]) -> None:
    no_ref = _run(catalog, {"antenna_type": "nvis", "band": "80m", "height_m": 12.0, "nvis_reflector": False})
    with_ref = _run(catalog, {"antenna_type": "nvis", "band": "80m", "height_m": 12.0, "nvis_reflector": True})
    assert no_ref["summary"]["takeoff_angle_deg"] == 90.0
    assert with_ref["summary"]["takeoff_angle_deg"] == 90.0
    assert with_ref["summary"]["peak_gain_dbi"] > no_ref["summary"]["peak_gain_dbi"]
    assert with_ref["summary"]["propagation_capture_pct"] > 30.0

    high_f = _run(catalog, {"antenna_type": "nvis", "band": "20m", "propagation_mode": "nvis"})
    assert any(d["code"] == "PROP_NVIS_FREQ" for d in high_f["diagnostics"])


def test_yagi_gain_monotonic_and_directivity(catalog: dict[str, Any]) -> None:
    gains = []
    for n_el in (2, 3, 4, 5, 6):
        res = _run(
            catalog,
            {"antenna_type": "yagi", "band": "20m", "ground_type": "free_space", "yagi_elements": n_el},
        )
        s = res["summary"]
        gains.append(s["peak_gain_dbi"])
        assert s["fb_ratio_db"] >= 10.0
        assert res["geometry"]["wire_count"] == n_el
        assert s["transformer_ratio"] == "1:2"
    assert gains == sorted(gains)
    assert gains[-1] - gains[0] >= 3.5


def test_l_network_matching_exactness() -> None:
    freq_mhz = 14.175
    omega = 2.0 * math.pi * freq_mhz * 1e6
    z0 = 50.0
    for z_load in (complex(22.0, -18.0), complex(22.0, 15.0), complex(115.0, 35.0), complex(115.0, -40.0), complex(50.0, 25.0)):
        match = _compute_l_network(z_load, z0, freq_mhz)
        assert match["solutions"]
        for sol in match["solutions"]:
            x_ser = sol["series_component"]["reactance_ohm"]
            x_shu = sol["shunt_component"]["reactance_ohm"]
            if sol["shunt_side"] == "None":
                z_in = z_load + complex(0.0, x_ser)
            elif sol["shunt_side"] == "Source (TX)":
                z_a = z_load + complex(0.0, x_ser)
                y_in = (1.0 / z_a) + (1.0 / complex(0.0, x_shu))
                z_in = 1.0 / y_in
            else:
                y_a = (1.0 / z_load) + (1.0 / complex(0.0, x_shu))
                z_in = (1.0 / y_a) + complex(0.0, x_ser)
            assert z_in.real == pytest.approx(z0, abs=0.2)
            assert abs(z_in.imag) < 0.25
            # Verify component unit conversions are consistent with reactance.
            for comp in (sol["series_component"], sol["shunt_component"]):
                if comp["kind"] == "Inductor":
                    assert omega * comp["value"] * 1e-6 == pytest.approx(comp["reactance_ohm"], rel=1e-2)
                elif comp["kind"] == "Capacitor":
                    assert -1.0 / (omega * comp["value"] * 1e-12) == pytest.approx(comp["reactance_ohm"], rel=1e-2)


def test_feedline_loss_and_oet65(catalog: dict[str, Any]) -> None:
    rg58 = catalog["feedlines"]["RG-58"]
    lmr400 = catalog["feedlines"]["LMR-400"]
    m1, a1, t1, in1 = _feedline_loss_and_input_vswr(1.0, 28.4, rg58, 30.0)
    m2, a2, t2, in2 = _feedline_loss_and_input_vswr(4.0, 28.4, rg58, 30.0)
    m3, _, _, _ = _feedline_loss_and_input_vswr(1.0, 28.4, lmr400, 30.0)
    assert a1 == pytest.approx(0.0, abs=1e-12) and in1 == 1.0
    assert a2 > 0.0 and t2 > t1 and in2 < 4.0
    assert m1 > m3

    rf_160 = _compute_rf_safety(100.0, 2.15, 1.9, False)
    rf_20 = _compute_rf_safety(100.0, 2.15, 14.0, False)
    rf_20_4x = _compute_rf_safety(400.0, 2.15, 14.0, False)
    rf_2m = _compute_rf_safety(100.0, 2.15, 146.0, False)
    rf_70 = _compute_rf_safety(100.0, 2.15, 435.0, False)
    assert rf_160["controlled_mpe_mw_cm2"] == 100.0
    assert rf_20["uncontrolled_mpe_mw_cm2"] == pytest.approx(180.0 / 196.0, rel=1e-3)
    assert rf_20_4x["uncontrolled_dist_m"] == pytest.approx(rf_20["uncontrolled_dist_m"] * 2.0, abs=0.03)
    assert rf_20["controlled_dist_m"] < rf_20["uncontrolled_dist_m"]
    assert rf_2m["controlled_mpe_mw_cm2"] == 1.0
    assert rf_70["uncontrolled_mpe_mw_cm2"] == pytest.approx(435.0 / 1500.0, rel=1e-3)


def test_all_catalog_entries_and_output_schema(repo_root: Path, catalog: dict[str, Any]) -> None:
    schema = json.loads((repo_root / "assets" / "output_schema.json").read_text(encoding="utf-8"))
    for ant_id in catalog["antennas"]:
        res = _run(catalog, {"antenna_type": ant_id, "band": "40m", "grid_step_deg": 10, "sweep_points": 21})
        for key in schema["required"]:
            assert key in res, f"Missing '{key}' for {ant_id}"
        for key in schema["properties"]["summary"]["required"]:
            assert key in res["summary"], f"Missing summary.'{key}' for {ant_id}"
    for prop_id in catalog["propagation_modes"]:
        _run(catalog, {"antenna_type": "dipole", "band": "40m", "propagation_mode": prop_id, "grid_step_deg": 10, "sweep_points": 21})
    for band_id in catalog["bands"]:
        _run(catalog, {"antenna_type": "dipole", "band": band_id, "grid_step_deg": 10, "sweep_points": 21})


def test_linked_wire_end_fed_and_center_fed(catalog: dict[str, Any]) -> None:
    ef = _run(
        catalog,
        {
            "antenna_type": "linked_wire",
            "band": "20m",
            "frequency_mhz": 14.175,
            "linked_feed_mode": "end_fed",
            "linked_total_length_m": 20.2,
            "linked_active_length_m": 10.0,
            "linked_insulator_gap_m": 0.025,
            "linked_tap_positions_m": [5.0, 6.66, 10.0, 14.0, 19.85],
            "grid_step_deg": 10,
            "sweep_points": 21,
        },
    )
    ls = ef["geometry"]["linked_summary"]
    assert ls["total_length_m"] == pytest.approx(20.2, abs=1e-3)
    assert ls["active_length_m"] == pytest.approx(10.0, abs=1e-3)
    assert ls["tail_length_m"] == pytest.approx(20.2 - 10.0 - 0.025, abs=1e-3)
    assert ls["cap_loading_pct"] > 0.0
    assert len(ef["geometry"]["insulators"]) == 1
    assert ef["summary"]["transformer_ratio"] == "49:1"
    assert any(w["role"] == "inactive_tail" for w in ef["geometry"]["wires"])
    assert sum(seg["length_m"] for seg in ls["segments"]) == pytest.approx(20.2, abs=0.01)

    # Detuning active length far away while holding total fixed raises VSWR sharply.
    detuned = _run(
        catalog,
        {
            "antenna_type": "linked_wire",
            "band": "20m",
            "frequency_mhz": 14.175,
            "linked_feed_mode": "end_fed",
            "linked_total_length_m": 20.2,
            "linked_active_length_m": 5.0,
            "grid_step_deg": 10,
            "sweep_points": 21,
        },
    )
    assert detuned["geometry"]["linked_summary"]["total_length_m"] == pytest.approx(20.2, abs=1e-3)
    assert detuned["summary"]["vswr"] > ef["summary"]["vswr"] + 2.0

    # Center-fed linked dipole uses 1:1 balun, 2 insulators, and 2 symmetric inactive tails.
    cf = _run(
        catalog,
        {
            "antenna_type": "linked_wire",
            "band": "15m",
            "frequency_mhz": 21.225,
            "linked_feed_mode": "center_fed",
            "linked_total_length_m": 20.2,
            "linked_active_length_m": 6.66,
            "linked_insulator_gap_m": 0.025,
            "grid_step_deg": 10,
            "sweep_points": 21,
        },
    )
    assert cf["summary"]["transformer_ratio"] == "1:1"
    assert len(cf["geometry"]["insulators"]) == 2
    assert sum(1 for w in cf["geometry"]["wires"] if w["role"] == "inactive_tail") == 2
    assert cf["geometry"]["linked_summary"]["total_length_m"] == pytest.approx(20.2, abs=1e-3)

    with pytest.raises(ValidationError):
        validate_config(
            {"antenna_type": "linked_wire", "band": "40m", "linked_total_length_m": 10.0, "linked_active_length_m": 12.0},
            catalog,
        )


def test_height_sweep_nvis_to_figure8(catalog: dict[str, Any]) -> None:
    cfg, _ = validate_config({"antenna_type": "dipole", "band": "40m", "frequency_mhz": 7.15, "ground_type": "average"}, catalog)
    hs = compute_height_sweep(cfg, catalog)
    assert hs is not None and len(hs["snapshots"]) == 9
    by_wl = {round(sn["height_lambda"], 2): sn for sn in hs["snapshots"]}
    low = by_wl[0.15]
    high = by_wl[0.50]
    assert "NVIS" in low["pattern_shape"] and low["takeoff_angle_deg"] >= 60.0
    assert high["pattern_shape"] == "Bidirectional (Figure-8)" and high["takeoff_angle_deg"] <= 35.0
    assert low["nvis_capture_pct"] > high["nvis_capture_pct"] + 20.0
    assert high["fs_ratio_db"] > low["fs_ratio_db"] + 4.0
    assert "gain_dbi" in low and len(low["elev_deg"]) == 10

    # Vertical and free-space antennas do not generate a height sweep.
    v_cfg, _ = validate_config({"antenna_type": "vertical", "band": "20m", "height_m": 0.0}, catalog)
    assert compute_height_sweep(v_cfg, catalog) is None


def test_custom_multi_driven_yagi_and_validation(catalog: dict[str, Any]) -> None:
    elems = [
        {"name": "Reflector", "role": "reflector", "length_m": 10.532, "position_m": -4.23, "diameter_mm": 25.4, "feed_amp": 1.0, "feed_phase_deg": 0.0},
        {"name": "Driven 1", "role": "driven", "length_m": 9.94, "position_m": 0.0, "diameter_mm": 25.4, "feed_amp": 1.0, "feed_phase_deg": 0.0},
        {"name": "Driven 2", "role": "driven", "length_m": 9.475, "position_m": 1.692, "diameter_mm": 22.0, "feed_amp": 1.0, "feed_phase_deg": -25.0},
        {"name": "Director 1", "role": "director", "length_m": 9.221, "position_m": 5.922, "diameter_mm": 19.05, "feed_amp": 1.0, "feed_phase_deg": 0.0},
    ]
    cfg, _ = validate_config(
        {
            "antenna_type": "yagi",
            "band": "20m",
            "frequency_mhz": 14.175,
            "height_m": 15.0,
            "yagi_match_ratio": "auto",
            "yagi_custom_elements": elems,
            "grid_step_deg": 10,
            "sweep_points": 21,
        },
        catalog,
    )
    res = simulate_antenna(cfg, catalog, include_exports=True)
    assert res["summary"]["driven_count"] == 2
    assert len(res["geometry"]["yagi_ports"]) == 2
    assert len(res["geometry"]["feed_points_m"]) == 2
    assert res["geometry"]["wires"][2]["diameter_mm"] == pytest.approx(22.0, abs=0.01)
    assert res["summary"]["boom_length_m"] == pytest.approx(10.152, abs=0.01)
    ex_lines = [ln for ln in res["exports"]["nec2"].splitlines() if ln.startswith("EX ")]
    assert len(ex_lines) == 2

    # Quadrature/out-of-phase close-spaced pair triggers negative active resistance warning.
    neg_elems = [
        {"name": "Driven 1", "role": "driven", "length_m": 9.9, "position_m": 0.0, "diameter_mm": 19.05, "feed_amp": 1.0, "feed_phase_deg": 0.0},
        {"name": "Driven 2", "role": "driven", "length_m": 9.9, "position_m": 2.0, "diameter_mm": 19.05, "feed_amp": 1.0, "feed_phase_deg": 135.0},
    ]
    neg_res = _run(
        catalog,
        {"antenna_type": "yagi", "band": "20m", "ground_type": "free_space", "yagi_custom_elements": neg_elems, "grid_step_deg": 10, "sweep_points": 21},
    )
    assert any(p["r_ohm"] < 0 for p in neg_res["geometry"]["yagi_ports"])
    assert any(d["code"] == "YAGI_NEG_ACTIVE_R" for d in neg_res["diagnostics"])

    # Overlapping elements (< 0.02 m) are rejected.
    with pytest.raises(ValidationError):
        validate_config(
            {
                "antenna_type": "yagi",
                "band": "20m",
                "yagi_custom_elements": [
                    {"name": "D1", "role": "driven", "length_m": 9.9, "position_m": 0.0, "diameter_mm": 19.0},
                    {"name": "R1", "role": "reflector", "length_m": 10.4, "position_m": 0.01, "diameter_mm": 19.0},
                ],
            },
            catalog,
        )


def test_build_designs_bundle_scopes(catalog: dict[str, Any]) -> None:
    pre = list_predefined_designs(catalog)
    band_only = build_designs_bundle(pre, "dipole-40m-ref", catalog, scope="band", active_band="40m")
    expected_40m = [r["id"] for r in pre if r["id"] != "dipole-40m-ref" and r["config"]["band"] == "40m"]
    assert set(band_only.keys()) == set(expected_40m)
    assert len(band_only) < 15
    assert "exports" in next(iter(band_only.values()))
