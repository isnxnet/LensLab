"""Stable-file polling for camera hot folders including nested directories."""
from pathlib import Path

from lenslab.library.scanner import discover, import_paths


class FolderMonitor:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.previous = None
        self.accepted = {}

    def poll(self, repo, ctx):
        if not self.folder.is_dir():
            raise ValueError("Watched folder is unavailable. Monitoring stopped.")
        current = {}
        for path in discover([self.folder], context=ctx):
            if path.name.startswith(".lenslab-"):
                continue
            try:
                stat = path.stat()
            except FileNotFoundError:
                continue
            current[path] = stat.st_size, stat.st_mtime_ns
        previous, self.previous = self.previous, current
        if previous is None:
            return None
        ready = [p for p, stamp in current.items() if stamp[0] and previous.get(p) == stamp
                 and self.accepted.get(p) != stamp]
        removed = [p for p in self.accepted if p not in current and p not in previous]
        if not ready and not removed:
            return None
        result = import_paths(repo, ready, ctx)
        for p in removed:
            self.accepted.pop(p, None)
        for p in ready:
            if not any(e.startswith(p.name + ":") for e in result["errors"]):
                self.accepted[p] = current[p]
        return result
