"""Shared parameter resolution and output helpers for calibration pipelines."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np

from sans_auto_calibrate.config import AppSettings, get_instrument_preset
from sans_auto_calibrate.models import CalibrationRequest


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sanitize_stem(stem: str) -> str:
    cleaned = stem.replace("/", "_").replace("\\", "_").strip()
    return cleaned or "sans_calibrated"


def sample_run_token(sample_run: str) -> str:
    raw = str(sample_run).strip()
    if "/" in raw or "\\" in raw or raw.lower().endswith((".nxs", ".raw", ".h5")):
        raw = Path(raw).stem
    return sanitize_stem(raw)


def run_output_dir(request: CalibrationRequest, settings: AppSettings) -> Path:
    base = Path(request.output_dir or settings.output_dir).expanduser().resolve()
    instrument = sanitize_stem((request.instrument or settings.instrument or "ZOOM").strip().upper())
    run_tok = sample_run_token(request.sample_run)
    if run_tok.upper().startswith(instrument.upper()):
        folder_name = run_tok
    else:
        folder_name = f"{instrument}_{run_tok}"
    out_dir = base / folder_name
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


@dataclass
class ResolvedCalibParams:
    """Merged calibration parameters from request -> settings -> instrument preset."""

    instrument: str
    detector_string: str
    strategy: str
    user_file: str
    wav_min: Optional[float]
    wav_max: Optional[float]
    wav_step: float
    wav_type: str
    q_binning: str
    norm_monitor: str
    trans_monitor: str
    thickness: float
    rlow: float
    rupp: float
    xstart: float
    ystart: float
    max_iter: int
    q1: float
    q2: float
    i0_expected: float
    rg: float
    mw_by_mn: float
    background: float
    fit_ties: str
    fit_module_name: Optional[str]
    fit_backend: str
    mask_upper_threshold: float
    mask_lower_threshold: float
    mask_normalize_proton_charge: bool
    min_spec: Optional[int]
    max_spec: Optional[int]
    enable_auto_mask: bool
    enable_beam_centre: bool
    enable_scale_fit: bool
    enable_metadata_extraction: bool
    enable_wavelength_slices: bool
    enable_anisotropic_sectors: bool
    wavelength_slice_step: float
    sector_opening_angle: float
    sector_step_angle: float


def resolve_calib_params(request: CalibrationRequest, settings: AppSettings) -> ResolvedCalibParams:
    """Resolve effective calibration parameters for a job."""
    instrument = (request.instrument or settings.instrument or "ZOOM").strip().upper()
    preset = get_instrument_preset(instrument)
    strategy = (request.strategy or settings.default_strategy or "auto_calibrate").strip()

    def _pick(req_val: Any, set_val: Any, fallback: Any = None) -> Any:
        if req_val is not None:
            return req_val
        if set_val is not None:
            return set_val
        return fallback

    enable_auto_mask = (
        request.enable_auto_mask
        if request.enable_auto_mask is not None
        else (strategy == "auto_mask_only" or settings.enable_auto_mask or bool(request.qc_run or request.flood_run))
    )
    if strategy == "auto_mask_only":
        enable_beam_centre = False
        enable_scale_fit = False
    elif strategy in ("standard_1d", "mock_1d"):
        enable_beam_centre = bool(request.enable_beam_centre) if request.enable_beam_centre is not None else False
        enable_scale_fit = bool(request.enable_scale_fit) if request.enable_scale_fit is not None else False
    else:
        enable_beam_centre = (
            request.enable_beam_centre if request.enable_beam_centre is not None else settings.enable_beam_centre
        )
        enable_scale_fit = (
            request.enable_scale_fit if request.enable_scale_fit is not None else settings.enable_scale_fit
        )

    enable_metadata_extraction = (
        request.enable_metadata_extraction
        if request.enable_metadata_extraction is not None
        else settings.enable_metadata_extraction
    )

    is_same_instrument = (instrument == (settings.instrument or "").strip().upper())
    set_i0 = settings.i0_expected if is_same_instrument else None
    set_rg = settings.rg if is_same_instrument else None
    set_mw = settings.mw_by_mn if is_same_instrument else None
    set_bg = settings.background if is_same_instrument else None
    set_q1 = settings.q1 if is_same_instrument else None
    set_q2 = settings.q2 if is_same_instrument else None
    set_ties = settings.fit_ties if is_same_instrument else None

    return ResolvedCalibParams(
        instrument=instrument,
        detector_string=preset.detector_string,
        strategy=strategy,
        user_file=(request.user_file or settings.user_file or "").strip(),
        wav_min=_pick(request.wavelength_min, settings.wavelength_min if is_same_instrument else None, preset.wav_min),
        wav_max=_pick(request.wavelength_max, settings.wavelength_max if is_same_instrument else None, preset.wav_max),
        wav_step=float(_pick(request.wav_step, settings.wav_step, preset.wav_step)),
        wav_type=str(_pick(request.wav_type, settings.wav_type, preset.wav_type)),
        q_binning=str(_pick(request.q_binning, settings.q_binning, preset.q_binning)),
        norm_monitor=str(_pick(request.norm_monitor, settings.norm_monitor, preset.norm_monitor)),
        trans_monitor=str(_pick(request.trans_monitor, settings.trans_monitor, preset.trans_monitor)),
        thickness=float(request.thickness if request.thickness and request.thickness > 0 else 1.0),
        rlow=float(_pick(request.rlow, settings.rlow if is_same_instrument else None, preset.rlow)),
        rupp=float(_pick(request.rupp, settings.rupp if is_same_instrument else None, preset.rupp)),
        xstart=float(_pick(request.xstart, settings.xstart if is_same_instrument else None, preset.xstart)),
        ystart=float(_pick(request.ystart, settings.ystart if is_same_instrument else None, preset.ystart)),
        max_iter=int(_pick(request.max_iter, settings.max_iter, preset.max_iter)),
        q1=float(_pick(request.q1, set_q1, preset.q1)),
        q2=float(_pick(request.q2, set_q2, preset.q2)),
        i0_expected=float(_pick(request.i0_expected, set_i0, preset.i0_expected)),
        rg=float(_pick(request.rg, set_rg, preset.rg)),
        mw_by_mn=float(_pick(request.mw_by_mn, set_mw, preset.mw_by_mn)),
        background=float(_pick(request.background, set_bg, preset.background)),
        fit_ties=str(_pick(request.fit_ties, set_ties, preset.fit_ties)),
        fit_module_name=request.fit_module_name,
        fit_backend=str(_pick(request.fit_backend, settings.fit_backend, "mantid")),
        mask_upper_threshold=float(
            _pick(request.mask_upper_threshold, settings.mask_upper_threshold, preset.mask_upper_threshold)
        ),
        mask_lower_threshold=float(
            _pick(request.mask_lower_threshold, settings.mask_lower_threshold, preset.mask_lower_threshold)
        ),
        mask_normalize_proton_charge=bool(
            _pick(request.mask_normalize_proton_charge, settings.mask_normalize_proton_charge, True)
        ),
        min_spec=request.min_spec,
        max_spec=request.max_spec,
        enable_auto_mask=bool(enable_auto_mask),
        enable_beam_centre=bool(enable_beam_centre),
        enable_scale_fit=bool(enable_scale_fit),
        enable_metadata_extraction=bool(enable_metadata_extraction),
        enable_wavelength_slices=bool(
            request.enable_wavelength_slices
            if request.enable_wavelength_slices is not None
            else settings.enable_wavelength_slices
        ),
        enable_anisotropic_sectors=bool(
            request.enable_anisotropic_sectors
            if request.enable_anisotropic_sectors is not None
            else settings.enable_anisotropic_sectors
        ),
        wavelength_slice_step=float(
            _pick(request.wavelength_slice_step, settings.wavelength_slice_step, 2.0)
        ),
        sector_opening_angle=float(
            _pick(request.sector_opening_angle, settings.sector_opening_angle, 20.0)
        ),
        sector_step_angle=float(
            _pick(request.sector_step_angle, settings.sector_step_angle, 90.0)
        ),
    )


def make_wavelength_slices(
    wav_min: float,
    wav_max: float,
    step: float = 2.0,
) -> List[Tuple[float, float]]:
    """Generate 2A (or custom step) wavelength slices across the used wavelength band."""
    slices: List[Tuple[float, float]] = []
    w = float(wav_min)
    w_end = float(wav_max)
    while w < w_end - 1e-4:
        w_next = min(w + step, w_end)
        slices.append((round(w, 2), round(w_next, 2)))
        w = w_next
    return slices


def make_anisotropic_sectors(
    opening_angle: float = 20.0,
    step_angle: float = 90.0,
    start_angle: float = 0.0,
    num_sectors: int = 4,
) -> List[Dict[str, Any]]:
    """Generate 4 sectors with 20 deg opening every 90 deg (no mirrored sectors)."""
    half_opening = opening_angle / 2.0
    sectors = []
    for i in range(num_sectors):
        center = start_angle + i * step_angle
        phi_min = center - half_opening
        phi_max = center + half_opening
        sectors.append({
            "center": center,
            "phi_min": phi_min,
            "phi_max": phi_max,
            "opening": opening_angle,
            "label": f"Sector {center:g}° (phi [{phi_min:g}°, {phi_max:g}°])",
            "stem_suffix": f"phi_{center:g}deg_{opening_angle:g}deg",
        })
    return sectors


def save_fit_curve_ascii(
    file_path: str | Path,
    q: np.ndarray,
    intensity: np.ndarray,
    title: str = "polyGaussCoil Fit",
    metadata: Optional[Dict[str, object]] = None,
) -> Path:
    """Save a 1D polymer fit curve as ASCII .dat loadable by ``load_reduced_dataset``."""
    target = Path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    header_lines = [
        f"title: {title}",
        "data_type: fit",
        "x_label: Q",
        "x_units: 1/A",
        "y_label: I(Q)",
        "y_units: 1/cm",
    ]
    if metadata:
        for k, v in metadata.items():
            header_lines.append(f"{k}: {v}")
    header_lines.append("Columns: Q(1/A)  I_fit(1/cm)")
    data = np.column_stack([np.asarray(q, dtype=np.float64), np.asarray(intensity, dtype=np.float64)])
    np.savetxt(target, data, header="\n".join(header_lines), comments="# ", fmt="%.8g")
    return target


def write_calibration_summary(path: str | Path, summary: Dict[str, Any]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return target
