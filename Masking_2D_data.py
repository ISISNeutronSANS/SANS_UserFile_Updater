"""DEPRECATED: Masking_2D_data prototype.

This script is deprecated and superseded by `sans_auto_calibrate.calibration.masking`.
Use `sans_auto_calibrate.calibration.masking.run_mantid_auto_mask` or the GUI / IPC trigger service.
"""

import warnings

warnings.warn(
    "Masking_2D_data.py is deprecated and superseded by sans_auto_calibrate.calibration.masking.",
    DeprecationWarning,
    stacklevel=2,
)


def main():
    try:
        from mantid.simpleapi import Integration, MaskDetectorsIf, mtd  # type: ignore[import-not-found]
    except ImportError:
        print("Mantid is required to run Masking_2D_data.py standalone.")
        return

    # Preload ZOOM dataset ZOOM00057215 (Quiet Counts 25_5)
    masking_threshold_upper = 5
    zoom_ws_name_qc = "ZOOM00057215"
    min_spec = 0
    max_spec = 98303

    if zoom_ws_name_qc in mtd:
        zoom_ws = mtd[zoom_ws_name_qc]
        zoom_ws_int = Integration(InputWorkspace=zoom_ws)
        MaskDetectorsIf(
            InputWorkspace=zoom_ws_int,
            Mode="SelectIf",
            Operator="GreaterEqual",
            Value=masking_threshold_upper,
            StartWorkspaceIndex=min_spec,
            EndWorkspaceIndex=max_spec,
        )

    # Preload ZOOM dataset ZOOM00058130 (RT5 26_1)
    masking_threshold_lower = 70
    zoom_ws_name_rt5 = "ZOOM00058130"

    if zoom_ws_name_rt5 in mtd:
        zoom_ws = mtd[zoom_ws_name_rt5]
        zoom_ws_int = Integration(InputWorkspace=zoom_ws)
        MaskDetectorsIf(
            InputWorkspace=zoom_ws_int,
            Mode="SelectIf",
            Operator="LessEqual",
            Value=masking_threshold_lower,
            StartWorkspaceIndex=min_spec,
            EndWorkspaceIndex=max_spec,
        )


if __name__ == "__main__":
    main()
