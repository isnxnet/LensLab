from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QInputDialog, QLabel, QMessageBox, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout

from lenslab.analysis.pipeline import diagnostic_overlay
from lenslab.core.files import atomic_output, ensure_not_source
from lenslab.core.image_loader import load_image
from lenslab.core.raw_decoder import RAW_EXTENSIONS, decode_raw
from lenslab.services.analysis_service import analyze_photo
from lenslab.services.batch_processing import apply_renames, contact_sheet, move_to_review, rename_preview
from lenslab.services.duplicate_detection import burst_groups, duplicate_groups
from lenslab.services.statistics import library_statistics
from lenslab.ui.dialogs.duplicate_dialog import DuplicateDialog

class WorkflowController:
    def __init__(self, window):
        self.window = window

    def tool_action(self, action):
        w = self.window
        callbacks = {"analyze": w.analyze_selected, "export": w.export_photos, "rename": w.rename_photos, "move": w.move_photos,
                     "contact": w.create_contact_sheet, "report": w.create_report, "analysis_export": w.export_analysis,
                     "metadata_export": w.export_metadata, "storage": w.storage_report, "clear_thumbnails": w.clear_thumbnails,
                     "clear_analysis": w.clear_analysis, "refresh": w.refresh_sources, "relink": w.relink,
                     "experiment_csv": w.export_experiment, "experiment_png": lambda: w.save_plot(w.tools_view.lab_plot)}
        if action in callbacks:
            callbacks[action]()
        elif action.startswith("duplicates_") or action == "bursts":
            w.find_duplicates(action)
        else:
            w.extract_image(action)


    def find_duplicates(self, mode):
        w = self.window
        from dataclasses import replace
        repository, filters = w.repository, replace(w.filters)
        if not w.model.photos:
            return
        threshold = 6
        if mode == "duplicates_near":
            threshold, ok = QInputDialog.getInt(w, "Similar photographs", "Maximum pHash Hamming distance (0 = identical hash)", 6, 0, 24)
            if not ok:
                return
        title = "Burst groups" if mode == "bursts" else "Exact duplicate files" if mode == "duplicates_exact" else "Similar photographs"
        def work(ctx):
            photos = repository.query(filters)
            return burst_groups(photos) if mode == "bursts" else duplicate_groups(photos, threshold, exact=mode == "duplicates_exact", context=ctx)
        def done(groups):
            if not groups:
                w.message("No matching groups found in the filtered library.")
                return
            dialog = DuplicateDialog(groups, w.tasks, title, w)
            dialog.compare_requested.connect(w.compare_selection)
            dialog.move_requested.connect(w.move_photos)
            dialog.exec()
        w.run_task("Finding " + title.lower() + "…", work, done)


    def rename_photos(self):
        w = self.window
        photos = w.require_photos()
        if not photos:
            return
        pattern, ok = QInputDialog.getText(w, "Batch rename pattern", "Use {name}, {date}, {camera}, {seq:04d}. Collisions receive a suffix.", text="{date}_{seq:04d}_{name}")
        if not ok:
            return
        def done(entries):
            dialog = QDialog(w)
            dialog.setWindowTitle("Review original-file renames")
            dialog.resize(850, 520)
            layout = QVBoxLayout(dialog)
            layout.addWidget(QLabel("These changes rename source files on disk. Review all proposed names before applying."))
            table = QTableWidget(len(entries), 2)
            table.setHorizontalHeaderLabels(["Original", "Proposed"])
            table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            for i, entry in enumerate(entries):
                table.setItem(i, 0, QTableWidgetItem(str(entry.source)))
                table.setItem(i, 1, QTableWidgetItem(entry.target.name))
            table.setColumnWidth(0, 500)
            table.setColumnWidth(1, 270)
            layout.addWidget(table)
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
            buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            if dialog.exec():
                repository = w.repository
                w.run_task("Renaming original files…", lambda ctx: apply_renames(repository, entries, ctx), lambda outputs: (w.refresh_library(), w.message(f"Renamed {len(outputs)} files")))
        w.run_task("Preparing rename preview…", lambda ctx: rename_preview(photos, pattern), done)


    def move_photos(self, photos=None):
        w = self.window
        photos = photos if isinstance(photos, list) else w.require_photos()
        if not photos:
            return
        destination = QFileDialog.getExistingDirectory(w, "Move originals to a designated review folder")
        if destination and QMessageBox.question(w, "Move original photographs", f"Move {len(photos)} original files to:\n{destination}\n\nLensLab verifies each copied file before removing its old path and updates the library. Continue?") == QMessageBox.StandardButton.Yes:
            repository = w.repository
            w.run_task("Moving originals to review…", lambda ctx: move_to_review(repository, photos, Path(destination), ctx), lambda outputs: (w.refresh_library(), w.message(f"Moved {len(outputs)} files")))


    def create_contact_sheet(self):
        w = self.window
        photos = w.require_photos()
        if not photos:
            return
        dialog = QDialog(w)
        dialog.setWindowTitle("Contact sheet layout")
        form = QFormLayout(dialog)
        columns, rows, cell = QSpinBox(), QSpinBox(), QSpinBox()
        columns.setRange(1, 12)
        columns.setValue(4)
        rows.setRange(1, 20)
        rows.setValue(5)
        cell.setRange(100, 1000)
        cell.setValue(300)
        from PySide6.QtWidgets import QLineEdit, QCheckBox
        title = QLineEdit("LensLab contact sheet")
        exif = QCheckBox("Include available exposure settings")
        exif.setChecked(True)
        for caption, control in (("Title", title), ("Columns", columns), ("Rows per page", rows), ("Cell width (px)", cell), ("Metadata", exif)):
            form.addRow(caption, control)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            target, _ = QFileDialog.getSaveFileName(w, "Export contact sheet", "contact-sheet.png", "PNG (*.png);;JPEG (*.jpg);;PDF (*.pdf)")
            if target:
                options = dict(columns=columns.value(), rows=rows.value(), cell_width=cell.value(), title=title.text(), include_exif=exif.isChecked())
                w.run_task("Generating contact sheet…", lambda ctx: contact_sheet(photos, Path(target), ctx, **options), lambda paths: w.message(f"Exported {len(paths)} contact sheet files"))


    def extract_image(self, action):
        w = self.window
        if not w.current:
            w.message("Select a photograph first.")
            return
        photo = w.current
        if action == "crop" and w.last_roi is None:
            w.nav.setCurrentIndex(1)
            w.analyze_view.roi.setChecked(True)
            w.message("Drag an ROI in Analyze, then choose Export crop again in Tools.")
            return
        channel = 0
        if action == "channel":
            name, ok = QInputDialog.getItem(w, "Extract RGB channel", "Channel", ["Red", "Green", "Blue"], 0, False)
            if not ok:
                return
            channel = ["Red", "Green", "Blue"].index(name)
        if action == "raw_preview" and Path(photo.path).suffix.lower() not in RAW_EXTENSIONS:
            w.message("RAW embedded preview extraction requires a supported RAW file.")
            return
        target, _ = QFileDialog.getSaveFileName(w, "Export extracted image", Path(photo.filename).stem + "-" + action + ".png", "PNG (*.png)")
        if not target:
            return
        roi, analysis = w.last_roi, w.current_analysis
        def work(ctx):
            ensure_not_source(Path(photo.path), Path(target))
            if action == "raw_preview":
                image, representation = decode_raw(Path(photo.path), preview=True)
                if "embedded" not in representation:
                    raise ValueError("This RAW file has no supported embedded preview. Use normal export to render it.")
            else:
                loaded = load_image(photo.path, raw_preview=False)
                image = Image.fromarray(loaded.rgb)
                if action == "crop":
                    x1, y1, x2, y2 = roi
                    image = image.crop((int(x1 * image.width), int(y1 * image.height), max(int(x1 * image.width) + 1, int(x2 * image.width)), max(int(y1 * image.height) + 1, int(y2 * image.height))))
                elif action == "channel":
                    image = image.getchannel(channel)
                elif action == "grayscale":
                    image = image.convert("L")
                elif action == "heatmap":
                    measured = analysis or analyze_photo(w.repository, photo, w.settings.analysis_options())
                    image = Image.fromarray(diagnostic_overlay(loaded.rgb, "Sharpness map", measured))
                else:
                    raise ValueError("Unknown extraction operation.")
            return atomic_output(Path(target), lambda p: image.save(p, "PNG"), overwrite=False)
        w.run_task("Exporting extracted image…", work)


    def storage_report(self):
        w = self.window
        repository = w.repository
        def work(ctx):
            photos = repository.query()
            statistics = library_statistics(photos)
            duplicates = duplicate_groups(photos, exact=True, context=ctx)
            duplicate_bytes = sum(sum(p.size for p in group) - group[0].size for group in duplicates)
            return statistics, duplicate_bytes, w.cache.usage()
        def done(result):
            stats, duplicate_bytes, cache_bytes = result
            lines = [f"Library: {stats['total']:,} photos · {stats['bytes'] / 1024**3:.2f} GB", f"Exact duplicate extra copies: {duplicate_bytes / 1024**2:.2f} MB", f"Thumbnail cache: {cache_bytes / 1024**2:.2f} MB", "", "By file format:"]
            lines += [f"{key}: {value / 1024**2:.2f} MB" for key, value in stats["storage"].items()]
            lines += ["", "Largest referenced files:"] + [f"{name} · {size / 1024**2:.2f} MB\n  {path}" for name, size, path in stats["largest"]]
            w.tools_view.storage_summary.setText("\n".join(lines))
        w.run_task("Inspecting local storage…", work, done)


    def clear_thumbnails(self):
        w = self.window
        w.model.icons.clear()
        w.run_task("Clearing thumbnail cache…", lambda ctx: w.cache.prune(clear=True), lambda size: w.message(f"Cleared {size / 1024**2:.1f} MB of application thumbnails"))


    def clear_analysis(self):
        w = self.window
        w.repository.clear_analysis()
        w.current_analysis = None
        w.inspector.set_analysis(None)
        w.analyze_view.set_analysis(None)
        w.refresh_library()
        w.message("Cleared cached measurements. Source files and edits are unchanged.")


    def relink(self):
        w = self.window
        if not w.current:
            w.message("Select a missing photograph in Library first.")
            return
        target, _ = QFileDialog.getOpenFileName(w, "Relink selected photograph to a source file", "", IMAGE_FILTER)
        if target:
            photo, repository = w.current, w.repository
            def work(ctx):
                from lenslab.library.scanner import file_hash
                loaded = load_image(target, 360, raw_preview=True)
                if repository.by_path(Path(target)) and repository.by_path(Path(target)).id != photo.id:
                    raise ValueError("That source is already referenced by another library photograph.")
                digest = file_hash(Path(target), ctx)
                if photo.sha256 and digest != photo.sha256:
                    raise ValueError("The selected file has different contents. Import it separately to preserve the existing photo's organization.")
                repository.update([photo.id], path=str(Path(target).resolve()), filename=Path(target).name, missing=False)
                repository.upsert(Path(target), loaded.metadata, digest, photo.phash)
                return photo.id
            w.run_task("Relinking original photograph…", work, lambda _: w.refresh_library())


