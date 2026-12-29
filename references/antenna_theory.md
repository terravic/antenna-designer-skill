# Antenna Modeling Theory and Equations

This reference documents the electromagnetic formulations implemented in
`scripts/em_physics.py` and highlights where analytical modeling agrees with or
diverges from full numerical Method-of-Moments solvers (NEC-2/NEC-4).

## 1. Sine and Cosine Integrals

The induced-EMF impedance formulas depend on the sine integral `Si(x)` and
cosine integral `Ci(x)`:

*   `Si(x) = integral from 0 to x of (sin(t) / t) dt`
*   `Ci(x) = gamma + ln(x) - integral from 0 to x of (2 * sin^2(t / 2) / t) dt`

where `gamma = 0.5772156649...` is the Euler-Mascheroni constant.

For `x <= 30`, the engine evaluates both integrals with 64-node Gauss-Legendre
quadrature using the half-angle identity to avoid catastrophic cancellation near
`t = 0`. For `x > 30`, it switches to the standard 6-term auxiliary asymptotic
expansion (`f(x)`, `g(x)`). At `x = 2 * pi`, this yields `R_11 = 73.130 ohm` and
`X_11 = 42.545 ohm` for an exact `0.5 * lambda` thin dipole.

## 2. Self and Mutual Impedance (Induced-EMF)

### Self-Impedance

For a center-fed cylindrical dipole of length `l`, radius `a`, and wavenumber
`k = 2 * pi / lambda` (Balanis, *Antenna Theory*, Eq. 8-60):

*   `R_m = 30 * (2*Cin(kl) + cos(kl)*(2*Cin(kl) - Cin(2kl)) + sin(kl)*(Si(2kl) -
    2*Si(kl)))`
*   `X_m = 30 * (2*Si(kl) + cos(kl)*(2*Si(kl) - Si(2kl)) - sin(kl)*(2*Ci(kl) -
    Ci(2kl) - Ci(2*k*a^2/l)))`
*   `Z_11 = (R_m + j*X_m) / sin^2(kl / 2)`

Before constructing wire geometries, the solver uses 28-step bisection to find
the physical resonant length `l_res` where `Im(Z_11) = 0` for the selected
conductor diameter. This automatically accounts for the lower `l / d` shortening
ratio of thicker aluminum tubing on VHF/UHF relative to thin HF copper wire.

### Parallel Mutual Impedance and Yagi-Uda Solution

For two parallel elements of average length `l` separated by distance `d`:

*   `u_0 = k * d`
*   `u_1 = k * (sqrt(d^2 + l^2) + l)`
*   `u_2 = k * (sqrt(d^2 + l^2) - l)`
*   `R_12 = 30 * (2*Ci(u_0) - Ci(u_1) - Ci(u_2))`
*   `X_12 = -30 * (2*Si(u_0) - Si(u_1) - Si(u_2))`

For an `N`-element Yagi-Uda array (`2 <= N <= 6`), the solver builds the full
complex `N x N` impedance matrix `Z` (including ground-image coupling scaled by
the normal-incidence Fresnel coefficient when over earth) and solves `Z * I = V`
with `V_driven = 1 + j0` and all parasitic elements shorted (`0 V`).
Driven-element feedpoint impedance is `Z_in = 1 / I_driven`, and complex element
currents `I / I_driven` drive the 3D far-field superposition.

## 3. Complex Fresnel Ground Reflection

At operating frequency `f_MHz`, real earth with relative permittivity `eps_r`
and conductivity `sigma` (S/m) has complex relative permittivity:

*   `eps_c = eps_r - j * (17975.1036 * sigma / f_MHz)`

For elevation angle `alpha` measured upward from the horizon (`0` to `90 deg`):

*   `Gamma_H(alpha) = (sin(alpha) - sqrt(eps_c - cos^2(alpha))) / (sin(alpha) +
    sqrt(eps_c - cos^2(alpha)))`
*   `Gamma_V(alpha) = (eps_c * sin(alpha) - sqrt(eps_c - cos^2(alpha))) /
    (eps_c * sin(alpha) + sqrt(eps_c - cos^2(alpha)))`

The square-root branch with `Re >= 0` is enforced so `|Gamma| <= 1`. Over
perfect ground (`PEC`), `Gamma_H = -1` and `Gamma_V = +1`. Over finite earth,
`Gamma_V(0) = -1`, reproducing the horizon null and pseudo-Brewster takeoff lift
observed on real vertical antennas.

Constructive interference for a horizontal dipole at height `h` over PEC
satisfies `sin(alpha) = (2n - 1) * lambda / (4 * h)`:

*   `h = 0.25 * lambda` yields `alpha = 90 deg` (NVIS zenith lobe).
*   `h = 0.50 * lambda` yields `alpha = 30 deg` (classic single-lobe peak).
*   `h = 1.00 * lambda` yields `alpha = 14.5 deg` and `48.6 deg` with a null at
    `30 deg`.

## 4. Transmission-Line Loss and L-Network Matching

Matched attenuation over length `L_100ft` uses the standard two-term
conductor/dielectric model:

*   `A_matched_dB = L_100ft * (k_1 * sqrt(f_MHz) + k_2 * f_MHz)`

With `alpha = 10^(A_matched_dB / 10)` and load reflection magnitude
`rho = |Gamma|`, the exact total line loss (ARRL Antenna Book) is:

*   `A_total_dB = 10 * log10((alpha^2 - rho^2) / (alpha * (1 - rho^2)))`

L-network matching computes both low-pass and high-pass candidate topologies to
transform `Z_L = R_L + j*X_L` to `Z_0`: shunt on the source side when
`R_L < Z_0`, shunt on the load side when `R_L > Z_0`, and pure series reactance
cancellation when `|R_L - Z_0| < 0.25 ohm`.

## 5. Curved-Earth Skywave Geometry

Using mean Earth radius `R_e = 6371 km` and virtual reflection height `h` (E =
110 km, F1 = 210 km, F2 = 300 km), the single-hop ground distance for elevation
angle `alpha` is:

*   `psi = arccos((R_e * cos(alpha)) / (R_e + h)) - alpha`
*   `D_1hop = 2 * R_e * psi`

For VHF/UHF line-of-sight reference, the 4/3-Earth radio horizon assumes a 2 m
receiving antenna: `D_los_km = 4.12 * (sqrt(h_tx_m) + sqrt(2))`.

## 6. Modeling Limitations

1.  **Flat, Homogeneous Ground**: Fresnel reflection assumes infinite flat
    ground with uniform `(eps_r, sigma)`. Sloping terrain, hills, buildings, and
    metallic towers are not modeled.
2.  **Sinusoidal Current Basis**: Element patterns use analytical sinusoidal
    current distributions rather than segmented MoM basis functions. Extremely
    thick elements, sharp bends, loading coils, or very low heights
    (`< 0.05 * lambda`) should be cross-checked with the exported `.nec` file in
    NEC-2/NEC-4.
3.  **EFHW / OCFD Impedance Ratios**: End-fed and off-center-fed models apply
    nominal impedance transformation ratios (`49:1` and `4:1`) plus
    feedline-independent transformer insertion loss. Real-world EFHW feedpoints
    rely on the coaxial shield or a short counterpoise and exhibit sensitivity
    to stray capacitance and common-mode choke placement.
4.  **Static Ionospheric Layers**: Skywave layer heights are nominal fixed
    values and do not ingest live `foF2`, MUF, or solar-flux telemetry.
