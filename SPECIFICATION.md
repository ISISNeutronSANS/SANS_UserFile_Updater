# FUNCTIONAL & SCIENTIFIC SPECIFICATION: SANS Auto-Calibrate

This document serves as the authoritative functional and scientific specification for `sans-auto-calibrate`, recovered in Phase 2 of the rehabilitation process following user guidance.

---

## 1. Instrument Scope & Default Configuration

### 1.1 Supported Instruments
- **Primary / Default Instrument**: **LARMOR**
- **Supported Instruments**: **LARMOR**, **ZOOM**, **LOQ**, **SANS2D**

### 1.2 Default Instrument Presets

| Parameter | LARMOR | ZOOM | LOQ | SANS2D | Unit | Description |
|---|---|---|---|---|---|---|
| `detector_string` | `rear` | `rear` | `merged` | `rear` | - | Target detector bank name |
| $I_0^{\text{expected}}$ | 55.8 | 52.4 | 55.4 | 52.2 | $\text{cm}^{-1}$ | Zero-angle polymer standard intensity |
| $R_g$ | 58.8 | 59.1 | 57.8 | 58.6 | $\text{\AA}$ | Polymer standard radius of gyration |
| $M_w/M_n$ | 1.03 | 1.03 | 1.03 | 1.03 | - | Polydispersity index |
| $Q_{\text{min}}$ ($q_1$) | 0.009 | 0.009 | 0.009 | 0.009 | $\text{\AA}^{-1}$ | Fit range lower bound |
| $Q_{\text{max}}$ ($q_2$) | 0.15 | 0.15 | 0.15 | 0.15 | $\text{\AA}^{-1}$ | Fit range upper bound |
| `fit_ties` | `Mw_by_Mn=1.03,Rg=58.8` | `Mw_by_Mn=1.03,Rg=59.1` | `Mw_by_Mn=1.03,Rg=57.8` | `Mw_by_Mn=1.03,Rg=58.6` | - | Mantid fit tie string |
| `wav_min` | 0.9 | 4.3 | 2.2 | 1.5 | $\text{\AA}$ | Reduction wavelength minimum |
| `wav_max` | 13.0 | 16.5 | 10.0 | 14.0 | $\text{\AA}$ | Reduction wavelength maximum |
| `wav_step` | 0.025 | 0.03 | 0.05 | 0.04 | $\text{\AA}$ / bin | Wavelength step size |
| `wav_type` | `Log` | `Log` | `Lin` | `Log` | - | Wavelength binning distribution |
| `norm_monitor` | `M1` | `M1` | `M1` | `M1` | - | Normalisation incident monitor |
| `trans_monitor` | `M4` | `M4` | `M3` | `M4` | - | Transmission monitor |
| `rlow` | 60.0 | 80.0 | 60.0 | 60.0 | $\text{mm}$ | Beam centre inner radius |
| `rupp` | 240.0 | 280.0 | 80.0 | 260.0 | $\text{mm}$ | Beam centre outer radius |
| `xstart` | -0.006 | -0.21 | 0.0 | -0.15 | $\text{m}$ | Initial beam centre X |
| `ystart` | 0.001 | -0.026 | 0.0 | -0.05 | $\text{m}$ | Initial beam centre Y |
| `mask_upper_threshold` | 5.0 | 5.0 | 5.0 | 5.0 | counts/$\mu\text{A}\cdot\text{h}$ or counts | Quiet counts upper threshold |
| `mask_lower_threshold` | 70.0 | 70.0 | 70.0 | 70.0 | counts/$\mu\text{A}\cdot\text{h}$ or counts | Flood detector lower threshold |

### 1.3 Default Test Run Identifiers (LARMOR Cycle 26_3)
- `sample_run`: `"100464"` (RT1 Polymer Standard SANS scattering)
- `can_run`: `"100463"` (Empty Beam SANS scattering)
- `sample_trans`: `"100462"` (RT1 Polymer Standard transmission)
- `can_trans`: `"100461"` (Empty Beam transmission)
- `sample_direct` / `can_direct`: `"100461"` (Empty Beam direct)

---

## 2. Dimensional Units & TOML Schema Specification

### 2.1 Aperture Dimensions in `[q_resolution]`
- **Rule**: All aperture dimensions (`h1`, `w1`, `h2`, `w2`) in the Mantid SANS V1 TOML configuration file MUST ALWAYS be expressed in **millimetres ($\text{mm}$)**.
- **Normalization Invariant**:
  - If aperture values extracted from NeXus logs or input parameters are in millimetres (e.g. $20.0, 12.0, 8.0, 6.0$), they are written directly.
  - If incoming values are expressed in metres (heuristically identified as $\le 0.5$, e.g. $0.020, 0.008$), the system MUST automatically convert them to millimetres:
    $$\text{val}_{\text{mm}} = \text{val}_{\text{m}} \times 1000.0$$
  - Aperture dimensions written to TOML `[q_resolution]` MUST NEVER be less than $0.5$ for standard beamline setups.

### 2.2 Summary of Physical Units Across All Tables

| Field Path | Target Schema Unit | Allowable Range | Conversion Action if Mismatched |
|---|---|---|---|
| `detector.configuration.rear_centre.x, y` | Metres ($\text{m}$) | $[-2.0, 2.0]$ | If $|x| > 2.0$, divide by $1000.0$ ($\text{mm} \to \text{m}$) |
| `q_resolution.h1, w1, h2, w2` | Millimetres ($\text{mm}$) | $[0.5, 200.0]$ | If value $\le 0.5$, multiply by $1000.0$ ($\text{m} \to \text{mm}$) |
| `instrument.configuration.collimation_length` | Metres ($\text{m}$) | $[0.5, 30.0]$ | Preserved in metres |
| `binning.wavelength.start, stop, step` | Angstroms ($\text{\AA}$) | $[0.1, 50.0]$ | Standard Angstroms |
| `binning.1d_reduction.binning` | $\text{\AA}^{-1}$ | $[0.001, 10.0]$ | Standard momentum transfer string |
| `detector.configuration.rear_scale` | Dimensionless | $(0.0, 10.0]$ | Absolute multiplier: $\text{scale}_{\text{new}} = \text{scale}_{\text{old}} / \text{scale\_factor}$ |

---

## 3. Scientific Calibration & Fitting Models

### 3.1 Polydisperse Gaussian Coil (polyGaussCoil)
Scattering intensity is described by the Schultz-Zimm polydisperse Gaussian coil form factor:
$$I(Q) = I_0 P(Q) + \text{Background}$$
$$U = \frac{M_w}{M_n} - 1, \quad Z = \frac{Q^2 R_g^2}{1 + 2U}$$
$$P(Q) = \begin{cases}
1 - \left( \frac{1 + 2U}{3} \right) Z + \left( \frac{1 + 5U + 6U^2}{12} \right) Z^2, & \text{if } Z \le 10^{-4} \\
\frac{2}{(1 + U) Z^2} \left[ (1 + U Z)^{-1/U} + Z - 1 \right], & \text{if } Z > 10^{-4} \text{ and } U > 10^{-8} \\
\frac{2}{Z^2} \left( e^{-Z} + Z - 1 \right), & \text{if } Z > 10^{-4} \text{ and } U \le 10^{-8} \text{ (Debye limit)}
\end{cases}$$

### 3.2 Monodisperse Gaussian Coil Derivative Correctness
The exact derivative of the Debye coil form factor with respect to $R_g$ ($qr = Q^2 R_g^2$) is:
$$\frac{\partial P}{\partial R_g} = 4 Q^2 R_g \cdot \frac{-(qr + 2) e^{-qr} - qr + 2}{qr^3} \quad (\text{for } qr \ge 0.8)$$
$$\frac{\partial P}{\partial R_g} = 2 Q^2 R_g \sum_{k=1}^7 k \cdot C_k \cdot (qr)^{k-1} \quad (\text{for } qr < 0.8)$$
The algebraic defect in `gauss_coil_fit_SANS_group.py` line 86 MUST be corrected to ensure continuity across $qr = 0.8$ with $\Delta < 10^{-6}$.

---

## 4. 2D Detector Auto-Masking Specification

### 4.1 Proton Charge Normalization
- When a Quiet Counts (QC) or Flood run is analyzed:
  1. Retrieve integrated total proton charge $Q_{\text{proton}}$ ($\mu\text{A}\cdot\text{h}$) from the workspace run logs (`gd_prtn_chrg` or `proton_charge`).
  2. If proton charge is available and $> 0$, normalized pixel intensity is:
     $$I_{\text{norm}}(i) = \frac{I_{\text{raw}}(i)}{Q_{\text{proton}}}$$
  3. If proton charge is unavailable, non-positive, or disabled via settings, raw counts are used with a logged warning.
- **Masking Rules**:
  - Hot pixel mask: $I_{\text{norm}}(i) \ge \Theta_{\text{upper}}$
  - Dead pixel / beamstop mask: $I_{\text{norm}}(i) \le \Theta_{\text{lower}}$
  - Combined mask: $\text{Mask}_{\text{QC}} \lor \text{Mask}_{\text{Flood}}$
- **Settings Accessibility**:
  - `mask_upper_threshold` (float, default: 5.0)
  - `mask_lower_threshold` (float, default: 70.0)
  - `normalize_by_proton_charge` (bool, default: True)
  MUST be exposed in `settings.json`, `AppSettings`, and editable via `SettingsDialog`.

---

## 5. Deprecation & Cleanup Policy

1. **`Auto_TOML_Writer.py`**:
   - Deprecated. Retained as a thin backward-compatible CLI script that issues a `DeprecationWarning` and delegates to `sans_auto_calibrate.calibration.mantid_pipeline`.
2. **`Masking_2D_data.py`**:
   - Deprecated. Retained as a thin CLI wrapper issuing a `DeprecationWarning` and delegating to `sans_auto_calibrate.calibration.masking`.
3. **`gauss_coil_fit_SANS_group.py` (root)**:
   - Replaced by a proxy importing directly from `sans_auto_calibrate.calibration.gauss_coil_fit_SANS_group` to maintain zero duplication while preserving legacy import compatibility.
