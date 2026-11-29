from __future__ import annotations

import math


def assess_quality(exposure: dict, sharpness: dict, noise: dict, megapixels: float, weights: dict | None = None) -> dict:
    """Explainable workflow heuristic, never an artistic ranking or focus verdict."""
    weights = weights if weights is not None else {"sharpness": 3, "clipping": 2, "noise": 2, "contrast": 1, "resolution": 1}
    clamp = lambda x: max(0.0, min(100.0, float(x)))
    components = {"sharpness": clamp(100 * math.log1p(sharpness["laplacian"]) / math.log(1001)),
                  "clipping": clamp(100 - 2 * (exposure["shadow_pct"] + exposure["highlight_pct"])),
                  "contrast": clamp(exposure["tonal_spread"] / 180 * 100),
                  "resolution": clamp(megapixels / 12 * 100)}
    if noise["luminance_sigma"] is not None:
        components["noise"] = clamp(100 - noise["luminance_sigma"] * 6)
    used = {key: max(0, float(weights.get(key, 0))) for key in components}
    total = sum(used.values())
    score = sum(components[k] * used[k] for k in components) / total if total else None
    issues = []
    if exposure["highlight_pct"] > 2:
        issues.append("Significant highlight clipping; inspect whether bright areas are intentional.")
    if exposure["shadow_pct"] > 5:
        issues.append("Significant shadow clipping; silhouettes and dark backgrounds may be intentional.")
    if sharpness["laplacian"] < 40:
        issues.append("Low measured edge detail; possible blur or a naturally smooth scene.")
    if noise["luminance_sigma"] is not None and noise["luminance_sigma"] > 5:
        issues.append("Elevated estimated noise in suitable flat patches.")
    if megapixels < 2:
        issues.append("Low image resolution for large prints or extensive cropping.")
    if sharpness["uniformity"] < 0.3 and sharpness["center"] > 40:
        issues.append("Center and corner detail differ strongly; scene depth and composition also affect this.")
    return {"score": round(score, 1) if score is not None else None, "components": components,
            "weights": used, "issues": issues, "confidence": "Limited: scene-dependent heuristic",
            "unavailable": [key for key in weights if key not in components],
            "meaning": "Technical review aid for comparable images, not a measurement of artistic quality."}
