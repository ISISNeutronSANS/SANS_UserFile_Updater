"""Command-line worker that runs calibration pipelines in a subprocess."""

import argparse
import json
import logging
from pathlib import Path
import sys

from sans_auto_calibrate.config import AppSettings
from sans_auto_calibrate.models import CalibrationRequest
from sans_auto_calibrate.calibration.mantid_pipeline import run_mantid_calibration
from sans_auto_calibrate.calibration.mock_pipeline import run_mock_calibration

def main() -> int:
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(line_buffering=True)
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(line_buffering=True)
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="Subprocess worker for SANS calibration")
    parser.add_argument("--request", type=Path, required=True, help="Path to request JSON")
    parser.add_argument("--settings", type=Path, required=True, help="Path to settings JSON")
    parser.add_argument("--result", type=Path, required=True, help="Path to write result JSON")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logger = logging.getLogger("worker")

    try:
        req_data = json.loads(args.request.read_text(encoding="utf-8"))
        request = CalibrationRequest.from_dict(req_data)

        set_data = json.loads(args.settings.read_text(encoding="utf-8"))
        settings = AppSettings.from_dict(set_data)

        if settings.use_mock_reducer:
            result = run_mock_calibration(request, settings, log=logger.info)
        else:
            result = run_mantid_calibration(request, settings, log=logger.info)

        args.result.write_text(json.dumps(result.to_dict(), indent=2), encoding="utf-8")
        return 0

    except Exception as exc:
        logger.exception("Calibration worker failed with exception:")
        return 1

if __name__ == "__main__":
    sys.exit(main())
