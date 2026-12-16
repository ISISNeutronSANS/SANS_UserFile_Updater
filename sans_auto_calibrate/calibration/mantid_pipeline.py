"""Mantid-backed ISIS SANS calibration, metadata extraction, and TOML writer."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np

from sans_auto_calibrate.calibration.common import (
    ResolvedCalibParams,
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
from sans_auto_calibrate.calibration.masking import run_mantid_auto_mask
from sans_auto_calibrate.calibration.poly_gauss_coil import (
    fit_poly_gauss_coil_sasview,
    fit_poly_gauss_coil_scipy,
    poly_gauss_coil_eval,
    register_poly_gauss_coil,
)
from sans_auto_calibrate.config import AppSettings
from sans_auto_calibrate.io.nxcansas import save_transmission_ascii
from sans_auto_calibrate.io.toml_writer import create_default_sans_toml, dump_toml, load_toml, update_sans_toml
from sans_auto_calibrate.models import CalibrationRequest, CalibrationResult
from sans_auto_calibrate.calibration.plotting import (
    plot_anisotropic_sectors,
    plot_polymer_fit,
    plot_wavelength_slices,
)

def _import_mantid():
    try:
        from mantid.simpleapi import (  # type: ignore[import-not-found]
            ConfigService,
            Fit,
            Load,
            SaveNXcanSAS,
            SaveNexus,
            Scale,
            mtd,
        )
        import sans.command_interface.ISISCommandInterface as ici  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Mantid is not available in this Python environment. "
            "Run inside the 'mantid_env' conda environment or enable 'use_mock_reducer'."
        ) from exc
    return ConfigService, Fit, Load, SaveNXcanSAS, SaveNexus, Scale, mtd, ici


def _extract_nexus_metadata(Load: Any, sample_path: str, instrument: str) -> Dict[str, Any]:
    """Read collimation & aperture metadata from a sample NeXus file via Mantid."""
    ws = Load(Filename=sample_path, OutputWorkspace="_calib_meta_ws")
    run = ws.getRun()
    meta: Dict[str, Any] = {}

    def _prop(name: str) -> Optional[float]:
        try:
            return float(run.getPropertyAsSingleValue(name))
        except Exception:
            return None

    def _log_last(name: str) -> Optional[Any]:
        try:
            val = run.getLogData(name).value
            if hasattr(val, "__len__") and not isinstance(val, (str, bytes)):
                return val[-1] if len(val) > 0 else None
            return val
        except Exception:
            return None

    if instrument == "LOQ":
        src = _log_last("Aperture_2")
        smp = _prop("Height") or _log_last("Height")
        if src is not None:
            meta["source_aperture_label"] = str(src)
            if isinstance(src, (int, float)):
                meta["h1"] = float(src)
                meta["w1"] = float(src)
        if isinstance(smp, (int, float)):
            meta["h2"] = float(smp)
            meta["w2"] = float(smp)
    elif instrument == "ZOOM":
        det_pos = _prop("Detector_Position")
        if det_pos is not None:
            meta["detector_position"] = det_pos
        sh = _prop("Sample_Height")
        sw = _prop("Sample_Width")
        if sh is not None:
            meta["h2"] = sh
        if sw is not None:
            meta["w2"] = sw

        pcg = _log_last("PCG_Current_Position")
        if pcg is not None:
            meta["pcg_position"] = str(pcg)
        if str(pcg) == "Guide":
            meta["collimation"] = 4.0
        j2_v = _prop("J2_VGAP")
        j2_h = _prop("J2_HGAP")
        if j2_v is not None:
            meta["h1"] = j2_v
        if j2_h is not None:
            meta["w1"] = j2_h
    elif instrument == "LARMOR":
        a1v = _prop("A1VGap")
        a1h = _prop("A1HGap")
        if a1v is not None:
            meta["h1"] = a1v
        if a1h is not None:
            meta["w1"] = a1h
        s1v = _prop("S1VGap") or _prop("Sample_Height")
        s1h = _prop("S1HGap") or _prop("Sample_Width")
        if s1v is not None:
            meta["h2"] = s1v
        if s1h is not None:
            meta["w2"] = s1h
        collimation = _prop("Bench_Lift") or _prop("collimation_length")
        if collimation is not None:
            meta["collimation"] = collimation
    else:
        for key, target in (
            ("Sample_Height", "h2"),
            ("Sample_Width", "w2"),
            ("J2_VGAP", "h1"),
            ("J2_HGAP", "w1"),
            ("A1VGap", "h1"),
            ("A1HGap", "w1"),
            ("S1VGap", "h2"),
            ("S1HGap", "w2"),
        ):
            val = _prop(key)
            if val is not None:
                meta[target] = val

    # Ensure all slit dimensions are strictly in millimetres (mm)
    for k in ("h1", "w1", "h2", "w2"):
        if k in meta and isinstance(meta[k], (int, float)):
            f = float(meta[k])
            if 0.0 < f <= 0.5:
                meta[k] = f * 1000.0
            else:
                meta[k] = f

    return meta


def _find_reduced_ws(mtd: Any, sample_run: str, returned_name: Optional[str]) -> str:
    names = [n for n in mtd.getObjectNames() if not n.endswith(("_lab_sample", "_lab_can"))]
    if returned_name and returned_name in names:
        return str(returned_name)
    run_tok = sample_run_token(sample_run)
    digits = "".join(ch for ch in run_tok if ch.isdigit()).lstrip("0") or run_tok
    for name in reversed(names):
        if digits in name and "_1D_" in name:
            return name
    for name in reversed(names):
        if "_1D_" in name:
            return name
    raise RuntimeError(f"Could not find 1D reduced workspace for '{sample_run}' in {names}")


def _reduce_1d_step(
    *,
    request: CalibrationRequest,
    settings: AppSettings,
    params: ResolvedCalibParams,
    mask_toml_path: str,
    step_dir: Path,
    stem: str,
    save_aux: bool,
    log: Callable[[str], None],
) -> tuple[str, List[str], Any]:
    """Run one 1D ISISCommandInterface reduction and save outputs."""
    ConfigService, _, _, SaveNXcanSAS, SaveNexus, Scale, mtd, ici = _import_mantid()

    search_dirs = settings.mantid_search_dirs_string()
    if mask_toml_path:
        mask_parent = str(Path(mask_toml_path).parent)
        if mask_parent not in search_dirs:
            search_dirs = f"{mask_parent};{search_dirs}"
    if search_dirs:
        ConfigService.setDataSearchDirs(search_dirs)

    # IMPORTANT: Clean() MUST precede instrument/mask/run assignments (fixed vs Auto_TOML_Writer.py)
    ici.Clean()
    inst_fn = getattr(ici, params.instrument, None)
    if inst_fn is None:
        raise ValueError(f"Unsupported instrument '{params.instrument}' in ISISCommandInterface.")
    inst_fn()
    ici.Set1D()
    ici.MaskFile(mask_toml_path)

    sample_path = settings.resolve_run_path(request.sample_run)
    if not sample_path:
        raise ValueError(f"Cannot resolve sample run '{request.sample_run}'.")
    ici.AssignSample(sample_path)

    can_run = request.can_run if request.can_run is not None else settings.default_can_run
    can_path = settings.resolve_run_path(can_run)
    if can_path:
        ici.AssignCan(can_path)

    s_trans = settings.resolve_run_path(
        request.sample_trans if request.sample_trans is not None else settings.default_sample_trans
    )
    s_dir = settings.resolve_run_path(
        request.sample_direct if request.sample_direct is not None else settings.default_sample_direct
    )
    if s_trans and s_dir:
        ici.TransmissionSample(s_trans, s_dir)

    c_trans = settings.resolve_run_path(
        request.can_trans if request.can_trans is not None else settings.default_can_trans
    )
    c_dir = settings.resolve_run_path(
        request.can_direct if request.can_direct is not None else settings.default_can_direct
    )
    if can_path and c_trans and c_dir:
        ici.TransmissionCan(c_trans, c_dir)

    save_can = bool(save_aux and settings.save_unsubtracted_and_can and can_path)
    try:
        ws_ret = ici.WavRangeReduction(
            params.wav_min, params.wav_max, ici.DefaultTrans, save_can=save_can
        )
    except TypeError:
        ws_ret = ici.WavRangeReduction(params.wav_min, params.wav_max, ici.DefaultTrans)

    ws_name = _find_reduced_ws(mtd, request.sample_run, ws_ret)
    if abs(params.thickness - 1.0) > 1e-9:
        scaled_name = f"{ws_name}_scaled"
        Scale(InputWorkspace=mtd[ws_name], Factor=1.0 / params.thickness, Operation="Multiply", OutputWorkspace=scaled_name)
        ws_name = scaled_name

    saved: List[str] = []
    safe_stem = sanitize_stem(stem)
    if settings.save_nxcansas:
        h5_path = step_dir / f"{safe_stem}.h5"
        SaveNXcanSAS(InputWorkspace=mtd[ws_name], Filename=str(h5_path))
        saved.append(str(h5_path))
    if settings.save_nexus:
        nxs_path = step_dir / f"{safe_stem}.nxs"
        SaveNexus(InputWorkspace=mtd[ws_name], Filename=str(nxs_path))
        saved.append(str(nxs_path))

    if save_aux and settings.save_transmission:
        for kind, label_prefix in (("sample", "Sample"), ("can", "Can")):
            matches = [n for n in mtd.getObjectNames() if f"trans_{kind}" in n.lower()]
            if not matches:
                continue
            unfitted = [n for n in matches if "unfitted" in n.lower()]
            pick = unfitted[-1] if unfitted else matches[-1]
            t_ws = mtd[pick]
            t_path = step_dir / f"{safe_stem}_{kind}_trans.dat"
            save_transmission_ascii(
                t_path,
                wavelength=np.asarray(t_ws.readX(0), dtype=np.float64),
                transmission=np.asarray(t_ws.readY(0), dtype=np.float64),
                transmission_err=np.asarray(t_ws.readE(0), dtype=np.float64),
                title=f"{params.instrument} {request.sample_run} {label_prefix} Transmission",
            )
            saved.append(str(t_path))

    if save_can:
        all_names = list(mtd.getObjectNames())
        for suffix, out_tag in (("_lab_sample", "sample_unsubtracted"), ("_lab_can", "can")):
            cand = [n for n in all_names if n.endswith(suffix)]
            if cand and settings.save_nxcansas:
                aux_h5 = step_dir / f"{safe_stem}_{out_tag}.h5"
                SaveNXcanSAS(InputWorkspace=mtd[cand[-1]], Filename=str(aux_h5))
                saved.append(str(aux_h5))

    log(f"Reduced '{ws_name}' -> {saved[0] if saved else 'no file'}")
    return ws_name, saved, ici


def run_mantid_calibration(
    request: CalibrationRequest,
    settings: AppSettings,
    log: Callable[[str], None],
) -> CalibrationResult:
    """Execute the full Mantid ISIS SANS calibration & TOML writer pipeline."""
    started = utc_now()
    params = resolve_calib_params(request, settings)
    out_dir = run_output_dir(request, settings)
    run_tok = sample_run_token(request.sample_run)
    prefix = sanitize_stem(request.output_prefix or f"{params.instrument}_{run_tok}_cal")

    ConfigService, Fit, Load, SaveNXcanSAS, SaveNexus, Scale, mtd, ici = _import_mantid()
    search_dirs = settings.mantid_search_dirs_string()
    if search_dirs:
        ConfigService.setDataSearchDirs(search_dirs)

    output_files: List[str] = []
    artifacts: Dict[str, Any] = {"step_files": {}}

    # Base TOML preparation
    base_toml = params.user_file
    if not base_toml or not Path(base_toml).exists():
        generated_base = out_dir / f"{prefix}_base.toml"
        dump_toml(create_default_sans_toml(params.instrument), generated_base)
        base_toml = str(generated_base)
        output_files.append(base_toml)
        log(f"No existing user TOML found; created default template: {base_toml}")
    artifacts["base_toml"] = base_toml
    base_cfg = load_toml(base_toml)
    initial_rear_scale = float(
        base_cfg.get("detector", {}).get("configuration", {}).get("rear_scale", 1.0)
    )

    # Step 0: Optional Auto-Masking (Masking_2D_data.py)
    mask_xml_path: Optional[str] = None
    mask_info: Dict[str, Any] = {}
    if params.enable_auto_mask:
        qc_spec = request.qc_run if request.qc_run is not None else settings.default_qc_run
        fl_spec = request.flood_run if request.flood_run is not None else settings.default_flood_run
        qc_path = settings.resolve_run_path(qc_spec)
        fl_path = settings.resolve_run_path(fl_spec)
        if qc_path or fl_path:
            mask_res = run_mantid_auto_mask(
                qc_path=qc_path,
                flood_path=fl_path,
                output_dir=out_dir,
                prefix=prefix,
                upper_threshold=params.mask_upper_threshold,
                lower_threshold=params.mask_lower_threshold,
                normalize_by_proton_charge=params.mask_normalize_proton_charge,
                min_spec=params.min_spec,
                max_spec=params.max_spec,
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
        else:
            log("Auto-masking enabled, but neither qc_run nor flood_run was provided; skipping.")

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
            message="Auto-masking completed.",
            started_at=started,
            completed_at=utc_now(),
            metadata={"instrument": params.instrument, "output_dir": str(out_dir)},
        )

    # Step 1: Metadata extraction from sample NeXus
    sample_path = settings.resolve_run_path(request.sample_run)
    extracted_meta: Dict[str, Any] = {}
    if params.enable_metadata_extraction and sample_path:
        try:
            extracted_meta = _extract_nexus_metadata(Load, sample_path, params.instrument)
            log(f"Extracted NeXus metadata: {extracted_meta}")
        except Exception as exc:
            log(f"WARNING: NeXus metadata extraction failed ({exc}); continuing with TOML defaults.")

    # Step 2: Initial 1D reduction
    current_toml = base_toml
    if mask_xml_path:
        masked_toml = str(out_dir / f"{prefix}_step0_masked.toml")
        update_sans_toml(current_toml, masked_toml, {"mask_files": [mask_xml_path]}, instrument=params.instrument)
        current_toml = masked_toml
        output_files.append(masked_toml)

    ws_init_name, init_files, ici = _reduce_1d_step(
        request=request,
        settings=settings,
        params=params,
        mask_toml_path=current_toml,
        step_dir=out_dir,
        stem=f"{prefix}_step1_initial_1D",
        save_aux=not (params.enable_beam_centre or params.enable_scale_fit),
        log=log,
    )
    output_files.extend(init_files)
    if init_files:
        artifacts["step_files"]["initial_1d"] = init_files[0]

    # Step 3: Beam Centre Finding
    beam_centre: Optional[Dict[str, float]] = None
    ws_bc_name = ws_init_name
    if params.enable_beam_centre:
        log("STEP: Running Step 2 finding beam centre...")

        # Determine starting coordinates:
        # If request explicitly specifies xstart/ystart, use them.
        # When user_file is provided, pass None so Mantid automatically uses the user file's existing rear_centre.
        has_user_file = bool(params.user_file and Path(params.user_file).exists())
        if request.xstart is not None and request.ystart is not None:
            find_xstart: Optional[float] = float(request.xstart)
            find_ystart: Optional[float] = float(request.ystart)
        elif has_user_file:
            find_xstart = None
            find_ystart = None
        else:
            find_xstart = params.xstart
            find_ystart = params.ystart

        log(
            f"Running FindBeamCentre(rlow={params.rlow}, rupp={params.rupp}, "
            f"MaxIter={params.max_iter}, xstart={find_xstart}, ystart={find_ystart})"
        )
        kwargs: Dict[str, Any] = {}
        if find_xstart is not None:
            kwargs["xstart"] = find_xstart
        if find_ystart is not None:
            kwargs["ystart"] = find_ystart

        centres = ici.FindBeamCentre(
            params.rlow,
            params.rupp,
            MaxIter=params.max_iter,
            **kwargs,
        )
        bc_x = float(centres["pos1"])
        bc_y = float(centres["pos2"])

        # SANS TOML expects coordinates in METRES.
        # Detectors have active area radius < 1.0 m; values in mm (|x| > 2.0) must be converted to metres.
        if abs(bc_x) > 2.0:
            bc_x = bc_x / 1000.0
        if abs(bc_y) > 2.0:
            bc_y = bc_y / 1000.0

        # Divergence safety check: if beam centre is outside physical detector bounds, retain previous centre
        existing_centre = base_cfg.get("detector", {}).get("configuration", {}).get("rear_centre", {})
        if abs(bc_x) > 0.8 or abs(bc_y) > 0.8:
            log(
                f"WARNING: Found beam centre ({bc_x:.4f}, {bc_y:.4f}) m is outside physical detector bounds (>0.8m). "
                f"Retaining existing user file centre {existing_centre}."
            )
            bc_x = float(existing_centre.get("x", params.xstart))
            bc_y = float(existing_centre.get("y", params.ystart))

        beam_centre = {"x": bc_x, "y": bc_y}
        log(f"Calibrated beam centre (metres): x={bc_x:.6f}, y={bc_y:.6f}")

        step1_toml = str(out_dir / f"{prefix}_step1_beamcentre.toml")
        update_sans_toml(
            current_toml,
            step1_toml,
            {"rear_centre": beam_centre},
            instrument=params.instrument,
        )
        current_toml = step1_toml
        output_files.append(step1_toml)

        log("STEP: Running Step 3 re-reducing with calibrated beam centre...")
        ws_bc_name, bc_files, _ = _reduce_1d_step(
            request=request,
            settings=settings,
            params=params,
            mask_toml_path=current_toml,
            step_dir=out_dir,
            stem=f"{prefix}_step2_beamcentre_1D",
            save_aux=not params.enable_scale_fit,
            log=log,
        )
        output_files.extend(bc_files)
        if bc_files:
            artifacts["step_files"]["beamcentre_1d"] = bc_files[0]

    # Step 4: Polymer Standard Fitting (polyGaussCoil)
    scale_factor: Optional[float] = None
    rear_scale_after: Optional[float] = initial_rear_scale
    fit_params: Dict[str, Any] = {}
    if params.enable_scale_fit:
        log("STEP: Sanitizing workspace and fitting polymer standard (polyGaussCoil)...")

        # 1. Sanitize workspace in Mantid ADS using ReplaceSpecialValues
        fit_input_ws = ws_bc_name
        try:
            from mantid.simpleapi import ReplaceSpecialValues
            clean_ws = f"{ws_bc_name}_clean"
            ReplaceSpecialValues(
                InputWorkspace=ws_bc_name,
                OutputWorkspace=clean_ws,
                NaNValue=0.0,
                InfinityValue=0.0,
                BigNumberThreshold=1e9,
            )
            fit_input_ws = clean_ws
        except Exception as exc:
            log(f"ReplaceSpecialValues note: {exc}")

        fit_ws = mtd[fit_input_ws]
        q_raw = np.asarray(fit_ws.readX(0), dtype=np.float64)
        if len(q_raw) == len(fit_ws.readY(0)) + 1:
            q_raw = 0.5 * (q_raw[:-1] + q_raw[1:])
        y_raw = np.asarray(fit_ws.readY(0), dtype=np.float64)
        e_raw = np.asarray(fit_ws.readE(0), dtype=np.float64)

        # 2. Array-level sanitization: filter out NaNs, Infs, non-positive or unphysical values
        valid_mask = (
            np.isfinite(q_raw)
            & np.isfinite(y_raw)
            & np.isfinite(e_raw)
            & (q_raw > 0.0)
            & (y_raw > 0.0)
            & (e_raw >= 0.0)
        )
        q_vals = q_raw[valid_mask]
        y_vals = y_raw[valid_mask]
        e_vals = e_raw[valid_mask]

        in_range_count = int(np.sum((q_vals >= params.q1) & (q_vals <= params.q2)))
        if in_range_count < 3:
            log(
                f"WARNING: Insufficient valid points ({in_range_count}) in Q range "
                f"[{params.q1}, {params.q2}] for polymer fit. Retaining default rear_scale={initial_rear_scale}."
            )
            scale_factor = 1.0
            rear_scale_after = initial_rear_scale
            q_fit = np.linspace(params.q1, params.q2, 50)
            y_fit = poly_gauss_coil_eval(
                q_fit,
                params.i0_expected,
                params.rg,
                params.mw_by_mn,
                params.background,
            )
            fit_params = {
                "I0_fit": params.i0_expected,
                "I0_err": 0.0,
                "I0_expected": params.i0_expected,
                "Rg": params.rg,
                "Mw_by_Mn": params.mw_by_mn,
                "Background": params.background,
                "q1": params.q1,
                "q2": params.q2,
                "scale_factor": 1.0,
                "rear_scale_before": initial_rear_scale,
                "rear_scale_after": rear_scale_after,
                "chi2": 0.0,
                "backend": "insufficient_data_fallback",
            }
        else:
            fit_backend = (params.fit_backend or "mantid").lower()
            fit_done = False

            if fit_backend in ("sasview", "sasmodels"):
                try:
                    log(
                        f"Fitting polymer standard using SasView / sasmodels (poly_gauss_coil) "
                        f"in Q range [{params.q1}, {params.q2}] with i_zero={params.i0_expected}, "
                        f"rg={params.rg}, polydispersity={params.mw_by_mn} fixed; fitting scale and background."
                    )
                    res_fit = fit_poly_gauss_coil_sasview(
                        q_vals,
                        y_vals,
                        e_vals,
                        instrument=params.instrument,
                        q1=params.q1,
                        q2=params.q2,
                        i0_expected=params.i0_expected,
                        rg=params.rg,
                        mw_by_mn=params.mw_by_mn,
                        background_init=params.background,
                    )
                    i0_fit = float(res_fit["I0"])
                    i0_err = float(res_fit["I0_err"])
                    scale_factor = float(res_fit["scale_factor"])
                    chi2 = float(res_fit["chi2"])
                    q_fit = np.asarray(res_fit["q_fit"], dtype=np.float64)
                    y_fit = np.asarray(res_fit["y_fit_curve"], dtype=np.float64)
                    fit_backend = "sasview"
                    fit_done = True
                except Exception as exc:
                    log(f"SasView fit failed ({exc}); falling back to Mantid / SciPy fit.")
                    fit_backend = "mantid"

            if not fit_done and fit_backend == "mantid":
                reg_source = register_poly_gauss_coil(params.instrument, params.fit_module_name)
                log(f"Registered polyGaussCoil ({reg_source})")
                try:
                    try:
                        from mantid.api import FunctionFactory
                        ff_names = FunctionFactory.getFunctionNames()
                    except Exception:
                        ff_names = []
                    instr_func = f"polyGaussCoil_{params.instrument}"
                    func_name = instr_func if instr_func in ff_names else "polyGaussCoil"

                    fit_string = (
                        f"name={func_name},I0={params.i0_expected},Rg={params.rg},"
                        f"Mw_by_Mn={params.mw_by_mn},Background={params.background}"
                    )
                    Fit(
                        Function=fit_string,
                        InputWorkspace=fit_input_ws,
                        Ties=params.fit_ties,
                        StartX=params.q1,
                        EndX=params.q2,
                        CreateOutput=True,
                    )
                    param_tbl = mtd[f"{fit_input_ws}_Parameters"]
                    i0_fit = float(param_tbl.row(0)["Value"])
                    i0_err = float(param_tbl.row(0).get("Error", 0.0))
                    chi2_row = [param_tbl.row(i) for i in range(param_tbl.rowCount()) if "Cost" in str(param_tbl.row(i).get("Name", ""))]
                    chi2 = float(chi2_row[0]["Value"]) if chi2_row else 0.0

                    fit_out_ws = mtd[f"{fit_input_ws}_Workspace"]
                    q_fit = np.asarray(fit_out_ws.readX(1), dtype=np.float64)
                    if len(q_fit) == len(fit_out_ws.readY(1)) + 1:
                        q_fit = 0.5 * (q_fit[:-1] + q_fit[1:])
                    y_fit = np.asarray(fit_out_ws.readY(1), dtype=np.float64)
                    scale_factor = i0_fit / params.i0_expected
                    fit_backend = "mantid"
                    fit_done = True
                except Exception as exc:
                    log(f"Mantid Fit fallback to SciPy ({exc})")
                    fit_backend = "scipy_fallback"

            if not fit_done:
                res_fit = fit_poly_gauss_coil_scipy(
                    q_vals,
                    y_vals,
                    e_vals,
                    q1=params.q1,
                    q2=params.q2,
                    i0_init=params.i0_expected,
                    rg_init=params.rg,
                    mw_by_mn_init=params.mw_by_mn,
                    background_init=params.background,
                    ties=params.fit_ties,
                )
                i0_fit = float(res_fit["I0"])
                i0_err = float(res_fit["I0_err"])
                scale_factor = i0_fit / params.i0_expected
                chi2 = float(res_fit["chi2"])
                q_fit = np.asarray(res_fit["q_fit"], dtype=np.float64)
                y_fit = np.asarray(res_fit["y_fit_curve"], dtype=np.float64)
                fit_backend = "scipy"

            rear_scale_after = initial_rear_scale / scale_factor
            fit_params = {
                "I0_fit": i0_fit,
                "I0_err": i0_err,
                "I0_expected": params.i0_expected,
                "Rg": params.rg,
                "Mw_by_Mn": params.mw_by_mn,
                "Background": params.background,
                "q1": params.q1,
                "q2": params.q2,
                "scale_factor": scale_factor,
                "rear_scale_before": initial_rear_scale,
                "rear_scale_after": rear_scale_after,
                "chi2": chi2,
                "backend": fit_backend,
            }
            log(
                f"Polymer fit ({fit_backend}): I0_fit={i0_fit:.4f} (expected {params.i0_expected:.4f}), "
                f"scale_factor={scale_factor:.5f}, rear_scale: {initial_rear_scale:.5f} -> {rear_scale_after:.5f}"
            )

        fit_dat = out_dir / f"{prefix}_polymer_fit.dat"
        save_fit_curve_ascii(
            fit_dat,
            q_fit,
            y_fit,
            title=f"{params.instrument} {request.sample_run} polyGaussCoil Fit",
            metadata=fit_params,
        )
        output_files.append(str(fit_dat))
        artifacts["step_files"]["fit_curve"] = str(fit_dat)

        if settings.save_png_artifacts:
            png_path = out_dir / f"{prefix}_polymer_fit.png"
            plot_polymer_fit(
                q_vals,
                y_vals,
                e_vals,
                q_fit,
                y_fit,
                metadata=fit_params,
                output_path=png_path,
                title=f"{params.instrument} {request.sample_run} polyGaussCoil Fit",
            )
            output_files.append(str(png_path))
            artifacts["step_files"]["fit_plot"] = str(png_path)

    # Step 5: Write final TOML & run final verification reduction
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

    toml_updates: Dict[str, Any] = {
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
    }
    update_sans_toml(
        current_toml if params.enable_beam_centre else base_toml,
        final_toml_path,
        toml_updates,
        instrument=params.instrument,
    )
    # Note: if current_toml already updated rear_centre, rear_scale in current_toml is still initial_rear_scale
    # because step1_toml did not touch rear_scale; thus update_sans_toml computes initial_rear_scale / scale_factor cleanly.
    output_files.append(final_toml_path)
    artifacts["final_toml"] = final_toml_path

    _, final_files, _ = _reduce_1d_step(
        request=request,
        settings=settings,
        params=params,
        mask_toml_path=final_toml_path,
        step_dir=out_dir,
        stem=f"{prefix}_step3_final_1D",
        save_aux=True,
        log=log,
    )
    output_files.extend(final_files)
    if final_files:
        artifacts["step_files"]["final_1d"] = final_files[0]

    # Step 6: 2Å Wavelength Slices across the used wavelength band
    wavelength_slice_files: List[str] = []
    if params.enable_wavelength_slices and params.wav_min is not None and params.wav_max is not None:
        log(
            f"Generating {params.wavelength_slice_step:g}Å wavelength slices "
            f"over [{params.wav_min}, {params.wav_max}] Å..."
        )
        slices = make_wavelength_slices(params.wav_min, params.wav_max, step=params.wavelength_slice_step)
        slice_plot_data: List[Dict[str, Any]] = []

        for wmin, wmax in slices:
            try:
                ws_slice_ret = ici.WavRangeReduction(wmin, wmax, ici.DefaultTrans)
                slice_ws_name = _find_reduced_ws(mtd, request.sample_run, ws_slice_ret)
                stem_slice = f"{prefix}_wav_{wmin:g}_to_{wmax:g}A"
                if settings.save_nxcansas:
                    h5_slice = out_dir / f"{stem_slice}.h5"
                    SaveNXcanSAS(InputWorkspace=mtd[slice_ws_name], Filename=str(h5_slice))
                    wavelength_slice_files.append(str(h5_slice))
                    output_files.append(str(h5_slice))

                ws_obj = mtd[slice_ws_name]
                qx = np.asarray(ws_obj.readX(0), dtype=np.float64)
                if len(qx) == len(ws_obj.readY(0)) + 1:
                    qx = 0.5 * (qx[:-1] + qx[1:])
                slice_plot_data.append({
                    "wmin": wmin,
                    "wmax": wmax,
                    "label": f"{wmin:g} - {wmax:g} Å",
                    "q": qx,
                    "y": np.asarray(ws_obj.readY(0), dtype=np.float64),
                    "e": np.asarray(ws_obj.readE(0), dtype=np.float64),
                })
            except Exception as exc:
                log(f"Wavelength slice {wmin}-{wmax}Å failed: {exc}")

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
        log("Generating 4 anisotropic sectors (20° opening every 90°, no mirror)...")
        sectors = make_anisotropic_sectors(
            opening_angle=params.sector_opening_angle,
            step_angle=params.sector_step_angle,
            start_angle=0.0,
            num_sectors=4,
        )
        sector_plot_data: List[Dict[str, Any]] = []

        for sec in sectors:
            try:
                ici.SetPhiLimit(sec["phi_min"], sec["phi_max"], use_mirror=False)
                ws_sec_ret = ici.WavRangeReduction(params.wav_min, params.wav_max, ici.DefaultTrans)
                sec_ws_name = _find_reduced_ws(mtd, request.sample_run, ws_sec_ret)
                stem_sec = f"{prefix}_{sec['stem_suffix']}"
                if settings.save_nxcansas:
                    h5_sec = out_dir / f"{stem_sec}.h5"
                    SaveNXcanSAS(InputWorkspace=mtd[sec_ws_name], Filename=str(h5_sec))
                    anisotropic_sector_files.append(str(h5_sec))
                    output_files.append(str(h5_sec))

                ws_obj = mtd[sec_ws_name]
                qx = np.asarray(ws_obj.readX(0), dtype=np.float64)
                if len(qx) == len(ws_obj.readY(0)) + 1:
                    qx = 0.5 * (qx[:-1] + qx[1:])
                sector_plot_data.append({
                    "center": sec["center"],
                    "label": sec["label"],
                    "q": qx,
                    "y": np.asarray(ws_obj.readY(0), dtype=np.float64),
                    "e": np.asarray(ws_obj.readE(0), dtype=np.float64),
                })
            except Exception as exc:
                log(f"Anisotropic sector {sec['label']} failed: {exc}")
            finally:
                try:
                    ici.SetPhiLimit(-180.0, 180.0, use_mirror=False)
                except Exception:
                    pass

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
        message=f"Calibration completed for {params.instrument} run {request.sample_run}. TOML: {Path(final_toml_path).name}",
        started_at=started,
        completed_at=utc_now(),
        metadata={"instrument": params.instrument, "output_dir": str(out_dir)},
    )
