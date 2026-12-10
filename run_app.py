#!/usr/bin/env python3
"""Convenience entry point to launch sans-auto-calibrate."""

import sys

from sans_auto_calibrate.gui.main_window import main

if __name__ == "__main__":
    sys.exit(main())
