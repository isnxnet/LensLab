from __future__ import annotations

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from lenslab.analysis.color import analyze_color
from lenslab.analysis.exposure import analyze_exposure, luminance
from lenslab.analysis.noise import analyze_noise
from lenslab.analysis.quality import assess_quality
from lenslab.analysis.sharpness import analyze_sharpness
from lenslab.core.image_loader import load_image

ALGORITHM_VERSION = "1.0.0"


def analysis_key(path: Path, options: dict) -> str:
    stat = path.stat()
    payload = [str(path.resolve()), stat.st_size, stat.st_mtime_ns, ALGORITHM_VERSION, options]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def analyze_array(rgb: np.ndarray, *, shadow: int = 2, highlight: int = 253, grid: int = 6,
                  palette_size: int = 6, weights: dict | None = None, noise_confidence: float = 0.15,
                  original_size: tuple[int, int] | None = None) -> dict:
    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.size == 0 or rgb.dtype != np.uint8:
        raise ValueError("Analysis expects a nonempty H×W×3 uint8 RGB image.")
    exposure = analyze_exposure(rgb, shadow, highlight)
    sharpness = analyze_sharpness(rgb, grid)
    noise = analyze_noise(rgb, noise_confidence)
    size = original_size or (rgb.shape[1], rgb.shape[0])
    quality = assess_quality(exposure, sharpness, noise, size[0] * size[1] / 1e6, weights)
    return {"version": ALGORITHM_VERSION, "analysis_size": [rgb.shape[1], rgb.shape[0]], "original_size": list(size),
            "exposure": exposure, "sharpness": sharpness, "noise": noise, "color": analyze_color(rgb, palette_size), "quality": quality}


def analyze_file(path: Path, options: dict | None = None) -> dict:
    options = dict(options or {})
    loaded = load_image(path, options.pop("max_size", 1600), raw_preview=False)
    result = analyze_array(loaded.rgb, original_size=loaded.original_size, **options)
    result.update(representation=loaded.representation, metadata=loaded.metadata)
    return result


def diagnostic_overlay(rgb: np.ndarray, mode: str, analysis: dict | None = None, shadow: int = 2, highlight: int = 253) -> np.ndarray:
    if mode == "Original":
        return rgb.copy()
    y = luminance(rgb)
    output = rgb.copy()
    if mode == "Highlights":
        output[y >= highlight] = [255, 55, 65]
    elif mode == "Shadows":
        output[y <= shadow] = [45, 130, 255]
    elif mode == "Clipping":
        output[y >= highlight] = [255, 55, 65]
        output[y <= shadow] = [45, 130, 255]
    elif mode == "Zebras":
        yy, xx = np.indices(y.shape)
        output[(y >= highlight) & ((xx + yy) % 16 < 8)] = [255, 220, 30]
    elif mode == "False color":
        output = cv2.cvtColor(cv2.applyColorMap(y.astype(np.uint8), cv2.COLORMAP_TURBO), cv2.COLOR_BGR2RGB)
    elif mode == "Focus peaking":
        gx = cv2.Sobel(y, cv2.CV_32F, 1, 0)
        gy = cv2.Sobel(y, cv2.CV_32F, 0, 1)
        gradient = np.hypot(gx, gy)
        output[gradient > max(30, float(np.percentile(gradient, 92)))] = [80, 255, 130]
    elif mode in ("Sharpness map", "Noise map"):
        if analysis is None:
            raise ValueError("Analyze the photograph before displaying this map.")
        cells = analysis["sharpness" if mode == "Sharpness map" else "noise"]["regions"]
        if not cells:
            return output
        values = np.array([[v if v is not None else 0 for v in row] for row in cells], dtype=np.float32)
        scaled = np.clip(values / max(float(values.max()), 1e-6) * 255, 0, 255).astype(np.uint8)
        heat = cv2.resize(cv2.applyColorMap(scaled, cv2.COLORMAP_TURBO), (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_NEAREST)
        output = cv2.addWeighted(rgb, 0.4, cv2.cvtColor(heat, cv2.COLOR_BGR2RGB), 0.6, 0)
        if mode == "Noise map":
            valid = cv2.resize(np.array([[v is not None for v in row] for row in cells], np.uint8), (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_NEAREST)
            output[valid == 0] = rgb[valid == 0] // 3
    elif mode == "Saturation":
        output[cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)[..., 1] >= 230] = [255, 70, 230]
    elif mode == "Color fringing":
        from lenslab.analysis.lens_diagnostics import fringing_mask
        output[fringing_mask(rgb)] = [255, 65, 220]
    else:
        raise ValueError(f"Unknown diagnostic view: {mode}")
    return np.ascontiguousarray(output)
