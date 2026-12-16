# SCIENTIFIC MODELS: Mathematical Specifications & Algorithmic Validation

This document provides the authoritative mathematical specifications, physical models, assumptions, numerical limits, parameter conventions, and scientific error assessments for `sans-auto-calibrate`.

---

## 1. Primary Polymer Standard Scattering Model (polyGaussCoil)

### 1.1 Physical Context
Calibration of absolute macroscopic differential scattering cross-section $\frac{d\Sigma}{d\Omega}(Q)$ ($\text{cm}^{-1}$) on ISIS SANS beamlines relies on partially deuterated polymer standard blends (e.g. blend of deuterated and protonated polystyrene). Over the low-to-intermediate $Q$ range ($Q \in [0.009, 0.15]\text{ \AA}^{-1}$), the standard behaves as an ensemble of non-interacting, Gaussian random coils following a Schultz-Zimm molecular weight distribution.

### 1.2 Mathematical Formulation
The intensity $I(Q)$ is modeled as:
$$I(Q) = I_0 \cdot P(Q) + \text{Background}$$

Where:
- $I_0 = I(Q=0)$ is the forward scattering intensity ($\text{cm}^{-1}$).
- $\text{Background}$ is a flat, $Q$-independent incoherent background ($\text{cm}^{-1}$).
- $P(Q)$ is the Schultz-Zimm normalized polydisperse form factor.

Define the polydispersity parameter $U$:
$$U = \frac{M_w}{M_n} - 1 \quad (\text{with } U \ge 0)$$

Define the dimensionless scaling variable $Z$:
$$Z = \frac{Q^2 R_g^2}{1 + 2U}$$
where $R_g$ is the radius of gyration ($\text{\AA}$).

For $U > 0$ (polydisperse case):
$$P(Q) = \frac{2}{(1 + U) Z^2} \left[ (1 + U Z)^{-1/U} + Z - 1 \right]$$

In the monodisperse Debye limit ($U \to 0$ or $M_w/M_n \to 1.0$):
$$P_{\text{Debye}}(Q) = \frac{2}{Z^2} \left( e^{-Z} + Z - 1 \right)$$
where $Z = Q^2 R_g^2$.

### 1.3 Asymptotic Limits & Taylor Expansions
1. **Guinier Regime ($Q \to 0$, $Z \to 0$)**:
   $$\lim_{Z \to 0} P(Q) = 1 - \frac{1}{3} Q^2 R_g^2 + \mathcal{O}(Q^4)$$
   Independent of polydispersity $U$, recovering the universal Guinier law.

2. **Porod Regime ($Q \to \infty$, $Z \to \infty$)**:
   $$P(Q) \sim \frac{2}{(1 + U) Z} \propto Q^{-2}$$
   Recovering the expected $Q^{-2}$ fractal mass dimension for a Gaussian coil.

3. **Taylor Series expansion for small $Z$ ($Z \ll 1$)**:
   $$(1 + U Z)^{-1/U} = 1 - Z + \frac{1 + U}{2} Z^2 - \frac{(1 + U)(1 + 2U)}{6} Z^3 + \frac{(1 + U)(1 + 2U)(1 + 3U)}{24} Z^4 + \dots$$
   Substituting into $P(Q)$:
   $$P(Q) = 1 - \left( \frac{1 + 2U}{3} \right) Z + \left( \frac{1 + 5U + 6U^2}{12} \right) Z^2 - \dots$$

---

## 2. Numerical Discrepancies & Confirmed Defects

### 2.1 DEFECT-01: Severe Algebraic Error in Analytical Derivative of Monodisperse Coil
- **Location**: `sans_auto_calibrate/calibration/gauss_coil_fit_SANS_group.py:86-88` (and identical root `gauss_coil_fit_SANS_group.py:86-88`).
- **Implemented Code**:
  ```python
  def _mono_first_derivative_rg(get_param_value, qval):
      Rg = get_param_value("Rg")
      qr = qval * qval * Rg * Rg
      if qr < 0.8:
          ...
          return 2.0 * qval * qval * Rg * ((((((C7 * qr + C6) * qr + C5) * qr + C4) * qr + C3) * qr + C2) * qr + C1)
      return 4.0 * qval * qval * Rg * ((math.exp(-qr) - 1.0) * (-2.0 / qr - 1.0) / (qr * qr) - 2.0 / qr)
  ```
- **Mathematical Derivation of the Error**:
  Let $f(x) = \frac{e^{-x} - 1 + x}{x^2}$. The form factor is $P(x) = 2 f(x)$ with $x = Q^2 R_g^2$.
  The true derivative with respect to $R_g$ is:
  $$\frac{\partial P}{\partial R_g} = 2 \frac{df}{dx} \frac{dx}{dR_g} = 2 \left( \frac{-(x+2)e^{-x} - x + 2}{x^3} \right) (2 Q^2 R_g) = 4 Q^2 R_g \left( \frac{-(x+2)e^{-x} - x + 2}{x^3} \right)$$
  In the implemented code, the bracketed term is written as:
  $$\left( (e^{-x} - 1) \frac{-2/x - 1}{x^2} - \frac{2}{x} \right) = \frac{-2(e^{-x}-1)}{x^3} - \frac{e^{-x}-1}{x^2} - \frac{2}{x} = \frac{-(x+2)e^{-x} + x + 2 - 2x^2}{x^3}$$
  Notice the erroneous sign on $+x$ and the spurious $-2x^2$ term in the numerator.
- **Empirical Numerical Impact**:
  At $x = 0.8$:
  - True $\frac{df}{dx} = -0.113518$ (monotonically negative).
  - Code expression for $x < 0.8$ at $0.799999$: $-0.454073$ ($= 4 \times -0.113518$).
  - Code expression for $x \ge 0.8$ at $0.800001$: **$+2.045910$** (flips sign to positive!).
  - Discontinuity at $x = 0.8$: **$\Delta = 2.500002$**.
- **Impact on Optimization**: If an unconstrained fit uses `monoGaussCoil` and crosses $Q^2 R_g^2 = 0.8$, the gradient step points in the exact opposite direction, producing numerical divergence or premature termination in Levenberg-Marquardt.

### 2.2 DEFECT-02: Float64 Catastrophic Cancellation in `poly_gauss_coil.py`
- **Location**: `sans_auto_calibrate/calibration/poly_gauss_coil.py:33-47`.
- **Implemented Code**:
  ```python
  small = z < 1e-5
  if np.any(small):
      p[small] = 1.0 - ((1.0 + 2.0 * u) / 3.0) * zs
  normal = ~small
  if np.any(normal):
      term = np.power(1.0 + u * zn, -1.0 / u)
      p[normal] = 2.0 * (term + zn - 1.0) / ((1.0 + u) * (zn ** 2))
  ```
- **Scientific Finding**:
  In standard 64-bit IEEE floating-point arithmetic, computing $(1 + u Z)^{-1/u} + Z - 1$ at $Z \approx 10^{-5}$ subtracts two quantities identical to 10 decimal places, losing significant digits:
  - At $Z = 10^{-5}$, exact $P(Z) = 0.99999647$; `poly_gauss_coil.py` direct formula gives $1.00002854$ (relative error $3.2 \times 10^{-5}$).
  - In `gauss_coil_fit_SANS_group.py`, the Taylor polynomial cutoff is set at $Z \le 10^{-4}$ using a 2nd-order expansion $1 - \frac{1+2U}{3} Z + \frac{1+5U+6U^2}{12} Z^2$, which maintains $10^{-9}$ relative precision.
- **Required Action**: Unify the Taylor expansion cutoff at $Z \le 10^{-4}$ and include the quadratic term $\frac{1+5U+6U^2}{12} Z^2$ across all modules.

---

## 3. Scale Factor Inversion & Detector Calibration

### 3.1 Mathematical Rule
The polymer standard has a known, calibrated theoretical zero-angle intensity $I_0^{\text{expected}}$:
- ZOOM: $I_0 = 52.4\text{ cm}^{-1}$, $R_g = 59.1\text{ \AA}$
- LOQ: $I_0 = 55.4\text{ cm}^{-1}$, $R_g = 57.8\text{ \AA}$
- LARMOR: $I_0 = 55.8\text{ cm}^{-1}$, $R_g = 58.8\text{ \AA}$
- SANS2D: $I_0 = 52.2\text{ cm}^{-1}$, $R_g = 58.6\text{ \AA}$

The measured sample cross-section is fitted over $[Q_{\text{min}}, Q_{\text{max}}]$ with fixed $R_g$ and $M_w/M_n = 1.03$ (ties: `"Mw_by_Mn=1.03,Rg=59.1"`).
The fit returns $I_0^{\text{fit}}$.
The empirical scaling discrepancy is:
$$\text{scale\_factor} = \frac{I_0^{\text{fit}}}{I_0^{\text{expected}}}$$

Mantid's reduction workflow multiplies the detector data by `rear_scale`. Therefore, to correct an over- or under-estimate, the updated scale is:
$$\text{rear\_scale}_{\text{new}} = \frac{\text{rear\_scale}_{\text{old}}}{\text{scale\_factor}}$$

### 3.2 Uncertainty Propagation
Given fitted standard error $\sigma_{I_0}$ from the covariance matrix:
$$\sigma_{\text{scale}} = \frac{\sigma_{I_0}}{I_0^{\text{expected}}}$$
$$\sigma_{\text{rear\_scale}} = \text{rear\_scale}_{\text{new}} \cdot \frac{\sigma_{\text{scale}}}{\text{scale\_factor}} = \frac{\text{rear\_scale}_{\text{old}}}{\text{scale\_factor}^2} \sigma_{\text{scale}}$$
*Status*: Currently $\sigma_{\text{scale}}$ is computed and logged, but $\sigma_{\text{rear\_scale}}$ is not serialized into the TOML metadata.

---

## 4. Dimensional Units & Aperture Inconsistencies

### 4.1 Unit Standards Matrix

| Parameter | Physical Quantity | Mantid V1 TOML Specification | NeXus Raw File Unit | Mock Pipeline / Script Unit |
|---|---|---|---|---|
| `rear_centre.x, y` | Detector beam centre | Metres ($\text{m}$) | Millimetres ($\text{mm}$) | Metres ($\text{m}$) |
| `h1, w1` | Source slit dimensions | Metres ($\text{m}$) | Millimetres ($\text{mm}$) | Millimetres ($\text{mm}$) / Metres |
| `h2, w2` | Sample slit dimensions | Metres ($\text{m}$) | Millimetres ($\text{mm}$) | Millimetres ($\text{mm}$) / Metres |
| `collimation_length` | Collimation distance | Metres ($\text{m}$) | Metres ($\text{m}$) | Metres ($\text{m}$) |
| `wavelength` | Neutron wavelength | Angstroms ($\text{\AA}$) | Angstroms ($\text{\AA}$) | Angstroms ($\text{\AA}$) |
| `binning` ($Q$) | Momentum transfer | $\text{\AA}^{-1}$ | $\text{\AA}^{-1}$ | $\text{\AA}^{-1}$ |
| `rear_scale` | Absolute scale multiplier | Dimensionless | Dimensionless | Dimensionless |

### 4.2 Ambiguity in Aperture Units
- In `USER_LARMOR.TOML:68-71`:
  ```toml
  h1=0.020
  w1=0.020
  h2=0.008
  w2=0.008
  ```
  These values are explicitly specified in **metres** ($20\text{ mm} \times 20\text{ mm}$ and $8\text{ mm} \times 8\text{ mm}$).
- In `Auto_TOML_Writer.py:200-220` and `mantid_pipeline.py:90-120`:
  `J2_VGAP` and `Sample_Height` extracted from ZOOM raw NeXus files are stored in **millimetres** (e.g. $20.0, 12.0$).
- When written directly to TOML without checking or conversion, the aperture sizes are written as `20.0`, resulting in a factor of $1000$ discrepancy if Mantid's resolution calculator interprets them as metres.
- *Recommendation*: Establish an explicit conversion policy: apertures extracted from NeXus in millimetres must be validated and converted to metres ($/ 1000.0$) if the TOML schema mandates metres.

---

## 5. Beam Centre Optimization & Convergence

- **Algorithm**: Minimum asymmetry search around the transmission beam centre using Mantid's `FindBeamCentre`.
- **Governing Principle**: Evaluates count differences across opposite detector quadrants or rings between $r_{\text{low}}$ and $r_{\text{upp}}$ (in millimetres). The optimal centre minimizes azimuthal asymmetry.
- **Starting Coordinates**:
  - If user file exists, `FindBeamCentre` is called with `xstart=None, ystart=None` so Mantid begins from the user file's existing `rear_centre`.
  - If no user file exists, instrument preset coordinates are used (`xstart=-0.21, ystart=-0.026` for ZOOM).
- **Coordinate Conversion Heuristic**:
  ```python
  if abs(bc_x) > 2.0:
      bc_x = bc_x / 1000.0
  ```
  `FindBeamCentre` returns coordinates in millimetres or metres depending on instrument definition files. The condition `|x| > 2.0` safely maps millimetres ($> 2.0\text{ mm}$) to metres, as physical ISIS detector active radii do not exceed $2\text{ m}$.

---

## 6. 2D Detector Auto-Masking Algorithm

1. **Quiet Counts Masking**:
   $$\text{Mask}_{\text{QC}}(i) = \left[ \int_{\text{all TOF}} C_{\text{QC}}(i, t)\,dt \ge \Theta_{\text{upper}} \right]$$
   Default $\Theta_{\text{upper}} = 5.0\text{ counts}$.
2. **Flood Detector Masking**:
   $$\text{Mask}_{\text{Flood}}(i) = \left[ \int_{\text{all TOF}} C_{\text{Flood}}(i, t)\,dt \le \Theta_{\text{lower}} \right]$$
   Default $\Theta_{\text{lower}} = 70.0\text{ counts}$.
3. **Composite Mask**:
   $$\text{Mask}_{\text{Combined}}(i) = \text{Mask}_{\text{QC}}(i) \lor \text{Mask}_{\text{Flood}}(i)$$
4. **XML Serialization**:
   Translates 0-based workspace indices or pixel coordinate rasters into 1-based Mantid Detector IDs:
   $$\text{detid} = \text{det\_base} + \text{index}$$
   Exported as `<detids>...</detids>` in `<detector-masking>`.
