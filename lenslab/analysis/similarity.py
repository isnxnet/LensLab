from __future__ import annotations

import cv2
import numpy as np

from lenslab.analysis.exposure import luminance


def aligned_pair(a: np.ndarray, b: np.ndarray, max_size: int = 1600) -> tuple[np.ndarray, np.ndarray]:
    if abs(a.shape[1] / a.shape[0] - b.shape[1] / b.shape[0]) > 0.02:
        raise ValueError("Difference and SSIM require aligned images with matching aspect ratios.")
    scale = min(1.0, max_size / max(a.shape[:2]))
    size = (max(1, round(a.shape[1] * scale)), max(1, round(a.shape[0] * scale)))
    return cv2.resize(a, size, interpolation=cv2.INTER_AREA), cv2.resize(b, size, interpolation=cv2.INTER_AREA)


def ssim(a: np.ndarray, b: np.ndarray) -> float:
    a, b = aligned_pair(a, b)
    x, y = luminance(a).astype(np.float64), luminance(b).astype(np.float64)
    mu_x, mu_y = cv2.GaussianBlur(x, (11, 11), 1.5), cv2.GaussianBlur(y, (11, 11), 1.5)
    var_x = cv2.GaussianBlur(x * x, (11, 11), 1.5) - mu_x ** 2
    var_y = cv2.GaussianBlur(y * y, (11, 11), 1.5) - mu_y ** 2
    covariance = cv2.GaussianBlur(x * y, (11, 11), 1.5) - mu_x * mu_y
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    score = ((2 * mu_x * mu_y + c1) * (2 * covariance + c2)) / ((mu_x ** 2 + mu_y ** 2 + c1) * (var_x + var_y + c2))
    return float(np.clip(score.mean(), -1, 1))


def composite(a: np.ndarray, b: np.ndarray, mode: str, amount: float = 0.5) -> np.ndarray:
    a, b = aligned_pair(a, b)
    amount = float(np.clip(amount, 0, 1))
    if mode == "Difference":
        return cv2.absdiff(a, b)
    if mode == "Overlay":
        return cv2.addWeighted(a, 1 - amount, b, amount, 0)
    if mode == "Split":
        result = a.copy()
        result[:, round(a.shape[1] * amount):] = b[:, round(a.shape[1] * amount):]
        return result
    raise ValueError("Choose Difference, Overlay or Split.")
