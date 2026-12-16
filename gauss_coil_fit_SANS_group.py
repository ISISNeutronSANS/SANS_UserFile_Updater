"""Backward-compatibility proxy for gauss_coil_fit_SANS_group.

Authoritative implementation has been consolidated into
`sans_auto_calibrate.calibration.gauss_coil_fit_SANS_group`.
"""

import sans_auto_calibrate.calibration.gauss_coil_fit_SANS_group as _impl

# Re-export all symbols
for _k, _v in _impl.__dict__.items():
    if not _k.startswith("__"):
        globals()[_k] = _v
