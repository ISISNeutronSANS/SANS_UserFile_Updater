# FEATURE INVENTORY: SANS Auto-Calibrate & UserFile Updater

This document catalogs all implemented, partial, unverified, defective, and unclear functionality across the codebase.
Findings are distinguished by epistemological status (**FACT**, **INFERENCE**, **HYPOTHESIS**, **UNKNOWN**) with assigned confidence (**HIGH**, **MEDIUM**, **LOW**).

---

## Summary Matrix

| ID | Feature Name | Status | Epistemological Class | Confidence | Primary File & Lines |
|---|---|---|---|---|---|
| F-01 | NeXus Metadata Extraction | PARTIAL / UNVERIFIED | FACT | HIGH | `mantid_pipeline.py:84-148`, `Auto_TOML_Writer.py:185-235` |
| F-02 | 2D Detector Auto-Masking | IMPLEMENTED / UNVERIFIED | FACT | HIGH | `masking.py:100-387`, `Masking_2D_data.py:1-55` |
| F-03 | Beam Centre Determination | IMPLEMENTED / PARTIAL | FACT | HIGH | `mantid_pipeline.py:401-460`, `mock_pipeline.py:315-350` |
| F-04 | Polymer Standard Fitting (polyGaussCoil) | IMPLEMENTED / DEFECTIVE | FACT | HIGH | `poly_gauss_coil.py:18-405`, `gauss_coil_fit_SANS_group.py:1-279` |
| F-05 | Surgical TOML Updater | IMPLEMENTED | FACT | HIGH | `toml_writer.py:230-426` |
| F-06 | 2Å Wavelength Slices | IMPLEMENTED | FACT | HIGH | `common.py:180-200`, `mantid_pipeline.py:756-785`, `mock_pipeline.py:395-430` |
| F-07 | 4-Sector Anisotropic Checks | IMPLEMENTED | FACT | HIGH | `common.py:202-230`, `mantid_pipeline.py:787-825`, `mock_pipeline.py:432-475` |
| F-08 | Auxiliary Data & Provenance Saving | IMPLEMENTED | FACT | HIGH | `nxcansas.py:35-150`, `common.py:232-270` |
| F-09 | Conda Subprocess Isolation Runner | IMPLEMENTED | FACT | HIGH | `runner.py:35-183`, `worker.py:15-60` |
| F-10 | HTTP REST Trigger Server | IMPLEMENTED | FACT | HIGH | `server.py:40-312` |
| F-11 | Standard-Library Sequencer Client | IMPLEMENTED | FACT | HIGH | `client.py:20-191` |
| F-12 | Desktop PyQt GUI | IMPLEMENTED | FACT | HIGH | `main_window.py:45-539`, `plot_widget.py:60-388` |
| F-13 | Settings & Presets Configuration | PARTIAL / DEFECTIVE | FACT | HIGH | `config.py:20-364`, `settings.json:1-60` |
| F-14 | Legacy Root Prototype Scripts | PARTIAL / DEFECTIVE | FACT | HIGH | `Auto_TOML_Writer.py:1-371`, `Masking_2D_data.py:1-55` |

---

## Detailed Feature Analysis

### F-01: NeXus Metadata Extraction
- **Description**: Ingests raw sample run NeXus file to extract slit apertures ($h_1, w_1, h_2, w_2$), collimation length, and detector distance.
- **Status**: PARTIAL / UNVERIFIED
- **Epistemological Class**: FACT (Code exists for ZOOM and partially LOQ; LARMOR/SANS2D metadata fields are unmapped).
- **Confidence**: HIGH
- **Evidence**:
  - `sans_auto_calibrate/calibration/mantid_pipeline.py:84-148`:
    - Handles ZOOM logs: `Detector_Position`, `Sample_Height`, `Sample_Width`, `PCG_Current_Position`, `J2_VGAP`, `J2_HGAP`.
    - Handles LOQ logs: `Aperture_2`, `Height`. Line 140 notes: `"Aperture_2 log on LOQ contains nominal strings ('small') rather than floats"`.
    - LARMOR and SANS2D logs are not implemented (falls back to empty dictionary, lines 145-148).
- **Scientific & Functional Risk**:
  - ZOOM apertures extracted from NeXus are in millimetres (e.g., 20.0, 12.0), whereas `USER_LARMOR.TOML` sets `h1=0.020, w1=0.020` in metres. Passing millimetres into resolution calculation without unit standardization causes an error of $10^3$.

---

### F-02: 2D Detector Auto-Masking
- **Description**: Determines bad pixel masks using two complementary runs:
  1. Quiet Counts run (QC): Identifies "hot" noisy pixels exceeding upper count threshold (default $\ge 5$ counts).
  2. Flood / RT5 standard run: Identifies dead pixels, unilluminated corners, and beamstop shadows (default $\le 70$ counts).
  Combines masked detector IDs into Mantid-compatible XML format (`<detector-masking>`).
- **Status**: IMPLEMENTED / UNVERIFIED
- **Epistemological Class**: FACT
- **Confidence**: HIGH
- **Evidence**:
  - `sans_auto_calibrate/calibration/masking.py:100-300`: Implements `run_mantid_auto_mask()` using `Integration`, `MaskDetectorsIf`, and `ExtractMask`.
  - `masking.py:302-387`: Implements `run_mock_auto_mask()` using synthetic beamstop shadow and hot pixels.
  - `masking.py:53-64`: Writes Mantid XML file via `write_mantid_mask_xml()`.
  - `Masking_2D_data.py:1-55`: The original root script ends prematurely at line 55 with `#both_masked_ws = ?`.
- **Scientific & Functional Risk**:
  - Threshold values (5 and 70) are hardcoded defaults based on specific cycle durations. If exposure times vary, fixed count thresholds mask legitimate counts or miss hot pixels.

---

### F-03: Beam Centre Determination
- **Description**: Optimizes detector centre $(x, y)$ by finding minimum asymmetry via Mantid's `ISISCommandInterface.FindBeamCentre(rlow, rupp, MaxIter, xstart, ystart)`.
- **Status**: IMPLEMENTED / PARTIAL
- **Epistemological Class**: FACT
- **Confidence**: HIGH
- **Evidence**:
  - `sans_auto_calibrate/calibration/mantid_pipeline.py:401-460`:
    - Reads `rlow`, `rupp`, `max_iter` from resolved parameters.
    - Coordinate heuristic lines 437-442:
      ```python
      if abs(bc_x) > 2.0:
          bc_x = bc_x / 1000.0
      if abs(bc_y) > 2.0:
          bc_y = bc_y / 1000.0
      ```
      Converts mm to metres if $|x| > 2.0$.
  - `mantid_pipeline.py:406-417`: Starting coordinate logic passes `None` if `has_user_file` is true so Mantid uses existing user file centre, or uses `xstart`/`ystart` overrides.
- **Scientific & Functional Risk**:
  - The threshold `abs(bc_x) > 2.0` relies on an empirical inference that detectors have radius $< 2.0$ metres. While valid for current ISIS detectors, explicit coordinate units from Mantid should be queried rather than guessed by magnitude.

---

### F-04: Polymer Standard Absolute Scale Fitting (polyGaussCoil)
- **Description**: Fits reduced 1D scattering $I(Q)$ against Schultz-Zimm polydisperse coil model over $[Q_1, Q_2]$ to obtain absolute scaling factor:
  $$\text{scale\_factor} = \frac{I_0^{\text{fit}}}{I_0^{\text{expected}}}$$
  Updates detector rear scale in TOML:
  $$\text{rear\_scale}_{\text{new}} = \frac{\text{rear\_scale}_{\text{old}}}{\text{scale\_factor}}$$
- **Status**: IMPLEMENTED / DEFECTIVE
- **Epistemological Class**: FACT
- **Confidence**: HIGH
- **Evidence**:
  - `sans_auto_calibrate/calibration/gauss_coil_fit_SANS_group.py:86-88` (and identical root file):
    ```python
    def _mono_first_derivative_rg(get_param_value, qval):
        ...
        return 4.0 * qval * qval * Rg * ((math.exp(-qr) - 1.0) * (-2.0 / qr - 1.0) / (qr * qr) - 2.0 / qr)
    ```
    **Defect Confirmed**: The analytical derivative for $qr \ge 0.8$ contains an algebraic error resulting in a discontinuity of $2.50$ at $qr = 0.8$, flipping the sign of the gradient from negative to positive ($+0.511$ instead of $-0.1135$).
  - `sans_auto_calibrate/calibration/poly_gauss_coil.py:33-47`:
    - Taylor expansion for $Z < 10^{-5}$ drops the quadratic $Z^2$ term.
    - Numerical cancellation occurs at $Z \approx 10^{-5}$ where $(1 + u Z)^{-1/u} + Z - 1$ produces a relative error of $3.2 \times 10^{-5}$ in float64.
  - Three fit backends implemented:
    - Mantid `Fit` (`poly_gauss_coil.py:407-425`)
    - SasView `sasmodels` / `bumps` (`poly_gauss_coil.py:301-385`)
    - SciPy `curve_fit` (`poly_gauss_coil.py:80-205`)

---

### F-05: Surgical TOML Configuration Updater
- **Description**: Updates Mantid SANS V1 TOML configuration while preserving existing comments, indentation, ordering, and uncalibrated custom sections.
- **Status**: IMPLEMENTED
- **Epistemological Class**: FACT
- **Confidence**: HIGH
- **Evidence**:
  - `sans_auto_calibrate/io/toml_writer.py:230-360`: Implements `_update_with_tomlkit` parsing TOML into CST/AST.
  - Updates keys: `instrument.configuration.norm_monitor`, `trans_monitor`, `collimation_length`, `detector.configuration.rear_centre`, `detector.configuration.rear_scale`, `binning.wavelength`, `mask.mask_files`, `q_resolution`, `metadata`.
  - Tested in `tests/test_calibration.py:155-201` (`test_user_larmor_toml_preservation`), passing with full comment retention.

---

### F-06: 2Å Wavelength Slices
- **Description**: Generates $2.0\text{ \AA}$ wavelength slices across the active wavelength band (e.g. $[4.3, 16.5]\text{ \AA}$ produces 7 slices) to detect wavelength-dependent transmission or calibration errors.
- **Status**: IMPLEMENTED
- **Epistemological Class**: FACT
- **Confidence**: HIGH
- **Evidence**:
  - `sans_auto_calibrate/calibration/common.py:180-200`: `make_wavelength_slices(wav_min, wav_max, step=2.0)`.
  - `mantid_pipeline.py:756-785`: Invokes `ici.WavRangeReduction(wmin, wmax, ici.DefaultTrans)`.
  - `mock_pipeline.py:395-430`: Simulates wavelength slices.
  - `plotting.py:58-95`: Produces multi-curve log-log diagnostic plot `plot_wavelength_slices()`.
  - Verified in `tests/test_calibration.py:117-152`.

---

### F-07: 4-Sector Anisotropic Checks
- **Description**: Reduces data in 4 non-overlapping azimuthal sectors ($\phi = 0^\circ, 90^\circ, 180^\circ, 270^\circ$, opening angle $20^\circ$, no mirror) to detect sample or instrument anisotropy.
- **Status**: IMPLEMENTED
- **Epistemological Class**: FACT
- **Confidence**: HIGH
- **Evidence**:
  - `sans_auto_calibrate/calibration/common.py:202-230`: `make_anisotropic_sectors(opening_angle=20.0, step_angle=90.0, num_sectors=4)`.
  - `mantid_pipeline.py:787-825`: Invokes `ici.PhiRangeReduction(phi_min, phi_max, ici.DefaultTrans, mirror=False)`.
  - `mock_pipeline.py:432-475`: Simulates anisotropic sector data.
  - `plotting.py:98-135`: Produces comparison plot `plot_anisotropic_sectors()`.
  - Verified in `tests/test_calibration.py:117-152`.

---

### F-08: Auxiliary Data & Provenance Saving
- **Description**: Exports raw-like unsubtracted sample and can runs, ASCII transmission curve, and calibration metadata summary JSON.
- **Status**: IMPLEMENTED
- **Epistemological Class**: FACT
- **Confidence**: HIGH
- **Evidence**:
  - `sans_auto_calibrate/io/nxcansas.py:35-150`: Standard-compliant 1D/2D NXcanSAS HDF5 export (`save_1d_nxcansas`, `save_2d_nxcansas`).
  - `nxcansas.py:195-215`: ASCII transmission file export (`save_transmission_ascii`).
  - `common.py:255-270`: Structured metadata dump (`write_calibration_summary`).

---

### F-09: Conda Subprocess Isolation Runner
- **Description**: Executes Mantid workflows in an isolated Conda environment (`mantid_env`) or custom Python executable via subprocess CLI worker.
- **Status**: IMPLEMENTED
- **Epistemological Class**: FACT
- **Confidence**: HIGH
- **Evidence**:
  - `sans_auto_calibrate/reduction/runner.py:35-183`: `ReductionRunner` manages command generation, non-blocking stdout/stderr streaming, execution timeouts (`reduction_timeout_seconds`), and exit code parsing.
  - `sans_auto_calibrate/reduction/worker.py:15-60`: Standalone CLI worker entry point.
- **Scientific & Functional Risk**:
  - Worker subprocess is killed on timeout via `proc.kill()`, but spawned sub-processes within Conda or Mantid may become orphaned on Windows if process groups are not terminated cleanly.

---

### F-10: HTTP REST Trigger Server
- **Description**: Embedded multi-threaded HTTP server accepting JSON calibration jobs from instrument sequencers and dispatching notifications.
- **Status**: IMPLEMENTED
- **Epistemological Class**: FACT
- **Confidence**: HIGH
- **Evidence**:
  - `sans_auto_calibrate/ipc/server.py:40-312`:
    - Endpoints: `GET /health`, `GET /jobs`, `POST /jobs`, `GET /jobs/<job_id>`.
    - Blocking support: `?wait=true`.
    - Asynchronous notification: Webhook POST to `request.callback_url`.
    - Sequential job execution queue: `queue.Queue` processed by dedicated daemon worker thread.

---

### F-11: Standard-Library Sequencer Client
- **Description**: Zero-dependency Python client for instrument sequencer integration (`sans_sequencer`).
- **Status**: IMPLEMENTED
- **Epistemological Class**: FACT
- **Confidence**: HIGH
- **Evidence**:
  - `sans_auto_calibrate/ipc/client.py:20-191`: `ReducerClient` built exclusively with Python standard library (`urllib.request`, `json`, `threading`).
  - Supports blocking triggers, non-blocking polling, and ephemeral HTTP callback listeners (`CallbackListener`).

---

### F-12: Desktop PyQt GUI
- **Description**: Interactive desktop interface providing dataset list, manual reduction panel, embedded Matplotlib visualization, activity log, and status bar progress indicators.
- **Status**: IMPLEMENTED
- **Epistemological Class**: FACT
- **Confidence**: HIGH
- **Evidence**:
  - `sans_auto_calibrate/gui/main_window.py:45-539`: MainWindow coordinating UI tabs, server lifecycle, and background signal bridging.
  - `sans_auto_calibrate/gui/plot_widget.py:60-388`: Embedded Matplotlib canvas with 1D/2D views, log/linear toggles, and manual/auto range controls.
  - Tested in `tests/test_gui.py:15-65` (panel disabling during execution, progress text updates in status bar).

---

### F-13: Settings & Presets Configuration
- **Description**: Configuration management for paths, instrument calibration presets, fit ties, and reduction defaults.
- **Status**: PARTIAL / DEFECTIVE
- **Epistemological Class**: FACT
- **Confidence**: HIGH
- **Evidence**:
  - `sans_auto_calibrate/config.py:20-150`: Canonical instrument presets for ZOOM, LOQ, LARMOR, SANS2D.
  - `settings.json:1-60`:
    - **Defect**: Root `settings.json` specifies `"instrument": "LARMOR"`, but sets `"i0_expected": 52.4`, `"rg": 59.1`, and runs `55944-55947` (which belong to ZOOM, not LARMOR).
    - **Defect**: Contains machine-specific hardcoded paths: `C:/SANS_autocalibrate/...` and UNC network shares `\\isis\inst$\NDXLARMOR\...`.

---

### F-14: Legacy Root Prototype Scripts
- **Description**: Root procedural scripts used during early development.
- **Status**: PARTIAL / DEFECTIVE
- **Epistemological Class**: FACT
- **Confidence**: HIGH
- **Evidence**:
  - `Auto_TOML_Writer.py:1-371`: Contains unencapsulated top-level code, hardcoded paths, Mantid `Clean()` invocation order bug (lines 86-98), and uses destructive `toml.dump` instead of `tomlkit`.
  - `Masking_2D_data.py:1-55`: Fragmentary script ending in `#both_masked_ws = ?`.
  - `gauss_coil_fit_SANS_group.py:1-279`: Redundant exact duplicate of `sans_auto_calibrate/calibration/gauss_coil_fit_SANS_group.py`.
