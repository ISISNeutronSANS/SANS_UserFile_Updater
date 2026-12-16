"""ISIS SANS TOML reader, schema-safe updater, and pure-Python TOML serializer."""

from __future__ import annotations

import copy
import difflib
import math
from pathlib import Path
import re
import tomllib
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    import toml as _toml_pkg  # type: ignore[import-not-found]
except ImportError:
    _toml_pkg = None

try:
    import tomlkit as _tomlkit_pkg
except ImportError:
    _tomlkit_pkg = None


_BARE_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _format_key(key: str) -> str:
    if _BARE_KEY_RE.match(key):
        return key
    escaped = key.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _format_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isnan(value):
            return "nan"
        if math.isinf(value):
            return "inf" if value > 0 else "-inf"
        return repr(value)
    if isinstance(value, str):
        escaped = (
            value.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\n", "\\n")
            .replace("\r", "\\r")
            .replace("\t", "\\t")
        )
        return f'"{escaped}"'
    if isinstance(value, (list, tuple)):
        items = ", ".join(_format_scalar(v) for v in value)
        return f"[{items}]"
    return _format_scalar(str(value))


def dumps_toml(data: Dict[str, Any]) -> str:
    """Serialize a nested dictionary to valid TOML text.

    Uses ``toml.dumps`` when the ``toml`` package is available (e.g. inside
    ``mantid_env``), falling back to a self-contained pure-Python serializer
    compatible with Python's standard ``tomllib`` parser.
    """
    if _toml_pkg is not None:
        return _toml_pkg.dumps(data)

    lines: List[str] = []

    def _emit_table(tbl: Dict[str, Any], prefix: Tuple[str, ...]) -> None:
        scalars: List[Tuple[str, Any]] = []
        subtables: List[Tuple[str, Dict[str, Any]]] = []
        array_tables: List[Tuple[str, List[Dict[str, Any]]]] = []

        for k, v in tbl.items():
            if v is None:
                continue
            if isinstance(v, dict):
                subtables.append((str(k), v))
            elif isinstance(v, list) and v and all(isinstance(el, dict) for el in v):
                array_tables.append((str(k), v))
            else:
                scalars.append((str(k), v))

        if prefix:
            header = ".".join(_format_key(p) for p in prefix)
            lines.append(f"[{header}]")

        for k, v in scalars:
            lines.append(f"{_format_key(k)} = {_format_scalar(v)}")

        if prefix or scalars:
            lines.append("")

        for k, sub in subtables:
            _emit_table(sub, (*prefix, k))

        for k, arr in array_tables:
            arr_header = ".".join(_format_key(p) for p in (*prefix, k))
            for item in arr:
                lines.append(f"[[{arr_header}]]")
                for sub_k, sub_v in item.items():
                    if sub_v is not None and not isinstance(sub_v, dict):
                        lines.append(f"{_format_key(str(sub_k))} = {_format_scalar(sub_v)}")
                lines.append("")

    _emit_table(data, ())
    return "\n".join(lines).rstrip() + "\n"


def load_toml(path: str | Path) -> Dict[str, Any]:
    """Load a TOML file using ``tomllib`` (UTF-8)."""
    target = Path(path)
    with target.open("rb") as fh:
        return tomllib.load(fh)


def dump_toml(data: Dict[str, Any], path: str | Path) -> Path:
    """Write a TOML dictionary to ``path``."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(dumps_toml(data), encoding="utf-8")
    return target


def create_default_sans_toml(instrument: str = "LARMOR") -> Dict[str, Any]:
    """Build a minimal Mantid V1-schema-compliant ISIS SANS TOML dictionary."""
    inst = (instrument or "LARMOR").strip().upper()
    collimation = 4.0
    if inst == "LOQ":
        wav = {"start": 2.7, "step": 0.03, "stop": 10.5, "type": "Log"}
        centre = {"x": 0.323, "y": 0.325}
    elif inst == "LARMOR":
        wav = {"start": 0.9, "step": 0.025, "stop": 13.0, "type": "Log"}
        centre = {"x": -0.006, "y": 0.001}
        collimation = 5.0
    elif inst == "SANS2D":
        wav = {"start": 1.75, "step": 0.03, "stop": 16.5, "type": "Log"}
        centre = {"x": 0.0, "y": 0.0}
    else:
        wav = {"start": 4.3, "step": 0.03, "stop": 16.5, "type": "Log"}
        centre = {"x": -0.21, "y": -0.026}

    return {
        "toml_file_version": 1,
        "instrument": {
            "name": inst,
            "configuration": {
                "norm_monitor": "M1",
                "trans_monitor": "M4",
                "collimation_length": collimation,
            },
        },
        "detector": {
            "configuration": {
                "selected_detector": "rear",
                "rear_scale": 1.0,
                "rear_centre": centre,
            }
        },
        "binning": {
            "wavelength": wav,
            "1d_reduction": {
                "binning": "0.005,-0.09,0.04,-0.04,0.8",
            },
        },
        "mask": {
            "mask_files": [],
        },
        "q_resolution": {
            "enabled": True,
            "h1": 20.0,
            "w1": 20.0,
            "h2": 12.0,
            "w2": 12.0,
        },
        "metadata": {},
    }


def _ensure_nested(root: Dict[str, Any], *keys: str) -> Dict[str, Any]:
    curr = root
    for k in keys:
        nxt = curr.get(k)
        if not isinstance(nxt, dict):
            nxt = {}
            curr[k] = nxt
        curr = nxt
    return curr


def _merge_mask_files(existing: Any, additions: Iterable[str], replace: bool) -> List[str]:
    merged: List[str] = [] if replace else [str(x) for x in (existing or []) if str(x).strip()]
    for item in additions:
        s = str(item).strip()
        if s and s not in merged:
            merged.append(s)
    return merged


def _normalize_aperture_mm(val: Any) -> float:
    """Ensure aperture dimension is in millimetres (mm).

    If incoming value <= 0.5 (e.g. 0.020, 0.008), it is in metres and is converted to mm (* 1000.0).
    """
    f = float(val)
    if 0.0 < f <= 0.5:
        return f * 1000.0
    return f


def _update_with_tomlkit(
    input_path: str | Path,
    output_path: str | Path,
    new_values: Dict[str, Any],
    *,
    replace_mask_files: bool = False,
) -> Dict[str, Any]:
    text = Path(input_path).read_text(encoding="utf-8")
    doc = _tomlkit_pkg.parse(text)

    def _ensure_doc_table(curr: Any, *keys: str) -> Any:
        for k in keys:
            if k not in curr:
                curr[k] = _tomlkit_pkg.table()
            curr = curr[k]
        return curr

    # 1. Instrument configuration
    if any(new_values.get(k) is not None for k in ("norm_monitor", "trans_monitor", "collimation")):
        inst_cfg = _ensure_doc_table(doc, "instrument", "configuration")
        if new_values.get("norm_monitor") is not None:
            inst_cfg["norm_monitor"] = str(new_values["norm_monitor"])
        if new_values.get("trans_monitor") is not None:
            inst_cfg["trans_monitor"] = str(new_values["trans_monitor"])
        if new_values.get("collimation") is not None:
            inst_cfg["collimation_length"] = float(new_values["collimation"])

    # 2. Detector configuration
    if any(new_values.get(k) is not None for k in ("rear_centre", "front_centre", "rear_scale", "rear_scale_absolute")):
        det_cfg = _ensure_doc_table(doc, "detector", "configuration")
        if new_values.get("rear_centre") is not None:
            rc = new_values["rear_centre"]
            if "rear_centre" in det_cfg and hasattr(det_cfg["rear_centre"], "__setitem__"):
                det_cfg["rear_centre"]["x"] = float(rc["x"])
                det_cfg["rear_centre"]["y"] = float(rc["y"])
            else:
                it = _tomlkit_pkg.inline_table()
                it.update({"x": float(rc["x"]), "y": float(rc["y"])})
                det_cfg["rear_centre"] = it

        if new_values.get("front_centre") is not None:
            fc = new_values["front_centre"]
            if "front_centre" in det_cfg and hasattr(det_cfg["front_centre"], "__setitem__"):
                det_cfg["front_centre"]["x"] = float(fc["x"])
                det_cfg["front_centre"]["y"] = float(fc["y"])
            else:
                it = _tomlkit_pkg.inline_table()
                it.update({"x": float(fc["x"]), "y": float(fc["y"])})
                det_cfg["front_centre"] = it

        old_scale = float(det_cfg.get("rear_scale", 1.0))
        if new_values.get("rear_scale_absolute") is not None:
            det_cfg["rear_scale"] = round(float(new_values["rear_scale_absolute"]), 8)
        elif new_values.get("rear_scale") is not None:
            scale_factor = float(new_values["rear_scale"])
            if scale_factor <= 0:
                raise ValueError(f"Calibration scale factor must be positive, got {scale_factor}.")
            det_cfg["rear_scale"] = round(old_scale / scale_factor, 8)

    # 3. Binning
    if new_values.get("wavelength") is not None:
        wav = new_values["wavelength"]
        bin_tbl = _ensure_doc_table(doc, "binning")
        if "wavelength" in bin_tbl and hasattr(bin_tbl["wavelength"], "__setitem__"):
            for k in ("start", "step", "stop", "type"):
                if wav.get(k) is not None:
                    bin_tbl["wavelength"][k] = wav[k]
        else:
            it = _tomlkit_pkg.inline_table()
            it.update({k: v for k, v in wav.items() if v is not None})
            bin_tbl["wavelength"] = it

    if new_values.get("binning") is not None:
        red_1d = _ensure_doc_table(doc, "binning", "1d_reduction")
        red_1d["binning"] = str(new_values["binning"])

    # 4. Mask files
    if new_values.get("mask_files") is not None:
        mask_tbl = _ensure_doc_table(doc, "mask")
        if replace_mask_files or "mask_files" not in mask_tbl:
            mask_tbl["mask_files"] = list(new_values["mask_files"])
        else:
            existing = [str(x) for x in mask_tbl["mask_files"]]
            for item in new_values["mask_files"]:
                s = str(item).strip()
                if s and s not in existing:
                    mask_tbl["mask_files"].append(s)

    # 5. Q resolution (all apertures strictly in millimetres)
    qres_keys = ("h1", "w1", "h2", "w2", "delta_r", "moderator")
    if any(new_values.get(k) is not None for k in qres_keys):
        qres_tbl = _ensure_doc_table(doc, "q_resolution")
        for k in ("h1", "w1", "h2", "w2"):
            if new_values.get(k) is not None:
                qres_tbl[k] = _normalize_aperture_mm(new_values[k])
        if new_values.get("delta_r") is not None:
            qres_tbl["delta_r"] = float(new_values["delta_r"])
        if new_values.get("moderator") is not None:
            qres_tbl["moderator_file"] = str(new_values["moderator"])

    # 6. Metadata
    if isinstance(new_values.get("calibration_metadata"), dict):
        meta_tbl = _ensure_doc_table(doc, "metadata")
        for mk, mv in new_values["calibration_metadata"].items():
            if mv is not None:
                meta_tbl[str(mk)] = mv

    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(_tomlkit_pkg.dumps(doc), encoding="utf-8")
    return load_toml(out_p)


def update_sans_toml(
    input_path: Optional[str | Path],
    output_path: str | Path,
    new_values: Dict[str, Any],
    *,
    instrument: str = "LARMOR",
    replace_mask_files: bool = False,
) -> Dict[str, Any]:
    """Load an existing ISIS SANS TOML (or create defaults), apply calibration updates, and save.

    When updating an existing user TOML file, uses ``tomlkit`` to surgically update
    only the relevant calibrated fields, preserving all existing comments, indentation,
    formatting, and untouched custom tables/fields.
    """
    if input_path and Path(input_path).exists() and _tomlkit_pkg is not None:
        try:
            return _update_with_tomlkit(
                input_path,
                output_path,
                new_values,
                replace_mask_files=replace_mask_files,
            )
        except Exception:
            # Fall back to dictionary-based updater if tomlkit encountered unexpected syntax
            pass

    if input_path and Path(input_path).exists():
        config = load_toml(input_path)
    else:
        config = create_default_sans_toml(instrument=instrument)

    updated = copy.deepcopy(config)

    inst_cfg = _ensure_nested(updated, "instrument", "configuration")
    if new_values.get("norm_monitor") is not None:
        inst_cfg["norm_monitor"] = str(new_values["norm_monitor"])
    if new_values.get("trans_monitor") is not None:
        inst_cfg["trans_monitor"] = str(new_values["trans_monitor"])
    if new_values.get("collimation") is not None:
        inst_cfg["collimation_length"] = float(new_values["collimation"])

    det_cfg = _ensure_nested(updated, "detector", "configuration")
    if new_values.get("rear_centre") is not None:
        rc = new_values["rear_centre"]
        det_cfg["rear_centre"] = {"x": float(rc["x"]), "y": float(rc["y"])}
    if new_values.get("front_centre") is not None:
        fc = new_values["front_centre"]
        det_cfg["front_centre"] = {"x": float(fc["x"]), "y": float(fc["y"])}

    old_scale = float(det_cfg.get("rear_scale", 1.0))
    if new_values.get("rear_scale_absolute") is not None:
        det_cfg["rear_scale"] = float(new_values["rear_scale_absolute"])
    elif new_values.get("rear_scale") is not None:
        scale_factor = float(new_values["rear_scale"])
        if scale_factor <= 0:
            raise ValueError(f"Calibration scale factor must be positive, got {scale_factor}.")
        det_cfg["rear_scale"] = old_scale / scale_factor

    bin_cfg = _ensure_nested(updated, "binning")
    if new_values.get("wavelength") is not None:
        wav = new_values["wavelength"]
        wav_tbl = _ensure_nested(bin_cfg, "wavelength")
        for k in ("start", "step", "stop", "type"):
            if wav.get(k) is not None:
                wav_tbl[k] = wav[k]

    if new_values.get("binning") is not None:
        red_1d = _ensure_nested(bin_cfg, "1d_reduction")
        red_1d["binning"] = str(new_values["binning"])

    if new_values.get("mask_files") is not None:
        mask_tbl = _ensure_nested(updated, "mask")
        mask_tbl["mask_files"] = _merge_mask_files(
            mask_tbl.get("mask_files"),
            new_values["mask_files"],
            replace=replace_mask_files,
        )

    qres_tbl = _ensure_nested(updated, "q_resolution")
    for key in ("h1", "w1", "h2", "w2"):
        if new_values.get(key) is not None:
            qres_tbl[key] = _normalize_aperture_mm(new_values[key])

    if isinstance(new_values.get("calibration_metadata"), dict):
        meta_tbl = _ensure_nested(updated, "metadata")
        for mk, mv in new_values["calibration_metadata"].items():
            if mv is not None:
                meta_tbl[str(mk)] = mv

    dump_toml(updated, output_path)
    return updated


def compute_toml_diff(
    before_path: Optional[str | Path],
    after_path: str | Path,
) -> str:
    """Return a unified diff between two TOML files (or before=empty if absent)."""
    before_lines: List[str] = []
    before_name = "none"
    if before_path and Path(before_path).exists():
        before_name = str(Path(before_path).name)
        before_lines = Path(before_path).read_text(encoding="utf-8", errors="replace").splitlines()

    after_p = Path(after_path)
    after_lines = after_p.read_text(encoding="utf-8", errors="replace").splitlines()
    diff = difflib.unified_diff(
        before_lines,
        after_lines,
        fromfile=before_name,
        tofile=after_p.name,
        lineterm="",
    )
    return "\n".join(diff)
