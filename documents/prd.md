# Product Requirement Document: Antenna Designer Agent Skill

## 1. Document Control

| Field                | Value                                          |
| -------------------- | ---------------------------------------------- |
| Skill Identifier     | `antenna-designer`                             |
| Version              | `1.0.0`                                        |
| Status               | Active Specification                           |
| Target Platforms     | Gemini Enterprise Agent Platform, Antigravity, |
:                      : Standardized SKILL and Skill Plug-in Harnesses :
| Primary Entry Point  | `SKILL.md`                                     |
| Runtime Dependencies | Python 3.10+, NumPy, Pytest (test execution)   |

--------------------------------------------------------------------------------

## 2. Executive Summary

The Antenna Designer Agent Skill provides an electromagnetic modeling workflow,
reference library, and self-contained interactive visualization dashboard for
amateur radio operators, with depth suited to Amateur Extra class license
holders. Users describe an antenna configuration in natural language or
structured JSON (antenna topology, amateur band, frequency, mount height,
transmit power, emission mode, ground quality, feedline, propagation objective,
and optional comparison antenna or measured Touchstone `.s1p` data). The skill
validates all parameters against regulatory and physical bounds, executes a
deterministic Python physics engine, writes engineering exports (JSON report,
NEC-2 `.nec` deck, Touchstone `.s1p`), and compiles a single self-contained
`dashboard.html` featuring interactive 3D radiation pattern and wire geometry
viewers alongside advanced 2D RF charts.

--------------------------------------------------------------------------------

## 3. User Stories and Scope

### 3.1 Target Audience

| Persona                 | Technical Profile       | Primary Objective        |
| ----------------------- | ----------------------- | ------------------------ |
| Amateur Extra Operator  | High RF literacy;       | Evaluate candidate       |
:                         : fluent in complex       : antenna designs before   :
:                         : impedance, Smith        : construction, inspect    :
:                         : charts, dBi/dBd, SWR,   : 3D/2D lobes and matching :
:                         : propagation takeoff     : networks, export `.nec`  :
:                         : angles, and FCC Part 97 : decks for full           :
:                         : rules.                  : Method-of-Moments        :
:                         :                         : verification, and        :
:                         :                         : overlay NanoVNA `.s1p`   :
:                         :                         : sweeps.                  :
| General or Technician   | Moderate RF literacy;   | Calculate cut            |
: Operator                : building dipoles,       : dimensions, verify       :
:                         : verticals, inverted-Vs, : band-edge SWR, select    :
:                         : or end-fed antennas for : appropriate feedline and :
:                         : HF/VHF.                 : balun/unun ratios, and   :
:                         :                         : confirm safe RF exposure :
:                         :                         : separation distances.    :
| Emergency               | Operational focus;      | Model NVIS               |
: Communications (EmComm) : needs reliable regional : configurations on 80m,   :
: Planner                 : coverage without skip   : 60m, and 40m at low      :
:                         : zones (0 to 500 km).    : heights (0.10 to 0.25    :
:                         :                         : wavelengths) and inspect :
:                         :                         : high-angle elevation     :
:                         :                         : radiation and skywave    :
:                         :                         : coverage.                :
| Non-Technical End User  | Interacts via           | Prompt the agent to      |
: in an Agent Harness     : conversational prompts  : compare or design an     :
:                         : without writing CLI     : antenna and open the     :
:                         : commands or Python      : generated                :
:                         : code.                   : `dashboard.html` in a    :
:                         :                         : browser to inspect       :
:                         :                         : charts visually.         :

### 3.2 User Stories

1.  As an Amateur Extra operator, I want to select from a base library of nine
    antenna topologies (half-wave dipole, inverted-V, quarter-wave vertical,
    end-fed half-wave, NVIS low dipole, Yagi-Uda array, off-center-fed dipole,
    full-wave delta loop, and adjustable linked wire) and 74 predefined designs
    covering 10m through 160m so I can evaluate standard designs without
    manually entering wire coordinates.
2.  As an operator planning a 40m regional net, I want to sweep dipole height
    across 0.10 to 1.00 wavelengths and observe the transition from a
    bidirectional Figure-8 pattern to an omnidirectional high-angle NVIS pattern
    inside the 60 to 90 degree elevation window.
3.  As a DX operator, I want to model a multi-element Yagi-Uda (2 to 8 template
    elements, or 2 to 12 custom elements with 1 to 6 phased driven elements,
    custom diameters, and match ratios) or vertical over specified soil
    conductivity and inspect peak gain (dBi/dBd), takeoff angle, front-to-back
    ratio, active port impedance, and single-hop skywave skip distance.
4.  As a portable/POTA operator, I want to model an adjustable linked-wire
    antenna (`linked_wire`, end-fed 49:1 or center-fed 1:1) where the total
    installed wire length stays fixed while moving a non-conductive plastic
    connector changes the active radiating length and leaves an isolated
    inactive tail.
5.  As a high-power operator running up to 1500 W PEP, I want to compute
    feedline loss, SWR mismatch loss, radiated power, EIRP, peak wire voltage
    (such as EFHW feedpoint voltage), and FCC OET Bulletin 65 RF exposure
    compliance distances, and receive explicit warnings when a band has a lower
    power cap (60m or 30m).
6.  As an RF experimenter, I want to zoom in, zoom out, reset the viewport, and
    toggle continuous auto-rotation on both 3D and 2D visualizations so I can
    examine nulls, side lobes, phase behavior, and resonance details.
7.  As a user working offline or inside a sandboxed webview, I want a single
    self-contained `dashboard.html` with no required external network requests,
    supporting Light, Dark, and System themes, plus an automatic Canvas 2D
    software-projection fallback when hardware WebGL is unavailable.
8.  As a user cross-checking hardware measurements, I want to export my modeled
    antenna to a NEC-2 (`.nec`) file and Touchstone (`.s1p`) file, and
    optionally overlay a measured `.s1p` file onto the simulated SWR, impedance,
    and Smith chart views.
9.  As an operator refining a design interactively, I want to launch an optional
    local HTTP server with Server-Sent Events (SSE) so parameter updates refresh
    the dashboard live without resetting my camera angle or scroll position.

### 3.3 Explicit Scope

#### In Scope

*   Analytical and induced-EMF electromagnetic modeling of nine base antenna
    types using Python and NumPy (including `linked_wire` with fixed overall
    wire length, plastic insulator capacitive end-loading, and isolated inactive
    tail).
*   Seventy-four read-only predefined JSON designs spanning all 10 main HF/MF
    bands (`10m` through `160m`) and all 9 base topologies, plus un-ignored
    local custom design CRUD (`designs/<id>.json`).
*   Multi-element custom Yagi-Uda modeling (2 to 12 elements, 1 to 6 phased
    driven elements, per-element tubing diameter, selectable or `auto` match
    ratio, and multi-port NEC-2 `EX` card emission).
*   Precomputed 9-point height-sweep snapshots (`0.10` to `1.00` wavelengths)
    for offline and live Figure-8 to omnidirectional NVIS pattern exploration.
*   Five propagation mode evaluation profiles (`general`, `nvis`, `dx`,
    `regional`, `local_los`) with target elevation windows and curved-Earth
    ionospheric hop estimation.
*   Fourteen US FCC Part 97 amateur bands from 160m (1.8 MHz) through 70cm (450
    MHz), including statutory power limits and band-edge validation.
*   Eight ground environment models (free space, perfect ground, salt water,
    very good, good, average, poor, very poor) using complex Fresnel reflection
    coefficients for horizontal and vertical polarization.
*   Eight feedline models (ideal, RG-58, RG-8X, RG-213, LMR-400, LMR-600,
    450-ohm ladder line, 300-ohm twin lead) with frequency-dependent matched
    attenuation and exact SWR mismatch loss.
*   Six emission mode duty cycles (SSB, CW, FT8, RTTY, FM, AM) and configurable
    transmit power (0.1 to 1500 W).
*   Nine conductor gauges/tubing diameters (AWG 26 through AWG 12 plus 12.7 mm,
    19.05 mm, and 25.4 mm aluminum tubing).
*   Side-by-side comparison mode between a primary antenna and a secondary
    reference antenna, plus optional library bundling (`--bundle-scope band`
    default for active band + custom designs; `--bundle-scope all` compact
    bundle for all designs) and lazy on-demand caching in `serve_dashboard.py`.
*   L-network impedance matching synthesis at the design frequency (low-pass and
    high-pass candidate topologies).
*   Multi-band harmonic resonance analysis for wire antennas (dipole, EFHW,
    OCFD, delta loop, inverted-V, NVIS).
*   Self-contained HTML5/CSS/JS `dashboard.html` compliant with `DESIGN.md`
    (typography, flat bento layout, Light/Dark/System three-icon switcher,
    semantic color palette, WebGL1 with Canvas 2D fallback, live SSE update
    listener).
*   Interactive `Zoom In`, `Zoom Out`, `Reset`, and `Auto-Rotate` controls on
    every 3D and 2D chart panel, alongside mouse/wheel manipulation and hover
    readouts.
*   Exports: structured JSON simulation report, NEC-2 (`.nec`)
    geometry/excitation deck, and Touchstone v1.0 (`.s1p`) file.
*   Optional ingestion of Touchstone v1.0 (`.s1p`) measurement files (`RI`,
    `MA`, `DB` formats; `HZ`, `KHZ`, `MHZ`, `GHZ` units).
*   Optional local HTTP + SSE server (`scripts/serve_dashboard.py`) with lazy
    on-demand simulation caching, `POST /api/height-sweep`, and `/api/designs`
    CRUD for interactive recalculation and live reload.

#### Out of Scope

*   Full three-dimensional arbitrary-wire Method-of-Moments (MoM),
    Finite-Difference Time-Domain (FDTD), or Finite Element Method (FEM)
    numerical solving of arbitrary CAD meshes or nearby metallic
    buildings/towers.
*   Real-time space weather, solar flux index (SFI), K-index, or VOACAP
    ionospheric forecasting API calls.
*   Direct USB/serial hardware control of radios, antenna analyzers, NanoVNAs,
    or antenna rotators.
*   Mechanical wind-load, ice-load, structural tower engineering, or legally
    binding professional RF safety certification.
*   Non-US regional band plan databases (ITU Region 1 and Region 3 allocations
    differ on certain segments; custom frequency overrides are not substituted
    for jurisdictional licensing checks).
*   Persistent user accounts, cloud databases, telemetry uploads, or storage of
    personal operator data.

--------------------------------------------------------------------------------

## 4. Technical Architecture

### 4.1 Component Interaction Flow

```text
+-------------------------------------------------------------------------+
|                        End User / Operator                              |
|  (Natural-language prompt, JSON config, or CLI flags + optional .s1p)   |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|              Agent Harness (Gemini Enterprise / Antigravity)            |
|  1. Discovers SKILL.md via YAML frontmatter (name, description).        |
|  2. Loads SKILL.md instructions (and references/*.md on demand).        |
|  3. Translates user intent into validated CLI invocation.               |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|                    scripts/antenna_designer.py (CLI)                    |
|  - Parses args / env vars / optional JSON request file                  |
|  - Resolves all paths relative to project root                          |
|  - Validates bounds & emits structured logs (stderr) and exit codes     |
+--------+---------------------------+----------------------------+-------+
         |                           |                            |
         v                           v                            v
+-------------------+   +-------------------------+   +-------------------+
| antenna_catalog.py|   |      em_physics.py      |   |    exporters.py   |
| reads:            |   | - Si/Ci mutual Z-matrix |   | - NEC-2 (.nec)    |
| assets/           |   | - Fresnel ground model  |   | - Touchstone .s1p |
|  catalog.json     |   | - 9 antenna topologies  |   | - .s1p parser     |
|  input_schema.json|   | - 3D pattern & slices   |   | - JSON report     |
|                   |   | - Sweep / Smith / match |   |                   |
|                   |   | - Power / OET-65 / rays |   |                   |
+-------------------+   +------------+------------+   +---------+---------+
                                     |                          |
                                     +------------+-------------+
                                                  |
                                                  v
+-------------------------------------------------------------------------+
|                     scripts/dashboard_builder.py                        |
|  - Calls theme_detect.py (macOS / Windows / Linux OS theme fallback)    |
|  - Reads assets/dashboard_template.html + assets/ui/{styles.css,        |
|    renderer3d.js, charts2d.js, app.js}                                  |
|  - Inlines CSS, JS, empirical simulation bundle, provenance, and        |
|    optional comparison/library presets with JSON-safe HTML escaping     |
+--------------------+-------------------------------------+--------------+
                     |                                     |
                     v                                     v
+------------------------------------+  +---------------------------------+
|   Standalone Output: dashboard.html|  | Optional: serve_dashboard.py    |
|   - Opens offline via file://      |  | - Serves dashboard.html over    |
|   - WebGL1 + Canvas 2D 3D fallback |  |   localhost HTTP                |
|   - 2D interactive canvas charts   |  | - GET /events (SSE live stream) |
|   - Light / Dark / System switcher |  | - POST /api/simulate (recompute)|
|   - Client-side .nec/.s1p/JSON     |  | - POST /api/height-sweep        |
|     download buttons               |  | - /api/designs CRUD & /health   |
+------------------------------------+  +---------------------------------+
```

### 4.2 Repository Layout

```text
antenna-designer-skill/
|-- DESIGN.md                        # Universal dashboard visual and theme spec
|-- SKILL.md                         # Skill metadata and agent orchestration flow
|-- README.md                        # Overview, setup, CLI usage, harness guide
|-- requirements.txt                 # Python package dependencies
|-- documents/
|   `-- prd.md                       # This Product Requirement Document
|-- assets/
|   |-- catalog.json                 # Declarative antennas, bands, grounds, feedlines
|   |-- design_schema.json           # JSON Schema for shareable designs and bundles
|   |-- designs/
|   |   `-- predefined/*.json        # 74 read-only reference designs (10m-160m)
|   |-- input_schema.json            # JSON Schema for design input payloads
|   |-- output_schema.json           # JSON Schema for simulation result bundles
|   |-- dashboard_template.html      # HTML5 shell with injection markers
|   |-- ui/
|   |   |-- styles.css               # Theme tokens, typography, flat bento layout
|   |   |-- renderer3d.js            # WebGL1 + Canvas 2D software 3D engine
|   |   |-- charts2d.js              # Interactive 2D polar, Smith, sweep, ray, heatmap
|   |   `-- app.js                   # State, theme switcher, SSE, controls, exports
|   `-- samples/
|       |-- dipole_40m_100w.json
|       |-- nvis_80m_emcomm.json
|       |-- yagi_20m_3el_dx.json
|       |-- efhw_40m_1500w.json
|       |-- vertical_20m_qrp.json
|       `-- synthetic_dipole_40m.s1p
|-- references/
|   |-- antenna_theory.md            # Electromagnetic equations and modeling limits
|   |-- visualization_guide.md       # Modern modeling conventions and chart reading
|   `-- regulatory_safety.md         # FCC Part 97 and OET-65 reference tables
|-- designs/
|   `-- .gitkeep                     # User-created custom designs (<id>.json, un-ignored)
|-- scripts/
|   |-- __init__.py
|   |-- antenna_catalog.py
|   |-- design_store.py              # Validated local JSON CRUD & import/export
|   |-- em_physics.py
|   |-- exporters.py
|   |-- theme_detect.py
|   |-- dashboard_builder.py
|   |-- antenna_designer.py
|   `-- serve_dashboard.py
`-- tests/
    |-- __init__.py
    |-- conftest.py
    |-- test_physics.py
    |-- test_validation_and_io.py
    |-- test_design_store.py
    |-- test_dashboard.py
    |-- test_cli_system.py
    `-- test_compliance.py
```

--------------------------------------------------------------------------------

## 5. Functional Requirements

### 5.1 Data Inputs and Validation Rules

Inputs may be passed via CLI flags, a JSON configuration file (`--config`), or
environment variables prefixed with `ANTENNA_DESIGNER_`. Precedence order is:
explicit CLI flag > JSON configuration file > environment variable > catalog
default.

| Parameter                | Type   | Default           | Validation Rule          |
| ------------------------ | ------ | ----------------- | ------------------------ |
| `antenna_type`           | string | `dipole`          | Must match an ID in      |
:                          :        :                   : `assets/catalog.json`    :
:                          :        :                   : (`dipole`, `inverted_v`, :
:                          :        :                   : `vertical`, `efhw`,      :
:                          :        :                   : `nvis`, `yagi`, `ocfd`,  :
:                          :        :                   : `delta_loop`,            :
:                          :        :                   : `linked_wire`).          :
| `band`                   | string | `40m`             | Must match a band ID in  |
:                          :        :                   : `assets/catalog.json`    :
:                          :        :                   : (`160m` through `70cm`). :
| `frequency_mhz`          | float  | Band center       | Must be strictly         |
:                          :        :                   : positive and within      :
:                          :        :                   : `[0.5 * band.min_mhz,    :
:                          :        :                   : 2.0 * band.max_mhz]`. If :
:                          :        :                   : outside `[band.min_mhz,  :
:                          :        :                   : band.max_mhz]`, emit a   :
:                          :        :                   : `warning` advisory       :
:                          :        :                   : (out-of-band).           :
| `height_m`               | float  | Antenna/mode      | Must be `>= 0.1` and `<= |
:                          :        : default           : 300.0` meters (except    :
:                          :        :                   : `free_space`, where      :
:                          :        :                   : height is recorded as    :
:                          :        :                   : informational, and       :
:                          :        :                   : `vertical`               :
:                          :        :                   : ground-mounted where `>= :
:                          :        :                   : 0.0` is permitted).      :
:                          :        :                   : Optional `--height-ft`   :
:                          :        :                   : converts by `0.3048`.    :
| `power_watts`            | float  | `100.0`           | Must be `> 0.0` and `<=  |
:                          :        :                   : 1500.0`. If exceeding    :
:                          :        :                   : the band's FCC Part 97   :
:                          :        :                   : limit (e.g., `200 W` on  :
:                          :        :                   : 30m, `100 W ERP` on      :
:                          :        :                   : 60m), emit a `warning`   :
:                          :        :                   : advisory unless          :
:                          :        :                   : `--strict-regulatory` is :
:                          :        :                   : set (which rejects with  :
:                          :        :                   : exit code `2`).          :
| `mode`                   | string | `SSB`             | Must be one of `SSB`,    |
:                          :        :                   : `CW`, `FT8`, `RTTY`,     :
:                          :        :                   : `FM`, `AM`.              :
| `ground_type`            | string | `average`         | Must match a preset ID   |
:                          :        :                   : (`free_space`,           :
:                          :        :                   : `perfect`, `salt_water`, :
:                          :        :                   : `very_good`, `good`,     :
:                          :        :                   : `average`, `poor`,       :
:                          :        :                   : `very_poor`).            :
| `propagation_mode`       | string | `general`         | Must match one of        |
:                          :        :                   : `general`, `nvis`, `dx`, :
:                          :        :                   : `regional`, `local_los`. :
| `feedline_type`          | string | `LMR-400`         | Must match a feedline ID |
:                          :        :                   : in                       :
:                          :        :                   : `assets/catalog.json`.   :
| `feedline_length_m`      | float  | `20.0`            | Must be `>= 0.0` and `<= |
:                          :        :                   : 500.0` meters.           :
| `wire_gauge`             | string | `AWG_14`          | Must match a conductor   |
:                          :        :                   : ID in                    :
:                          :        :                   : `assets/catalog.json`.   :
| `azimuth_deg`            | float  | `0.0`             | Normalized modulo        |
:                          :        :                   : `360.0` into `[0.0,      :
:                          :        :                   : 360.0)`.                 :
| `yagi_elements`          | int    | `3`               | Integer in `[2, 8]`;     |
:                          :        :                   : applied only when        :
:                          :        :                   : `antenna_type == "yagi"` :
:                          :        :                   : (without                 :
:                          :        :                   : `yagi_custom_elements`). :
| `yagi_match_ratio`       | string | `1:2`             | One of `auto`, `1:1`,    |
:                          :        :                   : `1\:2`, `1\:3`, `1\:4`,  :
:                          :        :                   : `2\:1`, `4\:1`; `auto`   :
:                          :        :                   : selects the ratio        :
:                          :        :                   : closest to               :
:                          :        :                   : `system_z0_ohm`.         :
| `yagi_custom_elements`   | array  | None              | Optional 2 to 12 element |
:                          :        :                   : objects (`name`, `role`, :
:                          :        :                   : `length_m`,              :
:                          :        :                   : `position_m`,            :
:                          :        :                   : `diameter_mm`,           :
:                          :        :                   : `feed_amp`,              :
:                          :        :                   : `feed_phase_deg`); 1 to  :
:                          :        :                   : 6 active driven elements :
:                          :        :                   : (`feed_amp > 0`);        :
:                          :        :                   : minimum `0.02 m` boom    :
:                          :        :                   : separation.              :
| `linked_feed_mode`       | string | `end_fed`         | `end_fed` (49:1 unun, 1  |
:                          :        :                   : insulator/tail) or       :
:                          :        :                   : `center_fed` (1\:1       :
:                          :        :                   : balun, 2                 :
:                          :        :                   : insulators/tails).       :
| `linked_total_length_m`  | float  | Auto (`20.2` m if | Optional overall         |
:                          :        : `<= 20.2`)        : installed wire length in :
:                          :        :                   : `[1.0, 160.0]` meters    :
:                          :        :                   : (remains fixed as tap    :
:                          :        :                   : moves).                  :
| `linked_active_length_m` | float  | Auto (half-wave)  | Optional active          |
:                          :        :                   : radiating wire length in :
:                          :        :                   : `[0.5, 160.0]` meters;   :
:                          :        :                   : must satisfy `<=         :
:                          :        :                   : linked_total_length_m`.  :
| `linked_insulator_gap_m` | float  | `0.025`           | Non-conductive plastic   |
:                          :        :                   : insulator length in      :
:                          :        :                   : `[0.005, 0.25]` meters.  :
| `linked_tap_positions_m` | array  | None              | Optional strictly        |
:                          :        :                   : ascending list of up to  :
:                          :        :                   : 12 preset tap positions  :
:                          :        :                   : (`0.5` to `160.0` m,     :
:                          :        :                   : each `<=                 :
:                          :        :                   : linked_total_length_m`). :
| `radial_count`           | int    | `16`              | Integer in `[1, 120]`;   |
:                          :        :                   : applied only when        :
:                          :        :                   : `antenna_type ==         :
:                          :        :                   : "vertical"`.             :
| `apex_angle_deg`         | float  | `120.0`           | Float in `[60.0,         |
:                          :        :                   : 175.0]`; applied only    :
:                          :        :                   : when `antenna_type ==    :
:                          :        :                   : "inverted_v"`.           :
| `nvis_reflector`         | bool   | `false`           | Optional passive ground  |
:                          :        :                   : reflector wire; applied  :
:                          :        :                   : only when                :
:                          :        :                   : `antenna_type ==         :
:                          :        :                   : "nvis"`.                 :
| `loop_orientation`       | string | `horizontal`      | `horizontal` or          |
:                          :        :                   : `vertical`; applied only :
:                          :        :                   : when `antenna_type ==    :
:                          :        :                   : "delta_loop"`.           :
| `velocity_factor`        | float  | `0.95`            | Float in `[0.50, 1.00]`; |
:                          :        :                   : scales physical resonant :
:                          :        :                   : wire length.             :
| `system_z0_ohm`          | float  | `50.0`            | Float in `[10.0,         |
:                          :        :                   : 600.0]`; reference       :
:                          :        :                   : impedance for VSWR and   :
:                          :        :                   : Smith chart.             :
| `sweep_points`           | int    | `101`             | Odd or even integer in   |
:                          :        :                   : `[21, 401]`.             :
| `grid_step_deg`          | int    | `5`               | Integer divisor of `90`  |
:                          :        :                   : in `{3, 5, 6, 10}`.      :
| `station_label`          | string | `SYNTH-DESIGN-01` | Synthetic non-PII        |
:                          :        :                   : alphanumeric label (1 to :
:                          :        :                   : 64 chars matching        :
:                          :        :                   : `[A-Za-z0-9 _.-]+`).     :
| `s1p_path`               | path   | None              | Optional existing        |
:                          :        :                   : Touchstone v1.0 `.s1p`   :
:                          :        :                   : file, max size 5 MB,     :
:                          :        :                   : parsed with strict       :
:                          :        :                   : syntax checks.           :

### 5.2 Processing Stages

1.  **Ingress and Schema Validation**: Resolve project root dynamically from
    `__file__`, load `assets/catalog.json`, merge configuration sources, and
    validate all fields before any numerical computation.
2.  **Geometry Synthesis**: Compute physical wire segment endpoints
    `(x1, y1, z1)` to `(x2, y2, z2)` in meters and feet, feedpoint coordinates,
    matching transformer/balun ratio, ground radials (for verticals), parasitic
    element spacing (for Yagi-Uda), and optional NVIS ground reflector.
3.  **Impedance and Mutual-Coupling Solver**:
    *   Evaluate sine and cosine integrals (`Si`, `Ci`) using high-accuracy
        polynomial/asymptotic approximations implemented in NumPy/Python.
    *   Compute self-impedance and mutual impedance `Z12(d)` via the induced-EMF
        method for dipoles, ground images (weighted by Fresnel reflection
        coefficient), and Yagi-Uda arrays (`I = Z^-1 V`).
    *   Add conductor skin-effect ohmic resistance, radial/ground-screen loss
        resistance (verticals), near-ground proximity loss resistance, and
        transformer insertion loss (EFHW 49:1, OCFD 4:1, delta loop 2:1).
4.  **3D Far-Field Radiation Pattern**:
    *   Evaluate horizontal and vertical polarized electric-field components
        over the `(elevation, azimuth)` spherical grid (`0` to `90` deg over
        ground; `-90` to `90` deg in free space; `0` to `360` deg azimuth).
    *   Apply complex Fresnel reflection coefficients (`Gamma_H`, `Gamma_V`)
        with exact complex permittivity
        `eps_c = eps_r - j * 17975.1036 * sigma / f_MHz`.
    *   Scale absolute gain (dBi and dBd) by exact radiation efficiency,
        impedance scaling, and free-space/hemispherical normalization.
    *   Extract peak gain, peak takeoff angle, peak azimuth, 2D azimuth slice at
        peak elevation, 2D elevation slice at peak azimuth, -3 dB beamwidths
        (E-plane/azimuth and H-plane/elevation), front-to-back ratio,
        front-to-side ratio, and propagation-window energy capture percentage.
5.  **Frequency Sweep, Smith Chart, and Matching**:
    *   Sweep across the band (plus 10% span margin on each side) to compute
        `R(f)`, `X(f)`, complex `Gamma(f)`, VSWR, return loss (dB), and
        input-of-feedline VSWR.
    *   Compute 2:1 and 3:1 SWR bandwidths (kHz and percent) and estimated
        resonant frequency.
    *   Synthesize low-pass and high-pass L-network matching components (`L` in
        microhenries, `C` in picofarads, loaded `Q`) at the design frequency.
6.  **Power, Standing-Wave, and RF Safety Analysis**:
    *   Compute PEP and average transmit power from `power_watts` and emission
        mode duty cycle.
    *   Compute feedline matched attenuation, exact SWR mismatch loss,
        transformer loss, antenna radiation loss, net radiated power, reflected
        power, and EIRP (watts and dBW).
    *   Sample 61-point sinusoidal current `|I(x)|` (amperes) and voltage
        `|V(x)|` (peak volts) profiles along the primary driven radiator,
        flagging peak voltages above 1500 V.
    *   Compute FCC OET Bulletin 65 MPE limits and safe separation distances
        (controlled 6-minute and uncontrolled 30-minute, both conservative 1.6x
        ground-reflection factor and free-space reference).
7.  **Ionospheric Skip-Distance and Harmonics**:
    *   Trace curved-Earth geometry (effective Earth radius `6371 km`) across E
        (110 km), F1 (210 km), and F2 (300 km) virtual layers to compute
        single-hop and double-hop distances (km and statute miles) and skip-zone
        boundaries weighted by elevation gain.
    *   Evaluate harmonic resonances (`n = 1..5`) for supported wire antennas
        against amateur bands.
8.  **Diagnostics and Provenance**:
    *   Produce structured diagnostic records (`nominal`, `warning`, `error`)
        with machine-readable codes and actionable engineering guidance.
    *   Attach provenance metadata (engine version, UTC ISO-8601 timestamp,
        solver description, resolved parameters, ground constants, catalog
        version, and OS theme fallback).
9.  **Export and Dashboard Assembly**:
    *   Optionally emit JSON (`--json-out`), NEC-2 (`--export-nec`), and
        Touchstone (`--export-s1p`).
    *   Inline CSS, JS, and the safely escaped JSON payload (plus optional
        `--compare` simulation and `--bundle-library` presets) into
        `dashboard.html` (default output path).

### 5.3 Interactive Dashboard Visualization Requirements

All dashboard views conform to `DESIGN.md`, use a pinned header/dropdown/KPI bar
above 6 analysis tabs (`3D Pattern`, `2D Polar and Height`, `Impedance and SWR`,
`Geometry and Power`, `Propagation`, `Library and Exports`) without redundant
anchor links or an offline status pill, and expose `Zoom In`, `Zoom Out`,
`Reset`, and `Auto-Rotate` controls (plus pointer/wheel interaction and live
hover inspection) on all 11 diagrams:

| Panel                   | View Type               | Key Details and          |
:                         :                         : Interactions             :
| ----------------------- | ----------------------- | ------------------------ |
| 3D Radiation Pattern    | WebGL1 + Canvas 2D      | Shaded/wireframe gain    |
:                         : fallback                : surface, ARRL-log or     :
:                         :                         : linear scale, Total/H/V  :
:                         :                         : polarization, wire       :
:                         :                         : geometry and ground      :
:                         :                         : plane overlay,           :
:                         :                         : azimuth/elevation slice  :
:                         :                         : rings, comparison        :
:                         :                         : overlay, orbit drag,     :
:                         :                         : camera presets (`Iso`,   :
:                         :                         : `Top`, `Side`, `Front`). :
| 2D Azimuth Polar        | Canvas 2D               | Horizontal cut with      |
:                         :                         : adjustable elevation     :
:                         :                         : slider, -3 dB beamwidth  :
:                         :                         : sector, F/B and F/S      :
:                         :                         : indicators, H/V toggle,  :
:                         :                         : ARRL-log/linear scale,   :
:                         :                         : comparison curve.        :
| 2D Elevation Polar      | Canvas 2D               | Vertical cut with        |
:                         :                         : adjustable azimuth       :
:                         :                         : slider, propagation      :
:                         :                         : target elevation band    :
:                         :                         : overlay, takeoff ray, -3 :
:                         :                         : dB arc, H/V toggle,      :
:                         :                         : comparison curve.        :
| Smith Chart             | Canvas 2D               | Constant `r` and `x`     |
:                         :                         : circles, optional        :
:                         :                         : admittance grid,         :
:                         :                         : 1.5/2.0/3.0 VSWR         :
:                         :                         : circles, frequency       :
:                         :                         : locus, band-edge and     :
:                         :                         : resonance markers,       :
:                         :                         : optional `.s1p` overlay. :
| VSWR and Return Loss    | Canvas 2D               | Dual-axis frequency      |
:                         :                         : sweep, threshold lines,  :
:                         :                         : band shading,            :
:                         :                         : feedline-input vs.       :
:                         :                         : feedpoint toggle,        :
:                         :                         : optional `.s1p` overlay, :
:                         :                         : synchronized hover/sweep :
:                         :                         : cursor.                  :
| Complex Impedance       | Canvas 2D               | `R(f)` and `X(f)`        |
:                         :                         : curves, `50 ohm` and `0  :
:                         :                         : ohm` reference lines,    :
:                         :                         : optional `.s1p` overlay, :
:                         :                         : synchronized hover/sweep :
:                         :                         : cursor.                  :
| Height and NVIS Pattern | Canvas 2D + slider      | Takeoff angle (Amber),   |
: Explorer                :                         : NVIS capture %           :
:                         :                         : (Emerald), and F/S ratio :
:                         :                         : dB (Teal) across `0.10`  :
:                         :                         : to `1.00` wavelengths    :
:                         :                         : with shaded `<= 0.25     :
:                         :                         : lambda` NVIS zone,       :
:                         :                         : pattern-shape badge      :
:                         :                         : (`Omnidirectional        :
:                         :                         : (NVIS)` vs.              :
:                         :                         : `Bidirectional           :
:                         :                         : (Figure-8)`),            :
:                         :                         : click/slider snapshot    :
:                         :                         : morphing, and live       :
:                         :                         : exact-height recompute.  :
| 3D Wire Geometry        | Canvas 2D 3D projection | Scaled physical wires,   |
:                         :                         : feedpoint markers (all   :
:                         :                         : active driven ports),    :
:                         :                         : mast, radials, parasitic :
:                         :                         : elements, plastic        :
:                         :                         : insulator markers        :
:                         :                         : (`INS`), dashed inactive :
:                         :                         : tails, current-amplitude :
:                         :                         : color envelope,          :
:                         :                         : dimension annotations.   :
| Current and Voltage     | Canvas 2D               | `                        |
: Profile                 :                         :                          :
| Azimuth x Elevation     | Canvas 2D               | 360 deg x hemisphere (or |
: Heatmap                 :                         : full sphere) gain map    :
:                         :                         : using Teal-Indigo-Rose   :
:                         :                         : palette, peak marker,    :
:                         :                         : click-to-sync 2D slice   :
:                         :                         : sliders.                 :
| Skywave Skip Profile    | Canvas 2D               | Curved-Earth diagram     |
:                         :                         : with E/F1/F2 layers,     :
:                         :                         : gain-weighted ray fan,   :
:                         :                         : skip zone and hop        :
:                         :                         : markers in km/mi.        :
| Engineering Tables      | Tabular HTML (`IBM Plex | Cut-list dimensions,     |
:                         : Mono`)                  : linked-wire segment      :
:                         :                         : cut-list, interactive    :
:                         :                         : 2-12 element Yagi        :
:                         :                         : builder and active port  :
:                         :                         : table, power/loss        :
:                         :                         : budget, L-network match  :
:                         :                         : candidates, multi-band   :
:                         :                         : harmonics, diagnostics,  :
:                         :                         : filtered antenna library :
:                         :                         : table,                   :
:                         :                         : `.nec`/`.s1p`/JSON       :
:                         :                         : exports, provenance.     :

--------------------------------------------------------------------------------

## 6. Non-Functional Requirements

| Category      | Requirement                              | Verification Method          |
| ------------- | ---------------------------------------- | ---------------------------- |
| Performance   | Single antenna simulation (5 deg grid,   | Measured in automated pytest |
: Latency       : 101 sweep points) completes in under     : performance assertion        :
:               : `0.5 s` on standard desktop CPU. Live    : (`test_cli_system.py`).      :
:               : server (`serve_dashboard.py`) starts in  :                              :
:               : under `0.5 s` via lazy on-demand         :                              :
:               : caching. `--bundle-scope band` builds in :                              :
:               : under `2.5 s`; compact `--bundle-scope   :                              :
:               : all` (74 designs) builds in under `6.0   :                              :
:               : s`.                                      :                              :
| Offline and   | Generated `dashboard.html` renders       | Verified in                  |
: Sandbox       : completely offline via `file\://` with   : `test_dashboard.py` (no      :
: Portability   : zero required external scripts,          : external `<script src>` or   :
:               : stylesheets, or network calls. Google    : external `<link              :
:               : Fonts links, if present, must degrade    : rel="stylesheet">`).         :
:               : cleanly to system font stacks without    :                              :
:               : blocking render; better, rely on local   :                              :
:               : system stacks and zero blocking external :                              :
:               : network dependencies.                    :                              :
| WebGL         | 3D radiation pattern viewer falls back   | Verified in `renderer3d.js`  |
: Resilience    : automatically to the Canvas 2D software  : structure and                :
:               : projection renderer when WebGL context   : `test_dashboard.py`.         :
:               : creation fails or when toggled by the    :                              :
:               : user.                                    :                              :
| Security and  | JSON embedded into `<script>` tags       | Verified in                  |
: Injection     : escapes `<`, `>`, `&`, `\u2028`, and     : `test_dashboard.py` and      :
: Safety        : `\u2029` to prevent script breakout /    : `test_validation_and_io.py`. :
:               : XSS. File writes resolve explicit paths  :                              :
:               : without executing shell commands on user :                              :
:               : input. HTTP server binds strictly to     :                              :
:               : `127.0.0.1` by default, rejects path     :                              :
:               : traversal, and caps request body size at :                              :
:               : `64 KB`.                                 :                              :
| Data Privacy  | Zero Protected Health Information (PHI)  | Verified in                  |
: and HCLS      : or Personally Identifiable Information   : `test_compliance.py`.        :
: Compliance    : (PII) is collected, processed, or        :                              :
:               : stored. All bundled samples, fixtures,   :                              :
:               : and default labels are 100% synthetic    :                              :
:               : (no real callsigns, names, addresses,    :                              :
:               : coordinates, or emails).                 :                              :
| Portability   | Zero hardcoded absolute user or machine  | Verified in                  |
: (No Hardcoded : paths anywhere in source, templates,     : `test_compliance.py`.        :
: Paths)        : scripts, or docs. All asset lookups      :                              :
:               : anchor to                                :                              :
:               : `Path(__file__).resolve().parent.parent` :                              :
:               : or explicit CLI/env parameters.          :                              :
| Extensibility | Adding a new antenna band, ground type,  | Architecture inspection and  |
:               : feedline, or conductor requires editing  : unit tests.                  :
:               : only `assets/catalog.json` (no code      :                              :
:               : changes). Adding a new antenna topology  :                              :
:               : requires registering metadata in         :                              :
:               : `assets/catalog.json` and adding a       :                              :
:               : builder function in                      :                              :
:               : `scripts/em_physics.py`.                 :                              :
| Visual and    | Strict compliance with `DESIGN.md`       | Verified in                  |
: Theme         : tokens for Light and Dark modes,         : `test_dashboard.py`.         :
: Compliance    : three-icon theme selector                :                              :
:               : (`#theme-btn-light`, `#theme-btn-dark`,  :                              :
:               : `#theme-btn-system`), `localStorage`     :                              :
:               : persistence, `matchMedia` listener, and  :                              :
:               : host OS fallback (`theme_detect.py`).    :                              :
| Documentation | Zero icons, emojis, or pictorial         | Verified in                  |
: Hygiene       : characters in documentation, code        : `test_compliance.py`.        :
:               : comments, or CLI output. Zero            :                              :
:               : internal-domain URLs or shortlinks.      :                              :

--------------------------------------------------------------------------------

## 7. Error Handling and Edge Cases Matrix

| Scenario                  | Detection Point        | System Behavior                | Exit Code       |
| ------------------------- | ---------------------- | ------------------------------ | --------------- |
| Unknown antenna type,     | `antenna_designer.py`  | Log descriptive error listing  | `2`             |
: band, ground, feedline,   : / `antenna_catalog.py` : valid identifiers to stderr;   :                 :
: wire gauge, or mode       :                        : write no partial output files. :                 :
| Invalid numeric parameter | Input validator in     | Raise `ValidationError`, print | `2`             |
: (negative height,         : `antenna_designer.py`  : concise field-level error      :                 :
: `power_watts <= 0`,       :                        : message to stderr, abort       :                 :
: `power_watts > 1500`,     :                        : cleanly.                       :                 :
: `NaN`/`Inf`, invalid      :                        :                                :                 :
: `grid_step_deg`,          :                        :                                :                 :
: out-of-range              :                        :                                :                 :
: `yagi_elements`)          :                        :                                :                 :
| Missing JSON `--config`   | CLI file loader        | Log missing path error to      | `2`             |
: file or missing `--s1p`   :                        : stderr and exit cleanly        :                 :
: file                      :                        : without traceback.             :                 :
| Corrupted JSON config     | CLI JSON parser        | Log parse error with           | `2`             |
: (syntax error or          :                        : line/column to stderr and exit :                 :
: non-object root)          :                        : cleanly.                       :                 :
| Unknown JSON config keys  | Input validator        | Reject with `ValidationError`  | `2`             |
:                           :                        : listing unrecognized fields    :                 :
:                           :                        : (fail closed; prevent silent   :                 :
:                           :                        : typos).                        :                 :
| Power exceeds band        | Regulatory validator   | Default: proceed and emit a    | `0` (default) / |
: statutory limit (e.g.,    :                        : prominent `warning` diagnostic : `2` (strict)    :
: 500 W on 30m, 1500 W on   :                        : in output and dashboard. With  :                 :
: 60m)                      :                        : `--strict-regulatory`\: reject :                 :
:                           :                        : with error.                    :                 :
| Frequency outside chosen  | Input validator        | Proceed and emit `warning`     | `0`             |
: band edges (within 0.5x   :                        : diagnostic flagging            :                 :
: to 2.0x)                  :                        : out-of-band transmit           :                 :
:                           :                        : operation.                     :                 :
| Frequency wildly outside  | Input validator        | Reject with `ValidationError`  | `2`             |
: chosen band (`< 0.5x` or  :                        : instructing user to choose the :                 :
: `> 2.0x`)                 :                        : matching band.                 :                 :
| NVIS mode selected on     | Diagnostic engine      | Proceed and emit `warning`     | `0`             |
: frequency above `10.0     :                        : noting that normal F2 critical :                 :
: MHz`                      :                        : frequency rarely supports NVIS :                 :
:                           :                        : above 10 MHz.                  :                 :
| Extremely low horizontal  | Diagnostic engine      | Proceed, clamp near-ground     | `0`             |
: antenna (`height < 0.05 * :                        : numerical distance to prevent  :                 :
: lambda`)                  :                        : division by zero, and emit     :                 :
:                           :                        : `warning` about severe ground  :                 :
:                           :                        : loss and detuning.             :                 :
| High peak wire voltage    | Power/safety analyzer  | Proceed and emit `warning` (or | `0`             |
: (`> 1500 V`, e.g., EFHW   :                        : `error` severity above `5000   :                 :
: at 100 W+)                :                        : V`) recommending high-voltage  :                 :
:                           :                        : end insulators, choke balun,   :                 :
:                           :                        : and adequate toroid thermal    :                 :
:                           :                        : rating.                        :                 :
| Very small radial count   | Diagnostic engine      | Proceed with increased         | `0`             |
: on ground-mounted         :                        : ground-loss resistance and     :                 :
: vertical (`< 8`)          :                        : emit `warning` noting          :                 :
:                           :                        : efficiency penalty.            :                 :
| Malformed or empty        | `exporters.py`         | Raise `DataFormatError`,       | `3`             |
: Touchstone `.s1p` file,   : `parse_s1p`            : report line number/reason,     :                 :
: or file > 5 MB            :                        : exit cleanly without producing :                 :
:                           :                        : corrupted overlay.             :                 :
| Unwritable output         | Output writer          | Automatically create missing   | `4`             |
: directory or missing      :                        : parent directories; if         :                 :
: parent directory          :                        : permission denied or OS error, :                 :
:                           :                        : log clear error and exit       :                 :
:                           :                        : without partial artifacts.     :                 :
| Missing or corrupted      | `antenna_catalog.py` / | Fail closed with descriptive   | `5`             |
: `assets/catalog.json` or  : `dashboard_builder.py` : asset-integrity error.         :                 :
: template asset            :                        :                                :                 :
| Duplicate or hostile HTML | Input validator +      | Rejected by strict label regex | `2`             |
: characters in             : `dashboard_builder.py` : at ingress; additionally       :                 :
: `station_label`           :                        : JSON-HTML-escaped (`\u003c`,   :                 :
:                           :                        : `\u003e`, `\u0026`) and        :                 :
:                           :                        : rendered via `textContent` in  :                 :
:                           :                        : DOM.                           :                 :
| Headless/restricted OS    | `theme_detect.py`      | Catch `FileNotFoundError`,     | `0`             |
: where theme command is    :                        : `OSError`, `TimeoutError`, and :                 :
: unavailable               :                        : fallback safely to `"light"`.  :                 :
| WebGL unavailable or      | `renderer3d.js`        | Automatically initialize       | N/A (client)    |
: context lost in browser   :                        : Canvas 2D software 3D renderer :                 :
:                           :                        : and update renderer mode       :                 :
:                           :                        : indicator.                     :                 :
| Live SSE server           | `app.js`               | Detect `file://` or failed     | N/A (client)    |
: unreachable while viewing :                        : `EventSource`, remain in       :                 :
: static `dashboard.html`   :                        : standalone offline mode with   :                 :
:                           :                        : zero blocking alerts, and keep :                 :
:                           :                        : all local controls functional. :                 :
| Custom design file `id`   | `design_store.py`      | Raises `DataFormatError`       | `3` / `500`     |
: != filename stem or       :                        : naming the offending file so   :                 :
: reuses predefined `id`    :                        : typos or manual `cp`           :                 :
:                           :                        : collisions fail closed.        :                 :
| Attempt to                | `design_store.py` /    | Raises `DesignReadOnlyError`   | `2` / `403`     |
: overwrite/delete          : `serve_dashboard.py`   : (CLI exit `2`, HTTP `403`);    :                 :
: predefined design         :                        : instructs user to duplicate    :                 :
:                           :                        : into a new custom ID.          :                 :
| Duplicate custom design   | `design_store.py` /    | Slug regex                     | `2` / `400` /   |
: ID or path-traversal ID   : `serve_dashboard.py`   : `^[a-z0-9][a-z0-9-]{0,62}$`    : `409`           :
:                           :                        : rejects traversal/invalid IDs  :                 :
:                           :                        : (`400` / exit `2`); duplicate  :                 :
:                           :                        : create raises                  :                 :
:                           :                        : `DesignConflictError` (`409` / :                 :
:                           :                        : exit `2`).                     :                 :
| `linked_active_length_m > | `antenna_catalog.py`   | Reject with `ValidationError`  | `2` / `400`     |
: linked_total_length_m` or : validator              : so active radiating length     :                 :
: non-ascending             :                        : never exceeds fixed overall    :                 :
: `linked_tap_positions_m`  :                        : wire length.                   :                 :
| Overlapping Yagi elements | `antenna_catalog.py`   | Reject with `ValidationError`  | `2` / `400`     |
: (`< 0.02 m` separation),  : validator              : using                          :                 :
: `0` or `> 6` active       :                        : `np.diff(np.sort(positions))`. :                 :
: driven elements           :                        :                                :                 :
| Singular Yagi             | `em_physics.py`        | Catch `LinAlgError` and raise  | `2` / `400`     |
: mutual-impedance matrix   : `np.linalg.solve`      : `ValidationError` instructing  :                 :
: (`np.linalg.LinAlgError`) :                        : user to adjust lengths or      :                 :
:                           :                        : spacing.                       :                 :
| Close Yagi spacing (`<    | `em_physics.py` Yagi   | Proceed and emit `warning`     | `0`             |
: 0.02 lambda`) or negative : solver                 : diagnostic                     :                 :
: active port resistance    :                        : (`YAGI_CLOSE_SPACING` or       :                 :
: (`R < 0`)                 :                        : `YAGI_NEG_ACTIVE_R`) advising  :                 :
:                           :                        : NEC-2 check or phase/spacing   :                 :
:                           :                        : adjustment.                    :                 :
| Division by zero in       | Gamma                  | -> 1`), or L-network (`R ==    | `em_physics.py` |
: `Si/Ci`, SWR (`           :                        : Z0`)                           :                 :

--------------------------------------------------------------------------------

## 8. Acceptance Criteria

1.  Every directory and file defined in Section 4.2 exists and conforms to
    repository conventions.
2.  Running `pytest` from the project root executes unit, integration, smoke,
    system, and compliance tests on 100% synthetic data and exits with status
    `0`.
3.  Running `python3 scripts/antenna_designer.py --config
    assets/samples/dipole_40m_100w.json --bundle-library --output
    dashboard.html` exits with status `0` and produces a self-contained
    `dashboard.html` displaying accurate empirical data.
4.  All nine base antenna types (including `linked_wire` and multi-driven custom
    Yagis), 74 predefined designs across 10m through 160m, and five propagation
    modes produce physically consistent outputs verified against canonical ARRL
    Antenna Book benchmarks (including free-space dipole `73.1 ohm` /
    `2.15 dBi`, half-wave-high dipole `~30 deg` takeoff angle vs. low-height
    NVIS zenith peak at `90 deg`, quarter-wave vertical `~36.5 ohm` over perfect
    ground, EFHW `49:1` matching and harmonic resonances, and Yagi-Uda forward
    gain and front-to-back ratio scaling with element count).
5.  All 3D and 2D diagrams provide working `Zoom In`, `Zoom Out`, `Reset`, and
    `Auto-Rotate` controls plus pointer/wheel interaction.
6.  The dashboard passes every item in the `DESIGN.md` Section 6 verification
    checklist.
