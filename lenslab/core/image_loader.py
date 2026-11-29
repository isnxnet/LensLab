from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

from lenslab.core.metadata import extract_metadata
from lenslab.core.raw_decoder import RAW_EXTENSIONS, decode_raw

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"} | RAW_EXTENSIONS


@dataclass
class LoadedImage:
    rgb: np.ndarray
    metadata: dict
    representation: str
    original_size: tuple[int, int]


def to_rgb(image: Image.Image) -> Image.Image:
    """Composite alpha over neutral gray. Convert tagged profiles to sRGB when possible."""
    if image.mode in ("I;16", "I;16B", "I;16L", "I", "F"):
        values = np.asarray(image, dtype=np.float32)
        # Explicit fixed-range reduction, not per-image auto contrast.
        values = np.clip(values / (257.0 if image.mode != "F" else 1.0), 0, 255).astype(np.uint8)
        return Image.fromarray(values).convert("RGB")
    if image.mode in ("RGBA", "LA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        background = Image.new("RGBA", image.size, (128, 128, 128, 255))
        image = Image.alpha_composite(background, rgba).convert("RGB")
    profile = image.info.get("icc_profile")
    if profile:
        try:
            return ImageCms.profileToProfile(image, ImageCms.ImageCmsProfile(io.BytesIO(profile)), ImageCms.createProfile("sRGB"), outputMode="RGB")
        except (OSError, ValueError, ImageCms.PyCMSError):
            pass
    return image.convert("RGB")


def load_image(path: Path | str, max_size: int | None = None, *, raw_preview: bool = False) -> LoadedImage:
    path = Path(path)
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported image format: {path.suffix or '(no extension)' }.")
    if not path.is_file():
        raise FileNotFoundError(f"Original photograph is missing: {path}")
    metadata = extract_metadata(path)
    if path.suffix.lower() in RAW_EXTENSIONS:
        image, representation = decode_raw(path, raw_preview)
        original_size = image.info.get("lenslab_source_size", image.size)
        metadata.update(width=original_size[0], height=original_size[1])
    else:
        try:
            with Image.open(path) as source:
                original_size = source.size
                orientation = source.getexif().get(274, 1)
                if orientation in (5, 6, 7, 8):
                    original_size = original_size[::-1]
                if max_size and source.format == "JPEG":
                    source.draft("RGB", (max_size, max_size))
                image = to_rgb(ImageOps.exif_transpose(source))
            representation = "8-bit sRGB preview · display referred"
            if metadata.get("bit_depth", 8) > 8:
                representation = "High-bit-depth source reduced to 8-bit preview · display referred"
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
            raise ValueError(f"Cannot read {path.name}. The file may be damaged or too large to decode safely.") from error
    if max_size:
        if max_size < 1:
            raise ValueError("Preview size must be positive.")
        image.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
    metadata.setdefault("width", original_size[0])
    metadata.setdefault("height", original_size[1])
    return LoadedImage(np.array(image, dtype=np.uint8), metadata, representation, original_size)
