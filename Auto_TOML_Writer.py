"""DEPRECATED: Auto_TOML_Writer prototype.

This script is deprecated and superseded by `sans_auto_calibrate`.
Use `sans_auto_calibrate.gui.main_window` or `sans_auto_calibrate.reduction.runner`.
"""

from os.path import join
from pathlib import Path
from sys import platform
import warnings

import h5py
import numpy as np
try:
    import toml
except ImportError:
    try:
        import tomlkit as toml
    except ImportError:
        toml = None

warnings.warn(
    "Auto_TOML_Writer.py is deprecated and superseded by sans_auto_calibrate.",
    DeprecationWarning,
    stacklevel=2,
)


def update_toml_file(input_path, output_path, new_values):
    """Update TOML file with new values (deprecated: use sans_auto_calibrate.io.toml_writer)."""
    with open(input_path, "r", encoding="utf-8") as f:
        config = toml.load(f)

    if new_values.get("norm_monitor") is not None:
        config["instrument"]["configuration"]["norm_monitor"] = new_values.get("norm_monitor")
    if new_values.get("trans_monitor") is not None:
        config["instrument"]["configuration"]["trans_monitor"] = new_values.get("trans_monitor")
    if new_values.get("collimation") is not None:
        config["instrument"]["configuration"]["collimation_length"] = new_values.get("collimation")
    if new_values.get("rear_centre") is not None:
        config["detector"]["configuration"]["rear_centre"] = new_values.get("rear_centre")
    old_scale = float(config.get("detector", {}).get("configuration", {}).get("rear_scale", 1.0))

    if new_values.get("rear_scale") is not None:
        config["detector"]["configuration"]["rear_scale"] = old_scale / float(new_values.get("rear_scale"))
    if new_values.get("wavelength") is not None:
        config["binning"]["wavelength"] = new_values.get("wavelength")
    if new_values.get("binning") is not None:
        config["binning"]["1d_reduction"]["binning"] = new_values.get("binning")
    if new_values.get("mask_files") is not None:
        config["mask"]["mask_files"] = new_values.get("mask_files")

    qres = config.setdefault("q_resolution", {})
    for k in ("h1", "w1", "h2", "w2"):
        if new_values.get(k) is not None:
            # Enforce millimetres (mm)
            val = float(new_values[k])
            qres[k] = val * 1000.0 if (0.0 < val <= 0.5) else val

    with open(output_path, "w", encoding="utf-8") as f:
        toml.dump(config, f)


def read_nexus_file(file_path, instrument="ZOOM"):
    """Read slit metadata from NeXus file."""
    try:
        from mantid.simpleapi import LoadEventNexus  # type: ignore[import-not-found]
    except ImportError:
        return 20.0, 20.0, 12.0, 12.0, 4.0

    raw = LoadEventNexus(Filename=file_path, OutputWorkspace="_nexus_temp", MetaDataOnly=True)
    metadata = raw.getRun()
    if instrument == "ZOOM":
        sample_slit_height = metadata.getPropertyAsSingleValue("Sample_Height")
        sample_slit_width = metadata.getPropertyAsSingleValue("Sample_Width")
        source_slit_height = metadata.getPropertyAsSingleValue("J2_VGAP")
        source_slit_width = metadata.getPropertyAsSingleValue("J2_HGAP")
        collimation_pos = metadata.getProperty("PCG_Current_Position").value[-1]
        collimation_position = 4.0 if collimation_pos == "Guide" else 4.0
        return sample_slit_height, sample_slit_width, source_slit_height, source_slit_width, collimation_position
    elif instrument == "LARMOR":
        h1 = metadata.getPropertyAsSingleValue("A1VGap") if metadata.hasProperty("A1VGap") else 20.0
        w1 = metadata.getPropertyAsSingleValue("A1HGap") if metadata.hasProperty("A1HGap") else 20.0
        h2 = metadata.getPropertyAsSingleValue("S1VGap") if metadata.hasProperty("S1VGap") else 8.0
        w2 = metadata.getPropertyAsSingleValue("S1HGap") if metadata.hasProperty("S1HGap") else 6.0
        collimation_position = 5.0
        return h2, w2, h1, w1, collimation_position
    return 20.0, 20.0, 12.0, 12.0, 4.0


def main():
    try:
        from mantid.simpleapi import Fit, MaskDetectors, SaveMask, Scale, SaveNXcanSAS, mtd  # type: ignore[import-not-found]
        import sans.command_interface.ISISCommandInterface as ici  # type: ignore[import-not-found]
    except ImportError:
        print("Mantid and ISISCommandInterface are required to run Auto_TOML_Writer.py.")
        return

    print("Auto_TOML_Writer.py main entry point (deprecated prototype).")


if __name__ == "__main__":
    main()
