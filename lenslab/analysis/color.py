from __future__ import annotations

import cv2
import numpy as np
from PIL import Image


def analyze_color(rgb: np.ndarray, palette_size: int = 6) -> dict:
    if not 3 <= palette_size <= 12:
        raise ValueError("Palette size must be between 3 and 12.")
    image = Image.fromarray(rgb)
    image.thumbnail((256, 256))
    quantized = image.quantize(colors=palette_size, method=Image.Quantize.MEDIANCUT)
    palette = quantized.getpalette()
    colors = sorted(quantized.getcolors() or [], reverse=True)
    dominant = []
    for count, index in colors:
        values = palette[index * 3:index * 3 + 3]
        dominant.append({"rgb": values, "hex": "#" + "".join(f"{v:02X}" for v in values), "fraction": count / (image.width * image.height)})
    values = rgb.astype(np.float32)
    red, green, blue = values.transpose(2, 0, 1)
    rg, yb = red - green, 0.5 * (red + green) - blue
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    weights = hsv[..., 1].astype(float) / 255
    hue_hist = np.histogram(hsv[..., 0], bins=36, range=(0, 180), weights=weights)[0]
    warm_mask = (hsv[..., 0] < 35) | (hsv[..., 0] > 165)
    cool_mask = (hsv[..., 0] > 75) & (hsv[..., 0] < 140)
    return {"palette": dominant, "channel_means": values.mean(axis=(0, 1)).tolist(),
            "colorfulness": float(np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean())),
            "saturation_mean": float(hsv[..., 1].mean() / 255),
            "saturation_histogram": np.bincount(hsv[..., 1].ravel(), minlength=256).tolist(),
            "hue_histogram": hue_hist.tolist(), "warm_fraction": float(weights[warm_mask].sum() / max(weights.sum(), 1e-12)),
            "cool_fraction": float(weights[cool_mask].sum() / max(weights.sum(), 1e-12)),
            "highly_saturated_pct": float(np.mean(hsv[..., 1] >= 230) * 100)}
