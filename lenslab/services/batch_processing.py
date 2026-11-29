from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

from lenslab.core.files import atomic_output, ensure_not_source, rename_no_replace, safe_name, unique_path
from lenslab.core.image_loader import load_image
from lenslab.library.models import Photo
from lenslab.library.repository import Repository
from lenslab.services.export import _font


@dataclass
class RenameEntry:
    photo_id: int
    source: Path
    target: Path


def rename_preview(photos: list[Photo], pattern: str) -> list[RenameEntry]:
    """Patterns accept {name}, {date}, {camera}, {seq:04d} and literal text."""
    result, reserved = [], set()
    for index, photo in enumerate(photos, 1):
        source = Path(photo.path)
        date = str(photo.metadata.get("captured", "undated"))[:10].replace(":", "-")
        try:
            stem = pattern.format(name=source.stem, date=date, camera=photo.metadata.get("camera", "unknown-camera"), seq=index)
        except (ValueError, KeyError, IndexError, AttributeError) as error:
            raise ValueError("Pattern supports {name}, {date}, {camera} and {seq:04d}.") from error
        target = source.with_name(safe_name(stem) + source.suffix.lower())
        if target.resolve() != source.resolve():
            target = unique_path(target, reserved)
        reserved.add(target)
        result.append(RenameEntry(photo.id, source, target))
    return result


def apply_renames(repository: Repository, entries: list[RenameEntry], context) -> list[str]:
    completed = []
    for index, entry in enumerate(entries):
        context.progress(index, len(entries), f"Renaming {entry.source.name}")
        if entry.source.resolve() == entry.target.resolve():
            continue
        if entry.target.exists():
            raise FileExistsError(f"Destination now exists: {entry.target}. Preview filenames again.")
        rename_no_replace(entry.source, entry.target)
        try:
            repository.update([entry.photo_id], path=str(entry.target.resolve()), filename=entry.target.name)
        except Exception:
            rename_no_replace(entry.target, entry.source)
            raise
        completed.append(str(entry.target))
    return completed


def move_to_review(repository: Repository, photos: list[Photo], destination: Path, context) -> list[str]:
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    outputs = []
    for index, photo in enumerate(photos):
        context.progress(index, len(photos), f"Moving {photo.filename}")
        source = Path(photo.path)
        target = unique_path(destination / source.name)
        ensure_not_source(source, target)
        # Copy exclusively, verify bytes, then remove source. Never clobber a collision.
        created = False
        try:
            with source.open("rb") as src, target.open("xb") as dst:
                created = True
                shutil.copyfileobj(src, dst, 1024 * 1024)
            from lenslab.library.scanner import file_hash
            if file_hash(source, context) != file_hash(target, context):
                raise OSError("Copy verification failed; original retained.")
        except BaseException:
            # Only remove an output we actually created, never a pre-existing collision.
            if created:
                target.unlink(missing_ok=True)
            raise
        try:
            repository.update([photo.id], path=str(target), filename=target.name)
            source.unlink()
        except Exception:
            repository.update([photo.id], path=str(source.resolve()), filename=source.name)
            target.unlink(missing_ok=True)
            raise
        outputs.append(str(target))
    return outputs


def contact_sheet(photos: list[Photo], target: Path, context, *, columns: int = 4, rows: int = 5, cell_width: int = 300,
                  title: str = "LensLab contact sheet", include_exif: bool = True) -> list[Path]:
    if not photos or not 1 <= columns <= 12 or not 1 <= rows <= 20 or not 100 <= cell_width <= 1000:
        raise ValueError("Select photos, 1–12 columns, 1–20 rows and 100–1000 px cells.")
    for photo in photos:
        ensure_not_source(Path(photo.path), target)
    cell_height = round(cell_width * 0.85) + (80 if include_exif else 55)
    outputs, pages = [], []
    capacity = rows * columns
    for page, start in enumerate(range(0, len(photos), capacity)):
        canvas = Image.new("RGB", (columns * cell_width + 40, rows * cell_height + 100), "#f5f5f4")
        draw = ImageDraw.Draw(canvas)
        draw.text((20, 22), f"{title}  ·  {page + 1}", fill="#202020", font=_font(24))
        for offset, photo in enumerate(photos[start:start + capacity]):
            context.progress(start + offset, len(photos), f"Contact sheet: {photo.filename}")
            image = Image.fromarray(load_image(photo.path, cell_width, raw_preview=True).rgb)
            image.thumbnail((cell_width - 20, cell_height - 90))
            x, y = 20 + (offset % columns) * cell_width, 80 + (offset // columns) * cell_height
            canvas.paste(image, (x + (cell_width - image.width) // 2, y))
            draw.text((x + 8, y + cell_height - 75), photo.filename[:36], fill="#202020", font=_font(13))
            draw.text((x + 8, y + cell_height - 54), f"Rating {photo.rating}/5 · {photo.flag}", fill="#606060", font=_font(12))
            if include_exif:
                from lenslab.core.metadata import human_value
                settings = " · ".join(human_value(k, photo.metadata.get(k)) for k in ("iso", "aperture", "shutter"))
                draw.text((x + 8, y + cell_height - 34), settings[:45], fill="#606060", font=_font(12))
        if target.suffix.lower() == ".pdf":
            pages.append(canvas)
        else:
            output = target if page == 0 else target.with_name(f"{target.stem}_{page + 1}{target.suffix}")
            fmt = "JPEG" if target.suffix.lower() in (".jpg", ".jpeg") else "PNG"
            outputs.append(atomic_output(output, lambda p, c=canvas: c.save(p, fmt), overwrite=False))
    if pages:
        outputs.append(atomic_output(target, lambda p: pages[0].save(p, "PDF", save_all=True, append_images=pages[1:], resolution=150), overwrite=False))
    return outputs
