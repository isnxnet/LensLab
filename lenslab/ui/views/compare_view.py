from __future__ import annotations

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget

from lenslab.analysis.pipeline import analyze_array
from lenslab.analysis.similarity import composite, ssim
from lenslab.services.imaging import register
from lenslab.core.image_loader import load_image
from lenslab.core.metadata import human_value
from lenslab.editing.adjustments import Adjustments, apply_adjustments
from lenslab.ui.widgets.viewer import ImageViewer


class CompareView(QWidget):
    selection_requested = Signal()
    error = Signal(str)

    def __init__(self, tasks, repository, parent=None):
        super().__init__(parent)
        self.tasks, self.repository = tasks, repository
        self.photos, self.loaded, self.analyses = [], [], []
        self.generation = 0
        layout = QVBoxLayout(self)
        toolbar = QHBoxLayout()
        title = QLabel("Compare photographs")
        title.setObjectName("Heading")
        toolbar.addWidget(title)
        toolbar.addStretch()
        choose = QPushButton("Use library selection")
        choose.clicked.connect(self.selection_requested)
        toolbar.addWidget(choose)
        layout.addLayout(toolbar)
        controls = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItems(["Side by side", "Four images", "Before / after edits", "Split", "Overlay", "Difference"])
        controls.addWidget(self.mode)
        self.sync = QCheckBox("Sync zoom and pan")
        self.sync.setChecked(True)
        controls.addWidget(self.sync)
        self.aligned = QCheckBox("Images are aligned")
        self.aligned.setToolTip("Confirm the same framing and subject alignment before using differences or SSIM.")
        controls.addWidget(self.aligned)
        self.auto = QCheckBox("Auto-align")
        self.auto.setToolTip("Register the first two previews for split, difference or overlay. Inspect the overlap before interpreting SSIM.")
        controls.addWidget(self.auto)
        self.registered = None
        self.amount = QSlider(Qt.Orientation.Horizontal)
        self.amount.setRange(0, 100)
        self.amount.setValue(50)
        self.amount.setMaximumWidth(160)
        self.amount.setToolTip("Split position / overlay opacity")
        controls.addWidget(self.amount)
        roi = QPushButton("Corresponding ROI")
        roi.setCheckable(True)
        roi.toggled.connect(lambda value: [v.set_roi_mode(value) for v in self.viewers])
        controls.addWidget(roi)
        layout.addLayout(controls)
        self.message = QLabel("Select two to four photos in Library, then choose Use library selection. A single photo supports before / after edits.")
        self.message.setWordWrap(True)
        self.message.setObjectName("Muted")
        layout.addWidget(self.message)
        split = QSplitter(Qt.Orientation.Vertical)
        grid_widget = QWidget()
        self.grid = QGridLayout(grid_widget)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.viewers = [ImageViewer() for _ in range(4)]
        self.labels = [QLabel("No image") for _ in range(4)]
        self.frames = []
        for i, viewer in enumerate(self.viewers):
            frame = QWidget()
            frame_layout = QVBoxLayout(frame)
            frame_layout.setContentsMargins(0, 0, 0, 0)
            frame_layout.addWidget(self.labels[i])
            frame_layout.addWidget(viewer, 1)
            self.grid.addWidget(frame, i // 2, i % 2)
            self.frames.append(frame)
            viewer.view_changed.connect(lambda z, x, y, n=i: self.synchronize(n, z, x, y))
            viewer.full_resolution_requested.connect(lambda n=i: self.full_resolution(n))
            viewer.roi_selected.connect(self.measure_roi)
        split.addWidget(grid_widget)
        self.table = QTableWidget()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setMinimumHeight(140)
        split.addWidget(self.table)
        split.setSizes([600, 180])
        layout.addWidget(split, 1)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.render_mode)
        self.mode.currentIndexChanged.connect(self.render_mode)
        self.aligned.toggled.connect(self.render_mode)
        self.auto.toggled.connect(self.render_mode)
        self.amount.valueChanged.connect(lambda: self.timer.start())
        self.show_frames(2)

    def show_frames(self, count):
        for i, frame in enumerate(self.frames):
            frame.setVisible(i < count)

    def set_photos(self, photos):
        self.generation += 1
        generation = self.generation
        self.photos = photos[:4]
        self.loaded = []
        self.registered = None
        self.aligned.setChecked(False)
        self.message.setText("Loading comparison previews…")
        def work(ctx):
            loaded, analyses, recipes = [], [], []
            for photo in self.photos:
                ctx.check()
                loaded.append(load_image(photo.path, 1600, raw_preview=False))
                analyses.append(self.repository.latest_analysis(photo.id))
                recipes.append(self.repository.recipe(photo.id))
            return loaded, analyses, recipes
        def done(result):
            if generation != self.generation:
                return
            self.loaded, self.analyses, self.recipes = result
            self.populate_table()
            self.render_mode()
        self.tasks.submit(work, done, self.error.emit)

    def synchronize(self, source, zoom, x, y):
        if self.sync.isChecked():
            for i, viewer in enumerate(self.viewers):
                if i != source and viewer.isVisible() and viewer.rgb is not None:
                    viewer.apply_view_state(zoom, x, y)

    def render_mode(self, *_):
        if not self.loaded:
            return
        self.generation += 1
        generation = self.generation
        mode = self.mode.currentText()
        before_after = mode == "Before / after edits"
        count = min(len(self.loaded), 4 if mode == "Four images" else 2)
        if before_after:
            count = 2
        if mode in ("Split", "Overlay", "Difference"):
            self.show_frames(1)
            auto = self.auto.isChecked()
            if len(self.loaded) < 2 or not (auto or self.aligned.isChecked()):
                self.message.setText("Select two photos and choose Auto-align or confirm alignment for composites and SSIM.")
                return
            a, b, amount = self.loaded[0].rgb, self.loaded[1].rgb, self.amount.value() / 100
            cached = self.registered
            def work(ctx):
                if auto:
                    pair = cached if cached is not None else register(a, b)
                    target, valid = pair
                    # Score a central fully covered rectangle, excluding warp borders.
                    h, w = valid.shape
                    for pct in range(0, 31, 2):
                        y, x = int(h*pct/100), int(w*pct/100)
                        area = (slice(y,h-y), slice(x,w-x))
                        if valid[area].all():
                            return composite(a, target, mode, amount), ssim(a[area],target[area]), pair, pct
                    raise ValueError("Too little central overlap for SSIM.")
                return composite(a, b, mode, amount), ssim(a, b), None, 0
            def done(result):
                if generation != self.generation:
                    return
                self.viewers[0].set_image(result[0], preserve=True)
                self.labels[0].setText(f"{mode}: {self.photos[0].filename} / {self.photos[1].filename}")
                if auto:
                    self.registered = result[2]
                    self.message.setText(f"SSIM {result[1]:.4f} · automatic alignment · {result[3]}% inset per edge for scoring. Inspect the overlap.")
                else:
                    self.message.setText(f"SSIM {result[1]:.4f} · assumes aligned scenes; dimensions are matched for this measurement.")
            self.tasks.submit(work, done, self.error.emit)
            return
        self.show_frames(count)
        if before_after:
            original, recipe = self.loaded[0], self.recipes[0]
            self.viewers[0].set_image(original.rgb, original.original_size)
            self.labels[0].setText("Before · " + self.photos[0].filename)
            def done(rgb):
                if generation == self.generation:
                    self.viewers[1].set_image(rgb)
                    self.labels[1].setText("After · saved adjustment recipe")
            self.tasks.submit(lambda ctx: apply_adjustments(original.rgb, Adjustments.from_dict(recipe)), done, self.error.emit)
        else:
            for i in range(count):
                self.viewers[i].set_image(self.loaded[i].rgb, self.loaded[i].original_size)
                self.labels[i].setText(self.photos[i].filename)
        self.message.setText("Scene content, rendering and resolution affect every metric. Use corresponding regions for controlled comparisons.")

    def full_resolution(self, index):
        if not self.loaded or self.mode.currentText() not in ("Side by side", "Four images") or index >= len(self.photos):
            return
        generation, photo = self.generation, self.photos[index]
        def done(loaded):
            if generation == self.generation:
                self.loaded[index] = loaded
                self.registered = None
                self.viewers[index].set_image(loaded.rgb, loaded.original_size, preserve=True)
        self.tasks.submit(lambda ctx: load_image(photo.path, raw_preview=False), done, self.error.emit)

    def populate_table(self, roi_results=None):
        rows = [("ISO", "iso"), ("Aperture", "aperture"), ("Shutter", "shutter"), ("Focal length", "focal_length"), ("Resolution", "resolution"), ("File size", "file_size"),
                ("Laplacian variance", "sharpness.laplacian"), ("Tenengrad", "sharpness.tenengrad"), ("Highlight clipping %", "exposure.highlight_pct"), ("Mean luminance", "exposure.mean"),
                ("Estimated luma noise σ", "noise.luminance_sigma"), ("Contrast", "exposure.contrast"), ("Technical score", "quality.score")]
        self.table.setColumnCount(len(self.photos) + 1)
        self.table.setRowCount(len(rows))
        self.table.setHorizontalHeaderLabels(["Measurement"] + [p.filename for p in self.photos])
        for r, (caption, key) in enumerate(rows):
            self.table.setItem(r, 0, QTableWidgetItem(caption))
            for c, photo in enumerate(self.photos):
                analysis = (roi_results or self.analyses)[c] if c < len(roi_results or self.analyses) else None
                if "." in key:
                    section, field = key.split(".")
                    value = analysis[section].get(field) if analysis else None
                    text = f"{value:.3f}" if isinstance(value, (int, float)) else "Unavailable"
                elif key == "resolution":
                    text = f"{photo.width} × {photo.height}"
                else:
                    text = human_value(key, photo.metadata.get(key))
                self.table.setItem(r, c + 1, QTableWidgetItem(text))
        self.table.resizeColumnsToContents()

    def measure_roi(self, roi):
        if not self.loaded:
            return
        loaded, generation = list(self.loaded), self.generation
        def work(ctx):
            results = []
            x1, y1, x2, y2 = roi
            for image in loaded:
                ctx.check()
                h, w = image.rgb.shape[:2]
                crop = image.rgb[int(y1 * h):max(int(y1 * h) + 1, int(y2 * h)), int(x1 * w):max(int(x1 * w) + 1, int(x2 * w))]
                results.append(analyze_array(crop))
            return results
        def done(results):
            if generation == self.generation:
                self.populate_table(results)
                self.message.setText("Table now shows the same normalized ROI in each preview. Confirm the regions contain corresponding subjects.")
        self.tasks.submit(work, done, self.error.emit)
