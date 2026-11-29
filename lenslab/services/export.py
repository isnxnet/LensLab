from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageCms, ImageDraw, ImageFont, ImageOps

from lenslab.core.files import atomic_output, ensure_not_source, safe_name, unique_path
from lenslab.core.image_loader import load_image
from lenslab.editing.adjustments import Adjustments, apply_adjustments
from lenslab.library.models import Photo
from lenslab.library.repository import Repository


@dataclass
class ExportOptions:
    format: str = "JPEG"
    quality: int = 92
    resize_mode: str = "Original"
    resize_value: int = 2048
    metadata: str = "Remove all"
    remove_fields: tuple[str, ...] = ()
    suffix: str = "_edited"
    watermark: str = ""
    watermark_image: str = ""
    watermark_opacity: int = 65
    watermark_size: int = 5
    watermark_position: str = "Bottom right"

    def validate(self):
        if self.format not in ("JPEG", "PNG", "TIFF", "WEBP"):
            raise ValueError("Choose JPEG, PNG, TIFF or WebP.")
        if not 1 <= self.quality <= 100 or self.resize_value < 1:
            raise ValueError("Quality must be 1–100 and resize value must be positive.")
        if self.resize_mode not in ("Original", "Maximum dimension", "Width", "Height", "Percentage"):
            raise ValueError("Choose a valid resize mode.")
        if self.metadata not in ("Remove all", "Preserve except GPS", "Preserve including GPS"):
            raise ValueError("Choose a metadata policy.")
        if not 0 <= self.watermark_opacity <= 100 or not 1 <= self.watermark_size <= 50:
            raise ValueError("Invalid watermark size or opacity.")


def _font(size: int) -> ImageFont.ImageFont:
    for name in ("segoeui.ttf", "DejaVuSans.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def add_watermark(image: Image.Image, options: ExportOptions) -> Image.Image:
    if not options.watermark and not options.watermark_image:
        return image
    layer = Image.new("RGBA", image.size)
    target_height = max(10, round(image.height * options.watermark_size / 100))
    if options.watermark_image:
        with Image.open(options.watermark_image) as source:
            mark = source.convert("RGBA")
        mark.thumbnail((max(1, image.width // 2), target_height), Image.Resampling.LANCZOS)
    else:
        font = _font(target_height)
        box = font.getbbox(options.watermark)
        mark = Image.new("RGBA", (max(1, box[2] - box[0] + 8), max(1, box[3] - box[1] + 8)))
        ImageDraw.Draw(mark).text((4 - box[0], 4 - box[1]), options.watermark, font=font, fill="white", stroke_width=1, stroke_fill="#303030")
        mark.thumbnail((max(1, image.width - 20), max(1, image.height - 20)))
    alpha = mark.getchannel("A").point(lambda x: round(x * options.watermark_opacity / 100))
    mark.putalpha(alpha)
    margin = max(5, image.width // 50)
    positions = {"Bottom right": (image.width - mark.width - margin, image.height - mark.height - margin),
                 "Bottom left": (margin, image.height - mark.height - margin), "Top right": (image.width - mark.width - margin, margin),
                 "Top left": (margin, margin), "Center": ((image.width - mark.width) // 2, (image.height - mark.height) // 2)}
    layer.alpha_composite(mark, positions.get(options.watermark_position, positions["Bottom right"]))
    return Image.alpha_composite(image.convert("RGBA"), layer).convert("RGB")


def _exif_for_export(source: Path, options: ExportOptions, size: tuple[int, int]) -> bytes | None:
    if options.metadata == "Remove all":
        return None
    try:
        with Image.open(source) as original:
            exif = original.getexif()
        # Drop orientation/embedded thumbnails and offsets, then rebuild the EXIF IFD.
        for key in (274, 513, 514):
            if key in exif:
                del exif[key]
        if options.metadata != "Preserve including GPS" and 34853 in exif:
            del exif[34853]
        from PIL import ExifTags
        names = {value: key for key, value in ExifTags.TAGS.items()}
        nested = dict(exif.get_ifd(34665))
        for name in options.remove_fields:
            code = names.get(name)
            if code in exif:
                del exif[code]
            nested.pop(code, None)
        nested[40962], nested[40963] = size
        if 34665 in exif:
            del exif[34665]
        exif[34665] = nested
        exif[256], exif[257] = size
        exif[305] = "LensLab"
        return exif.tobytes()
    except (OSError, ValueError, TypeError, KeyError):
        return None


def export_image(source: Path, target: Path, options: ExportOptions, recipe: dict | None = None) -> Path:
    options.validate()
    ensure_not_source(source, target)
    loaded = load_image(source, raw_preview=False)
    image = Image.fromarray(apply_adjustments(loaded.rgb, Adjustments.from_dict(recipe or {})))
    width, height = image.size
    scale = {"Original": 1.0, "Maximum dimension": options.resize_value / max(width, height), "Width": options.resize_value / width,
             "Height": options.resize_value / height, "Percentage": options.resize_value / 100}[options.resize_mode]
    if scale != 1:
        new_size = (max(1, round(width * scale)), max(1, round(height * scale)))
        if new_size[0] * new_size[1] > 200_000_000:
            raise ValueError("Requested output exceeds 200 megapixels. Choose a smaller size.")
        image = image.resize(new_size, Image.Resampling.LANCZOS)
    image = add_watermark(image, options)
    kwargs: dict = {"icc_profile": ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()}
    if options.format in ("JPEG", "WEBP"):
        kwargs.update(quality=options.quality)
    if options.format == "JPEG":
        kwargs.update(subsampling=0, optimize=True)
    if options.format == "TIFF":
        kwargs.update(compression="tiff_lzw")
    exif = _exif_for_export(source, options, image.size)
    if exif:
        kwargs["exif"] = exif
    return atomic_output(target, lambda p: image.save(p, options.format, **kwargs), overwrite=False)


def export_batch(repository: Repository, photos: list[Photo], destination: Path, options: ExportOptions, context) -> dict:
    options.validate()
    destination.mkdir(parents=True, exist_ok=True)
    outputs, errors = [], []
    suffix = {"JPEG": ".jpg", "PNG": ".png", "TIFF": ".tiff", "WEBP": ".webp"}[options.format]
    for index, photo in enumerate(photos):
        context.progress(index, len(photos), f"Exporting {photo.filename}")
        try:
            target = unique_path(destination / (safe_name(Path(photo.filename).stem + options.suffix) + suffix))
            outputs.append(str(export_image(Path(photo.path), target, options, repository.recipe(photo.id))))
        except (OSError, ValueError) as error:
            errors.append(f"{photo.filename}: {error}")
    context.progress(len(photos), len(photos), "Export complete")
    return {"outputs": outputs, "errors": errors}
