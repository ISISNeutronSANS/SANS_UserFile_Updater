"""Application settings, instrument calibration presets, and path resolution."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Dict, List, Optional


DEFAULT_SETTINGS_PATH = Path(__file__).resolve().parent.parent / "settings.json"


@dataclass(frozen=True)
class InstrumentPreset:
    """Default calibration and reduction parameters for an ISIS SANS instrument."""

    instrument: str
    detector_string: str
    rlow: float
    rupp: float
    xstart: float
    ystart: float
    max_iter: int
    wav_min: float
    wav_max: float
    wav_step: float
    wav_type: str
    q1: float
    q2: float
    i0_expected: float
    rg: float
    mw_by_mn: float
    background: float
    fit_ties: str
    q_binning: str
    norm_monitor: str
    trans_monitor: str
    mask_upper_threshold: float = 5.0
    mask_lower_threshold: float = 70.0


INSTRUMENT_PRESETS: Dict[str, InstrumentPreset] = {
    "ZOOM": InstrumentPreset(
        instrument="ZOOM",
        detector_string="rear",
        rlow=80.0,
        rupp=280.0,
        xstart=-0.21,
        ystart=-0.026,
        max_iter=30,
        wav_min=4.3,
        wav_max=16.5,
        wav_step=0.03,
        wav_type="Log",
        q1=0.009,
        q2=0.15,
        i0_expected=52.4,
        rg=59.1,
        mw_by_mn=1.03,
        background=0.001,
        fit_ties="Mw_by_Mn=1.03,Rg=59.1",
        q_binning="0.005,-0.09,0.04,-0.04,0.8",
        norm_monitor="M1",
        trans_monitor="M4",
    ),
    "LOQ": InstrumentPreset(
        instrument="LOQ",
        detector_string="merged",
        rlow=60.0,
        rupp=80.0,
        xstart=0.323,
        ystart=0.325,
        max_iter=30,
        wav_min=2.7,
        wav_max=10.5,
        wav_step=0.03,
        wav_type="Log",
        q1=0.009,
        q2=0.15,
        i0_expected=55.4,
        rg=57.8,
        mw_by_mn=1.03,
        background=0.001,
        fit_ties="Mw_by_Mn=1.03,Rg=57.8",
        q_binning="0.005,-0.09,0.04,-0.04,0.8",
        norm_monitor="M1",
        trans_monitor="M4",
    ),
    "LARMOR": InstrumentPreset(
        instrument="LARMOR",
        detector_string="rear",
        rlow=60.0,
        rupp=240.0,
        xstart=-0.006,
        ystart=0.001,
        max_iter=30,
        wav_min=0.9,
        wav_max=13.0,
        wav_step=0.025,
        wav_type="Log",
        q1=0.009,
        q2=0.15,
        i0_expected=55.8,
        rg=58.8,
        mw_by_mn=1.03,
        background=0.001,
        fit_ties="Mw_by_Mn=1.03,Rg=58.8",
        q_binning="0.0045,-0.08,0.7",
        norm_monitor="M1",
        trans_monitor="M4",
    ),
    "SANS2D": InstrumentPreset(
        instrument="SANS2D",
        detector_string="rear",
        rlow=60.0,
        rupp=250.0,
        xstart=0.0,
        ystart=0.0,
        max_iter=30,
        wav_min=1.75,
        wav_max=16.5,
        wav_step=0.03,
        wav_type="Log",
        q1=0.009,
        q2=0.15,
        i0_expected=52.2,
        rg=58.6,
        mw_by_mn=1.03,
        background=0.001,
        fit_ties="Mw_by_Mn=1.03,Rg=58.6",
        q_binning="0.005,-0.09,0.04,-0.04,0.8",
        norm_monitor="M1",
        trans_monitor="M4",
    ),
}


def get_instrument_preset(instrument: str) -> InstrumentPreset:
    """Return the preset for ``instrument``, populated from gauss_coil_fit_SANS_group."""
    key = (instrument or "ZOOM").strip().upper()
    preset = INSTRUMENT_PRESETS.get(key, INSTRUMENT_PRESETS["ZOOM"])
    try:
        from sans_auto_calibrate.calibration.gauss_coil_fit_SANS_group import GaussCoilFactory
        defs = GaussCoilFactory.get_defaults(key)
        i0_val = float(defs.get("I0", preset.i0_expected))
        rg_val = float(defs.get("Rg", preset.rg))
        mw_val = float(defs.get("Mw_by_Mn", preset.mw_by_mn))
        bg_val = float(defs.get("Background", preset.background))
        q1_val = float(defs.get("Qmin", preset.q1))
        q2_val = float(defs.get("Qmax", preset.q2))
        return InstrumentPreset(
            instrument=preset.instrument,
            detector_string=preset.detector_string,
            rlow=preset.rlow,
            rupp=preset.rupp,
            xstart=preset.xstart,
            ystart=preset.ystart,
            max_iter=preset.max_iter,
            wav_min=preset.wav_min,
            wav_max=preset.wav_max,
            wav_step=preset.wav_step,
            wav_type=preset.wav_type,
            q1=q1_val,
            q2=q2_val,
            i0_expected=i0_val,
            rg=rg_val,
            mw_by_mn=mw_val,
            background=bg_val,
            fit_ties=f"Mw_by_Mn={mw_val},Rg={rg_val}",
            q_binning=preset.q_binning,
            norm_monitor=preset.norm_monitor,
            trans_monitor=preset.trans_monitor,
            mask_upper_threshold=preset.mask_upper_threshold,
            mask_lower_threshold=preset.mask_lower_threshold,
        )
    except Exception:
        return preset


@dataclass
class AppSettings:
    """Configuration for calibration paths, Mantid conda env, IPC server, and defaults."""

    # Instrument & ISIS SANS files
    instrument: str = "LARMOR"
    user_file: str = "tests/testdata/USER_263D_Changer_r100461.TOML"
    data_search_dirs: List[str] = field(
        default_factory=lambda: ["tests/testdata", "tests/testdata/rawdata"]
    )
    raw_data_dir: str = "tests/testdata/rawdata"
    run_filename_template: str = "auto"
    output_dir: str = "./calibration_output"

    # Default runs (LARMOR Cycle 26_3)
    default_sample_run: str = "100464"
    default_sample_trans: str = "100462"
    default_sample_direct: str = "100461"
    default_can_trans: str = "100461"
    default_can_direct: str = "100461"
    default_can_run: str = "100463"
    default_qc_run: str = ""
    default_flood_run: str = ""

    # Calibration & reduction defaults
    default_strategy: str = "auto_calibrate"
    wavelength_min: Optional[float] = 0.9
    wavelength_max: Optional[float] = 13.0
    wav_step: float = 0.025
    wav_type: str = "Log"
    q_binning: str = "0.0045,-0.08,0.7"
    norm_monitor: str = "M1"
    trans_monitor: str = "M4"

    # Beam centre finder
    rlow: float = 60.0
    rupp: float = 240.0
    xstart: float = -0.006
    ystart: float = 0.001
    max_iter: int = 30

    # Polymer standard fit (polyGaussCoil)
    q1: float = 0.009
    q2: float = 0.15
    i0_expected: float = 55.8
    rg: float = 58.8
    mw_by_mn: float = 1.03
    background: float = 0.001
    fit_ties: str = "Mw_by_Mn=1.03,Rg=58.8"
    fit_backend: str = "mantid"  # "mantid", "sasview" / "sasmodels", or "scipy"

    # Auto-masking thresholds (Masking_2D_data.py)
    mask_upper_threshold: float = 5.0
    mask_lower_threshold: float = 70.0
    mask_normalize_proton_charge: bool = True
    enable_auto_mask: bool = False
    enable_beam_centre: bool = True
    enable_scale_fit: bool = True
    enable_metadata_extraction: bool = True
    enable_wavelength_slices: bool = True
    enable_anisotropic_sectors: bool = True
    wavelength_slice_step: float = 2.0
    sector_opening_angle: float = 20.0
    sector_step_angle: float = 90.0

    # Output options
    save_nxcansas: bool = True
    save_nexus: bool = False
    save_transmission: bool = True
    save_unsubtracted_and_can: bool = True
    save_png_artifacts: bool = True
    custom_strategies_dir: str = ""

    # Mantid execution environment
    conda_env: str = "mantid_env"
    conda_executable: str = "conda"
    python_executable: str = ""
    use_mock_reducer: bool = False
    reduction_timeout_seconds: int = 600

    # IPC HTTP server
    server_host: str = "127.0.0.1"
    server_port: int = 8766

    # UI preferences
    auto_select_new_datasets: bool = True

    def format_run_filename(self, run_spec: str | int) -> str:
        """Format a numeric run identifier into an ISIS NeXus filename."""
        text = str(run_spec).strip()
        inst = (self.instrument or "ZOOM").strip().upper()
        tmpl = (self.run_filename_template or "auto").strip()
        if tmpl.lower() == "auto":
            if text.isdigit():
                return f"{inst}{int(text):08d}.nxs"
            return f"{inst}{text}.nxs"
        if "{run:" in tmpl and text.isdigit():
            return tmpl.format(instrument=inst, run=int(text))
        return tmpl.format(instrument=inst, run=text)

    def resolve_run_path(self, run_spec: Optional[str | int]) -> Optional[str]:
        """Resolve a run number or explicit file path to a formatted path."""
        if run_spec is None:
            return None
        text = str(run_spec).strip()
        if not text or text == "0":
            return None
        if "/" in text or "\\" in text or text.lower().endswith((".nxs", ".raw", ".h5")):
            return text
        filename = self.format_run_filename(text)
        raw_dir = (self.raw_data_dir or "").strip()
        if not raw_dir:
            return filename
        if "/" in raw_dir and "\\" not in raw_dir:
            return str(PurePosixPath(raw_dir) / filename)
        if "\\" in raw_dir and "/" not in raw_dir:
            return str(PureWindowsPath(raw_dir) / filename)
        return str(Path(raw_dir) / filename)

    def mantid_search_dirs_string(self) -> str:
        """Return semicolon-separated search directory string expected by Mantid ConfigService."""
        dirs = [d.strip() for d in self.data_search_dirs if d and d.strip()]
        if self.raw_data_dir and self.raw_data_dir.strip():
            if self.raw_data_dir.strip() not in dirs:
                dirs.append(self.raw_data_dir.strip())
        if self.user_file and self.user_file.strip():
            user_parent = str(Path(self.user_file).parent)
            if user_parent not in dirs:
                dirs.append(user_parent)
        return ";".join(dirs) + (";" if dirs else "")

    def apply_instrument_preset(self, instrument: str) -> None:
        """Update instrument-specific calibration parameters from built-in presets."""
        preset = get_instrument_preset(instrument)
        self.instrument = preset.instrument
        self.rlow = preset.rlow
        self.rupp = preset.rupp
        self.xstart = preset.xstart
        self.ystart = preset.ystart
        self.max_iter = preset.max_iter
        self.wavelength_min = preset.wav_min
        self.wavelength_max = preset.wav_max
        self.wav_step = preset.wav_step
        self.wav_type = preset.wav_type
        self.q1 = preset.q1
        self.q2 = preset.q2
        self.i0_expected = preset.i0_expected
        self.rg = preset.rg
        self.mw_by_mn = preset.mw_by_mn
        self.background = preset.background
        self.fit_ties = preset.fit_ties
        self.q_binning = preset.q_binning
        self.norm_monitor = preset.norm_monitor
        self.trans_monitor = preset.trans_monitor
        self.mask_upper_threshold = preset.mask_upper_threshold
        self.mask_lower_threshold = preset.mask_lower_threshold

    def to_dict(self) -> dict[str, Any]:
        """Serialize settings to a JSON-compatible dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppSettings":
        """Create AppSettings from a dictionary, ignoring unknown keys."""
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)

    def save(self, path: str | Path = DEFAULT_SETTINGS_PATH) -> Path:
        """Persist settings to a JSON file."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2)
        return target

    @classmethod
    def load(cls, path: str | Path = DEFAULT_SETTINGS_PATH) -> "AppSettings":
        """Load settings from JSON file; returns defaults if file does not exist."""
        target = Path(path)
        if not target.exists():
            return cls()
        with target.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            raise ValueError(f"Settings file {target} must contain a JSON object.")
        return cls.from_dict(data)
