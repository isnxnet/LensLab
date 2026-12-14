from __future__ import annotations

import hashlib
import os
from pathlib import Path

import imagehash
from PIL import Image

from lenslab.core.image_loader import SUPPORTED_EXTENSIONS, load_image
from lenslab.library.repository import Repository


def file_hash(path: Path, context=None) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            if context:
                context.check()
            digest.update(chunk)
    return digest.hexdigest()


def discover(paths: list[Path], recursive: bool = True, context=None):
    seen = set()
    for source in paths:
        if source.is_dir():
            def walk_error(error):
                raise error
            candidates = (Path(root) / name for root, dirs, files in os.walk(source, onerror=walk_error, followlinks=False) for name in files) if recursive else source.iterdir()
        else:
            candidates = [source]
        for path in candidates:
            if context:
                context.check()
            if path.suffix.lower() in SUPPORTED_EXTENSIONS and path.resolve() not in seen and path.is_file():
                seen.add(path.resolve())
                yield path


def import_paths(repository: Repository, paths: list[Path], context, recursive: bool = True) -> dict:
    result = {"imported": 0, "unchanged": 0, "relocated": 0, "errors": []}
    for root in paths:
        if root.is_dir():
            repository.add_root(root)
    # One lightweight read for bulk refreshes, avoiding a connection and full
    # EXIF decode per unchanged file.
    bulk = len(paths) > 50 or any(p.is_dir() for p in paths)
    if bulk:
        with repository.db.connect() as db:
            known = {row["path"]:row for row in db.execute("SELECT id,path,size,mtime_ns,missing FROM photos")}
    for index, path in enumerate(discover(paths, recursive, context), start=1):
        if index <= 10 or index % 20 == 0:
            context.progress(index, 0, f"Importing {path.name}")
        try:
            stat = path.stat()
            existing = known.get(str(path.resolve())) if bulk else repository.by_path(path)
            if existing and not bulk:
                existing = vars(existing)
            if existing and existing["size"] == stat.st_size and existing["mtime_ns"] == stat.st_mtime_ns:
                if existing["missing"]:
                    repository.update([existing["id"]], missing=False)
                result["unchanged"] += 1
                continue
            loaded = load_image(path, 360, raw_preview=True)
            digest = file_hash(path, context)
            after = path.stat()
            if (after.st_size, after.st_mtime_ns) != (stat.st_size, stat.st_mtime_ns):
                raise ValueError("File changed while importing. Retry after writing finishes.")
            if existing is None and repository.relocate_match(path, digest) is not None:
                result["relocated"] += 1
            repository.upsert(path, loaded.metadata, digest, str(imagehash.phash(Image.fromarray(loaded.rgb))))
            result["imported"] += 1
        except (OSError, ValueError) as error:
            result["errors"].append(f"{path.name}: {error}")
    result["missing"] = repository.refresh_missing()
    return result
