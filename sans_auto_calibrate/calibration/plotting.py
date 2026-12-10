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


def plot_wavelength_slices(
    slice_data: List[Dict[str, Any]],
    output_path: str | Path,
    title: str = "Wavelength Slices (2Å)",
) -> None:
    """Generate a multi-curve plot comparing 2Å wavelength slices."""
    plt.figure(figsize=(9, 6))
    cmap = plt.get_cmap("turbo")
    n = max(len(slice_data), 1)

    for i, s in enumerate(slice_data):
        color = cmap(i / max(n - 1, 1))
        label = s.get("label", f"{s.get('wmin', 0):g}-{s.get('wmax', 0):g} Å")
        q = np.asarray(s["q"], dtype=np.float64)
        y = np.asarray(s["y"], dtype=np.float64)
        e = np.asarray(s.get("e", np.zeros_like(y)), dtype=np.float64)
        mask = (q > 0) & (y > 0) & np.isfinite(q) & np.isfinite(y)
        if np.any(mask):
            plt.errorbar(
                q[mask],
                y[mask],
                yerr=e[mask] if np.any(e[mask] > 0) else None,
                fmt=".-",
                markersize=3,
                linewidth=1.2,
                color=color,
                alpha=0.8,
                label=label,
            )

    plt.xscale("log")
    plt.yscale("log")
    plt.xlabel(r"$Q \ (\AA^{-1})$")
    plt.ylabel(r"$I(Q) \ (\mathrm{cm}^{-1})$")
    plt.title(title)
    plt.legend(loc="best", fontsize=8, ncol=2 if len(slice_data) > 4 else 1)
    plt.grid(True, which="both", ls="--", alpha=0.5)
    plt.tight_layout()
    plt.savefig(str(output_path), dpi=150)
    plt.close()


def plot_anisotropic_sectors(
    sector_data: List[Dict[str, Any]],
    output_path: str | Path,
    title: str = "Anisotropic Phi Sectors (20° opening every 90°)",
) -> None:
    """Generate a multi-curve plot comparing 4 phi sectors (no mirror) to check anisotropy."""
    plt.figure(figsize=(9, 6))
    colors = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd"]

    for i, s in enumerate(sector_data):
        color = colors[i % len(colors)]
        label = s.get("label", f"Sector {s.get('center', 0):g}°")
        q = np.asarray(s["q"], dtype=np.float64)
        y = np.asarray(s["y"], dtype=np.float64)
        e = np.asarray(s.get("e", np.zeros_like(y)), dtype=np.float64)
        mask = (q > 0) & (y > 0) & np.isfinite(q) & np.isfinite(y)
        if np.any(mask):
            plt.errorbar(
                q[mask],
                y[mask],
                yerr=e[mask] if np.any(e[mask] > 0) else None,
                fmt=".-",
                markersize=3,
                linewidth=1.3,
                color=color,
                alpha=0.85,
                label=label,
            )

    plt.xscale("log")
    plt.yscale("log")
    plt.xlabel(r"$Q \ (\AA^{-1})$")
    plt.ylabel(r"$I(Q) \ (\mathrm{cm}^{-1})$")
    plt.title(title)
    plt.legend(loc="best", fontsize=9)
    plt.grid(True, which="both", ls="--", alpha=0.5)
    plt.tight_layout()
    plt.savefig(str(output_path), dpi=150)
    plt.close()
