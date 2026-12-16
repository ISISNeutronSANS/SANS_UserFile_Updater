"""Unit tests for sans_auto_calibrate calibration pipelines, parameter lookups, and fitters."""

from pathlib import Path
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


def test_poly_gauss_coil_small_z_precision():
    """Test low-Z Taylor series continuity and agreement with direct calculation."""
    rg = 50.0
    u = 0.03
    mw = 1.0 + u
    # Test across z = 1e-4 boundary:
    # z = (q * rg)^2 / (1 + 2u) -> q = sqrt(z * (1 + 2u)) / rg
    z_below = 0.99e-4
    z_above = 1.01e-4
    q_below = np.sqrt(z_below * (1.0 + 2.0 * u)) / rg
    q_above = np.sqrt(z_above * (1.0 + 2.0 * u)) / rg

    val_below = poly_gauss_coil_eval(q_below, i0=1.0, rg=rg, mw_by_mn=mw, background=0.0)
    val_above = poly_gauss_coil_eval(q_above, i0=1.0, rg=rg, mw_by_mn=mw, background=0.0)

    # Must be continuous across the boundary with relative difference < 1e-5
    assert np.isclose(val_below, val_above, rtol=1e-5)
    assert val_below < 1.0
    assert val_above < val_below  # strictly decreasing


def test_mono_derivative_rg_continuity_and_accuracy():
    """Verify continuity of Debye analytical derivative across qr=0.8 boundary and against finite diff."""
    from sans_auto_calibrate.calibration.gauss_coil_fit_SANS_group import (
        _mono_first_derivative_rg,
        _mono_core_from_params,
    )

    class DummyParams:
        def __init__(self, rg):
            self.rg = rg
        def __call__(self, name):
            if name == "Rg":
                return self.rg
            return 0.0

    rg = 50.0
    params = DummyParams(rg)

    # Calculate q values corresponding to qr = 0.79999 and 0.80001
    q_below = np.sqrt(0.79999) / rg
    q_above = np.sqrt(0.80001) / rg

    d_below = _mono_first_derivative_rg(params, q_below)
    d_above = _mono_first_derivative_rg(params, q_above)

    # Must be negative (monotonically decreasing with Rg) and continuous across boundary
    assert d_below < 0.0
    assert d_above < 0.0
    assert np.isclose(d_below, d_above, rtol=1e-4)

    # Compare against central finite difference at qr = 1.0 (> 0.8)
    q_test = np.sqrt(1.0) / rg
    d_analytical = _mono_first_derivative_rg(params, q_test)

    h = 1e-4
    params_plus = DummyParams(rg + h)
    params_minus = DummyParams(rg - h)
    f_plus = _mono_core_from_params(params_plus, q_test)
    f_minus = _mono_core_from_params(params_minus, q_test)
    d_numerical = (f_plus - f_minus) / (2.0 * h)

    assert np.isclose(d_analytical, d_numerical, rtol=1e-4)


def test_gauss_coil_proxy_module():
    """Verify that root gauss_coil_fit_SANS_group proxy exports identical factory and presets."""
    import gauss_coil_fit_SANS_group as proxy_mod
    import sans_auto_calibrate.calibration.gauss_coil_fit_SANS_group as direct_mod

    assert proxy_mod.GaussCoilFactory is direct_mod.GaussCoilFactory
    assert proxy_mod._PRESETS == direct_mod._PRESETS
    assert proxy_mod._DEFAULT_BACKGROUND == direct_mod._DEFAULT_BACKGROUND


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


def test_aperture_normalization_mm(tmp_path):
    """Verify that aperture dimensions written to TOML are always in millimetres (mm)."""
    from sans_auto_calibrate.io.toml_writer import update_sans_toml, load_toml

    out_file = tmp_path / "test_apertures.toml"
    # Provide apertures in metres (<= 0.5) and one in mm (> 0.5)
    new_vals = {
        "h1": 0.020,  # 20 mm in metres
        "w1": 0.020,
        "h2": 0.008,  # 8 mm in metres
        "w2": 6.0,    # already in mm
    }
    update_sans_toml(None, out_file, new_vals, instrument="LARMOR")
    doc = load_toml(out_file)
    qres = doc["q_resolution"]
    assert qres["h1"] == 20.0
    assert qres["w1"] == 20.0
    assert qres["h2"] == 8.0
    assert qres["w2"] == 6.0


def test_auto_mask_proton_charge_normalization(tmp_path):
    """Verify that auto-masking normalizes counts by proton charge when requested."""
    from sans_auto_calibrate.calibration.masking import run_mock_auto_mask

    res_norm = run_mock_auto_mask(
        output_dir=tmp_path / "norm",
        prefix="test_norm",
        upper_threshold=5.0,
        lower_threshold=70.0,
        normalize_by_proton_charge=True,
    )
    assert res_norm.proton_charge_normalized is True
    assert res_norm.qc_proton_charge is not None
    assert res_norm.qc_proton_charge > 0.0

    res_raw = run_mock_auto_mask(
        output_dir=tmp_path / "raw",
        prefix="test_raw",
        upper_threshold=5.0,
        lower_threshold=70.0,
        normalize_by_proton_charge=False,
    )
    assert res_raw.proton_charge_normalized is False


def test_larmor_testdata_reduction(tmp_path):
    """Verify end-to-end mock calibration using LARMOR testdata and USER_263D_Changer_r100461.TOML."""
    from sans_auto_calibrate.io.toml_writer import load_toml

    larmor_toml = Path("tests/testdata/USER_263D_Changer_r100461.TOML")
    assert larmor_toml.exists()

    settings = AppSettings(
        instrument="LARMOR",
        user_file=str(larmor_toml),
        output_dir=str(tmp_path),
        data_search_dirs=["tests/testdata", "tests/testdata/rawdata"],
    )
    req = CalibrationRequest(
        instrument="LARMOR",
        sample_run="100464",
        can_run="100463",
        sample_trans="100462",
        can_trans="100461",
        user_file=str(larmor_toml),
        fit_backend="scipy",
    )
    res = run_mock_calibration(req, settings, log=lambda m: None)
    assert res.status == "completed"
    assert Path(res.output_toml).exists()

    # Check that output TOML preserved comments and updated calibration
    out_doc = load_toml(res.output_toml)
    assert out_doc["instrument"]["name"] == "LARMOR"
    assert "rear_scale" in out_doc["detector"]["configuration"]
    assert "rear_centre" in out_doc["detector"]["configuration"]


def test_legacy_scripts_deprecation():
    """Verify that importing legacy prototype scripts raises DeprecationWarning."""
    import warnings
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        import Auto_TOML_Writer  # noqa: F401
        import Masking_2D_data   # noqa: F401

    dep_warnings = [w for w in recorded if issubclass(w.category, DeprecationWarning)]
    assert len(dep_warnings) >= 2


