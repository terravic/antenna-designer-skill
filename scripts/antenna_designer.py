#!/usr/bin/env python3
"""Command-line entry point for the Antenna Designer Agent Skill."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

# Ensure repo-root imports resolve cleanly whether invoked as `python3 scripts/antenna_designer.py` or `-m`.
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts import __version__
from scripts.antenna_catalog import (
    ALLOWED_LINKED_FEED_MODES,
    ALLOWED_LOOP_ORIENTATIONS,
    ALLOWED_YAGI_MATCH_RATIOS,
    AntennaDesignerError,
    ValidationError,
    load_catalog,
    load_env_defaults,
    validate_config,
)
from scripts.dashboard_builder import write_dashboard
from scripts.design_store import (
    KIND_DESIGN,
    build_bundle_export,
    delete_custom_design,
    duplicate_design,
    get_design,
    import_designs,
    list_designs,
    load_json_file,
    save_custom_design,
    slugify_id,
)
from scripts.em_physics import build_designs_bundle, simulate_antenna
from scripts.exporters import parse_s1p, write_text_file

FEET_TO_METERS = 0.3048
LOGGER = logging.getLogger("antenna_designer")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="antenna_designer.py",
        description="Model amateur radio antennas, manage shareable JSON designs, and emit a self-contained 3D/2D dashboard.",
    )
    parser.add_argument("--version", action="version", version=f"antenna-designer {__version__}")
    parser.add_argument("--config", type=Path, help="Path to a flat config or antenna-design JSON file.")
    parser.add_argument("--list-catalog", action="store_true", help="Print supported antennas, bands, grounds, feedlines, and modes as JSON and exit.")

    # Local JSON design library management.
    parser.add_argument("--designs-dir", type=Path, help="Override directory for user-created custom design JSON files (default: designs/).")
    parser.add_argument("--list-designs", action="store_true", help="Print predefined and custom saved designs as JSON and exit.")
    parser.add_argument("--design", dest="design_id", help="Load a predefined or custom saved design by slug ID.")
    parser.add_argument("--save-design", dest="save_design_id", help="Save the resolved configuration as a custom JSON file (`designs/<id>.json`).")
    parser.add_argument("--overwrite-design", action="store_true", help="Allow --save-design to overwrite an existing custom design file.")
    parser.add_argument("--duplicate-design", dest="duplicate_source_id", help="Duplicate an existing predefined or custom design ID (applies any CLI overrides).")
    parser.add_argument("--design-name", help="Display name used with --save-design or --duplicate-design.")
    parser.add_argument("--design-notes", help="Description/notes used with --save-design or --duplicate-design.")
    parser.add_argument("--design-tags", help="Comma-separated lowercase tags used with --save-design or --duplicate-design.")
    parser.add_argument("--import-design", type=Path, help="Validate and import a shared single-design, bundle, or legacy config JSON file into designs/.")
    parser.add_argument("--import-conflict", default="rename", choices=["rename", "reject", "overwrite"], help="Conflict handling policy for --import-design.")
    parser.add_argument("--export-designs", type=Path, help="Export saved custom designs as a shareable JSON bundle.")
    parser.add_argument("--include-predefined", action="store_true", help="Include predefined designs when using --export-designs.")
    parser.add_argument("--delete-design", dest="delete_design_id", help="Delete a custom design JSON file by slug ID (refuses predefined designs).")

    parser.add_argument("--station-label", help="Synthetic non-PII design label.")
    parser.add_argument("--antenna", dest="antenna_type", help="Base antenna type ID (e.g., dipole, yagi, efhw, nvis, vertical).")
    parser.add_argument("--band", help="US amateur band ID (e.g., 80m, 40m, 20m, 2m).")
    parser.add_argument("--freq", "--frequency-mhz", dest="frequency_mhz", type=float, help="Design frequency in MHz.")
    parser.add_argument("--height-m", type=float, help="Mount/apex height above ground in meters.")
    parser.add_argument("--height-ft", type=float, help="Mount/apex height above ground in feet (overrides --height-m).")
    parser.add_argument("--power", "--power-watts", dest="power_watts", type=float, help="Transmitter PEP power in watts (0.1 to 1500).")
    parser.add_argument("--mode", help="Emission mode (SSB, CW, FT8, RTTY, FM, AM).")
    parser.add_argument("--ground", dest="ground_type", help="Ground model preset ID.")
    parser.add_argument("--propagation", dest="propagation_mode", help="Propagation mode (general, nvis, dx, regional, local_los).")
    parser.add_argument("--feedline", dest="feedline_type", help="Feedline type ID (e.g., LMR-400, RG-213).")
    parser.add_argument("--feedline-length-m", type=float, help="Feedline run length in meters.")
    parser.add_argument("--wire-gauge", help="Conductor gauge/tubing ID (e.g., AWG_14, AL_25_4MM).")
    parser.add_argument("--azimuth-deg", type=float, help="Broadside or boom heading in degrees clockwise from North.")
    parser.add_argument("--yagi-elements", type=int, help="Number of Yagi-Uda elements (2 to 8).")
    parser.add_argument("--yagi-match-ratio", choices=ALLOWED_YAGI_MATCH_RATIOS, help="Yagi matching transformer ratio.")
    parser.add_argument("--linked-feed-mode", choices=ALLOWED_LINKED_FEED_MODES, help="Linked-wire feed topology (end_fed 49:1 or center_fed 1:1).")
    parser.add_argument("--linked-total-m", dest="linked_total_length_m", type=float, help="Fixed total installed wire length in meters for linked_wire.")
    parser.add_argument("--linked-active-m", dest="linked_active_length_m", type=float, help="Active radiating wire length in meters before the plastic insulator.")
    parser.add_argument("--linked-gap-m", dest="linked_insulator_gap_m", type=float, help="Non-conductive plastic insulator gap in meters (default: 0.025).")
    parser.add_argument("--radial-count", type=int, help="Number of ground radials for vertical (1 to 120).")
    parser.add_argument("--apex-angle-deg", type=float, help="Inverted-V apex angle in degrees (60 to 175).")
    parser.add_argument("--nvis-reflector", action="store_true", default=None, help="Enable passive ground reflector wire for NVIS.")
    parser.add_argument("--no-nvis-reflector", dest="nvis_reflector", action="store_false", help="Disable NVIS ground reflector.")
    parser.add_argument("--loop-orientation", choices=ALLOWED_LOOP_ORIENTATIONS, help="Delta loop orientation.")
    parser.add_argument("--velocity-factor", type=float, help="Wire velocity factor (0.50 to 1.00).")
    parser.add_argument("--z0", dest="system_z0_ohm", type=float, help="System reference impedance in ohms.")
    parser.add_argument("--sweep-points", type=int, help="Number of frequency sweep points (21 to 401).")
    parser.add_argument("--grid-step-deg", type=int, help="3D pattern angular step in degrees (3, 5, 6, or 10).")

    parser.add_argument("--compare-antenna", help="Optional secondary antenna type ID to overlay for comparison.")
    parser.add_argument("--compare-design", help="Optional secondary saved design ID to overlay for comparison.")
    parser.add_argument("--compare-height-m", type=float, help="Optional height in meters for comparison antenna.")
    parser.add_argument("--compare-yagi-elements", type=int, help="Optional element count for comparison Yagi.")
    parser.add_argument("--s1p", type=Path, help="Optional Touchstone .s1p measurement file to overlay.")

    parser.add_argument("--bundle-library", action="store_true", help="Precompute saved designs into dashboard.html for instant offline switching.")
    parser.add_argument("--bundle-scope", default="band", choices=["band", "all"], help="Scope for --bundle-library: 'band' (active band + custom, default) or 'all' (compact grid for all designs).")
    parser.add_argument("--no-height-sweep", action="store_true", help="Skip precomputing the 9-point offline height sweep for the active design.")
    parser.add_argument("--output", type=Path, default=Path("dashboard.html"), help="Output path for self-contained dashboard HTML (default: dashboard.html).")
    parser.add_argument("--no-dashboard", action="store_true", help="Skip generating dashboard.html.")
    parser.add_argument("--json-out", type=Path, help="Optional path to write full JSON simulation report.")
    parser.add_argument("--export-nec", type=Path, help="Optional path to write NEC-2 (.nec) deck.")
    parser.add_argument("--export-s1p", type=Path, help="Optional path to write Touchstone (.s1p) sweep.")
    parser.add_argument("--strict-regulatory", action="store_true", help="Exit with code 2 when exceeding FCC Part 97 band power or mode limits.")
    parser.add_argument("--summary-json", action="store_true", help="Print compact summary JSON to stdout.")
    parser.add_argument("--log-level", default="WARNING", choices=["DEBUG", "INFO", "WARNING", "ERROR"], help="Logging verbosity.")
    return parser


def _load_json_config(path: Path) -> dict[str, Any]:
    """Load a legacy flat config or wrapped antenna-design config (never adopts untrusted ID)."""
    data = load_json_file(path)
    if not isinstance(data, dict):
        raise ValidationError(f"Configuration file {path.name} must contain a JSON object at top level.")
    if data.get("kind") == KIND_DESIGN:
        cfg = data.get("config")
        if not isinstance(cfg, dict):
            raise ValidationError(f"Design file {path.name} field 'config' must be a JSON object.")
        return dict(cfg)
    return data


def _parse_tags_csv(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [t.strip().lower() for t in raw.split(",") if t.strip()]


def _format_summary_text(result: dict[str, Any], outputs: dict[str, str], active_design_id: str | None) -> str:
    cfg = result["config"]
    s = result["summary"]
    pb = result["power_budget"]
    rf = result["rf_safety"]
    cp = result["current_profile"]
    x_sign = "+" if s["feed_x_ohm"] >= 0 else "-"
    design_note = f" | Design: {active_design_id}" if active_design_id else ""
    lines = [
        f"Station: {cfg['station_label']} | Antenna: {s['antenna_name']} ({cfg['antenna_type']}){design_note}",
        f"Band: {cfg['band']} | Frequency: {cfg['frequency_mhz']:.4f} MHz | Wavelength: {s['wavelength_m']:.3f} m ({s['wavelength_ft']:.2f} ft)",
        f"Height: {cfg['height_m']:.2f} m ({s['height_ft']:.1f} ft, {s['height_lambda']:.3f} lambda) | Ground: {s['ground_name']}",
        f"Peak Gain: {s['peak_gain_dbi']:.2f} dBi ({s['peak_gain_dbd']:.2f} dBd) | Takeoff: {s['takeoff_angle_deg']:.1f} deg | Azimuth: {s['peak_azimuth_deg']:.1f} deg",
        f"Feedpoint Z: {s['feed_r_ohm']:.1f} {x_sign} j{abs(s['feed_x_ohm']):.1f} ohm (match {s['transformer_ratio']}) | VSWR: {s['vswr']:.2f}:1 | RL: {s['return_loss_db']:.1f} dB",
        f"F/B: {s['fb_ratio_db']:.1f} dB | F/S: {s['fs_ratio_db']:.1f} dB | HPBW (Az/El): {s['hpbw_azimuth_deg']:.1f} / {s['hpbw_elevation_deg']:.1f} deg",
        f"Efficiency: {s['radiation_efficiency_pct']:.1f}% | 2:1 SWR BW: {s['bw_2_1_khz']:.1f} kHz | {s['propagation_mode_name']} Capture: {s['propagation_capture_pct']:.1f}%",
        f"Power: {pb['tx_pep_w']:.1f} W PEP ({cfg['mode']}, {pb['tx_avg_w']:.1f} W avg) | Radiated: {pb['radiated_pep_w']:.1f} W | EIRP: {pb['eirp_pep_w']:.1f} W ({pb['eirp_pep_dbw']:.1f} dBW)",
        f"Peak Wire Voltage: {cp['max_voltage_peak_v']:,.1f} V | Peak Current: {cp['max_current_peak_a']:.2f} A",
        f"OET-65 Safe Distance (Uncontrolled / Controlled): {rf['uncontrolled_dist_m']:.2f} m ({rf['uncontrolled_dist_ft']:.1f} ft) / {rf['controlled_dist_m']:.2f} m ({rf['controlled_dist_ft']:.1f} ft)",
    ]
    for diag in result["diagnostics"]:
        lines.append(f"[{diag['severity'].upper()}] {diag['code']}: {diag['title']} - {diag['detail']}")
    for label, path_str in outputs.items():
        lines.append(f"Wrote {label}: {path_str}")
    return "\n".join(lines)


def _collect_cli_overrides(args: argparse.Namespace) -> dict[str, Any]:
    cli_fields = (
        "station_label",
        "antenna_type",
        "band",
        "frequency_mhz",
        "height_m",
        "power_watts",
        "mode",
        "ground_type",
        "propagation_mode",
        "feedline_type",
        "feedline_length_m",
        "wire_gauge",
        "azimuth_deg",
        "yagi_elements",
        "yagi_match_ratio",
        "linked_feed_mode",
        "linked_total_length_m",
        "linked_active_length_m",
        "linked_insulator_gap_m",
        "radial_count",
        "apex_angle_deg",
        "nvis_reflector",
        "loop_orientation",
        "velocity_factor",
        "system_z0_ohm",
        "sweep_points",
        "grid_step_deg",
    )
    overrides: dict[str, Any] = {}
    for field in cli_fields:
        val = getattr(args, field)
        if val is not None:
            overrides[field] = val
    if args.height_ft is not None:
        overrides["height_m"] = args.height_ft * FEET_TO_METERS
    return overrides


def run_cli(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=getattr(logging, args.log_level), format="%(levelname)s %(name)s: %(message)s")

    try:
        catalog = load_catalog()
        designs_dir = args.designs_dir

        if args.list_catalog:
            listing = {
                "catalog_version": catalog["catalog_version"],
                "antennas": {k: v["name"] for k, v in catalog["antennas"].items()},
                "propagation_modes": {k: v["name"] for k, v in catalog["propagation_modes"].items()},
                "bands": {k: f"{v['min_mhz']}-{v['max_mhz']} MHz (max {v['max_power_w']} W {v['power_basis']})" for k, v in catalog["bands"].items()},
                "grounds": {k: v["name"] for k, v in catalog["grounds"].items()},
                "feedlines": {k: v["name"] for k, v in catalog["feedlines"].items()},
                "wires": {k: v["name"] for k, v in catalog["wires"].items()},
                "modes": list(catalog["modes"].keys()),
            }
            print(json.dumps(listing, indent=2, allow_nan=False))
            return 0

        if args.list_designs:
            records = list_designs(catalog, designs_dir=designs_dir)
            compact = [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "source": r["source"],
                    "readonly": r["readonly"],
                    "antenna_type": r["config"]["antenna_type"],
                    "band": r["config"]["band"],
                    "frequency_mhz": r["config"]["frequency_mhz"],
                    "power_watts": r["config"]["power_watts"],
                    "derived_from": r.get("derived_from"),
                }
                for r in records
            ]
            print(json.dumps({"designs": compact}, indent=2, allow_nan=False))
            return 0

        if args.delete_design_id:
            removed = delete_custom_design(args.delete_design_id, catalog, designs_dir=designs_dir)
            print(json.dumps({"deleted": args.delete_design_id, "path": str(removed)}, allow_nan=False) if args.summary_json else f"Deleted design: {removed}")
            return 0

        if args.import_design is not None:
            raw_import = load_json_file(args.import_design)
            saved = import_designs(
                raw_import,
                catalog,
                conflict=args.import_conflict,
                fallback_stem=args.import_design.stem,
                designs_dir=designs_dir,
            )
            ids = [r["id"] for r in saved]
            print(json.dumps({"imported": ids, "count": len(ids)}, allow_nan=False) if args.summary_json else f"Imported {len(ids)} design(s): {', '.join(ids)}")
            return 0

        if args.export_designs is not None:
            records = list_designs(catalog, designs_dir=designs_dir)
            selected = records if args.include_predefined else [r for r in records if not r["readonly"]]
            bundle = build_bundle_export(selected)
            write_text_file(args.export_designs, json.dumps(bundle, indent=2, ensure_ascii=True, allow_nan=False) + "\n")
            print(
                json.dumps({"exported": len(selected), "path": str(args.export_designs)}, allow_nan=False)
                if args.summary_json
                else f"Exported {len(selected)} design(s) to {args.export_designs}"
            )
            return 0

        cli_overrides = _collect_cli_overrides(args)
        active_design_id: str | None = None
        merged: dict[str, Any] = {}
        merged.update(load_env_defaults())

        if args.duplicate_source_id:
            created = duplicate_design(
                args.duplicate_source_id,
                catalog,
                new_id=args.save_design_id,
                new_name=args.design_name,
                config_overrides=cli_overrides or None,
                designs_dir=designs_dir,
            )
            if args.design_notes is not None or args.design_tags is not None:
                updated_rec = {
                    **created,
                    "description": args.design_notes if args.design_notes is not None else created["description"],
                    "tags": _parse_tags_csv(args.design_tags) if args.design_tags is not None else created["tags"],
                }
                created = save_custom_design(updated_rec, catalog, designs_dir=designs_dir, overwrite=True)
            active_design_id = created["id"]
            merged = dict(created["config"])
        else:
            if args.design_id:
                rec = get_design(args.design_id, catalog, designs_dir=designs_dir)
                merged.update(rec["config"])
                active_design_id = rec["id"] if not cli_overrides and args.config is None else None
            if args.config is not None:
                merged.update(_load_json_config(args.config))
                active_design_id = None
            merged.update(cli_overrides)

        config, compare_raw = validate_config(merged, catalog, strict_regulatory=args.strict_regulatory)
        if args.compare_design:
            comp_rec = get_design(args.compare_design, catalog, designs_dir=designs_dir)
            compare_raw = {k: v for k, v in comp_rec["config"].items() if k != "compare"}
        if args.compare_antenna is not None:
            compare_raw = dict(compare_raw or {})
            compare_raw["antenna_type"] = args.compare_antenna
        if args.compare_height_m is not None:
            compare_raw = dict(compare_raw or {})
            compare_raw["height_m"] = args.compare_height_m
        if args.compare_yagi_elements is not None:
            compare_raw = dict(compare_raw or {})
            compare_raw["yagi_elements"] = args.compare_yagi_elements

        outputs: dict[str, str] = {}
        if args.duplicate_source_id and active_design_id:
            outputs["design"] = f"{active_design_id}.json"
        if args.save_design_id and not args.duplicate_source_id:
            target_id = args.save_design_id
            ant_name = catalog["antennas"][config.antenna_type]["short_name"]
            default_name = f"{config.band} {ant_name} ({target_id})"[:80]
            rec_payload = {
                "schema_version": "1.0.0",
                "kind": KIND_DESIGN,
                "id": target_id,
                "name": args.design_name or default_name,
                "description": args.design_notes or "",
                "tags": _parse_tags_csv(args.design_tags) or [config.band.lower().replace(".", "-"), slugify_id(config.antenna_type)],
                "derived_from": args.design_id if args.design_id and args.design_id != target_id else None,
                "config": {**config.to_dict(), **({"compare": compare_raw} if compare_raw else {})},
            }
            saved_rec = save_custom_design(
                rec_payload, catalog, designs_dir=designs_dir, overwrite=args.overwrite_design
            )
            active_design_id = saved_rec["id"]
            outputs["design"] = f"{target_id}.json"

        measured_s1p = parse_s1p(args.s1p) if args.s1p is not None else None

        need_exports = (not args.no_dashboard) or bool(args.json_out or args.export_nec or args.export_s1p)
        LOGGER.info("Simulating %s on %s (%.4f MHz)", config.antenna_type, config.band, config.frequency_mhz)
        primary = simulate_antenna(
            config,
            catalog,
            include_exports=need_exports,
            include_height_sweep=(not args.no_height_sweep) and (not args.no_dashboard or args.json_out is not None),
            measured_s1p=measured_s1p,
        )

        comparison = None
        if compare_raw is not None:
            comp_merged = {**config.to_dict(), **compare_raw}
            if "height_m" not in compare_raw and compare_raw.get("antenna_type") == "vertical":
                comp_merged["height_m"] = 0.0
            comp_cfg, _ = validate_config(comp_merged, catalog, strict_regulatory=False)
            LOGGER.info("Simulating comparison %s", comp_cfg.antenna_type)
            comparison = simulate_antenna(comp_cfg, catalog, include_exports=False)

        if not args.no_dashboard:
            all_designs = list_designs(catalog, designs_dir=designs_dir)
            library_presets = (
                build_designs_bundle(
                    all_designs,
                    active_design_id,
                    catalog,
                    scope=args.bundle_scope,
                    active_band=config.band,
                )
                if args.bundle_library
                else None
            )
            out_path = write_dashboard(
                args.output,
                primary,
                catalog,
                comparison=comparison,
                library_presets=library_presets,
                designs=all_designs,
                active_design_id=active_design_id,
            )
            outputs["dashboard"] = str(out_path)
        if args.json_out is not None:
            report = {"primary": primary, "comparison": comparison} if comparison else primary
            write_text_file(args.json_out, json.dumps(report, indent=2, allow_nan=False) + "\n")
            outputs["json"] = str(args.json_out)
        if args.export_nec is not None:
            write_text_file(args.export_nec, primary["exports"]["nec2"])
            outputs["nec2"] = str(args.export_nec)
        if args.export_s1p is not None:
            write_text_file(args.export_s1p, primary["exports"]["s1p"])
            outputs["s1p"] = str(args.export_s1p)

        if args.summary_json:
            print(
                json.dumps(
                    {
                        "active_design_id": active_design_id,
                        "summary": primary["summary"],
                        "power_budget": primary["power_budget"],
                        "rf_safety": primary["rf_safety"],
                        "diagnostics": primary["diagnostics"],
                        "outputs": outputs,
                    },
                    indent=2,
                    allow_nan=False,
                )
            )
        else:
            print(_format_summary_text(primary, outputs, active_design_id))
        return 0
    except AntennaDesignerError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    sys.exit(run_cli())
