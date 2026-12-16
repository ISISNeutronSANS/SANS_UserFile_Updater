# DEPENDENCY MAP: SANS Auto-Calibrate & UserFile Updater

This document maps all internal module relationships, external dependencies, system requirements, and network/filesystem couplings across the repository.

---

## 1. Internal Module Dependency Graph

```
sans_auto_calibrate/
├── models.py                   (Independent data structures, depends only on numpy)
├── config.py                   (Depends on models.py)
│
├── io/
│   ├── nxcansas.py             (Depends on models.py, h5py, numpy)
│   └── toml_writer.py          (Depends on tomlkit, tomllib, toml [fallback])
│
├── calibration/
│   ├── common.py               (Depends on config.py, models.py, io.nxcansas, io.toml_writer)
│   ├── masking.py              (Depends on io.nxcansas, numpy, [mantid.simpleapi])
│   ├── poly_gauss_coil.py      (Depends on gauss_coil_fit_SANS_group, numpy, scipy, [sasmodels/bumps], [mantid])
│   ├── gauss_coil_fit_SANS_gr. (Independent or wraps mantid.api.IFunction1D)
│   ├── plotting.py             (Depends on matplotlib, numpy)
│   ├── mantid_pipeline.py      (Depends on common, masking, poly_gauss_coil, config, io.*, models, plotting, [mantid])
│   └── mock_pipeline.py        (Depends on common, masking, poly_gauss_coil, config, io.*, models, plotting)
│
├── reduction/
│   ├── runner.py               (Depends on config, models, subprocess)
│   └── worker.py               (Depends on config, models, calibration.mantid_pipeline, calibration.mock_pipeline)
│
├── ipc/
│   ├── server.py               (Depends on config, models, reduction.runner, urllib, http.server)
│   └── client.py               (Pure standard library: urllib, json, threading)
│
└── gui/
    ├── qt_compat.py            (Dynamic binding loader: qtpy, PyQt6, PySide6, PyQt5)
    ├── plot_widget.py          (Depends on qt_compat, models, matplotlib)
    ├── settings_dialog.py      (Depends on qt_compat, config)
    └── main_window.py          (Depends on qt_compat, config, models, io.nxcansas, ipc.server, gui.*)
```

### Coupling & Cycle Evaluation
- **Cycles**: No cyclic imports exist across `sans_auto_calibrate` modules.
- **Leaf Nodes**: `models.py`, `qt_compat.py`, and `gauss_coil_fit_SANS_group.py` are clean leaf nodes.
- **Coupling Hotspots**: `mantid_pipeline.py` and `mock_pipeline.py` exhibit high fan-out, coupling calibration helpers, masking, curve fitting, IO serializers, and plotting routines.

---

## 2. External Package Dependencies

### 2.1 Core Runtime Dependencies (`pyproject.toml:dependencies`)

| Package | Minimum Version | Used In | Purpose | Status in Host Env |
|---|---|---|---|---|
| `numpy` | Unpinned | Universal | Array operations, numerical vectors, statistics | Installed (2.2.6) |
| `scipy` | Unpinned | `poly_gauss_coil.py` | Non-linear least-squares fitting (`curve_fit`) | Installed (1.15.2) |
| `matplotlib` | Unpinned | `plotting.py`, `plot_widget.py` | Artifact PNG generation and embedded Qt canvas | Installed (3.10.1) |
| `h5py` | Unpinned | `nxcansas.py` | HDF5 reader and writer for NXcanSAS data | Installed (3.13.0) |
| `qtpy` | Unpinned | `qt_compat.py` | Abstract Qt wrapper layer | Installed (2.4.2) |
| `tomlkit` | Unpinned | `toml_writer.py` | Comment-preserving, round-trip TOML editing | Installed (0.13.2) |

### 2.2 Optional & Scientific Extension Dependencies (`[project.optional-dependencies]`)

| Group | Package | Used In | Purpose | Status in Host Env |
|---|---|---|---|---|
| `gui` | `PyQt5` | `gui.qt_compat` | Alternative Qt binding (PySide6 currently loaded) | PySide6 active |
| `sasview` | `sasmodels` | `poly_gauss_coil.py` | SasView analytical scattering models | Optional (mock fallback) |
| `sasview` | `bumps` | `poly_gauss_coil.py` | Levenberg-Marquardt optimizer for sasmodels | Optional |
| `sasview` | `sasdata` | `poly_gauss_coil.py` | Data loader for SasView format | Optional |
| `test` | `pytest` | `tests/` | Unit and regression test runner | Installed (9.0.2) |

---

## 3. Mantid Scientific Environment Dependencies

The real instrument reduction pipeline depends on Mantid and ISISCommandInterface:

- `mantid.simpleapi`:
  - `ConfigService`: Manages data search directories (`setDataSearchDirs`).
  - `Load`: Loads raw ISIS NeXus run files (`.nxs`).
  - `Integration`: Sums time-of-flight spectra for masking.
  - `MaskDetectorsIf`: Applies upper and lower count threshold masks.
  - `ExtractMask`: Extracts detector mask indices to workspace.
  - `Fit`: Executes Levenberg-Marquardt curve fitting of `polyGaussCoil`.
  - `Scale`: Multiplies workspaces by scale factors.
  - `SaveNXcanSAS`: Serializes reduced workspaces to standard NXcanSAS HDF5.
  - `SaveNexus`: Saves intermediate NeXus workspaces.
  - `mtd`: Mantid AnalysisDataService singleton registry.
- `sans.command_interface.ISISCommandInterface` (`ici`):
  - Procedural ISIS reduction interface: `Clean()`, `ZOOM()`, `LOQ()`, `LARMOR()`, `SANS2D()`, `MaskFile()`, `AssignSample()`, `AssignCan()`, `TransmissionSample()`, `TransmissionCan()`, `WavRangeReduction()`, `PhiRangeReduction()`, `FindBeamCentre()`.

### Subprocess Conda Execution Boundary
- Real reductions execute inside a separate Conda environment specified by `AppSettings.conda_env` (default: `"mantid_env"`).
- Decouples the Python 3.13 / PySide6 host runtime from Mantid's Python environment (typically Python 3.8 or 3.10 with PyQt5).

---

## 4. Network and Filesystem Dependencies

1. **ISIS Archive Network Shares (UNC Paths)**:
   - Default search paths configured in `settings.json`:
     - `\\isis\inst$\NDXLARMOR\User\Masks`
     - `\\isis\inst$\NDXLARMOR\Instrument\data\cycle_26_4`
     - `\\isis\inst$\NDXZOOM\Instrument\data\cycle_25_5`
   - *Risk*: When running offline or off the ISIS network, accessing non-existent UNC shares introduces OS timeout latencies on Windows unless mock mode or local directory paths are configured.
2. **Local Machine Hardcoded Paths**:
   - `settings.json` points to:
     - `C:/SANS_autocalibrate/USER_LARMOR.TOML`
     - `C:/SANS_autocalibrate/calibration_output/...`
   - *Risk*: Will fail if the repository is cloned to a different path or run on Linux/macOS unless sanitized to repository-relative paths.

---

## 5. Python Runtime Compatibility Analysis

- `pyproject.toml` requires `python = ">=3.10"`.
- Tested and verified on **Python 3.13.14 (win32)** using PySide6 6.10.1.
- Built-in `tomllib` is used for pure-Python parsing when Python $\ge 3.11$.
- `qt_compat.py` provides resilient cross-compatibility across `PySide6`, `PyQt6`, `PyQt5`, and `qtpy`.
