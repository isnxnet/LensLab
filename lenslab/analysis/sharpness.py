from __future__ import annotations

import cv2
import numpy as np

from lenslab.analysis.exposure import luminance


def _metrics(gray: np.ndarray) -> dict:
    gray = np.ascontiguousarray(gray, dtype=np.float32)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    return {"laplacian": float(cv2.Laplacian(gray, cv2.CV_32F).var()), "tenengrad": float(np.mean(gx ** 2 + gy ** 2))}


def analyze_sharpness(rgb: np.ndarray, grid: int = 6) -> dict:
    gray = luminance(rgb)
    h, w = gray.shape
    grid = max(1, min(max(2, int(grid)), h, w, 16))
    result = _metrics(gray)
    regions = []
    for rows in np.array_split(gray, grid, axis=0):
        regions.append([_metrics(cell)["laplacian"] for cell in np.array_split(rows, grid, axis=1)])
    center_h, center_w = max(1, h // 2), max(1, w // 2)
    top, left = (h - center_h) // 2, (w - center_w) // 2
    center = gray[top:top + center_h, left:left + center_w]
    corner_h, corner_w = max(1, h // 4), max(1, w // 4)
    corners = [gray[:corner_h, :corner_w], gray[:corner_h, -corner_w:], gray[-corner_h:, :corner_w], gray[-corner_h:, -corner_w:]]
    result["center"] = _metrics(center)["laplacian"]
    result["corners"] = [_metrics(cell)["laplacian"] for cell in corners]
    result["corner_mean"] = float(np.mean(result["corners"]))
    result["uniformity"] = float(min(result["center"], result["corner_mean"]) / max(result["center"], result["corner_mean"], 1e-6))
    result["edge_density"] = float(np.mean(cv2.Canny(gray.astype(np.uint8), 50, 150) > 0))
    smooth = cv2.GaussianBlur(gray, (0, 0), 3)
    result["local_contrast"] = float(np.std(gray - smooth))
    # Frequency detail on at most 512px, with a Hann window to reduce boundary artifacts.
    scale = min(1, 512 / max(h, w))
    small = cv2.resize(gray, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
    window = np.outer(np.hanning(small.shape[0]), np.hanning(small.shape[1]))
    spectrum = np.abs(np.fft.fftshift(np.fft.fft2((small - small.mean()) * window))) ** 2
    yy, xx = np.ogrid[-0.5:0.5:complex(small.shape[0]), -0.5:0.5:complex(small.shape[1])]
    result["high_frequency_fraction"] = float(spectrum[xx ** 2 + yy ** 2 > 0.15 ** 2].sum() / max(spectrum.sum(), 1e-12))
    result["regions"] = regions
    result["possible_low_detail"] = result["laplacian"] < 40
    return result
