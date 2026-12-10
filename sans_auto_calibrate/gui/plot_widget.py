"""Embedded Matplotlib plotting widget with axis, scale, and error-bar controls."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from matplotlib.colors import LogNorm
from matplotlib.figure import Figure
import numpy as np

from sans_auto_calibrate.gui.qt_compat import (
    FigureCanvasQTAgg,
    NavigationToolbar2QT,
    QFRAME_STYLED_PANEL,
    QtWidgets,
    Signal,
)

QCheckBox = QtWidgets.QCheckBox
QComboBox = QtWidgets.QComboBox
QFrame = QtWidgets.QFrame
QGridLayout = QtWidgets.QGridLayout
QHBoxLayout = QtWidgets.QHBoxLayout
QLabel = QtWidgets.QLabel
QLineEdit = QtWidgets.QLineEdit
QPushButton = QtWidgets.QPushButton
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from sans_auto_calibrate.models import ReducedDataset


@dataclass
class PlotOptions:
    """User-configurable plotting state."""

    x_scale: str = "log"  # "linear" or "log"
    y_scale: str = "log"  # "linear" or "log"
    x_auto: bool = True
    y_auto: bool = True
    x_min: Optional[float] = None
    x_max: Optional[float] = None
    y_min: Optional[float] = None
    y_max: Optional[float] = None
    show_error_bars: bool = True
    show_x_error_bars: bool = False
    show_lines: bool = False
    show_grid: bool = True
    show_legend: bool = True


def _parse_optional_float(text: str) -> Optional[float]:
    stripped = text.strip()
    if not stripped:
        return None
    try:
        return float(stripped)
    except ValueError:
        return None


class SansPlotWidget(QWidget):
    """Matplotlib canvas, navigation toolbar, and interactive axis/style controls."""

    options_changed = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._datasets: List[ReducedDataset] = []
        self._colorbar = None

        self.figure = Figure(figsize=(8, 5.5), dpi=100)
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        self.ax = self.figure.add_subplot(111)

        self._build_ui()
        self.replot()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(6)

        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas, stretch=1)

        controls_frame = QFrame(self)
        controls_frame.setFrameShape(QFRAME_STYLED_PANEL)
        grid = QGridLayout(controls_frame)
        grid.setContentsMargins(8, 6, 8, 6)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)

        # Row 0: X-axis controls
        grid.addWidget(QLabel("X-Axis Scale:"), 0, 0)
        self.x_scale_combo = QComboBox()
        self.x_scale_combo.addItems(["log", "linear"])
        self.x_scale_combo.currentTextChanged.connect(self._on_controls_changed)
        grid.addWidget(self.x_scale_combo, 0, 1)

        self.x_auto_check = QCheckBox("Auto X")
        self.x_auto_check.setChecked(True)
        self.x_auto_check.toggled.connect(self._on_auto_toggled)
        grid.addWidget(self.x_auto_check, 0, 2)

        grid.addWidget(QLabel("X Min:"), 0, 3)
        self.x_min_edit = QLineEdit()
        self.x_min_edit.setPlaceholderText("auto")
        self.x_min_edit.setEnabled(False)
        self.x_min_edit.editingFinished.connect(self._on_controls_changed)
        grid.addWidget(self.x_min_edit, 0, 4)

        grid.addWidget(QLabel("X Max:"), 0, 5)
        self.x_max_edit = QLineEdit()
        self.x_max_edit.setPlaceholderText("auto")
        self.x_max_edit.setEnabled(False)
        self.x_max_edit.editingFinished.connect(self._on_controls_changed)
        grid.addWidget(self.x_max_edit, 0, 6)

        # Row 1: Y-axis controls
        grid.addWidget(QLabel("Y-Axis Scale:"), 1, 0)
        self.y_scale_combo = QComboBox()
        self.y_scale_combo.addItems(["log", "linear"])
        self.y_scale_combo.currentTextChanged.connect(self._on_controls_changed)
        grid.addWidget(self.y_scale_combo, 1, 1)

        self.y_auto_check = QCheckBox("Auto Y")
        self.y_auto_check.setChecked(True)
        self.y_auto_check.toggled.connect(self._on_auto_toggled)
        grid.addWidget(self.y_auto_check, 1, 2)

        grid.addWidget(QLabel("Y Min:"), 1, 3)
        self.y_min_edit = QLineEdit()
        self.y_min_edit.setPlaceholderText("auto")
        self.y_min_edit.setEnabled(False)
        self.y_min_edit.editingFinished.connect(self._on_controls_changed)
        grid.addWidget(self.y_min_edit, 1, 4)

        grid.addWidget(QLabel("Y Max:"), 1, 5)
        self.y_max_edit = QLineEdit()
        self.y_max_edit.setPlaceholderText("auto")
        self.y_max_edit.setEnabled(False)
        self.y_max_edit.editingFinished.connect(self._on_controls_changed)
        grid.addWidget(self.y_max_edit, 1, 6)

        # Row 2: Presentation options
        opts_row = QHBoxLayout()
        self.error_bars_check = QCheckBox("Show Y Error Bars")
        self.error_bars_check.setChecked(True)
        self.error_bars_check.toggled.connect(self._on_controls_changed)
        opts_row.addWidget(self.error_bars_check)

        self.x_error_bars_check = QCheckBox("Show X Error Bars")
        self.x_error_bars_check.setChecked(False)
        self.x_error_bars_check.toggled.connect(self._on_controls_changed)
        opts_row.addWidget(self.x_error_bars_check)

        self.lines_check = QCheckBox("Connect Lines")
        self.lines_check.setChecked(False)
        self.lines_check.toggled.connect(self._on_controls_changed)
        opts_row.addWidget(self.lines_check)

        self.grid_check = QCheckBox("Grid")
        self.grid_check.setChecked(True)
        self.grid_check.toggled.connect(self._on_controls_changed)
        opts_row.addWidget(self.grid_check)

        self.legend_check = QCheckBox("Legend")
        self.legend_check.setChecked(True)
        self.legend_check.toggled.connect(self._on_controls_changed)
        opts_row.addWidget(self.legend_check)

        opts_row.addStretch(1)

        self.apply_btn = QPushButton("Apply Axes")
        self.apply_btn.clicked.connect(self._on_controls_changed)
        opts_row.addWidget(self.apply_btn)

        self.reset_btn = QPushButton("Reset Axes")
        self.reset_btn.clicked.connect(self.reset_axes)
        opts_row.addWidget(self.reset_btn)

        grid.addLayout(opts_row, 2, 0, 1, 7)
        layout.addWidget(controls_frame)

    def _on_auto_toggled(self) -> None:
        self.x_min_edit.setEnabled(not self.x_auto_check.isChecked())
        self.x_max_edit.setEnabled(not self.x_auto_check.isChecked())
        self.y_min_edit.setEnabled(not self.y_auto_check.isChecked())
        self.y_max_edit.setEnabled(not self.y_auto_check.isChecked())
        self._on_controls_changed()

    def _on_controls_changed(self) -> None:
        self.replot()
        self.options_changed.emit()

    def reset_axes(self) -> None:
        self.x_auto_check.setChecked(True)
        self.y_auto_check.setChecked(True)
        self.x_min_edit.clear()
        self.x_max_edit.clear()
        self.y_min_edit.clear()
        self.y_max_edit.clear()
        self.replot()

    def get_options(self) -> PlotOptions:
        return PlotOptions(
            x_scale=self.x_scale_combo.currentText(),
            y_scale=self.y_scale_combo.currentText(),
            x_auto=self.x_auto_check.isChecked(),
            y_auto=self.y_auto_check.isChecked(),
            x_min=_parse_optional_float(self.x_min_edit.text()),
            x_max=_parse_optional_float(self.x_max_edit.text()),
            y_min=_parse_optional_float(self.y_min_edit.text()),
            y_max=_parse_optional_float(self.y_max_edit.text()),
            show_error_bars=self.error_bars_check.isChecked(),
            show_x_error_bars=self.x_error_bars_check.isChecked(),
            show_lines=self.lines_check.isChecked(),
            show_grid=self.grid_check.isChecked(),
            show_legend=self.legend_check.isChecked(),
        )

    def set_datasets(self, datasets: List[ReducedDataset]) -> None:
        """Update the list of selected datasets to display and redraw."""
        self._datasets = list(datasets)
        self.replot()

    def replot(self) -> None:
        """Redraw the figure using the currently selected datasets and plot options."""
        opts = self.get_options()
        self.figure.clear()
        self._colorbar = None
        self.ax = self.figure.add_subplot(111)

        if not self._datasets:
            self.ax.set_title("ISIS SANS Reduced Data")
            self.ax.set_xlabel("Q (1/A)")
            self.ax.set_ylabel("I(Q) (1/cm)")
            self.ax.text(
                0.5,
                0.5,
                "No dataset selected.\nTrigger a reduction or load a reduced .h5 / .dat file.",
                ha="center",
                va="center",
                transform=self.ax.transAxes,
                color="#666666",
            )
            self.ax.grid(opts.show_grid, which="both", linestyle="--", alpha=0.3)
            self.canvas.draw_idle()
            return

        # If any selected dataset is 2D, display the most recently selected 2D dataset
        datasets_2d = [d for d in self._datasets if d.ndim == 2]
        if datasets_2d:
            self._plot_2d(datasets_2d[-1], opts)
        else:
            self._plot_1d(self._datasets, opts)

        self.figure.tight_layout()
        self.canvas.draw_idle()

    def _plot_1d(self, datasets: List[ReducedDataset], opts: PlotOptions) -> None:
        first = datasets[0]
        x_label = first.x_label or "Q"
        y_label = first.y_label or "I(Q)"
        q_units = first.q_units
        i_units = first.i_units
        is_transmission = all(ds.data_type == "transmission" for ds in datasets)
        fmt = "o-" if opts.show_lines else "o"

        for ds in datasets:
            if ds.q is None:
                continue
            q = np.asarray(ds.q, dtype=np.float64)
            intensity = np.asarray(ds.intensity, dtype=np.float64)
            yerr = (
                np.asarray(ds.intensity_err, dtype=np.float64)
                if ds.intensity_err is not None
                else None
            )
            xerr = (
                np.asarray(ds.q_err, dtype=np.float64)
                if ds.q_err is not None
                else None
            )

            mask = np.isfinite(q) & np.isfinite(intensity)
            if opts.x_scale == "log":
                mask &= q > 0
            if opts.y_scale == "log":
                mask &= intensity > 0

            q_plot = q[mask]
            i_plot = intensity[mask]
            if len(q_plot) == 0:
                continue

            yerr_plot = (
                np.where(np.isfinite(yerr[mask]), np.abs(yerr[mask]), 0.0)
                if (opts.show_error_bars and yerr is not None)
                else None
            )
            xerr_plot = (
                np.where(np.isfinite(xerr[mask]), np.abs(xerr[mask]), 0.0)
                if (opts.show_x_error_bars and xerr is not None)
                else None
            )

            if yerr_plot is not None or xerr_plot is not None:
                self.ax.errorbar(
                    q_plot,
                    i_plot,
                    yerr=yerr_plot,
                    xerr=xerr_plot,
                    fmt=fmt,
                    markersize=4,
                    linewidth=1.1,
                    capsize=2,
                    label=ds.label,
                )
            else:
                self.ax.plot(
                    q_plot,
                    i_plot,
                    fmt,
                    markersize=4,
                    linewidth=1.1,
                    label=ds.label,
                )

        self.ax.set_xscale(opts.x_scale)
        self.ax.set_yscale(opts.y_scale)
        self.ax.set_xlabel(f"{x_label} ({q_units})" if q_units else x_label)
        self.ax.set_ylabel(f"{y_label} ({i_units})" if i_units else y_label)
        self.ax.set_title(
            "ISIS SANS Transmission Data" if is_transmission else "ISIS SANS 1D Reduced Data"
        )

        self._apply_axis_limits(opts)

        if opts.show_grid:
            self.ax.grid(True, which="both", linestyle="--", alpha=0.35)
        if opts.show_legend and len(self.ax.get_legend_handles_labels()[0]) > 0:
            self.ax.legend(loc="best", fontsize="small")

    def _plot_2d(self, ds: ReducedDataset, opts: PlotOptions) -> None:
        if ds.qx is None or ds.qy is None:
            return
        data = np.asarray(ds.intensity, dtype=np.float64)
        norm = None
        if opts.y_scale == "log":
            positive = data[np.isfinite(data) & (data > 0)]
            if len(positive) > 0:
                norm = LogNorm(vmin=float(np.min(positive)), vmax=float(np.max(positive)))

        mesh = self.ax.pcolormesh(ds.qx, ds.qy, data, shading="auto", norm=norm, cmap="viridis")
        self._colorbar = self.figure.colorbar(mesh, ax=self.ax, label=f"I(Qx, Qy) ({ds.i_units})")
        self.ax.set_xlabel(f"Qx ({ds.q_units})")
        self.ax.set_ylabel(f"Qy ({ds.q_units})")
        self.ax.set_title(f"2D Q: {ds.label}")
        self.ax.set_aspect("equal", adjustable="box")
        self._apply_axis_limits(opts)
        if opts.show_grid:
            self.ax.grid(True, linestyle="--", alpha=0.3)

    def _apply_axis_limits(self, opts: PlotOptions) -> None:
        if not opts.x_auto:
            xmin, xmax = opts.x_min, opts.x_max
            if opts.x_scale == "log":
                if xmin is not None and xmin <= 0:
                    xmin = None
                if xmax is not None and xmax <= 0:
                    xmax = None
            if xmin is not None or xmax is not None:
                self.ax.set_xlim(left=xmin, right=xmax)

        if not opts.y_auto:
            ymin, ymax = opts.y_min, opts.y_max
            if opts.y_scale == "log":
                if ymin is not None and ymin <= 0:
                    ymin = None
                if ymax is not None and ymax <= 0:
                    ymax = None
            if ymin is not None or ymax is not None:
                self.ax.set_ylim(bottom=ymin, top=ymax)
