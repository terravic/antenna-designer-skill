"""Self-contained dashboard.html builder compliant with DESIGN.md."""

from __future__ import annotations

import functools
import html as html_lib
import json
import re
from pathlib import Path
from typing import Any

from scripts.antenna_catalog import AssetError, get_project_root
from scripts.exporters import write_text_file
from scripts.theme_detect import detect_system_theme

TEMPLATE_MARKERS = (
    "/*__INLINE_CSS__*/",
    "/*__INLINE_RENDERER3D__*/",
    "/*__INLINE_CHARTS2D__*/",
    "/*__INLINE_APP__*/",
    "__INLINE_DATA_JSON__",
    "__PAGE_TITLE__",
)
# ensure_ascii=True already escapes \u2028/\u2029; translate HTML-active chars in one C pass.
_SCRIPT_JSON_TRANS = str.maketrans({"&": "\\u0026", "<": "\\u003c", ">": "\\u003e"})
_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
_ASSET_REL_PATHS = (
    "dashboard_template.html",
    "ui/styles.css",
    "ui/renderer3d.js",
    "ui/charts2d.js",
    "ui/app.js",
)


def _safe_json_for_script(payload: Any) -> str:
    """Serialize RFC 8259 JSON safely for inline <script> injection (blocks </script> breakout)."""
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=True, allow_nan=False).translate(_SCRIPT_JSON_TRANS)


def _read_asset(path: Path) -> str:
    if not path.is_file():
        raise AssetError(f"Required dashboard template asset not found: {path.name}")
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise AssetError(f"Failed to read dashboard asset {path.name}: {exc.strerror or type(exc).__name__}") from exc


@functools.lru_cache(maxsize=4)
def _compiled_shell(
    assets_dir: Path, _sig: tuple[tuple[int, int], ...]
) -> tuple[str, str, str, str, str, str, str, str]:
    """Read, validate, and split static assets once before injecting JS so <script> tags stay exact."""
    template, css, renderer3d, charts2d, app_js = (_read_asset(assets_dir / rel) for rel in _ASSET_REL_PATHS)
    for marker in TEMPLATE_MARKERS:
        if marker not in template:
            raise AssetError(f"Missing dashboard template marker: {marker}")
    if "</head>" not in template or template.count("<script>") != 4:
        raise AssetError("Dashboard template must contain </head> and exactly 4 inline <script> tags.")
    before_head_end, after_head_end = template.split("</head>", 1)
    if after_head_end.count("<script>") != 4:
        raise AssetError("All 4 inline <script> tags must appear after </head>.")
    before_title, after_title = before_head_end.split("__PAGE_TITLE__", 1)
    before_title_css = before_title.replace("/*__INLINE_CSS__*/", css, 1)
    after_title_css = after_title.replace("/*__INLINE_CSS__*/", css, 1)
    body_pre, s1_raw, s2_raw, s3_raw, s4_raw = after_head_end.split("<script>")
    if "__INLINE_DATA_JSON__" not in s1_raw:
        raise AssetError("First <script> tag must contain __INLINE_DATA_JSON__.")
    s1_pre, s1_post = s1_raw.split("__INLINE_DATA_JSON__", 1)
    s2 = s2_raw.replace("/*__INLINE_RENDERER3D__*/", renderer3d, 1)
    s3 = s3_raw.replace("/*__INLINE_CHARTS2D__*/", charts2d, 1)
    s4 = s4_raw.replace("/*__INLINE_APP__*/", app_js, 1)
    return (before_title_css, after_title_css, body_pre, s1_pre, s1_post, s2, s3, s4)


def build_dashboard_payload(
    primary: dict[str, Any],
    catalog: dict[str, Any],
    *,
    comparison: dict[str, Any] | None = None,
    library_presets: dict[str, Any] | None = None,
    designs: list[dict[str, Any]] | None = None,
    active_design_id: str | None = None,
    system_theme: str | None = None,
) -> dict[str, Any]:
    """Assemble the embedded empirical bundle for dashboard.html."""
    all_presets: dict[str, Any] = {}
    if library_presets:
        all_presets.update(library_presets)
    if active_design_id:
        all_presets[active_design_id] = primary
    elif designs is None:
        all_presets[primary["config"]["antenna_type"]] = primary
    return {
        "system_theme": system_theme if system_theme in ("light", "dark") else detect_system_theme(),
        "active_antenna_id": primary["config"]["antenna_type"],
        "active_design_id": active_design_id,
        "designs": designs if designs is not None else [],
        "primary": primary,
        "comparison": comparison,
        "library_presets": all_presets,
        "catalog": {
            "catalog_version": catalog["catalog_version"],
            "standard_reference": catalog["standard_reference"],
            "antennas": catalog["antennas"],
            "propagation_modes": catalog["propagation_modes"],
            "bands": catalog["bands"],
            "grounds": catalog["grounds"],
            "feedlines": catalog["feedlines"],
            "wires": catalog["wires"],
            "modes": catalog["modes"],
            "power_presets_w": catalog["power_presets_w"],
        },
    }


def render_dashboard_html(
    primary: dict[str, Any],
    catalog: dict[str, Any],
    *,
    comparison: dict[str, Any] | None = None,
    library_presets: dict[str, Any] | None = None,
    designs: list[dict[str, Any]] | None = None,
    active_design_id: str | None = None,
    root: Path | None = None,
    system_theme: str | None = None,
    payload: dict[str, Any] | None = None,
    payload_script_json: str | None = None,
    script_nonce: str | None = None,
    api_token: str | None = None,
) -> str:
    """Compile the single self-contained HTML string without re-copying the JSON payload."""
    if script_nonce is not None and not _SAFE_TOKEN_RE.fullmatch(script_nonce):
        raise ValueError("script_nonce must be 16 to 128 URL-safe base64 characters.")
    if api_token is not None and not _SAFE_TOKEN_RE.fullmatch(api_token):
        raise ValueError("api_token must be 16 to 128 URL-safe base64 characters.")

    assets = (root or get_project_root()).resolve() / "assets"
    try:
        sig = tuple((st.st_mtime_ns, st.st_size) for st in ((assets / rel).stat() for rel in _ASSET_REL_PATHS))
    except OSError as exc:
        raise AssetError(f"Required dashboard template asset missing: {exc.strerror or exc}") from exc
    before_title_css, after_title_css, body_pre, s1_pre, s1_post, s2, s3, s4 = _compiled_shell(assets, sig)

    if payload_script_json is None:
        bundle = (
            payload
            if payload is not None
            else build_dashboard_payload(
                primary,
                catalog,
                comparison=comparison,
                library_presets=library_presets,
                designs=designs,
                active_design_id=active_design_id,
                system_theme=system_theme,
            )
        )
        data_json = _safe_json_for_script(bundle)
    else:
        data_json = payload_script_json

    cfg = primary["config"]
    title = html_lib.escape(
        f"Antenna Designer - {primary['summary']['antenna_name']} ({cfg['band']}, {cfg['frequency_mhz']:.3f} MHz)",
        quote=True,
    )
    script_open = f'<script nonce="{script_nonce}">' if script_nonce else "<script>"
    token_meta = f'  <meta name="antenna-token" content="{api_token}">\n' if api_token else ""
    return "".join(
        (
            before_title_css,
            title,
            after_title_css,
            token_meta,
            "</head>",
            body_pre,
            script_open,
            s1_pre,
            data_json,
            s1_post,
            script_open,
            s2,
            script_open,
            s3,
            script_open,
            s4,
        )
    )


def write_dashboard(
    output_path: Path,
    primary: dict[str, Any],
    catalog: dict[str, Any],
    *,
    comparison: dict[str, Any] | None = None,
    library_presets: dict[str, Any] | None = None,
    designs: list[dict[str, Any]] | None = None,
    active_design_id: str | None = None,
    root: Path | None = None,
    system_theme: str | None = None,
) -> Path:
    """Render and write self-contained dashboard.html to output_path."""
    html = render_dashboard_html(
        primary,
        catalog,
        comparison=comparison,
        library_presets=library_presets,
        designs=designs,
        active_design_id=active_design_id,
        root=root,
        system_theme=system_theme,
    )
    write_text_file(output_path, html)
    return output_path
