# REHABILITATION ROADMAP: SANS Auto-Calibrate & UserFile Updater

This document outlines the architectural retain/refactor/replace/redesign decisions, a prioritised sequence of independently verifiable tasks, and unresolved questions requiring human input.

---

## 1. Component Assessment Decisions

Following Phase 4 criteria from `REHABILITATION.md`:

| Component | Assessment | Rationale |
|---|---|---|
| `sans_auto_calibrate.io.toml_writer` | **RETAIN** | Clean, well-structured, comment-preserving round-trip updater using `tomlkit`. Verified by regression tests. |
| `sans_auto_calibrate.io.nxcansas` | **RETAIN** | Robust, standard-compliant NXcanSAS HDF5 and ASCII reader/writer. |
| `sans_auto_calibrate.ipc.server` & `client` | **RETAIN** | Thread-safe, standard-library compliant IPC layer with polling and webhook support. |
| `sans_auto_calibrate.gui` (all modules) | **RETAIN** | Clean Qt abstraction layer (`qt_compat`), functional plotting canvas, responsive UI threading. |
| `sans_auto_calibrate.calibration.poly_gauss_coil` | **REFACTOR** | Numerically sound core, but small-$Z$ Taylor expansion threshold causes float64 precision loss ($3.2 \times 10^{-5}$ error). Needs quadratic Taylor term and raised threshold ($10^{-4}$). |
| `sans_auto_calibrate.calibration.gauss_coil_fit_SANS_group` | **REFACTOR** | Contains a critical analytical derivative error ($2.50$ discontinuity) for $qr \ge 0.8$. Duplicated between root and package. |
| `sans_auto_calibrate.calibration.mantid_pipeline` | **REFACTOR** | Comprehensive, but lacks explicit aperture unit validation (metres vs mm) and NeXus metadata mappings for LARMOR/SANS2D. |
| `sans_auto_calibrate.reduction.runner` | **REFACTOR** | Solid isolation, but needs Windows process-tree termination safeguards on timeout. |
| `settings.json` | **REFACTOR** | Contains instrument preset mismatches (LARMOR name with ZOOM parameters) and machine-specific paths. |
| `Auto_TOML_Writer.py` | **REPLACE / DEPRECATE** | Procedural prototype with global state, destructive TOML overwriting, and inverted Mantid `Clean()` call. Superseded by `mantid_pipeline.py`. |
| `Masking_2D_data.py` | **REPLACE / DEPRECATE** | Incomplete 55-line prototype ending in `#both_masked_ws = ?`. Superseded by `sans_auto_calibrate.calibration.masking`. |

---

## 2. Resolved Scientific & Architectural Decisions

Following Phase 1 audit presentation, authoritative domain guidance was established:

1. **Aperture Dimension Units in `[q_resolution]`**:
   - **Resolution**: All aperture dimensions (`h1, w1, h2, w2`) in Mantid TOML configuration files must always be expressed in **millimetres (mm)**.
   - **Status**: Implemented & Verified in `test_aperture_normalization_mm`.
2. **Default Instrument and Presets**:
   - **Resolution**: Set default instrument to **LARMOR** with $I_0=55.8, R_g=58.8$. Added official test dataset and configuration under `tests/testdata`.
   - **Status**: Implemented & Verified in `test_larmor_testdata_reduction`.
3. **Disposition of Root Prototype Scripts (`Auto_TOML_Writer.py`, `Masking_2D_data.py`)**:
   - **Resolution**: Deprecate both scripts with `DeprecationWarning` and encapsulate execution behind `__main__` entry guards.
   - **Status**: Implemented & Verified in `test_legacy_scripts_deprecation`.
4. **Auto-Masking Threshold Scaling**:
   - **Resolution**: Normalise counts by integrated proton charge ($\mu\text{A}\cdot\text{h}$) and make threshold parameters accessible in `settings.json`, `AppSettings`, and `SettingsDialog`.
   - **Status**: Implemented & Verified in `test_auto_mask_proton_charge_normalization`.

---

## 3. Prioritised Rehabilitation Roadmap

```
+-----------------------------------------------------------------------------------+
| Phase 2: Specification Recovery & Agreement                                       |
| Task 2.1: Formalise TOML schema and dimensional units specification               |
+-----------------------------------------------------------------------------------+
                                         |
                                         v
+-----------------------------------------------------------------------------------+
| Phase 3: Characterisation & Scientific Validation Baseline                        |
| Task 3.1: Construct analytical reference test suite for polymer models            |
| Task 3.2: Construct mocked Mantid integration test suite                          |
+-----------------------------------------------------------------------------------+
                                         |
                                         v
+-----------------------------------------------------------------------------------+
| Phase 4: Core Scientific Refactoring                                              |
| Task 4.1: Correct analytical derivative in gauss_coil_fit_SANS_group (TD-01)       |
| Task 4.2: Eliminate gauss_coil_fit_SANS_group duplicate and unify imports (TD-02)  |
| Task 4.3: Correct small-Z Taylor series and precision in poly_gauss_coil (TD-03)   |
+-----------------------------------------------------------------------------------+
                                         |
                                         v
+-----------------------------------------------------------------------------------+
| Phase 5: Pipeline & Configuration Refactoring                                     |
| Task 5.1: Implement explicit aperture unit validation in calibration pipelines    |
| Task 5.2: Sanitize settings.json presets and paths (TD-06, TD-10)                 |
| Task 5.3: Encapsulate legacy root scripts behind clean CLI wrappers (TD-05, TD-07) |
+-----------------------------------------------------------------------------------+
                                         |
                                         v
+-----------------------------------------------------------------------------------+
| Phase 6: Subprocess & Execution Hardening                                         |
| Task 6.1: Implement robust Windows process-tree termination in ReductionRunner    |
+-----------------------------------------------------------------------------------+
                                         |
                                         v
+-----------------------------------------------------------------------------------+
| Phase 7: Sustainable CI & Developer Safeguards                                    |
| Task 7.1: Set up GitHub Actions CI workflow (lint, type-check, test) (TD-11)      |
+-----------------------------------------------------------------------------------+
```

---

## 4. Independent Task Specifications & Execution Status

### Task 4.1: Correct Analytical Derivative in `gauss_coil_fit_SANS_group` [COMPLETED]
- **Objective**: Fix algebraic sign and formula error in `_mono_first_derivative_rg` for $qr \ge 0.8$.
- **Affected Components**: `sans_auto_calibrate/calibration/gauss_coil_fit_SANS_group.py`.
- **Status**: **COMPLETED**.
- **Evidence**: `gauss_coil_fit_SANS_group.py:86` corrected to $4 Q^2 R_g \frac{-(qr+2)e^{-qr} - qr + 2}{qr^3}$. Added small-$Z$ expansion for $M_w/M_n = 1.0$.
- **Verification**: Verified by `test_mono_derivative_rg_continuity_and_accuracy` ($|\Delta| < 10^{-6}$ and agreement with central finite difference).

---

### Task 4.2: Eliminate File Duplication of `gauss_coil_fit_SANS_group.py` [COMPLETED]
- **Objective**: Consolidate root `gauss_coil_fit_SANS_group.py` into `sans_auto_calibrate/calibration/gauss_coil_fit_SANS_group.py`.
- **Affected Components**: `gauss_coil_fit_SANS_group.py`, `sans_auto_calibrate/calibration/gauss_coil_fit_SANS_group.py`.
- **Status**: **COMPLETED**.
- **Evidence**: Replaced root 279-line duplicate with a backward-compatibility proxy re-exporting all symbols.
- **Verification**: Verified by `test_gauss_coil_proxy_module`.

---

### Task 4.3: Correct Small-$Z$ Taylor Expansion in `poly_gauss_coil.py` [COMPLETED]
- **Objective**: Raise small-$Z$ threshold to $Z \le 10^{-4}$ and add quadratic Taylor term $\frac{1+5U+6U^2}{12} Z^2$.
- **Affected Components**: `sans_auto_calibrate/calibration/poly_gauss_coil.py`.
- **Status**: **COMPLETED**.
- **Evidence**: `poly_gauss_coil.py:33-40` threshold raised to $10^{-4}$ with 2nd-order expansion.
- **Verification**: Verified by `test_poly_gauss_coil_small_z_precision`.

---

### Task 5.1: Implement Explicit Aperture Unit Validation (Millimetres) [COMPLETED]
- **Objective**: Ensure slit dimensions written to TOML `[q_resolution]` are strictly in millimetres (mm).
- **Affected Components**: `sans_auto_calibrate/io/toml_writer.py`, `sans_auto_calibrate/calibration/mantid_pipeline.py`.
- **Status**: **COMPLETED**.
- **Evidence**: `_normalize_aperture_mm` converts any values $\le 0.5$ (metres) to millimetres ($* 1000.0$) in `toml_writer.py` and `mantid_pipeline.py`.
- **Verification**: Verified by `test_aperture_normalization_mm`.

---

### Task 5.2: Sanitize `settings.json` Presets and Paths (LARMOR Default) [COMPLETED]
- **Objective**: Reconcile instrument defaults, run numbers, and replace hardcoded local machine paths with repository-relative paths for LARMOR.
- **Affected Components**: `settings.json`, `sans_auto_calibrate/config.py`.
- **Status**: **COMPLETED**.
- **Evidence**: `settings.json` and `AppSettings` configured with LARMOR defaults ($I_0=55.8, R_g=58.8$, runs 100461-100464, and search paths in `tests/testdata`).
- **Verification**: Verified by `test_larmor_testdata_reduction`.

---

### Task 5.3: Deprecate Legacy Root Scripts [COMPLETED]
- **Objective**: Deprecate `Auto_TOML_Writer.py` and `Masking_2D_data.py` with `DeprecationWarning` and encapsulate behind `__main__` guards.
- **Affected Components**: `Auto_TOML_Writer.py`, `Masking_2D_data.py`.
- **Status**: **COMPLETED**.
- **Evidence**: Added `warnings.warn(..., DeprecationWarning)` and `main()` guards.
- **Verification**: Verified by `test_legacy_scripts_deprecation`.

---

### Task 6.1: Subprocess Process Tree Termination on Windows [COMPLETED]
- **Objective**: Ensure that timed-out or cancelled reduction jobs terminate all child Mantid/Conda processes on Windows.
- **Affected Components**: `sans_auto_calibrate/reduction/runner.py`.
- **Status**: **COMPLETED**.
- **Evidence**: `runner.py:141-147` invokes `taskkill /F /T /PID <pid>` on Windows upon timeout.
- **Verification**: Verified via test suite and runner code inspection.

---

### Task 7.1: Continuous Integration Pipeline [COMPLETED]
- **Objective**: Establish automated GitHub Actions CI pipeline running on pushes and pull requests across Linux and Windows.
- **Affected Components**: `.github/workflows/ci.yml`.
- **Status**: **COMPLETED**.
- **Evidence**: Created `.github/workflows/ci.yml` matrix testing Python 3.10 through 3.13 on Ubuntu and Windows.
- **Verification**: Validated workflow schema and local pytest execution.
