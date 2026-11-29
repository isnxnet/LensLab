"""Atomic output and explicit, collision-safe source file operations."""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import Callable


def atomic_output(path: Path, writer: Callable[[Path], None], *, overwrite: bool = True) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".lenslab-", suffix=path.suffix, dir=path.parent)
    os.close(fd)
    temporary = Path(name)
    try:
        writer(temporary)
        if overwrite:
            os.replace(temporary, path)
        else:
            if os.name == "nt":
                # Windows rename refuses an existing destination atomically, including on FAT.
                os.rename(temporary, path)
            else:
                os.link(temporary, path)
        return path
    finally:
        temporary.unlink(missing_ok=True)


def atomic_write(path: Path, data: bytes, *, overwrite: bool = True) -> Path:
    return atomic_output(path, lambda p: p.write_bytes(data), overwrite=overwrite)


def safe_name(name: str) -> str:
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    if not clean or clean.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        clean = "photo_" + clean
    return clean[:200]


def unique_path(path: Path, reserved: set[Path] | None = None) -> Path:
    reserved = reserved or set()
    candidate, number = Path(path), 1
    while candidate.exists() or candidate in reserved:
        candidate = path.with_name(f"{path.stem}_{number}{path.suffix}")
        number += 1
    return candidate


def ensure_not_source(source: Path, target: Path) -> None:
    if source.resolve() == target.resolve() or (target.exists() and os.path.samefile(source, target)):
        raise ValueError("Choose an output path different from the original photograph.")


def rename_no_replace(source: Path, target: Path) -> None:
    """Move within a filesystem without replacing an existing file."""
    if os.name == "nt":
        os.rename(source, target)
    else:
        os.link(source, target)
        try:
            source.unlink()
        except OSError:
            target.unlink()
            raise
