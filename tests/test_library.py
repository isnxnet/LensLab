from __future__ import annotations

import json
import shutil
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image

from lenslab.analysis.pipeline import analyze_file
from lenslab.library.database import Database
from lenslab.library.models import LibraryFilter
from lenslab.library.scanner import discover, file_hash, import_paths
from lenslab.services.analysis_service import analyze_batch, analyze_photo


def test_database_persistence_and_organization(repository, imported):
    photo = imported
    repository.update([photo.id], rating=4, favorite=True, flag="accepted", tags="landscape, travel", notes="Private note")
    actual = repository.get(photo.id)
    assert (actual.rating, actual.favorite, actual.flag, actual.tags, actual.notes) == (4, True, "accepted", "landscape, travel", "Private note")
    from lenslab.library.repository import Repository
    reopened = Repository(repository.db.path)
    assert reopened.get(photo.id) == actual
    assert reopened.by_path(Path(photo.path)).id == photo.id
    assert repository.get(999) is None
    assert repository.by_path(Path(photo.path).with_name("unknown.jpg")) is None


@pytest.mark.parametrize("filters,expected", [
    (LibraryFilter(search="Test Camera"), 1), (LibraryFilter(search="landscape"), 1), (LibraryFilter(search="Private"), 1),
    (LibraryFilter(search="no-match"), 0), (LibraryFilter(min_rating=4), 1), (LibraryFilter(min_rating=5), 0),
    (LibraryFilter(favorite=True), 1), (LibraryFilter(flag="accepted"), 1), (LibraryFilter(flag="rejected"), 0),
    (LibraryFilter(camera="Test Camera"), 1), (LibraryFilter(lens="Test Lens"), 1), (LibraryFilter(file_type="jpg"), 1),
    (LibraryFilter(date_from="2025-06-14", date_to="2025-06-14"), 1), (LibraryFilter(date_from="2026-01-01"), 0),
    (LibraryFilter(iso_min=200, iso_max=800), 1), (LibraryFilter(focal_min=35, focal_max=70), 1), (LibraryFilter(iso_min=500), 0),
    (LibraryFilter(missing_only=True), 0), (LibraryFilter(issue="clipping"), 1),
])
def test_search_and_filters(repository, imported, filters, expected):
    repository.update([imported.id], rating=4, favorite=True, flag="accepted", tags="landscape", notes="Private note", issues="highlight clipping")
    assert len(repository.query(filters)) == expected


def test_search_escapes_sql_wildcards_and_injection(repository, imported):
    assert repository.query(LibraryFilter(search="%")) == []
    assert repository.query(LibraryFilter(search="' OR 1=1--")) == []
    repository.update([imported.id], notes="100% correct_test")
    assert len(repository.query(LibraryFilter(search="100%"))) == 1
    assert len(repository.query(LibraryFilter(search="correct_test"))) == 1
    with pytest.raises(ValueError):
        repository.query(sort="filename; DROP TABLE photos")


@pytest.mark.parametrize("sort", ["filename", "rating", "quality", "size", "captured", "camera", "iso", "resolution", "lens", "aperture", "shutter", "focal_length"])
def test_sort_columns(repository, imported, sort):
    assert repository.query(sort=sort, descending=True)[0].id == imported.id


@pytest.mark.parametrize("changes", [{}, {"invalid": "x"}, {"rating": 6}, {"rating": -1}, {"flag": "delete"}])
def test_invalid_library_updates(repository, imported, changes):
    with pytest.raises(ValueError):
        repository.update([imported.id], **changes)


def test_virtual_albums_membership_and_deletion(repository, imported):
    album = repository.create_album("Portfolio")
    assert album == repository.create_album("Portfolio")
    repository.album_members(album, [imported.id])
    repository.album_members(album, [imported.id])
    assert repository.albums() == [(album, "Portfolio", 1)]
    assert repository.query(LibraryFilter(album_id=album))[0].id == imported.id
    repository.album_members(album, [imported.id], remove=True)
    assert repository.query(LibraryFilter(album_id=album)) == []
    repository.delete_album(album)
    assert repository.albums() == []
    with pytest.raises(ValueError):
        repository.create_album("  ")


def test_recipe_presets_and_analysis_cache(repository, imported):
    assert repository.recipe(imported.id) == {}
    assert repository.latest_analysis(imported.id) is None
    repository.save_recipe(imported.id, {"exposure": 1.5})
    assert repository.recipe(imported.id)["exposure"] == 1.5
    repository.save_preset("Bright", {"exposure": 1})
    repository.save_preset("Bright", {"exposure": 2})
    assert repository.presets() == {"Bright": {"exposure": 2}}
    with pytest.raises(ValueError):
        repository.save_preset(" ", {})
    result = analyze_file(Path(imported.path))
    repository.save_analysis(imported.id, "key", result)
    assert repository.cached_analysis(imported.id, "key") == result
    assert repository.cached_analysis(imported.id, "wrong") is None
    assert repository.latest_analysis(imported.id) == result
    assert repository.get(imported.id).quality == result["quality"]["score"]
    repository.clear_analysis()
    assert repository.latest_analysis(imported.id) is None
    assert repository.get(imported.id).quality is None


def test_upsert_changed_file_invalidates_analysis_but_preserves_organization(repository, imported):
    repository.update([imported.id], rating=5)
    repository.save_analysis(imported.id, "key", analyze_file(Path(imported.path)))
    Image.new("RGB", (100, 80), "green").save(imported.path)
    from lenslab.core.metadata import extract_metadata
    photo_id = repository.upsert(Path(imported.path), extract_metadata(Path(imported.path)))
    assert photo_id == imported.id
    assert repository.get(photo_id).rating == 5
    assert repository.get(photo_id).width == 100
    assert repository.latest_analysis(photo_id) is None
    assert repository.get(photo_id).quality is None


def test_remove_references_cascades_without_deleting_original(repository, imported):
    album = repository.create_album("Test")
    repository.album_members(album, [imported.id])
    repository.save_recipe(imported.id, {"exposure": 1})
    repository.remove_references([imported.id])
    assert repository.query() == []
    assert Path(imported.path).exists()
    assert repository.albums()[0][2] == 0
    assert repository.recipe(imported.id) == {}


def test_scanner_recursive_incremental_and_errors(repository, photo_file, tmp_path, context):
    sub = tmp_path / "sub"
    sub.mkdir()
    Image.new("RGB", (100, 80), "blue").save(sub / "blue.png")
    (tmp_path / "bad.jpg").write_bytes(b"broken")
    (tmp_path / "ignored.txt").write_text("ignore")
    first = import_paths(repository, [tmp_path, photo_file], context)
    assert first["imported"] == 2 and len(first["errors"]) == 1
    assert len(repository.query()) == 2
    assert repository.roots() == [tmp_path.resolve()]
    second = import_paths(repository, [tmp_path], context)
    assert second["unchanged"] == 2
    assert len(list(discover([tmp_path], recursive=False))) == 2
    assert len(list(discover([tmp_path], recursive=True))) == 3


def test_missing_and_relocated_photo_preserves_annotations(repository, photo_file, imported, tmp_path, context):
    repository.update([imported.id], rating=5, notes="keep")
    target = tmp_path / "renamed.jpg"
    photo_file.rename(target)
    assert repository.refresh_missing() == 1
    assert repository.get(imported.id).missing
    result = import_paths(repository, [target], context)
    assert result["relocated"] == 1
    actual = repository.get(imported.id)
    assert actual.filename == "renamed.jpg" and actual.rating == 5 and actual.notes == "keep"
    assert not actual.missing
    assert repository.relocate_match(target, "") is None


def test_existing_duplicate_is_not_treated_as_moved(repository, photo_file, imported, tmp_path, context):
    target = tmp_path / "copy.jpg"
    shutil.copy2(photo_file, target)
    result = import_paths(repository, [target], context)
    assert result["relocated"] == 0
    assert len(repository.query()) == 2


def test_scanner_marks_returned_unchanged_file_present(repository, photo_file, imported, context):
    repository.update([imported.id], missing=True)
    result = import_paths(repository, [photo_file], context)
    assert result["unchanged"] == 1
    assert not repository.get(imported.id).missing


def test_analysis_service_cache_batch_errors(repository, imported, tmp_path, context, monkeypatch):
    options = {"max_size": 128}
    first = analyze_photo(repository, imported, options)
    monkeypatch.setattr("lenslab.services.analysis_service.analyze_file", lambda *a: (_ for _ in ()).throw(AssertionError("cache was bypassed")))
    assert analyze_photo(repository, imported, options) == first
    missing = replace(imported, id=999, path=str(tmp_path / "missing.jpg"))
    batch = analyze_batch(repository, [imported, missing], options, context)
    assert list(batch["results"]) == [imported.id]
    assert len(batch["errors"]) == 1


def test_newer_database_version_is_not_modified(tmp_path):
    path = tmp_path / "future.sqlite"
    db = sqlite3.connect(path)
    db.execute("PRAGMA user_version=99")
    db.close()
    with pytest.raises(ValueError, match="newer"):
        Database(path)


def test_unrelated_database_is_rejected_without_mutation(tmp_path):
    path = tmp_path / "another-app.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE private_records (value TEXT)")
        db.execute("INSERT INTO private_records VALUES ('preserve')")
    before = path.read_bytes()
    with pytest.raises(ValueError, match="not a LensLab"):
        Database(path)
    assert path.read_bytes() == before
