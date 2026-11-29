"""Robust estimates from the diagonal Haar residual in low-gradient patches."""
from __future__ import annotations

import cv2
import numpy as np

from lenslab.analysis.exposure import luminance


def _sigma(values: np.ndarray) -> float:
    median = np.median(values)
    return float(np.median(np.abs(values - median)) / 0.67448975)


def analyze_noise(rgb: np.ndarray, minimum_confidence: float = 0.15) -> dict:
    y = luminance(rgb)
    h, w = y.shape
    block = min(32, h // 2, w // 2)
    unavailable = {"luminance_sigma": None, "chroma_sigma": None, "snr_db": None,
                   "confidence": 0.0, "flat_fraction": 0.0, "patch_count": 0, "regions": [], "reason": "No suitable flat regions; texture cannot be separated reliably from noise."}
    if block < 8:
        return unavailable
    smooth = cv2.GaussianBlur(y, (0, 0), 2)
    gx = cv2.Sobel(smooth, cv2.CV_32F, 1, 0, ksize=3) / 8
    gy = cv2.Sobel(smooth, cv2.CV_32F, 0, 1, ksize=3) / 8
    gradient = np.hypot(gx, gy)
    kernel = np.array([[1, -1], [-1, 1]], dtype=np.float32) / 2
    residual = cv2.filter2D(y, cv2.CV_32F, kernel)
    chroma = cv2.cvtColor(rgb, cv2.COLOR_RGB2YCrCb).astype(np.float32)
    cr = cv2.filter2D(chroma[..., 1], cv2.CV_32F, kernel)
    cb = cv2.filter2D(chroma[..., 2], cv2.CV_32F, kernel)
    estimates, chroma_estimates, means, regions = [], [], [], []
    total = 0
    for top in range(0, h - block + 1, block):
        row = []
        for left in range(0, w - block + 1, block):
            total += 1
            sl = np.s_[top + 2:top + block - 2, left + 2:left + block - 2]
            level = float(y[sl].mean())
            # Reject clipped regions and structure; smooth gradients are not sufficient evidence of noise.
            flat = float(np.percentile(gradient[sl], 90)) < 2.5 and 5 < level < 250
            sigma = _sigma(residual[sl]) if flat else None
            row.append(sigma)
            if sigma is not None:
                estimates.append(sigma)
                chroma_estimates.append((_sigma(cr[sl]) + _sigma(cb[sl])) / 2)
                means.append(level)
        regions.append(row)
    if not estimates:
        return {**unavailable, "regions": regions}
    sigma = float(np.median(estimates))
    consistency = 1 / (1 + float(np.std(estimates)) / max(sigma, 1))
    confidence = min(1.0, len(estimates) / 12) * min(1.0, len(estimates) / max(total * 0.2, 1)) * consistency
    reliable = confidence >= minimum_confidence
    return {"luminance_sigma": sigma if reliable else None,
            "chroma_sigma": float(np.median(chroma_estimates)) if reliable else None,
            "snr_db": float(20 * np.log10(np.mean(means) / sigma)) if reliable and sigma > 0.05 else None,
            "confidence": float(confidence), "flat_fraction": len(estimates) / total, "patch_count": len(estimates), "regions": regions,
            "reason": "Processed-image flat-patch estimate; residual texture, resizing and denoising affect it." if reliable else unavailable["reason"]}
