"""Catalog loading, typed configuration, and ingress validation."""

from __future__ import annotations

import errno
import json
import math
import os
import re
import stat
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

SPEED_OF_LIGHT_M_S = 299_792_458.0
LABEL_PATTERN = re.compile(r"^[A-Za-z0-9 _.-]{1,64}$")
ELEM_NAME_PATTERN = re.compile(r"^[ -;=?-~]{1,40}$")
ALLOWED_GRID_STEPS = (3, 5, 6, 10)
ALLOWED_LOOP_ORIENTATIONS = ("horizontal", "vertical")
ALLOWED_LINKED_FEED_MODES = ("end_fed", "center_fed")
ALLOWED_YAGI_MATCH_RATIOS = ("auto", "1:1", "1:2", "1:3", "1:4", "2:1", "4:1")
ALLOWED_YAGI_ROLES = ("reflector", "driven", "director")
ALLOWED_YAGI_ELEM_KEYS = frozenset(
    {"name", "role", "length_m", "position_m", "diameter_mm", "feed_amp", "feed_phase_deg"}
)
REQUIRED_CATALOG_SECTIONS = (
    "catalog_version",
    "antennas",
    "propagation_modes",
    "bands",
    "grounds",
    "feedlines",
    "wires",
    "modes",
)


class AntennaDesignerError(Exception):
    """Base exception with an associated CLI exit code."""

    exit_code: int = 1


class ValidationError(AntennaDesignerError):
    """Raised when user inputs fail schema, type, or range validation."""

    exit_code: int = 2


class DataFormatError(AntennaDesignerError):
    """Raised when an external data file (such as Touchstone .s1p) is malformed."""

    exit_code: int = 3


class OutputError(AntennaDesignerError):
    """Raised when an output artifact cannot be written to disk."""

    exit_code: int = 4


class AssetError(AntennaDesignerError):
    """Raised when a required skill asset is missing or structurally invalid."""

    exit_code: int = 5


def get_project_root() -> Path:
    """Return the repository root directory resolved relative to this module."""
    env_root = os.environ.get("ANTENNA_DESIGNER_ROOT")
    if env_root:
        return Path(env_root).expanduser().resolve()
    return Path(__file__).resolve().parent.parent


def sanitize_token(value: Any, max_len: int = 64) -> str:
    """Escape control and non-ASCII characters and cap length for safe error echo."""
    text = str(value)
    escaped = "".join(
        ch if 32 <= ord(ch) <= 126 else (f"\\x{ord(ch):02x}" if ord(ch) < 256 else f"\\u{ord(ch):04x}")
        for ch in text[: max_len + 1]
    )
    if len(text) > max_len or len(escaped) > max_len:
        return escaped[: max(0, max_len - 3)] + "..."
    return escaped


MAX_JSON_DEPTH = 32
_JSON_DEPTH_RE = re.compile(r'"(?:\\.|[^"\\])*"|([\[\]{}])')


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant is not allowed: {sanitize_token(token, 32)}")


def loads_strict_json(text: str) -> Any:
    """Parse RFC 8259 JSON, rejecting NaN/Infinity and nesting deeper than MAX_JSON_DEPTH."""
    if text.count("[") + text.count("{") > MAX_JSON_DEPTH:
        depth = 0
        for match in _JSON_DEPTH_RE.finditer(text):
            ch = match.group(1)
            if ch is None:
                continue
            if ch in "[{":
                depth += 1
                if depth > MAX_JSON_DEPTH:
                    raise ValueError(f"JSON nesting exceeds maximum depth of {MAX_JSON_DEPTH}.")
            else:
                depth -= 1
    return json.loads(text, parse_constant=_reject_json_constant)


def read_bounded_bytes(
    path: Path,
    max_bytes: int,
    *,
    nofollow: bool = False,
    allowed_dir: Path | None = None,
) -> bytes:
    """Open a regular file once and read at most max_bytes (optionally rejecting symlinks)."""
    if nofollow:
        if path.is_symlink():
            raise OSError(errno.ELOOP, "Symlinks are not permitted", path.name)
        if allowed_dir is not None:
            base = allowed_dir.resolve()
            if not path.resolve().is_relative_to(base):
                raise OSError(errno.EACCES, "Path resolves outside allowed directory", path.name)
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        fd = os.open(path, flags)
        handle = os.fdopen(fd, "rb")
    else:
        handle = path.open("rb")
    with handle:
        st = os.fstat(handle.fileno())
        if stat.S_ISDIR(st.st_mode):
            raise IsADirectoryError(errno.EISDIR, "Is a directory", path.name)
        if not stat.S_ISREG(st.st_mode):
            raise OSError(errno.EINVAL, "Not a regular file", path.name)
        data = handle.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise DataFormatError(f"File {path.name} exceeds {max_bytes} byte limit.")
    return data


def load_catalog(catalog_path: Path | None = None) -> dict[str, Any]:
    """Load and validate the declarative antenna catalog JSON."""
    path = catalog_path or (get_project_root() / "assets" / "catalog.json")
    try:
        raw_bytes = read_bounded_bytes(path, 2 * 1024 * 1024)
        data = loads_strict_json(raw_bytes.decode("utf-8"))
    except FileNotFoundError as exc:
        raise AssetError(f"Required catalog asset not found: {path.name}") from exc
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError, DataFormatError) as exc:
        raise AssetError(f"Failed to read catalog asset {path.name}: {exc}") from exc
    if not isinstance(data, dict):
        raise AssetError(f"Catalog asset {path.name} must contain a JSON object.")
    missing = [key for key in REQUIRED_CATALOG_SECTIONS if key not in data]
    if missing:
        raise AssetError(f"Catalog asset {path.name} missing sections: {', '.join(missing)}")
    return data


@dataclass(frozen=True)
class DesignConfig:
    """Validated, immutable antenna design specification."""

    station_label: str
    antenna_type: str
    band: str
    frequency_mhz: float
    height_m: float
    power_watts: float
    mode: str
    ground_type: str
    propagation_mode: str
    feedline_type: str
    feedline_length_m: float
    wire_gauge: str
    azimuth_deg: float
    yagi_elements: int
    radial_count: int
    apex_angle_deg: float
    nvis_reflector: bool
    loop_orientation: str
    velocity_factor: float
    system_z0_ohm: float
    sweep_points: int
    grid_step_deg: int
    yagi_match_ratio: str = "1:2"
    yagi_custom_elements: tuple[dict[str, Any], ...] | None = None
    linked_feed_mode: str = "end_fed"
    linked_total_length_m: float | None = None
    linked_active_length_m: float | None = None
    linked_insulator_gap_m: float = 0.025
    linked_tap_positions_m: tuple[float, ...] | None = None

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        if out["yagi_custom_elements"] is not None:
            out["yagi_custom_elements"] = [dict(el) for el in out["yagi_custom_elements"]]
        if out["linked_tap_positions_m"] is not None:
            out["linked_tap_positions_m"] = list(out["linked_tap_positions_m"])
        return out


ALLOWED_CONFIG_KEYS = frozenset(DesignConfig.__dataclass_fields__.keys()) | {"compare"}


def _require_choice(value: Any, valid: dict[str, Any] | tuple[str, ...], field: str) -> str:
    if not isinstance(value, str) or value not in valid:
        options = ", ".join(sorted(valid.keys() if isinstance(valid, dict) else valid))
        raise ValidationError(f"Invalid {field} '{sanitize_token(value)}'. Valid options: {options}")
    return value


def _require_float(
    value: Any,
    field: str,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
    exclusive_min: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"Field '{field}' must be a number, got {type(value).__name__}.")
    num = float(value)
    if not math.isfinite(num):
        raise ValidationError(f"Field '{field}' must be a finite number.")
    if exclusive_min is not None and num <= exclusive_min:
        raise ValidationError(f"Field '{field}' must be greater than {exclusive_min}, got {num}.")
    if minimum is not None and num < minimum:
        raise ValidationError(f"Field '{field}' must be >= {minimum}, got {num}.")
    if maximum is not None and num > maximum:
        raise ValidationError(f"Field '{field}' must be <= {maximum}, got {num}.")
    return num


def _require_int(
    value: Any,
    field: str,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
    allowed: tuple[int, ...] | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"Field '{field}' must be an integer, got {type(value).__name__}.")
    if minimum is not None and value < minimum:
        raise ValidationError(f"Field '{field}' must be >= {minimum}, got {value}.")
    if maximum is not None and value > maximum:
        raise ValidationError(f"Field '{field}' must be <= {maximum}, got {value}.")
    if allowed is not None and value not in allowed:
        raise ValidationError(f"Field '{field}' must be one of {list(allowed)}, got {value}.")
    return value


def _require_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValidationError(f"Field '{field}' must be a boolean, got {type(value).__name__}.")
    return value


def load_env_defaults() -> dict[str, Any]:
    """Read optional ANTENNA_DESIGNER_* environment variables into raw dict."""
    prefix = "ANTENNA_DESIGNER_"
    env_map: dict[str, tuple[str, str]] = {
        "STATION_LABEL": ("station_label", "str"),
        "ANTENNA_TYPE": ("antenna_type", "str"),
        "BAND": ("band", "str"),
        "FREQUENCY_MHZ": ("frequency_mhz", "float"),
        "HEIGHT_M": ("height_m", "float"),
        "POWER_WATTS": ("power_watts", "float"),
        "MODE": ("mode", "str"),
        "GROUND_TYPE": ("ground_type", "str"),
        "PROPAGATION_MODE": ("propagation_mode", "str"),
        "FEEDLINE_TYPE": ("feedline_type", "str"),
        "FEEDLINE_LENGTH_M": ("feedline_length_m", "float"),
        "WIRE_GAUGE": ("wire_gauge", "str"),
        "AZIMUTH_DEG": ("azimuth_deg", "float"),
        "YAGI_ELEMENTS": ("yagi_elements", "int"),
        "RADIAL_COUNT": ("radial_count", "int"),
        "APEX_ANGLE_DEG": ("apex_angle_deg", "float"),
        "NVIS_REFLECTOR": ("nvis_reflector", "bool"),
        "LOOP_ORIENTATION": ("loop_orientation", "str"),
        "VELOCITY_FACTOR": ("velocity_factor", "float"),
        "SYSTEM_Z0_OHM": ("system_z0_ohm", "float"),
        "SWEEP_POINTS": ("sweep_points", "int"),
        "GRID_STEP_DEG": ("grid_step_deg", "int"),
    }
    parsed: dict[str, Any] = {}
    for suffix, (key, kind) in env_map.items():
        raw = os.environ.get(prefix + suffix)
        if raw is None or raw == "":
            continue
        try:
            if kind == "str":
                parsed[key] = raw
            elif kind == "float":
                parsed[key] = float(raw)
            elif kind == "int":
                parsed[key] = int(raw)
            elif kind == "bool":
                low = raw.strip().lower()
                if low in ("1", "true", "yes"):
                    parsed[key] = True
                elif low in ("0", "false", "no"):
                    parsed[key] = False
                else:
                    raise ValueError(raw)
        except ValueError as exc:
            raise ValidationError(f"Invalid environment variable {prefix}{suffix}='{sanitize_token(raw)}'.") from exc
    return parsed


def _validate_yagi_custom_elements(raw: Any) -> tuple[dict[str, Any], ...] | None:
    if raw is None:
        return None
    if not isinstance(raw, (list, tuple)) or not (2 <= len(raw) <= 12):
        raise ValidationError("Field 'yagi_custom_elements' must contain between 2 and 12 elements.")
    elements: list[dict[str, Any]] = []
    positions: list[float] = []
    driven_active = 0
    for idx, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValidationError(f"yagi_custom_elements[{idx}] must be a JSON object.")
        unknown = sorted(set(item.keys()) - ALLOWED_YAGI_ELEM_KEYS)
        if unknown:
            shown = ", ".join(sanitize_token(k) for k in unknown[:8])
            raise ValidationError(f"yagi_custom_elements[{idx}] has unknown field(s): {shown}")
        name = item.get("name")
        if not isinstance(name, str) or not ELEM_NAME_PATTERN.fullmatch(name.strip()):
            raise ValidationError(
                f"yagi_custom_elements[{idx}].name must be 1 to 40 printable ASCII chars (no '<' or '>')."
            )
        role = _require_choice(item.get("role"), ALLOWED_YAGI_ROLES, f"yagi_custom_elements[{idx}].role")
        length_m = _require_float(item.get("length_m"), f"yagi_custom_elements[{idx}].length_m", minimum=0.05, maximum=160.0)
        position_m = _require_float(item.get("position_m"), f"yagi_custom_elements[{idx}].position_m", minimum=-200.0, maximum=200.0)
        diameter_mm = _require_float(item.get("diameter_mm"), f"yagi_custom_elements[{idx}].diameter_mm", minimum=0.2, maximum=200.0)
        feed_amp = _require_float(item.get("feed_amp", 1.0), f"yagi_custom_elements[{idx}].feed_amp", minimum=0.0, maximum=10.0)
        feed_phase_deg = _require_float(item.get("feed_phase_deg", 0.0), f"yagi_custom_elements[{idx}].feed_phase_deg", minimum=-360.0, maximum=360.0)
        if role == "driven" and feed_amp > 0.0:
            driven_active += 1
        positions.append(position_m)
        elements.append(
            {
                "name": name.strip(),
                "role": role,
                "length_m": round(length_m, 4),
                "position_m": round(position_m, 4),
                "diameter_mm": round(diameter_mm, 3),
                "feed_amp": round(feed_amp, 4),
                "feed_phase_deg": round(feed_phase_deg, 2),
            }
        )
    if driven_active < 1:
        raise ValidationError("Field 'yagi_custom_elements' requires at least 1 'driven' element with feed_amp > 0.")
    if driven_active > 6:
        raise ValidationError("Field 'yagi_custom_elements' supports at most 6 active driven elements.")
    # Pairwise minimum boom separation check via NumPy.
    min_sep = float(np.min(np.diff(np.sort(np.asarray(positions, dtype=np.float64)))))
    if min_sep < 0.02:
        raise ValidationError("Yagi elements must be separated by at least 0.02 m along the boom.")
    return tuple(elements)


def _validate_linked_taps(raw: Any, total_m: float | None) -> tuple[float, ...] | None:
    if raw is None:
        return None
    if not isinstance(raw, (list, tuple)) or len(raw) > 12:
        raise ValidationError("Field 'linked_tap_positions_m' must be a list of at most 12 numbers.")
    taps = [
        round(_require_float(val, f"linked_tap_positions_m[{i}]", minimum=0.5, maximum=160.0), 4)
        for i, val in enumerate(raw)
    ]
    if len(taps) > 1 and not bool(np.all(np.diff(np.asarray(taps, dtype=np.float64)) > 0)):
        raise ValidationError("Field 'linked_tap_positions_m' must be strictly ascending.")
    if total_m is not None and taps and taps[-1] > total_m + 1e-6:
        raise ValidationError("All 'linked_tap_positions_m' must be <= 'linked_total_length_m'.")
    return tuple(taps)


def validate_config(
    raw: dict[str, Any],
    catalog: dict[str, Any],
    *,
    strict_regulatory: bool = False,
) -> tuple[DesignConfig, dict[str, Any] | None]:
    """Validate a raw configuration mapping and return (DesignConfig, optional compare dict)."""
    if not isinstance(raw, dict):
        raise ValidationError("Configuration payload must be a JSON object.")

    unknown = sorted(set(raw.keys()) - ALLOWED_CONFIG_KEYS)
    if unknown:
        shown = ", ".join(sanitize_token(k) for k in unknown[:8])
        raise ValidationError(f"Unrecognized configuration field(s): {shown}")

    station_label = raw.get("station_label", "SYNTH-DESIGN-01")
    if not isinstance(station_label, str) or not LABEL_PATTERN.fullmatch(station_label):
        raise ValidationError(
            "Field 'station_label' must be 1 to 64 ASCII characters matching [A-Za-z0-9 _.-]."
        )

    antenna_type = _require_choice(raw.get("antenna_type", "dipole"), catalog["antennas"], "antenna_type")
    band = _require_choice(raw.get("band", "40m"), catalog["bands"], "band")
    band_info = catalog["bands"][band]
    antenna_info = catalog["antennas"][antenna_type]

    default_freq = float(band_info["center_mhz"])
    frequency_mhz = _require_float(
        raw.get("frequency_mhz", default_freq), "frequency_mhz", exclusive_min=0.0
    )
    min_allowed = band_info["min_mhz"] * 0.5
    max_allowed = band_info["max_mhz"] * 2.0
    if frequency_mhz < min_allowed or frequency_mhz > max_allowed:
        raise ValidationError(
            f"Field 'frequency_mhz' ({frequency_mhz} MHz) is outside the valid modeling range "
            f"[{min_allowed:.4f}, {max_allowed:.4f}] MHz for band '{band}'. Select the matching band."
        )

    ground_type = _require_choice(raw.get("ground_type", "average"), catalog["grounds"], "ground_type")
    propagation_mode = _require_choice(
        raw.get("propagation_mode", "nvis" if antenna_type == "nvis" else "general"),
        catalog["propagation_modes"],
        "propagation_mode",
    )

    wavelength_m = SPEED_OF_LIGHT_M_S / (frequency_mhz * 1e6)
    if "height_m" in raw and raw["height_m"] is not None:
        height_min = 0.0 if (antenna_type == "vertical" or ground_type == "free_space") else 0.1
        height_m = _require_float(raw["height_m"], "height_m", minimum=height_min, maximum=300.0)
    else:
        default_hl = float(antenna_info["default_height_lambda"])
        if propagation_mode == "nvis" and antenna_type in ("dipole", "inverted_v", "delta_loop", "nvis"):
            default_hl = 0.16
        height_m = round(default_hl * wavelength_m, 3)
        if antenna_type != "vertical" and ground_type != "free_space":
            height_m = max(0.5, min(300.0, height_m))

    power_watts = _require_float(
        raw.get("power_watts", 100.0), "power_watts", exclusive_min=0.0, maximum=1500.0
    )
    if strict_regulatory and power_watts > float(band_info["max_power_w"]):
        raise ValidationError(
            f"Power {power_watts} W exceeds the FCC Part 97 {band} limit of "
            f"{band_info['max_power_w']} W ({band_info['power_basis']}) with --strict-regulatory enabled."
        )

    mode = _require_choice(raw.get("mode", "SSB"), catalog["modes"], "mode")
    if strict_regulatory and band == "30m" and mode in ("SSB", "AM", "FM"):
        raise ValidationError("Voice modes are not permitted on the US 30m band (CW/data only).")

    feedline_type = _require_choice(
        raw.get("feedline_type", "LMR-400"), catalog["feedlines"], "feedline_type"
    )
    feedline_length_m = _require_float(
        raw.get("feedline_length_m", 20.0), "feedline_length_m", minimum=0.0, maximum=500.0
    )
    wire_gauge = _require_choice(
        raw.get("wire_gauge", "AL_19_1MM" if antenna_type == "yagi" else "AWG_14"),
        catalog["wires"],
        "wire_gauge",
    )
    azimuth_deg = _require_float(raw.get("azimuth_deg", 0.0), "azimuth_deg") % 360.0
    yagi_elements = _require_int(raw.get("yagi_elements", 3), "yagi_elements", minimum=2, maximum=8)
    yagi_match_ratio = _require_choice(
        raw.get("yagi_match_ratio", "1:2"), ALLOWED_YAGI_MATCH_RATIOS, "yagi_match_ratio"
    )
    yagi_custom_elements = _validate_yagi_custom_elements(raw.get("yagi_custom_elements"))
    if yagi_custom_elements is not None:
        yagi_elements = max(2, min(8, len(yagi_custom_elements)))

    linked_feed_mode = _require_choice(
        raw.get("linked_feed_mode", "end_fed"), ALLOWED_LINKED_FEED_MODES, "linked_feed_mode"
    )
    raw_tot = raw.get("linked_total_length_m")
    linked_total_length_m = (
        _require_float(raw_tot, "linked_total_length_m", minimum=1.0, maximum=160.0)
        if raw_tot is not None
        else None
    )
    raw_act = raw.get("linked_active_length_m")
    linked_active_length_m = (
        _require_float(raw_act, "linked_active_length_m", minimum=0.5, maximum=160.0)
        if raw_act is not None
        else None
    )
    if (
        linked_total_length_m is not None
        and linked_active_length_m is not None
        and linked_active_length_m > linked_total_length_m
    ):
        raise ValidationError(
            f"Field 'linked_active_length_m' ({linked_active_length_m} m) cannot exceed "
            f"'linked_total_length_m' ({linked_total_length_m} m)."
        )
    linked_insulator_gap_m = _require_float(
        raw.get("linked_insulator_gap_m", 0.025), "linked_insulator_gap_m", minimum=0.005, maximum=0.25
    )
    linked_tap_positions_m = _validate_linked_taps(raw.get("linked_tap_positions_m"), linked_total_length_m)

    radial_count = _require_int(raw.get("radial_count", 16), "radial_count", minimum=1, maximum=120)
    apex_angle_deg = _require_float(
        raw.get("apex_angle_deg", 120.0), "apex_angle_deg", minimum=60.0, maximum=175.0
    )
    nvis_reflector = _require_bool(raw.get("nvis_reflector", False), "nvis_reflector")
    loop_orientation = _require_choice(
        raw.get("loop_orientation", "horizontal"), ALLOWED_LOOP_ORIENTATIONS, "loop_orientation"
    )
    velocity_factor = _require_float(
        raw.get("velocity_factor", 0.95), "velocity_factor", minimum=0.50, maximum=1.00
    )
    system_z0_ohm = _require_float(
        raw.get("system_z0_ohm", 50.0), "system_z0_ohm", minimum=10.0, maximum=600.0
    )
    sweep_points = _require_int(raw.get("sweep_points", 101), "sweep_points", minimum=21, maximum=401)
    grid_step_deg = _require_int(raw.get("grid_step_deg", 5), "grid_step_deg", allowed=ALLOWED_GRID_STEPS)

    compare_raw = raw.get("compare")
    if compare_raw is not None:
        if not isinstance(compare_raw, dict):
            raise ValidationError("Field 'compare' must be a JSON object.")
        if "compare" in compare_raw:
            raise ValidationError("Nested 'compare' objects are not permitted.")

    config = DesignConfig(
        station_label=station_label,
        antenna_type=antenna_type,
        band=band,
        frequency_mhz=frequency_mhz,
        height_m=height_m,
        power_watts=power_watts,
        mode=mode,
        ground_type=ground_type,
        propagation_mode=propagation_mode,
        feedline_type=feedline_type,
        feedline_length_m=feedline_length_m,
        wire_gauge=wire_gauge,
        azimuth_deg=azimuth_deg,
        yagi_elements=yagi_elements,
        radial_count=radial_count,
        apex_angle_deg=apex_angle_deg,
        nvis_reflector=nvis_reflector,
        loop_orientation=loop_orientation,
        velocity_factor=velocity_factor,
        system_z0_ohm=system_z0_ohm,
        sweep_points=sweep_points,
        grid_step_deg=grid_step_deg,
        yagi_match_ratio=yagi_match_ratio,
        yagi_custom_elements=yagi_custom_elements,
        linked_feed_mode=linked_feed_mode,
        linked_total_length_m=linked_total_length_m,
        linked_active_length_m=linked_active_length_m,
        linked_insulator_gap_m=linked_insulator_gap_m,
        linked_tap_positions_m=linked_tap_positions_m,
    )
    return config, compare_raw
