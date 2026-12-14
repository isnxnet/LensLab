from __future__ import annotations

import csv
import io
from pathlib import Path

import numpy as np
import pyqtgraph as pg
import pyqtgraph.exporters
from PIL import Image
from PySide6.QtWidgets import QFileDialog

from lenslab.analysis.lens_diagnostics import vignetting
from lenslab.analysis.pipeline import analyze_array
from lenslab.core.files import atomic_write
from lenslab.core.image_loader import load_image
from lenslab.services.analysis_service import analyze_photo
from lenslab.services.statistics import export_statistics, library_statistics

class StatisticsController:
    def __init__(self, window):
        self.window = window

    def refresh_statistics(self, selected_only=False):
        w = self.window
        from dataclasses import replace
        photos = w.selected() if selected_only else None
        filters = replace(w.filters)
        repository = w.repository
        def work(ctx):
            all_photos = photos if photos is not None else repository.query(filters)
            return library_statistics(all_photos, repository.analysis_summary(all_photos,ctx))
        w.run_task("Calculating filtered library statistics…", work, w.statistics_view.set_statistics)


    def export_stats(self):
        w = self.window
        if w.statistics_view.statistics is None:
            return
        target, _ = QFileDialog.getSaveFileName(w, "Export statistics", "lenslab-statistics.csv", "CSV (*.csv)")
        if target:
            statistics = w.statistics_view.statistics
            w.run_task("Exporting statistics…", lambda ctx: export_statistics(statistics, Path(target)))


    def save_plot(self, plot):
        w = self.window
        target, _ = QFileDialog.getSaveFileName(w, "Save current chart", "lenslab-chart.png", "PNG (*.png)")
        if target:
            try:
                if Path(target).suffix.lower() != ".png":
                    raise ValueError("Chart output must use a .png extension.")
                if w.repository.by_path(Path(target)) is not None:
                    raise ValueError("Choose a chart destination different from an original library photograph.")
                exporter = pg.exporters.ImageExporter(plot.plotItem)
                exporter.parameters()["width"] = 1600
                exporter.export(target)
                w.message("Chart exported")
            except Exception as error:
                w.show_error(str(error))


    def run_experiment(self, kind):
        w = self.window
        photos = w.require_photos()
        if not photos:
            return
        repository, options = w.repository, w.settings.analysis_options()
        roi = w.last_roi if w.tools_view.use_roi.isChecked() else None
        if w.tools_view.use_roi.isChecked() and roi is None:
            w.message("Select an ROI in Analyze before using the same region for a controlled set.")
            return
        def work(ctx):
            result = []
            for i, photo in enumerate(photos):
                ctx.progress(i, len(photos), f"Controlled series: {photo.filename}")
                loaded = None
                if roi is not None:
                    loaded = load_image(photo.path, raw_preview=False)
                    x1, y1, x2, y2 = roi
                    h, width = loaded.rgb.shape[:2]
                    crop = loaded.rgb[int(y1*h):max(int(y1*h)+1,int(y2*h)), int(x1*width):max(int(x1*width)+1,int(x2*width))]
                    image = Image.fromarray(crop)
                    image.thumbnail((options["max_size"], options["max_size"]))
                    settings = {key: value for key, value in options.items() if key != "max_size"}
                    analysis = analyze_array(np.array(image), original_size=(crop.shape[1], crop.shape[0]), **settings)
                else:
                    analysis = analyze_photo(repository, photo, options)
                row = {"filename": photo.filename, "aperture": photo.metadata.get("aperture"), "iso": photo.metadata.get("iso"), "focal_length": photo.metadata.get("focal_length"),
                       "center": analysis["sharpness"]["center"], "corners": analysis["sharpness"]["corner_mean"], "overall": analysis["sharpness"]["laplacian"],
                       "uniformity": analysis["sharpness"]["uniformity"], "noise_sigma": analysis["noise"]["luminance_sigma"], "snr_db": analysis["noise"]["snr_db"], "mean_luminance": analysis["exposure"]["mean"]}
                row["normalized_roi"] = str(roi) if roi is not None else "Full image"
                if kind.startswith("Vignetting"):
                    row.update(vignetting(np.array(image) if roi is not None else load_image(photo.path, options["max_size"]).rgb))
                result.append(row)
            return result
        def done(rows):
            w.experiment_rows = rows
            plot = w.tools_view.lab_plot
            plot.clear()
            colors = ["#78adff", "#83d4a4", "#efb972", "#c8a0fa"]
            if kind.startswith("Vignetting"):
                for i, row in enumerate(rows):
                    plot.plot(np.linspace(0.05, 0.95, 10), row["radial_profile"], pen=pg.mkPen(colors[i % 4], width=2), name=row["filename"])
                plot.setLabel("bottom", "Normalized image radius")
                plot.setLabel("left", "Mean display luminance")
                text = "\n".join(f"{r['filename']}: center-to-corner code-value falloff {r['falloff_code_pct']:.1f}%" for r in rows)
            else:
                x_key = "aperture" if kind.startswith("Aperture") else "iso" if kind.startswith("ISO") else "focal_length"
                series = [("noise_sigma", "Estimated luma σ")] if x_key == "iso" else [("center", "Center"), ("corners", "Corners"), ("overall", "Overall")]
                valid = [r for r in rows if isinstance(r.get(x_key), (int, float))]
                valid.sort(key=lambda r: r[x_key])
                for i, (key, label) in enumerate(series):
                    pairs = [(r[x_key], r[key]) for r in valid if r[key] is not None]
                    if pairs:
                        plot.plot([p[0] for p in pairs], [p[1] for p in pairs], symbol="o", pen=pg.mkPen(colors[i], width=2), name=label)
                plot.setLabel("bottom", x_key.replace("_", " "))
                plot.setLabel("left", "Estimated σ" if x_key == "iso" else "Laplacian variance")
                text = f"Measured {len(rows)} photographs; {len(valid)} have the required {x_key} metadata. Missing noise estimates are omitted. CSV includes uniformity, SNR and brightness."
            w.tools_view.lab_summary.setText(text + "\nControlled-target assumptions are required; these measurements are not causal evidence from arbitrary scenes.")
        w.run_task("Measuring controlled photograph series…", work, done)


    def export_experiment(self):
        w = self.window
        if not w.experiment_rows:
            w.message("Measure an experimental set first.")
            return
        target, _ = QFileDialog.getSaveFileName(w, "Export experimental measurements", "lenslab-experiment.csv", "CSV (*.csv)")
        if target:
            rows = list(w.experiment_rows)
            def work(ctx):
                stream = io.StringIO(newline="")
                writer = csv.DictWriter(stream, sorted({key for row in rows for key in row}))
                writer.writeheader()
                writer.writerows(rows)
                return atomic_write(Path(target), stream.getvalue().encode())
            w.run_task("Exporting experiment…", work)


