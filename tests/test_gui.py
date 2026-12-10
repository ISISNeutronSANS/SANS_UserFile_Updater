"""Unit tests for sans_auto_calibrate GUI state management and step progress updates."""

from pathlib import Path
import pytest

from sans_auto_calibrate.gui.qt_compat import QtWidgets
from sans_auto_calibrate.gui.main_window import MainWindow
from sans_auto_calibrate.models import CalibrationRequest, CalibrationResult


@pytest.fixture(scope="module")
def qapp():
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app


def test_gui_panel_disabling_and_step_progress(qapp, tmp_path):
    """Verify manual panel greying out and status bar step message updates."""
    settings_file = tmp_path / "settings.json"
    win = MainWindow(settings_path=settings_file, auto_start_server=False)

    try:
        # Initially panel and button should be enabled
        assert win.manual_panel.isEnabled()
        assert win.run_btn.isEnabled()

        # Simulate job start
        req = CalibrationRequest(sample_run="103923")
        win._on_job_started(req)

        # Panel and run button must be disabled (greyed out)
        assert not win.manual_panel.isEnabled()
        assert not win.run_btn.isEnabled()
        assert "Calibration in progress" in win.run_btn.text()
        assert "103923" in win.statusBar().currentMessage()

        # Simulate step progress logs
        win.append_log("[abc] STEP: Extracting NeXus metadata...")
        assert "Extracting NeXus metadata" in win.statusBar().currentMessage()

        win.append_log("[abc] STEP: Finding beam centre...")
        assert "Finding beam centre" in win.statusBar().currentMessage()

        win.append_log("[abc] STEP: Fitting polymer standard (polyGaussCoil)...")
        assert "Fitting polymer standard" in win.statusBar().currentMessage()

        win.append_log("[abc] STEP: Generating 2Å wavelength slices...")
        assert "wavelength slices" in win.statusBar().currentMessage()

        # Simulate job completion
        res = CalibrationResult(
            job_id="abc",
            status="completed",
            sample_run="103923",
            strategy="auto_calibrate",
            message="Calibration successful",
        )
        win._on_job_completed(res)

        # Panel and button must be re-enabled
        assert win.manual_panel.isEnabled()
        assert win.run_btn.isEnabled()
        assert "Run Reduction Now" in win.run_btn.text()
        assert "Completed run 103923 successfully" in win.statusBar().currentMessage()

    finally:
        win.close()
