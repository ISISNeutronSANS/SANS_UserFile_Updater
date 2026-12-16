"""Data models for calibration requests, results, artifacts, and plottable datasets."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import uuid

import numpy as np


@dataclass
class CalibrationRequest:
    """Parameters describing a single triggered SANS calibration or reduction job.

    Compatible with ``SANSAutoReducer``'s ``ReductionRequest`` fields while adding
    beam-centre, polymer scale fit, TOML output, and 2D auto-masking parameters.
    """

    sample_run: str
    can_run: Optional[str] = None
    sample_trans: Optional[str] = None
    sample_direct: Optional[str] = None
    can_trans: Optional[str] = None
    can_direct: Optional[str] = None
    strategy: Optional[str] = None
    instrument: Optional[str] = None
    user_file: Optional[str] = None
    output_dir: Optional[str] = None
    output_prefix: Optional[str] = None
    output_toml: Optional[str] = None
    wavelength_min: Optional[float] = None
    wavelength_max: Optional[float] = None
    thickness: float = 1.0

    # Auto-masking inputs (Masking_2D_data.py)
    qc_run: Optional[str] = None
    flood_run: Optional[str] = None
    mask_upper_threshold: Optional[float] = None
    mask_lower_threshold: Optional[float] = None
    mask_normalize_proton_charge: Optional[bool] = None
    min_spec: Optional[int] = None
    max_spec: Optional[int] = None

    # Calibration pipeline toggles (None -> defer to AppSettings)
    enable_auto_mask: Optional[bool] = None
    enable_beam_centre: Optional[bool] = None
    enable_scale_fit: Optional[bool] = None
    enable_metadata_extraction: Optional[bool] = None

    # Beam centre overrides
    rlow: Optional[float] = None
    rupp: Optional[float] = None
    xstart: Optional[float] = None
    ystart: Optional[float] = None
    max_iter: Optional[int] = None

    # Polymer standard fit overrides
    q1: Optional[float] = None
    q2: Optional[float] = None
    i0_expected: Optional[float] = None
    rg: Optional[float] = None
    mw_by_mn: Optional[float] = None
    background: Optional[float] = None
    fit_ties: Optional[str] = None
    fit_module_name: Optional[str] = None
    fit_backend: Optional[str] = None  # "mantid", "sasview" / "sasmodels", or "scipy"

    # Wavelength slice & anisotropic sector analysis
    enable_wavelength_slices: Optional[bool] = None
    enable_anisotropic_sectors: Optional[bool] = None
    wavelength_slice_step: Optional[float] = None
    sector_opening_angle: Optional[float] = None
    sector_step_angle: Optional[float] = None

    # TOML overrides
    norm_monitor: Optional[str] = None
    trans_monitor: Optional[str] = None
    q_binning: Optional[str] = None
    wav_step: Optional[float] = None
    wav_type: Optional[str] = None

    extra_params: Dict[str, Any] = field(default_factory=dict)
    callback_url: Optional[str] = None
    job_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CalibrationRequest":
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid}
        # Allow auto_mask_only requests where flood_run or qc_run is provided as sample_run
        sample = filtered.get("sample_run")
        if sample is None or str(sample).strip() == "":
            fallback = filtered.get("flood_run") or filtered.get("qc_run")
            if fallback is not None and str(fallback).strip() != "":
                filtered["sample_run"] = str(fallback)
            else:
                raise ValueError("'sample_run' is required for a calibration/reduction request.")
        else:
            filtered["sample_run"] = str(sample)

        for key in (
            "can_run",
            "sample_trans",
            "sample_direct",
            "can_trans",
            "can_direct",
            "qc_run",
            "flood_run",
        ):
            if key in filtered and filtered[key] is not None:
                val = str(filtered[key]).strip()
                filtered[key] = val if val else None
        return cls(**filtered)


@dataclass
class CalibrationResult:
    """Outcome of a calibration/reduction job returned to the UI and calling process."""

    job_id: str
    status: str  # "queued", "running", "completed", "failed"
    sample_run: str
    strategy: str
    output_files: List[str] = field(default_factory=list)
    png_files: List[str] = field(default_factory=list)
    output_toml: Optional[str] = None
    mask_file: Optional[str] = None
    log_file: Optional[str] = None
    beam_centre: Optional[Dict[str, float]] = None
    scale_factor: Optional[float] = None
    rear_scale: Optional[float] = None
    fit_params: Dict[str, Any] = field(default_factory=dict)
    artifacts: Dict[str, Any] = field(default_factory=dict)
    message: str = ""
    error: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CalibrationResult":
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in data.items() if k in valid})


@dataclass
class ReducedDataset:
    """In-memory representation of a reduced 1D or 2D SANS dataset for plotting."""

    dataset_id: str
    label: str
    file_path: str
    ndim: int  # 1 for I(Q), 2 for I(Qx, Qy) or 2D detector map
    intensity: np.ndarray
    q: Optional[np.ndarray] = None
    intensity_err: Optional[np.ndarray] = None
    q_err: Optional[np.ndarray] = None
    qx: Optional[np.ndarray] = None
    qy: Optional[np.ndarray] = None
    q_units: str = "1/A"
    i_units: str = "1/cm"
    x_label: str = "Q"
    y_label: str = "I(Q)"
    data_type: str = "scattering"  # "scattering", "fit", "sample_unsubtracted", "can", "transmission", "detector_map"
    metadata: Dict[str, Any] = field(default_factory=dict)
