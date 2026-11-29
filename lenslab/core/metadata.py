from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

from PIL import ExifTags, Image

from lenslab.core.files import atomic_write


def _plain(value: Any) -> Any:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace").strip("\0") if len(value) < 512 else f"<{len(value)} bytes>"
    if isinstance(value, (str, int, float, bool, type(None))):
        return value
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    try:
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return str(value)


def extract_metadata(path: Path, image: Image.Image | None = None) -> dict:
    """Read available EXIF; never substitute filesystem dates for capture dates."""
    path = Path(path)
    result: dict[str, Any] = {"filename": path.name, "path": str(path.resolve()), "file_size": path.stat().st_size,
                              "file_format": path.suffix.lstrip(".").upper()}
    owns_image = image is None
    try:
        image = image or Image.open(path)
        result.update(width=image.width, height=image.height, bit_depth=16 if "16" in image.mode else 32 if image.mode in ("I", "F") else 8, mode=image.mode)
        if getattr(image, "tag_v2", None):
            bits = image.tag_v2.get(258)
            if bits:
                result["bit_depth"] = max(bits) if isinstance(bits, tuple) else bits
        exif = image.getexif()
        decoded = {ExifTags.TAGS.get(k, str(k)): _plain(v) for k, v in exif.items()}
        try:
            decoded.update({ExifTags.TAGS.get(k, str(k)): _plain(v) for k, v in exif.get_ifd(34665).items()})
            gps_raw = exif.get_ifd(34853)
            gps = {ExifTags.GPSTAGS.get(k, str(k)): _plain(v) for k, v in gps_raw.items()}
            if gps:
                decoded["GPSInfo"] = gps
                def degrees(parts: list) -> float:
                    return float(parts[0]) + float(parts[1]) / 60 + float(parts[2]) / 3600
                if "GPSLatitude" in gps and "GPSLongitude" in gps:
                    result["gps"] = [degrees(gps["GPSLatitude"]) * (-1 if gps.get("GPSLatitudeRef") == "S" else 1),
                                     degrees(gps["GPSLongitude"]) * (-1 if gps.get("GPSLongitudeRef") == "W" else 1)]
        except (KeyError, TypeError, ValueError, IndexError, ZeroDivisionError):
            pass
        result["exif"] = decoded
        keys = {"make": "Make", "camera": "Model", "lens_make": "LensMake", "lens": "LensModel", "captured": "DateTimeOriginal", "iso": "ISOSpeedRatings",
                "aperture": "FNumber", "shutter": "ExposureTime", "focal_length": "FocalLength", "focal_35mm": "FocalLengthIn35mmFilm",
                "exposure_bias": "ExposureBiasValue", "exposure_program": "ExposureProgram", "metering": "MeteringMode", "white_balance": "WhiteBalance",
                "flash": "Flash", "color_space": "ColorSpace", "software": "Software", "orientation": "Orientation"}
        result.update({key: decoded[tag] for key, tag in keys.items() if tag in decoded})
        if result.get("orientation") in (5, 6, 7, 8):
            result["width"], result["height"] = result["height"], result["width"]
        result["has_icc"] = bool(image.info.get("icc_profile"))
    except (OSError, ValueError, SyntaxError):
        # Some RAW containers are not readable by Pillow. File facts remain valid.
        pass
    finally:
        if owns_image and image is not None:
            image.close()
    return result


def human_value(key: str, value: Any) -> str:
    if value is None or value == "":
        return "Unavailable"
    if key == "shutter":
        try:
            seconds = float(value)
            return f"1/{round(1 / seconds):d} s" if 0 < seconds < 1 else f"{seconds:g} s"
        except (TypeError, ValueError, ZeroDivisionError):
            pass
    if key == "aperture":
        return f"f/{value:g}" if isinstance(value, (int, float)) else str(value)
    if key in ("focal_length", "focal_35mm"):
        return f"{value} mm"
    if key == "file_size":
        return f"{value / 1024 ** 2:.2f} MB"
    if key == "color_space":
        return {1: "sRGB", 65535: "Uncalibrated"}.get(value, str(value))
    if key == "white_balance":
        return {0: "Auto", 1: "Manual"}.get(value, str(value))
    if key == "exposure_program":
        return {0: "Undefined", 1: "Manual", 2: "Program", 3: "Aperture priority", 4: "Shutter priority", 5: "Creative", 6: "Action", 7: "Portrait", 8: "Landscape"}.get(value, str(value))
    if key == "metering":
        return {0: "Unknown", 1: "Average", 2: "Center weighted", 3: "Spot", 4: "Multi spot", 5: "Pattern", 6: "Partial", 255: "Other"}.get(value, str(value))
    if key == "flash" and isinstance(value, (int, float)):
        return "Fired" if int(value) & 1 else "Did not fire"
    if key == "exposure_bias":
        return f"{value:+g} EV" if isinstance(value, (int, float)) else str(value)
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def export_metadata(metadata: list[dict], path: Path) -> Path:
    suffix = path.suffix.lower()
    if suffix == ".json":
        output = json.dumps(metadata, indent=2, ensure_ascii=False)
    elif suffix == ".csv":
        stream = io.StringIO(newline="")
        keys = sorted({key for row in metadata for key in row})
        writer = csv.DictWriter(stream, keys)
        writer.writeheader()
        writer.writerows({k: human_value(k, row.get(k)) for k in keys} for row in metadata)
        output = stream.getvalue()
    elif suffix == ".txt":
        output = "\n\n".join("\n".join(f"{k}: {human_value(k, v)}" for k, v in row.items()) for row in metadata)
    else:
        raise ValueError("Metadata output must be JSON, CSV or TXT.")
    return atomic_write(path, output.encode("utf-8"))
