from __future__ import annotations

import numpy as np


def luminance(rgb: np.ndarray) -> np.ndarray:
    """Rec.709 weighted display code values, not scene-linear luminance."""
    return np.asarray(rgb, dtype=np.float32) @ np.array([0.2126, 0.7152, 0.0722], np.float32)


def analyze_exposure(rgb: np.ndarray, shadow: int = 2, highlight: int = 253) -> dict:
    if not 0 <= shadow < highlight <= 255:
        raise ValueError("Clipping thresholds must satisfy 0 ≤ shadow < highlight ≤ 255.")
    y = luminance(rgb)
    percentiles = np.percentile(y, [1, 5, 25, 50, 75, 95, 99])
    histogram = {name: np.bincount(rgb[..., i].ravel(), minlength=256).tolist() for i, name in enumerate(("red", "green", "blue"))}
    histogram["luminance"] = np.bincount(np.clip(np.rint(y), 0, 255).astype(np.uint8).ravel(), minlength=256).tolist()
    histogram["rgb"] = np.sum([histogram[name] for name in ("red", "green", "blue")], axis=0).tolist()
    return {"mean": float(y.mean()), "median": float(np.median(y)), "std": float(y.std()),
            "near_black_pct": float(np.mean(y <= 10) * 100), "near_white_pct": float(np.mean(y >= 245) * 100),
            "shadow_pct": float(np.mean(y <= shadow) * 100), "highlight_pct": float(np.mean(y >= highlight) * 100),
            "any_channel_highlight_pct": float(np.mean(np.any(rgb >= highlight, axis=2)) * 100),
            "channel_clipping": {name: {"shadow_pct": float(np.mean(rgb[..., i] <= shadow) * 100),
                                         "highlight_pct": float(np.mean(rgb[..., i] >= highlight) * 100)} for i, name in enumerate(("red", "green", "blue"))},
            "percentiles": dict(zip(("p01", "p05", "p25", "p50", "p75", "p95", "p99"), map(float, percentiles))),
            "tonal_spread": float(percentiles[-1] - percentiles[0]), "contrast": float(y.std() / 255),
            "histogram": histogram, "shadow_threshold": shadow, "highlight_threshold": highlight}
