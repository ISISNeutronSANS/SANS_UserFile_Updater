# TECHNICAL DEBT & RISK AUDIT: SANS Auto-Calibrate & UserFile Updater

This document compiles evidence-based technical debt, architectural hazards, numerical defects, and test deficiencies discovered during Phase 1 read-only audit.

---

## Technical Debt Item Matrix

| ID | Title | Category | Severity | Confidence | Affected Files |
|---|---|---|---|---|---|
| TD-01 | Discontinuous Analytical Derivative in `monoGaussCoil` | Scientific Defect | CRITICAL | HIGH | `gauss_coil_fit_SANS_group.py:86-88`, `sans_auto_calibrate/calibration/gauss_coil_fit_SANS_group.py:86-88` |
| TD-02 | Code Duplication of `gauss_coil_fit_SANS_group.py` | Maintainability | HIGH | HIGH | `gauss_coil_fit_SANS_group.py`, `sans_auto_calibrate/calibration/gauss_coil_fit_SANS_group.py` |
| TD-03 | Float64 Precision Loss in `poly_gauss_coil_eval` | Scientific Defect | HIGH | HIGH | `sans_auto_calibrate/calibration/poly_gauss_coil.py:33-47` |
| TD-04 | Unit Discrepancy in Slit Aperture Dimensions | Data Integrity | HIGH | HIGH | `mantid_pipeline.py:90-120`, `mock_pipeline.py:280-300`, `USER_LARMOR.TOML:68-71` |
| TD-05 | Incomplete Prototype Script `Masking_2D_data.py` | Technical Debt | MEDIUM | HIGH | `Masking_2D_data.py:1-55` |
| TD-06 | Hardcoded Configuration & Preset Discrepancy in `settings.json` | Functional Defect | HIGH | HIGH | `settings.json:1-60` |
| TD-07 | Top-Level Unencapsulated Code & Bug in `Auto_TOML_Writer.py` | Architectural Risk | MEDIUM | HIGH | `Auto_TOML_Writer.py:1-371` |
| TD-08 | Subprocess Orphan Risk on Windows | System Reliability | MEDIUM | MEDIUM | `sans_auto_calibrate/reduction/runner.py:138-160` |
| TD-09 | Absence of Real Mantid Integration & Error Regression Tests | Missing Verification | HIGH | HIGH | `tests/test_calibration.py`, `tests/test_gui.py` |
| TD-10 | Hardcoded UNC Paths and Network Latency Sensitivity | Portability / Robustness | MEDIUM | HIGH | `sans_auto_calibrate/config.py:175-180`, `settings.json:4-8` |
| TD-11 | Lack of Formal CI/CD Pipeline & Build Automation | DevOps / Practices | MEDIUM | HIGH | Repository root (No `.github/` or CI workflow) |

---

## Detailed Evidence & Action Recommendations

### TD-01: Discontinuous Analytical Derivative in `monoGaussCoil`
- **Description**: The analytical derivative with respect to $R_g$ for $Q^2 R_g^2 \ge 0.8$ contains an erroneous sign and spurious quadratic factor:
  $$\text{Code: } 4 Q^2 R_g \left( (e^{-x} - 1) \frac{-2/x - 1}{x^2} - \frac{2}{x} \right) = 4 Q^2 R_g \left( \frac{-(x+2)e^{-x} + x + 2 - 2x^2}{x^3} \right)$$
  whereas the true analytical derivative is:
  $$\text{Exact: } 4 Q^2 R_g \left( \frac{-(x+2)e^{-x} - x + 2}{x^3} \right)$$
- **Evidence**:
  - `sans_auto_calibrate/calibration/gauss_coil_fit_SANS_group.py:86-88`
  - Evaluating at $x = 0.8$: jump from $-0.454073$ ($x < 0.8$) to $+2.045910$ ($x \ge 0.8$), creating a discontinuity $\Delta = 2.500002$.
- **Severity**: CRITICAL
- **Confidence**: HIGH
- **Recommended Action**: Correct the analytical derivative expression to `4.0 * qval * qval * Rg * ((-(qr + 2.0) * math.exp(-qr) - qr + 2.0) / (qr ** 3))` or use central finite differences.
- **Required Verification**: Benchmark against sympy/mpmath analytical calculation and numerical central difference across $qr \in [0.01, 10.0]$ with relative tolerance $< 10^{-7}$.

---

### TD-02: Exact Code Duplication of `gauss_coil_fit_SANS_group.py`
- **Description**: `gauss_coil_fit_SANS_group.py` exists both at repository root (279 lines) and inside `sans_auto_calibrate/calibration/gauss_coil_fit_SANS_group.py` (279 lines). Both copies are bit-for-bit identical.
- **Evidence**: `git diff -w --no-index gauss_coil_fit_SANS_group.py sans_auto_calibrate/calibration/gauss_coil_fit_SANS_group.py` returns 0 differences.
- **Severity**: HIGH
- **Confidence**: HIGH
- **Recommended Action**: Remove the root duplicate and point all imports to `sans_auto_calibrate.calibration.gauss_coil_fit_SANS_group`. Keep a backward-compatible proxy import at root if required by external legacy Mantid scripts.
- **Required Verification**: Import test asserting identical symbols from both locations.

---

### TD-03: Float64 Precision Loss in `poly_gauss_coil_eval`
- **Description**: In `sans_auto_calibrate/calibration/poly_gauss_coil.py:33-47`, the small-$Z$ branch threshold is set at $Z < 10^{-5}$ and drops the $Z^2$ term. At $Z = 10^{-5}$, subtraction of $(1 + u Z)^{-1/u} + Z - 1$ experiences severe cancellation in float64, producing an error of $3.2 \times 10^{-5}$ ($0.0032\%$).
- **Evidence**: Direct evaluation at $Z = 10^{-5}, U = 0.03$ gives $1.00002854$ vs exact $0.99999647$.
- **Severity**: HIGH
- **Confidence**: HIGH
- **Recommended Action**: Raise the Taylor expansion threshold to $Z \le 10^{-4}$ and include the quadratic term $\frac{1 + 5U + 6U^2}{12} Z^2$ as done in `gauss_coil_fit_SANS_group.py`.
- **Required Verification**: Test evaluating $P(Z)$ continuously across $Z \in [10^{-8}, 10^{-2}]$ ensuring monotonicity and relative error $< 10^{-8}$.

---

### TD-04: Unit Discrepancy in Slit Aperture Dimensions
- **Description**: Raw NeXus logs store slit gap motors (`J2_VGAP`, `Sample_Height`) in millimetres (e.g. 20.0, 12.0). The Mantid SANS V1 TOML format expects apertures in metres (e.g. `USER_LARMOR.TOML` sets `h1=0.020, w1=0.020`). Currently, `mantid_pipeline.py` and `mock_pipeline.py` write raw values directly, potentially causing a $1000\times$ error in resolution calculation.
- **Evidence**: `USER_LARMOR.TOML:68-71` vs `mantid_pipeline.py:100-125` vs `mock_pipeline.py:280-300`.
- **Severity**: HIGH
- **Confidence**: HIGH
- **Recommended Action**: Implement explicit unit validation: values $> 0.5$ must be converted from millimetres to metres ($/ 1000.0$) before saving to TOML `[q_resolution]`.
- **Required Verification**: Unit test verifying that aperture dimensions written to TOML never exceed $0.5\text{ m}$.

---

### TD-05: Incomplete Prototype Script `Masking_2D_data.py`
- **Description**: Root script `Masking_2D_data.py` is an unfinished prototype that terminates at line 55 with `#both_masked_ws = ?`. It also assumes pre-loaded workspaces in the Mantid ADS (`mtd['ZOOM00057215']`).
- **Evidence**: `Masking_2D_data.py:55`.
- **Severity**: MEDIUM
- **Confidence**: HIGH
- **Recommended Action**: Wrap into a documented example script or CLI utility calling `sans_auto_calibrate.calibration.masking.run_mantid_auto_mask()`, or move to a `legacy/` directory.
- **Required Verification**: Execution check with `--help` or clean syntax validation.

---

### TD-06: Hardcoded Configuration & Preset Discrepancy in `settings.json`
- **Description**:
  1. `settings.json` specifies `"instrument": "LARMOR"`, but sets `"i0_expected": 52.4` and `"rg": 59.1` (which are ZOOM defaults, whereas LARMOR requires $I_0 = 55.8, R_g = 58.8$).
  2. Specifies run numbers `55944-55947` which are ZOOM run numbers.
  3. Contains hardcoded local machine paths: `"C:/SANS_autocalibrate/..."`.
- **Evidence**: `settings.json:2, 11-15, 27-28`.
- **Severity**: HIGH
- **Confidence**: HIGH
- **Recommended Action**: Fix `settings.json` presets to match the selected instrument; convert absolute paths to repository-relative defaults (`./USER_LARMOR.TOML`, `./calibration_output`).
- **Required Verification**: Settings validation test confirming internal consistency between instrument name, run numbers, and $I_0/R_g$ presets.

---

### TD-07: Top-Level Unencapsulated Code & Bug in `Auto_TOML_Writer.py`
- **Description**:
  1. Imperative procedural code runs immediately upon import or script execution.
  2. In `Auto_TOML_Writer.py:86-98`, `ici.Clean()` is called AFTER assigning the instrument and user file, wiping the configured reduction state.
  3. Uses standard `toml.dump` which strips comments and formatting from user files.
- **Evidence**: `Auto_TOML_Writer.py:1-45, 86-98`.
- **Severity**: MEDIUM
- **Confidence**: HIGH
- **Recommended Action**: Encapsulate into functions with an `if __name__ == '__main__':` guard, call `ici.Clean()` first, and delegate TOML writing to `sans_auto_calibrate.io.toml_writer`.
- **Required Verification**: Execution without unintended side effects upon import.

---

### TD-08: Subprocess Orphan Risk on Windows
- **Description**: In `sans_auto_calibrate/reduction/runner.py:138-160`, when a job times out, `proc.kill()` is invoked. On Windows, if `conda run` spawned child processes (Python/Mantid), killing the parent process does not reliably terminate the child process tree, potentially leaving orphaned background Mantid processes consuming memory.
- **Evidence**: `sans_auto_calibrate/reduction/runner.py:151`.
- **Severity**: MEDIUM
- **Confidence**: MEDIUM
- **Recommended Action**: Utilize Windows job objects or `taskkill /F /T /PID <pid>` to terminate the entire process tree on timeout.
- **Required Verification**: Timeout test verifying that child processes are cleanly terminated.

---

### TD-09: Absence of Real Mantid Integration & Error Regression Tests
- **Description**: The existing test suite (`tests/test_calibration.py`, `tests/test_gui.py`) consists of 8 tests that exclusively test the mock pipeline and synthetic data. There are zero automated tests for:
  1. Real Mantid pipeline execution (`run_mantid_calibration`).
  2. Error handling when runs or logs are missing.
  3. Invalid TOML syntax or corrupted HDF5 files.
  4. Webhook callback delivery failures.
- **Evidence**: `tests/test_calibration.py:1-201`.
- **Severity**: HIGH
- **Confidence**: HIGH
- **Recommended Action**: Introduce test suites with mocked Mantid SimpleAPI fixtures, negative error path tests, and end-to-end IPC failure tests.
- **Required Verification**: `pytest` coverage $> 85\%$.

---

### TD-10: Hardcoded UNC Paths and Network Latency Sensitivity
- **Description**: `settings.json` references `\\isis\inst$\NDXLARMOR\...`. When developer machines or CI agents are disconnected from the ISIS internal network, Windows SMB network timeouts cause multi-second stalls during path resolution.
- **Evidence**: `settings.json:4-8`, `sans_auto_calibrate/config.py:175-180`.
- **Severity**: MEDIUM
- **Confidence**: HIGH
- **Recommended Action**: Add offline/cached path resolution that detects unreachable UNC shares and skips them gracefully with an activity log warning.
- **Required Verification**: Benchmark startup and path check with offline network simulation.

---

### TD-11: Lack of Formal CI/CD Pipeline & Build Automation
- **Description**: The repository contains no continuous integration workflows (e.g. GitHub Actions, Azure Pipelines), pre-commit hooks, or code formatting/type-checking automation.
- **Evidence**: No `.github/` directory found in workspace root.
- **Severity**: MEDIUM
- **Confidence**: HIGH
- **Recommended Action**: Create GitHub Actions workflow (`.github/workflows/ci.yml`) running `ruff`, `mypy`, and `pytest` on push and pull requests.
- **Required Verification**: CI build execution passing cleanly.
