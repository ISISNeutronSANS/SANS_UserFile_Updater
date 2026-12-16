"""Settings dialog for configuring ISIS SANS files, Mantid conda env, and IPC server."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from sans_auto_calibrate.gui.qt_compat import (
    BTN_CANCEL,
    BTN_OK,
    QtWidgets,
)

QCheckBox = QtWidgets.QCheckBox
QComboBox = QtWidgets.QComboBox
QDialog = QtWidgets.QDialog
QDialogButtonBox = QtWidgets.QDialogButtonBox
QFileDialog = QtWidgets.QFileDialog
QFormLayout = QtWidgets.QFormLayout
QHBoxLayout = QtWidgets.QHBoxLayout
QLineEdit = QtWidgets.QLineEdit
QPlainTextEdit = QtWidgets.QPlainTextEdit
QPushButton = QtWidgets.QPushButton
QSpinBox = QtWidgets.QSpinBox
QTabWidget = QtWidgets.QTabWidget
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from sans_auto_calibrate.config import AppSettings


class SettingsDialog(QDialog):
    """Modal dialog to edit AppSettings and optionally load/save JSON settings files."""

    def __init__(
        self,
        settings: AppSettings,
        settings_path: Path,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("SANSAutoReducer Settings")
        self.resize(680, 520)
        self._settings = AppSettings.from_dict(settings.to_dict())
        self._settings_path = Path(settings_path)

        self._build_ui()
        self._populate_from_settings(self._settings)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        tabs = QTabWidget(self)
        root.addWidget(tabs)

        # --- Tab 1: Instrument & Files ---
        files_tab = QWidget()
        files_form = QFormLayout(files_tab)

        self.instrument_combo = QComboBox()
        self.instrument_combo.setEditable(True)
        self.instrument_combo.addItems(["LARMOR", "SANS2D", "LOQ", "ZOOM"])
        files_form.addRow("Instrument:", self.instrument_combo)

        self.user_file_edit = QLineEdit()
        files_form.addRow(
            "Instrument User/Mask File:",
            self._with_browse(self.user_file_edit, is_dir=False, file_filter="TOML/Mask Files (*.TOML *.toml *.txt);;All Files (*)"),
        )

        self.raw_data_dir_edit = QLineEdit()
        files_form.addRow("Raw Data Directory:", self._with_browse(self.raw_data_dir_edit, is_dir=True))

        self.run_template_edit = QLineEdit()
        files_form.addRow("Run Filename Template:", self.run_template_edit)

        self.output_dir_edit = QLineEdit()
        files_form.addRow("Output Directory:", self._with_browse(self.output_dir_edit, is_dir=True))

        self.search_dirs_edit = QPlainTextEdit()
        self.search_dirs_edit.setPlaceholderText("One directory per line (used by Mantid ConfigService)")
        self.search_dirs_edit.setFixedHeight(75)
        search_box = QVBoxLayout()
        search_box.addWidget(self.search_dirs_edit)
        add_dir_btn = QPushButton("Add Search Directory...")
        add_dir_btn.clicked.connect(self._add_search_dir)
        search_box.addWidget(add_dir_btn)
        files_form.addRow("Mantid Search Dirs:", search_box)

        self.sample_trans_edit = QLineEdit()
        files_form.addRow("Default Sample Trans Run:", self.sample_trans_edit)

        self.sample_direct_edit = QLineEdit()
        files_form.addRow("Default Sample Direct Run:", self.sample_direct_edit)

        self.can_trans_edit = QLineEdit()
        files_form.addRow("Default Can Trans Run:", self.can_trans_edit)

        self.can_direct_edit = QLineEdit()
        files_form.addRow("Default Can Direct Run:", self.can_direct_edit)

        tabs.addTab(files_tab, "Instrument && Files")

        # --- Tab 2: Reduction & Mantid ---
        mantid_tab = QWidget()
        mantid_form = QFormLayout(mantid_tab)

        self.strategy_combo = QComboBox()
        self.strategy_combo.addItems(["auto_calibrate", "auto_mask_only"])
        mantid_form.addRow("Default Reduction Strategy:", self.strategy_combo)

        self.fit_backend_combo = QComboBox()
        self.fit_backend_combo.addItems(["mantid", "sasview", "scipy"])
        mantid_form.addRow("Polymer Fit Backend:", self.fit_backend_combo)

        self.wav_min_edit = QLineEdit()
        self.wav_min_edit.setPlaceholderText("Use user file default")
        mantid_form.addRow("Wavelength Min (A):", self.wav_min_edit)

        self.wav_max_edit = QLineEdit()
        self.wav_max_edit.setPlaceholderText("Use user file default")
        mantid_form.addRow("Wavelength Max (A):", self.wav_max_edit)

        self.save_nxcansas_check = QCheckBox("Save NXcanSAS (.h5)")
        self.save_nexus_check = QCheckBox("Save Mantid Nexus (.nxs)")
        save_row = QHBoxLayout()
        save_row.addWidget(self.save_nxcansas_check)
        save_row.addWidget(self.save_nexus_check)
        save_row.addStretch(1)
        mantid_form.addRow("Output Formats:", save_row)

        self.save_trans_check = QCheckBox("Save Sample & Can Transmission (.dat)")
        self.save_unsub_can_check = QCheckBox("Save Unsubtracted Sample & Can")
        extra_save_row = QHBoxLayout()
        extra_save_row.addWidget(self.save_trans_check)
        extra_save_row.addWidget(self.save_unsub_can_check)
        extra_save_row.addStretch(1)
        mantid_form.addRow("Additional Outputs:", extra_save_row)

        self.enable_wav_slices_check = QCheckBox("Generate 2Å Wavelength Slices")
        self.enable_aniso_sectors_check = QCheckBox("Generate 4 Anisotropic Sectors (20° every 90°)")
        diag_row = QHBoxLayout()
        diag_row.addWidget(self.enable_wav_slices_check)
        diag_row.addWidget(self.enable_aniso_sectors_check)
        diag_row.addStretch(1)
        mantid_form.addRow("Diagnostic Slices & Sectors:", diag_row)

        self.enable_auto_mask_check = QCheckBox("Enable 2D Auto-Masking")
        self.mask_norm_proton_check = QCheckBox("Normalize Masking by Proton Charge (uA.h)")
        mask_opts_row = QHBoxLayout()
        mask_opts_row.addWidget(self.enable_auto_mask_check)
        mask_opts_row.addWidget(self.mask_norm_proton_check)
        mask_opts_row.addStretch(1)
        mantid_form.addRow("Auto-Masking Options:", mask_opts_row)

        self.mask_upper_spin = QtWidgets.QDoubleSpinBox()
        self.mask_upper_spin.setRange(0.01, 100000.0)
        self.mask_upper_spin.setDecimals(2)
        self.mask_upper_spin.setValue(5.0)
        mantid_form.addRow("Quiet Counts Upper Threshold:", self.mask_upper_spin)

        self.mask_lower_spin = QtWidgets.QDoubleSpinBox()
        self.mask_lower_spin.setRange(0.01, 100000.0)
        self.mask_lower_spin.setDecimals(2)
        self.mask_lower_spin.setValue(70.0)
        mantid_form.addRow("Flood/RT5 Lower Threshold:", self.mask_lower_spin)

        self.conda_env_edit = QLineEdit()
        mantid_form.addRow("Mantid Conda Environment:", self.conda_env_edit)

        self.conda_exe_edit = QLineEdit()
        mantid_form.addRow("Conda Executable:", self.conda_exe_edit)

        self.python_exe_edit = QLineEdit()
        self.python_exe_edit.setPlaceholderText("Optional: direct path to mantid7p0-developer/bin/python")
        mantid_form.addRow(
            "Python Override (optional):",
            self._with_browse(self.python_exe_edit, is_dir=False),
        )

        self.custom_strategies_edit = QLineEdit()
        self.custom_strategies_edit.setPlaceholderText("Optional folder containing custom strategy .py files")
        mantid_form.addRow(
            "Custom Strategies Dir:",
            self._with_browse(self.custom_strategies_edit, is_dir=True),
        )

        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(10, 7200)
        self.timeout_spin.setSuffix(" s")
        mantid_form.addRow("Reduction Timeout:", self.timeout_spin)

        self.mock_check = QCheckBox("Use Mock Reducer (synthetic data, no Mantid required)")
        mantid_form.addRow("Testing Mode:", self.mock_check)

        tabs.addTab(mantid_tab, "Mantid && Reduction")

        # --- Tab 3: Trigger Server & UI ---
        server_tab = QWidget()
        server_form = QFormLayout(server_tab)

        self.host_edit = QLineEdit()
        server_form.addRow("Server Host:", self.host_edit)

        self.port_spin = QSpinBox()
        self.port_spin.setRange(1024, 65535)
        server_form.addRow("Server Port:", self.port_spin)

        self.auto_select_check = QCheckBox("Automatically select & plot newly reduced runs")
        server_form.addRow("Plotting:", self.auto_select_check)

        tabs.addTab(server_tab, "Trigger Server")

        # Settings file buttons + OK/Cancel
        bottom_row = QHBoxLayout()
        load_btn = QPushButton("Load Settings File...")
        load_btn.clicked.connect(self._load_from_file)
        bottom_row.addWidget(load_btn)

        save_as_btn = QPushButton("Save Settings As...")
        save_as_btn.clicked.connect(self._save_to_file_as)
        bottom_row.addWidget(save_as_btn)
        bottom_row.addStretch(1)

        buttons = QDialogButtonBox(BTN_OK | BTN_CANCEL)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        bottom_row.addWidget(buttons)

        root.addLayout(bottom_row)

    def _with_browse(
        self,
        line_edit: QLineEdit,
        is_dir: bool,
        file_filter: str = "All Files (*)",
    ) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(line_edit, stretch=1)
        btn = QPushButton("Browse...")

        def on_browse() -> None:
            start = line_edit.text().strip() or str(Path.cwd())
            if is_dir:
                chosen = QFileDialog.getExistingDirectory(self, "Select Directory", start)
            else:
                chosen, _ = QFileDialog.getOpenFileName(self, "Select File", start, file_filter)
            if chosen:
                line_edit.setText(chosen)

        btn.clicked.connect(on_browse)
        row.addWidget(btn)
        return row

    def _add_search_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Add Mantid Data Search Directory", str(Path.cwd()))
        if chosen:
            current = self.search_dirs_edit.toPlainText().strip()
            updated = f"{current}\n{chosen}" if current else chosen
            self.search_dirs_edit.setPlainText(updated)

    def _populate_from_settings(self, s: AppSettings) -> None:
        self.instrument_combo.setCurrentText(s.instrument)
        self.user_file_edit.setText(s.user_file)
        self.raw_data_dir_edit.setText(s.raw_data_dir)
        self.run_template_edit.setText(s.run_filename_template)
        self.output_dir_edit.setText(s.output_dir)
        self.search_dirs_edit.setPlainText("\n".join(s.data_search_dirs))
        self.sample_trans_edit.setText(s.default_sample_trans)
        self.sample_direct_edit.setText(s.default_sample_direct)
        self.can_trans_edit.setText(s.default_can_trans)
        self.can_direct_edit.setText(s.default_can_direct)

        idx = self.strategy_combo.findText(s.default_strategy)
        if idx >= 0:
            self.strategy_combo.setCurrentIndex(idx)
        fit_idx = self.fit_backend_combo.findText(s.fit_backend)
        if fit_idx >= 0:
            self.fit_backend_combo.setCurrentIndex(fit_idx)
        self.wav_min_edit.setText("" if s.wavelength_min is None else str(s.wavelength_min))
        self.wav_max_edit.setText("" if s.wavelength_max is None else str(s.wavelength_max))
        self.save_nxcansas_check.setChecked(s.save_nxcansas)
        self.save_nexus_check.setChecked(s.save_nexus)
        self.save_trans_check.setChecked(s.save_transmission)
        self.save_unsub_can_check.setChecked(s.save_unsubtracted_and_can)
        self.enable_wav_slices_check.setChecked(s.enable_wavelength_slices)
        self.enable_aniso_sectors_check.setChecked(s.enable_anisotropic_sectors)
        self.enable_auto_mask_check.setChecked(s.enable_auto_mask)
        self.mask_norm_proton_check.setChecked(s.mask_normalize_proton_charge)
        self.mask_upper_spin.setValue(s.mask_upper_threshold)
        self.mask_lower_spin.setValue(s.mask_lower_threshold)
        self.conda_env_edit.setText(s.conda_env)
        self.conda_exe_edit.setText(s.conda_executable)
        self.python_exe_edit.setText(s.python_executable)
        self.custom_strategies_edit.setText(s.custom_strategies_dir)
        self.timeout_spin.setValue(s.reduction_timeout_seconds)
        self.mock_check.setChecked(s.use_mock_reducer)

        self.host_edit.setText(s.server_host)
        self.port_spin.setValue(s.server_port)
        self.auto_select_check.setChecked(s.auto_select_new_datasets)

    def get_settings(self) -> AppSettings:
        def _opt_float(text: str) -> Optional[float]:
            t = text.strip()
            return float(t) if t else None

        search_dirs = [
            line.strip()
            for line in self.search_dirs_edit.toPlainText().splitlines()
            if line.strip()
        ]
        return AppSettings(
            instrument=self.instrument_combo.currentText().strip() or "LARMOR",
            user_file=self.user_file_edit.text().strip(),
            data_search_dirs=search_dirs,
            raw_data_dir=self.raw_data_dir_edit.text().strip(),
            run_filename_template=self.run_template_edit.text().strip() or "{instrument}00{run}.nxs",
            output_dir=self.output_dir_edit.text().strip() or "./reduced_data",
            default_sample_trans=self.sample_trans_edit.text().strip(),
            default_sample_direct=self.sample_direct_edit.text().strip(),
            default_can_trans=self.can_trans_edit.text().strip(),
            default_can_direct=self.can_direct_edit.text().strip(),
            default_strategy=self.strategy_combo.currentText(),
            fit_backend=self.fit_backend_combo.currentText(),
            wavelength_min=_opt_float(self.wav_min_edit.text()),
            wavelength_max=_opt_float(self.wav_max_edit.text()),
            save_nxcansas=self.save_nxcansas_check.isChecked(),
            save_nexus=self.save_nexus_check.isChecked(),
            save_transmission=self.save_trans_check.isChecked(),
            save_unsubtracted_and_can=self.save_unsub_can_check.isChecked(),
            enable_wavelength_slices=self.enable_wav_slices_check.isChecked(),
            enable_anisotropic_sectors=self.enable_aniso_sectors_check.isChecked(),
            enable_auto_mask=self.enable_auto_mask_check.isChecked(),
            mask_normalize_proton_charge=self.mask_norm_proton_check.isChecked(),
            mask_upper_threshold=self.mask_upper_spin.value(),
            mask_lower_threshold=self.mask_lower_spin.value(),
            custom_strategies_dir=self.custom_strategies_edit.text().strip(),
            conda_env=self.conda_env_edit.text().strip(),
            conda_executable=self.conda_exe_edit.text().strip() or "conda",
            python_executable=self.python_exe_edit.text().strip(),
            use_mock_reducer=self.mock_check.isChecked(),
            reduction_timeout_seconds=self.timeout_spin.value(),
            server_host=self.host_edit.text().strip() or "127.0.0.1",
            server_port=self.port_spin.value(),
            auto_select_new_datasets=self.auto_select_check.isChecked(),
        )

    @property
    def settings_path(self) -> Path:
        return self._settings_path

    def _load_from_file(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self, "Load Settings JSON", str(self._settings_path.parent), "JSON Files (*.json);;All Files (*)"
        )
        if chosen:
            loaded = AppSettings.load(chosen)
            self._settings_path = Path(chosen)
            self._populate_from_settings(loaded)

    def _save_to_file_as(self) -> None:
        chosen, _ = QFileDialog.getSaveFileName(
            self, "Save Settings JSON", str(self._settings_path), "JSON Files (*.json);;All Files (*)"
        )
        if chosen:
            self._settings_path = Path(chosen)
            self.get_settings().save(self._settings_path)
