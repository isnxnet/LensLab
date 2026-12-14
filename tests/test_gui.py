from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtGui import QImage

from lenslab.config import Settings
from lenslab.core.workers import TaskManager
from lenslab.ui.main_window import MainWindow
from lenslab.ui.themes import apply_theme
from lenslab.ui.widgets.viewer import ImageViewer, array_to_image


def settle(qtbot, window, timeout=15000):
    qtbot.waitUntil(lambda: not window.tasks.workers and not window.thumbnails.workers, timeout=timeout)


@pytest.fixture
def window(qtbot, repository, imported, monkeypatch, qapp):
    errors = []
    monkeypatch.setattr(MainWindow, "show_error", lambda self, text: errors.append(text))
    apply_theme(qapp)
    window = MainWindow(Settings(), repository.db.path)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitUntil(lambda: window.model.rowCount() == 1, timeout=10000)
    settle(qtbot, window)
    window.library_view.select_row(0)
    settle(qtbot, window)
    window.test_errors = errors
    yield window
    window.tasks.cancel_all()
    window.thumbnails.cancel_all()
    settle(qtbot, window)
    window.close()
    assert errors == []


def test_native_window_and_all_workspaces(qtbot, window):
    assert window.nav.count() == 11
    assert window.inspector.metadata["camera"] == "Test Camera"
    for index in range(window.nav.count()):
        window.nav.setCurrentIndex(index)
        settle(qtbot, window)
        assert window.pages.currentIndex() == index
    assert window.statistics_view.statistics["total"] == 1
    assert window.current_analysis is not None


def test_laboratory_session_cycle(qtbot, window, tmp_path, monkeypatch):
    import cv2
    for index in (5, 6, 7):
        window.nav.setCurrentIndex(index)
        lab = window.pages.currentWidget()
        if index == 5:
            lab.test.setCurrentIndex(1)
            lab.set_roi((.05,.05,.95,.95))
        if index == 6:
            entries = []
            for i in range(4):
                path = tmp_path/f"linear{i}.png"
                a = np.full((64,64), 256+100*(i//2)+i, np.uint16)
                cv2.imwrite(str(path),a)
                entries.append(dict(path=str(path), seconds=1, role="dark" if i<2 else "flat"))
            lab.channel.setCurrentText("Mono")
            lab.set_inputs(entries)
            monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getDouble", lambda *a: (.005, True))
            lab.files.selectAll()
            lab.set_level()
            assert all(float(frame["seconds"])==.005 for frame in lab.inputs)
        lab.name.setText("run one")
        lab.start()
        settle(qtbot, window)
        assert lab.record["name"]=="run one"
        assert lab.metrics.rowCount() and lab.chart.selector.count()
        lab.notes.setPlainText("independent repeats")
        lab.save_notes()
        key = lab.key
        lab.reset()
        lab.reset(key)
        settle(qtbot, window)
        assert lab.notes.toPlainText()=="independent repeats"
        for i in range(lab.chart.selector.count()):
            lab.chart.selector.setCurrentIndex(i)
        lab.start()
        settle(qtbot, window)
        assert lab.key != key
    window.nav.setCurrentIndex(4)
    settle(qtbot,window)
    window.studio.plot.selector.setCurrentIndex(1)
    assert window.studio.plot.selector.currentText()=="Vectorscope"


def test_library_selection_rating_flags_and_search(qtbot, window):
    photo_id = window.current.id
    window.update_organization({"rating": 4, "favorite": True, "flag": "accepted"})
    settle(qtbot, window)
    photo = window.repository.get(photo_id)
    assert (photo.rating, photo.favorite, photo.flag) == (4, True, "accepted")
    window.library_view.sort_column(4)
    settle(qtbot, window)
    assert window.sort == "iso" and not window.sort_descending
    window.library_view.sort_column(4)
    settle(qtbot, window)
    assert window.sort_descending
    window.save_text("landscape", "notes")
    settle(qtbot, window)
    window.library_view.search.setText("landscape")
    qtbot.wait(250)
    settle(qtbot, window)
    assert window.model.rowCount() == 1
    window.library_view.search.setText("not-in-library")
    qtbot.wait(250)
    settle(qtbot, window)
    assert window.model.rowCount() == 0


def test_shortcuts_do_not_swallow_text_or_native_undo(qtbot, window):
    search = window.library_view.search
    search.setFocus()
    qtbot.waitUntil(search.hasFocus)
    qtbot.keyClicks(search, "pxczf012345")
    assert search.text() == "pxczf012345"
    assert window.nav.currentIndex() == 0
    assert window.repository.query()[0].rating == 0
    search.clear()
    window.library_view.grid.setFocus()
    qtbot.keyClick(window.library_view.grid, Qt.Key.Key_5)
    settle(qtbot, window)
    assert window.repository.query()[0].rating == 5


def test_analysis_histogram_overlays_roi_and_full_resolution(qtbot, window):
    window.nav.setCurrentIndex(1)
    settle(qtbot, window)
    assert window.current_analysis["exposure"]["mean"] > 0
    assert len(window.analyze_view.plot.listDataItems()) == 3
    window.analyze_view.full_resolution.setChecked(True)
    settle(qtbot, window)
    assert window.analysis_options()["max_size"] is None
    assert window.current_analysis["analysis_size"] == [256, 256]
    window.analyze_view.channel.setCurrentText("Luminance")
    window.analyze_view.log_scale.setChecked(True)
    assert len(window.analyze_view.plot.listDataItems()) == 1
    for mode in ("Clipping", "Sharpness map", "Noise map", "Focus peaking"):
        window.analyze_view.overlay.setCurrentText(mode)
        settle(qtbot, window)
        assert window.analyze_view.viewer.rgb.shape == window.loaded.rgb.shape
    window.measure_roi((0.25, 0.25, 0.75, 0.75))
    settle(qtbot, window)
    assert window.analyze_view.analysis["original_size"] == [128, 128]
    window.analyze_view.overlay.setCurrentText("Original")
    settle(qtbot, window)
    window.load_full_resolution()
    settle(qtbot, window)
    assert window.analyze_view.viewer.rgb.shape[:2] == (256, 256)


def test_edit_debouncing_history_presets_and_non_destructive_preview(qtbot, window):
    source = Path(window.current.path).read_bytes()
    window.nav.setCurrentIndex(3)
    settle(qtbot, window)
    before = window.edit_view.viewer.rgb.copy()
    window.edit_view.sliders["brightness"].setValue(20)
    qtbot.wait(220)
    settle(qtbot, window)
    assert window.repository.recipe(window.current.id)["brightness"] == 20
    assert window.edit_view.viewer.rgb.mean() > before.mean()
    window.edit_view.undo()
    settle(qtbot, window)
    assert window.repository.recipe(window.current.id)["brightness"] == 0
    window.edit_view.redo()
    settle(qtbot, window)
    assert window.repository.recipe(window.current.id)["brightness"] == 20
    window.repository.save_preset("Test preset", {"contrast": 30})
    window.update_presets()
    window.apply_preset("Test preset")
    settle(qtbot, window)
    assert window.edit_view.adjustments.contrast == 30
    assert Path(window.current.path).read_bytes() == source
    window.edit_view.crop_select.setChecked(True)
    settle(qtbot, window)
    window.edit_view.set_crop_roi((0.1, 0.1, 0.9, 0.8))
    window.edit_view.apply_crop()
    qtbot.wait(220)
    settle(qtbot, window)
    assert window.edit_view.viewer.rgb.shape[0] < before.shape[0]


def test_comparison_sync_composites_and_corresponding_roi(qtbot, window, imported):
    comparison = window.compare_view
    window.compare_selection([imported, imported])
    settle(qtbot, window)
    assert comparison.viewers[0].rgb is not None
    assert comparison.table.columnCount() == 3
    comparison.viewers[0].set_zoom(200)
    assert comparison.viewers[1].view_state()[0] == pytest.approx(comparison.viewers[0].view_state()[0], rel=0.05)
    comparison.aligned.setChecked(True)
    comparison.mode.setCurrentText("Difference")
    settle(qtbot, window)
    assert not comparison.viewers[0].rgb.any()
    assert "SSIM 1.0000" in comparison.message.text()
    comparison.auto.setChecked(True)
    settle(qtbot, window)
    assert "automatic alignment" in comparison.message.text()
    assert "SSIM 1.0000" in comparison.message.text()
    comparison.mode.setCurrentText("Side by side")
    settle(qtbot, window)
    comparison.measure_roi((0.2, 0.2, 0.8, 0.8))
    settle(qtbot, window)
    assert "normalized ROI" in comparison.message.text()


def test_statistics_lab_storage_and_cache_controls(qtbot, window):
    window.analyze_selected()
    settle(qtbot, window)
    window.refresh_statistics()
    settle(qtbot, window)
    for chart in ("ISO", "Rating", "Sharpness by aperture", "Noise by ISO", "Storage by format"):
        window.statistics_view.chart.setCurrentText(chart)
    for kind in ("Aperture sharpness", "ISO noise", "Focal length detail", "Vignetting · uniform target"):
        window.run_experiment(kind)
        settle(qtbot, window)
        assert len(window.experiment_rows) == 1
    window.last_roi = (0.2, 0.2, 0.8, 0.8)
    window.tools_view.use_roi.setChecked(True)
    window.run_experiment("Aperture sharpness")
    settle(qtbot, window)
    assert "0.2" in window.experiment_rows[0]["normalized_roi"]
    window.storage_report()
    settle(qtbot, window)
    assert "Largest referenced files" in window.tools_view.storage_summary.text()
    window.clear_thumbnails()
    settle(qtbot, window)
    window.clear_analysis()
    settle(qtbot, window)
    assert Path(window.current.path).exists()


def test_background_import_and_library_switch(qtbot, window, tmp_path):
    folder = tmp_path / "new-photos"
    folder.mkdir()
    Image.new("RGB", (200, 150), "orange").save(folder / "new.png")
    window.import_paths([folder])
    settle(qtbot, window)
    assert window.model.rowCount() == 2
    window.refresh_sources()
    settle(qtbot, window)
    assert window.model.rowCount() == 2
    new_library = tmp_path / "new-library.sqlite"
    window.switch_library(new_library)
    settle(qtbot, window)
    assert window.model.rowCount() == 0
    assert window.settings.last_library == str(new_library.resolve())


def test_viewer_zoom_pan_state_roi_grid_and_color(qtbot, checkerboard):
    viewer = ImageViewer()
    qtbot.addWidget(viewer)
    viewer.resize(600, 400)
    viewer.show()
    viewer.set_image(checkerboard, (512, 512))
    viewer.actual_size()
    assert viewer.transform().m11() == 1
    viewer.fit_image()
    assert viewer.fit_mode
    viewer.set_zoom(200)
    assert viewer.transform().m11() == 2
    state = viewer.view_state()
    viewer.apply_view_state(*state)
    assert viewer.view_state()[0] == pytest.approx(state[0])
    for grid in ("Thirds", "Golden ratio", "Grid", "Crosshair"):
        viewer.grid = grid
        assert not viewer.grab().isNull()
    viewer.set_roi_mode(True)
    with qtbot.waitSignal(viewer.roi_selected):
        qtbot.mousePress(viewer.viewport(), Qt.MouseButton.LeftButton, pos=viewer.viewport().rect().center())
        qtbot.mouseMove(viewer.viewport(), viewer.viewport().rect().center() + __import__('PySide6.QtCore', fromlist=['QPoint']).QPoint(30, 30))
        qtbot.mouseRelease(viewer.viewport(), Qt.MouseButton.LeftButton)
    assert array_to_image(checkerboard).format() == QImage.Format.Format_RGB888


def test_worker_callbacks_run_on_gui_thread(qtbot, qapp):
    from PySide6.QtCore import QThread
    manager = TaskManager()
    results = []
    manager.submit(lambda ctx: QThread.currentThread() is qapp.thread(), lambda in_gui: results.append((in_gui, QThread.currentThread() is qapp.thread())))
    qtbot.waitUntil(lambda: bool(results))
    assert results == [(False, True)]
    qtbot.waitUntil(lambda: not manager.workers)


@pytest.mark.parametrize("action,suffix", [("metadata", ".json"), ("palette", ".csv"), ("analysis", ".json"), ("report", ".html"), ("chart", ".png"), ("stats", ".csv"), ("experiment", ".csv")])
def test_output_actions_write_real_files(qtbot, window, tmp_path, monkeypatch, action, suffix):
    from PySide6.QtWidgets import QFileDialog, QWidget
    target = tmp_path / ("output-" + action + suffix)
    def choose(parent, *args, **kwargs):
        assert isinstance(parent, QWidget)
        return str(target), ""
    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    window.analyze_current()
    window.refresh_statistics()
    window.run_experiment("Aperture sharpness")
    settle(qtbot, window)
    callbacks = {"metadata": window.export_metadata, "palette": window.export_palette, "analysis": window.export_analysis,
                 "report": window.create_report, "chart": lambda: window.save_plot(window.statistics_view.plot),
                 "stats": window.export_stats, "experiment": window.export_experiment}
    callbacks[action]()
    settle(qtbot, window)
    assert target.exists() and target.stat().st_size > 10


def test_export_rename_contact_and_move_dialog_workflows(qtbot, window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox, QWidget
    from lenslab.ui.dialogs.export_dialog import ExportDialog
    exports = tmp_path / "exports"
    def accept_dialog(dialog):
        assert isinstance(dialog.parent(), QWidget)
        if isinstance(dialog, ExportDialog):
            dialog.folder.setText(str(exports))
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(QDialog, "exec", accept_dialog)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("review_{seq:04d}", True))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(tmp_path / "sheet.png"), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.StandardButton.Yes)
    window.export_photos()
    settle(qtbot, window)
    assert len(list(exports.glob("*.jpg"))) == 1
    window.create_contact_sheet()
    settle(qtbot, window)
    assert (tmp_path / "sheet.png").exists()
    window.rename_photos()
    settle(qtbot, window)
    assert window.repository.query()[0].filename == "review_0001.jpg"
    review = tmp_path / "review"
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(review))
    window.move_photos()
    settle(qtbot, window)
    assert (review / "review_0001.jpg").exists()


def test_fullscreen_navigation_and_preview_rotation(qtbot, window, imported):
    from lenslab.ui.dialogs.fullscreen import FullscreenDialog
    dialog = FullscreenDialog([imported, imported], 0, window.loaded, window.tasks, parent=window)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.viewer.rotate_preview()
    assert dialog.viewer.item.rotation() == 90
    dialog.navigate(1)
    settle(qtbot, window)
    assert dialog.index == 1 and imported.filename in dialog.caption.text()
    dialog.full_resolution()
    settle(qtbot, window)
    assert dialog.viewer.rgb.shape[:2] == (256, 256)
    dialog.release()
    dialog.close()
