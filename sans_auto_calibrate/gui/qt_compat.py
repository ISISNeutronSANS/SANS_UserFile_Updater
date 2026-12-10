"""Qt compatibility layer supporting qtpy, PyQt6, PySide6, and PyQt5."""

from __future__ import annotations

import importlib.util

QT_BINDING = ""

for _candidate in ("qtpy", "PyQt6", "PySide6", "PyQt5"):
    if importlib.util.find_spec(_candidate) is not None:
        QT_BINDING = _candidate
        break

if QT_BINDING == "qtpy":
    from qtpy import QtCore, QtGui, QtWidgets  # type: ignore[import-not-found]
    from qtpy.QtCore import QObject, Qt, Signal  # type: ignore[import-not-found]
elif QT_BINDING == "PyQt6":
    from PyQt6 import QtCore, QtGui, QtWidgets  # type: ignore[import-not-found]
    from PyQt6.QtCore import QObject, Qt, pyqtSignal as Signal  # type: ignore[import-not-found]
elif QT_BINDING == "PySide6":
    from PySide6 import QtCore, QtGui, QtWidgets  # type: ignore[import-not-found]
    from PySide6.QtCore import QObject, Qt, Signal  # type: ignore[import-not-found]
elif QT_BINDING == "PyQt5":
    from PyQt5 import QtCore, QtGui, QtWidgets
    from PyQt5.QtCore import QObject, Qt, pyqtSignal as Signal
else:
    raise ImportError(
        "No supported Qt binding found. Install one of: qtpy + PyQt6/PySide6/PyQt5."
    )

# QAction lives in QtGui in Qt6 and QtWidgets in Qt5
QAction = getattr(QtGui, "QAction", None) or getattr(QtWidgets, "QAction")

# Matplotlib Qt backend (backend_qtagg supports Qt5 and Qt6 in matplotlib >= 3.5)
try:
    from matplotlib.backends.backend_qtagg import (
        FigureCanvasQTAgg,
        NavigationToolbar2QT,
    )
except ImportError:
    from matplotlib.backends.backend_qt5agg import (
        FigureCanvasQTAgg,
        NavigationToolbar2QT,
    )

# Scoped enum compatibility helpers (PyQt6 requires scoped enums; PyQt5 uses unscoped)
_Orientation = getattr(Qt, "Orientation", Qt)
QT_HORIZONTAL = _Orientation.Horizontal
QT_VERTICAL = _Orientation.Vertical

_ItemDataRole = getattr(Qt, "ItemDataRole", Qt)
QT_USER_ROLE = _ItemDataRole.UserRole

_ItemFlag = getattr(Qt, "ItemFlag", Qt)
QT_ITEM_USER_CHECKABLE = _ItemFlag.ItemIsUserCheckable

_CheckState = getattr(Qt, "CheckState", Qt)
QT_CHECKED = _CheckState.Checked
QT_UNCHECKED = _CheckState.Unchecked

_FrameShape = getattr(QtWidgets.QFrame, "Shape", QtWidgets.QFrame)
QFRAME_STYLED_PANEL = _FrameShape.StyledPanel

_StdBtn = getattr(QtWidgets.QDialogButtonBox, "StandardButton", QtWidgets.QDialogButtonBox)
BTN_OK = _StdBtn.Ok
BTN_CANCEL = _StdBtn.Cancel

_DialogCode = getattr(QtWidgets.QDialog, "DialogCode", QtWidgets.QDialog)
DIALOG_ACCEPTED = _DialogCode.Accepted


def exec_qt(obj) -> int:
    """Call .exec() on Qt6/Qt5.15+ or fall back to .exec_() on older Qt5."""
    fn = getattr(obj, "exec", None) or getattr(obj, "exec_")
    return int(fn())


__all__ = [
    "BTN_CANCEL",
    "BTN_OK",
    "DIALOG_ACCEPTED",
    "FigureCanvasQTAgg",
    "NavigationToolbar2QT",
    "QAction",
    "QFRAME_STYLED_PANEL",
    "QObject",
    "QT_BINDING",
    "QT_CHECKED",
    "QT_HORIZONTAL",
    "QT_ITEM_USER_CHECKABLE",
    "QT_UNCHECKED",
    "QT_USER_ROLE",
    "QT_VERTICAL",
    "Qt",
    "QtCore",
    "QtGui",
    "QtWidgets",
    "Signal",
    "exec_qt",
]
