"""Polydisperse Gaussian coil (polyGaussCoil) model and Mantid/SciPy fitters."""

from __future__ import annotations

import importlib
from typing import Dict, Optional, Tuple

import numpy as np


def poly_gauss_coil_eval(
    q: np.ndarray | float,
    i0: float,
    rg: float,
    mw_by_mn: float,
    background: float,
) -> np.ndarray:
    """Evaluate the polydisperse Gaussian coil scattering law.

    Implements the standard Schultz-Zimm polydisperse Gaussian coil model:
    ``U = Mw/Mn - 1``, ``Z = (Q * Rg)^2 / (1 + 2 * U)``,
    ``P(Q) = 2 * ((1 + U * Z)^(-1/U) + Z - 1) / ((1 + U) * Z^2)``,
    ``I(Q) = I0 * P(Q) + Background``.
    Handles ``Z -> 0`` and monodisperse ``U -> 0`` limits smoothly.
    """
    q_arr = np.asarray(q, dtype=np.float64)
    u = max(float(mw_by_mn) - 1.0, 0.0)
    rg_val = max(float(rg), 1e-12)
    z = (q_arr * rg_val) ** 2 / (1.0 + 2.0 * u)

    p = np.empty_like(z, dtype=np.float64)
    small = z <= 1e-4
    if np.any(small):
        zs = z[small]
        # Taylor expansion at Z -> 0: P(Z) ~ 1 - (1 + 2U)/3 * Z + (1 + 5U + 6U^2)/12 * Z^2
        c1 = (1.0 + 2.0 * u) / 3.0
        c2 = (1.0 + 5.0 * u + 6.0 * (u ** 2)) / 12.0
        p[small] = 1.0 - c1 * zs + c2 * (zs ** 2)

    normal = ~small
    if np.any(normal):
        zn = z[normal]
        if u < 1e-8:
            # Debye limit (U -> 0)
            p[normal] = 2.0 * (np.exp(-zn) + zn - 1.0) / (zn ** 2)
        else:
            term = np.power(1.0 + u * zn, -1.0 / u)
            p[normal] = 2.0 * (term + zn - 1.0) / ((1.0 + u) * (zn ** 2))

    return float(i0) * p + float(background)


def parse_ties_string(ties: Optional[str]) -> Dict[str, float]:
    """Parse Mantid-style ties like ``'Mw_by_Mn=1.03,Rg=59.1'`` into a dict."""
    parsed: Dict[str, float] = {}
    if not ties:
        return parsed
    for part in str(ties).split(","):
        part = part.strip()
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        try:
            parsed[k.strip()] = float(v.strip())
        except ValueError:
            continue
    return parsed


def fit_poly_gauss_coil_scipy(
    q: np.ndarray,
    intensity: np.ndarray,
    intensity_err: Optional[np.ndarray] = None,
    *,
    q1: float = 0.009,
    q2: float = 0.15,
    i0_init: float = 52.4,
    rg_init: float = 59.1,
    mw_by_mn_init: float = 1.03,
    background_init: float = 0.001,
    ties: Optional[str] = "Mw_by_Mn=1.03,Rg=59.1",
) -> Dict[str, object]:
    """Fit ``polyGaussCoil`` over ``[q1, q2]`` using ``scipy.optimize.curve_fit``."""
    from scipy.optimize import curve_fit

    q_arr = np.asarray(q, dtype=np.float64)
    y_arr = np.asarray(intensity, dtype=np.float64)
    mask = (
        np.isfinite(q_arr)
        & np.isfinite(y_arr)
        & (q_arr >= q1)
        & (q_arr <= q2)
        & (q_arr > 0)
        & (y_arr > 0)
    )

    sigma = None
    if intensity_err is not None:
        e_arr = np.asarray(intensity_err, dtype=np.float64)
        mask &= np.isfinite(e_arr) & (e_arr > 0)
        sigma = e_arr[mask]
    else:
        sigma = np.maximum(y_arr[mask] * 0.05, 1e-6)

    q_fit = q_arr[mask]
    y_fit = y_arr[mask]
    if len(q_fit) < 2:
        raise ValueError(f"Insufficient valid points ({len(q_fit)}) in Q range [{q1}, {q2}].")

    tied = parse_ties_string(ties)
    all_names = ["I0", "Rg", "Mw_by_Mn", "Background"]
    defaults = {
        "I0": float(i0_init),
        "Rg": tied.get("Rg", float(rg_init)),
        "Mw_by_Mn": tied.get("Mw_by_Mn", float(mw_by_mn_init)),
        "Background": tied.get("Background", float(background_init)),
    }
    bounds_map = {
        "I0": (1e-6, np.inf),
        "Rg": (1.0, 1e4),
        "Mw_by_Mn": (1.0, 20.0),
        "Background": (-10.0, 100.0),
    }

    free_names = [n for n in all_names if n not in tied]
    if not free_names:
        free_names = ["I0"]

    p0 = [defaults[n] for n in free_names]
    lb = [bounds_map[n][0] for n in free_names]
    ub = [bounds_map[n][1] for n in free_names]

    def _model(qv: np.ndarray, *free_vals: float) -> np.ndarray:
        params = dict(defaults)
        for name, val in zip(free_names, free_vals):
            params[name] = float(val)
        return poly_gauss_coil_eval(
            qv,
            i0=params["I0"],
            rg=params["Rg"],
            mw_by_mn=params["Mw_by_Mn"],
            background=params["Background"],
        )

    popt, pcov = curve_fit(
        _model,
        q_fit,
        y_fit,
        p0=p0,
        sigma=sigma,
        absolute_sigma=sigma is not None,
        bounds=(lb, ub),
        maxfev=5000,
    )

    final_params = dict(defaults)
    param_errors: Dict[str, float] = {n: 0.0 for n in all_names}
    perr = np.sqrt(np.maximum(np.diag(pcov), 0.0)) if pcov is not None else np.zeros(len(free_names))
    for name, val, err in zip(free_names, popt, perr):
        final_params[name] = float(val)
        param_errors[name] = float(err)

    y_calc = poly_gauss_coil_eval(
        q_fit,
        i0=final_params["I0"],
        rg=final_params["Rg"],
        mw_by_mn=final_params["Mw_by_Mn"],
        background=final_params["Background"],
    )
    denom = sigma if sigma is not None else np.maximum(np.abs(y_fit) * 0.05, 1e-6)
    dof = max(len(q_fit) - len(free_names), 1)
    chi2 = float(np.sum(((y_fit - y_calc) / denom) ** 2) / dof)

    return {
        "I0": final_params["I0"],
        "I0_err": param_errors["I0"],
        "scale_factor": final_params["I0"] / float(i0_init),
        "scale_err": param_errors["I0"] / float(i0_init),
        "Rg": final_params["Rg"],
        "Mw_by_Mn": final_params["Mw_by_Mn"],
        "Background": final_params["Background"],
        "Background_err": param_errors["Background"],
        "chi2": chi2,
        "q_fit": q_fit,
        "y_fit_curve": y_calc,
        "backend": "scipy",
    }


def get_gauss_coil_defaults(instrument: str) -> Dict[str, Any]:
    """Look up instrument-specific Gaussian coil parameters from gauss_coil_fit_SANS_group.py.

    Returns canonical defaults for the given instrument:
      {"I0": float, "Rg": float, "Mw_by_Mn": float, "Background": float,
       "Qmin": float, "Qmax": float, "Qbin": float, "fitparams": str, "tieparams": str}
    """
    key = (instrument or "ZOOM").strip().upper()
    try:
        from sans_auto_calibrate.calibration.gauss_coil_fit_SANS_group import GaussCoilFactory
        return GaussCoilFactory.get_defaults(key)
    except Exception:
        presets = {
            "LARMOR": {"I0": 55.8, "Rg": 58.8},
            "LOQ":    {"I0": 55.4, "Rg": 57.8},
            "ZOOM":   {"I0": 52.4, "Rg": 59.1},
            "SANS2D": {"I0": 52.2, "Rg": 58.6},
        }
        p = presets.get(key, {"I0": 52.4, "Rg": 59.1})
        return {
            "I0": p["I0"],
            "Rg": p["Rg"],
            "Mw_by_Mn": 1.03,
            "Background": 0.001,
            "Qmin": 0.009,
            "Qmax": 0.15,
            "Qbin": 0.002,
            "fitparams": f"I0={p['I0']},Mw_by_Mn=1.03,Background=0.001",
            "tieparams": "Mw_by_Mn=1.03",
        }


def fit_poly_gauss_coil_sasview(
    q: np.ndarray,
    intensity: np.ndarray,
    intensity_err: Optional[np.ndarray] = None,
    *,
    instrument: Optional[str] = None,
    q1: Optional[float] = None,
    q2: Optional[float] = None,
    i0_expected: Optional[float] = None,
    rg: Optional[float] = None,
    mw_by_mn: Optional[float] = None,
    background_init: Optional[float] = None,
    scale_init: float = 1.0,
) -> Dict[str, object]:
    """Fit reduced 1D data with SasView / sasmodels ``poly_gauss_coil`` model.

    Uses ``gauss_coil_fit_SANS_group.py`` as lookup for default expected parameters:
    - If instrument is specified and parameters (i0_expected, rg, mw_by_mn, etc.) are omitted,
      they are populated directly from ``gauss_coil_fit_SANS_group.GaussCoilFactory.get_defaults(instrument)``.
    - Model in sasmodels: ``poly_gauss_coil``.
    - Parameters ``i_zero``, ``rg``, and ``polydispersity`` are fixed to the given expected values.
    - ``scale`` and ``background`` of the model are fitted.
    - Fitting range is restricted to the expected [q1, q2] range (q_min and q_max).
    """
    try:
        from sasmodels.core import load_model
        from sasmodels.data import Data1D
        from sasmodels.bumps_model import Model, Experiment
        from bumps.names import FitProblem
        from bumps.fitters import fit
    except ImportError as exc:
        raise RuntimeError(
            "SasView / sasmodels or bumps is not installed. "
            "Install with: pip install sasmodels bumps sasdata"
        ) from exc

    # Look up defaults from gauss_coil_fit_SANS_group if needed
    defs = get_gauss_coil_defaults(instrument or "ZOOM")
    q1_val = float(q1 if q1 is not None else defs["Qmin"])
    q2_val = float(q2 if q2 is not None else defs["Qmax"])
    i0_val = float(i0_expected if i0_expected is not None else defs["I0"])
    rg_val = float(rg if rg is not None else defs["Rg"])
    mw_val = float(mw_by_mn if mw_by_mn is not None else defs["Mw_by_Mn"])
    bg_val = float(background_init if background_init is not None else defs["Background"])

    q_arr = np.asarray(q, dtype=np.float64)
    y_arr = np.asarray(intensity, dtype=np.float64)
    mask = (
        np.isfinite(q_arr)
        & np.isfinite(y_arr)
        & (q_arr >= q1_val)
        & (q_arr <= q2_val)
        & (q_arr > 0)
        & (y_arr > 0)
    )

    if intensity_err is not None:
        e_arr = np.asarray(intensity_err, dtype=np.float64)
        mask &= np.isfinite(e_arr) & (e_arr >= 0)
        sigma = np.where(e_arr[mask] > 0, e_arr[mask], np.maximum(y_arr[mask] * 0.05, 1e-6))
    else:
        sigma = np.maximum(y_arr[mask] * 0.05, 1e-6)

    q_fit = q_arr[mask]
    y_fit = y_arr[mask]
    if len(q_fit) < 2:
        raise ValueError(f"Insufficient valid points ({len(q_fit)}) in Q range [{q1_val}, {q2_val}].")

    data = Data1D(x=q_fit, y=y_fit, dy=sigma)
    kernel = load_model("poly_gauss_coil")

    # Parameters i_zero, rg, polydispersity are set to the given values from lookup
    model = Model(
        kernel,
        scale=float(scale_init),
        background=bg_val,
        i_zero=i0_val,
        rg=rg_val,
        polydispersity=mw_val,
    )

    # scale and background are fitted
    model.scale.range(1e-6, 1e4)
    model.background.range(-10.0, 100.0)

    experiment = Experiment(data=data, model=model)
    problem = FitProblem(experiment)

    fit_res = fit(problem, method="lm")

    fitted_scale = float(model.scale.value)
    fitted_background = float(model.background.value)

    scale_err = 0.0
    background_err = 0.0
    if hasattr(fit_res, "labels") and hasattr(fit_res, "dx"):
        for label, err in zip(fit_res.labels, fit_res.dx):
            if label == "scale":
                scale_err = float(err)
            elif label == "background":
                background_err = float(err)

    i0_fit = fitted_scale * i0_val
    i0_err = scale_err * i0_val
    chi2 = float(problem.chisq())

    # Calculated curve from sasmodels
    y_calc = np.asarray(experiment.theory(), dtype=np.float64)

    return {
        "I0": i0_fit,
        "I0_err": i0_err,
        "scale_factor": fitted_scale,
        "scale_err": scale_err,
        "Rg": rg_val,
        "Mw_by_Mn": mw_val,
        "Background": fitted_background,
        "Background_err": background_err,
        "chi2": chi2,
        "q_fit": q_fit,
        "y_fit_curve": y_calc,
        "backend": "sasview",
    }


def register_poly_gauss_coil(
    instrument: Optional[str] = None,
    module_name: Optional[str] = None,
) -> str:
    """Register ``polyGaussCoil`` / ``polyGaussCoil_<instrument>`` in Mantid's ``FunctionFactory``.

    1. Uses ``gauss_coil_fit_SANS_group.GaussCoilFactory.register_instrument(instrument)``.
    2. Then tries any external module name (e.g. ``gauss_coil_fit1_<instrument>``).
    3. Falls back to subscribing the built-in generic ``polyGaussCoil`` ``IFunction1D``.
    """
    if instrument:
        try:
            from sans_auto_calibrate.calibration.gauss_coil_fit_SANS_group import GaussCoilFactory
            GaussCoilFactory.register_instrument(instrument.strip().upper())
            return f"gauss_coil_fit_SANS_group:{instrument.strip().upper()}"
        except Exception:
            pass

    candidates = []
    if module_name:
        candidates.append(module_name)
    if instrument:
        candidates.append(f"gauss_coil_fit1_{instrument.strip().upper()}")

    for mod_name in candidates:
        try:
            mod = importlib.import_module(mod_name)
            reg_fn = getattr(mod, "register_fit_functions", None)
            if callable(reg_fn):
                reg_fn()
                return f"external:{mod_name}"
        except ImportError:
            continue

    from mantid.api import FunctionFactory, IFunction1D  # type: ignore[import-not-found]

    if "polyGaussCoil" in FunctionFactory.getFunctionNames():
        return "builtin:already_registered"

    defaults = get_gauss_coil_defaults(instrument or "ZOOM")

    class PolyGaussCoil(IFunction1D):
        def category(self):
            return "SANS"

        def init(self):
            self.declareParameter("I0", float(defaults["I0"]))
            self.declareParameter("Rg", float(defaults["Rg"]))
            self.declareParameter("Mw_by_Mn", float(defaults["Mw_by_Mn"]))
            self.declareParameter("Background", float(defaults["Background"]))

        def function1D(self, xvals):
            i0 = self.getParameterValue("I0")
            rg = self.getParameterValue("Rg")
            mw_by_mn = self.getParameterValue("Mw_by_Mn")
            bg = self.getParameterValue("Background")
            return poly_gauss_coil_eval(xvals, i0, rg, mw_by_mn, bg)

    FunctionFactory.subscribe(PolyGaussCoil)
    return "builtin:polyGaussCoil"
