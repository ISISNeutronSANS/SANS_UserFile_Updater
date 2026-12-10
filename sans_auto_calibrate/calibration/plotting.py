"""Matplotlib plotting utilities for calibration artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import matplotlib
import matplotlib.pyplot as plt
import numpy as np

matplotlib.use("Agg")  # Non-interactive backend for headless plotting


def plot_polymer_fit(
    q: np.ndarray,
    y: np.ndarray,
    e: np.ndarray,
    q_fit: np.ndarray,
    y_fit: np.ndarray,
    metadata: Dict[str, Any],
    output_path: str | Path,
    title: str = "Polymer Standard Fit",
) -> None:
    """Generate a PNG plot of the 1D data and the fitted polymer curve."""
    plt.figure(figsize=(8, 6))
    plt.errorbar(
        q,
        y,
        yerr=e,
        fmt="o",
        markersize=4,
        color="blue",
        alpha=0.6,
        label="Reduced Data",
    )
    plt.plot(q_fit, y_fit, "-", color="red", linewidth=2, label="polyGaussCoil Fit")

    plt.xscale("log")
    plt.yscale("log")
    plt.xlabel(r"$Q \ (\AA^{-1})$")
    plt.ylabel(r"$I(Q) \ (\mathrm{cm}^{-1})$")
    plt.title(title)

    text_str = (
        f"I0_fit = {metadata.get('I0_fit', 0.0):.4f}\n"
        f"Scale = {metadata.get('scale_factor', 1.0):.5f}\n"
        rf"$\chi^2$ = {metadata.get('chi2', 0.0):.3f}"
    )
    plt.text(
        0.05,
        0.05,
        text_str,
        transform=plt.gca().transAxes,
        fontsize=10,
        verticalalignment="bottom",
        bbox=dict(boxstyle="round", facecolor="white", alpha=0.8),
    )

    plt.legend(loc="upper right")
    plt.grid(True, which="both", ls="--", alpha=0.5)
    plt.tight_layout()
    
    plt.savefig(str(output_path), dpi=150)
    plt.close()
