from __future__ import annotations

import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

RAW_EXTENSIONS = {".arw", ".cr2", ".cr3", ".nef", ".raf", ".dng"}


def decode_raw(path: Path, preview: bool = False) -> tuple[Image.Image, str]:
    try:
        import rawpy
    except ImportError as error:
        raise ValueError("RAW support requires rawpy. Install requirements.txt.") from error
    try:
        with rawpy.imread(str(path)) as raw:
            source_size = (raw.sizes.width, raw.sizes.height)
            if raw.sizes.flip in (5, 6):
                source_size = source_size[::-1]
            def orient_preview(image: Image.Image) -> Image.Image:
                # Embedded thumbnails may carry their own EXIF orientation. Apply camera
                # orientation only when that tag is absent; libraw's flip codes differ from EXIF.
                if image.getexif().get(274) is not None:
                    image = ImageOps.exif_transpose(image)
                elif raw.sizes.flip in (3, 5, 6):
                    rotation = {3: Image.Transpose.ROTATE_180, 5: Image.Transpose.ROTATE_90, 6: Image.Transpose.ROTATE_270}
                    image = image.transpose(rotation[raw.sizes.flip])
                image = image.convert("RGB")
                image.info["lenslab_source_size"] = source_size
                return image
            if preview:
                try:
                    thumb = raw.extract_thumb()
                    if thumb.format == rawpy.ThumbFormat.JPEG:
                        with Image.open(io.BytesIO(thumb.data)) as preview_source:
                            preview_image = preview_source.copy()
                        # Keep the preview's EXIF orientation when present.
                        result = orient_preview(preview_image)
                        return result, "RAW embedded preview · display referred"
                    return orient_preview(Image.fromarray(thumb.data)), "RAW embedded bitmap · display referred"
                except (rawpy.LibRawNoThumbnailError, rawpy.LibRawUnsupportedThumbnailError):
                    pass
            rgb = raw.postprocess(use_camera_wb=True, no_auto_bright=True, output_bps=8, output_color=rawpy.ColorSpace.sRGB,
                                  gamma=(2.4, 12.92))
            image = Image.fromarray(np.asarray(rgb))
            image.info["lenslab_source_size"] = image.size
            return image, "RAW demosaiced to 8-bit sRGB · display referred"
    except (rawpy.LibRawError, OSError) as error:
        raise ValueError(f"Cannot decode this RAW photograph: {path.name}. The installed LibRaw may not support this camera.") from error
