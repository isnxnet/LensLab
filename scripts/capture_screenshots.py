"""Capture actual Qt widgets using deterministic, explicitly synthetic test targets.

Run from the repository: .venv/Scripts/python scripts/capture_screenshots.py
No photographs are downloaded or fabricated as user library contents.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["LENSLAB_HOME"] = str(ROOT / ".runtime" / "screenshots")

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from lenslab.config import Settings
from lenslab.core.workers import TaskContext
from lenslab.library.repository import Repository
from lenslab.library.scanner import import_paths
from lenslab.services.analysis_service import analyze_batch
from lenslab.ui.main_window import MainWindow
from lenslab.ui.themes import apply_theme


def make_targets(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    width, height = 1800, 1200
    yy, xx = np.mgrid[:height, :width]
    t = yy / height
    top, horizon = np.array([30, 60, 108]), np.array([238, 164, 117])
    rgb = (top[None, None, :] * (1 - t[..., None]) + horizon[None, None, :] * t[..., None]).astype(np.uint8)
    image = Image.fromarray(rgb)
    draw = ImageDraw.Draw(image)
    draw.ellipse((1270, 340, 1430, 500), fill=(251, 220, 159))
    draw.polygon([(0, 790), (300, 530), (520, 740), (840, 310), (1120, 720), (1420, 520), (1800, 800), (1800, 1200), (0, 1200)], fill=(61, 86, 111))
    draw.polygon([(520, 740), (840, 310), (1000, 570), (873, 521), (826, 420), (743, 561)], fill=(197, 205, 204))
    draw.polygon([(0, 960), (320, 720), (600, 980), (1020, 680), (1420, 1010), (1800, 790), (1800, 1200), (0, 1200)], fill=(31, 58, 74))
    draw.polygon([(0, 1120), (440, 960), (820, 1120), (1250, 900), (1800, 1100), (1800, 1200), (0, 1200)], fill=(18, 36, 48))
    for i in range(30):
        x = 40 + i * 58
        y = 1040 + int(35 * np.sin(i))
        draw.polygon([(x, y - 65), (x - 16, y), (x + 16, y)], fill=(12, 28, 35))
    draw.text((45, 40), "SYNTHETIC LANDSCAPE / CONTROLLED TEST TARGET", fill=(203, 219, 236), font=ImageFont.truetype("segoeui.ttf", 24))
    for index, (name, aperture, iso) in enumerate((("Mountain-study", 5.6, 100), ("Soft-focus-study", 2.8, 100), ("Noise-study", 8.0, 3200), ("Exposure-study", 11.0, 400))):
        values = np.array(image)
        if index == 1:
            values = cv2.GaussianBlur(values, (0, 0), 4)
        elif index == 2:
            values = np.clip(values.astype(float) + np.random.default_rng(7).normal(0, 12, values.shape), 0, 255).astype(np.uint8)
        elif index == 3:
            values = np.clip(values.astype(float) * 1.6, 0, 255).astype(np.uint8)
        exif = Image.Exif()
        exif[271], exif[272] = "LensLab", "Synthetic test camera"
        exif[34665] = {36867: f"2026:01:15 08:32:0{index}", 34855: iso, 33437: aperture, 33434: 1 / 250, 37386: 35.0, 42036: "Controlled target · 35 mm"}
        Image.fromarray(values).save(folder / f"{index + 1:02d}-{name}.jpg", quality=95, exif=exif)


def wait_until(app, predicate, timeout=20000):
    loop = QEventLoop()
    timer = QTimer()
    timer.timeout.connect(lambda: loop.quit() if predicate() else None)
    timer.start(30)
    QTimer.singleShot(timeout, loop.quit)
    loop.exec()
    timer.stop()
    if not predicate():
        raise RuntimeError("Screenshot operation did not settle.")


def main():
    folder = ROOT / ".runtime" / "synthetic-targets"
    make_targets(folder)
    repo = Repository(ROOT / ".runtime" / "screenshots" / "screenshot-library.sqlite")
    import_paths(repo, [folder], TaskContext())
    analyze_batch(repo, repo.query(), Settings().analysis_options(), TaskContext())
    for index, photo in enumerate(repo.query()):
        repo.update([photo.id], rating=5 - index, favorite=index == 0)
    app = QApplication([])
    apply_theme(app)
    window = MainWindow(Settings(), repo.db.path)
    window.resize(1600, 1000)
    window.show()
    wait_until(app, lambda: window.model.rowCount() == 4 and not window.tasks.workers and not window.thumbnails.workers)
    window.library_view.select_row(0)
    wait_until(app, lambda: not window.tasks.workers and not window.thumbnails.workers)
    target = ROOT / "docs" / "screenshots"
    target.mkdir(parents=True, exist_ok=True)
    window.grab().save(str(target / "library.png"))
    window.nav.setCurrentIndex(1)
    wait_until(app, lambda: not window.tasks.workers and not window.thumbnails.workers)
    window.grab().save(str(target / "analysis.png"))
    window.nav.setCurrentIndex(3)
    wait_until(app, lambda: not window.tasks.workers and not window.thumbnails.workers)
    window.grab().save(str(target / "editing.png"))
    window.close()
    print("Captured actual native Qt screenshots with labeled synthetic imagery.")


if __name__ == "__main__":
    main()
