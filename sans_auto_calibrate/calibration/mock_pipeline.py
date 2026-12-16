"""Physics-realistic synthetic ISIS SANS calibration & auto-masking pipeline (no Mantid required)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np

from sans_auto_calibrate.calibration.common import (
    make_anisotropic_sectors,
    make_wavelength_slices,
    resolve_calib_params,
    run_output_dir,
    sample_run_token,
    sanitize_stem,
    save_fit_curve_ascii,
    utc_now,
    write_calibration_summary,
)
from sans_auto_calibrate.calibration.masking import run_mock_auto_mask
from sans_auto_calibrate.calibration.poly_gauss_coil import (
    fit_poly_gauss_coil_sasview,
    fit_poly_gauss_coil_scipy,
    poly_gauss_coil_eval,
)
from sans_auto_calibrate.config import AppSettings
from sans_auto_calibrate.io.nxcansas import (
    save_1d_nxcansas,
    save_transmission_ascii,
)
from sans_auto_calibrate.io.toml_writer import (
    create_default_sans_toml,
    dump_toml,
    load_toml,
    update_sans_toml,
)
from sans_auto_calibrate.models import CalibrationRequest, CalibrationResult
from sans_auto_calibrate.calibration.plotting import (
    plot_anisotropic_sectors,
    plot_polymer_fit,
    plot_wavelength_slices,
)

def run_mock_calibration(
    request: CalibrationRequest,
    settings: AppSettings,
    log: Callable[[str], None],
) -> CalibrationResult:
    """Run an end-to-end synthetic calibration workflow producing real TOML, HDF5, XML, and JSON files."""
    started = utc_now()
    params = resolve_calib_params(request, settings)
    out_dir = run_output_dir(request, settings)
    run_tok = sample_run_token(request.sample_run)
    prefix = sanitize_stem(request.output_prefix or f"{params.instrument}_{run_tok}_mock_cal")

    seed = abs(hash(f"{params.instrument}_{request.sample_run}_{request.can_run}")) % (2**32)
    rng = np.random.default_rng(seed)

    output_files: List[str] = []
    artifacts: Dict[str, Any] = {"step_files": {}}

    # Base TOML
    base_toml = params.user_file
    if not base_toml or not Path(base_toml).exists():
        generated_base = out_dir / f"{prefix}_base.toml"
        dump_toml(create_default_sans_toml(params.instrument), generated_base)
        base_toml = str(generated_base)
        output_files.append(base_toml)
        log(f"Mock: created base TOML template {generated_base.name}")
    artifacts["base_toml"] = base_toml

    base_cfg = load_toml(base_toml)
    initial_rear_scale = float(
        base_cfg.get("detector", {}).get("configuration", {}).get("rear_scale", 1.0)
    )

    # Step 0: Optional Auto-Masking
    mask_xml_path: Optional[str] = None
    mask_info: Dict[str, Any] = {}
    if params.enable_auto_mask:
        mask_res = run_mock_auto_mask(
            output_dir=out_dir,
            prefix=prefix,
            upper_threshold=params.mask_upper_threshold,
            lower_threshold=params.mask_lower_threshold,
            normalize_by_proton_charge=params.mask_normalize_proton_charge,
            seed=seed,
            log=log,
        )
        mask_xml_path = mask_res.mask_xml_path
        output_files.append(mask_xml_path)
        output_files.extend(mask_res.diagnostic_files)
        mask_info = {
            "mask_xml": mask_xml_path,
            "qc_masked_count": mask_res.qc_masked_count,
            "flood_masked_count": mask_res.flood_masked_count,
            "total_masked_count": mask_res.total_masked_count,
            "total_spectra": mask_res.total_spectra,
            "upper_threshold": mask_res.upper_threshold,
            "lower_threshold": mask_res.lower_threshold,
            "proton_charge_normalized": mask_res.proton_charge_normalized,
            "qc_proton_charge": mask_res.qc_proton_charge,
            "flood_proton_charge": mask_res.flood_proton_charge,
            "diagnostic_files": mask_res.diagnostic_files,
        }
        artifacts["mask"] = mask_info

    if params.strategy == "auto_mask_only":
        final_toml = request.output_toml or str(out_dir / f"{prefix}_masked.toml")
        if mask_xml_path:
            update_sans_toml(
                base_toml,
                final_toml,
                {"mask_files": [mask_xml_path]},
                instrument=params.instrument,
            )
            output_files.append(final_toml)
        summary_path = out_dir / f"{prefix}_calibration_summary.json"
        write_calibration_summary(
            summary_path,
            {
                "job_id": request.job_id,
                "instrument": params.instrument,
                "sample_run": request.sample_run,
                "strategy": params.strategy,
                "base_toml": base_toml,
                "output_toml": final_toml if mask_xml_path else None,
                "mask": mask_info,
                "step_files": artifacts["step_files"],
            },
        )
        output_files.append(str(summary_path))
        return CalibrationResult(
            job_id=request.job_id,
            status="completed",
            sample_run=request.sample_run,
            strategy=params.strategy,
            output_files=output_files,
            output_toml=final_toml if mask_xml_path else None,
            mask_file=mask_xml_path,
            artifacts=artifacts,
            message="Mock auto-masking completed.",
            started_at=started,
            completed_at=utc_now(),
            metadata={"mock": True, "instrument": params.instrument, "output_dir": str(out_dir)},
        )

    # Step 1: Simulated NeXus metadata extraction
    extracted_meta = {
        "h1": 20.0,
        "w1": 20.0,
        "h2": 12.0,
        "w2": 12.0,
        "collimation": 4.0,
        "detector_position": 4.0,
    } if params.enable_metadata_extraction else {}

    # Step 2: Initial 1D I(Q) (perturbed beam centre smearing + scale offset)
    log("STEP: Running Step 1 initial 1D reduction...")
    q = np.geomspace(0.005, 0.35, 110)
    true_scale_offset = float(request.extra_params.get("mock_scale_offset", 1.18))
    ideal_true = poly_gauss_coil_eval(q, params.i0_expected, params.rg, params.mw_by_mn, params.background)

    # Misaligned beam centre smears low-Q slightly
    smear_factor = 1.0 - 0.14 * np.exp(-((q / 0.015) ** 2))
    init_i = np.maximum(
        ideal_true * true_scale_offset * smear_factor + rng.normal(0.0, 0.015 * ideal_true),
        1e-4,
    )
    init_err = np.maximum(0.025 * init_i + 0.005 / np.sqrt(q), 0.003)

    init_h5 = out_dir / f"{prefix}_step1_initial_1D.h5"
    save_1d_nxcansas(
        init_h5,
        q=q,
        intensity=init_i,
        intensity_err=init_err,
        q_err=0.02 * q,
        title=f"{params.instrument} {request.sample_run} Step 1 Initial 1D",
        metadata={"sample_run": request.sample_run, "step": "initial", "data_type": "scattering"},
    )
    output_files.append(str(init_h5))
    artifacts["step_files"]["initial_1d"] = str(init_h5)

    # Step 3: Beam Centre Finder + Beam-Centred 1D
    beam_centre: Optional[Dict[str, float]] = None
    bc_i = init_i
    bc_err = init_err
    current_toml = base_toml
    if params.enable_beam_centre:
        log("STEP: Running Step 2 finding beam centre...")
        bc_x = round(params.xstart + float(rng.normal(0.0, 0.004)), 6)
        bc_y = round(params.ystart + float(rng.normal(0.0, 0.004)), 6)
        beam_centre = {"x": bc_x, "y": bc_y}
        log(f"Mock FindBeamCentre: x={bc_x:.6f}, y={bc_y:.6f}")

        step1_toml = str(out_dir / f"{prefix}_step1_beamcentre.toml")
        update_sans_toml(
            current_toml,
            step1_toml,
            {
                "rear_centre": beam_centre,
                "mask_files": [mask_xml_path] if mask_xml_path else None,
            },
            instrument=params.instrument,
        )
        current_toml = step1_toml
        output_files.append(step1_toml)

        log("STEP: Running Step 3 re-reducing with calibrated beam centre...")
        bc_i = np.maximum(
            ideal_true * true_scale_offset + rng.normal(0.0, 0.015 * ideal_true),
            1e-4,
        )
        bc_err = np.maximum(0.022 * bc_i + 0.004 / np.sqrt(q), 0.003)
        bc_h5 = out_dir / f"{prefix}_step2_beamcentre_1D.h5"
        save_1d_nxcansas(
            bc_h5,
            q=q,
            intensity=bc_i,
            intensity_err=bc_err,
            q_err=0.02 * q,
            title=f"{params.instrument} {request.sample_run} Step 2 Beam-Centred 1D",
            metadata={"sample_run": request.sample_run, "step": "beamcentre", "data_type": "scattering"},
        )
        output_files.append(str(bc_h5))
        artifacts["step_files"]["beamcentre_1d"] = str(bc_h5)

    # Step 4: Polymer Standard Fit (polyGaussCoil via SasView or SciPy)
    scale_factor: Optional[float] = None
    rear_scale_after: Optional[float] = initial_rear_scale
    fit_params: Dict[str, Any] = {}
    if params.enable_scale_fit:
        log("STEP: Sanitizing workspace and fitting polymer standard (polyGaussCoil)...")
        backend_choice = (params.fit_backend or "mantid").lower()
        if backend_choice in ("sasview", "sasmodels"):
            try:
                log(
                    f"Fitting polymer standard using SasView / sasmodels (poly_gauss_coil) "
                    f"in Q range [{params.q1}, {params.q2}] with i_zero={params.i0_expected}, "
                    f"rg={params.rg}, polydispersity={params.mw_by_mn} fixed; fitting scale and background."
                )
                fit_res = fit_poly_gauss_coil_sasview(
                    q,
                    bc_i,
                    bc_err,
                    instrument=params.instrument,
                    q1=params.q1,
                    q2=params.q2,
                    i0_expected=params.i0_expected,
                    rg=params.rg,
                    mw_by_mn=params.mw_by_mn,
                    background_init=params.background,
                )
            except Exception as exc:
                log(f"SasView fit failed ({exc}); falling back to SciPy fit.")
                fit_res = fit_poly_gauss_coil_scipy(
                    q,
                    bc_i,
                    bc_err,
                    q1=params.q1,
                    q2=params.q2,
                    i0_init=params.i0_expected,
                    rg_init=params.rg,
                    mw_by_mn_init=params.mw_by_mn,
                    background_init=params.background,
                    ties=params.fit_ties,
                )
        else:
            fit_res = fit_poly_gauss_coil_scipy(
                q,
                bc_i,
                bc_err,
                q1=params.q1,
                q2=params.q2,
                i0_init=params.i0_expected,
                rg_init=params.rg,
                mw_by_mn_init=params.mw_by_mn,
                background_init=params.background,
                ties=params.fit_ties,
            )

        i0_fit = float(fit_res["I0"])
        scale_factor = float(fit_res["scale_factor"])
        rear_scale_after = initial_rear_scale / scale_factor
        fit_params = {
            "I0_fit": i0_fit,
            "I0_err": float(fit_res.get("I0_err", 0.0)),
            "I0_expected": params.i0_expected,
            "Rg": float(fit_res["Rg"]),
            "Mw_by_Mn": float(fit_res["Mw_by_Mn"]),
            "Background": float(fit_res["Background"]),
            "q1": params.q1,
            "q2": params.q2,
            "scale_factor": scale_factor,
            "rear_scale_before": initial_rear_scale,
            "rear_scale_after": rear_scale_after,
            "chi2": float(fit_res["chi2"]),
            "backend": str(fit_res.get("backend", "scipy")),
        }
        log(
            f"Mock polyGaussCoil fit ({fit_params['backend']}): I0_fit={i0_fit:.4f}, scale_factor={scale_factor:.5f}, "
            f"rear_scale={rear_scale_after:.5f}"
        )
        fit_dat = out_dir / f"{prefix}_polymer_fit.dat"
        save_fit_curve_ascii(
            fit_dat,
            fit_res["q_fit"],
            fit_res["y_fit_curve"],
            title=f"{params.instrument} MOCK polyGaussCoil",
            metadata=fit_params,
        )
        output_files.append(str(fit_dat))
        artifacts["step_files"]["fit_curve"] = str(fit_dat)

        if settings.save_png_artifacts:
            png_path = out_dir / f"{prefix}_polymer_fit.png"
            plot_polymer_fit(
                q,
                bc_i,
                bc_err,
                fit_res["q_fit"],
                fit_res["y_fit_curve"],
                metadata=fit_params,
                output_path=png_path,
                title=f"{params.instrument} MOCK polyGaussCoil Fit",
            )
            output_files.append(str(png_path))
            artifacts["step_files"]["fit_plot"] = str(png_path)

    # Step 5: Write Final TOML + Final Verification 1D Reduction
    log("STEP: Writing final TOML configuration...")
    final_toml_path = request.output_toml or str(out_dir / f"{prefix}_final.toml")
    has_user_file = bool(params.user_file and Path(params.user_file).exists())
    wav_override = None
    if request.wavelength_min is not None or request.wavelength_max is not None:
        wav_override = {
            "start": request.wavelength_min if request.wavelength_min is not None else params.wav_min,
            "step": request.wav_step if request.wav_step is not None else params.wav_step,
            "stop": request.wavelength_max if request.wavelength_max is not None else params.wav_max,
            "type": request.wav_type if request.wav_type is not None else params.wav_type,
        }
    elif not has_user_file and params.wav_min is not None and params.wav_max is not None:
        wav_override = {
            "start": params.wav_min,
            "step": params.wav_step,
            "stop": params.wav_max,
            "type": params.wav_type,
        }
    update_sans_toml(
        current_toml if params.enable_beam_centre else base_toml,
        final_toml_path,
        {
            "norm_monitor": request.norm_monitor if has_user_file else params.norm_monitor,
            "trans_monitor": request.trans_monitor if has_user_file else params.trans_monitor,
            "rear_centre": beam_centre,
            "wavelength": wav_override,
            "binning": request.q_binning if has_user_file else params.q_binning,
            "mask_files": [mask_xml_path] if mask_xml_path else None,
            "h1": extracted_meta.get("h1"),
            "w1": extracted_meta.get("w1"),
            "h2": extracted_meta.get("h2"),
            "w2": extracted_meta.get("w2"),
            "collimation": extracted_meta.get("collimation"),
            "rear_scale": scale_factor,
            "calibration_metadata": {
                "calibrated_at": utc_now(),
                "sample_run": str(request.sample_run),
                "scale_factor": scale_factor,
                "rear_scale_before": initial_rear_scale,
                "rear_scale_after": rear_scale_after,
                "beam_centre_x": beam_centre["x"] if beam_centre else None,
                "beam_centre_y": beam_centre["y"] if beam_centre else None,
            },
        },
        instrument=params.instrument,
    )
    output_files.append(final_toml_path)
    artifacts["final_toml"] = final_toml_path

    log("STEP: Running final verification reduction...")
    applied_div = scale_factor if (scale_factor and scale_factor > 0) else 1.0
    final_i = np.maximum(bc_i / applied_div, 1e-4)
    final_err = bc_err / applied_div
    final_h5 = out_dir / f"{prefix}_step3_final_1D.h5"
    save_1d_nxcansas(
        final_h5,
        q=q,
        intensity=final_i,
        intensity_err=final_err,
        q_err=0.02 * q,
        title=f"{params.instrument} {request.sample_run} Step 3 Final Calibrated 1D",
        metadata={"sample_run": request.sample_run, "step": "final", "data_type": "scattering"},
    )
    output_files.append(str(final_h5))
    artifacts["step_files"]["final_1d"] = str(final_h5)

    # Optional transmission & unsubtracted/can auxiliary files (SANSAutoReducer compatible)
    if settings.save_transmission:
        wl = np.linspace(params.wav_min or 2.0, params.wav_max or 14.0, 60)
        s_tr = np.clip(0.68 * np.exp(-0.035 * wl) + rng.normal(0.0, 0.004, len(wl)), 0.01, 1.0)
        s_tr_path = out_dir / f"{prefix}_sample_trans.dat"
        save_transmission_ascii(
            s_tr_path,
            wl,
            s_tr,
            np.full_like(wl, 0.005),
            title=f"{params.instrument} {request.sample_run} Sample Transmission",
        )
        output_files.append(str(s_tr_path))

    if settings.save_unsubtracted_and_can and (request.can_run or settings.default_can_run):
        can_i = 0.05 + 0.08 * np.exp(-q * 6.0)
        can_err = 0.04 * can_i
        unsub_h5 = out_dir / f"{prefix}_sample_unsubtracted.h5"
        save_1d_nxcansas(
            unsub_h5,
            q=q,
            intensity=final_i + can_i,
            intensity_err=np.sqrt(final_err**2 + can_err**2),
            title=f"{params.instrument} {request.sample_run} Sample Unsubtracted",
            metadata={"data_type": "sample_unsubtracted"},
        )
        can_h5 = out_dir / f"{prefix}_can.h5"
        save_1d_nxcansas(
            can_h5,
            q=q,
            intensity=can_i,
            intensity_err=can_err,
            title=f"{params.instrument} {request.can_run or settings.default_can_run} Can",
            metadata={"data_type": "can"},
        )
        output_files.extend([str(unsub_h5), str(can_h5)])

    # Step 6: 2Å Wavelength Slices across the used wavelength band
    wavelength_slice_files: List[str] = []
    if params.enable_wavelength_slices and params.wav_min is not None and params.wav_max is not None:
        log(f"STEP: Generating {params.wavelength_slice_step:g}Å wavelength slices...")
        slices = make_wavelength_slices(params.wav_min, params.wav_max, step=params.wavelength_slice_step)
        slice_plot_data: List[Dict[str, Any]] = []

        for wmin, wmax in slices:
            w_mid = 0.5 * (wmin + wmax)
            # Realistic slight wavelength variation with realistic statistical noise
            wl_factor = 1.0 + 0.02 * np.sin(w_mid)
            slice_i = np.maximum(final_i * wl_factor + rng.normal(0.0, final_err * 0.4), 1e-4)
            slice_err = final_err * np.sqrt(wl_factor)
            stem_slice = f"{prefix}_wav_{wmin:g}_to_{wmax:g}A"
            h5_slice = out_dir / f"{stem_slice}.h5"
            save_1d_nxcansas(
                h5_slice,
                q=q,
                intensity=slice_i,
                intensity_err=slice_err,
                q_err=0.02 * q,
                title=f"{params.instrument} {request.sample_run} Wavelength Slice {wmin:g}-{wmax:g}A",
                metadata={"data_type": "wavelength_slice", "wmin": wmin, "wmax": wmax},
            )
            wavelength_slice_files.append(str(h5_slice))
            output_files.append(str(h5_slice))

            slice_plot_data.append({
                "wmin": wmin,
                "wmax": wmax,
                "label": f"{wmin:g} - {wmax:g} Å",
                "q": q,
                "y": slice_i,
                "e": slice_err,
            })

        if settings.save_png_artifacts and slice_plot_data:
            wav_png = out_dir / f"{prefix}_wavelength_slices.png"
            plot_wavelength_slices(
                slice_plot_data,
                wav_png,
                title=f"{params.instrument} {request.sample_run} 2Å Wavelength Slices",
            )
            output_files.append(str(wav_png))
            artifacts["step_files"]["wavelength_slices_plot"] = str(wav_png)

        artifacts["wavelength_slices"] = wavelength_slice_files

    # Step 7: 4 Anisotropic Sectors (20° opening every 90°, no mirrored sectors)
    anisotropic_sector_files: List[str] = []
    if params.enable_anisotropic_sectors:
        log("STEP: Generating 4 anisotropic sectors (20° every 90°)...")
        sectors = make_anisotropic_sectors(
            opening_angle=params.sector_opening_angle,
            step_angle=params.sector_step_angle,
            start_angle=0.0,
            num_sectors=4,
        )
        sector_plot_data: List[Dict[str, Any]] = []

        for sec in sectors:
            # Anisotropy check: evaluate isotropic baseline with azimuthal angle tag
            stem_sec = f"{prefix}_{sec['stem_suffix']}"
            sec_noise = rng.normal(0.0, final_err * 0.3)
            sec_i = np.maximum(final_i + sec_noise, 1e-4)
            sec_err = final_err.copy()
            h5_sec = out_dir / f"{stem_sec}.h5"
            save_1d_nxcansas(
                h5_sec,
                q=q,
                intensity=sec_i,
                intensity_err=sec_err,
                q_err=0.02 * q,
                title=f"{params.instrument} {request.sample_run} {sec['label']}",
                metadata={"data_type": "anisotropic_sector", "phi_center": sec["center"], "opening": sec["opening"]},
            )
            anisotropic_sector_files.append(str(h5_sec))
            output_files.append(str(h5_sec))

            sector_plot_data.append({
                "center": sec["center"],
                "label": sec["label"],
                "q": q,
                "y": sec_i,
                "e": sec_err,
            })

        if settings.save_png_artifacts and sector_plot_data:
            sec_png = out_dir / f"{prefix}_anisotropic_sectors.png"
            plot_anisotropic_sectors(
                sector_plot_data,
                sec_png,
                title=f"{params.instrument} {request.sample_run} Anisotropic Sectors (20° every 90°)",
            )
            output_files.append(str(sec_png))
            artifacts["step_files"]["anisotropic_sectors_plot"] = str(sec_png)

        artifacts["anisotropic_sectors"] = anisotropic_sector_files

    summary = {
        "job_id": request.job_id,
        "instrument": params.instrument,
        "sample_run": request.sample_run,
        "strategy": params.strategy,
        "base_toml": base_toml,
        "output_toml": final_toml_path,
        "beam_centre": beam_centre,
        "scale_factor": scale_factor,
        "rear_scale_before": initial_rear_scale,
        "rear_scale_after": rear_scale_after,
        "fit_params": fit_params,
        "extracted_metadata": extracted_meta,
        "mask": mask_info,
        "step_files": artifacts["step_files"],
        "i0_expected": params.i0_expected,
        "rg": params.rg,
        "mw_by_mn": params.mw_by_mn,
        "background": params.background,
    }
    summary_path = out_dir / f"{prefix}_calibration_summary.json"
    write_calibration_summary(summary_path, summary)
    output_files.append(str(summary_path))
    artifacts["summary_json"] = str(summary_path)

    return CalibrationResult(
        job_id=request.job_id,
        status="completed",
        sample_run=request.sample_run,
        strategy=params.strategy,
        output_files=output_files,
        output_toml=final_toml_path,
        mask_file=mask_xml_path,
        beam_centre=beam_centre,
        scale_factor=scale_factor,
        rear_scale=rear_scale_after,
        fit_params=fit_params,
        artifacts=artifacts,
        message=f"Mock calibration completed for {params.instrument} run {request.sample_run}. TOML: {Path(final_toml_path).name}",
        started_at=started,
        completed_at=utc_now(),
        metadata={"mock": True, "instrument": params.instrument, "output_dir": str(out_dir)},
    )
