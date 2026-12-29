"""NEC-2 (.nec) deck export and Touchstone v1.0 (.s1p) import/export."""

from __future__ import annotations

import cmath
import math
import os
import tempfile
from pathlib import Path
from typing import Any

from scripts.antenna_catalog import DataFormatError, OutputError, read_bounded_bytes, sanitize_token

MAX_S1P_BYTES = 5 * 1024 * 1024
MAX_S1P_POINTS = 50_000
MAX_S1P_DB = 300.0
MAX_GAMMA_MAG = 1e15
FREQ_UNIT_TO_MHZ = {
    "HZ": 1e-6,
    "KHZ": 1e-3,
    "MHZ": 1.0,
    "GHZ": 1e3,
}


def generate_nec2_deck(result: dict[str, Any], catalog: dict[str, Any]) -> str:
    """Generate a standard NEC-2 ASCII card deck representing the modeled antenna."""
    cfg = result["config"]
    geom = result["geometry"]
    ground = catalog["grounds"][cfg["ground_type"]]
    grid_step = int(cfg["grid_step_deg"])
    wires = geom["wires"]

    lines = [
        f"CM Antenna Designer Skill v{result['provenance']['engine_version']} - Synthetic NEC-2 Deck",
        f"CM Station: {cfg['station_label']} | Type: {cfg['antenna_type']} | Band: {cfg['band']} ({cfg['frequency_mhz']:.4f} MHz)",
        f"CM Ground: {ground['name']} | Height: {cfg['height_m']:.3f} m | Wire: {cfg['wire_gauge']}",
        "CE",
    ]

    feeds: list[tuple[int, int, float, float]] = []
    for wire in wires:
        tag = int(wire["tag"])
        segs = int(wire["segments"])
        x1, y1, z1 = wire["p1"]
        x2, y2, z2 = wire["p2"]
        radius_m = float(wire["radius_m"])
        lines.append(
            f"GW {tag:3d} {segs:3d} {x1:10.4f} {y1:10.4f} {z1:10.4f} "
            f"{x2:10.4f} {y2:10.4f} {z2:10.4f} {radius_m:10.6f}"
        )
        if wire.get("is_feed"):
            f_seg = max(1, min(segs, int(wire.get("feed_segment", (segs + 1) // 2))))
            f_amp = float(wire.get("feed_amp", 1.0))
            f_phase = float(wire.get("feed_phase_deg", 0.0))
            if f_amp > 0.0:
                feeds.append((tag, f_seg, f_amp, f_phase))

    if ground["is_free_space"]:
        lines.append("GE 0")
    else:
        lines.append("GE 1")
        if ground["is_perfect"]:
            lines.append("GN 1")
        else:
            lines.append(f"GN 2 0 0 0 {ground['eps_r']:.3f} {ground['sigma_s_m']:.6f}")

    for tag, f_seg, f_amp, f_phase in feeds or [(1, 1, 1.0, 0.0)]:
        v_src = cmath.rect(f_amp, math.radians(f_phase))
        lines.append(f"EX 0 {tag:3d} {f_seg:3d} 0 {v_src.real:.5f} {v_src.imag:.5f}")
    lines.append(f"FR 0 1 0 0 {cfg['frequency_mhz']:.6f} 0.0")

    n_theta = (180 // grid_step) + 1 if ground["is_free_space"] else (90 // grid_step) + 1
    n_phi = (360 // grid_step) + 1
    lines.append(f"RP 0 {n_theta:3d} {n_phi:3d} 1000 0.0 0.0 {grid_step:.1f} {grid_step:.1f}")
    lines.append("EN")
    return "\n".join(lines) + "\n"


def generate_s1p(result: dict[str, Any]) -> str:
    """Serialize the simulated frequency sweep as a Touchstone v1.0 .s1p file (MHZ S RI)."""
    cfg = result["config"]
    sweep = result["sweep"]
    z0 = float(cfg["system_z0_ohm"])
    lines = [
        f"! Antenna Designer Skill v{result['provenance']['engine_version']} - Touchstone S1P Export",
        f"! Station: {cfg['station_label']} | Type: {cfg['antenna_type']} | Band: {cfg['band']}",
        f"# MHZ S RI R {z0:.2f}",
    ]
    for freq, gr, gi in zip(sweep["freq_mhz"], sweep["gamma_re"], sweep["gamma_im"]):
        lines.append(f"{freq:.6f} {gr:.6f} {gi:.6f}")
    return "\n".join(lines) + "\n"


def parse_s1p(path: Path) -> dict[str, Any]:
    """Parse a Touchstone v1.0 one-port (.s1p) file strictly into normalized sweep arrays."""
    label = path.name
    try:
        raw_bytes = read_bounded_bytes(path, MAX_S1P_BYTES)
    except FileNotFoundError as exc:
        raise DataFormatError(f"Touchstone .s1p file not found: {label}") from exc
    except OSError as exc:
        raise DataFormatError(f"Unable to read .s1p file {label}: {exc.strerror or exc}") from exc
    if not raw_bytes:
        raise DataFormatError(f"Touchstone .s1p file is empty: {label}")
    try:
        raw_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DataFormatError(f"Unable to read .s1p file as UTF-8 ({label}): {exc}") from exc

    unit_scale = 1e3  # Touchstone default frequency unit is GHz
    fmt = "MA"
    z0 = 50.0
    option_seen = False

    freqs: list[float] = []
    gamma_re: list[float] = []
    gamma_im: list[float] = []
    r_ohm: list[float] = []
    x_ohm: list[float] = []
    vswr: list[float] = []
    rl_db: list[float] = []

    for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
        cleaned = raw_line.split("!", 1)[0].strip()
        if not cleaned:
            continue
        if cleaned.startswith("#"):
            if option_seen:
                raise DataFormatError(f"{path}:{line_no}: Duplicate Touchstone option line.")
            option_seen = True
            tokens = cleaned[1:].upper().split()
            idx = 0
            while idx < len(tokens):
                tok = tokens[idx]
                if tok in FREQ_UNIT_TO_MHZ:
                    unit_scale = FREQ_UNIT_TO_MHZ[tok]
                elif tok == "S":
                    pass
                elif tok in ("Y", "Z", "H", "G"):
                    raise DataFormatError(
                        f"{path}:{line_no}: Unsupported Touchstone parameter '{tok}'; only S-parameters are supported."
                    )
                elif tok in ("RI", "MA", "DB"):
                    fmt = tok
                elif tok == "R":
                    if idx + 1 >= len(tokens):
                        raise DataFormatError(f"{path}:{line_no}: Missing reference impedance after 'R'.")
                    idx += 1
                    try:
                        z0 = float(tokens[idx])
                    except ValueError as exc:
                        raise DataFormatError(
                            f"{label}:{line_no}: Invalid reference impedance '{sanitize_token(tokens[idx])}'."
                        ) from exc
                    if not math.isfinite(z0) or z0 <= 0 or z0 > 1e6:
                        raise DataFormatError(f"{label}:{line_no}: Reference impedance must be positive and <= 1e6 ohm.")
                else:
                    raise DataFormatError(f"{label}:{line_no}: Unrecognized option token '{sanitize_token(tok)}'.")
                idx += 1
            continue

        if len(freqs) >= MAX_S1P_POINTS:
            raise DataFormatError(f"{label}:{line_no}: Exceeds maximum allowed {MAX_S1P_POINTS} data points.")

        parts = cleaned.split()
        if len(parts) != 3:
            raise DataFormatError(
                f"{label}:{line_no}: Expected 3 numeric columns (freq, v1, v2), found {len(parts)}."
            )
        try:
            f_val, v1, v2 = float(parts[0]), float(parts[1]), float(parts[2])
        except ValueError as exc:
            raise DataFormatError(f"{label}:{line_no}: Non-numeric data entry.") from exc
        if not all(math.isfinite(x) for x in (f_val, v1, v2)) or f_val <= 0:
            raise DataFormatError(f"{label}:{line_no}: Frequency and S11 values must be finite (freq > 0).")

        f_mhz = f_val * unit_scale
        if not math.isfinite(f_mhz) or f_mhz <= 0:
            raise DataFormatError(f"{label}:{line_no}: Scaled frequency overflows or is non-positive.")

        if fmt == "RI":
            gamma = complex(v1, v2)
        elif fmt == "MA":
            if v1 < 0:
                raise DataFormatError(f"{label}:{line_no}: S11 magnitude cannot be negative in MA format.")
            gamma = cmath.rect(v1, math.radians(v2))
        else:  # DB
            if v1 < -MAX_S1P_DB or v1 > MAX_S1P_DB:
                raise DataFormatError(
                    f"{label}:{line_no}: S11 dB value must be between -{MAX_S1P_DB:g} and {MAX_S1P_DB:g}."
                )
            try:
                gamma = cmath.rect(10.0 ** (v1 / 20.0), math.radians(v2))
            except OverflowError as exc:
                raise DataFormatError(f"{label}:{line_no}: S11 dB value overflows floating-point range.") from exc

        try:
            gamma_abs = abs(gamma)
        except OverflowError as exc:
            raise DataFormatError(f"{label}:{line_no}: S11 magnitude overflows floating-point range.") from exc
        if not (math.isfinite(gamma.real) and math.isfinite(gamma.imag) and math.isfinite(gamma_abs)) or gamma_abs > MAX_GAMMA_MAG:
            raise DataFormatError(f"{label}:{line_no}: S11 value is non-finite or out of range.")

        mag = min(gamma_abs, 0.9999)
        try:
            denom = 1.0 - gamma
            if abs(denom) < 1e-9:
                z_val = complex(z0 * 1e4, 0.0)
            else:
                z_val = z0 * (1.0 + gamma) / denom
        except (OverflowError, ZeroDivisionError) as exc:
            raise DataFormatError(f"{label}:{line_no}: Derived impedance overflows floating-point range.") from exc
        if not (math.isfinite(z_val.real) and math.isfinite(z_val.imag)):
            raise DataFormatError(f"{label}:{line_no}: Derived impedance is non-finite.")

        freqs.append(round(f_mhz, 6))
        gamma_re.append(round(gamma.real, 5))
        gamma_im.append(round(gamma.imag, 5))
        r_ohm.append(round(max(0.0, min(z_val.real, 50_000.0)), 3))
        x_ohm.append(round(max(-50_000.0, min(z_val.imag, 50_000.0)), 3))
        vswr.append(round(min((1.0 + mag) / (1.0 - mag), 99.9), 4))
        rl_db.append(round(-20.0 * math.log10(max(mag, 1e-6)), 3))

    if not freqs:
        raise DataFormatError(f"Touchstone .s1p file contains no data rows: {path}")

    return {
        "source_name": path.name,
        "format": fmt,
        "z0_ohm": z0,
        "point_count": len(freqs),
        "freq_mhz": freqs,
        "gamma_re": gamma_re,
        "gamma_im": gamma_im,
        "r_ohm": r_ohm,
        "x_ohm": x_ohm,
        "vswr": vswr,
        "return_loss_db": rl_db,
    }


def write_text_file(path: Path, content: str, *, exclusive: bool = False) -> None:
    """Write UTF-8 text atomically without following symlinks, creating missing parents."""
    if path.is_symlink():
        raise OutputError(f"Refusing to write to symlink: {path.name}")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if exclusive and os.name != "posix":
            flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
            fd = os.open(path, flags, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
            return
        fd, tmp_name = tempfile.mkstemp(prefix=f".{path.stem}.", suffix=".tmp", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
            if exclusive:
                os.link(tmp_name, path)
                os.unlink(tmp_name)
            else:
                os.replace(tmp_name, path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
    except FileExistsError:
        if exclusive:
            raise
        raise OutputError(f"Failed to write output file {path.name}: file already exists.") from None
    except OSError as exc:
        raise OutputError(f"Failed to write output file {path.name}: {exc.strerror or exc}") from exc
