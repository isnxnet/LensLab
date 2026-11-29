from __future__ import annotations

from pathlib import Path

from lenslab.analysis.pipeline import analysis_key, analyze_file
from lenslab.library.models import Photo
from lenslab.library.repository import Repository


def analyze_photo(repository: Repository, photo: Photo, options: dict, *, force: bool = False) -> dict:
    key = analysis_key(Path(photo.path), options)
    result = None if force else repository.cached_analysis(photo.id, key)
    if result is None:
        result = analyze_file(Path(photo.path), options)
        repository.save_analysis(photo.id, key, result)
    return result


def analyze_batch(repository: Repository, photos: list[Photo], options: dict, context) -> dict:
    results, errors = {}, []
    for index, photo in enumerate(photos):
        context.progress(index, len(photos), f"Analyzing {photo.filename}")
        try:
            results[photo.id] = analyze_photo(repository, photo, options)
        except (ValueError, OSError) as error:
            errors.append(f"{photo.filename}: {error}")
    context.progress(len(photos), len(photos), "Analysis complete")
    return {"results": results, "errors": errors}
