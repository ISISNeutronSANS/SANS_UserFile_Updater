# ARCHITECTURE: SANS Auto-Calibrate & UserFile Updater

## 1. System Overview

`sans-auto-calibrate` is an automated calibration, 2D auto-masking, and TOML configuration updater for ISIS Neutron and Muon Source Small-Angle Neutron Scattering (SANS) instruments (specifically ZOOM, LOQ, LARMOR, and SANS2D).

The system automates the multi-stage instrument cross-calibration cycle:
1. Extraction of slit geometry, collimation, and detector distances from raw NeXus files.
2. Optional 2D detector auto-masking from quiet counts (hot pixels) and flood detector runs (dead pixels / beamstops).
3. Automated beam centre optimization via Mantid's `FindBeamCentre`.
4. Absolute intensity scale calibration via polymer standard fitting (`polyGaussCoil` Schultz-Zimm model) using Mantid, SasView, or SciPy backends.
5. Surgical, comment-preserving updating of Mantid SANS V1 TOML user configuration files (`USER_*.TOML`).
6. Verification reductions producing 1D/2D NXcanSAS files, ASCII transmission profiles, 2Å wavelength slices, 4-sector anisotropic checks, and diagnostic plots.
7. External process integration through an embedded HTTP REST trigger server and Python client.

---

## 2. Component Topology & Layering

The codebase is organized into five primary layers:

```
+-----------------------------------------------------------------------------------+
|                            Presentation & Control Layer                           |
|  - sans_auto_calibrate.gui.main_window (MainWindow, _ServerSignalBridge)          |
|  - sans_auto_calibrate.gui.plot_widget (SansPlotWidget, PlotOptions)              |
|  - sans_auto_calibrate.gui.settings_dialog (SettingsDialog)                       |
|  - sans_auto_calibrate.gui.qt_compat (Multi-binding abstraction: PyQt/PySide/qtpy)|
+-----------------------------------------------------------------------------------+
                                         |
                                         v
+-----------------------------------------------------------------------------------+
|                             IPC & Integration Layer                               |
|  - sans_auto_calibrate.ipc.server (ReductionServer, Handler, ThreadingHTTPServer) |
|  - sans_auto_calibrate.ipc.client (ReducerClient, HTTP client for sequencers)    |
+-----------------------------------------------------------------------------------+
                                         |
                                         v
+-----------------------------------------------------------------------------------+
|                           Execution & Process Isolation                           |
|  - sans_auto_calibrate.reduction.runner (ReductionRunner: Conda subprocess / IPC) |
|  - sans_auto_calibrate.reduction.worker (CLI entry point executed inside Conda)   |
+-----------------------------------------------------------------------------------+
                                         |
                                         v
+-----------------------------------------------------------------------------------+
|                            Scientific Calibration Core                            |
|  - sans_auto_calibrate.calibration.mantid_pipeline (Real Mantid / ISISCommandInt.)|
|  - sans_auto_calibrate.calibration.mock_pipeline (Synthetic physics test harness) |
|  - sans_auto_calibrate.calibration.poly_gauss_coil (Schultz-Zimm analytical law) |
|  - sans_auto_calibrate.calibration.gauss_coil_fit_SANS_group (Mantid IFunction1D) |
|  - sans_auto_calibrate.calibration.masking (Quiet count & flood 2D masking)       |
|  - sans_auto_calibrate.calibration.common (Parameter merging & slicing geometry)  |
|  - sans_auto_calibrate.calibration.plotting (Matplotlib artifact generators)      |
+-----------------------------------------------------------------------------------+
                                         |
                                         v
+-----------------------------------------------------------------------------------+
|                             Data IO & Storage Layer                               |
|  - sans_auto_calibrate.io.toml_writer (Surgical tomlkit/toml reader & updater)    |
|  - sans_auto_calibrate.io.nxcansas (NXcanSAS HDF5 1D/2D reader & writer)          |
|  - sans_auto_calibrate.config (AppSettings, InstrumentPreset, path resolution)    |
|  - sans_auto_calibrate.models (CalibrationRequest, CalibrationResult, ReducedData)|
+-----------------------------------------------------------------------------------+
```

---

## 3. Data Flow & Execution Sequence

The calibration workflow proceeds through an orchestrated multi-step pipeline:

```
[Sequencer / HTTP POST] or [GUI 'Run Reduction']
                  |
                  v
       CalibrationRequest (JSON)
                  |
                  v
     ReductionServer.submit() [Job Queue]
                  |
                  v (Worker Thread)
     ReductionRunner.run()
                  |
                  +---> Spawn Subprocess:
                        `conda run -n mantid_env python -m sans_auto_calibrate.reduction.worker`
                        (or direct mock in-process when use_mock_reducer=True)
                              |
                              v
             Step 0: Load user TOML template or generate base TOML
                              |
                              v
             Step 1 (Optional): 2D Auto-Masking
                  - Process QC run -> detect hot pixels (intensity >= upper_thresh)
                  - Process Flood run -> detect dead pixels (intensity <= lower_thresh)
                  - Combine masks -> Write Mantid Mask XML
                              |
                              v
             Step 2: Initial 1D Reduction & Beam Centre Search
                  - Clean() & initialize ISISCommandInterface with instrument & base TOML
                  - Assign sample run and transmission runs
                  - Call ici.FindBeamCentre(rlow, rupp, MaxIter, xstart, ystart)
                  - Convert detected centre (x, y) to metres
                  - Update intermediate TOML (`step1_beamcentre.toml`)
                              |
                              v
             Step 3: Beam-Centred Reduction & Polymer Scale Fitting
                  - Re-reduce with beam centre applied (`step2_beamcentre_1D.h5`)
                  - Fit 1D I(Q) curve against polyGaussCoil Schultz-Zimm model over [Qmin, Qmax]
                  - Determine fitted I0 and scale_factor = I0_fit / I0_expected
                  - Calculate new detector rear_scale = initial_rear_scale / scale_factor
                              |
                              v
             Step 4: Update Final TOML
                  - Using tomlkit, update rear_scale, rear_centre, mask_files, slits, metadata
                  - Preserve existing comments, whitespace, and custom tables
                  - Save final TOML (`*_final.toml`)
                              |
                              v
             Step 5: Final Verification Reduction & Diagnostic Artifacts
                  - Reduce with final TOML (`step3_final_1D.h5`, `*_sample_unsubtracted.h5`, `*_can.h5`)
                  - Compute transmission ASCII curve (`*_trans.dat`)
                  - Generate 2Å wavelength slices (`*_wav_*.h5` and inspection `.png`)
                  - Generate 4 anisotropic sectors (0°, 90°, 180°, 270°, 20° opening; `.h5` and `.png`)
                  - Write `calibration_summary.json`
                              |
                              v
             Subprocess writes `result.json` & exits
                  |
                  v
       ReductionRunner parses `result.json` -> CalibrationResult
                  |
                  v
       ReductionServer notifies caller:
         - HTTP webhook callback POST (if callback_url provided)
         - Resolves wait_for_job() event (if blocking HTTP request)
         - Emits Qt Signal to MainWindow (auto-loads reduced HDF5/plots into UI)
```

---

## 4. Concurrency & Process Isolation Architecture

1. **Process Isolation for Mantid**:
   - Mantid and C++ Python bindings require dedicated dependencies and can cause segmentation faults or thread lockups if mixed directly inside modern GUI runtimes.
   - `ReductionRunner` executes `sans_auto_calibrate.reduction.worker` inside an isolated subprocess via `conda run -n <mantid_env>` or explicit `python_executable` (`sans_auto_calibrate/reduction/runner.py:65-72`).
   - The parent process monitors stdout/stderr asynchronously using background daemon reader threads (`runner.py:125-136`) and enforces a configurable timeout (`reduction_timeout_seconds`).

2. **GUI and Thread Marshalling**:
   - The GUI runs on the main Qt event loop.
   - The embedded HTTP server runs inside a separate daemon thread (`sans_auto_calibrate/ipc/server.py:168-175`).
   - Background HTTP threads submit jobs to a thread-safe `queue.Queue`.
   - A dedicated server worker thread executes jobs sequentially (`server.py:228-265`).
   - Communication between background threads and the Qt GUI is marshalled safely across thread boundaries via `_ServerSignalBridge` Qt Signals (`sans_auto_calibrate/gui/main_window.py:56-62`).

3. **Pure-Python Mock Fallback**:
   - When Mantid is not available or `use_mock_reducer` is enabled, `mock_pipeline.py` executes directly in pure Python (using NumPy, SciPy, and h5py).
   - This provides synthetic scattering and full file generation for offline testing, UI verification, and continuous development without requiring a multi-gigabyte Mantid installation.

---

## 5. Interface & Public API Contracts

### 5.1 REST IPC Server Endpoints (`sans_auto_calibrate.ipc.server`)

| Endpoint | Method | Parameters | Description |
|---|---|---|---|
| `/health` | GET | None | Server health status (`{"status": "ok", "timestamp": ...}`). |
| `/jobs` | GET | None | Returns list of all tracked calibration jobs and statuses. |
| `/jobs` | POST | JSON `CalibrationRequest` | Submits a calibration run. Supports `?wait=true` query or `wait: true` body. |
| `/jobs/<job_id>` | GET | `job_id` | Returns status and result of a specific job. |

### 5.2 Python Sequencer Client (`sans_auto_calibrate.ipc.client.ReducerClient`)

- Built strictly using Python's standard library (`urllib.request`, `json`, `threading`) to guarantee zero external dependency requirements when embedded inside ISIS instrument sequencer scripts.
- Primary methods:
  - `trigger_calibration(request, wait=True, timeout=...)`: Synchronous trigger.
  - `submit_calibration(request)`: Asynchronous trigger returning `job_id`.
  - `get_job(job_id)`: Poll job status.
  - `trigger_with_callback(request, callback_fn, ...)`: Spawns ephemeral HTTP receiver to receive asynchronous webhook notification.

### 5.3 Command-Line Interfaces

- `run_app.py` / `sans-auto-calibrate`: Launches the desktop PyQt GUI (`sans_auto_calibrate.gui.main_window:main`).
- `python -m sans_auto_calibrate.reduction.worker`: Subprocess CLI worker accepting `--request <path>`, `--settings <path>`, and `--result <path>`.

---

## 6. Architectural Assessments & Boundaries

- **Standalone Legacy Scripts**: `Auto_TOML_Writer.py`, `Masking_2D_data.py`, and root `gauss_coil_fit_SANS_group.py` were initial procedural prototypes developed directly against Mantid. While `sans_auto_calibrate` package incorporates their core algorithms, the root scripts remain unencapsulated with hardcoded paths.
- **State Management**: Calibration state is stateless per-job: inputs are defined in `CalibrationRequest`, merged with `AppSettings` via `resolve_calib_params()`, and outputs are written to filesystem artifacts and captured in `CalibrationResult`.
- **TOML Preservation**: The system avoids full TOML reconstruction by employing `tomlkit` for document AST surgery, ensuring user comments, ordering, and untouched tables are retained verbatim.
