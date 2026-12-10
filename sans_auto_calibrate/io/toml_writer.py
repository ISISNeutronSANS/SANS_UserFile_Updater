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


def create_default_sans_toml(instrument: str = "ZOOM") -> Dict[str, Any]:
    """Build a minimal Mantid V1-schema-compliant ISIS SANS TOML dictionary."""
    inst = (instrument or "ZOOM").strip().upper()
    if inst == "LOQ":
        wav = {"start": 2.7, "step": 0.03, "stop": 10.5, "type": "Log"}
        centre = {"x": 0.323, "y": 0.325}
    elif inst == "LARMOR":
        wav = {"start": 0.9, "step": 0.03, "stop": 13.0, "type": "Log"}
        centre = {"x": 0.0, "y": 0.0}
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
                "collimation_length": 4.0,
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


def update_sans_toml(
    input_path: Optional[str | Path],
    output_path: str | Path,
    new_values: Dict[str, Any],
    *,
    instrument: str = "ZOOM",
    replace_mask_files: bool = False,
) -> Dict[str, Any]:
    """Load an existing ISIS SANS TOML (or create defaults), apply calibration updates, and save.

    Follows the mapping from ``Auto_TOML_Writer.py`` while ensuring missing sections
    are created safely and keeping full compatibility with Mantid's V1 TOML schema:
    - ``norm_monitor`` -> ``instrument.configuration.norm_monitor``
    - ``trans_monitor`` -> ``instrument.configuration.trans_monitor``
    - ``collimation`` -> ``instrument.configuration.collimation_length``
    - ``rear_centre`` -> ``detector.configuration.rear_centre`` (``{'x': ..., 'y': ...}``)
    - ``front_centre`` -> ``detector.configuration.front_centre`` (if provided)
    - ``rear_scale`` -> divides existing ``detector.configuration.rear_scale`` by ``rear_scale``
      (when ``rear_scale`` is the fitted ``I0_fit / I0_expected`` ratio, matching ``Auto_TOML_Writer.py``)
    - ``rear_scale_absolute`` -> sets ``detector.configuration.rear_scale`` directly if provided
    - ``wavelength`` -> ``binning.wavelength``
    - ``binning`` -> ``binning.1d_reduction.binning``
    - ``mask_files`` -> ``mask.mask_files`` (merged or replaced)
    - ``h1``, ``w1``, ``h2``, ``w2`` -> ``q_resolution.<key>``
    - ``calibration_metadata`` -> ``metadata`` (valid arbitrary keys in Mantid V1 TOML schema)
    """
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
            qres_tbl[key] = float(new_values[key])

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
