# Release Notes: Rehabilitation v0.2.0

## Summary of Changes

This release completes Phase 2 through Phase 6 of the codebase rehabilitation described in `REHABILITATION.md` and guided by instrument scientist requirements.

### Scientific Fixes & Numerical Accuracy
- **Debye Monodisperse Gradient Correction**: Fixed the analytical derivative in `sans_auto_calibrate.calibration.gauss_coil_fit_SANS_group` for $Q^2 R_g^2 \ge 0.8$, eliminating a severe algebraic error and discontinuity ($\Delta = 2.50$) that previously caused optimizer gradient sign inversion.
- **Low-Z Taylor Series & Catastrophic Cancellation**: Upgraded `poly_gauss_coil_eval` in `sans_auto_calibrate.calibration.poly_gauss_coil` with a 2nd-order Taylor series expansion and raised cutoff threshold to $Z \le 10^{-4}$, eliminating float64 numerical precision loss at low $Q$.
- **Proton Charge Normalized Auto-Masking**: Implemented proton charge normalization for Quiet Counts and Flood detector auto-masking (`normalize_by_proton_charge=True`), with user-accessible count thresholds (`mask_upper_threshold`, `mask_lower_threshold`) exposed in `settings.json`, `AppSettings`, and `SettingsDialog`.

### Dimensional Units & Aperture Standardization
- **Millimetre Aperture Invariant**: Standardized Mantid SANS V1 TOML `[q_resolution]` aperture dimensions (`h1, w1, h2, w2`) to strictly use millimetres ($\text{mm}$). Input values expressed in metres are automatically normalized to millimetres.

### Instrument Defaults & Integration Data
- **LARMOR Default**: Configured **LARMOR** as the primary default instrument across `AppSettings`, `settings.json`, and UI presets.
- **Integration Test Data**: Integrated real LARMOR Cycle 26_3 test datasets (`100461`-`100464`) and configuration file `USER_263D_Changer_r100461.TOML` into `./tests/testdata`.
- **Slit Metadata Mapping**: Added explicit NeXus motor log mappings for LARMOR (`A1VGap`, `A1HGap`, `S1VGap`, `S1HGap`, `Bench_Lift`).

### Architecture & System Robustness
- **Deduplication**: Replaced duplicate root `gauss_coil_fit_SANS_group.py` with a backward-compatible proxy re-exporting from `sans_auto_calibrate.calibration.gauss_coil_fit_SANS_group`.
- **Deprecation**: Deprecated standalone procedural prototypes `Auto_TOML_Writer.py` and `Masking_2D_data.py`, encapsulating execution behind `__main__` entry points.
- **Windows Process Tree Cleanliness**: Enhanced `ReductionRunner` to terminate full process trees on Windows via `taskkill /F /T` upon job timeout.
- **Continuous Integration**: Added multi-platform GitHub Actions CI pipeline (`.github/workflows/ci.yml`) testing Python 3.10 through 3.13 on Ubuntu and Windows.
