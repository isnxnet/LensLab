from __future__ import annotations

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from lenslab.core.image_loader import load_image
from lenslab.library.repository import Repository
from lenslab.library.scanner import file_hash


@pytest.fixture
def rng():
    return np.random.default_rng(42)


@pytest.fixture
def checkerboard():
    yy, xx = np.indices((256, 256))
    gray = (((xx // 12 + yy // 12) % 2) * 180 + 35).astype(np.uint8)
    return np.repeat(gray[..., None], 3, axis=2)


@pytest.fixture
def photo_file(tmp_path, checkerboard):
    path = tmp_path / "photograph.jpg"
    exif = Image.Exif()
    exif[271] = "LensLab Test"
    exif[272] = "Test Camera"
    exif[34665] = {36867: "2025:06:14 09:15:22", 34855: 400, 33437: 5.6, 33434: 1 / 250, 37386: 50.0, 42036: "Test Lens"}
    Image.fromarray(checkerboard).save(path, quality=96, exif=exif)
    return path


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "library.sqlite")


@pytest.fixture
def imported(repository, photo_file):
    import imagehash
    loaded = load_image(photo_file)
    photo_id = repository.upsert(photo_file, loaded.metadata, file_hash(photo_file), str(imagehash.phash(Image.fromarray(loaded.rgb))))
    return repository.get(photo_id)


@pytest.fixture
def context():
    from lenslab.core.workers import TaskContext
    return TaskContext()


@pytest.fixture(autouse=True)
def isolate_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("LENSLAB_HOME", str(tmp_path / "app-data"))
