from __future__ import annotations

import cv2
import numpy as np

from lenslab.analysis.exposure import luminance


def vignetting(rgb: np.ndarray) -> dict:
    """Only meaningful for an evenly illuminated, approximately uniform target."""
    y = luminance(rgb)
    h, w = y.shape
    yy, xx = np.mgrid[:h, :w]
    radius = np.hypot((xx - (w - 1) / 2) / max(w / 2, 1), (yy - (h - 1) / 2) / max(h / 2, 1)) / np.sqrt(2)
    center = float(np.mean(y[radius < 0.15]))
    corners = float(np.mean(y[radius > 0.85]))
    curve = []
    for low in np.linspace(0, 0.9, 10):
        values = y[(radius >= low) & (radius < low + 0.1)]
        curve.append(float(values.mean()) if values.size else None)
    return {"center": center, "corners": corners, "falloff_code_pct": 100 * (1 - corners / max(center, 1e-6)),
            "radial_profile": curve, "assumption": "Uniform target and illumination required. Display code ratios are not exposure stops."}


def fringing_mask(rgb: np.ndarray) -> np.ndarray:
    y = luminance(rgb)
    edge = cv2.Canny(y.astype(np.uint8), 80, 180) > 0
    edge = cv2.dilate(edge.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    r, g, b = rgb.astype(np.float32).transpose(2, 0, 1)
    return edge & (((r - g > 20) & (b - g > 20)) | ((g - r > 25) & (b - r > 15)))
