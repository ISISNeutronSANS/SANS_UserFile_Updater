"""Reader and writer for NXcanSAS HDF5 (.h5) and ASCII (.dat/.txt) SANS files."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional
import uuid

import h5py
import numpy as np

from sans_auto_calibrate.models import ReducedDataset


def _decode_attr(value: object, default: str = "") -> str:
    if value is None:
        return default
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def save_1d_nxcansas(
    file_path: str | Path,
    q: np.ndarray,
    intensity: np.ndarray,
    intensity_err: Optional[np.ndarray] = None,
    q_err: Optional[np.ndarray] = None,
    title: str = "SANS 1D Reduction",
    metadata: Optional[Dict[str, object]] = None,
) -> Path:
    """Write a 1D I(Q) dataset in NXcanSAS HDF5 format."""
    target = Path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    with h5py.File(target, "w") as h5:
        h5.attrs["default"] = "sasentry01"
        entry = h5.create_group("sasentry01")
        entry.attrs["NX_class"] = "NXentry"
        entry.attrs["canSAS_class"] = "SASentry"
        entry.attrs["version"] = "1.1"
        entry.attrs["default"] = "sasdata01"
        entry.create_dataset("title", data=title)
        entry.create_dataset("definition", data="NXcanSAS")

        data_grp = entry.create_group("sasdata01")
        data_grp.attrs["NX_class"] = "NXdata"
        data_grp.attrs["canSAS_class"] = "SASdata"
        data_grp.attrs["signal"] = "I"
        data_grp.attrs["I_axes"] = "Q"
        data_grp.attrs["Q_indices"] = np.array([0], dtype=np.int32)

        d_i = data_grp.create_dataset("I", data=np.asarray(intensity, dtype=np.float64))
        d_i.attrs["units"] = "1/cm"
        d_q = data_grp.create_dataset("Q", data=np.asarray(q, dtype=np.float64))
        d_q.attrs["units"] = "1/A"

        if intensity_err is not None:
            d_i.attrs["uncertainties"] = "Idev"
            d_ie = data_grp.create_dataset(
                "Idev", data=np.asarray(intensity_err, dtype=np.float64)
            )
            d_ie.attrs["units"] = "1/cm"

        if q_err is not None:
            d_q.attrs["uncertainties"] = "Qdev"
            d_qe = data_grp.create_dataset(
                "Qdev", data=np.asarray(q_err, dtype=np.float64)
            )
            d_qe.attrs["units"] = "1/A"

        if metadata:
            note_grp = entry.create_group("sasnote")
            note_grp.attrs["NX_class"] = "NXnote"
            for key, val in metadata.items():
                note_grp.attrs[str(key)] = str(val)

    return target


def save_2d_nxcansas(
    file_path: str | Path,
    qx: np.ndarray,
    qy: np.ndarray,
    intensity: np.ndarray,
    intensity_err: Optional[np.ndarray] = None,
    title: str = "SANS 2D Reduction",
    metadata: Optional[Dict[str, object]] = None,
    q_units: str = "1/A",
    i_units: str = "1/cm",
) -> Path:
    """Write a 2D I(Qx, Qy) or 2D detector map dataset in NXcanSAS HDF5 format."""
    target = Path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    with h5py.File(target, "w") as h5:
        h5.attrs["default"] = "sasentry01"
        entry = h5.create_group("sasentry01")
        entry.attrs["NX_class"] = "NXentry"
        entry.attrs["canSAS_class"] = "SASentry"
        entry.attrs["version"] = "1.1"
        entry.attrs["default"] = "sasdata01"
        entry.create_dataset("title", data=title)
        entry.create_dataset("definition", data="NXcanSAS")

        data_grp = entry.create_group("sasdata01")
        data_grp.attrs["NX_class"] = "NXdata"
        data_grp.attrs["canSAS_class"] = "SASdata"
        data_grp.attrs["signal"] = "I"
        data_grp.attrs["I_axes"] = np.array(["Qy", "Qx"], dtype=h5py.string_dtype())

        d_i = data_grp.create_dataset("I", data=np.asarray(intensity, dtype=np.float64))
        d_i.attrs["units"] = i_units
        d_qx = data_grp.create_dataset("Qx", data=np.asarray(qx, dtype=np.float64))
        d_qx.attrs["units"] = q_units
        d_qy = data_grp.create_dataset("Qy", data=np.asarray(qy, dtype=np.float64))
        d_qy.attrs["units"] = q_units

        if intensity_err is not None:
            d_i.attrs["uncertainties"] = "Idev"
            d_ie = data_grp.create_dataset(
                "Idev", data=np.asarray(intensity_err, dtype=np.float64)
            )
            d_ie.attrs["units"] = i_units

        if metadata:
            note_grp = entry.create_group("sasnote")
            note_grp.attrs["NX_class"] = "NXnote"
            for key, val in metadata.items():
                note_grp.attrs[str(key)] = str(val)

    return target


def _find_sasdata_group(h5: h5py.File) -> h5py.Group:
    """Locate the first SASdata / NXdata group containing an 'I' dataset."""
    found: list[h5py.Group] = []

    def visitor(_name: str, obj: object) -> None:
        if isinstance(obj, h5py.Group):
            cansas = _decode_attr(obj.attrs.get("canSAS_class"))
            nx_class = _decode_attr(obj.attrs.get("NX_class"))
            if (cansas == "SASdata" or nx_class == "NXdata") and "I" in obj:
                found.append(obj)

    h5.visititems(visitor)
    if found:
        return found[0]
    raise ValueError("No NXcanSAS SASdata/NXdata group containing 'I' found in file.")


def _load_hdf5_nxcansas(path: Path, label: Optional[str] = None) -> ReducedDataset:
    with h5py.File(path, "r") as h5:
        data_grp = _find_sasdata_group(h5)
        intensity = np.asarray(data_grp["I"][()], dtype=np.float64)
        i_units = _decode_attr(data_grp["I"].attrs.get("units"), "1/cm")

        err_name = _decode_attr(data_grp["I"].attrs.get("uncertainties"), "")
        intensity_err = None
        for candidate in (err_name, "Idev", "I_err", "I_error"):
            if candidate and candidate in data_grp:
                intensity_err = np.asarray(data_grp[candidate][()], dtype=np.float64)
                break

        meta: Dict[str, object] = {}
        parent = data_grp.parent
        title = None
        if isinstance(parent, h5py.Group):
            if "title" in parent:
                raw_title = parent["title"][()]
                title = _decode_attr(raw_title)
            if "sasnote" in parent:
                for k, v in parent["sasnote"].attrs.items():
                    meta[str(k)] = _decode_attr(v)

        display_label = label or title or path.stem
        data_type = str(meta.get("data_type", "scattering"))

        if intensity.ndim == 2 or ("Qx" in data_grp and "Qy" in data_grp):
            qx = np.asarray(data_grp["Qx"][()], dtype=np.float64)
            qy = np.asarray(data_grp["Qy"][()], dtype=np.float64)
            q_units = _decode_attr(data_grp["Qx"].attrs.get("units"), "1/A")
            if intensity.ndim == 1:
                intensity = intensity.reshape(len(qy), len(qx))
            return ReducedDataset(
                dataset_id=uuid.uuid4().hex[:10],
                label=display_label,
                file_path=str(path),
                ndim=2,
                intensity=intensity,
                intensity_err=intensity_err,
                qx=qx,
                qy=qy,
                q_units=q_units,
                i_units=i_units,
                x_label=str(meta.get("x_label", "Qx")),
                y_label=str(meta.get("y_label", "Qy")),
                data_type=data_type,
                metadata=meta,
            )

        q = np.asarray(data_grp["Q"][()], dtype=np.float64)
        q_units = _decode_attr(data_grp["Q"].attrs.get("units"), "1/A")
        q_err = None
        q_err_name = _decode_attr(data_grp["Q"].attrs.get("uncertainties"), "")
        for candidate in (q_err_name, "Qdev", "Q_err", "dQ"):
            if candidate and candidate in data_grp:
                q_err = np.asarray(data_grp[candidate][()], dtype=np.float64)
                break

        q = np.squeeze(q)
        intensity = np.squeeze(intensity)
        if intensity_err is not None:
            intensity_err = np.squeeze(intensity_err)
        if q_err is not None:
            q_err = np.squeeze(q_err)

        if q.ndim == 1 and intensity.ndim == 1 and len(q) == len(intensity) + 1:
            q = 0.5 * (q[:-1] + q[1:])

        return ReducedDataset(
            dataset_id=uuid.uuid4().hex[:10],
            label=display_label,
            file_path=str(path),
            ndim=1,
            q=q,
            intensity=intensity,
            intensity_err=intensity_err,
            q_err=q_err,
            q_units=q_units,
            i_units=i_units,
            x_label=str(meta.get("x_label", "Q")),
            y_label=str(meta.get("y_label", "I(Q)")),
            data_type=data_type,
            metadata=meta,
        )


def save_transmission_ascii(
    file_path: str | Path,
    wavelength: np.ndarray,
    transmission: np.ndarray,
    transmission_err: Optional[np.ndarray] = None,
    title: str = "SANS Transmission",
    metadata: Optional[Dict[str, object]] = None,
) -> Path:
    """Save 1D transmission T(wavelength) data as a self-describing ASCII .dat file."""
    target = Path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    wl = np.asarray(wavelength, dtype=np.float64).ravel()
    tr = np.asarray(transmission, dtype=np.float64).ravel()
    if len(wl) == len(tr) + 1:
        wl = 0.5 * (wl[:-1] + wl[1:])

    header_lines = [
        f"title: {title}",
        "data_type: transmission",
        "x_label: Wavelength",
        "x_units: A",
        "y_label: Transmission",
        "y_units: ",
    ]
    if metadata:
        for k, v in metadata.items():
            header_lines.append(f"{k}: {v}")

    if transmission_err is not None:
        err = np.asarray(transmission_err, dtype=np.float64).ravel()
        header_lines.append("Columns: Wavelength(A)  Transmission  Error")
        data = np.column_stack([wl, tr, err])
    else:
        header_lines.append("Columns: Wavelength(A)  Transmission")
        data = np.column_stack([wl, tr])

    np.savetxt(target, data, header="\n".join(header_lines), comments="# ", fmt="%.8g")
    return target


def _load_ascii_1d(path: Path, label: Optional[str] = None) -> ReducedDataset:
    """Load a whitespace-delimited 1D SANS or transmission file (columns: X, Y, [dY, [dX]])."""
    meta: Dict[str, object] = {}
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            stripped = line.strip()
            if not stripped:
                continue
            if not stripped.startswith("#"):
                break
            content = stripped.lstrip("#").strip()
            if ":" in content:
                key, val = content.split(":", 1)
                meta[key.strip()] = val.strip()

    arr = np.loadtxt(path, comments="#")
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    if arr.shape[1] < 2:
        raise ValueError(f"ASCII file {path} must have at least 2 columns (X, Y).")
    x = arr[:, 0]
    y = arr[:, 1]
    y_err = arr[:, 2] if arr.shape[1] >= 3 else None
    x_err = arr[:, 3] if arr.shape[1] >= 4 else None

    data_type = str(meta.get("data_type", "scattering"))
    default_x_label = "Wavelength" if data_type == "transmission" else "Q"
    default_x_units = "A" if data_type == "transmission" else "1/A"
    default_y_label = "Transmission" if data_type == "transmission" else "I(Q)"
    default_y_units = "" if data_type == "transmission" else "1/cm"

    title = str(meta["title"]) if "title" in meta and meta["title"] else None

    return ReducedDataset(
        dataset_id=uuid.uuid4().hex[:10],
        label=label or title or path.stem,
        file_path=str(path),
        ndim=1,
        q=x,
        intensity=y,
        intensity_err=y_err,
        q_err=x_err,
        q_units=str(meta.get("x_units", default_x_units)),
        i_units=str(meta.get("y_units", default_y_units)),
        x_label=str(meta.get("x_label", default_x_label)),
        y_label=str(meta.get("y_label", default_y_label)),
        data_type=data_type,
        metadata=meta,
    )


def load_reduced_dataset(
    file_path: str | Path,
    label: Optional[str] = None,
) -> ReducedDataset:
    """Load a reduced SANS dataset from NXcanSAS HDF5 (.h5/.nxs) or ASCII (.dat/.txt)."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Reduced data file not found: {path}")

    suffix = path.suffix.lower()
    if suffix in (".h5", ".hdf5", ".nxs"):
        return _load_hdf5_nxcansas(path, label=label)
    if suffix in (".dat", ".txt", ".csv"):
        return _load_ascii_1d(path, label=label)

    try:
        return _load_hdf5_nxcansas(path, label=label)
    except Exception:
        return _load_ascii_1d(path, label=label)
