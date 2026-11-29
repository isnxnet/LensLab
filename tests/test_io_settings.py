from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageCms

from lenslab.config import Settings, cache_dir, data_dir
from lenslab.core.cache import ThumbnailCache
from lenslab.core.files import atomic_output, atomic_write, ensure_not_source, safe_name, unique_path
from lenslab.core.image_loader import load_image, to_rgb
from lenslab.core.metadata import _plain, export_metadata, extract_metadata, human_value
from lenslab.core.raw_decoder import decode_raw


@pytest.mark.parametrize("suffix,mode", [(".jpg", "RGB"), (".png", "RGBA"), (".tiff", "RGB"), (".bmp", "RGB"), (".webp", "RGB"), (".png", "L")])
def test_supported_image_loading(tmp_path, suffix, mode):
    path = tmp_path / ("sample" + suffix)
    Image.new(mode, (300, 200), 128).save(path)
    loaded = load_image(path, 100)
    assert loaded.rgb.shape == (67, 100, 3)
    assert loaded.original_size == (300, 200)
    assert loaded.metadata["width"] == 300
    assert loaded.rgb.dtype == np.uint8


def test_exif_orientation_applied_once(tmp_path):
    path = tmp_path / "oriented.jpg"
    image = Image.new("RGB", (120, 80), "red")
    exif = Image.Exif()
    exif[274] = 6
    image.save(path, exif=exif)
    loaded = load_image(path)
    assert loaded.original_size == (80, 120)
    assert loaded.rgb.shape[:2] == (120, 80)
    assert (loaded.metadata["width"], loaded.metadata["height"]) == (80, 120)


def test_exif_metadata_values(photo_file):
    meta = extract_metadata(photo_file)
    assert meta["camera"] == "Test Camera"
    assert meta["lens"] == "Test Lens"
    assert meta["iso"] == 400
    assert meta["aperture"] == pytest.approx(5.6)
    assert meta["shutter"] == pytest.approx(0.004)
    assert meta["captured"] == "2025:06:14 09:15:22"
    assert human_value("shutter", meta["shutter"]) == "1/250 s"
    assert "gps" not in meta


def test_gps_metadata(tmp_path):
    path = tmp_path / "gps.jpg"
    exif = Image.Exif()
    exif[34853] = {1: "N", 2: (53.0, 30.0, 0.0), 3: "W", 4: (113.0, 30.0, 0.0)}
    Image.new("RGB", (64, 64)).save(path, exif=exif)
    assert extract_metadata(path)["gps"] == pytest.approx([53.5, -113.5])


def test_alpha_and_high_bit_depth():
    rgba = Image.new("RGBA", (5, 5), (255, 0, 0, 0))
    assert np.asarray(to_rgb(rgba))[0, 0].tolist() == [128, 128, 128]
    high = Image.fromarray(np.array([[0, 65535]], np.uint16))
    assert np.array_equal(np.asarray(to_rgb(high))[0], [[0, 0, 0], [255, 255, 255]])
    floating = Image.fromarray(np.array([[12.0]], np.float32))
    assert np.asarray(to_rgb(floating))[0, 0, 0] == 12


def test_icc_profile_conversion():
    image = Image.new("RGB", (10, 10), (40, 70, 90))
    image.info["icc_profile"] = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    assert to_rgb(image).getpixel((0, 0)) == (40, 70, 90)
    image.info["icc_profile"] = b"invalid"
    assert to_rgb(image).mode == "RGB"


def test_load_errors(tmp_path):
    with pytest.raises(ValueError, match="Unsupported"):
        load_image(tmp_path / "test.xyz")
    with pytest.raises(FileNotFoundError):
        load_image(tmp_path / "missing.jpg")
    path = tmp_path / "broken.jpg"
    path.write_text("invalid")
    with pytest.raises(ValueError, match="Cannot read"):
        load_image(path)
    assert "width" not in extract_metadata(path)
    Image.new("RGB", (10, 10)).save(path)
    with pytest.raises(ValueError):
        load_image(path, -1)


def test_invalid_raw_reports_readable_error(tmp_path):
    path = tmp_path / "bad.nef"
    path.write_bytes(b"not a RAW")
    with pytest.raises(ValueError, match="Cannot decode"):
        decode_raw(path)


@pytest.mark.parametrize("key,value,expected", [("anything", None, "Unavailable"), ("shutter", 2.0, "2 s"), ("shutter", "unknown", "unknown"), ("aperture", 5.6, "f/5.6"), ("focal_length", 50, "50 mm"), ("file_size", 1048576, "1.00 MB"), ("color_space", 1, "sRGB"), ("white_balance", 0, "Auto"), ("gps", [1, 2], "[1, 2]")])
def test_human_readable_metadata(key, value, expected):
    assert human_value(key, value) == expected


@pytest.mark.parametrize("suffix", [".json", ".csv", ".txt"])
def test_metadata_export(tmp_path, photo_file, suffix):
    target = tmp_path / ("metadata" + suffix)
    export_metadata([extract_metadata(photo_file)], target)
    assert "Test Camera" in target.read_text(encoding="utf-8")
    if suffix == ".json":
        assert json.loads(target.read_text())[0]["iso"] == 400


def test_plain_metadata_and_invalid_export(tmp_path):
    assert _plain(b"abc\0") == "abc"
    assert _plain(b"x" * 600) == "<600 bytes>"
    assert _plain({1: (2, 3)}) == {"1": [2, 3]}
    assert isinstance(_plain(object()), str)
    with pytest.raises(ValueError):
        export_metadata([], tmp_path / "out.bin")


def test_atomic_output_refuses_collision_and_cleans_partial(tmp_path):
    target = tmp_path / "out.txt"
    atomic_write(target, b"original", overwrite=False)
    with pytest.raises(FileExistsError):
        atomic_write(target, b"changed", overwrite=False)
    assert target.read_bytes() == b"original"
    def fail(path):
        path.write_text("partial")
        raise OSError("disk full")
    with pytest.raises(OSError):
        atomic_output(target, fail)
    assert target.read_bytes() == b"original"
    assert list(tmp_path.glob(".lenslab-*")) == []
    atomic_write(target, b"new")
    assert target.read_bytes() == b"new"


def test_names_collisions_and_source_guard(tmp_path, photo_file, monkeypatch):
    assert safe_name('bad<>:"/\\|?*name') == "bad_________name"
    assert safe_name("CON") == "photo_CON"
    assert safe_name("..") == "photo_"
    assert unique_path(photo_file) == photo_file.with_name("photograph_1.jpg")
    reserved = {tmp_path / "name.jpg"}
    assert unique_path(tmp_path / "name.jpg", reserved).name == "name_1.jpg"
    with pytest.raises(ValueError):
        ensure_not_source(photo_file, photo_file)
    linked = tmp_path / "link.jpg"
    linked.write_bytes(photo_file.read_bytes())
    monkeypatch.setattr("os.path.samefile", lambda a, b: True)
    with pytest.raises(ValueError):
        ensure_not_source(photo_file, linked)


def test_thumbnail_cache_invalidation_and_pruning(tmp_path, photo_file):
    cache = ThumbnailCache(tmp_path / "cache", 16)
    first = cache.get(photo_file, 80)
    assert first.exists()
    assert cache.get(photo_file, 80) == first
    Image.new("RGB", (20, 20), "blue").save(photo_file)
    second = cache.get(photo_file, 80)
    assert second != first
    assert cache.usage() > 0
    assert cache.prune() == 0
    unrelated = cache.root / "original-photograph.jpg"
    unrelated.write_bytes(b"preserve unrelated file")
    assert cache.prune(clear=True) > 0
    assert cache.usage() == len(b"preserve unrelated file")
    assert unrelated.read_bytes() == b"preserve unrelated file"
    assert photo_file.exists()


def test_settings_roundtrip_and_directories(tmp_path):
    settings = Settings(theme="light", quality_weights={"noise": 5})
    path = tmp_path / "settings.json"
    settings.save(path)
    assert Settings.load(path) == settings
    assert data_dir().is_dir() and cache_dir().is_dir()
    path.write_text('{"unknown": 4, "theme": "dark"}')
    assert Settings.load(path).theme == "dark"
    path.write_text('{broken')
    assert Settings.load(path) == Settings()


@pytest.mark.parametrize("changes", [{"theme": "bad"}, {"accent": "blue"}, {"accent": "#zzzzzz"}, {"analysis_size": 0}, {"shadow_threshold": 254, "highlight_threshold": 2}, {"noise_confidence": 2}, {"quality_weights": {"noise": -1}}])
def test_invalid_settings_fall_back(tmp_path, changes):
    settings = Settings(**changes)
    with pytest.raises(ValueError):
        settings.validate()
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(changes))
    assert Settings.load(path) == Settings()
