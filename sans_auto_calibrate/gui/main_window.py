"""Main PyQt5 application window for SANSAutoReducer."""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import sys
from typing import Dict, List, Optional

from sans_auto_calibrate.config import AppSettings, DEFAULT_SETTINGS_PATH
from sans_auto_calibrate.gui.plot_widget import SansPlotWidget
from sans_auto_calibrate.gui.qt_compat import (
    DIALOG_ACCEPTED,
    QAction,
    QObject,
    QT_CHECKED,
    QT_HORIZONTAL,
    QT_ITEM_USER_CHECKABLE,
    QT_UNCHECKED,
    QT_USER_ROLE,
    QT_VERTICAL,
    QtWidgets,
    Signal,
    exec_qt,
)
from sans_auto_calibrate.gui.settings_dialog import SettingsDialog

QApplication = QtWidgets.QApplication
QCheckBox = QtWidgets.QCheckBox
QComboBox = QtWidgets.QComboBox
QFileDialog = QtWidgets.QFileDialog
QFormLayout = QtWidgets.QFormLayout
QGroupBox = QtWidgets.QGroupBox
QHBoxLayout = QtWidgets.QHBoxLayout
QLabel = QtWidgets.QLabel
QLineEdit = QtWidgets.QLineEdit
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QMainWindow = QtWidgets.QMainWindow
QMessageBox = QtWidgets.QMessageBox
QPlainTextEdit = QtWidgets.QPlainTextEdit
QPushButton = QtWidgets.QPushButton
QSplitter = QtWidgets.QSplitter
QStatusBar = QtWidgets.QStatusBar
QTabWidget = QtWidgets.QTabWidget
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget
from sans_auto_calibrate.io.nxcansas import load_reduced_dataset
from sans_auto_calibrate.ipc.server import ReductionServer
from sans_auto_calibrate.models import ReducedDataset, CalibrationRequest, CalibrationResult




class _ServerSignalBridge(QObject):
    """Marshals background server thread callbacks onto the Qt GUI thread."""

    job_queued = Signal(object)
    job_started = Signal(object)
    job_completed = Signal(object)
    log_message = Signal(str)


class MainWindow(QMainWindow):
    """Primary desktop window for automated ISIS SANS data reduction and plotting."""

    def __init__(
        self,
        settings_path: Path = DEFAULT_SETTINGS_PATH,
        auto_start_server: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("SANSAutoReducer - ISIS SANS Live Reduction & Plotting")
        self.resize(1220, 780)

        self._settings_path = Path(settings_path)
        self._settings = AppSettings.load(self._settings_path)
        if self._settings.custom_strategies_dir:
            pass

        self._datasets: Dict[str, ReducedDataset] = {}

        self._bridge = _ServerSignalBridge(self)
        self._bridge.job_queued.connect(self._on_job_queued)
        self._bridge.job_started.connect(self._on_job_started)
        self._bridge.job_completed.connect(self._on_job_completed)
        self._bridge.log_message.connect(self.append_log)

        self.server = ReductionServer(
            settings_provider=lambda: self._settings,
            on_job_queued=self._bridge.job_queued.emit,
            on_job_started=self._bridge.job_started.emit,
            on_job_completed=self._bridge.job_completed.emit,
            on_log=self._bridge.log_message.emit,
        )

        self._build_menu()
        self._build_ui()

        if auto_start_server:
            self.start_server()

    def _build_menu(self) -> None:
        menu_bar = self.menuBar()

        file_menu = menu_bar.addMenu("&File")
        open_act = QAction("Load Reduced Data File...", self)
        open_act.triggered.connect(self.load_files_dialog)
        file_menu.addAction(open_act)

        settings_act = QAction("Settings...", self)
        settings_act.triggered.connect(self.open_settings_dialog)
        file_menu.addAction(settings_act)

        file_menu.addSeparator()
        exit_act = QAction("Exit", self)
        exit_act.triggered.connect(self.close)
        file_menu.addAction(exit_act)

        server_menu = menu_bar.addMenu("&Server")
        self.toggle_server_act = QAction("Stop Trigger Server", self)
        self.toggle_server_act.triggered.connect(self.toggle_server)
        server_menu.addAction(self.toggle_server_act)

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(6, 6, 6, 6)

        # Top splitter: left controls/datasets, right matplotlib plot
        top_splitter = QSplitter(QT_HORIZONTAL, self)

        # Left sidebar
        left_tabs = QTabWidget()
        left_tabs.setMinimumWidth(320)
        left_tabs.addTab(self._build_datasets_tab(), "Datasets")
        left_tabs.addTab(self._build_manual_run_tab(), "Run Reduction")
        top_splitter.addWidget(left_tabs)

        # Right plot area
        self.plot_widget = SansPlotWidget(self)
        top_splitter.addWidget(self.plot_widget)
        top_splitter.setStretchFactor(0, 0)
        top_splitter.setStretchFactor(1, 1)

        # Vertical splitter: main workspace + activity log
        vert_splitter = QSplitter(QT_VERTICAL, self)
        vert_splitter.addWidget(top_splitter)

        log_box = QGroupBox("Activity & Trigger Log")
        log_layout = QVBoxLayout(log_box)
        log_layout.setContentsMargins(6, 6, 6, 6)
        self.log_text = QPlainTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumBlockCount(1000)
        log_layout.addWidget(self.log_text)
        vert_splitter.addWidget(log_box)
        vert_splitter.setStretchFactor(0, 4)
        vert_splitter.setStretchFactor(1, 1)

        main_layout.addWidget(vert_splitter)

        # Status bar
        status_bar = QStatusBar(self)
        self.setStatusBar(status_bar)
        self.server_status_label = QLabel("Server: Stopped")
        self.user_file_status_label = QLabel()
        self._refresh_status_labels()
        status_bar.addWidget(self.server_status_label)
        status_bar.addPermanentWidget(self.user_file_status_label)

    def _build_datasets_tab(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)

        self.dataset_list = QListWidget()
        self.dataset_list.itemChanged.connect(self._update_plot_from_selection)
        layout.addWidget(self.dataset_list, stretch=1)

        sel_row = QHBoxLayout()
        sel_all_btn = QPushButton("Select All")
        sel_all_btn.clicked.connect(lambda: self._set_all_checked(True))
        sel_row.addWidget(sel_all_btn)

        sel_none_btn = QPushButton("Select None")
        sel_none_btn.clicked.connect(lambda: self._set_all_checked(False))
        sel_row.addWidget(sel_none_btn)

        remove_btn = QPushButton("Remove")
        remove_btn.clicked.connect(self._remove_selected_item)
        sel_row.addWidget(remove_btn)
        layout.addLayout(sel_row)

        file_row = QHBoxLayout()
        load_btn = QPushButton("Load File(s)...")
        load_btn.clicked.connect(self.load_files_dialog)
        file_row.addWidget(load_btn)

        settings_btn = QPushButton("Settings...")
        settings_btn.clicked.connect(self.open_settings_dialog)
        file_row.addWidget(settings_btn)
        layout.addLayout(file_row)

        self.auto_select_check = QCheckBox("Auto-select newly reduced datasets")
        self.auto_select_check.setChecked(self._settings.auto_select_new_datasets)
        self.auto_select_check.toggled.connect(self._on_auto_select_toggled)
        layout.addWidget(self.auto_select_check)

        return panel

    def _build_manual_run_tab(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)

        form = QFormLayout()
        self.sample_run_edit = QLineEdit()
        self.sample_run_edit.setPlaceholderText("e.g. 100464")
        form.addRow("Sample Run:", self.sample_run_edit)

        self.can_run_edit = QLineEdit()
        self.can_run_edit.setPlaceholderText("e.g. 100463 (optional)")
        form.addRow("Can / Background Run:", self.can_run_edit)

        self.sample_trans_edit = QLineEdit()
        self.sample_trans_edit.setPlaceholderText("e.g. 100462 (optional)")
        self.sample_trans_edit.setText(self._settings.default_sample_trans)
        form.addRow("Sample Transmission:", self.sample_trans_edit)

        self.can_trans_edit = QLineEdit()
        self.can_trans_edit.setPlaceholderText("e.g. 100461 (optional)")
        self.can_trans_edit.setText(self._settings.default_can_trans)
        form.addRow("Can Transmission:", self.can_trans_edit)

        self.empty_beam_trans_edit = QLineEdit()
        self.empty_beam_trans_edit.setPlaceholderText("e.g. 100461 (direct beam)")
        self.empty_beam_trans_edit.setText(self._settings.default_sample_direct)
        form.addRow("Empty Beam Transmission:", self.empty_beam_trans_edit)

        self.strategy_combo = QComboBox()
        self._refresh_strategy_combo()
        form.addRow("Reduction Strategy:", self.strategy_combo)

        self.output_prefix_edit = QLineEdit()
        self.output_prefix_edit.setPlaceholderText("Auto-generated if blank")
        form.addRow("Output Prefix:", self.output_prefix_edit)

        layout.addLayout(form)

        self.run_btn = QPushButton("Run Reduction Now")
        self.run_btn.clicked.connect(self._trigger_manual_reduction)
        layout.addWidget(self.run_btn)

        self.mock_quick_check = QCheckBox("Use Mock Reducer (test without Mantid)")
        self.mock_quick_check.setChecked(self._settings.use_mock_reducer)
        self.mock_quick_check.toggled.connect(self._on_mock_quick_toggled)
        layout.addWidget(self.mock_quick_check)

        layout.addStretch(1)
        self.manual_panel = panel
        return panel

    def _refresh_strategy_combo(self) -> None:
        current = self.strategy_combo.currentText() if hasattr(self, "strategy_combo") else ""
        self.strategy_combo.clear()
        self.strategy_combo.addItems(["auto_calibrate", "auto_mask_only"])
        target = current or self._settings.default_strategy
        idx = self.strategy_combo.findText(target)
        if idx >= 0:
            self.strategy_combo.setCurrentIndex(idx)

    def _refresh_status_labels(self) -> None:
        if self.server.is_running:
            host, port = self.server.address
            self.server_status_label.setText(f"Trigger Server: http://{host}:{port} (Listening)")
            self.toggle_server_act.setText("Stop Trigger Server")
        else:
            self.server_status_label.setText("Trigger Server: Stopped")
            self.toggle_server_act.setText("Start Trigger Server")

        user_file_name = Path(self._settings.user_file).name if self._settings.user_file else "Not set"
        mode = "MOCK" if self._settings.use_mock_reducer else f"conda:{self._settings.conda_env}"
        self.user_file_status_label.setText(
            f"Instrument: {self._settings.instrument} | User File: {user_file_name} | Env: {mode}"
        )

    def start_server(self) -> None:
        try:
            self.server.start(self._settings.server_host, self._settings.server_port)
        except OSError as exc:
            self.append_log(f"ERROR: Could not start trigger server: {exc}")
        self._refresh_status_labels()

    def stop_server(self) -> None:
        self.server.stop()
        self._refresh_status_labels()

    def toggle_server(self) -> None:
        if self.server.is_running:
            self.stop_server()
        else:
            self.start_server()

    def append_log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.appendPlainText(f"[{stamp}] {message}")

        clean = message.strip()
        if clean.startswith("[") and "]" in clean:
            clean = clean.split("]", 1)[1].strip()

        active = getattr(self, "_active_run", "")
        run_prefix = f"Run {active}: " if active else ""

        if clean.startswith("STEP:"):
            step_desc = clean[5:].strip()
            self.statusBar().showMessage(f"{run_prefix}{step_desc}", 0)
        elif "Finding beam centre" in clean or "FindBeamCentre" in clean:
            self.statusBar().showMessage(f"{run_prefix}Finding beam centre...", 0)
        elif "Fitting polymer standard" in clean or "polyGaussCoil" in clean:
            self.statusBar().showMessage(f"{run_prefix}Fitting polymer standard...", 0)
        elif "Wavelength slices" in clean or "wavelength slices" in clean:
            self.statusBar().showMessage(f"{run_prefix}Generating 2Å wavelength slices...", 0)
        elif "anisotropic sectors" in clean or "Anisotropic sectors" in clean:
            self.statusBar().showMessage(f"{run_prefix}Generating 4 anisotropic sectors...", 0)
        elif "verification reduction" in clean:
            self.statusBar().showMessage(f"{run_prefix}Running final verification reduction...", 0)

    def _on_auto_select_toggled(self, checked: bool) -> None:
        self._settings.auto_select_new_datasets = checked

    def _on_mock_quick_toggled(self, checked: bool) -> None:
        self._settings.use_mock_reducer = checked
        self._refresh_status_labels()

    def _trigger_manual_reduction(self) -> None:
        sample_run = self.sample_run_edit.text().strip()
        if not sample_run:
            QMessageBox.warning(self, "Missing Sample Run", "Please enter a sample run number or path.")
            return
        can_run = self.can_run_edit.text().strip() or None
        sample_trans = self.sample_trans_edit.text().strip() or None
        can_trans = self.can_trans_edit.text().strip() or None
        empty_beam = self.empty_beam_trans_edit.text().strip() or None
        prefix = self.output_prefix_edit.text().strip() or None
        strategy = self.strategy_combo.currentText()

        if hasattr(self, "manual_panel"):
            self.manual_panel.setEnabled(False)
        self.run_btn.setText("Starting reduction...")
        self.statusBar().showMessage(f"Submitting reduction for run {sample_run}...", 0)

        req = CalibrationRequest(
            sample_run=sample_run,
            can_run=can_run,
            sample_trans=sample_trans,
            sample_direct=empty_beam,
            can_trans=can_trans,
            can_direct=empty_beam,
            strategy=strategy,
            output_prefix=prefix,
        )
        self.server.submit(req)

    def _on_job_queued(self, request: CalibrationRequest) -> None:
        self.statusBar().showMessage(f"Queued reduction for run {request.sample_run}...", 4000)

    def _on_job_started(self, request: CalibrationRequest) -> None:
        self._active_run = str(request.sample_run)
        if hasattr(self, "manual_panel"):
            self.manual_panel.setEnabled(False)
        self.run_btn.setText("Calibration in progress...")
        self.statusBar().showMessage(f"Starting reduction for run {request.sample_run}...", 0)

    def _on_job_completed(self, result: CalibrationResult) -> None:
        self._active_run = ""
        if hasattr(self, "manual_panel"):
            self.manual_panel.setEnabled(True)
        self.run_btn.setText("Run Reduction Now")

        if result.status == "completed":
            self.append_log(
                f"[{result.job_id}] Completed run {result.sample_run}: {result.message}"
            )
            self.statusBar().showMessage(f"Completed run {result.sample_run} successfully.", 8000)
            for file_path in result.output_files:
                p = Path(file_path)
                if p.suffix.lower() in (".h5", ".hdf5", ".dat", ".txt"):
                    stem_lower = p.stem.lower()
                    is_auxiliary = (
                        p.suffix.lower() == ".dat"
                        or stem_lower.endswith("_sample_unsubtracted")
                        or stem_lower.endswith("_can")
                        or "_trans" in stem_lower
                    )
                    should_select = self._settings.auto_select_new_datasets and not is_auxiliary
                    self.add_dataset_file(file_path, select=should_select)
        else:
            self.append_log(
                f"[{result.job_id}] FAILED run {result.sample_run}: {result.message}"
            )
            if result.error:
                self.append_log(result.error)
            self.statusBar().showMessage(f"Failed run {result.sample_run}: {result.message}", 10000)

    def add_dataset_file(self, file_path: str | Path, select: bool = True) -> Optional[ReducedDataset]:
        try:
            ds = load_reduced_dataset(file_path)
        except Exception as exc:
            self.append_log(f"ERROR loading {file_path}: {exc}")
            return None

        self._datasets[ds.dataset_id] = ds
        stem_lower = Path(ds.file_path).stem.lower()
        if ds.data_type == "transmission" or "_trans" in stem_lower:
            tag = "[Trans]"
        elif ds.data_type == "sample_unsubtracted" or stem_lower.endswith("_sample_unsubtracted"):
            tag = "[Sample]"
        elif ds.data_type == "can" or stem_lower.endswith("_can"):
            tag = "[Can]"
        elif ds.ndim == 2:
            tag = "[2D]"
        else:
            tag = "[1D]"

        item = QListWidgetItem(f"{tag} {ds.label} ({Path(ds.file_path).name})")
        item.setData(QT_USER_ROLE, ds.dataset_id)
        item.setToolTip(ds.file_path)
        item.setFlags(item.flags() | QT_ITEM_USER_CHECKABLE)
        item.setCheckState(QT_CHECKED if select else QT_UNCHECKED)

        self.dataset_list.blockSignals(True)
        self.dataset_list.addItem(item)
        self.dataset_list.blockSignals(False)

        self._update_plot_from_selection()
        return ds

    def selected_datasets(self) -> List[ReducedDataset]:
        chosen: List[ReducedDataset] = []
        for idx in range(self.dataset_list.count()):
            item = self.dataset_list.item(idx)
            if item.checkState() == QT_CHECKED:
                ds_id = item.data(QT_USER_ROLE)
                if ds_id in self._datasets:
                    chosen.append(self._datasets[ds_id])
        return chosen

    def _update_plot_from_selection(self) -> None:
        self.plot_widget.set_datasets(self.selected_datasets())

    def _set_all_checked(self, checked: bool) -> None:
        state = QT_CHECKED if checked else QT_UNCHECKED
        self.dataset_list.blockSignals(True)
        for idx in range(self.dataset_list.count()):
            self.dataset_list.item(idx).setCheckState(state)
        self.dataset_list.blockSignals(False)
        self._update_plot_from_selection()

    def _remove_selected_item(self) -> None:
        row = self.dataset_list.currentRow()
        if row < 0:
            return
        item = self.dataset_list.takeItem(row)
        if item is not None:
            ds_id = item.data(QT_USER_ROLE)
            self._datasets.pop(ds_id, None)
            self._update_plot_from_selection()

    def load_files_dialog(self) -> None:
        start_dir = self._settings.output_dir or str(Path.cwd())
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Load Reduced SANS Data",
            start_dir,
            "SANS Reduced Files (*.h5 *.hdf5 *.dat *.txt);;All Files (*)",
        )
        for f in files:
            self.add_dataset_file(f, select=True)

    def open_settings_dialog(self) -> None:
        dlg = SettingsDialog(self._settings, self._settings_path, parent=self)
        if exec_qt(dlg) == DIALOG_ACCEPTED:
            old_host, old_port = self._settings.server_host, self._settings.server_port
            old_sample_trans = self._settings.default_sample_trans
            old_can_trans = self._settings.default_can_trans
            old_direct = self._settings.default_sample_direct

            self._settings = dlg.get_settings()
            self._settings_path = dlg.settings_path
            self._settings.save(self._settings_path)

            if self._settings.custom_strategies_dir:
                pass
            self._refresh_strategy_combo()
            self.auto_select_check.setChecked(self._settings.auto_select_new_datasets)
            self.mock_quick_check.setChecked(self._settings.use_mock_reducer)

            if self.sample_trans_edit.text().strip() == old_sample_trans:
                self.sample_trans_edit.setText(self._settings.default_sample_trans)
            if self.can_trans_edit.text().strip() == old_can_trans:
                self.can_trans_edit.setText(self._settings.default_can_trans)
            if self.empty_beam_trans_edit.text().strip() == old_direct:
                self.empty_beam_trans_edit.setText(self._settings.default_sample_direct)

            if (old_host, old_port) != (self._settings.server_host, self._settings.server_port):
                if self.server.is_running:
                    self.stop_server()
                    self.start_server()

            self._refresh_status_labels()
            self.append_log(f"Settings saved to {self._settings_path}")

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self.stop_server()
        super().closeEvent(event)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Launch SANSAutoReducer GUI.")
    parser.add_argument(
        "--settings",
        type=Path,
        default=DEFAULT_SETTINGS_PATH,
        help="Path to settings JSON file.",
    )
    args = parser.parse_args(argv)

    app = QApplication(sys.argv)
    window = MainWindow(settings_path=args.settings, auto_start_server=True)
    window.show()
    return exec_qt(app)


if __name__ == "__main__":
    sys.exit(main())
