# Antenna Designer Agent Skill

## 1. Overview

The Antenna Designer Agent Skill is a standalone, standardized Agent Skill
(compatible with the Gemini Enterprise Agent Platform, Antigravity, and other
SKILL-compliant harnesses) that models amateur radio antennas and generates an
interactive 3D and 2D engineering dashboard (`dashboard.html`) together with
NEC-2 (`.nec`), Touchstone (`.s1p`), and JSON exports.

![Antenna Designer dashboard showing the 40m half-wave dipole 3D radiation pattern, KPI cards, and compliance diagnostics](assets/images/dashboard-preview.png)

Built for Amateur Extra class technical depth while remaining accessible through
plain-language prompts, the skill lets operators evaluate candidate designs
before cutting wire or raising a mast:

*   **Base Antenna Library (9 Topologies):** Half-wave horizontal dipole,
    inverted-V dipole, quarter-wave vertical monopole, end-fed half-wave (EFHW
    49:1), NVIS low horizontal dipole (with optional passive ground reflector),
    Yagi-Uda beam (2 to 8 template elements, or 2 to 12 custom elements with 1
    to 6 phased driven elements, custom diameters, and selectable/auto match
    ratio), off-center-fed dipole (OCFD 4:1), full-wave delta loop (horizontal
    or vertical), and adjustable linked wire (`linked_wire`, SuperPOTA-style
    fixed total wire length with movable non-conductive plastic insulator and
    isolated inactive tail in `end_fed` 49:1 or `center_fed` 1:1 mode).
*   **Bands and Propagation Modes:** 14 US FCC Part 97 bands (`160m` through
    `70cm`), 5 propagation profiles (`general`, `nvis`, `dx`, `regional`,
    `local_los`), 8 complex Fresnel ground models (`free_space` through
    `very_poor`), 8 feedlines, 9 conductor gauges/tubing sizes, 6 emission modes
    (`SSB`, `CW`, `FT8`, `RTTY`, `FM`, `AM`), and configurable transmit power
    (`0.1` to `1500 W` PEP).
*   **Electromagnetic Physics:** Induced-EMF self and mutual impedance
    (`Si`/`Ci` via NumPy Gauss-Legendre quadrature and `np.polyval` asymptotic
    series), `I = Z^-1 V` matrix solution for single- and multi-driven Yagi-Uda
    arrays (`np.linalg.solve`), capacitive end-loading across linked-wire
    insulators, complex Fresnel ground reflection, 3D spherical far-field
    integration, 9-point height-sweep snapshots (`0.10` to `1.00` wavelengths)
    for Figure-8 to omnidirectional NVIS exploration, L-network impedance
    matching, exact ARRL SWR feedline loss, current/voltage standing-wave
    profiles, curved-Earth skywave hop geometry (E, F1, F2 layers), harmonic
    resonance mapping, and FCC OET Bulletin 65 RF exposure estimates.
*   **Shareable JSON Design Library (74 Predefined):** Ships 74 read-only
    predefined reference designs (`assets/designs/predefined/<id>.json`)
    covering all 10 main HF/MF bands
    (`10m, 12m, 15m, 17m, 20m, 30m, 40m, 60m, 80m, 160m`) and all 9 base
    topologies, including multi-driven Yagi (`yagi-20m-dual-driven-ref`) and
    linked-wire kits. User-created and duplicated designs save to
    `designs/<id>.json` (one plain UTF-8 JSON file per design, un-ignored so
    repo clones keep your library). Supports filtering by band and topology, a
    band-grouped dropdown selector, creating full-parameter designs, duplicating
    predefined or custom entries, deleting custom files, and importing/exporting
    single designs or multi-design JSON bundles.
*   **Interactive Self-Contained Dashboard (`dashboard.html`):** Works offline
    directly from disk (`file://`) with zero external network dependencies,
    supports Light, Dark, and System themes, uses a clean pinned selector/KPI
    header above 6 analysis tabs (`3D Pattern`, `2D Polar and Height`,
    `Impedance and SWR`, `Geometry and Power`, `Propagation`,
    `Library and Exports`), runs WebGL1 with an automatic Canvas 2D software 3D
    fallback, and includes `Zoom In`, `Zoom Out`, `Reset`, and `Auto-Rotate`
    controls on every 3D and 2D diagram (11 visualizations total, including the
    Height and NVIS Pattern Explorer). Python remains the single EM solver; an
    optional local HTTP server uses lazy on-demand simulation caching and
    Server-Sent Events (SSE) for live recalculation, exact height sweeps, and
    direct disk CRUD for `designs/<id>.json`.

--------------------------------------------------------------------------------

## 2. Prerequisites

*   **Operating System:** Linux, macOS, or Windows.
*   **Python:** Version 3.10 or newer (tested on Python 3.13).
*   **Python Packages:** `numpy>=1.26.0` (runtime) and `pytest>=8.0.0` (test
    suite), listed in `requirements.txt`.
*   **Web Browser:** Any modern browser (Chrome, Firefox, Safari, or Edge) to
    open `dashboard.html`. WebGL is optional; a software 3D fallback activates
    automatically when unavailable.
*   **Optional:** Node.js (for syntax validation of JavaScript UI modules during
    development).

### Virtual Environment Setup

Run from the project root directory (`antenna-designer-skill/`):

```bash
python3 -m venv .venv
source .venv/bin/activate        # On Windows PowerShell: .venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt
```

--------------------------------------------------------------------------------

## 3. Local Execution

All commands below execute from the project root directory using relative paths.

### List Supported Catalog Entries

```bash
python3 scripts/antenna_designer.py --list-catalog
```

### Run a Quick Simulation (40m Dipole, 100 W, Compared to Inverted-V)

```bash
python3 scripts/antenna_designer.py \
  --antenna dipole \
  --band 40m \
  --height-m 20.96 \
  --power 100 \
  --mode SSB \
  --ground average \
  --propagation regional \
  --compare-antenna inverted_v \
  --bundle-library \
  --output dashboard.html
```

Open `dashboard.html` in your web browser.

### Run Using a Synthetic Sample Configuration and Generate Exports

```bash
python3 scripts/antenna_designer.py \
  --config assets/samples/yagi_20m_3el_dx.json \
  --bundle-library \
  --output dashboard.html \
  --json-out simulation_report.json \
  --export-nec yagi_20m.nec \
  --export-s1p yagi_20m.s1p
```

### Overlay a Measured Touchstone `.s1p` File (Synthetic Fixture)

```bash
python3 scripts/antenna_designer.py \
  --config assets/samples/dipole_40m_100w.json \
  --s1p assets/samples/synthetic_dipole_40m.s1p \
  --output dashboard.html
```

### Enforce Strict FCC Part 97 Band Power and Mode Limits

```bash
python3 scripts/antenna_designer.py \
  --antenna dipole \
  --band 30m \
  --power 500 \
  --mode CW \
  --strict-regulatory
# Exits with code 2 because 30m is capped at 200 W PEP.
```

### Manage Saved and Shareable JSON Designs

Each design is stored as one plain JSON file (`<id>.json`, validated against
`assets/design_schema.json`). Predefined reference designs live in
`assets/designs/predefined/` (read-only); custom designs live in `designs/`
(override via `--designs-dir` or `ANTENNA_DESIGNER_DESIGNS_DIR`).

```bash
# List predefined and custom designs
python3 scripts/antenna_designer.py --list-designs

# Build dashboard from a predefined design (default --bundle-scope band bundles active band + all custom designs)
python3 scripts/antenna_designer.py --design dipole-40m-ref --bundle-library --output dashboard.html

# Bundle all 74+ designs for full offline switching (uses compact grid automatically)
python3 scripts/antenna_designer.py --design dipole-40m-ref --bundle-library --bundle-scope all --output dashboard.html

# Model an adjustable linked wire (fixed 20.2 m wire, active tap moved to 10.0 m for 20m)
python3 scripts/antenna_designer.py --design linked-wire-40m-ref --band 20m --freq 14.175 --linked-active-m 10.0 --output dashboard.html

# Duplicate a predefined design with custom parameters into designs/40m-portable-dipole.json
python3 scripts/antenna_designer.py \
  --duplicate-design dipole-40m-ref \
  --save-design 40m-portable-dipole \
  --design-name "40m Portable Dipole" \
  --design-notes "Low-power field deployment at 12 m" \
  --design-tags "hf,40m,portable" \
  --height-m 12 \
  --power 20 \
  --bundle-library

# Import a shared design file (single design, bundle, or legacy flat config)
python3 scripts/antenna_designer.py --import-design path/to/shared-antenna.json

# Export all custom designs into a single shareable bundle
python3 scripts/antenna_designer.py --export-designs my-antennas-bundle.json

# Delete a custom design JSON file (refuses read-only predefined designs)
python3 scripts/antenna_designer.py --delete-design 40m-portable-dipole
```

### Optional: Start the Live Local Server (SSE)

```bash
python3 scripts/serve_dashboard.py --host 127.0.0.1 --port 8765 --design dipole-40m-ref
```

Open `http://127.0.0.1:8765/` in your browser and enter the single-use bootstrap
token printed in your terminal (when launching non-interactively, pass
`--token-file <path>` to write the token to an owner-only `0600` file instead of
`stdout`). The server simulates only the initial design at startup and lazily
computes and caches other designs on first selection. Use the **Band** /
**Type** filters and **Saved / Predefined Antenna** dropdown to switch designs,
click **Controls** to expand the quick-edit strip, click **New** or
**Duplicate** to open the full-parameter editor (frequency, power, mode, height
in m/ft, ground, propagation, feedline, conductor, azimuth, velocity factor, Z0,
and topology-specific fields), click **Save and Simulate** to persist
`designs/<id>.json` and recompute via Python, or click **Delete** (confirmed by
typing `yes` in the dialog) to remove a custom `.json` file. In live mode,
moving the **Linked Wire Connector** tap, clicking **Recompute Height**, or
clicking **Apply Yagi** in the multi-element Yagi builder recomputes directly
via Python (`/api/simulate` and `/api/height-sweep`) and pushes updates over
`/events`. When opening standalone `dashboard.html` offline via `file://`, the
height slider morphs across the 9 precomputed snapshots for the active
horizontal design, power and mode scale live, and custom edits persist in
browser `localStorage` with **Export JSON** download. Press `Ctrl+C` to stop the
server.

### Environment Variable Overrides

Configuration defaults can be provided via environment variables prefixed with
`ANTENNA_DESIGNER_` (for example `ANTENNA_DESIGNER_BAND=20m`,
`ANTENNA_DESIGNER_POWER_WATTS=500`, `ANTENNA_DESIGNER_GROUND_TYPE=good`,
`ANTENNA_DESIGNER_SYSTEM_THEME=dark`). Precedence is: explicit CLI flag >
`--config` JSON file > environment variable > catalog default.

### Run the Automated Test Suite

```bash
pytest -v
```

The test suite executes unit, integration, dashboard, end-to-end CLI
smoke/system, and compliance checks using 100% synthetic data under
`assets/samples/` and returns exit code `0` on full pass (non-zero on any
failure).

--------------------------------------------------------------------------------

## 4. Harness Usage

This section explains how a non-technical end user installs and runs the skill
inside an agent harness (such as Gemini Enterprise Agent Platform or
Antigravity) without typing Python commands manually.

### Step 1: Load the Skill into Your Agent Harness

1.  Copy or place the entire `antenna-designer-skill/` folder into your
    harness's configured skills directory (for example,
    `skills/antenna-designer/`).
2.  Confirm that `SKILL.md` sits directly inside that folder alongside
    `scripts/`, `assets/`, `references/`, and `documents/`.
3.  Restart or refresh the harness if required so it discovers
    `name: antenna-designer` from the `SKILL.md` header.
4.  Ensure Python 3.10+ and `numpy` are installed in the harness execution
    environment (`pip install -r requirements.txt`).

### Step 2: Submit a Plain-Language Prompt

You do not need to know exact antenna equations or CLI flags. Describe what you
want to build, the band, approximate height, power, and goal (such as local NVIS
or long-distance DX).

#### Sample Prompt 1: 40m Regional Dipole vs. Inverted-V

*   **Prompt:** "Design a 40m half-wave dipole at 65 feet running 100 watts SSB
    over average soil, compare it against an inverted-V, and generate the
    interactive 3D dashboard with the full antenna library bundled."
*   **Inputs Produced by Harness:** `--antenna dipole --band 40m --height-ft 65
    --power 100 --mode SSB --ground average --compare-antenna inverted_v
    --bundle-library --output dashboard.html`
*   **Expected Output:**
    *   A concise text summary listing wavelength, peak gain (around 7.3 dBi /
        5.1 dBd at roughly 30 deg takeoff), feedpoint impedance, VSWR, 2:1 SWR
        bandwidth, EIRP, peak wire voltage, and FCC OET-65 safe separation
        distance.
    *   A `dashboard.html` file saved in the workspace organized into 6 tabs
        containing the 3D pattern, 2D azimuth and elevation polar plots, Height
        and NVIS Pattern Explorer, Smith chart, VSWR and impedance sweeps, 3D
        wire geometry, current/voltage graph, heatmap, skywave ray diagram, and
        a filtered dropdown covering the bundled predefined and custom designs.

#### Sample Prompt 2: 80m Emergency Communications (NVIS)

*   **Prompt:** "I need an 80m NVIS antenna for regional 0 to 300 mile emergency
    coverage at 3.85 MHz, mounted 12 meters high with a passive ground
    reflector, at 100 watts SSB. Build the dashboard and a NEC-2 file."
*   **Expected Output:**
    *   Confirmation that peak radiation is aimed straight up (`90 deg` takeoff
        angle) with high energy capture inside the 60 to 90 deg NVIS window,
        exact wire cut lengths in meters and feet, `dashboard.html`, and an
        exported `.nec` file.

#### Sample Prompt 3: 20m 3-Element Yagi-Uda for DX

*   **Prompt:** "Model a 3-element Yagi on 20m at 15 meters height pointed
    toward 45 degrees northeast, 500 watts CW over good ground, compared with a
    dipole at the same height."
*   **Expected Output:**
    *   Solved element lengths and boom spacings (reflector, driven element,
        director 1), complex element current ratios and phases, forward gain
        (dBi), front-to-back ratio, low-angle F2 single-hop skip distance,
        L-network matching suggestions, and `dashboard.html`.

#### Sample Prompt 4: High-Power EFHW Safety Check

*   **Prompt:** "Check a 40m end-fed half-wave antenna on 7.074 MHz FT8 at 1500
    watts over poor ground, 14 meters high, and flag any safety or voltage
    concerns."
*   **Expected Output:**
    *   Summary showing the 49:1 unun transformation, harmonic bands (40m, 20m,
        15m, 10m), plus an explicit `SAFE_HIGH_VOLTAGE` warning highlighting
        peak RF voltage near ~2,900 V and the increased OET-65 safe separation
        distance for 50% duty-cycle FT8 at legal limit.

#### Sample Prompt 5: Comparing Against a NanoVNA Sweep

*   **Prompt:** "Run the `assets/samples/dipole_40m_100w.json` design and
    overlay the measured sweep in `assets/samples/synthetic_dipole_40m.s1p`."
*   **Expected Output:**
    *   `dashboard.html` displaying the `.s1p` curve in amber alongside the
        simulated teal curve on the Smith chart, VSWR plot, and complex
        impedance plot.

### Step 3: Explore the Dashboard

1.  Open the generated `dashboard.html` file in your browser (double-click it
    from your file manager or open the link from the harness).
2.  Switch between **Light**, **Dark**, and **System** appearance using the
    three icon buttons (sun, moon, monitor) in the top-right corner, and move
    between views using the 6 tabs below the KPI strip (`3D Pattern`,
    `2D Polar and Height`, `Impedance and SWR`, `Geometry and Power`,
    `Propagation`, `Library and Exports`; Left/Right arrow keys also switch
    tabs).
3.  On any 3D or 2D chart, drag to orbit/pan, scroll to zoom, hover to read
    exact values, or click **Zoom In**, **Zoom Out**, **Reset**, and
    **Auto-Rotate** in the panel header.
4.  Click **Controls** in the top library bar to expand the quick configuration
    strip and power preset buttons (`5 W` through `1500 W`) to rescale peak wire
    voltage, current, EIRP, and RF safety distances immediately.
5.  On the **2D Polar and Height** tab (or the **Height** slider in the 3D
    toolbar), drag across `0.10` to `1.00` wavelengths to see a horizontal
    dipole transition from an omnidirectional high-angle NVIS pattern to a
    bidirectional Figure-8 pattern.
6.  Use the **Band** and **Type** filters with the **Saved / Predefined
    Antenna** dropdown to browse all 74 predefined designs and your custom
    designs. When a `linked_wire` design is selected, move the **Linked Wire
    Connector** tap bar without changing overall wire length; when a `yagi`
    design is selected, open **Geometry and Power** to edit element count (2 to
    12), driven elements (1 to 6), lengths, boom positions, diameters, and feed
    phase/amplitude. Click **New**, **Duplicate**, **Delete**, **Import JSON**,
    **Export JSON**, or **Export Library** to manage and share
    one-file-per-design JSON definitions.
7.  Open **Library and Exports** and click **NEC-2**, **Touchstone .s1p**,
    **Design JSON**, or **Provenance** to inspect, copy, or download the
    generated files.
