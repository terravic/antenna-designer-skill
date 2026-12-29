# Regulatory and RF Safety Reference (US FCC)

This reference summarizes the US FCC 47 CFR Part 97 Amateur Extra limits and OET
Bulletin 65 (47 CFR 1.1310) Maximum Permissible Exposure (MPE) formulas used in
`assets/catalog.json` and `scripts/em_physics.py`. Operators outside the United
States must consult their national telecommunications administration.

## 1. US Amateur Extra Band Allocations (47 CFR Part 97.301 / 97.313)

| Band  | Frequency   | Default | Maximum Power | Power Basis  | Operational  |
:       : Range (MHz) : Center  :               :              : Notes        :
:       :             : (MHz)   :               :              :              :
| ----- | ----------- | ------- | ------------- | ------------ | ------------ |
| 160m  | 1.800 -     | 1.900   | 1500 W        | PEP          | MF band;     |
:       : 2.000       :         :               :              : check        :
:       :             :         :               :              : quiet-zone   :
:       :             :         :               :              : or sub-band  :
:       :             :         :               :              : guidance.    :
| 80m   | 3.500 -     | 3.750   | 1500 W        | PEP          | Prime        |
:       : 4.000       :         :               :              : nighttime    :
:       :             :         :               :              : and winter   :
:       :             :         :               :              : NVIS band.   :
| 60m   | 5.3305 -    | 5.3585  | 100 W         | ERP (dipole) | Secondary, 5 |
:       : 5.405       :         :               :              : discrete     :
:       :             :         :               :              : channels,    :
:       :             :         :               :              : 100 W ERP    :
:       :             :         :               :              : max relative :
:       :             :         :               :              : to a         :
:       :             :         :               :              : half-wave    :
:       :             :         :               :              : dipole.      :
| 40m   | 7.000 -     | 7.150   | 1500 W        | PEP          | Daytime NVIS |
:       : 7.300       :         :               :              : and          :
:       :             :         :               :              : nighttime    :
:       :             :         :               :              : DX.          :
| 30m   | 10.100 -    | 10.125  | 200 W         | PEP          | Secondary    |
:       : 10.150      :         :               :              : WARC band;   :
:       :             :         :               :              : CW and data  :
:       :             :         :               :              : only (no     :
:       :             :         :               :              : phone).      :
| 20m   | 14.000 -    | 14.175  | 1500 W        | PEP          | Primary      |
:       : 14.350      :         :               :              : daytime DX   :
:       :             :         :               :              : band.        :
| 17m   | 18.068 -    | 18.118  | 1500 W        | PEP          | WARC band.   |
:       : 18.168      :         :               :              :              :
| 15m   | 21.000 -    | 21.225  | 1500 W        | PEP          | High-HF DX   |
:       : 21.450      :         :               :              : band.        :
| 12m   | 24.890 -    | 24.940  | 1500 W        | PEP          | WARC band.   |
:       : 24.990      :         :               :              :              :
| 10m   | 28.000 -    | 28.400  | 1500 W        | PEP          | Wideband HF  |
:       : 29.700      :         :               :              : /            :
:       :             :         :               :              : sporadic-E.  :
| 6m    | 50.000 -    | 50.150  | 1500 W        | PEP          | Low-VHF      |
:       : 54.000      :         :               :              : band.        :
| 2m    | 144.000 -   | 146.000 | 1500 W        | PEP          | VHF simplex, |
:       : 148.000     :         :               :              : weak-signal, :
:       :             :         :               :              : repeater,    :
:       :             :         :               :              : satellite.   :
| 1.25m | 222.000 -   | 223.500 | 1500 W        | PEP          | US 222 MHz   |
:       : 225.000     :         :               :              : band.        :
| 70cm  | 420.000 -   | 435.000 | 1500 W        | PEP          | UHF band;    |
:       : 450.000     :         :               :              : check        :
:       :             :         :               :              : regional     :
:       :             :         :               :              : Line-A and   :
:       :             :         :               :              : power        :
:       :             :         :               :              : limits.      :

## 2. FCC OET Bulletin 65 MPE Limits (47 CFR 1.1310)

Plane-wave equivalent power density limit `S` in `mW/cm^2`:

| Frequency Range (MHz) | Controlled /             | Uncontrolled / General  |
:                       : Occupational (6-min avg) : Population (30-min avg) :
| --------------------- | ------------------------ | ----------------------- |
| 0.3 - 1.34            | `100`                    | `100`                   |
| 1.34 - 3.0            | `100`                    | `180 / f_MHz^2`         |
| 3.0 - 30.0            | `900 / f_MHz^2`          | `180 / f_MHz^2`         |
| 30.0 - 300.0          | `1.0`                    | `0.2`                   |
| 300.0 - 1500.0        | `f_MHz / 300`            | `f_MHz / 1500`          |

### Safe Separation Distance Formula (OET-65 Eq. 10)

Over ground, the skill applies the conservative `1.6x` E-field ground-reflection
factor (`1.6^2 = 2.56` on power density). In `free_space`, the factor is `1.0`.
Given time-averaged power delivered to the antenna `P_avg_W` and peak linear
isotropic gain `G_lin = 10^(G_dBi / 10)`:

*   `R_m = sqrt((2.56 * P_avg_W * G_lin) / (40 * pi * S_limit))`

Note: In the reactive near field (`R < lambda / (2 * pi)`), far-field plane-wave
approximations are conservative guidance rather than exact E/H-field
measurements. Always maintain physical separation from high-voltage wire ends
and feedpoints to prevent RF contact burns.

## 3. Public Standards Links

*   FCC 47 CFR Part 97 (Amateur Radio Service):
    https://www.ecfr.gov/current/title-47/chapter-I/subchapter-D/part-97
*   FCC OET Bulletin 65 (RF Safety):
    https://www.fcc.gov/general/oet-bulletins-line
*   ARRL RF Exposure Resources: https://www.arrl.org/rf-exposure
