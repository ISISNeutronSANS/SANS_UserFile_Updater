"""Unit tests for sans_auto_calibrate calibration pipelines, parameter lookups, and fitters."""

import numpy as np
import pytest

from sans_auto_calibrate.config import AppSettings, get_instrument_preset
from sans_auto_calibrate.models import CalibrationRequest
from sans_auto_calibrate.calibration.gauss_coil_fit_SANS_group import GaussCoilFactory
from sans_auto_calibrate.calibration.poly_gauss_coil import (
    fit_poly_gauss_coil_sasview,
    fit_poly_gauss_coil_scipy,
    get_gauss_coil_defaults,
    poly_gauss_coil_eval,
)
from sans_auto_calibrate.calibration.mock_pipeline import run_mock_calibration


def test_gauss_coil_factory_presets():
    """Verify that all ISIS SANS instruments have expected defaults from gauss_coil_fit_SANS_group."""
    zoom = GaussCoilFactory.get_defaults("ZOOM")
    assert zoom["I0"] == 52.4
    assert zoom["Rg"] == 59.1
    assert zoom["Mw_by_Mn"] == 1.03
    assert zoom["Qmin"] == 0.009
    assert zoom["Qmax"] == 0.15

    loq = GaussCoilFactory.get_defaults("LOQ")
    assert loq["I0"] == 55.4
    assert loq["Rg"] == 57.8

    larmor = GaussCoilFactory.get_defaults("LARMOR")
    assert larmor["I0"] == 55.8
    assert larmor["Rg"] == 58.8

    sans2d = GaussCoilFactory.get_defaults("SANS2D")
    assert sans2d["I0"] == 52.2
    assert sans2d["Rg"] == 58.6


def test_preset_lookup_integration():
    """Verify get_instrument_preset integrates gauss_coil_fit_SANS_group defaults."""
    for inst, (exp_i0, exp_rg) in {
        "ZOOM": (52.4, 59.1),
        "LOQ": (55.4, 57.8),
        "LARMOR": (55.8, 58.8),
        "SANS2D": (52.2, 58.6),
    }.items():
        p = get_instrument_preset(inst)
        assert p.i0_expected == exp_i0
        assert p.rg == exp_rg
        assert p.mw_by_mn == 1.03
        assert p.q1 == 0.009
        assert p.q2 == 0.15


def test_poly_gauss_coil_eval():
    """Test analytical evaluation of Schultz-Zimm polydisperse coil."""
    q = np.array([0.01, 0.05, 0.1])
    vals = poly_gauss_coil_eval(q, i0=52.4, rg=59.1, mw_by_mn=1.03, background=0.001)
    assert len(vals) == 3
    assert np.all(vals > 0)
    assert vals[0] > vals[1] > vals[2]  # monotonic decrease in Q


def test_sasview_fitting_with_lookup(tmp_path):
    """Test fitting with sasmodels using parameters looked up from gauss_coil_fit_SANS_group."""
    q = np.linspace(0.005, 0.2, 40)
    # Synthetic data scaled by 1.10
    defs = get_gauss_coil_defaults("ZOOM")
    y_true = poly_gauss_coil_eval(q, i0=defs["I0"] * 1.10, rg=defs["Rg"], mw_by_mn=defs["Mw_by_Mn"], background=0.002)
    dy = y_true * 0.03

    res = fit_poly_gauss_coil_sasview(
        q=q,
        intensity=y_true,
        intensity_err=dy,
        instrument="ZOOM",
    )
    assert res["backend"] == "sasview"
    assert np.isclose(res["scale_factor"], 1.10, atol=0.05)
    assert np.isclose(res["I0"], defs["I0"] * 1.10, rtol=0.05)
    assert res["Rg"] == defs["Rg"]
    assert res["Mw_by_Mn"] == defs["Mw_by_Mn"]
    assert res["chi2"] < 2.0


def test_mock_calibration_pipeline_sasview(tmp_path):
    """Run full calibration pipeline with sasview backend and verify artifacts."""
    settings = AppSettings(output_dir=str(tmp_path))
    req = CalibrationRequest(
        sample_run="55946",
        instrument="LARMOR",
        fit_backend="sasview",
        enable_auto_mask=False,
    )
    res = run_mock_calibration(req, settings, log=lambda m: None)
    assert res.status == "completed"
    assert res.fit_params["backend"] == "sasview"
    assert res.fit_params["I0_expected"] == 55.8
    assert res.fit_params["Rg"] == 58.8
    assert res.scale_factor is not None
    assert res.output_toml is not None
    assert "fit_plot" in res.artifacts["step_files"]
    assert "fit_curve" in res.artifacts["step_files"]


def test_wavelength_slices_and_anisotropic_sectors(tmp_path):
    """Verify generation of 2A wavelength slices and 4 anisotropic sectors (20 deg every 90 deg)."""
    from sans_auto_calibrate.calibration.common import make_wavelength_slices, make_anisotropic_sectors
    from pathlib import Path

    # Verify helper generation
    slices = make_wavelength_slices(4.3, 16.5, step=2.0)
    assert len(slices) == 7
    assert slices[0] == (4.3, 6.3)
    assert slices[1] == (6.3, 8.3)
    assert slices[-1] == (16.3, 16.5)

    sectors = make_anisotropic_sectors(opening_angle=20.0, step_angle=90.0, num_sectors=4)
    assert len(sectors) == 4
    assert sectors[0]["center"] == 0.0 and sectors[0]["phi_min"] == -10.0 and sectors[0]["phi_max"] == 10.0
    assert sectors[1]["center"] == 90.0 and sectors[1]["phi_min"] == 80.0 and sectors[1]["phi_max"] == 100.0
    assert sectors[2]["center"] == 180.0 and sectors[2]["phi_min"] == 170.0 and sectors[2]["phi_max"] == 190.0
    assert sectors[3]["center"] == 270.0 and sectors[3]["phi_min"] == 260.0 and sectors[3]["phi_max"] == 280.0

    # Run mock calibration with both enabled
    settings = AppSettings(output_dir=str(tmp_path))
    req = CalibrationRequest(
        sample_run="55946",
        instrument="ZOOM",
        enable_wavelength_slices=True,
        enable_anisotropic_sectors=True,
    )
    res = run_mock_calibration(req, settings, log=lambda m: None)

    assert res.status == "completed"
    wav_files = res.artifacts.get("wavelength_slices", [])
    assert len(wav_files) == 7
    for f in wav_files:
        assert Path(f).exists()

    sec_files = res.artifacts.get("anisotropic_sectors", [])
    assert len(sec_files) == 4
    for f in sec_files:
        assert Path(f).exists()

    # Verify PNG inspection plots
    assert "wavelength_slices_plot" in res.artifacts["step_files"]
    assert Path(res.artifacts["step_files"]["wavelength_slices_plot"]).exists()
    assert "anisotropic_sectors_plot" in res.artifacts["step_files"]
    assert Path(res.artifacts["step_files"]["anisotropic_sectors_plot"]).exists()


def test_user_larmor_toml_preservation(tmp_path):
    """Verify that updating USER_LARMOR.TOML only modifies relevant fields."""
    from pathlib import Path
    user_file = Path("USER_LARMOR.TOML")
    assert user_file.exists()

    settings = AppSettings(output_dir=str(tmp_path))
    req = CalibrationRequest(
        sample_run="103920",
        instrument="LARMOR",
        user_file=str(user_file),
        fit_backend="sasview",
    )
    res = run_mock_calibration(req, settings, log=lambda m: None)
    assert res.status == "completed"

    out_text = Path(res.output_toml).read_text(encoding="utf-8")

    # Verify comments and custom sections are preserved
    assert "# Sample Changer - normal offset is 0.32" in out_text
    assert "#Monitors to use" in out_text
    assert "# Negative indicates log" in out_text
    assert "# add in radius and wavelength cut to remove Bragg peaks from the sapphire window" in out_text
    assert "# do not comment delta_r out" in out_text
    assert "# Can be: Linear / Logarithmic / Polynomial" in out_text
    assert "#END OF FILE" in out_text
    assert "wavelength_cut = 3.0" in out_text
    assert "radius_cut = 0.3" in out_text
    assert "DIRECT_M1_9Feb24" in out_text
    assert "80tubeCalibration" in out_text
    assert "MASK_circular_20x20_8x8mm_07Dec2026.xml" in out_text
    assert "Polynomial" in out_text
    assert "polynomial_order = 3" in out_text
    assert "delta_r = 0.008" in out_text

    # Verify that rear_scale was updated in-place
    scale_lines = [l for l in out_text.splitlines() if l.strip().startswith("rear_scale =")]
    assert len(scale_lines) == 1
    # Initial scale in file was 0.012, should be updated
    assert "rear_scale = 0.012" not in out_text
    assert "rear_scale =" in scale_lines[0]

    # Verify that rear_centre was updated in-place
    centre_lines = [l for l in out_text.splitlines() if "rear_centre" in l and not l.strip().startswith("#")]
    assert len(centre_lines) == 1
    assert "rear_centre = {x=0.02, y=0.0}" not in out_text

