from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from pathlib import Path

from lenslab.core.files import atomic_write
from lenslab.library.models import Photo


def library_statistics(photos: list[Photo], analyses: dict[int, dict] | None = None) -> dict:
    analyses = analyses or {}
    counts: dict[str, Counter] = {k: Counter() for k in ("File type", "Camera", "Lens", "ISO", "Aperture", "Shutter speed", "Focal length", "Capture day", "Capture month", "Capture year", "Capture hour", "Orientation", "Rating", "Technical quality", "Camera settings")}
    storage, sharpness, noise = Counter(), defaultdict(list), defaultdict(list)
    keys = {"File type": "file_format", "Camera": "camera", "Lens": "lens", "ISO": "iso", "Aperture": "aperture", "Shutter speed": "shutter", "Focal length": "focal_length"}
    for photo in photos:
        for label, key in keys.items():
            counts[label][str(photo.metadata.get(key, "Unavailable"))] += 1
        captured = str(photo.metadata.get("captured", ""))
        for label, length in (("Capture day", 10), ("Capture month", 7), ("Capture year", 4)):
            counts[label][captured[:length].replace(":", "-") if captured else "Unavailable"] += 1
        counts["Capture hour"][captured[11:13] if len(captured) >= 13 else "Unavailable"] += 1
        counts["Orientation"]["Landscape" if photo.width > photo.height else "Portrait" if photo.height > photo.width else "Square"] += 1
        counts["Rating"][str(photo.rating)] += 1
        counts["Technical quality"][str(int(photo.quality // 10) * 10) if photo.quality is not None else "Not analyzed"] += 1
        setting = " / ".join(str(photo.metadata.get(k, "?")) for k in ("iso", "aperture", "shutter", "focal_length"))
        counts["Camera settings"][setting] += 1
        storage[str(photo.metadata.get("file_format", "Unknown"))] += photo.size
        analysis = analyses.get(photo.id)
        if analysis:
            if photo.metadata.get("aperture") is not None:
                sharpness[str(photo.metadata["aperture"])].append(analysis["sharpness"]["laplacian"])
            sigma = analysis["noise"]["luminance_sigma"]
            if photo.metadata.get("iso") is not None and sigma is not None:
                noise[str(photo.metadata["iso"])].append(sigma)
    def mean_rows(values):
        return {key: sum(group) / len(group) for key, group in values.items()}
    return {"total": len(photos), "bytes": sum(p.size for p in photos), "counts": {k: dict(v) for k, v in counts.items()},
            "storage": dict(storage), "sharpness_by_aperture": mean_rows(sharpness), "noise_by_iso": mean_rows(noise),
            "largest": [(p.filename, p.size, p.path) for p in sorted(photos, key=lambda p: p.size, reverse=True)[:20]]}


def export_statistics(statistics: dict, path: Path) -> Path:
    if path.suffix.lower() != ".csv":
        raise ValueError("Statistics output must be CSV.")
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["statistic", "category", "value"])
    writer.writerow(["Total photos", "", statistics["total"]])
    writer.writerow(["Total bytes", "", statistics["bytes"]])
    for label, values in statistics["counts"].items():
        writer.writerows((label, key, value) for key, value in values.items())
    for key in ("storage", "sharpness_by_aperture", "noise_by_iso"):
        writer.writerows((key, label, value) for label, value in statistics[key].items())
    return atomic_write(path, stream.getvalue().encode("utf-8"))
