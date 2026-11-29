from __future__ import annotations

import csv
import io
import json
import shutil
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from lenslab.analysis.pipeline import analyze_file
from lenslab.core.image_loader import load_image
from lenslab.core.metadata import extract_metadata
from lenslab.core.workers import Cancelled
from lenslab.editing.adjustments import Adjustments, apply_adjustments
from lenslab.editing.history import EditHistory
from lenslab.services.batch_processing import apply_renames, contact_sheet, move_to_review, rename_preview
from lenslab.services.duplicate_detection import BKTree, burst_groups, duplicate_groups, rank_group
from lenslab.services.export import ExportOptions, add_watermark, export_batch, export_image
from lenslab.services.reports import export_analysis, export_report, flatten_analysis, histogram_image, report_html
from lenslab.services.statistics import export_statistics, library_statistics


def test_default_edit_is_identity_and_source_is_immutable(checkerboard):
    before = checkerboard.copy()
    assert np.array_equal(apply_adjustments(checkerboard, Adjustments()), checkerboard)
    assert np.array_equal(checkerboard, before)
    assert Adjustments.from_dict({"exposure": 1, "unknown": 9}).exposure == 1


@pytest.mark.parametrize("parameter,value", [("exposure", 1), ("brightness", 20), ("shadows", 50), ("highlights", 50), ("gamma", 1.8)])
def test_positive_tonal_adjustments_increase_brightness(parameter, value):
    rgb = np.full((80, 120, 3), 90, np.uint8)
    output = apply_adjustments(rgb, Adjustments(**{parameter: value}))
    assert output.mean() > rgb.mean()


def test_exposure_operates_in_linearized_srgb():
    rgb = np.full((20, 20, 3), 64, np.uint8)
    output = apply_adjustments(rgb, Adjustments(exposure=1))
    code = 64 / 255
    linear = ((code + 0.055) / 1.055) ** 2.4 * 2
    expected = round((1.055 * linear ** (1 / 2.4) - 0.055) * 255)
    assert output[0, 0, 0] == expected


def test_saturation_temperature_tint_and_grayscale():
    rgb = np.full((40, 40, 3), [160, 110, 70], np.uint8)
    desaturated = apply_adjustments(rgb, Adjustments(saturation=-100))
    assert np.array_equal(desaturated[..., 0], desaturated[..., 1])
    grayscale = apply_adjustments(rgb, Adjustments(grayscale=True))
    assert np.array_equal(grayscale[..., 1], grayscale[..., 2])
    warm = apply_adjustments(rgb, Adjustments(temperature=80, tint=50))
    assert warm[0, 0, 0] > rgb[0, 0, 0] and warm[0, 0, 2] < rgb[0, 0, 2]
    assert warm[0, 0, 1] > rgb[0, 0, 1]
    vivid = apply_adjustments(rgb, Adjustments(vibrance=50))
    assert vivid[0, 0].max() - vivid[0, 0].min() > rgb[0, 0].max() - rgb[0, 0].min()


def test_contrast_sharpening_and_noise_smoothing(checkerboard, rng):
    contrasted = apply_adjustments(checkerboard, Adjustments(contrast=30))
    assert contrasted.std() > checkerboard.std()
    blurred = cv2.GaussianBlur(checkerboard, (0, 0), 2)
    sharpened = apply_adjustments(blurred, Adjustments(sharpness=60))
    from lenslab.analysis.sharpness import analyze_sharpness
    assert analyze_sharpness(sharpened)["laplacian"] > analyze_sharpness(blurred)["laplacian"]
    noisy = np.clip(128 + rng.normal(0, 8, (100, 100, 3)), 0, 255).astype(np.uint8)
    smoothed = apply_adjustments(noisy, Adjustments(luminance_nr=100, color_nr=100))
    assert smoothed.std() < noisy.std()


def test_crop_rotate_flip_dimensions_and_pixels():
    rgb = np.arange(10 * 20 * 3, dtype=np.uint8).reshape((10, 20, 3))
    crop = apply_adjustments(rgb, Adjustments(crop=(0.25, 0.2, 0.75, 0.8)))
    assert np.array_equal(crop, rgb[2:8, 5:15])
    assert np.array_equal(apply_adjustments(rgb, Adjustments(rotation=90)), np.rot90(rgb, -1))
    assert np.array_equal(apply_adjustments(rgb, Adjustments(flip_h=True, flip_v=True)), rgb[::-1, ::-1])
    angled = apply_adjustments(rgb, Adjustments(rotation=35))
    assert angled.shape[0] > rgb.shape[0]
    assert angled.flags.c_contiguous


@pytest.mark.parametrize("adjustments", [Adjustments(gamma=0), Adjustments(exposure=6), Adjustments(crop=(0.8, 0, 0.2, 1)), Adjustments(crop=(0, 0, 2, 1))])
def test_invalid_edits_rejected(checkerboard, adjustments):
    with pytest.raises(ValueError):
        apply_adjustments(checkerboard, adjustments)


def test_edit_history_undo_redo_branching_and_limit():
    history = EditHistory({"exposure": 0}, limit=3)
    for i in range(1, 5):
        history.push({"exposure": i})
    assert len(history.states) == 3
    assert history.undo()["exposure"] == 3
    assert history.redo()["exposure"] == 4
    history.undo()
    history.push({"exposure": 8})
    assert history.redo()["exposure"] == 8
    history.push(history.current)
    assert len(history.states) == 3
    state = history.current
    state["exposure"] = 999
    assert history.current["exposure"] == 8


@pytest.mark.parametrize("fmt,suffix", [("JPEG", ".jpg"), ("PNG", ".png"), ("TIFF", ".tiff"), ("WEBP", ".webp")])
def test_export_formats_full_resolution_recipe_and_source_safety(photo_file, tmp_path, fmt, suffix):
    before = photo_file.read_bytes()
    target = tmp_path / ("exported" + suffix)
    export_image(photo_file, target, ExportOptions(format=fmt), {"rotation": 90, "crop": (0, 0, 1, 0.5)})
    with Image.open(target) as output:
        assert output.size == (128, 256)
        assert output.info.get("icc_profile")
        assert not output.getexif().get(272)
    assert photo_file.read_bytes() == before
    with pytest.raises(FileExistsError):
        export_image(photo_file, target, ExportOptions(format=fmt))
    with pytest.raises(ValueError, match="original"):
        export_image(photo_file, photo_file, ExportOptions())


@pytest.mark.parametrize("mode,value,expected", [("Original", 100, (256, 256)), ("Width", 120, (120, 120)), ("Height", 100, (100, 100)), ("Maximum dimension", 80, (80, 80)), ("Percentage", 50, (128, 128))])
def test_export_resize_modes(photo_file, tmp_path, mode, value, expected):
    path = tmp_path / "result.png"
    export_image(photo_file, path, ExportOptions(format="PNG", resize_mode=mode, resize_value=value))
    with Image.open(path) as image:
        assert image.size == expected


def test_export_huge_resize_is_rejected(photo_file, tmp_path):
    with pytest.raises(ValueError, match="megapixels"):
        export_image(photo_file, tmp_path / "big.png", ExportOptions(resize_mode="Width", resize_value=20000))


def test_metadata_gps_policy_and_selected_removal(photo_file, tmp_path):
    with Image.open(photo_file) as original:
        exif = original.getexif()
        image = original.copy()
    exif[274] = 6
    exif[315] = "Private artist"
    exif[34853] = {1: "N", 2: (53.0, 30.0, 0.0), 3: "W", 4: (113.0, 30.0, 0.0)}
    image.save(photo_file, exif=exif)
    public = tmp_path / "public.jpg"
    export_image(photo_file, public, ExportOptions(metadata="Preserve except GPS", remove_fields=("Artist", "LensModel")))
    meta = extract_metadata(public)
    assert meta["camera"] == "Test Camera"
    assert "gps" not in meta
    assert meta["exif"].get("Artist") is None
    assert "lens" not in meta
    assert "orientation" not in meta
    private = tmp_path / "private.jpg"
    export_image(photo_file, private, ExportOptions(metadata="Preserve including GPS"))
    assert extract_metadata(private)["gps"] == pytest.approx([53.5, -113.5])


@pytest.mark.parametrize("options", [ExportOptions(format="BMP"), ExportOptions(quality=0), ExportOptions(resize_value=0), ExportOptions(resize_mode="other"), ExportOptions(metadata="other"), ExportOptions(watermark_opacity=101), ExportOptions(watermark_size=0)])
def test_invalid_export_options(options):
    with pytest.raises(ValueError):
        options.validate()


def test_watermarks_text_and_image_are_visible(tmp_path):
    image = Image.new("RGB", (400, 300), "black")
    options = ExportOptions(watermark="LensLab", watermark_size=10, watermark_opacity=100)
    output = add_watermark(image, options)
    assert np.asarray(output).sum() > 0
    assert np.asarray(image).sum() == 0
    mark = tmp_path / "mark.png"
    Image.new("RGBA", (30, 20), (255, 0, 0, 255)).save(mark)
    options = ExportOptions(watermark_image=str(mark), watermark_position="Center", watermark_opacity=50)
    output = add_watermark(image, options)
    assert 100 < output.getpixel((200, 150))[0] < 200
    assert add_watermark(image, ExportOptions()) is image


def test_batch_export_handles_collisions_errors_and_cancellation(repository, imported, tmp_path, context):
    repository.save_recipe(imported.id, {"brightness": 20})
    destination = tmp_path / "exports"
    missing = replace(imported, id=999, path=str(tmp_path / "missing.jpg"), filename="missing.jpg")
    result = export_batch(repository, [imported, imported, missing], destination, ExportOptions(), context)
    assert len(result["outputs"]) == 2 and len(result["errors"]) == 1
    assert result["outputs"][0] != result["outputs"][1]
    context.cancelled.set()
    with pytest.raises(Cancelled):
        export_batch(repository, [imported], destination, ExportOptions(), context)
    assert len(list(destination.glob("*.jpg"))) == 2


def test_rename_preview_apply_and_collision_safety(repository, imported, tmp_path, context):
    before = Path(imported.path).read_bytes()
    pattern = "{date}_{camera}_{seq:04d}_{name}"
    entries = rename_preview([imported], pattern)
    assert entries[0].target.name.startswith("2025-06-14_Test Camera_0001_")
    outputs = apply_renames(repository, entries, context)
    assert len(outputs) == 1 and not Path(imported.path).exists()
    actual = repository.get(imported.id)
    assert actual.path == str(entries[0].target.resolve())
    assert Path(actual.path).read_bytes() == before
    no_change = rename_preview([actual], "{name}")
    assert apply_renames(repository, no_change, context) == []
    collision = rename_preview([actual], "collision")
    collision[0].target.write_text("external file")
    with pytest.raises(FileExistsError):
        apply_renames(repository, collision, context)
    assert collision[0].target.read_text() == "external file"
    with pytest.raises(ValueError):
        rename_preview([actual], "{unknown}")


def test_rename_rolls_back_when_database_update_fails(repository, imported, context, monkeypatch):
    entries = rename_preview([imported], "changed")
    monkeypatch.setattr(repository, "update", lambda *a, **k: (_ for _ in ()).throw(OSError("database is full")))
    with pytest.raises(OSError):
        apply_renames(repository, entries, context)
    assert Path(imported.path).exists() and not entries[0].target.exists()


def test_move_to_review_verifies_and_updates_reference(repository, imported, tmp_path, context):
    before = Path(imported.path).read_bytes()
    review = tmp_path / "review"
    review.mkdir()
    (review / imported.filename).write_bytes(b"existing unrelated file")
    outputs = move_to_review(repository, [imported], review, context)
    assert len(outputs) == 1
    assert Path(outputs[0]).name == "photograph_1.jpg"
    assert Path(outputs[0]).read_bytes() == before
    assert not Path(imported.path).exists()
    assert repository.get(imported.id).path == str(Path(outputs[0]).resolve())
    assert (review / imported.filename).read_bytes() == b"existing unrelated file"


def test_failed_move_preserves_original_and_removes_partial(repository, imported, tmp_path, context, monkeypatch):
    import lenslab.library.scanner as scanner
    before = Path(imported.path).read_bytes()
    monkeypatch.setattr(scanner, "file_hash", lambda path, context: "source" if path == Path(imported.path) else "different")
    review = tmp_path / "review"
    with pytest.raises(OSError, match="verification"):
        move_to_review(repository, [imported], review, context)
    assert Path(imported.path).read_bytes() == before
    assert list(review.iterdir()) == []


@pytest.mark.parametrize("suffix", [".png", ".jpg", ".pdf"])
def test_contact_sheets_multiple_pages(imported, tmp_path, context, suffix):
    target = tmp_path / ("contact" + suffix)
    paths = contact_sheet([imported] * 3, target, context, columns=1, rows=2, cell_width=150, title="A real test sheet")
    assert len(paths) == (1 if suffix == ".pdf" else 2)
    assert all(p.exists() and p.stat().st_size > 100 for p in paths)
    if suffix == ".pdf":
        assert target.read_bytes().startswith(b"%PDF")


def test_contact_sheet_invalid_or_source_target(imported, tmp_path, context):
    with pytest.raises(ValueError):
        contact_sheet([], tmp_path / "sheet.png", context)
    with pytest.raises(ValueError, match="original"):
        contact_sheet([imported], Path(imported.path), context)


def test_exact_and_perceptual_duplicates_use_real_hashes(repository, imported, tmp_path, context):
    duplicate_path = tmp_path / "copy.jpg"
    shutil.copy2(imported.path, duplicate_path)
    duplicate_id = repository.upsert(duplicate_path, extract_metadata(duplicate_path), imported.sha256, imported.phash)
    photos = repository.query()
    exact = duplicate_groups(photos, exact=True, context=context)
    near = duplicate_groups(photos, threshold=0, context=context)
    assert {p.id for p in exact[0]} == {imported.id, duplicate_id}
    assert {p.id for p in near[0]} == {imported.id, duplicate_id}
    missing = replace(photos[1], missing=True)
    assert duplicate_groups([photos[0], missing], exact=True) == []
    assert duplicate_groups([photos[0], missing], threshold=0) == []
    with pytest.raises(ValueError):
        duplicate_groups(photos, threshold=65)


def test_bk_tree_radius_matches_bruteforce(rng):
    values = [int(v) for v in rng.integers(0, 2**63, 300, dtype=np.int64)]
    values.extend([values[0], values[0] ^ 3, values[0] ^ 15])
    tree = BKTree()
    assert tree.query(0, 2) == []
    for index, value in enumerate(values):
        tree.add(value, index)
    actual = sorted(tree.query(values[0], 4))
    expected = [(i, (value ^ values[0]).bit_count()) for i, value in enumerate(values) if (value ^ values[0]).bit_count() <= 4]
    assert actual == expected


def test_burst_grouping_requires_time_and_similarity(imported):
    def photo(index, second, phash):
        return replace(imported, id=index, phash=phash, metadata={"captured": f"2025:01:01 12:00:{second:02d}"})
    photos = [photo(1, 1, "0000000000000000"), photo(2, 2, "0000000000000001"), photo(3, 15, "FFFFFFFFFFFFFFFF"), photo(4, 16, "FFFFFFFFFFFFFFFE"), replace(imported, id=5, metadata={})]
    groups = burst_groups(photos)
    assert [[p.id for p in group] for group in groups] == [[1, 2], [3, 4]]
    assert rank_group([replace(imported, id=1, quality=None), replace(imported, id=2, quality=95)])[0].id == 2


def test_statistics_are_real_and_filtered_by_caller(repository, imported, tmp_path):
    analysis = analyze_file(Path(imported.path))
    photo = replace(imported, rating=4, quality=73)
    statistics = library_statistics([photo], {photo.id: analysis})
    assert statistics["total"] == 1 and statistics["bytes"] == imported.size
    assert statistics["counts"]["Camera"] == {"Test Camera": 1}
    assert statistics["counts"]["Capture month"] == {"2025-06": 1}
    assert statistics["counts"]["Capture hour"] == {"09": 1}
    assert statistics["sharpness_by_aperture"]["5.6"] == analysis["sharpness"]["laplacian"]
    assert statistics["noise_by_iso"] == {}
    assert statistics["largest"][0][2] == imported.path
    target = tmp_path / "stats.csv"
    export_statistics(statistics, target)
    assert "Test Camera" in target.read_text()
    assert library_statistics([])["total"] == 0
    synthetic = replace(photo, width=100, height=200, metadata={"iso": 800})
    valid_analysis = {**analysis, "noise": {**analysis["noise"], "luminance_sigma": 3}}
    stats = library_statistics([synthetic], {synthetic.id: valid_analysis})
    assert stats["counts"]["Orientation"] == {"Portrait": 1}
    assert stats["noise_by_iso"] == {"800": 3}


def test_reports_escape_text_and_include_real_measurements(photo_file, tmp_path):
    analysis = analyze_file(photo_file)
    flattened = flatten_analysis(analysis)
    assert flattened["exposure.mean"] == analysis["exposure"]["mean"]
    report = report_html(photo_file, analysis, '<script>alert("x")</script>')
    assert "<script>" not in report
    assert "&lt;script&gt;" in report
    assert "data:image/png;base64," in report
    assert "not sensor dynamic range" in report or "not sensor" in report
    assert histogram_image(analysis).size == (720, 180)
    for suffix in (".html", ".pdf"):
        target = tmp_path / ("report" + suffix)
        export_report(photo_file, analysis, target, "Scientific notes " * 100)
        assert target.stat().st_size > 1000
        if suffix == ".pdf":
            assert target.read_bytes().startswith(b"%PDF")
    with pytest.raises(ValueError):
        export_report(photo_file, analysis, tmp_path / "report.bin")


@pytest.mark.parametrize("suffix", [".json", ".csv"])
def test_analysis_export_contains_actual_results(photo_file, tmp_path, suffix):
    analysis = analyze_file(photo_file)
    target = tmp_path / ("analysis" + suffix)
    export_analysis([analysis], target)
    if suffix == ".json":
        assert json.loads(target.read_text())[0]["sharpness"]["laplacian"] == analysis["sharpness"]["laplacian"]
    else:
        row = list(csv.DictReader(io.StringIO(target.read_text())))[0]
        assert float(row["sharpness.laplacian"]) == analysis["sharpness"]["laplacian"]


def test_non_photo_output_formats_cannot_overwrite_original(photo_file):
    original = photo_file.read_bytes()
    with pytest.raises(ValueError, match="JSON or CSV"):
        export_analysis([], photo_file)
    with pytest.raises(ValueError, match="CSV"):
        export_statistics({}, photo_file)
    assert photo_file.read_bytes() == original
