from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from lenslab.core.files import atomic_write
from lenslab.core.metadata import export_metadata
from lenslab.services.analysis_service import analyze_batch, analyze_photo
from lenslab.services.export import export_batch
from lenslab.services.reports import export_analysis, export_report
from lenslab.ui.dialogs.export_dialog import ExportDialog

class OutputController:
    def __init__(self, window):
        self.window = window

    def export_photos(self):
        w = self.window
        if w.edit_view.timer.isActive():
            w.edit_view.commit()
        photos = w.require_photos()
        if not photos:
            return
        dialog = ExportDialog(len(photos), w.settings, w)
        if not dialog.exec():
            return
        if not dialog.folder.text().strip():
            w.show_error("Choose an export destination folder.")
            return
        options = dialog.options()
        if options.metadata == "Preserve including GPS":
            if QMessageBox.question(w, "Export location information", "Exported files may contain GPS location data and private EXIF metadata. Preserve this information?") != QMessageBox.StandardButton.Yes:
                return
        destination = Path(dialog.folder.text()).expanduser()
        w.settings.export_folder = str(destination)
        repository = w.repository
        w.run_task("Exporting processed copies…", lambda ctx: export_batch(repository, photos, destination, options, ctx), w.export_completed)


    def export_completed(self, result):
        w = self.window
        w.message(f"Exported {len(result['outputs'])} files")
        if result["errors"]:
            w.show_error("Some exports failed:\n" + "\n".join(result["errors"][:20]))


    def export_metadata(self):
        w = self.window
        photos = w.require_photos()
        if photos:
            target, _ = QFileDialog.getSaveFileName(w, "Export metadata (may include GPS)", str(Path(w.settings.export_folder or ".") / "metadata.json"), "JSON (*.json);;CSV (*.csv);;Text (*.txt)")
            if target:
                if any(p.metadata.get("gps") or p.metadata.get("exif", {}).get("GPSInfo") for p in photos):
                    if QMessageBox.question(w, "Metadata contains GPS", "This metadata export includes available GPS coordinates. Continue?") != QMessageBox.StandardButton.Yes:
                        return
                w.run_task("Exporting metadata…", lambda ctx: export_metadata([p.metadata for p in photos], Path(target)))


    def export_palette(self):
        w = self.window
        if not w.current_analysis:
            w.message("Analyze the current photograph first.")
            return
        target, _ = QFileDialog.getSaveFileName(w, "Export dominant palette", "palette.json", "JSON (*.json);;CSV (*.csv)")
        if target:
            if Path(target).suffix.lower() not in (".json", ".csv"):
                w.show_error("Choose JSON or CSV for a color palette export.")
                return
            palette = w.current_analysis["color"]["palette"]
            def work(ctx):
                if Path(target).suffix.lower() == ".csv":
                    stream = io.StringIO(newline="")
                    writer = csv.writer(stream)
                    writer.writerow(["HEX", "R", "G", "B", "fraction"])
                    writer.writerows([c["hex"], *c["rgb"], c["fraction"]] for c in palette)
                    return atomic_write(Path(target), stream.getvalue().encode())
                return atomic_write(Path(target), json.dumps(palette, indent=2).encode())
            w.run_task("Exporting palette…", work)


    def save_preset(self):
        w = self.window
        if not w.current:
            return
        name, ok = QInputDialog.getText(w, "Save preset", "Preset name (an existing name will be replaced)")
        if ok and name.strip():
            w.repository.save_preset(name, w.edit_view.adjustments.to_dict())
            w.update_presets()


    def update_presets(self):
        w = self.window
        w.edit_view.presets.clear()
        w.edit_view.presets.addItem("Choose preset…")
        w.edit_view.presets.addItems(list(w.repository.presets()))


    def apply_preset(self, name):
        w = self.window
        preset = w.repository.presets().get(name)
        photos = w.require_photos()
        if preset is not None and photos:
            for photo in photos:
                w.repository.save_recipe(photo.id, preset)
            if w.current:
                w.edit_view.apply_recipe(preset)
            w.message(f"Applied preset to {len(photos)} photographs")


    def create_report(self):
        w = self.window
        photos = w.require_photos()
        if not photos:
            return
        photo = w.current or photos[0]
        target, _ = QFileDialog.getSaveFileName(w, "Export current photo analysis report", Path(photo.filename).stem + "-report.html", "HTML (*.html);;PDF (*.pdf)")
        if target:
            repository, options = w.repository, w.settings.analysis_options()
            def work(ctx):
                analysis = analyze_photo(repository, photo, options)
                ctx.check()
                return export_report(Path(photo.path), analysis, Path(target), photo.notes)
            w.run_task("Generating measured analysis report…", work)


    def export_analysis(self):
        w = self.window
        photos = w.require_photos()
        if not photos:
            return
        target, _ = QFileDialog.getSaveFileName(w, "Export numerical analysis", "analysis.json", "JSON (*.json);;CSV (*.csv)")
        if target:
            repository, options = w.repository, w.settings.analysis_options()
            def work(ctx):
                result = analyze_batch(repository, photos, options, ctx)
                if result["errors"]:
                    raise ValueError("Numerical export stopped because some photographs could not be analyzed:\n" + "\n".join(result["errors"][:10]))
                return export_analysis(list(result["results"].values()), Path(target))
            w.run_task("Exporting numerical measurements…", work)


