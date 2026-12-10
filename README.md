# sans-auto-calibrate

Automated ISIS SANS instrument calibration, 2D auto-masking, and TOML writer service with an interactive PyQt GUI and external process trigger/notification capabilities.

Based on ISIS Mantid workflows (`Auto_TOML_Writer.py` and `Masking_2D_data.py`), this tool automates the full cross-calibration cycle of ISIS SANS instruments (e.g., ZOOM, LOQ, LARMOR, SANS2D):
1. **Instrument setup and NeXus metadata extraction** (slits, apertures, collimation).
2. **Optional 2D auto-masking** based on quiet counts and flood detector thresholds.
3. **Beam centre determination** (`FindBeamCentre`).
4. **Polymer standard fitting** (`polyGaussCoil` model in Mantid or SciPy fallback) to calculate absolute scale.
5. **Mantid V1 TOML configuration generation & updates**.
6. **Verification reductions, artifact generation (`.png`, `.h5`, `.dat`), and caller notification**.

---

## Architecture & Features

- **External Process Trigger & Completion Notification (IPC)**:
  - Built-in HTTP REST server (`sans_auto_calibrate.ipc.ReductionServer`) listening on `http://127.0.0.1:8766` (configurable).
  - Standard-library Python client (`sans_auto_calibrate.ipc.client.ReducerClient`) allowing instrument sequencers (e.g., `sans_sequencer`) to submit calibration runs.
  - Supports synchronous blocking triggers (`wait=True`), asynchronous job polling (`get_job`), and push webhook notifications (`callback_url` + `CallbackListener`).
- **Mantid Execution in Isolated Conda Environment**:
  - Runs Mantid reductions safely inside the `mantid_env` conda environment (or custom Python executable) via a subprocess worker, keeping the GUI responsive.
  - Includes a physics-realistic mock pipeline (`use_mock_reducer: true`) allowing full end-to-end testing, UI design, and trigger verification without needing a Mantid installation.
- **Artifacts Generation & Comprehensive Logging**:
  - Saves intermediate and final reduced data as NXcanSAS `.h5` and NeXus `.nxs`.
  - Saves ASCII transmission data (`*_trans.dat`) and polymer standard fit curves (`*_polymer_fit.dat`).
  - Automatically exports publication-quality inspection plots (`*_polymer_fit.png`) showing experimental points, fitted curves, parameters, and $\chi^2$.
  - Generates machine-readable `_calibration_summary.json` containing all extracted parameters, fitted beam centres, scale factors, and masking counts.
- **Interactive PyQt Desktop GUI**:
  - Based on and compatible with `SANSAutoReducer`.
  - Matplotlib canvas (`SansPlotWidget`) supporting independent log/linear axis scaling, error bar toggles, zoom, and pan.
  - Checkable dataset list with automatic selection of newly reduced datasets.
  - Manual calibration trigger tab.
  - Live activity and trigger log pane.
  - Comprehensive Settings dialog with presets for ZOOM, LOQ, LARMOR, and SANS2D.

---

## Installation & Environment Setup

### 1. Requirements

- Python 3.10+
- Scientific libraries: `numpy`, `scipy`, `matplotlib`, `h5py`, `tomlkit`
- Qt GUI bindings: `PyQt5` (or `PySide2`) via `qtpy`
- Optional SasView fitting: `sasmodels`, `bumps`, `sasdata`
- Mantid environment: A conda environment named `mantid_env` (or custom name) with Mantid installed, or run with `use_mock_reducer: true`.

### 2. Install Packages with `pyproject.toml`

From the root directory containing `pyproject.toml`, you can install packages using `pip`:

- **Complete Installation (GUI + SasView/sasmodels + Test Suite)**:
  ```bash
  pip install ".[all]"
  ```

- **Core + Interactive GUI**:
  ```bash
  pip install ".[gui]"
  ```

- **Core + SasView Fitting**:
  ```bash
  pip install ".[sasview]"
  ```

- **Minimal / Headless (No GUI, for background runners or sequencers)**:
  ```bash
  pip install .
  ```

- **Editable Development Installation**:
  ```bash
  pip install -e ".[all]"
  ```

After installing, the command `sans-auto-calibrate` is registered in your PATH and launches the GUI directly.

---

## How to Use

### 1. Launching the Interactive GUI

Start the GUI application using the root entry point:

```bash
python run_app.py
```

Or using custom settings:

```bash
python run_app.py --settings path/to/settings.json
```

When launched:
- The HTTP Trigger Server starts automatically on the configured host and port (default: `http://127.0.0.1:8766`).
- You can manually trigger calibrations from the **Run Reduction / Calibration** tab.
- You can inspect and overlay existing reduced files using **Load File(s)...**.
- Manage instruments, paths, and thresholds via **File -> Settings...**.

---

### 2. Triggering via External Process (e.g. `sans_sequencer`)

Use the lightweight client (`ReducerClient`) in any Python script without external dependencies:

#### Synchronous (Blocking) Trigger

```python
from sans_auto_calibrate.ipc.client import ReducerClient

client = ReducerClient("http://127.0.0.1:8766")

# Check service health
health = client.health()
print("Connected to:", health["instrument"])

# Trigger automated calibration (waits until completion)
result = client.trigger_calibration(
    sample_run=55946,
    can_run=55944,
    sample_trans=55947,
    sample_direct=55945,
    can_trans=55945,
    can_direct=55945,
    strategy="auto_calibrate",
    fit_backend="sasview",  # optionally fit with SasView / sasmodels poly_gauss_coil
    wait=True,
)

if result["status"] == "completed":
    print("Calibration successful!")
    print("Generated TOML:", result["output_toml"])
    print("Output Files:", result["output_files"])
    print("Scale factor:", result["scale_factor"])
    print("Beam centre:", result["beam_centre"])
else:
    print("Calibration failed:", result.get("error"))
```

#### Asynchronous Trigger with Push Webhook Notification

```python
from sans_auto_calibrate.ipc.client import CallbackListener, ReducerClient

def on_finished(result):
    print(f"Received completion callback for job {result['job_id']}")
    print(f"Status: {result['status']}, TOML: {result.get('output_toml')}")

# Start a local callback listener
listener = CallbackListener(on_complete=on_finished)
callback_url = listener.start()

client = ReducerClient("http://127.0.0.1:8766")

# Submit job asynchronously
job = client.trigger_calibration(
    sample_run=55946,
    strategy="auto_calibrate",
    callback_url=callback_url,
    wait=False,
)
print("Job submitted with ID:", job["job_id"])

# Wait for listener or continue instrument operations...
listener.wait(timeout=300)
listener.stop()
```

---

### 3. HTTP REST API Direct Access

You can trigger calibrations or auto-masking using any HTTP client (`curl`, PowerShell, requests):

#### Check Status:
```bash
curl http://127.0.0.1:8766/health
```

#### Submit Calibration Job (`POST /reduce`):
```bash
curl -X POST http://127.0.0.1:8766/reduce \
  -H "Content-Type: application/json" \
  -d '{
    "sample_run": "55946",
    "can_run": "55944",
    "sample_trans": "55947",
    "sample_direct": "55945",
    "strategy": "auto_calibrate",
    "enable_auto_mask": true,
    "qc_run": "57215",
    "flood_run": "58130",
    "wait": true
  }'
```

---

### 4. Running Directly in Python (Without GUI / Server)

You can invoke the calibration pipeline programmatically:

```python
from sans_auto_calibrate.config import AppSettings
from sans_auto_calibrate.models import CalibrationRequest
from sans_auto_calibrate.calibration.mantid_pipeline import run_mantid_calibration

settings = AppSettings.load("settings.json")
request = CalibrationRequest(
    sample_run="55946",
    can_run="55944",
    sample_trans="55947",
    sample_direct="55945",
    strategy="auto_calibrate",
    enable_auto_mask=False,
)

result = run_mantid_calibration(request, settings, log=print)
print("Output TOML:", result.output_toml)
```

*(Note: For testing on machines without Mantid, swap `run_mantid_calibration` for `run_mock_calibration` or set `settings.use_mock_reducer = True`).*

---

## Detailed Pipeline Steps

### 1. Optional 2D Auto-Masking (`Masking_2D_data.py`)
- If enabled (`enable_auto_mask: true` or strategy `"auto_mask_only"`):
  - Integrates the quiet counts workspace (`qc_run`) and masks noisy detectors with counts $\ge$ `mask_upper_threshold` (default: 5.0).
  - Integrates the flood / direct beam run (`flood_run`) and masks dead detectors with counts $\le$ `mask_lower_threshold` (default: 70.0).
  - Combines the masks and saves a Mantid-compatible XML mask file (`*_auto_mask.xml`).
  - Updates the `[mask]` section in the instrument TOML.

### 2. NeXus Metadata Extraction
- Inspects the sample run's NeXus logs and parameters:
  - Slit sizes (`Sample_Height`, `Sample_Width`, `J2_VGAP`, `J2_HGAP`) $\rightarrow$ sets `h1`, `w1`, `h2`, `w2` in TOML `[q_resolution]`.
  - Collimation position (`PCG_Current_Position`) $\rightarrow$ sets `collimation_length` in TOML `[instrument.configuration]`.
  - LOQ aperture labels $\rightarrow$ mapped to resolution parameters.

### 3. Beam Centre Finding
- Executes `ISISCommandInterface.FindBeamCentre(rlow, rupp, MaxIter, xstart, ystart)`:
  - **Starting Coordinates**: When a `user_file` is provided, `xstart` and `ystart` default to `None` so Mantid automatically initializes the search directly from the user file's existing `rear_centre` (or instrument definition).
  - **Unit Safety**: Coordinates returned by Mantid in millimetres are converted to metres ($|x| > 2.0\text{ m} \rightarrow x / 1000.0$) before being written into TOML configuration, avoiding unit divergence.
  - **Divergence Guard**: If the found beam centre lies outside physical detector boundaries ($>0.8\text{ m}$), the pipeline retains the original valid centre and logs a clear diagnostic warning.
- Updates `detector.configuration.rear_centre = {x: ..., y: ...}` in the TOML configuration.
- Re-runs 1D reduction with the updated beam centre.

### 4. Polymer Standard Fit (`polyGaussCoil` / `poly_gauss_coil`)
- **Pre-Fit Workspace Sanitization**:
  - Automatically runs Mantid's `ReplaceSpecialValues` algorithm on the input workspace to convert `NaN`, `Inf`, and extreme values to $0.0$ before fitting.
  - Filters numpy data arrays to ensure only finite, positive intensities and errors within $[Q_{\min}, Q_{\max}]$ are passed to the fitters.
  - Gracefully falls back without terminating the pipeline if zero valid points are detected in the fitting range.
- Evaluates the polymer standard scattering curve and adjusts the detector scale factor:
  $$\text{rear\_scale}_{\text{new}} = \frac{\text{rear\_scale}_{\text{old}}}{\text{scale\_factor}}$$
- **Instrument Parameter Lookup (`gauss_coil_fit_SANS_group.py`)**:
  - Centralizes canonical reference parameters and mathematical definitions for each ISIS SANS instrument:
    - **ZOOM**: $I_0 = 52.4$, $R_g = 59.1\ \text{\AA}$
    - **LOQ**: $I_0 = 55.4$, $R_g = 57.8\ \text{\AA}$
    - **LARMOR**: $I_0 = 55.8$, $R_g = 58.8\ \text{\AA}$
    - **SANS2D**: $I_0 = 52.2$, $R_g = 58.6\ \text{\AA}$
    - **Common Defaults**: $M_w/M_n = 1.03$, $\text{Background} = 0.001$, $Q_{\min} = 0.009\ \text{\AA}^{-1}$, $Q_{\max} = 0.15\ \text{\AA}^{-1}$.
  - Automatically queried by `GaussCoilFactory.get_defaults(instrument)` to configure Mantid function registrations and to supply parameters to SasView/sasmodels.
- **Flexible Fit Backends (`fit_backend`)**:
  1. **Mantid (`fit_backend="mantid"`)**:
     - Dynamically registers instrument-specific functions (`polyGaussCoil_<instrument>` and `monoGaussCoil_<instrument>`) into Mantid's `FunctionFactory` via `GaussCoilFactory.register_instrument(instrument)`.
     - Executes Mantid `Fit` with parameter ties (e.g., `Mw_by_Mn=1.03,Rg=59.1`).
     - Automatically falls back to SciPy `curve_fit` if Mantid function registration is unavailable.
  2. **SasView / sasmodels (`fit_backend="sasview"` or `"sasmodels"`)**:
     - Uses `sasmodels` and `bumps` with the standard `"poly_gauss_coil"` model.
     - **Parameter Lookup & Passing**: Expected parameters looked up from `gauss_coil_fit_SANS_group.py` are passed on to sasmodels:
       - `i_zero` ($I_0^{\text{expected}}$), `rg` ($R_g$), and `polydispersity` ($M_w/M_n$) are set to the looked-up values and kept **fixed**.
       - `scale` and `background` are **fitted**. The fitted `scale` parameter directly represents the required scale factor ($\text{scale\_factor} = \text{scale}$).
       - Fitting range is strictly constrained to the looked-up $[Q_{\min}, Q_{\max}]$ range ($0.009 \le Q \le 0.15\ \text{\AA}^{-1}$).
  3. **SciPy (`fit_backend="scipy"`)**:
     - Pure numerical optimization using `scipy.optimize.curve_fit` with Schultz-Zimm polydisperse coil analytical formulation.
- **Output Artifacts**:
  - Writes fit curve ASCII (`*_polymer_fit.dat`) containing experimental points, fitted model curve, and metadata.
  - Automatically renders inspection plot (`*_polymer_fit.png`) with residual $\chi^2$ and fitted values.

### 5. Final TOML Generation & Style-Preserving Updates
- **Style & Comment Preservation (`tomlkit`)**:
  - When an existing instrument user file is supplied (e.g. `USER_LARMOR.TOML`):
    - **Surgically updates only the relevant calibrated fields**:
      - `detector.configuration.rear_centre` (from `FindBeamCentre`)
      - `detector.configuration.rear_scale` (from polymer standard fit)
      - `mask.mask_files` (adds new auto-mask XML without clearing existing masks)
      - `q_resolution` slit geometry (`h1`, `w1`, `h2`, `w2`) & collimation if extracted from run metadata
      - Adds `metadata` calibration timestamps and parameters
    - **Leaves everything else in the file untouched**:
      - All inline comments, block comments, and commented-out parameter blocks (e.g. historical scale factors) are 100% preserved.
      - User-customized parameters (e.g., `wavelength_cut`, `radius_cut`, custom `binning`, sample changer offsets, gravity settings, detector correction file paths, transmission fitting settings) are preserved verbatim.
  - If no existing user file is provided, generates a fresh, validated Mantid V1 TOML template from instrument defaults.
- Executes a final verification reduction using the newly created TOML, saving publication-ready NXcanSAS `.h5` files.

### 6. Wavelength Slices & Scattering Anisotropy Verification (Final Step Diagnostics)
- **2Å Wavelength Slices**:
  - Automatically slices the active wavelength band ($[\lambda_{\min}, \lambda_{\max}]$) into consecutive 2Å intervals (e.g. $4.3-6.3\ \text{\AA}, 6.3-8.3\ \text{\AA}, \dots$).
  - Evaluates reductions for each individual slice to verify wavelength overlap, multiple scattering consistency, and inelastic effects.
  - Saves each slice as an independent NXcanSAS `.h5` (`*_wav_<min>_to_<max>A.h5`).
  - Automatically renders an overlaid multi-slice diagnostic plot (`*_wavelength_slices.png`).
- **4 Anisotropic Sectors (20° opening every 90°, no mirrored sectors)**:
  - Generates 4 azimuthal sector reductions centered on the principal detector axes:
    - Sector 0°: $\phi \in [-10^\circ, +10^\circ]$
    - Sector 90°: $\phi \in [80^\circ, 100^\circ]$
    - Sector 180°: $\phi \in [170^\circ, 190^\circ]$
    - Sector 270°: $\phi \in [260^\circ, 280^\circ]$ (or $[-100^\circ, -80^\circ]$)
  - Uses `ici.SetPhiLimit(phi_min, phi_max, use_mirror=False)` without mirroring to detect flow alignment, strain, or 2D detector asymmetries.
  - Saves each sector as an independent NXcanSAS `.h5` (`*_phi_<center>deg_20deg.h5`).
  - Automatically renders an overlaid 4-sector comparison plot (`*_anisotropic_sectors.png`).

---

## Configuration Settings (`settings.json`)

Key settings configurable via GUI (**File -> Settings...**) or JSON file:

| Key | Description | Default |
|---|---|---|
| `instrument` | Instrument name (`ZOOM`, `LOQ`, `LARMOR`, `SANS2D`) | `"ZOOM"` |
| `raw_data_dir` | Directory or network path containing raw `.nxs` files | ISIS network archive |
| `output_dir` | Destination directory for reduced files, TOMLs, and plots | `"./calibration_output"` |
| `conda_env` | Conda environment containing Mantid | `"mantid_env"` |
| `use_mock_reducer` | Run synthetic mock pipeline without Mantid | `false` |
| `server_host` | Host address for HTTP trigger server | `"127.0.0.1"` |
| `server_port` | Port for HTTP trigger server | `8766` |
| `enable_auto_mask`| Whether to run 2D auto-masking before calibration | `false` |
| `enable_beam_centre` | Whether to run `FindBeamCentre` | `true` |
| `enable_scale_fit` | Whether to fit polymer standard and scale | `true` |
| `fit_backend` | Fitting backend (`"mantid"`, `"sasview"`, or `"scipy"`) | `"mantid"` |
| `enable_wavelength_slices` | Generate 2Å wavelength slices across band | `true` |
| `enable_anisotropic_sectors` | Generate 4 anisotropic sectors (20° every 90°) | `true` |
| `wavelength_slice_step` | Wavelength slice step size in Å | `2.0` |
| `sector_opening_angle` | Sector opening width in degrees | `20.0` |
| `sector_step_angle` | Angular spacing between sectors in degrees | `90.0` |
| `save_png_artifacts` | Automatically export `.png` plots of fits | `true` |
| `save_nxcansas` | Save outputs as NXcanSAS `.h5` | `true` |

---

## Project Structure

```
SANS_autocalibrate/
├── Auto_TOML_Writer.py               # Original reference Mantid calibration script
├── Masking_2D_data.py                # Original reference Mantid 2D masking script
├── gauss_coil_fit_SANS_group.py      # ISIS SANS instrument Gaussian coil definitions & parameters
├── run_app.py                        # GUI application launcher
├── pyproject.toml                    # Package metadata & entry points
├── settings.json                     # Persistent runtime settings
├── README.md                         # Project documentation
│
└── sans_auto_calibrate/              # Core Python package
    ├── config.py                     # AppSettings and instrument presets
    ├── models.py                     # Request, Result, and Dataset data models
    │
    ├── calibration/                  # Calibration algorithms & pipelines
    │   ├── gauss_coil_fit_SANS_group.py # Bundled instrument presets & GaussCoilFactory
    │   ├── mantid_pipeline.py        # Full Mantid calibration & TOML pipeline
    │   ├── mock_pipeline.py          # Synthetic pipeline (no Mantid required)
    │   ├── masking.py                # 2D auto-masking logic
    │   ├── poly_gauss_coil.py        # polyGaussCoil fit model & SciPy fallback
    │   ├── plotting.py               # Matplotlib artifact image generators
    │   └── common.py                 # Parameter resolvers & summary writers
    │
    ├── io/                           # Readers & writers
    │   ├── toml_writer.py            # Mantid V1 TOML generator & diff engine
    │   └── nxcansas.py               # NXcanSAS & ASCII data loaders/savers
    │
    ├── ipc/                          # External process triggering & notification
    │   ├── server.py                 # HTTP JSON REST trigger server
    │   └── client.py                 # Zero-dependency Python client & webhook listener
    │
    ├── reduction/                    # Subprocess workers
    │   ├── runner.py                 # Subprocess & Conda runner orchestrator
    │   └── worker.py                 # Standalone worker script executed in conda_env
    │
    └── gui/                          # PyQt Interactive desktop GUI
        ├── main_window.py            # Main application window & event loop
        ├── plot_widget.py            # Interactive Matplotlib plot widget
        ├── settings_dialog.py        # Settings modal dialog
        └── qt_compat.py              # Qt5/Qt6 compatibility layer
```

---

## License

Internal ISIS Neutron and Muon Source Software.
