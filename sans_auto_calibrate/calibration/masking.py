"""Automatic 2D SANS detector masking (Quiet Counts upper & Flood/RT5 lower thresholds)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
import xml.etree.ElementTree as ET

import numpy as np

from sans_auto_calibrate.io.nxcansas import save_2d_nxcansas


@dataclass
class AutoMaskResult:
    """Outputs and diagnostics from automatic 2D detector mask determination."""

    mask_xml_path: str
    diagnostic_files: List[str]
    qc_masked_count: int
    flood_masked_count: int
    total_masked_count: int
    total_spectra: int
    upper_threshold: float
    lower_threshold: float
    proton_charge_normalized: bool = False
    qc_proton_charge: Optional[float] = None
    flood_proton_charge: Optional[float] = None


def _reshape_spectra_to_2d(values: np.ndarray) -> np.ndarray:
    """Reshape a 1D spectrum array into a near-square 2D detector image for visualization."""
    n = int(len(values))
    if n == 98304:
        # ZOOM rear detector is 256 x 384 (or 384 x 256)
        return values.reshape(256, 384)
    if n == 65536:
        return values.reshape(256, 256)
    if n == 16384:
        return values.reshape(128, 128)
    side = int(np.floor(np.sqrt(n)))
    while side > 1 and n % side != 0:
        side -= 1
    if side > 1:
        return values.reshape(side, n // side)
    return values.reshape(1, n)


def write_mantid_mask_xml(det_ids: List[int], output_path: Path) -> Path:
    """Write a Mantid-compatible detector mask XML file for ``det_ids``."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    root = ET.Element("detector-masking")
    group = ET.SubElement(root, "group")
    det_el = ET.SubElement(group, "detids")
    det_el.text = ",".join(str(int(d)) for d in det_ids)
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    tree.write(output_path, encoding="utf-8", xml_declaration=True)
    return output_path


def _detect_detector_spec_range(ws: Any, min_spec: Optional[int], max_spec: Optional[int]) -> Tuple[int, int]:
    n_hist = int(ws.getNumberHistograms())
    if min_spec is not None and max_spec is not None:
        return int(min_spec), min(int(max_spec), n_hist - 1)
    spec_info = ws.spectrumInfo()
    non_monitors = [i for i in range(n_hist) if not spec_info.isMonitor(i)]
    if not non_monitors:
        return 0, max(n_hist - 1, 0)
    return int(non_monitors[0]), int(non_monitors[-1])


def _extract_2d_and_mask_indices(ws_int: Any, masked_ws: Any, min_spec: int, max_spec: int) -> Tuple[np.ndarray, np.ndarray]:
    counts = np.array([float(ws_int.readY(i)[0]) for i in range(min_spec, max_spec + 1)], dtype=np.float64)
    spec_info = masked_ws.spectrumInfo()
    is_masked = np.array([bool(spec_info.isMasked(i)) for i in range(min_spec, max_spec + 1)], dtype=bool)
    return counts, is_masked


def _extract_ws_proton_charge(ws: Any) -> Optional[float]:
    try:
        run = ws.getRun()
        for prop in ("gd_prtn_chrg", "proton_charge"):
            if run.hasProperty(prop):
                val = float(run.getProperty(prop).value)
                if val > 0:
                    return val
    except Exception:
        pass
    return None


def run_mantid_auto_mask(
    *,
    qc_path: Optional[str],
    flood_path: Optional[str],
    output_dir: Path,
    prefix: str,
    upper_threshold: float = 5.0,
    lower_threshold: float = 70.0,
    normalize_by_proton_charge: bool = True,
    min_spec: Optional[int] = None,
    max_spec: Optional[int] = None,
    log: Optional[Callable[[str], None]] = None,
) -> AutoMaskResult:
    """Determine 2D detector masks inside Mantid from Quiet Counts & Flood/RT5 runs.

    Follows ``Masking_2D_data.py`` and combines both masks cleanly:
    - Quiet Counts: ``MaskDetectorsIf(..., Mode="SelectIf", Operator="GreaterEqual", Value=upper_threshold)``
    - Flood / RT5: ``MaskDetectorsIf(..., Mode="SelectIf", Operator="LessEqual", Value=lower_threshold)``
    - Combined mask: ``ExtractMask`` + ``BinaryOperateMasks(OperationType="OR")`` + ``SaveMask``.
    """
    from mantid.simpleapi import (  # type: ignore[import-not-found]
        BinaryOperateMasks,
        CloneWorkspace,
        ExtractMask,
        Integration,
        Load,
        MaskDetectorsIf,
        SaveMask,
        Scale,
    )

    def _log(msg: str) -> None:
        if log:
            log(msg)

    if not qc_path and not flood_path:
        raise ValueError("Auto-masking requires at least one of qc_run or flood_run.")

    output_dir.mkdir(parents=True, exist_ok=True)
    mask_xml_path = output_dir / f"{prefix}_auto_mask.xml"
    diagnostic_files: List[str] = []

    qc_mask_ws = None
    flood_mask_ws = None
    qc_masked_count = 0
    flood_masked_count = 0
    total_spectra = 0
    spec_range: Optional[Tuple[int, int]] = None
    qc_bool = None
    flood_bool = None
    qc_charge: Optional[float] = None
    flood_charge: Optional[float] = None

    if qc_path:
        _log(f"Auto-masking: loading Quiet Counts run '{qc_path}'")
        qc_ws = Load(Filename=qc_path, OutputWorkspace="_auto_mask_qc_raw")
        s_min, s_max = _detect_detector_spec_range(qc_ws, min_spec, max_spec)
        spec_range = (s_min, s_max)
        total_spectra = s_max - s_min + 1
        qc_int = Integration(InputWorkspace=qc_ws, OutputWorkspace="_auto_mask_qc_int")

        if normalize_by_proton_charge:
            qc_charge = _extract_ws_proton_charge(qc_ws)
            if qc_charge and qc_charge > 0:
                _log(f"Normalizing Quiet Counts by proton charge: {qc_charge:.4f} uA.h")
                Scale(
                    InputWorkspace=qc_int,
                    Factor=1.0 / qc_charge,
                    Operation="Multiply",
                    OutputWorkspace="_auto_mask_qc_int",
                )

        qc_sel = MaskDetectorsIf(
            InputWorkspace=qc_int,
            Mode="SelectIf",
            Operator="GreaterEqual",
            Value=float(upper_threshold),
            StartWorkspaceIndex=s_min,
            EndWorkspaceIndex=s_max,
            OutputWorkspace="_auto_mask_qc_sel",
        )
        qc_counts, qc_bool = _extract_2d_and_mask_indices(qc_int, qc_sel, s_min, s_max)
        qc_masked_count = int(np.sum(qc_bool))
        _log(f"Quiet Counts masked {qc_masked_count}/{total_spectra} spectra (>= {upper_threshold})")

        qc_mask_ws, _ = ExtractMask(InputWorkspace=qc_sel, OutputWorkspace="_auto_mask_qc_extracted")
        qc_2d = _reshape_spectra_to_2d(qc_counts)
        ny, nx = qc_2d.shape
        qc_h5 = output_dir / f"{prefix}_mask_qc_2d.h5"
        qc_units = "counts/uA.h" if qc_charge else "counts"
        save_2d_nxcansas(
            qc_h5,
            qx=np.arange(nx, dtype=np.float64),
            qy=np.arange(ny, dtype=np.float64),
            intensity=qc_2d,
            title=f"Quiet Counts 2D ({qc_masked_count} hot pixels >= {upper_threshold})",
            metadata={
                "data_type": "detector_map",
                "map_kind": "quiet_counts",
                "x_label": "Detector X",
                "y_label": "Detector Y",
                "threshold": upper_threshold,
                "masked_count": qc_masked_count,
                "proton_charge": qc_charge or 0.0,
            },
            q_units="px",
            i_units=qc_units,
        )
        diagnostic_files.append(str(qc_h5))

    if flood_path:
        _log(f"Auto-masking: loading Flood/RT5 run '{flood_path}'")
        fl_ws = Load(Filename=flood_path, OutputWorkspace="_auto_mask_flood_raw")
        s_min, s_max = spec_range if spec_range else _detect_detector_spec_range(fl_ws, min_spec, max_spec)
        total_spectra = s_max - s_min + 1
        fl_int = Integration(InputWorkspace=fl_ws, OutputWorkspace="_auto_mask_flood_int")

        if normalize_by_proton_charge:
            flood_charge = _extract_ws_proton_charge(fl_ws)
            if flood_charge and flood_charge > 0:
                _log(f"Normalizing Flood/RT5 by proton charge: {flood_charge:.4f} uA.h")
                Scale(
                    InputWorkspace=fl_int,
                    Factor=1.0 / flood_charge,
                    Operation="Multiply",
                    OutputWorkspace="_auto_mask_flood_int",
                )

        fl_sel = MaskDetectorsIf(
            InputWorkspace=fl_int,
            Mode="SelectIf",
            Operator="LessEqual",
            Value=float(lower_threshold),
            StartWorkspaceIndex=s_min,
            EndWorkspaceIndex=s_max,
            OutputWorkspace="_auto_mask_flood_sel",
        )
        fl_counts, flood_bool = _extract_2d_and_mask_indices(fl_int, fl_sel, s_min, s_max)
        flood_masked_count = int(np.sum(flood_bool))
        _log(f"Flood/RT5 masked {flood_masked_count}/{total_spectra} spectra (<= {lower_threshold})")

        flood_mask_ws, _ = ExtractMask(InputWorkspace=fl_sel, OutputWorkspace="_auto_mask_flood_extracted")
        fl_2d = _reshape_spectra_to_2d(fl_counts)
        ny, nx = fl_2d.shape
        fl_h5 = output_dir / f"{prefix}_mask_flood_2d.h5"
        fl_units = "counts/uA.h" if flood_charge else "counts"
        save_2d_nxcansas(
            fl_h5,
            qx=np.arange(nx, dtype=np.float64),
            qy=np.arange(ny, dtype=np.float64),
            intensity=fl_2d,
            title=f"Flood/RT5 2D ({flood_masked_count} dead/beamstop <= {lower_threshold})",
            metadata={
                "data_type": "detector_map",
                "map_kind": "flood",
                "x_label": "Detector X",
                "y_label": "Detector Y",
                "threshold": lower_threshold,
                "masked_count": flood_masked_count,
                "proton_charge": flood_charge or 0.0,
            },
            q_units="px",
            i_units=fl_units,
        )
        diagnostic_files.append(str(fl_h5))

    if qc_mask_ws is not None and flood_mask_ws is not None:
        combined_mask = BinaryOperateMasks(
            InputWorkspace1=qc_mask_ws,
            InputWorkspace2=flood_mask_ws,
            OperationType="OR",
            OutputWorkspace="_auto_mask_combined",
        )
        combined_bool = qc_bool | flood_bool
    elif qc_mask_ws is not None:
        combined_mask = CloneWorkspace(InputWorkspace=qc_mask_ws, OutputWorkspace="_auto_mask_combined")
        combined_bool = qc_bool
    else:
        combined_mask = CloneWorkspace(InputWorkspace=flood_mask_ws, OutputWorkspace="_auto_mask_combined")
        combined_bool = flood_bool

    SaveMask(InputWorkspace=combined_mask, OutputFile=str(mask_xml_path))
    total_masked = int(np.sum(combined_bool)) if combined_bool is not None else (qc_masked_count + flood_masked_count)
    _log(f"Combined mask saved to {mask_xml_path} ({total_masked}/{total_spectra} masked)")

    if combined_bool is not None:
        mask_2d = _reshape_spectra_to_2d(combined_bool.astype(np.float64))
        ny, nx = mask_2d.shape
        comb_h5 = output_dir / f"{prefix}_mask_combined_2d.h5"
        save_2d_nxcansas(
            comb_h5,
            qx=np.arange(nx, dtype=np.float64),
            qy=np.arange(ny, dtype=np.float64),
            intensity=mask_2d,
            title=f"Combined Detector Mask ({total_masked}/{total_spectra} masked)",
            metadata={
                "data_type": "detector_map",
                "map_kind": "combined_mask",
                "x_label": "Detector X",
                "y_label": "Detector Y",
                "masked_count": total_masked,
            },
            q_units="px",
            i_units="masked (0/1)",
        )
        diagnostic_files.append(str(comb_h5))

    return AutoMaskResult(
        mask_xml_path=str(mask_xml_path),
        diagnostic_files=diagnostic_files,
        qc_masked_count=qc_masked_count,
        flood_masked_count=flood_masked_count,
        total_masked_count=total_masked,
        total_spectra=total_spectra,
        upper_threshold=float(upper_threshold),
        lower_threshold=float(lower_threshold),
        proton_charge_normalized=bool(qc_charge or flood_charge),
        qc_proton_charge=qc_charge,
        flood_proton_charge=flood_charge,
    )


def run_mock_auto_mask(
    *,
    output_dir: Path,
    prefix: str,
    upper_threshold: float = 5.0,
    lower_threshold: float = 70.0,
    normalize_by_proton_charge: bool = True,
    seed: int = 42,
    shape: Tuple[int, int] = (96, 128),
    log: Optional[Callable[[str], None]] = None,
) -> AutoMaskResult:
    """Synthetic 2D auto-masking reproducing Quiet Counts & Flood/RT5 thresholding."""
    rng = np.random.default_rng(seed)
    ny, nx = shape
    output_dir.mkdir(parents=True, exist_ok=True)

    qc_charge = 15.0295 if normalize_by_proton_charge else None
    flood_charge = 15.0249 if normalize_by_proton_charge else None
    unit_str = "counts/uA.h" if normalize_by_proton_charge else "counts"

    # Synthetic Quiet Counts: Poisson low background + hot pixels & noisy edge column
    qc_img = rng.poisson(0.4, size=(ny, nx)).astype(np.float64)
    hot_y = rng.integers(0, ny, size=45)
    hot_x = rng.integers(0, nx, size=45)
    qc_img[hot_y, hot_x] = upper_threshold + rng.uniform(5.0, 50.0, size=45)
    qc_img[:, 0] = upper_threshold + 12.0  # noisy edge column

    # Synthetic Flood/RT5: smooth uniform illumination + central beamstop shadow + dead pixels
    yy, xx = np.mgrid[0:ny, 0:nx]
    cy, cx = ny / 2.0 - 2.0, nx / 2.0 + 3.0
    r2 = (yy - cy) ** 2 + (xx - cx) ** 2
    flood_img = 220.0 * np.exp(-r2 / (2.0 * (0.65 * nx) ** 2)) + rng.normal(0.0, 6.0, size=(ny, nx))
    flood_img = np.clip(flood_img, 0.0, None)
    # Beamstop shadow + arm
    beamstop = r2 < 7.5 ** 2
    arm = (np.abs(yy - cy) < 2.0) & (xx >= cx)
    flood_img[beamstop | arm] = rng.uniform(0.0, lower_threshold * 0.25, size=int(np.sum(beamstop | arm)))
    # Random dead pixels
    dead_y = rng.integers(0, ny, size=35)
    dead_x = rng.integers(0, nx, size=35)
    flood_img[dead_y, dead_x] = rng.uniform(0.0, lower_threshold * 0.4, size=35)

    qc_mask = qc_img >= float(upper_threshold)
    flood_mask = flood_img <= float(lower_threshold)
    combined_mask = qc_mask | flood_mask

    qc_count = int(np.sum(qc_mask))
    flood_count = int(np.sum(flood_mask))
    total_count = int(np.sum(combined_mask))
    total_spectra = int(ny * nx)

    # Convert masked pixel positions into 1-based detector IDs (starting at 1000001)
    det_ids = (1000001 + np.flatnonzero(combined_mask.ravel())).tolist()
    mask_xml_path = write_mantid_mask_xml(det_ids, output_dir / f"{prefix}_auto_mask.xml")

    qc_h5 = output_dir / f"{prefix}_mask_qc_2d.h5"
    save_2d_nxcansas(
        qc_h5,
        qx=np.arange(nx, dtype=np.float64),
        qy=np.arange(ny, dtype=np.float64),
        intensity=qc_img,
        title=f"Quiet Counts 2D ({qc_count} hot pixels >= {upper_threshold})",
        metadata={
            "data_type": "detector_map",
            "map_kind": "quiet_counts",
            "x_label": "Detector X",
            "y_label": "Detector Y",
            "threshold": upper_threshold,
            "masked_count": qc_count,
            "proton_charge": qc_charge or 0.0,
        },
        q_units="px",
        i_units=unit_str,
    )

    fl_h5 = output_dir / f"{prefix}_mask_flood_2d.h5"
    save_2d_nxcansas(
        fl_h5,
        qx=np.arange(nx, dtype=np.float64),
        qy=np.arange(ny, dtype=np.float64),
        intensity=flood_img,
        title=f"Flood/RT5 2D ({flood_count} dead/beamstop <= {lower_threshold})",
        metadata={
            "data_type": "detector_map",
            "map_kind": "flood",
            "x_label": "Detector X",
            "y_label": "Detector Y",
            "threshold": lower_threshold,
            "masked_count": flood_count,
            "proton_charge": flood_charge or 0.0,
        },
        q_units="px",
        i_units=unit_str,
    )

    comb_h5 = output_dir / f"{prefix}_mask_combined_2d.h5"
    save_2d_nxcansas(
        comb_h5,
        qx=np.arange(nx, dtype=np.float64),
        qy=np.arange(ny, dtype=np.float64),
        intensity=combined_mask.astype(np.float64),
        title=f"Combined Detector Mask ({total_count}/{total_spectra} masked)",
        metadata={
            "data_type": "detector_map",
            "map_kind": "combined_mask",
            "x_label": "Detector X",
            "y_label": "Detector Y",
            "masked_count": total_count,
        },
        q_units="px",
        i_units="masked (0/1)",
    )

    if log:
        norm_note = f" (normalized by proton charge: {qc_charge:.2f} uA.h)" if normalize_by_proton_charge else ""
        log(
            f"Mock auto-masking: QC masked {qc_count}, Flood masked {flood_count}, "
            f"Combined {total_count}/{total_spectra} -> {mask_xml_path.name}{norm_note}"
        )

    return AutoMaskResult(
        mask_xml_path=str(mask_xml_path),
        diagnostic_files=[str(qc_h5), str(fl_h5), str(comb_h5)],
        qc_masked_count=qc_count,
        flood_masked_count=flood_count,
        total_masked_count=total_count,
        total_spectra=total_spectra,
        upper_threshold=float(upper_threshold),
        lower_threshold=float(lower_threshold),
        proton_charge_normalized=bool(normalize_by_proton_charge),
        qc_proton_charge=qc_charge,
        flood_proton_charge=flood_charge,
    )
