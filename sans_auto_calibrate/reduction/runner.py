"""Orchestrates running calibration jobs in the configured Mantid conda environment."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Callable, List, Optional

from sans_auto_calibrate.config import AppSettings
from sans_auto_calibrate.models import CalibrationRequest, CalibrationResult


class ReductionRunner:
    """Executes calibration requests either via conda subprocess or directly in-process."""

    def __init__(self, log_callback: Optional[Callable[[str], None]] = None) -> None:
        self._log_callback = log_callback

    def _log(self, message: str) -> None:
        if self._log_callback:
            self._log_callback(message)

    def build_worker_command(
        self,
        settings: AppSettings,
        request_path: Path,
        settings_path: Path,
        result_path: Path,
        strategy_requires_mantid: bool = True,
    ) -> List[str]:
        """Construct the subprocess command to invoke the calibration worker."""
        worker_args = [
            "-m",
            "sans_auto_calibrate.reduction.worker",
            "--request",
            str(request_path),
            "--settings",
            str(settings_path),
            "--result",
            str(result_path),
        ]

        if not strategy_requires_mantid or settings.use_mock_reducer:
            return [sys.executable, *worker_args]

        if settings.python_executable and settings.python_executable.strip():
            return [settings.python_executable.strip(), *worker_args]

        if settings.conda_env and settings.conda_env.strip():
            conda_exe = settings.conda_executable.strip() or "conda"
            return [
                conda_exe,
                "run",
                "-n",
                settings.conda_env.strip(),
                "--no-capture-output",
                "python",
                *worker_args,
            ]

        return [sys.executable, *worker_args]

    def run(self, request: CalibrationRequest, settings: AppSettings) -> CalibrationResult:
        """Execute a calibration request and return the resulting CalibrationResult."""
        
        strategy_name = request.strategy or settings.default_strategy
        requires_mantid = not settings.use_mock_reducer

        started_at = datetime.now(timezone.utc).isoformat()
        project_root = str(Path(__file__).resolve().parent.parent.parent)

        with tempfile.TemporaryDirectory(prefix="sans_calib_") as tmp_dir:
            tmp = Path(tmp_dir)
            req_path = tmp / "request.json"
            set_path = tmp / "settings.json"
            res_path = tmp / "result.json"

            req_path.write_text(json.dumps(request.to_dict(), indent=2), encoding="utf-8")
            set_path.write_text(json.dumps(settings.to_dict(), indent=2), encoding="utf-8")

            cmd = self.build_worker_command(
                settings=settings,
                request_path=req_path,
                settings_path=set_path,
                result_path=res_path,
                strategy_requires_mantid=requires_mantid,
            )
            self._log(f"[{request.job_id}] Running: {' '.join(cmd)}")

            env = os.environ.copy()
            existing_pp = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = (
                f"{project_root}{os.pathsep}{existing_pp}" if existing_pp else project_root
            )
            env.setdefault("HDF5_USE_FILE_LOCKING", "FALSE")
            env.setdefault("PYTHONUNBUFFERED", "1")

            stdout_lines: List[str] = []
            stderr_lines: List[str] = []

            try:
                import threading

                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    bufsize=1,
                    env=env,
                    cwd=project_root,
                )

                def _reader(pipe, lines_accum, is_err=False):
                    try:
                        for line in iter(pipe.readline, ""):
                            clean = line.rstrip("\r\n")
                            if clean:
                                lines_accum.append(clean)
                                self._log(f"[{request.job_id}] {clean}")
                    finally:
                        pipe.close()

                t_out = threading.Thread(target=_reader, args=(proc.stdout, stdout_lines, False))
                t_err = threading.Thread(target=_reader, args=(proc.stderr, stderr_lines, True))
                t_out.daemon = True
                t_err.daemon = True
                t_out.start()
                t_err.start()

                try:
                    proc.wait(timeout=settings.reduction_timeout_seconds)
                except subprocess.TimeoutExpired as exc:
                    if sys.platform == "win32":
                        try:
                            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
                        except Exception:
                            proc.kill()
                    else:
                        proc.kill()
                    return CalibrationResult(
                        job_id=request.job_id,
                        status="failed",
                        sample_run=request.sample_run,
                        strategy=strategy_name,
                        message=f"Calibration timed out after {settings.reduction_timeout_seconds}s.",
                        error=str(exc),
                        started_at=started_at,
                        completed_at=datetime.now(timezone.utc).isoformat(),
                    )

                t_out.join(timeout=2.0)
                t_err.join(timeout=2.0)

            except FileNotFoundError as exc:
                return CalibrationResult(
                    job_id=request.job_id,
                    status="failed",
                    sample_run=request.sample_run,
                    strategy=strategy_name,
                    message=f"Executable not found when launching worker: {exc}",
                    error=str(exc),
                    started_at=started_at,
                    completed_at=datetime.now(timezone.utc).isoformat(),
                )

            if res_path.exists():
                result = CalibrationResult.from_dict(
                    json.loads(res_path.read_text(encoding="utf-8"))
                )
                return result

            err_summary = "\n".join(stderr_lines).strip() or "\n".join(stdout_lines).strip()
            return CalibrationResult(
                job_id=request.job_id,
                status="failed",
                sample_run=request.sample_run,
                strategy=strategy_name,
                message=f"Worker exited with code {proc.returncode} without producing a result.",
                error=err_summary or f"Exit code {proc.returncode}",
                started_at=started_at,
                completed_at=datetime.now(timezone.utc).isoformat(),
            )
