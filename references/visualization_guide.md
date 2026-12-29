# Modern Antenna Design and Visualization Guide

Modern amateur radio antenna modeling centers on EZNEC (NEC-2/4/5), 4NEC2,
MMANA-GAL (MININEC-3), xnec2c, and browser-based WebGL/WASM viewers. Across
these platforms, experienced operators evaluate an antenna through four
complementary lenses: spatial radiation distribution, impedance and matching
across frequency, physical structure with RF standing waves, and propagation
geometry.

## 1. ARRL Logarithmic Radial Scaling

Linear power plots exaggerate the main lobe and hide side lobes below -10 dB.
The ARRL/EZNEC standard logarithmic scale plots radius as
`r = 10^(0.030103 * dB_rel) = 2^(dB_rel / 10)`:

*   `0 dB` (peak) = `100%` radius
*   `-3 dB` (half-power beamwidth) = `81%` radius
*   `-10 dB` = `50%` radius
*   `-20 dB` = `25%` radius
*   `-30 dB` = `12.5%` radius

The dashboard defaults to ARRL Log on the 3D surface and both 2D polar plots,
and allows switching to Linear dBi (`-40` to `0 dB`) or Relative Power.

## 2. Dashboard Chart Reference

| Visualization          | What to Inspect          | Practical Extra-Class    |
:                        :                          : Decision                 :
| ---------------------- | ------------------------ | ------------------------ |
| **3D Far-Field         | Overall lobe topology,   | Verify no unwanted       |
: Radiation Pattern**    : cloverleaf splits on     : high-angle waste on a DX :
:                        : harmonics, upward tilt,  : antenna or deep null     :
:                        : ground nulls, and ghost  : aimed at a target        :
:                        : comparison overlay.      : station. Switch to H/V   :
:                        :                          : polarization to check    :
:                        :                          : cross-polarization loss. :
| **2D Azimuth Polar**   | Horizontal gain cut at a | Determine rotator        |
:                        : chosen elevation         : accuracy requirements    :
:                        : (default\: takeoff       : for a Yagi and orient    :
:                        : angle), -3 dB beamwidth  : dipole broadside lobes   :
:                        : sector, F/B and F/S      : or end nulls (for        :
:                        : ratios.                  : example, nulling a local :
:                        :                          : noise source).           :
| **2D Elevation Polar** | Vertical hemisphere (or  | Confirm height           |
:                        : full sphere in free      : optimization\: 60 to 90  :
:                        : space) cut with shaded   : deg capture for NVIS, 3  :
:                        : propagation target       : to 22 deg for DX, 22 to  :
:                        : window and peak takeoff  : 55 deg for regional HF.  :
:                        : ray.                     :                          :
| **Smith Chart**        | Complex reflection       | Diagnose whether the     |
:                        : coefficient `Gamma`      : feedpoint is inductive   :
:                        : normalized to `Z_0` (50  : (upper half, slightly    :
:                        : ohm), constant-`r` and   : long) or capacitive      :
:                        : constant-`x` circles,    : (lower half, slightly    :
:                        : 1.5/2.0/3.0 VSWR rings,  : short), and inspect      :
:                        : optional admittance      : distance to the `1 + j0` :
:                        : grid, and `.s1p`         : center match.            :
:                        : overlay.                 :                          :
| **VSWR and Return Loss | Feedpoint vs.            | Notice how long lossy    |
: Sweep**                : feedline-input VSWR      : coax (RG-58)             :
:                        : across the shaded band   : artificially lowers      :
:                        : edges, alongside return  : shack-end input VSWR     :
:                        : loss (dB).               : while burning power as   :
:                        :                          : heat; compare against    :
:                        :                          : antenna-feedpoint VSWR.  :
| **Complex Feedpoint    | `R(f)` and `X(f)` curves | Separate resonance (`X = |
: Impedance**            : with `X = 0` resonance   : 0`) from minimum SWR     :
:                        : crossing and `50 ohm`    : (which can sit away from :
:                        : reference.               : resonance when `R`       :
:                        :                          : differs from `50 ohm`).  :
| **3D Structural Wire   | True-scale element       | Verify physical          |
: Geometry**             : lengths, mount height,   : yard/mast fit before     :
:                        : mast, radials, parasitic : cutting wire; identify   :
:                        : spacing, feedpoint       : high-current zones       :
:                        : location, and overlaid   : (which drive most        :
:                        : RF current amplitude     : radiation and should be  :
:                        : ribbon.                  : kept highest and         :
:                        :                          : clearest).               :
| **Current and Voltage  | Peak RF amperes and peak | Locate high-voltage ends |
: Standing Wave**        : RF volts along the       : (especially EFHW at high :
:                        : driven wire at active TX : power, where voltages    :
:                        : power (scales live with  : exceed several           :
:                        : power presets).          : kilovolts) to size       :
:                        :                          : insulators and           :
:                        :                          : clearances.              :
| **Azimuth x Elevation  | Full spherical gain      | Spot narrow side lobes   |
: Heatmap**              : matrix across 0 to 360   : and elevation nulls that :
:                        : deg azimuth and 0 to 90  : a single polar slice can :
:                        : deg elevation; click     : miss.                    :
:                        : anywhere to reposition   :                          :
:                        : the 2D polar slice       :                          :
:                        : sliders.                 :                          :
| **Ionospheric Skywave  | Curved-Earth             | Estimate single-hop      |
: Skip Profile**         : cross-section with E     : range and inspect        :
:                        : (110 km), F1 (210 km),   : whether a skip zone      :
:                        : and F2 (300 km) shells   : opens between groundwave :
:                        : and gain-weighted ray    : and first ionospheric    :
:                        : fan.                     : return.                  :

## 3. Standard Viewport Controls

Every 3D and 2D diagram includes four uniform toolbar controls plus direct
pointer interaction:

*   **Zoom In / Zoom Out**: Adjusts camera distance (3D) or radial/axis scale
    (2D). Mouse wheel performs the same operation.
*   **Reset**: Restores default zoom, pan, rotation angle, and stops
    auto-rotation.
*   **Auto-Rotate**: Toggles continuous smooth motion (3D camera orbit, 2D
    azimuth compass rotation, elevation azimuth-cut sweep, Smith chart
    phase-angle rotation, synchronized frequency/position cursor sweep, heatmap
    azimuth scroll, or skywave ray elevation sweep).
