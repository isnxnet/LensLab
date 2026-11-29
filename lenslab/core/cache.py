from __future__ import annotations

import hashlib
import re
from pathlib import Path

from PIL import Image

from lenslab.core.files import atomic_output
from lenslab.core.image_loader import load_image


class ThumbnailCache:
    def __init__(self, root: Path, limit_mb: int = 1024):
        self.root = Path(root) / "thumbnails-v1"
        self.root.mkdir(parents=True, exist_ok=True)
        self.limit_bytes = limit_mb * 1024 ** 2

    def key(self, path: Path, size: int) -> Path:
        stat = path.stat()
        token = f"{path.resolve()}:{stat.st_mtime_ns}:{stat.st_size}:{size}"
        return self.root / (hashlib.sha256(token.encode()).hexdigest() + ".jpg")

    def get(self, path: Path, size: int = 360) -> Path:
        cached = self.key(path, size)
        if not cached.exists():
            loaded = load_image(path, size, raw_preview=True)
            image = Image.fromarray(loaded.rgb)
            atomic_output(cached, lambda p: image.save(p, "JPEG", quality=85))
        return cached

    def usage(self) -> int:
        return sum(p.stat().st_size for p in self.root.glob("*.jpg") if p.is_file())

    def prune(self, *, clear: bool = False) -> int:
        # Only cache files owned by this cache instance; never recurse or follow directories.
        entries = [(p, p.stat()) for p in self.root.glob("*.jpg")
                   if re.fullmatch(r"[0-9a-f]{64}\.jpg", p.name) and p.is_file() and not p.is_symlink()]
        size = sum(s.st_size for _, s in entries)
        removed = 0
        for path, stat in sorted(entries, key=lambda pair: pair[1].st_mtime):
            if not clear and size <= self.limit_bytes:
                break
            path.unlink(missing_ok=True)
            size -= stat.st_size
            removed += stat.st_size
        return removed
