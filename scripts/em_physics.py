"""Electromagnetic modeling engine for the Antenna Designer Agent Skill.

Implements:
- High-precision sine/cosine integrals (Si, Ci) using Gauss-Legendre quadrature
  and asymptotic series.
- Balanis induced-EMF self and mutual impedance (Z_11, Z_12) for thin dipoles,
  ground images, and N-element Yagi-Uda parasitic arrays (I = Z^-1 V).
- Complex Fresnel ground reflection coefficients (Gamma_H, Gamma_V) for
  arbitrary wire orientations over lossy earth.
- Nine base antenna topologies, 3D spherical far-field integration, 2D slice
  extraction, beamwidth, F/B, F/S, and propagation-window capture scoring.
- Full-band frequency sweep, Smith chart locus, L-network match synthesis,
  power/loss budget, current/voltage standing wave profiles, FCC OET-65 MPE
  separation distances, curved-Earth skywave rays, and harmonic resonance table.
"""

from __future__ import annotations

import cmath
import functools
import itertools
import math
from dataclasses import replace as dc_replace
from datetime import datetime, timezone
from typing import Any

import numpy as np
from numpy.polynomial import chebyshev as np_cheb

from scripts import __version__
from scripts.antenna_catalog import (
    ALLOWED_YAGI_MATCH_RATIOS,
    SPEED_OF_LIGHT_M_S,
    DesignConfig,
    ValidationError,
    validate_config,
)
from scripts.exporters import generate_nec2_deck, generate_s1p

SCHEMA_VERSION = "1.0.0"
EULER_GAMMA = 0.5772156649015329
EPS_0_FACTOR = 17_975.10357473635  # 1 / (2 * pi * eps_0 * 1e6)
MU_0 = 4.0e-7 * math.pi
EARTH_RADIUS_KM = 6_371.0
METERS_TO_FEET = 3.280839895013123
KM_TO_MILES = 0.621371192237334
DBI_TO_DBD = 2.15
GAIN_FLOOR_DBI = -40.0

_GL_NODES, _GL_WEIGHTS = np.polynomial.legendre.leggauss(64)

# Yagi-Uda (length_ratio_vs_resonant_dipole, boom_position_lambda) relative to driven = 0.
YAGI_TEMPLATES: dict[int, list[tuple[str, float, float]]] = {
    2: [("Reflector", 1.055, -0.16), ("Driven", 0.992, 0.0)],
    3: [("Reflector", 1.058, -0.20), ("Driven", 0.994, 0.0), ("Director 1", 0.946, 0.17)],
    4: [
        ("Reflector", 1.055, -0.20),
        ("Driven", 0.994, 0.0),
        ("Director 1", 0.942, 0.16),
        ("Director 2", 0.922, 0.34),
    ],
    5: [
        ("Reflector", 1.058, -0.20),
        ("Driven", 0.994, 0.0),
        ("Director 1", 0.944, 0.15),
        ("Director 2", 0.928, 0.34),
        ("Director 3", 0.916, 0.56),
    ],
    6: [
        ("Reflector", 1.056, -0.20),
        ("Driven", 0.994, 0.0),
        ("Director 1", 0.944, 0.15),
        ("Director 2", 0.928, 0.33),
        ("Director 3", 0.918, 0.54),
        ("Director 4", 0.908, 0.77),
    ],
    7: [
        ("Reflector", 1.055, -0.20),
        ("Driven", 0.994, 0.0),
        ("Director 1", 0.944, 0.14),
        ("Director 2", 0.928, 0.32),
        ("Director 3", 0.918, 0.54),
        ("Director 4", 0.910, 0.78),
        ("Director 5", 0.902, 1.04),
    ],
    8: [
        ("Reflector", 1.055, -0.20),
        ("Driven", 0.994, 0.0),
        ("Director 1", 0.944, 0.14),
        ("Director 2", 0.928, 0.32),
        ("Director 3", 0.918, 0.54),
        ("Director 4", 0.910, 0.78),
        ("Director 5", 0.904, 1.04),
        ("Director 6", 0.896, 1.32),
    ],
}

# Precomputed asymptotic polynomial coefficients (highest power first) for np.polyval.
_SI_CI_F_COEFFS = np.array(
    [((-1) ** k) * math.factorial(2 * k) for k in range(6, -1, -1)], dtype=np.float64
)
_SI_CI_G_COEFFS = np.array(
    [((-1) ** k) * math.factorial(2 * k + 1) for k in range(6, -1, -1)], dtype=np.float64
)
HEIGHT_SWEEP_LAMBDAS = (0.10, 0.15, 0.20, 0.25, 0.35, 0.50, 0.65, 0.75, 1.00)
MATCH_RATIO_CANDIDATES = ALLOWED_YAGI_MATCH_RATIOS[1:]
DEFAULT_LINKED_BAND_TAPS_M = (
    ("10m", 5.00),
    ("12m", 5.68),
    ("15m", 6.66),
    ("17m", 7.82),
    ("20m", 10.00),
    ("30m", 14.00),
    ("40m", 19.85),
    ("60m", 26.55),
    ("80m", 37.90),
    ("160m", 74.80),
)


_GL_U = 0.5 * (_GL_NODES + 1.0)
_GL_W_OVER_U = 0.5 * _GL_WEIGHTS / _GL_U


def _si_cin_gl(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Reference Si(x) and Cin(x) on [0, 30] via 64-point Gauss-Legendre quadrature."""
    t = x[:, None] * _GL_U[None, :]
    si = np.sin(t) @ _GL_W_OVER_U
    # 2 * sin^2(t/2) avoids catastrophic cancellation in 1 - cos(t) near t = 0.
    cin = (2.0 * (np.sin(0.5 * t) ** 2)) @ _GL_W_OVER_U
    return si, cin


@functools.lru_cache(maxsize=1)
def _si_cin_cheb_panels() -> tuple[np.ndarray, np.ndarray]:
    """Build 2-panel degree-32 Chebyshev fits (stacked [Si, Cin]) on [0, 30] (~1e-14 error)."""
    # Fit Cin (smooth at 0) instead of Ci (logarithmic singularity at 0).
    si_lo = np_cheb.Chebyshev.interpolate(lambda z: _si_cin_gl(z)[0], 32, domain=(0.0, 15.0)).coef
    cin_lo = np_cheb.Chebyshev.interpolate(lambda z: _si_cin_gl(z)[1], 32, domain=(0.0, 15.0)).coef
    si_hi = np_cheb.Chebyshev.interpolate(lambda z: _si_cin_gl(z)[0], 32, domain=(15.0, 30.0)).coef
    cin_hi = np_cheb.Chebyshev.interpolate(lambda z: _si_cin_gl(z)[1], 32, domain=(15.0, 30.0)).coef
    return np.column_stack((si_lo, cin_lo)), np.column_stack((si_hi, cin_hi))


def _si_ci_array(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized Si(x) and Ci(x) using Taylor (<=1e-5), Chebyshev (<=30), and asymptotic (>30)."""
    arr = np.asarray(x, dtype=np.float64)
    ax = np.maximum(np.abs(arr), 1e-12)
    si = np.empty_like(ax)
    ci = np.empty_like(ax)

    m_tiny = ax <= 1e-5
    if np.any(m_tiny):
        xt = ax[m_tiny]
        xt2 = xt * xt
        si[m_tiny] = xt * (1.0 - xt2 / 18.0)
        ci[m_tiny] = EULER_GAMMA + np.log(xt) - 0.25 * xt2

    m_mid = (~m_tiny) & (ax <= 30.0)
    if np.any(m_mid):
        panel_lo, panel_hi = _si_cin_cheb_panels()
        m_lo = m_mid & (ax <= 15.0)
        if np.any(m_lo):
            xl = ax[m_lo]
            vals = np_cheb.chebval((xl - 7.5) / 7.5, panel_lo)
            si[m_lo] = vals[0]
            ci[m_lo] = EULER_GAMMA + np.log(xl) - vals[1]
        m_hi = m_mid & ~m_lo
        if np.any(m_hi):
            xh = ax[m_hi]
            vals = np_cheb.chebval((xh - 22.5) / 7.5, panel_hi)
            si[m_hi] = vals[0]
            ci[m_hi] = EULER_GAMMA + np.log(xh) - vals[1]

    m_far = ax > 30.0
    if np.any(m_far):
        xf = ax[m_far]
        inv = 1.0 / xf
        inv2 = inv * inv
        f_val = inv * np.polyval(_SI_CI_F_COEFFS, inv2)
        g_val = inv2 * np.polyval(_SI_CI_G_COEFFS, inv2)
        sx = np.sin(xf)
        cx = np.cos(xf)
        si[m_far] = 0.5 * math.pi - f_val * cx - g_val * sx
        ci[m_far] = f_val * sx - g_val * cx

    return np.where(arr >= 0.0, si, -si), ci


def si_ci(x: float) -> tuple[float, float]:
    """Compute sine integral Si(x) and cosine integral Ci(x) for real x."""
    xf = float(x)
    ax = max(abs(xf), 1e-12)
    if ax <= 1e-5:
        ax2 = ax * ax
        si_val = ax * (1.0 - ax2 / 18.0)
        ci_val = EULER_GAMMA + math.log(ax) - 0.25 * ax2
        return (si_val if xf >= 0.0 else -si_val), ci_val
    if ax <= 30.0:
        panel_lo, panel_hi = _si_cin_cheb_panels()
        if ax <= 15.0:
            vals = np_cheb.chebval((ax - 7.5) / 7.5, panel_lo)
        else:
            vals = np_cheb.chebval((ax - 22.5) / 7.5, panel_hi)
        return (float(vals[0]) if xf >= 0.0 else -float(vals[0])), EULER_GAMMA + math.log(ax) - float(vals[1])

    inv = 1.0 / ax
    inv2 = inv * inv
    f_val = inv * float(np.polyval(_SI_CI_F_COEFFS, inv2))
    g_val = inv2 * float(np.polyval(_SI_CI_G_COEFFS, inv2))
    sx, cx = math.sin(ax), math.cos(ax)
    si_val = 0.5 * math.pi - f_val * cx - g_val * sx
    ci_val = f_val * sx - g_val * cx
    return (si_val if xf >= 0.0 else -si_val), ci_val


def _dipole_self_impedance_vec(
    length_m: float | np.ndarray, radius_m: float | np.ndarray, k: np.ndarray
) -> np.ndarray:
    """Vectorized induced-EMF self-impedance (Balanis Eq. 8-60) over wavenumber array k."""
    kl = np.maximum(k * length_m, 0.25)
    sin_half = np.sin(0.5 * kl)
    denom = np.maximum(sin_half * sin_half, 0.08)
    arg_a = np.maximum(2.0 * k * radius_m * radius_m / np.maximum(length_m, 1e-6), 1e-12)
    si_all, ci_all = _si_ci_array(np.stack(np.broadcast_arrays(kl, 2.0 * kl, arg_a), axis=0))
    si_kl, si_2kl = si_all[0], si_all[1]
    ci_kl, ci_2kl, ci_a = ci_all[0], ci_all[1], ci_all[2]
    cin_kl = EULER_GAMMA + np.log(kl) - ci_kl
    cin_2kl = EULER_GAMMA + np.log(2.0 * kl) - ci_2kl
    c_kl = np.cos(kl)
    s_kl = np.sin(kl)
    r_m = 30.0 * (2.0 * cin_kl + c_kl * (2.0 * cin_kl - cin_2kl) + s_kl * (si_2kl - 2.0 * si_kl))
    x_m = 30.0 * (2.0 * si_kl + c_kl * (2.0 * si_kl - si_2kl) - s_kl * (2.0 * ci_kl - ci_2kl - ci_a))
    return np.maximum(r_m / denom, 0.5) + 1j * (x_m / denom)


def _mutual_impedance_vec(
    distance_m: float | np.ndarray, length_avg_m: float | np.ndarray, k: np.ndarray
) -> np.ndarray:
    """Vectorized induced-EMF mutual impedance Z_12 between parallel dipoles over k."""
    d = np.maximum(distance_m, 1e-4)
    l_avg = np.maximum(length_avg_m, 1e-4)
    hyp = np.hypot(d, l_avg)
    si_all, ci_all = _si_ci_array(
        np.stack(np.broadcast_arrays(k * d, k * (hyp + l_avg), np.maximum(k * (hyp - l_avg), 1e-12)), axis=0)
    )
    return 30.0 * (2.0 * ci_all[0] - ci_all[1] - ci_all[2]) - 30.0j * (2.0 * si_all[0] - si_all[1] - si_all[2])


def _yagi_z_matrix(
    el_lengths: list[float],
    el_pos_y: list[float],
    el_radii: list[float],
    h: float,
    wl: np.ndarray,
    k: np.ndarray,
    gh_norm: np.ndarray | complex,
    is_fs: bool,
) -> np.ndarray:
    """Build batched (F, N, N) induced-EMF mutual impedance matrices in a handful of NumPy calls."""
    n_el = len(el_lengths)
    n_f = len(k)
    lens = np.asarray(el_lengths, dtype=np.float64)
    pos = np.asarray(el_pos_y, dtype=np.float64)
    rads = np.asarray(el_radii, dtype=np.float64)
    k_col = k[:, None]
    gh_col = gh_norm[:, None] if isinstance(gh_norm, np.ndarray) else gh_norm

    z_mat = np.empty((n_f, n_el, n_el), dtype=np.complex128)
    diag = _dipole_self_impedance_vec(lens[None, :], rads[None, :], k_col)
    if not is_fs:
        diag = diag + _mutual_impedance_vec(np.maximum(2.0 * h, 0.05 * wl[:, None]), lens[None, :], k_col) * gh_col
    idx_diag = np.arange(n_el)
    z_mat[:, idx_diag, idx_diag] = diag

    iu, ju = np.triu_indices(n_el, k=1)
    if len(iu):
        dists = np.abs(pos[iu] - pos[ju])[None, :]
        l_avg = (0.5 * (lens[iu] + lens[ju]))[None, :]
        zij = _mutual_impedance_vec(dists, l_avg, k_col)
        if not is_fs:
            zij = zij + _mutual_impedance_vec(np.hypot(dists, 2.0 * h), l_avg, k_col) * gh_col
        z_mat[:, iu, ju] = zij
        z_mat[:, ju, iu] = zij
    return z_mat


def dipole_self_impedance(length_m: float, radius_m: float, k: float) -> complex:
    """Induced-EMF self-impedance of a center-fed thin dipole (Balanis Eq. 8-60)."""
    kl = max(k * length_m, 0.25)
    # Avoid singular input-terminal division near integer-wavelength kl = 2*pi*n.
    sin_half = math.sin(0.5 * kl)
    denom = max(sin_half * sin_half, 0.08)

    si_kl, ci_kl = si_ci(kl)
    si_2kl, ci_2kl = si_ci(2.0 * kl)
    cin_kl = EULER_GAMMA + math.log(kl) - ci_kl
    cin_2kl = EULER_GAMMA + math.log(2.0 * kl) - ci_2kl

    r_m = 30.0 * (
        2.0 * cin_kl
        + math.cos(kl) * (2.0 * cin_kl - cin_2kl)
        + math.sin(kl) * (si_2kl - 2.0 * si_kl)
    )
    arg_a = max(2.0 * k * radius_m * radius_m / max(length_m, 1e-6), 1e-12)
    _, ci_a = si_ci(arg_a)
    x_m = 30.0 * (
        2.0 * si_kl
        + math.cos(kl) * (2.0 * si_kl - si_2kl)
        - math.sin(kl) * (2.0 * ci_kl - ci_2kl - ci_a)
    )
    return complex(max(r_m / denom, 0.5), x_m / denom)


@functools.lru_cache(maxsize=256)
def find_resonant_dipole_length(wavelength_m: float, radius_m: float) -> float:
    """Return physical dipole length (m) where induced-EMF reactance crosses zero."""
    k = 2.0 * math.pi / wavelength_m
    lo = 0.42 * wavelength_m
    hi = 0.50 * wavelength_m
    for _ in range(28):
        mid = 0.5 * (lo + hi)
        if dipole_self_impedance(mid, radius_m, k).imag < 0.0:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def mutual_impedance_parallel(distance_m: float, length_avg_m: float, k: float) -> complex:
    """Induced-EMF mutual impedance Z_12 between parallel side-by-side ~half-wave dipoles."""
    d = max(distance_m, 1e-4)
    l = max(length_avg_m, 1e-4)
    u0 = k * d
    hyp = math.hypot(d, l)
    u1 = k * (hyp + l)
    u2 = max(k * (hyp - l), 1e-12)
    si0, ci0 = si_ci(u0)
    si1, ci1 = si_ci(u1)
    si2, ci2 = si_ci(u2)
    r12 = 30.0 * (2.0 * ci0 - ci1 - ci2)
    x12 = -30.0 * (2.0 * si0 - si1 - si2)
    return complex(r12, x12)


def _ground_eps_c(freq_mhz: float, ground: dict[str, Any]) -> complex:
    return complex(ground["eps_r"], -EPS_0_FACTOR * ground["sigma_s_m"] / max(freq_mhz, 1e-6))


def fresnel_reflection(
    elev_rad: np.ndarray, freq_mhz: float, ground: dict[str, Any]
) -> tuple[np.ndarray, np.ndarray]:
    """Return (Gamma_H, Gamma_V) Fresnel reflection coefficients for elevation angle array."""
    if ground["is_free_space"]:
        zeros = np.zeros_like(elev_rad, dtype=np.complex128)
        return zeros, zeros
    if ground["is_perfect"]:
        return -np.ones_like(elev_rad, dtype=np.complex128), np.ones_like(
            elev_rad, dtype=np.complex128
        )

    eps_c = _ground_eps_c(freq_mhz, ground)
    sin_a = np.sin(elev_rad)
    cos_a = np.cos(elev_rad)
    root = np.sqrt(eps_c - cos_a * cos_a)
    # Enforce passive branch (Re >= 0) so |Gamma| <= 1.
    root = np.where(root.real < 0, -root, root)
    gamma_h = (sin_a - root) / (sin_a + root)
    gamma_v = (eps_c * sin_a - root) / (eps_c * sin_a + root)
    return gamma_h, gamma_v


def fresnel_normal_h(freq_mhz: float, ground: dict[str, Any]) -> complex:
    """Horizontal Fresnel reflection coefficient at normal incidence (zenith)."""
    if ground["is_free_space"]:
        return 0.0j
    if ground["is_perfect"]:
        return -1.0 + 0.0j
    root = cmath.sqrt(_ground_eps_c(freq_mhz, ground))
    if root.real < 0.0:
        root = -root
    return (1.0 - root) / (1.0 + root)


def _fresnel_normal_h_vec(freqs_mhz: np.ndarray, ground: dict[str, Any]) -> np.ndarray | complex:
    """Vectorized horizontal Fresnel reflection at normal incidence over frequency array."""
    if ground["is_free_space"]:
        return 0.0j
    if ground["is_perfect"]:
        return -1.0 + 0.0j
    eps_c = ground["eps_r"] - 1j * (EPS_0_FACTOR * ground["sigma_s_m"] / np.maximum(freqs_mhz, 1e-6))
    root = np.sqrt(eps_c)
    root = np.where(root.real < 0.0, -root, root)
    return (1.0 - root) / (1.0 + root)


def _is_end_fed(config: DesignConfig) -> bool:
    return config.antenna_type == "efhw" or (
        config.antenna_type == "linked_wire" and config.linked_feed_mode == "end_fed"
    )


def _resolve_yagi_specs(
    config: DesignConfig, half_wave_phys: float, design_wl: float, default_diam_mm: float
) -> tuple[dict[str, Any], ...]:
    if config.yagi_custom_elements:
        return config.yagi_custom_elements
    template = YAGI_TEMPLATES[config.yagi_elements]
    return tuple(
        {
            "name": label,
            "role": "driven" if idx == 1 else ("reflector" if idx == 0 else "director"),
            "length_m": half_wave_phys * ratio,
            "position_m": pos * design_wl,
            "diameter_mm": default_diam_mm,
            "feed_amp": 1.0,
            "feed_phase_deg": 0.0,
        }
        for idx, (label, ratio, pos) in enumerate(template)
    )


def conductor_ohmic_resistance(length_m: float, radius_m: float, freq_mhz: float, sigma: float) -> float:
    """Approximate RF skin-effect loss resistance (ohms) for sinusoidal dipole current."""
    freq_hz = freq_mhz * 1e6
    r_surf = math.sqrt(math.pi * freq_hz * MU_0 / max(sigma, 1.0))
    # Factor 0.5 accounts for sinusoidal current integral int sin^2 = L/2.
    return 0.5 * (length_m / (2.0 * math.pi * max(radius_m, 1e-6))) * r_surf


def ground_proximity_loss(height_lambda: float, ground: dict[str, Any]) -> float:
    """Approximate near-ground dissipation resistance (ohms) for horizontal radiators."""
    if ground["is_free_space"] or ground["is_perfect"]:
        return 0.0
    hl = max(height_lambda, 0.02)
    return float(ground["proximity_loss_ohm"]) * math.exp(-hl / 0.18)


def vertical_radial_loss(radial_count: int, ground: dict[str, Any]) -> float:
    """Empirical ground-screen loss resistance (ohms) for a quarter-wave vertical."""
    if ground["is_free_space"] or ground["is_perfect"]:
        return 0.0
    base = max(float(ground["proximity_loss_ohm"]), 0.5) * 2.2
    # Diminishing returns from 1 radial toward 120 radials (Brown-Lewis-Epstein curve).
    return max(0.3, base / (radial_count ** 0.55) + 0.15 * float(ground["proximity_loss_ohm"]) / 11.0)


def _rot_xy(x: float, y: float, azimuth_deg: float) -> tuple[float, float]:
    """Rotate (x, y) clockwise by azimuth_deg (+Y is North / 0 deg, +X is East / 90 deg)."""
    rad = math.radians(azimuth_deg)
    c = math.cos(rad)
    s = math.sin(rad)
    return (x * c + y * s, -x * s + y * c)


def _build_geometry_and_currents(
    config: DesignConfig, catalog: dict[str, Any], freq_mhz: float
) -> tuple[list[dict[str, Any]], complex, float, float, dict[str, Any]]:
    """Build wire list, raw feedpoint impedance, radiation R, loss R, and metadata."""
    wavelength_m = SPEED_OF_LIGHT_M_S / (freq_mhz * 1e6)
    k = 2.0 * math.pi / wavelength_m
    wire_info = catalog["wires"][config.wire_gauge]
    radius_m = (wire_info["diameter_mm"] * 1e-3) / 2.0
    ground = catalog["grounds"][config.ground_type]

    # Reference resonant length at the user's nominal design frequency (physical wire does not change during sweep).
    design_wl = SPEED_OF_LIGHT_M_S / (config.frequency_mhz * 1e6)
    res_len_design = find_resonant_dipole_length(design_wl, radius_m)
    # Apply user velocity factor ratio relative to nominal 0.95 bare-wire factor.
    vf_scale = config.velocity_factor / 0.95
    half_wave_phys = res_len_design * vf_scale

    h = 0.0 if ground["is_free_space"] else config.height_m
    hl = h / wavelength_m if not ground["is_free_space"] else 10.0
    gh_norm = fresnel_normal_h(freq_mhz, ground)
    az = config.azimuth_deg

    wires: list[dict[str, Any]] = []
    extras: dict[str, Any] = {
        "insulators": [],
        "linked_summary": None,
        "yagi_ports": [],
        "boom_length_m": None,
        "yagi_warnings": [],
        "match_ratio_override": None,
        "xfmr_loss_override": None,
        "xfmr_type_override": None,
    }

    def add_wire(
        tag: int,
        name: str,
        role: str,
        p1: tuple[float, float, float],
        p2: tuple[float, float, float],
        *,
        is_feed: bool = False,
        feed_frac: float = 0.5,
        feed_amp: float = 1.0,
        feed_phase_deg: float = 0.0,
        current: complex = 1.0 + 0.0j,
        segments: int = 21,
        wire_radius_m: float | None = None,
    ) -> None:
        rx1, ry1 = _rot_xy(p1[0], p1[1], az)
        rx2, ry2 = _rot_xy(p2[0], p2[1], az)
        length = math.dist((rx1, ry1, p1[2]), (rx2, ry2, p2[2]))
        seg_count = max(5, min(51, segments | 1))
        rad = radius_m if wire_radius_m is None else wire_radius_m
        wires.append(
            {
                "tag": tag,
                "name": name,
                "role": role,
                "p1": [round(rx1, 4), round(ry1, 4), round(p1[2], 4)],
                "p2": [round(rx2, 4), round(ry2, 4), round(p2[2], 4)],
                "length_m": round(length, 4),
                "length_ft": round(length * METERS_TO_FEET, 3),
                "radius_m": round(rad, 6),
                "diameter_mm": round(rad * 2000.0, 3),
                "segments": seg_count,
                "is_feed": is_feed,
                "feed_segment": max(1, min(seg_count, int(round(feed_frac * seg_count)))),
                "feed_amp": round(feed_amp, 4),
                "feed_phase_deg": round(feed_phase_deg, 2),
                "current_mag": round(abs(current), 4),
                "current_phase_deg": round(math.degrees(cmath.phase(current)), 2),
                "current_complex": current,
                "feed_frac": feed_frac,
            }
        )

    atype = config.antenna_type

    if atype in ("dipole", "nvis", "efhw", "ocfd"):
        length = half_wave_phys * (0.985 if atype == "efhw" else 1.0)
        feed_frac = {"dipole": 0.5, "nvis": 0.5, "efhw": 0.05, "ocfd": 0.333}[atype]
        add_wire(
            1,
            "Radiator",
            "driven",
            (-0.5 * length, 0.0, h),
            (0.5 * length, 0.0, h),
            is_feed=True,
            feed_frac=feed_frac,
        )
        z11 = dipole_self_impedance(length, radius_m, k)
        z_img = (
            mutual_impedance_parallel(max(2.0 * h, 0.04 * wavelength_m), length, k) * (-gh_norm)
            if not ground["is_free_space"]
            else 0.0j
        )
        z_center = z11 - z_img

        if atype == "nvis" and config.nvis_reflector and not ground["is_free_space"]:
            ref_len = length * 1.05
            ref_h = min(0.15, max(0.05, 0.1 * h))
            add_wire(
                2,
                "Ground Reflector",
                "reflector",
                (-0.5 * ref_len, 0.0, ref_h),
                (0.5 * ref_len, 0.0, ref_h),
                current=complex(-0.42, 0.28),
            )
            z_center = complex(max(z_center.real * 0.92, 10.0), z_center.imag - 8.0)

        if atype == "efhw":
            # Feed near voltage antinode: scale center impedance by ~34x (2450 ohm nominal at resonance).
            z_raw = complex(max(z_center.real * 33.8, 400.0), z_center.imag * 28.0)
        elif atype == "ocfd":
            # Feed at 1/3 point: 1 / sin^2(pi/3) = 4/3, plus real-world coupling ~2.7x -> ~200 ohm.
            z_raw = complex(max(z_center.real * 2.74, 45.0), z_center.imag * 2.1)
        else:
            z_raw = z_center

        r_rad = max(z_center.real, 5.0)

    elif atype == "inverted_v":
        length = half_wave_phys * 0.975  # Slight shortening from drooping ends.
        half_len = 0.5 * length
        half_apex = math.radians(0.5 * config.apex_angle_deg)
        dx = half_len * math.sin(half_apex)
        dz = half_len * math.cos(half_apex)
        end_z = max(0.1, h - dz) if not ground["is_free_space"] else h - dz
        add_wire(1, "Left Leg", "driven", (-dx, 0.0, end_z), (0.0, 0.0, h), is_feed=True, feed_frac=0.95, segments=15)
        add_wire(2, "Right Leg", "driven", (0.0, 0.0, h), (dx, 0.0, end_z), is_feed=False, segments=15)
        z11 = dipole_self_impedance(length, radius_m, k)
        eff_h = 0.5 * (h + end_z)
        z_img = (
            mutual_impedance_parallel(max(2.0 * eff_h, 0.05 * wavelength_m), length, k) * (-gh_norm)
            if not ground["is_free_space"]
            else 0.0j
        )
        # Drooping ends reduce radiation resistance toward ~50 ohm at 120 deg apex.
        droop_factor = 0.72 * (math.sin(half_apex) ** 0.7) + 0.28 * (math.sin(half_apex) ** 2)
        z_raw = complex(max((z11.real - z_img.real) * droop_factor, 10.0), (z11.imag - z_img.imag) * 0.9)
        r_rad = max(z_raw.real, 5.0)

    elif atype == "vertical":
        q_len = 0.5 * half_wave_phys
        base_z = h
        add_wire(1, "Vertical Radiator", "driven", (0.0, 0.0, base_z), (0.0, 0.0, base_z + q_len), is_feed=True, feed_frac=0.05)
        # Draw up to 16 visual radial wires in geometry (record actual radial_count in metadata).
        if not ground["is_free_space"]:
            vis_radials = min(config.radial_count, 16)
            for idx in range(vis_radials):
                ang = 2.0 * math.pi * idx / vis_radials
                rx = q_len * math.cos(ang)
                ry = q_len * math.sin(ang)
                rz = max(0.05, base_z - 0.15 * q_len) if base_z > 0.3 else 0.02
                add_wire(
                    idx + 2,
                    f"Radial {idx + 1}",
                    "radial",
                    (0.0, 0.0, base_z),
                    (rx, ry, rz),
                    current=0.0j,
                    segments=7,
                )
        z_dip = dipole_self_impedance(2.0 * q_len, radius_m, k)
        if ground["is_free_space"]:
            z_raw = z_dip
        elif base_z > 0.05 * wavelength_m:
            # Elevated ground-plane vertical: ~36 to 42 ohm depending on droop.
            z_raw = 0.52 * z_dip
        else:
            z_raw = 0.5 * z_dip
        r_rad = max(z_raw.real, 5.0)

    elif atype == "yagi":
        specs = _resolve_yagi_specs(config, half_wave_phys, design_wl, wire_info["diameter_mm"])
        n_el = len(specs)
        el_lengths = [sp["length_m"] for sp in specs]
        el_pos_y = [sp["position_m"] for sp in specs]
        el_radii = [sp["diameter_mm"] * 5e-4 for sp in specs]
        extras["boom_length_m"] = round(max(el_pos_y) - min(el_pos_y), 4)

        sorted_pos = sorted(el_pos_y)
        min_sep = min(b - a for a, b in itertools.pairwise(sorted_pos))
        if min_sep < 0.02 * wavelength_m and abs(freq_mhz - config.frequency_mhz) < 1e-6:
            extras["yagi_warnings"].append(
                (
                    "YAGI_CLOSE_SPACING",
                    "Very Close Yagi Element Spacing",
                    f"Minimum element spacing is {min_sep:.3f} m ({min_sep * METERS_TO_FEET:.2f} ft, {min_sep / wavelength_m:.3f} lambda). "
                    "Verify strong mutual coupling with a full NEC-2 run.",
                )
            )

        z_mat = _yagi_z_matrix(
            el_lengths,
            el_pos_y,
            el_radii,
            h,
            np.array([wavelength_m]),
            np.array([k]),
            gh_norm,
            bool(ground["is_free_space"]),
        )[0]

        v_vec = np.zeros(n_el, dtype=np.complex128)
        driven_indices: list[int] = []
        for idx, sp in enumerate(specs):
            if sp["role"] == "driven":
                amp = float(sp.get("feed_amp", 1.0))
                if amp > 0.0:
                    v_vec[idx] = cmath.rect(amp, math.radians(float(sp.get("feed_phase_deg", 0.0))))
                    driven_indices.append(idx)
        try:
            i_vec = np.linalg.solve(z_mat, v_vec)
        except np.linalg.LinAlgError as exc:
            raise ValidationError(
                "Yagi impedance matrix is singular; adjust element lengths or spacing."
            ) from exc

        ref_idx = driven_indices[0]
        i_ref = i_vec[ref_idx] if abs(i_vec[ref_idx]) > 1e-12 else 1e-12 + 0j
        if len(driven_indices) == 1:
            z_raw = v_vec[ref_idx] / i_ref
        else:
            # Combined equivalent impedance from total complex power S = 0.5 * sum(V * conj(I)).
            # Note np.vdot(a, b) computes sum(conj(a) * b), so vdot(i, v) = sum(v * conj(i)).
            s_tot = complex(np.vdot(i_vec, v_vec))
            v_ref2 = float(abs(v_vec[ref_idx]) ** 2)
            z_raw = (v_ref2 / s_tot.conjugate()) if abs(s_tot) > 1e-12 else complex(25.0, 0.0)
        if z_raw.real < 6.0:
            z_raw = complex(6.0, z_raw.imag)

        ports: list[dict[str, Any]] = []
        for d_idx in driven_indices:
            i_d = i_vec[d_idx]
            z_d = (v_vec[d_idx] / i_d) if abs(i_d) > 1e-12 else complex(1e4, 0.0)
            ports.append(
                {
                    "name": specs[d_idx]["name"],
                    "feed_amp": round(float(specs[d_idx].get("feed_amp", 1.0)), 3),
                    "feed_phase_deg": round(float(specs[d_idx].get("feed_phase_deg", 0.0)), 1),
                    "r_ohm": round(float(z_d.real), 2),
                    "x_ohm": round(float(z_d.imag), 2),
                    "current_rel": round(float(abs(i_d / i_ref)), 3),
                }
            )
            if z_d.real < 0.0 and abs(freq_mhz - config.frequency_mhz) < 1e-6:
                extras["yagi_warnings"].append(
                    (
                        "YAGI_NEG_ACTIVE_R",
                        f"Negative Active Resistance on {specs[d_idx]['name']}",
                        f"Port active impedance is {z_d.real:.1f} {z_d.imag:+.1f}j ohm (absorbing coupled power). "
                        "Adjust element spacing or feed phase.",
                    )
                )
        extras["yagi_ports"] = ports

        i_norm = i_vec / i_ref
        for idx, sp in enumerate(specs):
            el_len = el_lengths[idx]
            py = el_pos_y[idx]
            is_drv = idx in driven_indices
            add_wire(
                idx + 1,
                sp["name"],
                sp["role"],
                (-0.5 * el_len, py, h),
                (0.5 * el_len, py, h),
                is_feed=is_drv,
                feed_amp=float(sp.get("feed_amp", 1.0)) if is_drv else 0.0,
                feed_phase_deg=float(sp.get("feed_phase_deg", 0.0)) if is_drv else 0.0,
                current=complex(i_norm[idx]),
                wire_radius_m=el_radii[idx],
            )
        r_rad = max(z_raw.real, 5.0)
        if config.yagi_match_ratio == "auto":
            z0 = config.system_z0_ohm
            best_r = min(
                MATCH_RATIO_CANDIDATES,
                key=lambda rs: abs(math.log((z_raw.real / _parse_ratio(rs)) / z0)),
            )
            extras["match_ratio_override"] = best_r
        else:
            extras["match_ratio_override"] = config.yagi_match_ratio

    elif atype == "linked_wire":
        fmode = config.linked_feed_mode
        gap_m = config.linked_insulator_gap_m
        default_tot = 20.2 if half_wave_phys <= 20.2 else round(half_wave_phys * 1.02, 2)
        total_m = float(config.linked_total_length_m) if config.linked_total_length_m is not None else default_tot
        active_m = float(config.linked_active_length_m) if config.linked_active_length_m is not None else min(total_m, round(half_wave_phys, 3))
        active_m = min(active_m, total_m)
        gap_count = 2 if fmode == "center_fed" else 1
        tail_total_m = max(0.0, total_m - active_m - gap_m * gap_count)

        # Capacitive end-loading across the non-conductive plastic insulator from the floating tail.
        cap_frac = (
            0.018 * math.exp(-gap_m / 0.03) * min(1.0, tail_total_m / max(active_m, 0.1))
            if tail_total_m > 0.02
            else 0.0
        )
        l_eff = active_m * (1.0 + cap_frac)

        insulators: list[list[float]] = []
        if fmode == "end_fed":
            x0 = -0.5 * total_m
            x_act_end = x0 + active_m
            add_wire(1, "Active Radiator", "driven", (x0, 0.0, h), (x_act_end, 0.0, h), is_feed=True, feed_frac=0.05)
            if tail_total_m > 0.02:
                ix, iy = _rot_xy(x_act_end + 0.5 * gap_m, 0.0, az)
                insulators.append([round(ix, 4), round(iy, 4), round(h, 4)])
                add_wire(
                    2,
                    "Isolated Tail (Inactive)",
                    "inactive_tail",
                    (x_act_end + gap_m, 0.0, h),
                    (x0 + total_m, 0.0, h),
                    current=0.0j,
                    segments=11,
                )
        else:
            half_act = 0.5 * active_m
            half_tot = 0.5 * total_m
            half_tail = max(0.0, half_tot - half_act - gap_m)
            add_wire(1, "Active Radiator", "driven", (-half_act, 0.0, h), (half_act, 0.0, h), is_feed=True, feed_frac=0.5)
            if half_tail > 0.01:
                for sign, tag, label in ((-1.0, 2, "Left Tail (Inactive)"), (1.0, 3, "Right Tail (Inactive)")):
                    ix, iy = _rot_xy(sign * (half_act + 0.5 * gap_m), 0.0, az)
                    insulators.append([round(ix, 4), round(iy, 4), round(h, 4)])
                    p_a = (sign * (half_act + gap_m), 0.0, h)
                    p_b = (sign * half_tot, 0.0, h)
                    add_wire(tag, label, "inactive_tail", p_a if sign > 0 else p_b, p_b if sign > 0 else p_a, current=0.0j, segments=9)

        z11 = dipole_self_impedance(l_eff, radius_m, k)
        z_img = (
            mutual_impedance_parallel(max(2.0 * h, 0.04 * wavelength_m), l_eff, k) * (-gh_norm)
            if not ground["is_free_space"]
            else 0.0j
        )
        z_center = z11 - z_img
        if fmode == "end_fed":
            z_raw = complex(max(z_center.real * 33.8, 400.0), z_center.imag * 28.0)
            extras["match_ratio_override"] = "49:1"
            extras["xfmr_loss_override"] = 0.5
            extras["xfmr_type_override"] = "49:1 Impedance Unun + Line Isolator (End-Fed)"
        else:
            z_raw = z_center
            extras["match_ratio_override"] = "1:1"
            extras["xfmr_loss_override"] = 0.1
            extras["xfmr_type_override"] = "1:1 Current Balun (Center-Fed Linked Dipole)"
        r_rad = max(z_center.real, 5.0)

        # Build discrete tap positions and segment cut-list via np.diff.
        if config.linked_tap_positions_m:
            taps = [float(t) for t in config.linked_tap_positions_m if t <= total_m + 1e-6]
        else:
            taps = [t for _, t in DEFAULT_LINKED_BAND_TAPS_M if t <= total_m + 1e-6]
        stops = sorted({0.0, total_m, *(round(t, 4) for t in taps)})
        band_by_tap = {round(t, 2): b for b, t in DEFAULT_LINKED_BAND_TAPS_M}
        last_stop_idx = len(stops) - 1
        segments_info = [
            {
                "segment": idx + 1,
                "start_m": round(s0, 3),
                "end_m": round(s1, 3),
                "length_m": round(s1 - s0, 3),
                "length_ft": round((s1 - s0) * METERS_TO_FEET, 2),
                "band_hint": band_by_tap.get(round(s1, 2), "Full" if idx + 1 == last_stop_idx else "Tap"),
                "active": s1 <= active_m + 1e-4,
            }
            for idx, (s0, s1) in enumerate(itertools.pairwise(stops))
        ]
        # Approximate half-wave resonant frequency of the active length.
        est_res_mhz = (SPEED_OF_LIGHT_M_S * 0.475 * vf_scale / max(l_eff, 0.1)) / 1e6
        extras["insulators"] = insulators
        extras["linked_summary"] = {
            "feed_mode": fmode,
            "total_length_m": round(total_m, 3),
            "total_length_ft": round(total_m * METERS_TO_FEET, 2),
            "active_length_m": round(active_m, 3),
            "active_length_ft": round(active_m * METERS_TO_FEET, 2),
            "tail_length_m": round(tail_total_m, 3),
            "tail_length_ft": round(tail_total_m * METERS_TO_FEET, 2),
            "insulator_gap_m": round(gap_m, 4),
            "cap_loading_pct": round(cap_frac * 100.0, 2),
            "estimated_resonant_mhz": round(est_res_mhz, 4),
            "tap_positions_m": [round(t, 3) for t in taps],
            "segments": segments_info,
        }

    else:  # delta_loop
        perim = 2.0 * half_wave_phys * 1.03  # Full-wave loop formula (~1005 / f_MHz ft).
        side = perim / 3.0
        tri_h = side * math.sqrt(3.0) / 2.0
        if config.loop_orientation == "horizontal":
            p_a = (0.0, -tri_h / 3.0, h)
            p_b = (0.5 * side, 2.0 * tri_h / 3.0, h)
            p_c = (-0.5 * side, 2.0 * tri_h / 3.0, h)
        else:
            base_z = max(0.3, h - tri_h) if not ground["is_free_space"] else h - tri_h
            p_a = (0.0, 0.0, base_z)
            p_b = (0.5 * side, 0.0, base_z + tri_h)
            p_c = (-0.5 * side, 0.0, base_z + tri_h)
        add_wire(1, "Side A (Feed)", "driven", p_a, p_b, is_feed=True, feed_frac=0.5, current=1.0 + 0.0j, segments=15)
        add_wire(2, "Side B", "driven", p_b, p_c, current=cmath.rect(1.0, math.radians(-120.0)), segments=15)
        add_wire(3, "Side C", "driven", p_c, p_a, current=cmath.rect(1.0, math.radians(120.0)), segments=15)
        z_ref = dipole_self_impedance(0.5 * perim / 1.03, radius_m, k)
        z_img = (
            mutual_impedance_parallel(max(2.0 * h, 0.08 * wavelength_m), side, k) * (-gh_norm) * 0.45
            if not ground["is_free_space"]
            else 0.0j
        )
        z_raw = complex(max(1.54 * z_ref.real - z_img.real, 25.0), 1.35 * z_ref.imag - z_img.imag)
        r_rad = max(z_raw.real, 10.0)

    # Loss resistances (conductor skin effect + ground/radial losses; skip non-radiating tails/radials).
    total_driven_len = sum(w["length_m"] for w in wires if w["role"] not in ("radial", "inactive_tail"))
    r_cond = conductor_ohmic_resistance(total_driven_len, radius_m, freq_mhz, wire_info["conductivity_s_m"])
    if atype == "vertical":
        r_gnd = vertical_radial_loss(config.radial_count, ground)
    else:
        r_gnd = ground_proximity_loss(hl, ground)
    r_loss = r_cond + r_gnd
    # Refer loss resistance to the feedpoint impedance basis for end-fed / off-center-fed wires.
    loss_scale = 33.8 if _is_end_fed(config) else (2.74 if atype == "ocfd" else 1.0)
    z_raw_lossy = complex(z_raw.real + r_loss * loss_scale, z_raw.imag)

    return wires, z_raw_lossy, r_rad, r_loss, extras


@functools.lru_cache(maxsize=32)
def _parse_ratio(ratio_str: str) -> float:
    num, den = ratio_str.split(":")
    return float(num) / float(den)


def _transform_impedance(z_raw: complex, ratio_str: str) -> tuple[complex, float]:
    """Apply the antenna's built-in balun/unun/match impedance transformation ratio."""
    ratio = _parse_ratio(ratio_str)
    return z_raw / ratio, ratio


def _gamma_and_vswr_scalar(z_load: complex, z0: float) -> tuple[complex, float, float]:
    """Return (gamma, |gamma| clamped, VSWR capped at 99.9)."""
    denom = z_load + z0
    gamma = (z_load - z0) / denom if abs(denom) > 1e-9 else 1.0 + 0.0j
    mag = min(abs(gamma), 0.999)
    return gamma, mag, min((1.0 + mag) / (1.0 - mag), 99.9)


@functools.lru_cache(maxsize=4)
def _spherical_grid(step: int) -> dict[str, Any]:
    """Cached full-sphere trig and unit-vector arrays for a supported angular step."""
    fs_elev_deg = np.arange(-90, 91, step, dtype=np.float64)
    az_deg = np.arange(0, 361, step, dtype=np.float64)
    fs_er = np.radians(fs_elev_deg)[:, None]  # (Ne_fs, 1)
    az_rad = np.radians(az_deg)[None, :]      # (1, Na)
    fs_ca = np.cos(fs_er)
    fs_sa = np.sin(fs_er)
    sin_p = np.sin(az_rad)
    cos_p = np.cos(az_rad)
    fs_rx = fs_ca * sin_p
    fs_ry = fs_ca * cos_p
    fs_tx = fs_sa * sin_p
    fs_ty = fs_sa * cos_p
    neg_fs_ca = -fs_ca
    neg_sin_p = -sin_p
    for arr in (fs_elev_deg, az_deg, fs_er, fs_ca, fs_sa, sin_p, cos_p, fs_rx, fs_ry, fs_tx, fs_ty, neg_fs_ca, neg_sin_p):
        arr.flags.writeable = False
    n_neg = 90 // step
    return {
        "fs_elev_deg": fs_elev_deg,
        "fs_elev_list": fs_elev_deg.astype(int).tolist(),
        "hemi_elev_list": fs_elev_deg[n_neg:].astype(int).tolist(),
        "az_deg": az_deg,
        "az_list": az_deg.astype(int).tolist(),
        "fs_er": fs_er,
        "fs_ca": fs_ca,
        "fs_sa": fs_sa,
        "sin_p": sin_p,
        "cos_p": cos_p,
        "neg_sin_p": neg_sin_p,
        "neg_fs_ca": neg_fs_ca,
        "fs_rx": fs_rx,
        "fs_ry": fs_ry,
        "fs_tx": fs_tx,
        "fs_ty": fs_ty,
        "n_neg": n_neg,
    }


def _wire_element_factor(
    u: np.ndarray,
    r_x: np.ndarray,
    r_y: np.ndarray,
    r_z: np.ndarray,
    k: float,
    length: float,
    is_vertical: bool,
) -> np.ndarray:
    cos_psi = np.clip(u[0] * r_x + u[1] * r_y + u[2] * r_z, -1.0, 1.0)
    sin2_psi = 1.0 - cos_psi * cos_psi
    valid = sin2_psi > 1e-8
    safe_sin2 = np.where(valid, sin2_psi, 1.0)
    k_eff = (k * length) if is_vertical else (0.5 * k * length)
    return np.where(valid, (np.cos(k_eff * cos_psi) - math.cos(k_eff)) / safe_sin2, 0.0)


def _compute_far_field(
    wires: list[dict[str, Any]],
    config: DesignConfig,
    catalog: dict[str, Any],
    efficiency: float,
    r_rad: float,
    r_rad_fs_ref: float,
    *,
    include_hv: bool = True,
    gain_decimals: int = 2,
    return_raw: bool = False,
) -> dict[str, Any]:
    """Evaluate 3D complex far-field radiation pattern over spherical grid."""
    ground = catalog["grounds"][config.ground_type]
    is_fs = bool(ground["is_free_space"])
    wavelength_m = SPEED_OF_LIGHT_M_S / (config.frequency_mhz * 1e6)
    k = 2.0 * math.pi / wavelength_m
    step = config.grid_step_deg
    grid = _spherical_grid(step)

    n_neg = grid["n_neg"]
    fs_rx, fs_ry, fs_sa = grid["fs_rx"], grid["fs_ry"], grid["fs_sa"]
    fs_ca, fs_tx, fs_ty, neg_fs_ca = grid["fs_ca"], grid["fs_tx"], grid["fs_ty"], grid["neg_fs_ca"]
    cos_p, neg_sin_p = grid["cos_p"], grid["neg_sin_p"]
    az_deg = grid["az_deg"]

    if is_fs:
        elev_deg = grid["fs_elev_deg"]
        elev_list = grid["fs_elev_list"]
        cos_a, sin_a = fs_ca, fs_sa
    else:
        elev_deg = grid["fs_elev_deg"][n_neg:]
        elev_list = grid["hemi_elev_list"]
        cos_a, sin_a = fs_ca[n_neg:], fs_sa[n_neg:]
        gamma_h, gamma_v = fresnel_reflection(grid["fs_er"][n_neg:], config.frequency_mhz, ground)

    # Accumulate free-space full-sphere field once; over ground reuse the upper slice with Fresnel image.
    fs_ep = np.zeros(fs_rx.shape, dtype=np.complex128)
    fs_et = np.zeros(fs_rx.shape, dtype=np.complex128)
    e_phi = fs_ep if is_fs else np.zeros((len(elev_deg), len(az_deg)), dtype=np.complex128)
    e_th = fs_et if is_fs else np.zeros((len(elev_deg), len(az_deg)), dtype=np.complex128)

    radiating = [w for w in wires if w["role"] not in ("radial", "inactive_tail") and abs(w["current_complex"]) > 1e-6]
    is_vertical = config.antenna_type == "vertical"

    for w in radiating:
        p1 = np.array(w["p1"], dtype=np.float64)
        p2 = np.array(w["p2"], dtype=np.float64)
        mid = 0.5 * (p1 + p2)
        vec = p2 - p1
        length = float(np.linalg.norm(vec))
        if length < 1e-6:
            continue
        u = vec / length
        cur = w["current_complex"]

        phase_fs = np.exp(1j * k * (mid[0] * fs_rx + mid[1] * fs_ry + mid[2] * fs_sa))
        ef_fs = _wire_element_factor(u, fs_rx, fs_ry, fs_sa, k, length, is_vertical) * (cur * phase_fs)
        u_dot_phi = u[0] * cos_p + u[1] * neg_sin_p
        uh_dot_th_fs = u[0] * fs_tx + u[1] * fs_ty
        uz_dot_th_fs = u[2] * neg_fs_ca
        fs_ep += u_dot_phi * ef_fs
        fs_et += (uh_dot_th_fs + uz_dot_th_fs) * ef_fs

        if not is_fs:
            ef = ef_fs[n_neg:]
            img_phase = np.exp(-2j * k * mid[2] * sin_a)
            ref_h = 1.0 + gamma_h * img_phase
            ref_hv = 1.0 - gamma_v * img_phase
            ref_vv = 1.0 + gamma_v * img_phase
            e_phi += u_dot_phi * ef * ref_h
            e_th += (uh_dot_th_fs[n_neg:] * ref_hv + uz_dot_th_fs[n_neg:] * ref_vv) * ef

    # Integrate free-space radiation intensity U_fs = |E_phi|^2 + |E_th|^2 over 4*pi steradians.
    u_fs = fs_ep.real * fs_ep.real + fs_ep.imag * fs_ep.imag + fs_et.real * fs_et.real + fs_et.imag * fs_et.imag
    # Exclude duplicated 360-deg column when integrating azimuth.
    d_angle = math.radians(step)
    p_fs_int = max(float(np.sum(u_fs[:, :-1] * fs_ca) * (d_angle * d_angle)), 1e-12)

    # Free-space directivity scale factor: 4*pi / p_fs_int.
    # For a vertical monopole over ground, r_rad_fs_ref / r_rad = 2 and |1 + Gamma_V|^2 = 4 over PEC,
    # so multiplying by 0.25 yields the exact 2x (+3.01 dB -> 5.15 dBi) PEC monopole gain and realistic
    # lossy-earth gains (~3-4 dBi over salt water, ~-1.5 to +0.5 dBi over average soil).
    vert_scale = 0.25 if (is_vertical and not is_fs) else 1.0
    scale = (4.0 * math.pi / p_fs_int) * efficiency * (r_rad_fs_ref / max(r_rad, 1.0)) * vert_scale

    u_h = e_phi.real * e_phi.real + e_phi.imag * e_phi.imag
    u_v = e_th.real * e_th.real + e_th.imag * e_th.imag
    u_tot = u_h + u_v

    g_tot = u_tot * scale
    g_h = (u_h * scale) if include_hv else None
    g_v = (u_v * scale) if include_hv else None

    if not is_fs:
        # Cap total radiated power in upper hemisphere to <= efficiency * 4*pi (conservation of energy),
        # and normalize lossless PEC ground so all accepted power radiates into the upper hemisphere.
        p_hemi = float(np.sum(g_tot[:, :-1] * cos_a) * (d_angle * d_angle))
        max_allowed_p = 4.0 * math.pi * efficiency
        if p_hemi > 1e-12 and (p_hemi > max_allowed_p or ground["is_perfect"]):
            corr = max_allowed_p / p_hemi
            g_tot *= corr
            if g_h is not None and g_v is not None:
                g_h *= corr
                g_v *= corr

    # Optional NVIS passive reflector gives gentle upward boost when ground is lossy.
    if config.antenna_type == "nvis" and config.nvis_reflector and not is_fs and not ground["is_perfect"]:
        boost = 1.0 + 0.15 * (sin_a * sin_a)
        g_tot *= boost
        if g_h is not None and g_v is not None:
            g_h *= boost
            g_v *= boost

    def to_dbi(arr: np.ndarray) -> np.ndarray:
        return np.clip(10.0 * np.log10(np.maximum(arr, 1e-10)), GAIN_FLOOR_DBI, 30.0)

    gain_dbi = to_dbi(g_tot)

    # Tiny tie-breaker favors broadside horizon (0 deg) when free-space dipole gain is rotationally constant.
    tie_break = gain_dbi[:, :-1] - 1e-5 * np.abs(elev_deg[:, None]) - 1e-7 * np.abs(
        ((az_deg[:-1][None, :] - config.azimuth_deg + 180.0) % 360.0) - 180.0
    )
    peak_idx = np.unravel_index(int(np.argmax(tie_break)), tie_break.shape)
    peak_e_idx, peak_a_idx = int(peak_idx[0]), int(peak_idx[1])
    peak_gain_dbi = float(gain_dbi[peak_e_idx, peak_a_idx])
    takeoff_deg = float(elev_deg[peak_e_idx])
    peak_az_deg = float(az_deg[peak_a_idx])

    # Use a 65 deg high-angle cut when peak is strictly at zenith (90 deg) to reflect NVIS circularity.
    az_slice_idx = peak_e_idx if abs(takeoff_deg) < 85.0 else int(np.argmin(np.abs(elev_deg - 65.0)))
    az_slice_elev = float(elev_deg[az_slice_idx])

    # Front-to-back and front-to-side ratios measured along the peak elevation slice.
    opp_a_idx = int(np.argmin(np.abs(az_deg[:-1] - ((peak_az_deg + 180.0) % 360.0))))
    side1_idx = int(np.argmin(np.abs(az_deg[:-1] - ((peak_az_deg + 90.0) % 360.0))))
    side2_idx = int(np.argmin(np.abs(az_deg[:-1] - ((peak_az_deg + 270.0) % 360.0))))
    slice_peak = float(gain_dbi[az_slice_idx, peak_a_idx])
    fb_ratio = max(0.0, slice_peak - float(gain_dbi[az_slice_idx, opp_a_idx]))
    fs_ratio = max(
        0.0,
        slice_peak - 0.5 * (float(gain_dbi[az_slice_idx, side1_idx]) + float(gain_dbi[az_slice_idx, side2_idx])),
    )

    hpbw_az = _estimate_beamwidth(gain_dbi[az_slice_idx, :-1], peak_a_idx, step, wrap=True)
    hpbw_el = _estimate_beamwidth(gain_dbi[:, peak_a_idx], peak_e_idx, step, wrap=False)

    # Propagation-mode target elevation energy capture percentage.
    prop = catalog["propagation_modes"][config.propagation_mode]
    e_min, e_max = float(prop["target_elev_min_deg"]), float(prop["target_elev_max_deg"])
    mask = (elev_deg >= e_min) & (elev_deg <= e_max)
    power_w = g_tot[:, :-1] * cos_a
    total_p = float(np.sum(power_w))
    target_p = float(np.sum(power_w[mask, :])) if np.any(mask) else 0.0
    capture_pct = (100.0 * target_p / total_p) if total_p > 1e-12 else 0.0

    out: dict[str, Any] = {
        "elev_deg": elev_list,
        "az_deg": grid["az_list"],
        "is_free_space": is_fs,
        "gain_dbi": np.round(gain_dbi, gain_decimals).tolist(),
        "peak_gain_dbi": round(peak_gain_dbi, 2),
        "peak_gain_dbd": round(peak_gain_dbi - DBI_TO_DBD, 2),
        "min_gain_dbi": round(float(np.min(gain_dbi)), 2),
        "takeoff_angle_deg": round(takeoff_deg, 1),
        "peak_azimuth_deg": round(peak_az_deg, 1),
        "default_az_slice_deg": round(az_slice_elev, 1),
        "default_el_slice_deg": round(peak_az_deg if abs(takeoff_deg) < 85.0 else config.azimuth_deg, 1),
        "fb_ratio_db": round(fb_ratio, 2),
        "fs_ratio_db": round(fs_ratio, 2),
        "hpbw_azimuth_deg": round(hpbw_az, 1),
        "hpbw_elevation_deg": round(hpbw_el, 1),
        "propagation_capture_pct": round(capture_pct, 1),
    }
    if g_h is not None and g_v is not None:
        out["gain_h_dbi"] = np.round(to_dbi(g_h), 1).tolist()
        out["gain_v_dbi"] = np.round(to_dbi(g_v), 1).tolist()
    if return_raw:
        out["_elev_arr"] = elev_deg
        out["_power_w"] = power_w
        out["_total_p"] = total_p
    return out


def _estimate_beamwidth(values_db: np.ndarray, peak_idx: int, step_deg: int, *, wrap: bool) -> float:
    """Estimate contiguous -3 dB beamwidth around peak_idx."""
    n = len(values_db)
    if n == 0:
        return 0.0
    threshold = float(values_db[peak_idx]) - 3.0
    if bool(np.all(values_db >= threshold)):
        return float(360 if wrap else (n - 1) * step_deg)
    count = 1
    for direction in (-1, 1):
        offset = 1
        while offset < n:
            idx = (peak_idx + direction * offset) % n if wrap else peak_idx + direction * offset
            if not wrap and (idx < 0 or idx >= n):
                break
            if float(values_db[idx]) >= threshold:
                count += 1
                offset += 1
            else:
                # Linear interpolation to -3 dB crossing for smoother readout.
                prev_idx = (idx - direction) % n if wrap else idx - direction
                v_hi = float(values_db[prev_idx])
                v_lo = float(values_db[idx])
                if v_hi > v_lo:
                    count += (v_hi - threshold) / (v_hi - v_lo)
                break
    return min(float(count * step_deg), 360.0 if wrap else 180.0)


def _feedline_loss_and_input_vswr(
    feed_vswr: float, freq_mhz: float, feedline: dict[str, Any], length_m: float
) -> tuple[float, float, float, float]:
    """Return (matched_loss_db, additional_swr_loss_db, total_loss_db, input_vswr)."""
    length_100ft = (length_m * METERS_TO_FEET) / 100.0
    matched_db = length_100ft * (
        feedline["k1_db_100ft"] * math.sqrt(freq_mhz) + feedline["k2_db_100ft"] * freq_mhz
    )
    gamma_load = (feed_vswr - 1.0) / (feed_vswr + 1.0)
    rho2 = gamma_load * gamma_load
    if matched_db <= 1e-9:
        return 0.0, 0.0, 0.0, feed_vswr
    if rho2 <= 1e-12:
        return matched_db, 0.0, matched_db, 1.0
    alpha = 10.0 ** (matched_db / 10.0)
    # Exact ARRL transmission-line loss formula in the presence of SWR.
    denom = max(alpha * (1.0 - rho2), 1e-12)
    total_db = 10.0 * math.log10((alpha * alpha - rho2) / denom)
    add_db = max(0.0, total_db - matched_db)
    gamma_in = min(gamma_load / alpha, 0.999)
    input_vswr = min((1.0 + gamma_in) / (1.0 - gamma_in), 99.9)
    return matched_db, add_db, total_db, input_vswr


def _compute_sweep_impedances(
    config: DesignConfig, catalog: dict[str, Any], freqs_mhz: np.ndarray
) -> np.ndarray:
    """Vectorized raw lossy feedpoint impedance across freqs_mhz without building wire metadata."""
    ground = catalog["grounds"][config.ground_type]
    is_fs = bool(ground["is_free_space"])
    wire_info = catalog["wires"][config.wire_gauge]
    radius_m = (wire_info["diameter_mm"] * 1e-3) / 2.0
    design_wl = SPEED_OF_LIGHT_M_S / (config.frequency_mhz * 1e6)
    res_len_design = find_resonant_dipole_length(design_wl, radius_m)
    vf_scale = config.velocity_factor / 0.95
    half_wave_phys = res_len_design * vf_scale

    wl = SPEED_OF_LIGHT_M_S / (freqs_mhz * 1e6)
    k = (2.0 * math.pi) / wl
    h = 0.0 if is_fs else config.height_m
    gh_norm = _fresnel_normal_h_vec(freqs_mhz, ground)
    atype = config.antenna_type

    if atype in ("dipole", "nvis", "efhw", "ocfd"):
        length = half_wave_phys * (0.985 if atype == "efhw" else 1.0)
        z11 = _dipole_self_impedance_vec(length, radius_m, k)
        z_img = 0.0j if is_fs else _mutual_impedance_vec(np.maximum(2.0 * h, 0.04 * wl), length, k) * (-gh_norm)
        z_center = z11 - z_img
        if atype == "nvis" and config.nvis_reflector and not is_fs:
            z_center = np.maximum(z_center.real * 0.92, 10.0) + 1j * (z_center.imag - 8.0)
        if atype == "efhw":
            z_raw = np.maximum(z_center.real * 33.8, 400.0) + 1j * (z_center.imag * 28.0)
        elif atype == "ocfd":
            z_raw = np.maximum(z_center.real * 2.74, 45.0) + 1j * (z_center.imag * 2.1)
        else:
            z_raw = z_center
        total_driven_len = length + (length * 1.05 if (atype == "nvis" and config.nvis_reflector and not is_fs) else 0.0)
    elif atype == "inverted_v":
        length = half_wave_phys * 0.975
        half_apex = math.radians(0.5 * config.apex_angle_deg)
        dx = 0.5 * length * math.sin(half_apex)
        dz = 0.5 * length * math.cos(half_apex)
        end_z = max(0.1, h - dz) if not is_fs else h - dz
        z11 = _dipole_self_impedance_vec(length, radius_m, k)
        eff_h = 0.5 * (h + end_z)
        z_img = 0.0j if is_fs else _mutual_impedance_vec(np.maximum(2.0 * eff_h, 0.05 * wl), length, k) * (-gh_norm)
        droop = 0.72 * (math.sin(half_apex) ** 0.7) + 0.28 * (math.sin(half_apex) ** 2)
        z_raw = np.maximum((z11.real - z_img.real) * droop, 10.0) + 1j * ((z11.imag - z_img.imag) * 0.9)
        total_driven_len = 2.0 * math.hypot(dx, h - end_z)
    elif atype == "vertical":
        q_len = 0.5 * half_wave_phys
        z_dip = _dipole_self_impedance_vec(2.0 * q_len, radius_m, k)
        z_raw = z_dip if is_fs else np.where(h > 0.05 * wl, 0.52 * z_dip, 0.5 * z_dip)
        total_driven_len = q_len
    elif atype == "yagi":
        specs = _resolve_yagi_specs(config, half_wave_phys, design_wl, wire_info["diameter_mm"])
        n_el = len(specs)
        el_lengths = [sp["length_m"] for sp in specs]
        el_pos_y = [sp["position_m"] for sp in specs]
        el_radii = [sp["diameter_mm"] * 5e-4 for sp in specs]
        z_mat = _yagi_z_matrix(el_lengths, el_pos_y, el_radii, h, wl, k, gh_norm, is_fs)
        v_vec = np.zeros(n_el, dtype=np.complex128)
        driven_indices: list[int] = []
        for idx, sp in enumerate(specs):
            if sp["role"] == "driven" and sp["feed_amp"] > 0.0:
                v_vec[idx] = cmath.rect(sp["feed_amp"], math.radians(sp["feed_phase_deg"]))
                driven_indices.append(idx)
        rhs = np.broadcast_to(v_vec, (len(freqs_mhz), n_el))[..., None]
        try:
            i_vec = np.linalg.solve(z_mat, rhs)[..., 0]
        except np.linalg.LinAlgError as exc:
            raise ValidationError("Yagi impedance matrix is singular; adjust element lengths or spacing.") from exc
        ref_idx = driven_indices[0]
        if len(driven_indices) == 1:
            i_ref = i_vec[:, ref_idx]
            z_raw = v_vec[ref_idx] / np.where(np.abs(i_ref) > 1e-12, i_ref, 1e-12 + 0.0j)
        else:
            s_tot = np.einsum("fi,i->f", i_vec.conj(), v_vec)
            v_ref2 = abs(v_vec[ref_idx]) ** 2
            s_ok = np.abs(s_tot) > 1e-12
            z_raw = np.where(s_ok, v_ref2 / np.where(s_ok, s_tot.conj(), 1.0 + 0.0j), 25.0 + 0.0j)
        z_raw = np.where(z_raw.real < 6.0, 6.0 + 1j * z_raw.imag, z_raw)
        total_driven_len = sum(el_lengths)
    elif atype == "linked_wire":
        fmode = config.linked_feed_mode
        gap_m = config.linked_insulator_gap_m
        default_tot = 20.2 if half_wave_phys <= 20.2 else round(half_wave_phys * 1.02, 2)
        total_m = float(config.linked_total_length_m) if config.linked_total_length_m is not None else default_tot
        active_m = min(
            float(config.linked_active_length_m) if config.linked_active_length_m is not None else min(total_m, round(half_wave_phys, 3)),
            total_m,
        )
        gap_count = 2 if fmode == "center_fed" else 1
        tail_total_m = max(0.0, total_m - active_m - gap_m * gap_count)
        cap_frac = (
            0.018 * math.exp(-gap_m / 0.03) * min(1.0, tail_total_m / max(active_m, 0.1))
            if tail_total_m > 0.02
            else 0.0
        )
        l_eff = active_m * (1.0 + cap_frac)
        z11 = _dipole_self_impedance_vec(l_eff, radius_m, k)
        z_img = 0.0j if is_fs else _mutual_impedance_vec(np.maximum(2.0 * h, 0.04 * wl), l_eff, k) * (-gh_norm)
        z_center = z11 - z_img
        z_raw = np.maximum(z_center.real * 33.8, 400.0) + 1j * (z_center.imag * 28.0) if fmode == "end_fed" else z_center
        total_driven_len = active_m
    else:  # delta_loop
        perim = 2.0 * half_wave_phys * 1.03
        side = perim / 3.0
        z_ref = _dipole_self_impedance_vec(0.5 * perim / 1.03, radius_m, k)
        z_img = 0.0j if is_fs else _mutual_impedance_vec(np.maximum(2.0 * h, 0.08 * wl), side, k) * (-gh_norm) * 0.45
        z_raw = np.maximum(1.54 * z_ref.real - z_img.real, 25.0) + 1j * (1.35 * z_ref.imag - z_img.imag)
        total_driven_len = perim

    r_surf = np.sqrt(math.pi * freqs_mhz * 1e6 * MU_0 / max(wire_info["conductivity_s_m"], 1.0))
    r_cond = 0.5 * (total_driven_len / (2.0 * math.pi * max(radius_m, 1e-6))) * r_surf
    if atype == "vertical":
        r_gnd: float | np.ndarray = vertical_radial_loss(config.radial_count, ground)
    elif is_fs or ground["is_perfect"]:
        r_gnd = 0.0
    else:
        r_gnd = float(ground["proximity_loss_ohm"]) * np.exp(-np.maximum(h / wl, 0.02) / 0.18)
    loss_scale = 33.8 if _is_end_fed(config) else (2.74 if atype == "ocfd" else 1.0)
    return (z_raw.real + (r_cond + r_gnd) * loss_scale) + 1j * z_raw.imag


def _compute_sweep(
    config: DesignConfig, catalog: dict[str, Any], ratio_str: str
) -> dict[str, Any]:
    """Compute frequency sweep of impedance, Gamma, VSWR, return loss, and bandwidth using NumPy."""
    band = catalog["bands"][config.band]
    feedline = catalog["feedlines"][config.feedline_type]
    z0 = config.system_z0_ohm

    span = max(band["max_mhz"] - band["min_mhz"], 0.05)
    f_lo = max(0.5, min(band["min_mhz"] - 0.15 * span, config.frequency_mhz - 0.15 * span))
    f_hi = max(band["max_mhz"] + 0.15 * span, config.frequency_mhz + 0.15 * span)
    freqs = np.linspace(f_lo, f_hi, config.sweep_points)

    z_loads = _compute_sweep_impedances(config, catalog, freqs) / _parse_ratio(ratio_str)

    denom = z_loads + z0
    valid = np.abs(denom) > 1e-9
    gamma = np.where(valid, (z_loads - z0) / np.where(valid, denom, 1.0), 1.0 + 0.0j)
    mag = np.clip(np.abs(gamma), 0.0, 0.999)
    swr_arr = np.clip((1.0 + mag) / (1.0 - mag), 1.0, 99.9)
    rl_arr = -20.0 * np.log10(np.maximum(mag, 1e-5))

    length_100ft = (config.feedline_length_m * METERS_TO_FEET) / 100.0
    matched_db = length_100ft * (feedline["k1_db_100ft"] * np.sqrt(freqs) + feedline["k2_db_100ft"] * freqs)
    alpha = np.power(10.0, matched_db / 10.0)
    gamma_in = np.minimum(mag / alpha, 0.999)
    in_vswr_arr = np.where(
        matched_db <= 1e-9,
        swr_arr,
        np.where((mag * mag) <= 1e-12, 1.0, np.minimum((1.0 + gamma_in) / (1.0 - gamma_in), 99.9)),
    )
    in_vswr_list = np.round(in_vswr_arr, 3).tolist()

    x_arr = z_loads.imag
    res_idx = int(np.argmin(np.abs(x_arr)))
    f_res = float(freqs[res_idx])
    crossings = np.where(np.signbit(x_arr[:-1]) != np.signbit(x_arr[1:]))[0]
    if len(crossings):
        ci = int(crossings[0])
        dx = float(x_arr[ci + 1] - x_arr[ci])
        if abs(dx) > 1e-9:
            f_res = float(freqs[ci] + (-x_arr[ci] / dx) * (freqs[ci + 1] - freqs[ci]))

    min_swr_idx = int(np.argmin(swr_arr))
    bw_2 = _swr_bandwidth_khz(freqs, swr_arr, 2.0)
    bw_3 = _swr_bandwidth_khz(freqs, swr_arr, 3.0)

    return {
        "freq_mhz": np.round(freqs, 6).tolist(),
        "r_ohm": np.round(z_loads.real, 2).tolist(),
        "x_ohm": np.round(x_arr, 2).tolist(),
        "gamma_re": np.round(gamma.real, 5).tolist(),
        "gamma_im": np.round(gamma.imag, 5).tolist(),
        "vswr": np.round(swr_arr, 3).tolist(),
        "input_vswr": in_vswr_list,
        "return_loss_db": np.round(rl_arr, 2).tolist(),
        "band_min_mhz": band["min_mhz"],
        "band_max_mhz": band["max_mhz"],
        "resonant_freq_mhz": round(f_res, 5),
        "min_vswr": round(float(swr_arr[min_swr_idx]), 3),
        "min_vswr_freq_mhz": round(float(freqs[min_swr_idx]), 5),
        "bw_2_1_khz": round(bw_2, 2),
        "bw_3_1_khz": round(bw_3, 2),
        "bw_2_1_pct": round(100.0 * (bw_2 / 1000.0) / config.frequency_mhz, 2),
    }


def _swr_bandwidth_khz(freqs_mhz: np.ndarray, swr: np.ndarray, limit: float) -> float:
    """Compute bandwidth in kHz where VSWR <= limit around the minimum SWR."""
    below = np.where(swr <= limit)[0]
    if len(below) < 2:
        return 0.0
    df_mhz = float(freqs_mhz[1] - freqs_mhz[0])
    return float((below[-1] - below[0]) * df_mhz * 1000.0)


def _compute_l_network(z_load: complex, z0: float, freq_mhz: float) -> dict[str, Any]:
    """Synthesize low-pass and high-pass L-network matching solutions to z0."""
    r_l = max(z_load.real, 0.1)
    x_l = z_load.imag
    omega = 2.0 * math.pi * freq_mhz * 1e6
    solutions: list[dict[str, Any]] = []

    def react_to_component(x_val: float) -> dict[str, Any]:
        if abs(x_val) < 0.05:
            return {"kind": "None", "value": 0.0, "unit": "-", "reactance_ohm": 0.0}
        if x_val > 0:
            l_uh = (x_val / omega) * 1e6
            return {"kind": "Inductor", "value": round(l_uh, 4), "unit": "uH", "reactance_ohm": round(x_val, 2)}
        c_pf = (-1.0 / (omega * x_val)) * 1e12
        return {"kind": "Capacitor", "value": round(c_pf, 3), "unit": "pF", "reactance_ohm": round(x_val, 2)}

    if abs(r_l - z0) < 0.25:
        solutions.append(
            {
                "topology": "Series Reactance Cancellation",
                "shunt_side": "None",
                "loaded_q": round(abs(x_l) / z0, 2),
                "series_component": react_to_component(-x_l),
                "shunt_component": react_to_component(0.0),
                "est_loss_db": 0.05,
            }
        )
    elif r_l < z0:
        # Shunt on source (50 ohm) side, series on load side.
        q = math.sqrt(max(z0 / r_l - 1.0, 0.0))
        for sign, label in ((1.0, "Low-Pass"), (-1.0, "High-Pass")):
            x_ser = sign * q * r_l - x_l
            x_shu = -sign * z0 / max(q, 1e-6)
            solutions.append(
                {
                    "topology": label,
                    "shunt_side": "Source (TX)",
                    "loaded_q": round(q, 2),
                    "series_component": react_to_component(x_ser),
                    "shunt_component": react_to_component(x_shu),
                    "est_loss_db": round(0.08 * (1.0 + q / 2.5), 2),
                }
            )
    else:
        # Shunt on load (antenna) side, series on source side.
        denom = z0 * r_l
        disc = r_l * (r_l - z0) + x_l * x_l
        q = math.sqrt(max(disc / max(denom, 1e-6), 0.0))
        for sign, label in ((1.0, "Low-Pass"), (-1.0, "High-Pass")):
            b_shu = (x_l + sign * math.sqrt(max(r_l / z0, 0.0)) * math.sqrt(max(disc, 0.0))) / (
                r_l * r_l + x_l * x_l
            )
            x_shu = -1.0 / b_shu if abs(b_shu) > 1e-9 else 0.0
            # Note: shunt B converts load to R_eq = z0 + j*X_eq; cancel X_eq with series element.
            y_comb = (1.0 / z_load) + complex(0.0, b_shu)
            z_comb = 1.0 / y_comb if abs(y_comb) > 1e-12 else complex(z0, 0.0)
            x_ser = -z_comb.imag
            solutions.append(
                {
                    "topology": label,
                    "shunt_side": "Load (Antenna)",
                    "loaded_q": round(q, 2),
                    "series_component": react_to_component(x_ser),
                    "shunt_component": react_to_component(x_shu),
                    "est_loss_db": round(0.08 * (1.0 + q / 2.5), 2),
                }
            )

    return {
        "target_z0_ohm": z0,
        "load_r_ohm": round(r_l, 2),
        "load_x_ohm": round(x_l, 2),
        "solutions": solutions,
    }


def _compute_rf_safety(
    avg_power_at_ant_w: float, peak_gain_dbi: float, freq_mhz: float, is_free_space: bool
) -> dict[str, Any]:
    """Compute FCC OET Bulletin 65 (47 CFR 1.1310) MPE limits and compliance distances."""
    # Controlled / occupational (mW/cm^2).
    if freq_mhz <= 3.0:
        s_ctrl = 100.0
    elif freq_mhz <= 30.0:
        s_ctrl = 900.0 / (freq_mhz * freq_mhz)
    elif freq_mhz <= 300.0:
        s_ctrl = 1.0
    else:
        s_ctrl = freq_mhz / 300.0

    # Uncontrolled / general population (mW/cm^2).
    if freq_mhz <= 1.34:
        s_unctrl = 100.0
    elif freq_mhz <= 30.0:
        s_unctrl = 180.0 / (freq_mhz * freq_mhz)
    elif freq_mhz <= 300.0:
        s_unctrl = 0.2
    else:
        s_unctrl = freq_mhz / 1500.0

    g_lin = 10.0 ** (peak_gain_dbi / 10.0)
    # OET-65 Eq. 10: ground reflection factor 1.6 on E-field -> 2.56 on power density.
    # 1000 mW/W / (4*pi * 10000 cm^2/m^2) = 1 / (40*pi).
    coeff_fs = 1.0 / (40.0 * math.pi)
    coeff_gnd = 2.56 / (40.0 * math.pi) if not is_free_space else coeff_fs

    d_ctrl_gnd_m = math.sqrt(max(coeff_gnd * avg_power_at_ant_w * g_lin / s_ctrl, 0.0))
    d_unctrl_gnd_m = math.sqrt(max(coeff_gnd * avg_power_at_ant_w * g_lin / s_unctrl, 0.0))
    d_ctrl_fs_m = math.sqrt(max(coeff_fs * avg_power_at_ant_w * g_lin / s_ctrl, 0.0))
    d_unctrl_fs_m = math.sqrt(max(coeff_fs * avg_power_at_ant_w * g_lin / s_unctrl, 0.0))

    return {
        "standard": "FCC OET Bulletin 65 / 47 CFR 1.1310 (analytical estimate)",
        "avg_power_w": round(avg_power_at_ant_w, 2),
        "ground_reflection_factor": 1.0 if is_free_space else 1.6,
        "controlled_mpe_mw_cm2": round(s_ctrl, 4),
        "uncontrolled_mpe_mw_cm2": round(s_unctrl, 4),
        "controlled_dist_m": round(d_ctrl_gnd_m, 2),
        "controlled_dist_ft": round(d_ctrl_gnd_m * METERS_TO_FEET, 2),
        "uncontrolled_dist_m": round(d_unctrl_gnd_m, 2),
        "uncontrolled_dist_ft": round(d_unctrl_gnd_m * METERS_TO_FEET, 2),
        "controlled_fs_dist_m": round(d_ctrl_fs_m, 2),
        "uncontrolled_fs_dist_m": round(d_unctrl_fs_m, 2),
    }


def _compute_current_profile(
    config: DesignConfig,
    wires: list[dict[str, Any]],
    power_into_ant_pep_w: float,
    z_raw: complex,
) -> dict[str, Any]:
    """Sample standing-wave current (A peak) and voltage (V peak) along the primary radiator."""
    n_pts = 61
    pos_frac = np.linspace(0.0, 1.0, n_pts)
    atype = config.antenna_type
    driven = [w for w in wires if w["role"] == "driven"]
    total_len = sum(w["length_m"] for w in driven) if atype == "inverted_v" else driven[0]["length_m"]
    pos_m = pos_frac * total_len

    # Peak RMS-to-peak feed current from PEP power (V_pk = sqrt(2 * P_pep * |Z|)).
    r_eff = max(z_raw.real, 5.0)
    i_feed_pk = math.sqrt(2.0 * max(power_into_ant_pep_w, 0.0) / r_eff)
    v_feed_pk = i_feed_pk * abs(z_raw)

    # Approximate antenna characteristic surge impedance for sinusoidal voltage/current wave.
    wire_r = driven[0]["radius_m"]
    z_char = 120.0 * max(math.log(max(total_len / max(wire_r, 1e-6), 10.0)) - 1.0, 2.0)

    if atype == "vertical":
        # Quarter-wave vertical: current max at base (0), zero at tip (1).
        z_mono = 60.0 * max(math.log(max(2.0 * total_len / max(wire_r, 1e-6), 10.0)) - 1.0, 2.0)
        i_shape = np.cos(0.5 * math.pi * pos_frac)
        v_shape = np.sin(0.5 * math.pi * pos_frac)
        i_pk = i_feed_pk * i_shape
        v_pk = np.hypot(v_feed_pk * (1.0 - pos_frac), i_feed_pk * z_mono * v_shape)
    elif atype == "delta_loop":
        i_shape = np.abs(np.cos(math.pi * (pos_frac - 0.5))) * 0.7 + 0.3
        v_shape = np.abs(np.sin(math.pi * (pos_frac - 0.5)))
        i_pk = i_feed_pk * i_shape
        v_pk = v_feed_pk * (0.4 + 0.6 * v_shape) + 0.25 * i_feed_pk * z_char * v_shape
    elif _is_end_fed(config):
        # Half-wave standing wave, fed at voltage maximum (x = 0).
        i_shape = np.sin(math.pi * pos_frac)
        v_shape = np.abs(np.cos(math.pi * pos_frac))
        i_max = max(v_feed_pk / z_char, math.sqrt(2.0 * max(power_into_ant_pep_w, 0.0) / 73.0))
        i_pk = i_max * i_shape
        v_pk = v_feed_pk * v_shape
    else:
        # Center-fed / OCFD / Inverted-V / Yagi driven half-wave standing wave.
        i_shape = np.sin(math.pi * pos_frac)
        v_shape = np.abs(np.cos(math.pi * pos_frac))
        i_max = i_feed_pk / (math.sin(math.pi / 3.0) if atype == "ocfd" else 1.0)
        i_pk = i_max * i_shape
        v_pk = np.maximum(v_feed_pk * v_shape, i_max * z_char * 0.55 * v_shape)

    return {
        "position_m": np.round(pos_m, 3).tolist(),
        "position_frac": np.round(pos_frac, 4).tolist(),
        "current_peak_a": np.round(i_pk, 3).tolist(),
        "voltage_peak_v": np.round(v_pk, 1).tolist(),
        "max_current_peak_a": round(float(np.max(i_pk)), 3),
        "max_voltage_peak_v": round(float(np.max(v_pk)), 1),
        "feed_current_peak_a": round(i_feed_pk, 3),
        "feed_voltage_peak_v": round(v_feed_pk, 1),
        "element_length_m": round(total_len, 3),
    }


def _compute_skywave(pattern: dict[str, Any], config: DesignConfig) -> dict[str, Any]:
    """Compute curved-Earth single-hop and double-hop skip distances across E/F1/F2 layers."""
    layers = [
        {"name": "E", "height_km": 110.0},
        {"name": "F1", "height_km": 210.0},
        {"name": "F2", "height_km": 300.0},
    ]

    def hop_distance_km(elev_deg: float, layer_h_km: float) -> float:
        alpha = math.radians(max(0.0, min(90.0, elev_deg)))
        ratio = (EARTH_RADIUS_KM * math.cos(alpha)) / (EARTH_RADIUS_KM + layer_h_km)
        ratio = max(-1.0, min(1.0, ratio))
        psi = math.acos(ratio) - alpha
        return max(0.0, 2.0 * EARTH_RADIUS_KM * psi)

    # Extract elevation cut along default azimuth.
    az_arr = np.array(pattern["az_deg"], dtype=np.float64)
    az_idx = int(np.argmin(np.abs(az_arr - pattern["default_el_slice_deg"])))
    elev_arr = np.array(pattern["elev_deg"], dtype=np.float64)
    gain_arr = np.array([row[az_idx] for row in pattern["gain_dbi"]], dtype=np.float64)

    takeoff = max(0.0, float(pattern["takeoff_angle_deg"]))
    peak_gain = float(pattern["peak_gain_dbi"])
    # Upper/lower -6 dB lobe elevation bounds for approximate skip coverage span.
    above = elev_arr[(elev_arr >= 0.0) & (gain_arr >= peak_gain - 6.0)]
    el_low = float(np.min(above)) if len(above) else takeoff
    el_high = float(np.max(above)) if len(above) else takeoff

    layer_stats: list[dict[str, Any]] = []
    for layer in layers:
        h_km = layer["height_km"]
        d_peak = hop_distance_km(takeoff, h_km)
        d_min = hop_distance_km(el_high, h_km)
        d_max = hop_distance_km(el_low, h_km)
        layer_stats.append(
            {
                "layer": layer["name"],
                "height_km": h_km,
                "peak_hop1_km": round(d_peak, 0),
                "peak_hop1_mi": round(d_peak * KM_TO_MILES, 0),
                "peak_hop2_km": round(2.0 * d_peak, 0),
                "lobe_min_km": round(d_min, 0),
                "lobe_max_km": round(d_max, 0),
            }
        )

    rays: list[dict[str, Any]] = []
    for e_deg, g_db in zip(elev_arr, gain_arr):
        if e_deg < 0.0:
            continue
        rays.append(
            {
                "elev_deg": float(e_deg),
                "gain_dbi": round(float(g_db), 2),
                "f2_hop_km": round(hop_distance_km(float(e_deg), 300.0), 0),
                "e_hop_km": round(hop_distance_km(float(e_deg), 110.0), 0),
            }
        )

    # Radio horizon estimate for VHF/UHF local LOS (assuming 4/3 Earth radius, 2 m receive antenna).
    los_km = 4.12 * (math.sqrt(max(config.height_m, 0.5)) + math.sqrt(2.0))

    return {
        "earth_radius_km": EARTH_RADIUS_KM,
        "is_hf_skywave_band": config.frequency_mhz <= 30.0,
        "takeoff_angle_deg": takeoff,
        "lobe_elev_min_deg": el_low,
        "lobe_elev_max_deg": el_high,
        "radio_horizon_km": round(los_km, 1),
        "radio_horizon_mi": round(los_km * KM_TO_MILES, 1),
        "layers": layer_stats,
        "rays": rays,
    }


def _compute_harmonics(config: DesignConfig, catalog: dict[str, Any]) -> list[dict[str, Any]]:
    """List harmonic resonance frequencies and matching US amateur bands."""
    ant = catalog["antennas"][config.antenna_type]
    rows: list[dict[str, Any]] = []
    for order in ant["harmonic_orders"]:
        f_h = config.frequency_mhz * order
        matched_band = "None"
        in_band = False
        for b_id, b_info in catalog["bands"].items():
            if b_info["min_mhz"] * 0.96 <= f_h <= b_info["max_mhz"] * 1.04:
                matched_band = b_id
                in_band = b_info["min_mhz"] <= f_h <= b_info["max_mhz"]
                break
        if order == 1:
            note = "Fundamental resonance"
            status = "nominal"
        elif _is_end_fed(config):
            note = "High-Z voltage-fed resonance; 49:1 unun usable (minor end-effect shift)"
            status = "nominal" if in_band else "warning"
        elif config.antenna_type == "ocfd":
            note = "Moderate feedpoint Z (~200-350 ohm); 4:1 balun usable with multi-lobed pattern"
            status = "nominal" if in_band else "warning"
        elif config.antenna_type in ("dipole", "inverted_v", "nvis", "linked_wire") and order % 2 == 1:
            note = "Odd harmonic (~100-130 ohm); cloverleaf multi-lobed pattern"
            status = "nominal" if in_band else "warning"
        elif config.antenna_type == "delta_loop":
            note = "Harmonic loop resonance (~150-250 ohm); tuner or balun match recommended"
            status = "nominal" if in_band else "warning"
        else:
            note = "High impedance; requires external ATU"
            status = "warning"
        rows.append(
            {
                "order": order,
                "frequency_mhz": round(f_h, 4),
                "matched_band": matched_band,
                "in_amateur_band": in_band,
                "status": status,
                "notes": note,
            }
        )
    return rows


def _build_diagnostics(
    config: DesignConfig,
    catalog: dict[str, Any],
    summary: dict[str, Any],
    power_budget: dict[str, Any],
    current_profile: dict[str, Any],
    rf_safety: dict[str, Any],
) -> list[dict[str, Any]]:
    """Generate structured nominal/warning/error engineering diagnostics."""
    diags: list[dict[str, Any]] = []
    band = catalog["bands"][config.band]

    def add(severity: str, code: str, title: str, detail: str) -> None:
        diags.append({"severity": severity, "code": code, "title": title, "detail": detail})

    if config.power_watts > float(band["max_power_w"]):
        add(
            "warning",
            "REG_POWER_LIMIT",
            f"Power Exceeds {config.band} Limit",
            f"Configured {config.power_watts:.1f} W exceeds the US FCC Part 97 {config.band} cap of "
            f"{band['max_power_w']} W ({band['power_basis']}).",
        )
    elif config.band == "60m" and power_budget["erp_dipole_pep_w"] > 100.0:
        add(
            "warning",
            "REG_60M_ERP",
            "60m Effective Radiated Power Exceeds 100 W ERP",
            f"Estimated peak ERP relative to a half-wave dipole is {power_budget['erp_dipole_pep_w']:.1f} W. "
            "Reduce transmitter output to stay at or below 100 W ERP on 60m.",
        )

    if config.band == "30m" and config.mode in ("SSB", "AM", "FM"):
        add(
            "warning",
            "REG_30M_MODE",
            "Voice Emission on 30m",
            f"Mode '{config.mode}' is selected on 30m; US Part 97 restricts 30m to CW and data only.",
        )

    if not (band["min_mhz"] <= config.frequency_mhz <= band["max_mhz"]):
        add(
            "warning",
            "REG_OUT_OF_BAND",
            "Frequency Outside Band Edges",
            f"{config.frequency_mhz:.4f} MHz lies outside {config.band} "
            f"({band['min_mhz']:.4f} to {band['max_mhz']:.4f} MHz).",
        )

    if config.propagation_mode == "nvis" and config.frequency_mhz > 10.0:
        add(
            "warning",
            "PROP_NVIS_FREQ",
            "High Frequency for NVIS",
            f"NVIS propagation typically requires frequencies below 10 MHz (80m, 60m, 40m). "
            f"At {config.frequency_mhz:.3f} MHz, near-vertical rays usually penetrate the F2 layer.",
        )

    if (
        config.antenna_type != "vertical"
        and config.ground_type != "free_space"
        and summary["height_lambda"] < 0.05
    ):
        add(
            "warning",
            "PHYS_LOW_HEIGHT",
            "Very Low Horizontal Height",
            f"Height is {summary['height_lambda']:.3f} wavelengths ({config.height_m:.2f} m / {config.height_m * METERS_TO_FEET:.1f} ft). "
            "Expect substantial near-ground absorption and resonant frequency detuning.",
        )

    if config.antenna_type == "vertical" and config.ground_type != "free_space" and config.radial_count < 8:
        add(
            "warning",
            "PHYS_FEW_RADIALS",
            "Sparse Vertical Radial System",
            f"Only {config.radial_count} radial(s) configured. Adding 16 to 32+ radials materially "
            "reduces ground loss resistance and improves radiation efficiency.",
        )

    max_v = current_profile["max_voltage_peak_v"]
    if max_v > 5000.0:
        add(
            "error",
            "SAFE_EXTREME_VOLTAGE",
            "Extreme Peak RF Wire Voltage",
            f"Estimated peak RF voltage reaches {max_v:,.0f} V at {config.power_watts:.0f} W PEP. "
            "Use heavy ceramic end insulators, high-power matching core(s), and strict physical clearance.",
        )
    elif max_v > 1500.0:
        add(
            "warning",
            "SAFE_HIGH_VOLTAGE",
            "Elevated Peak RF Wire Voltage",
            f"Estimated peak RF voltage is {max_v:,.0f} V at {config.power_watts:.0f} W PEP. "
            "Ensure adequate insulator rating, common-mode choke, and thermal margin.",
        )

    feedline = catalog["feedlines"][config.feedline_type]
    v_line_pk = math.sqrt(2.0 * config.power_watts * config.system_z0_ohm * summary["vswr"])
    if v_line_pk > feedline["max_v_peak"]:
        add(
            "error",
            "SAFE_FEEDLINE_VOLTAGE",
            "Feedline Voltage Rating Exceeded",
            f"Peak feedline voltage ({v_line_pk:,.0f} V at VSWR {summary['vswr']:.2f}:1) exceeds "
            f"{feedline['name']} rating ({feedline['max_v_peak']:,} V).",
        )

    if summary["vswr"] > 3.0:
        add(
            "warning",
            "MATCH_HIGH_VSWR",
            "High Feedpoint VSWR",
            f"Center VSWR is {summary['vswr']:.2f}:1 relative to {config.system_z0_ohm:.0f} ohms. "
            "Use the synthesized L-network or an antenna tuner to reduce reflected power.",
        )

    if not diags:
        add(
            "nominal",
            "STATUS_NOMINAL",
            "All Regulatory and Physical Checks Nominal",
            f"Design satisfies US FCC Part 97 {config.band} limits ({band['max_power_w']} W "
            f"{band['power_basis']}), safe voltage bounds, and OET-65 separation "
            f"({rf_safety['uncontrolled_dist_m']:.2f} m / {rf_safety['uncontrolled_dist_ft']:.1f} ft uncontrolled).",
        )
    return diags


def _strip_internal_wire_fields(wires: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: v for k, v in w.items() if k not in ("current_complex", "feed_frac")} for w in wires]


def classify_pattern_shape(takeoff_deg: float, fs_db: float, fb_db: float, is_free_space: bool) -> str:
    """Classify azimuth/elevation radiation geometry (e.g. NVIS omnidirectional vs Figure-8)."""
    if fb_db >= 6.0:
        return "Directional Beam"
    if not is_free_space and takeoff_deg >= 55.0:
        if fs_db <= 3.5:
            return "Omnidirectional (NVIS)"
        return "Oval (High-Angle NVIS)"
    if fs_db <= 1.5:
        return "Omnidirectional (Low-Angle)"
    if fs_db >= 7.0 and fb_db < 3.0:
        return "Bidirectional (Figure-8)"
    return "Transitional"


def compute_height_sweep(
    config: DesignConfig,
    catalog: dict[str, Any],
    *,
    lambdas: tuple[float, ...] = HEIGHT_SWEEP_LAMBDAS,
    include_grids: bool = True,
    r_rad_fs_ref: float | None = None,
) -> dict[str, Any] | None:
    """Evaluate 9 height snapshots (0.10-1.00 lambda) to visualize Figure-8 to NVIS transition."""
    ground = catalog["grounds"][config.ground_type]
    if ground["is_free_space"] or config.antenna_type == "vertical":
        return None
    wl = SPEED_OF_LIGHT_M_S / (config.frequency_mhz * 1e6)
    ant_info = catalog["antennas"][config.antenna_type]
    if r_rad_fs_ref is None:
        fs_cfg = dc_replace(config, ground_type="free_space")
        _, _, r_rad_fs_ref, _, _ = _build_geometry_and_currents(fs_cfg, catalog, config.frequency_mhz)
    nvis_min, nvis_max = 60.0, 90.0
    dx_min, dx_max = 3.0, 22.0
    z0 = config.system_z0_ohm

    snapshots: list[dict[str, Any]] = []
    for hl in lambdas:
        h_m = round(hl * wl, 3)
        if h_m < 0.5 or h_m > 300.0:
            continue
        h_cfg = dc_replace(config, height_m=h_m, grid_step_deg=10)
        wires, z_raw, r_rad, r_loss, extras = _build_geometry_and_currents(h_cfg, catalog, config.frequency_mhz)
        ratio_str = extras["match_ratio_override"] or ant_info["transformer_ratio"]
        xfmr_loss = ant_info["transformer_loss_db"] if extras["xfmr_loss_override"] is None else extras["xfmr_loss_override"]
        z_load, _ = _transform_impedance(z_raw, ratio_str)
        eff = max(0.01, min(1.0, (r_rad / max(r_rad + r_loss, 1e-6)) * (10.0 ** (-xfmr_loss / 10.0))))
        _, _, vswr = _gamma_and_vswr_scalar(z_load, z0)
        pat = _compute_far_field(
            wires, h_cfg, catalog, eff, r_rad, r_rad_fs_ref,
            include_hv=False, gain_decimals=1, return_raw=True,
        )

        elev_arr = pat.pop("_elev_arr")
        pw = pat.pop("_power_w")
        tot_p = pat.pop("_total_p") or 1.0
        nvis_pct = 100.0 * float(np.sum(pw[(elev_arr >= nvis_min) & (elev_arr <= nvis_max)])) / tot_p
        dx_pct = 100.0 * float(np.sum(pw[(elev_arr >= dx_min) & (elev_arr <= dx_max)])) / tot_p
        shape = classify_pattern_shape(pat["takeoff_angle_deg"], pat["fs_ratio_db"], pat["fb_ratio_db"], False)

        snap: dict[str, Any] = {
            "height_lambda": round(hl, 2),
            "height_m": h_m,
            "height_ft": round(h_m * METERS_TO_FEET, 1),
            "peak_gain_dbi": pat["peak_gain_dbi"],
            "takeoff_angle_deg": pat["takeoff_angle_deg"],
            "default_az_slice_deg": pat["default_az_slice_deg"],
            "fs_ratio_db": pat["fs_ratio_db"],
            "fb_ratio_db": pat["fb_ratio_db"],
            "hpbw_azimuth_deg": pat["hpbw_azimuth_deg"],
            "nvis_capture_pct": round(nvis_pct, 1),
            "dx_capture_pct": round(dx_pct, 1),
            "feed_r_ohm": round(z_load.real, 1),
            "feed_x_ohm": round(z_load.imag, 1),
            "vswr": round(vswr, 2),
            "pattern_shape": shape,
        }
        if include_grids:
            snap["elev_deg"] = pat["elev_deg"]
            snap["az_deg"] = pat["az_deg"]
            snap["gain_dbi"] = pat["gain_dbi"]
        snapshots.append(snap)

    if not snapshots:
        return None
    return {"wavelength_m": round(wl, 4), "snapshots": snapshots}


def simulate_antenna(
    config: DesignConfig,
    catalog: dict[str, Any],
    *,
    include_exports: bool = True,
    include_height_sweep: bool = False,
    measured_s1p: dict[str, Any] | None = None,
    gain_decimals: int = 2,
) -> dict[str, Any]:
    """Run the complete electromagnetic simulation for a validated DesignConfig."""
    ant_info = catalog["antennas"][config.antenna_type]
    band_info = catalog["bands"][config.band]
    ground_info = catalog["grounds"][config.ground_type]
    feedline_info = catalog["feedlines"][config.feedline_type]
    mode_info = catalog["modes"][config.mode]
    wire_info = catalog["wires"][config.wire_gauge]

    wavelength_m = SPEED_OF_LIGHT_M_S / (config.frequency_mhz * 1e6)
    wires, z_raw, r_rad, r_loss, extras = _build_geometry_and_currents(config, catalog, config.frequency_mhz)
    ratio_str = extras["match_ratio_override"] or ant_info["transformer_ratio"]
    xfmr_loss_db = ant_info["transformer_loss_db"] if extras["xfmr_loss_override"] is None else extras["xfmr_loss_override"]
    xfmr_type = extras["xfmr_type_override"] or ant_info["transformer_type"]
    z_load, xfmr_ratio = _transform_impedance(z_raw, ratio_str)

    # Free-space reference radiation resistance for impedance-consistent ground gain scaling.
    if ground_info["is_free_space"]:
        r_rad_fs_ref = r_rad
    else:
        _, _, r_rad_fs_ref, _, _ = _build_geometry_and_currents(
            dc_replace(config, ground_type="free_space"), catalog, config.frequency_mhz
        )

    eff_ohm_gnd = r_rad / max(r_rad + r_loss, 1e-6)
    xfmr_eff = 10.0 ** (-xfmr_loss_db / 10.0)
    radiation_eff = max(0.01, min(1.0, eff_ohm_gnd * xfmr_eff))

    z0 = config.system_z0_ohm
    gamma, gamma_mag, vswr = _gamma_and_vswr_scalar(z_load, z0)
    return_loss_db = -20.0 * math.log10(max(gamma_mag, 1e-5))

    pattern = _compute_far_field(
        wires, config, catalog, radiation_eff, r_rad, r_rad_fs_ref, gain_decimals=gain_decimals
    )
    sweep = _compute_sweep(config, catalog, ratio_str)
    matching = _compute_l_network(z_load, z0, config.frequency_mhz)

    matched_db, add_swr_db, feed_total_db, input_vswr = _feedline_loss_and_input_vswr(
        vswr, config.frequency_mhz, feedline_info, config.feedline_length_m
    )
    tx_pep = config.power_watts
    tx_avg = tx_pep * float(mode_info["pep_to_avg"])
    gamma_in = (input_vswr - 1.0) / (input_vswr + 1.0)
    reflected_pep = tx_pep * (gamma_in ** 2)
    accepted_tx_pep = tx_pep - reflected_pep
    line_eff = 10.0 ** (-feed_total_db / 10.0)
    at_ant_pep = accepted_tx_pep * line_eff
    at_ant_avg = tx_avg * (1.0 - gamma_in ** 2) * line_eff
    radiated_pep = at_ant_pep * radiation_eff
    g_lin_iso = 10.0 ** (pattern["peak_gain_dbi"] / 10.0)
    eirp_pep_w = at_ant_pep * g_lin_iso
    eirp_dbw = 10.0 * math.log10(max(eirp_pep_w, 1e-9))
    erp_dipole_pep_w = eirp_pep_w / (10.0 ** (DBI_TO_DBD / 10.0))

    total_sys_loss_db = feed_total_db - 10.0 * math.log10(max(1.0 - gamma_in ** 2, 1e-6)) - 10.0 * math.log10(radiation_eff)

    power_budget = {
        "tx_pep_w": round(tx_pep, 2),
        "tx_avg_w": round(tx_avg, 2),
        "mode_duty_cycle": mode_info["duty_cycle"],
        "mode_pep_to_avg": mode_info["pep_to_avg"],
        "reflected_pep_w": round(reflected_pep, 2),
        "feedline_matched_loss_db": round(matched_db, 3),
        "feedline_swr_loss_db": round(add_swr_db, 3),
        "feedline_total_loss_db": round(feed_total_db, 3),
        "transformer_loss_db": round(float(xfmr_loss_db), 3),
        "antenna_eff_loss_db": round(-10.0 * math.log10(max(eff_ohm_gnd, 1e-6)), 3),
        "total_system_loss_db": round(total_sys_loss_db, 3),
        "power_at_feedpoint_pep_w": round(at_ant_pep, 2),
        "radiated_pep_w": round(radiated_pep, 2),
        "eirp_pep_w": round(eirp_pep_w, 2),
        "eirp_pep_dbw": round(eirp_dbw, 2),
        "erp_dipole_pep_w": round(erp_dipole_pep_w, 2),
        "input_vswr": round(input_vswr, 3),
    }

    current_profile = _compute_current_profile(config, wires, at_ant_pep, z_raw)
    rf_safety = _compute_rf_safety(at_ant_avg, pattern["peak_gain_dbi"], config.frequency_mhz, ground_info["is_free_space"])
    skywave = _compute_skywave(pattern, config)
    harmonics = _compute_harmonics(config, catalog)

    summary = {
        "antenna_name": ant_info["name"],
        "wavelength_m": round(wavelength_m, 4),
        "wavelength_ft": round(wavelength_m * METERS_TO_FEET, 3),
        "height_lambda": round(0.0 if ground_info["is_free_space"] else config.height_m / wavelength_m, 3),
        "height_ft": round(config.height_m * METERS_TO_FEET, 2),
        "peak_gain_dbi": pattern["peak_gain_dbi"],
        "peak_gain_dbd": pattern["peak_gain_dbd"],
        "takeoff_angle_deg": pattern["takeoff_angle_deg"],
        "peak_azimuth_deg": pattern["peak_azimuth_deg"],
        "raw_feed_r_ohm": round(z_raw.real, 2),
        "raw_feed_x_ohm": round(z_raw.imag, 2),
        "feed_r_ohm": round(z_load.real, 2),
        "feed_x_ohm": round(z_load.imag, 2),
        "transformer_ratio": ratio_str,
        "transformer_type": xfmr_type,
        "gamma_mag": round(gamma_mag, 4),
        "gamma_phase_deg": round(math.degrees(cmath.phase(gamma)), 2),
        "vswr": round(vswr, 3),
        "input_vswr": round(input_vswr, 3),
        "return_loss_db": round(return_loss_db, 2),
        "radiation_resistance_ohm": round(r_rad, 2),
        "loss_resistance_ohm": round(r_loss, 2),
        "radiation_efficiency_pct": round(100.0 * radiation_eff, 1),
        "fb_ratio_db": pattern["fb_ratio_db"],
        "fs_ratio_db": pattern["fs_ratio_db"],
        "hpbw_azimuth_deg": pattern["hpbw_azimuth_deg"],
        "hpbw_elevation_deg": pattern["hpbw_elevation_deg"],
        "resonant_freq_mhz": sweep["resonant_freq_mhz"],
        "bw_2_1_khz": sweep["bw_2_1_khz"],
        "bw_3_1_khz": sweep["bw_3_1_khz"],
        "bw_2_1_pct": sweep["bw_2_1_pct"],
        "propagation_capture_pct": pattern["propagation_capture_pct"],
        "propagation_mode_name": catalog["propagation_modes"][config.propagation_mode]["name"],
        "pattern_shape": classify_pattern_shape(
            pattern["takeoff_angle_deg"],
            pattern["fs_ratio_db"],
            pattern["fb_ratio_db"],
            bool(ground_info["is_free_space"]),
        ),
        "driven_count": sum(1 for w in wires if w.get("is_feed")),
        "boom_length_m": extras["boom_length_m"],
        "boom_length_ft": round(extras["boom_length_m"] * METERS_TO_FEET, 2) if extras["boom_length_m"] is not None else None,
        "boom_length_lambda": round(extras["boom_length_m"] / wavelength_m, 3) if extras["boom_length_m"] is not None else None,
        "polarization": ant_info["polarization"],
        "wire_name": wire_info["name"],
        "ground_name": ground_info["name"],
        "feedline_name": feedline_info["name"],
        "band_max_power_w": band_info["max_power_w"],
        "band_power_basis": band_info["power_basis"],
    }

    diagnostics = _build_diagnostics(config, catalog, summary, power_budget, current_profile, rf_safety)
    if extras["yagi_warnings"]:
        diagnostics = [d for d in diagnostics if d["code"] != "STATUS_NOMINAL"]
        for code, title, detail in extras["yagi_warnings"]:
            diagnostics.append({"severity": "warning", "code": code, "title": title, "detail": detail})

    feed_wires = [w for w in wires if w["is_feed"]] or [wires[0]]
    feed_points = [
        [round(fw["p1"][i] + fw["feed_frac"] * (fw["p2"][i] - fw["p1"][i]), 4) for i in range(3)]
        for fw in feed_wires
    ]
    feed_point = feed_points[0]

    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "provenance": {
            "engine": "antenna-designer-em-physics",
            "engine_version": __version__,
            "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "catalog_version": catalog["catalog_version"],
            "solver_method": (
                "Induced-EMF Si/Ci mutual impedance matrix (I = Z^-1 V for Yagi-Uda) + "
                "thin-wire far-field integration with complex Fresnel ground reflection"
            ),
            "ground_eps_r": ground_info["eps_r"],
            "ground_sigma_s_m": ground_info["sigma_s_m"],
            "transformer_ratio_numeric": xfmr_ratio,
        },
        "config": config.to_dict(),
        "summary": summary,
        "geometry": {
            "feed_point_m": feed_point,
            "feed_points_m": feed_points,
            "insulators": extras["insulators"],
            "linked_summary": extras["linked_summary"],
            "yagi_ports": extras["yagi_ports"],
            "wire_count": len(wires),
            "radial_count_configured": (
                config.radial_count if (config.antenna_type == "vertical" and not ground_info["is_free_space"]) else 0
            ),
            "wires": _strip_internal_wire_fields(wires),
        },
        "pattern": pattern,
        "sweep": sweep,
        "matching": matching,
        "power_budget": power_budget,
        "rf_safety": rf_safety,
        "current_profile": current_profile,
        "skywave": skywave,
        "harmonics": harmonics,
        "diagnostics": diagnostics,
    }
    if measured_s1p is not None:
        result["measured_s1p"] = measured_s1p
    if include_height_sweep:
        hs = compute_height_sweep(config, catalog, r_rad_fs_ref=r_rad_fs_ref)
        if hs is not None:
            result["height_sweep"] = hs

    if include_exports:
        result["exports"] = {
            "nec2": generate_nec2_deck(result, catalog),
            "s1p": generate_s1p(result),
        }
    return result


def build_library_bundle(base_config: DesignConfig, catalog: dict[str, Any]) -> dict[str, Any]:
    """Precompute all 9 catalog antenna types at the active band/power/ground for instant switching."""
    presets: dict[str, Any] = {}
    wl = SPEED_OF_LIGHT_M_S / (base_config.frequency_mhz * 1e6)
    for ant_id, ant_info in catalog["antennas"].items():
        if ant_id == base_config.antenna_type:
            continue
        def_hl = float(ant_info["default_height_lambda"])
        h_m = 0.0 if (ant_id == "vertical" or base_config.ground_type == "free_space") else max(0.5, min(300.0, round(def_hl * wl, 3)))
        prop = "nvis" if ant_id == "nvis" else ("dx" if ant_id in ("yagi", "vertical") else base_config.propagation_mode)
        wg = "AL_19_1MM" if ant_id == "yagi" else ("AL_12_7MM" if ant_id == "vertical" else "AWG_14")
        cfg = dc_replace(
            base_config,
            antenna_type=ant_id,
            height_m=h_m,
            propagation_mode=prop,
            wire_gauge=wg,
            grid_step_deg=max(base_config.grid_step_deg, 6),
            sweep_points=min(base_config.sweep_points, 61),
        )
        presets[ant_id] = simulate_antenna(cfg, catalog, include_exports=True)
    return presets


def build_designs_bundle(
    designs: list[dict[str, Any]],
    active_design_id: str | None,
    catalog: dict[str, Any],
    *,
    scope: str = "band",
    active_band: str | None = None,
    grid_step_floor: int = 6,
    max_sweep_points: int = 61,
    max_bundled: int = 128,
) -> dict[str, Any]:
    """Precompute saved predefined/custom designs keyed by design_id for offline switching.

    scope='band' bundles the active band plus all custom designs (lean default).
    scope='all' bundles every design using a compact grid when > 16 entries.
    """
    if scope == "band" and active_band:
        selected = [
            rec for rec in designs
            if rec["id"] != active_design_id and (not rec.get("readonly", True) or rec["config"].get("band") == active_band)
        ]
    else:
        selected = [rec for rec in designs if rec["id"] != active_design_id]

    compact_mode = len(selected) > 16
    step_floor = 10 if compact_mode else grid_step_floor
    sweep_cap = 31 if compact_mode else max_sweep_points
    inc_exports = not compact_mode

    presets: dict[str, Any] = {}
    gain_dec = 1 if compact_mode else 2
    for rec in selected[:max_bundled]:
        design_id = rec["id"]
        raw_cfg = {k: v for k, v in rec["config"].items() if k != "compare"}
        cfg, _ = validate_config(raw_cfg, catalog)
        compact_cfg = dc_replace(
            cfg,
            grid_step_deg=max(cfg.grid_step_deg, step_floor),
            sweep_points=min(cfg.sweep_points, sweep_cap),
        )
        presets[design_id] = simulate_antenna(
            compact_cfg, catalog, include_exports=inc_exports, gain_decimals=gain_dec
        )
    return presets
