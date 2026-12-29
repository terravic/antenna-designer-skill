"""Integration tests verifying dashboard.html self-containment and DESIGN.md compliance."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from scripts.antenna_catalog import validate_config
from scripts.dashboard_builder import TEMPLATE_MARKERS, _safe_json_for_script, render_dashboard_html
from scripts.design_store import list_designs, save_custom_design
from scripts.em_physics import build_designs_bundle, simulate_antenna
from scripts.exporters import parse_s1p


def test_dashboard_html_tokens_controls_and_payload(repo_root: Path, tmp_path: Path, catalog: dict[str, Any]) -> None:
    d_dir = tmp_path / "designs"
    save_custom_design(
        {
            "schema_version": "1.0.0",
            "kind": "antenna-design",
            "id": "custom-40m-test",
            "name": "Custom 40m Test",
            "description": "Synthetic custom entry with </script> escaped test",
            "tags": ["40m", "test"],
            "config": {"antenna_type": "dipole", "band": "40m", "height_m": 12.0, "power_watts": 25.0},
        },
        catalog,
        designs_dir=d_dir,
    )
    designs = list_designs(catalog, designs_dir=d_dir)
    cfg, _ = validate_config({"antenna_type": "dipole", "band": "40m", "power_watts": 100.0}, catalog)
    comp_cfg, _ = validate_config({"antenna_type": "yagi", "band": "40m", "yagi_elements": 3}, catalog)
    s1p = parse_s1p(repo_root / "assets" / "samples" / "synthetic_dipole_40m.s1p")
    primary = simulate_antenna(cfg, catalog, include_exports=True, include_height_sweep=True, measured_s1p=s1p)
    comparison = simulate_antenna(comp_cfg, catalog, include_exports=False)
    presets = build_designs_bundle(designs, "dipole-40m-ref", catalog, scope="all")

    html = render_dashboard_html(
        primary,
        catalog,
        comparison=comparison,
        library_presets=presets,
        designs=designs,
        active_design_id="dipole-40m-ref",
        root=repo_root,
        system_theme="dark",
    )

    for marker in TEMPLATE_MARKERS:
        assert marker not in html

    # Strictly offline / self-contained: no external scripts or stylesheets.
    assert not re.search(r"<script[^>]+src=", html, re.IGNORECASE)
    assert not re.search(r"<link[^>]+rel=[\"']stylesheet", html, re.IGNORECASE)

    # DESIGN.md exact Light and Dark hex tokens and semantic data palette.
    for token in (
        "#FAFAF9", "#FFFFFF", "#E7E5E4", "#1C1917", "#787774",
        "#0D0E11", "#16171D", "#292A30", "#ECE8E2", "#9A9895",
        "#0D9488", "#D97706", "#4F46E5", "#059669", "#E11D48",
    ):
        assert token in html, f"Missing DESIGN.md token {token}"

    # Three-icon theme switcher and OS preference tracking.
    for btn_id in ("theme-btn-light", "theme-btn-dark", "theme-btn-system"):
        assert f'id="{btn_id}"' in html
    assert "prefers-color-scheme: dark" in html
    assert "localStorage" in html

    # WebGL + Canvas 2D software fallback and SSE listener.
    assert "webglcontextlost" in html
    assert "Canvas 2D Software 3D" in html
    assert "EventSource('/events')" in html

    # Removed clutter elements must stay absent.
    for removed in ('id="connection-status"', "Standalone (Offline)", "topbar-nav"):
        assert removed not in html, f"Removed UI element still present: {removed}"

    # Six analysis tabs and tabpanels.
    for tab in ("3d", "polar", "impedance", "geometry", "propagation", "library"):
        assert f'id="tab-btn-{tab}"' in html
        assert f'id="panel-{tab}"' in html
    assert html.count('role="tab"') == 6
    assert html.count('role="tabpanel"') == 6

    # Every 3D and 2D diagram (11 total) exposes zoom-in, zoom-out, reset, and auto-rotate.
    for chart in (
        "pattern3d", "geometry3d", "azimuth", "elevation", "heightsweep",
        "smith", "swr", "impedance", "current", "heatmap", "skywave",
    ):
        for action in ("zoom-in", "zoom-out", "reset", "auto-rotate"):
            assert f'data-chart="{chart}" data-action="{action}"' in html, (
                f"Missing {action} button for chart {chart}"
            )

    # Dropdown filters, CRUD toolbar, editor, linked-wire bar, height explorer, and Yagi builder.
    for el_id in (
        "filter-design-band", "filter-design-type", "ctrl-design-preset", "btn-toggle-strip",
        "ctrl-freq", "btn-design-new", "btn-design-edit",
        "btn-design-duplicate", "btn-design-delete", "btn-design-import",
        "btn-design-export", "btn-design-export-all", "design-editor-panel",
        "ed-name", "ed-id", "ed-band", "ed-freq", "ed-power", "ed-height-unit",
        "ed-wire", "ed-feedline-len", "ed-yagi-el", "ed-yagi-match",
        "ed-linked-mode", "ed-linked-total", "ed-linked-active", "ed-linked-gap",
        "ed-radials", "tab-exp-json", "linked-wire-bar", "height-sweep-panel",
        "slider-height-sweep", "slider-height-3d", "yagi-builder-card",
        "lib-filter-band", "lib-filter-search",
        "delete-modal-backdrop", "input-delete-confirm", "btn-delete-cancel", "btn-delete-confirm",
        "hint-ctrl-height", "hint-ed-height", "hint-ed-feedline",
        "hint-ed-linked-total", "hint-ed-linked-active", "hint-height-exact",
    ):
        assert f'id="{el_id}"' in html, f"Missing element id={el_id}"
    assert "window.confirm" not in html
    assert '<option value="both" selected>Both (m / ft)</option>' in html
    assert "Height (m / ft)" in html
    assert "Start (m / ft)" in html

    # Embedded JSON bundle parses cleanly and contains all 74 predefined + 1 custom design + height sweep.
    match = re.search(r"window\.__ANTENNA_DATA__ = (\{.*?\});</script>", html, re.DOTALL)
    assert match is not None
    bundle = json.loads(match.group(1))
    assert bundle["system_theme"] == "dark"
    assert bundle["active_design_id"] == "dipole-40m-ref"
    expected_ids = {d["id"] for d in designs}
    assert len(bundle["designs"]) == 75
    assert set(bundle["library_presets"].keys()) == expected_ids
    assert len(bundle["primary"]["height_sweep"]["snapshots"]) == 9
    assert bundle["comparison"]["config"]["antenna_type"] == "yagi"
    assert bundle["primary"]["measured_s1p"]["point_count"] == 21


def test_safe_json_escaping_blocks_script_breakout() -> None:
    import pytest

    escaped = _safe_json_for_script({"x": "</script><img src=x onerror=alert(1)>&\u2028\u2029"})
    assert "</script>" not in escaped
    assert "<" not in escaped and ">" not in escaped and "&" not in escaped
    assert "\\u003c" in escaped
    with pytest.raises(ValueError):
        _safe_json_for_script({"x": float("nan")})


def test_inline_js_passes_node_check(repo_root: Path) -> None:
    node = shutil.which("node")
    if not node:
        return
    for name in ("renderer3d.js", "charts2d.js", "app.js"):
        res = subprocess.run([node, "--check", str(repo_root / "assets" / "ui" / name)], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr
