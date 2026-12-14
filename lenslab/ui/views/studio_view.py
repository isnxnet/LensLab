from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QFrame, QFormLayout, QHBoxLayout, QFileDialog, QLineEdit,
    QListWidget, QScrollArea, QSplitter, QVBoxLayout, QWidget)

from lenslab.core.image_loader import load_image
from lenslab.services.imaging import capture, render, scopes
from lenslab.ui.views.lab_view import number
from lenslab.ui.widgets.scientific import ScientificPlot, button, combo, label
from lenslab.ui.widgets.viewer import ImageViewer


class StudioView(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.generation = 0
        self.photos = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 12)
        row = QHBoxLayout()
        row.addWidget(label("Image studio", "Heading"))
        row.addStretch()
        row.addWidget(button("Capture via gPhoto2…", self.capture))
        row.addWidget(button("Use library selection", self.select))
        layout.addLayout(row)
        split = QSplitter()
        layout.addWidget(split, 1)
        scroll = QScrollArea()
        scroll.setMinimumWidth(275)
        scroll.setWidgetResizable(True)
        frame = QFrame()
        frame.setObjectName("Panel")
        scroll.setWidget(frame)
        split.addWidget(scroll)
        side = QVBoxLayout(frame)
        side.setContentsMargins(14, 16, 14, 14)
        side.setSpacing(12)
        side.addWidget(label("SOURCE ORDER", "Eyebrow"))
        self.files = QListWidget()
        self.files.currentRowChanged.connect(self.preview)
        side.addWidget(self.files, 1)
        side.addWidget(button("Make reference", self.promote))
        side.addWidget(label("LINEAR LIGHT   /   FLOAT32", "Eyebrow"))
        self.mode = combo(["Develop", "Register", "Focus stack", "HDR merge", "Lens correction"])
        side.addWidget(self.mode)
        self.hint = label("")
        self.hint.setWordWrap(True)
        side.addWidget(self.hint)
        self.align = QCheckBox("Auto-align to first frame")
        self.align.setChecked(True)
        side.addWidget(self.align)
        self.linear = QCheckBox("Raster input is already linear")
        side.addWidget(self.linear)
        self.times = QLineEdit()
        self.times.setPlaceholderText("Shutter seconds, comma-separated")
        side.addWidget(self.times)
        self.profile = combo([])
        side.addWidget(self.profile)
        form = QFormLayout()
        self.ev = number(-10, 10, 0, 2)
        self.ev.setSingleStep(.25)
        form.addRow("Output exposure (EV)", self.ev)
        side.addLayout(form)
        note = label("Exports use originals without Edit recipes. Scopes show the displayed 8-bit preview. Radiance HDR preserves relative linear values and bypasses EV.")
        note.setWordWrap(True)
        side.addWidget(note)
        side.addWidget(button("Render new file…", self.save, True))
        right = QSplitter(Qt.Orientation.Vertical)
        self.title = label("Select sources in Library")
        preview = QWidget()
        stack = QVBoxLayout(preview)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.addWidget(self.title)
        self.viewer = ImageViewer()
        stack.addWidget(self.viewer)
        right.addWidget(preview)
        self.plot = ScientificPlot()
        right.addWidget(self.plot)
        right.setSizes([510, 300])
        split.addWidget(right)
        split.setSizes([320, 840])
        self.mode.currentIndexChanged.connect(self.options)
        self.options()

    def options(self):
        index = self.mode.currentIndex()
        self.hint.setText(["Develop the first frame to 16-bit sRGB.",
            "Warp the second frame onto the first. Uncovered borders are black.",
            "Blend local detail from different focus distances. Use a static subject.",
            "Use ≥2 shutter times at fixed aperture and ISO. Leave times blank for EXIF.",
            "Apply a saved checkerboard calibration to the first frame. Match lens, zoom and orientation."][index])
        self.align.setVisible(index in (2, 3))
        self.profile.setVisible(index == 4)
        self.times.setVisible(index == 3)

    def select(self):
        self.reset()
        self.photos = self.w.selected()
        self.files.addItems([p.filename for p in self.photos])
        if self.photos:
            self.files.setCurrentRow(0)
        repo = self.w.repository
        for key, title in repo.measurements("Optical Lab"):
            if repo.measurement(key)["result"].get("calibration"):
                self.profile.addItem(f"{key} · {title}", key)

    def reset(self):
        self.generation += 1
        self.photos = []
        self.profile.clear()
        self.files.clear()
        self.times.clear()
        self.viewer.clear()
        self.title.setText("Select sources in Library")
        self.plot.display({})

    def promote(self):
        index = self.files.currentRow()
        if index > 0:
            self.photos.insert(0, self.photos.pop(index))
            self.files.insertItem(0, self.files.takeItem(index))
            self.files.setCurrentRow(0)
            self.times.clear()

    def preview(self, index):
        if index < 0:
            return
        self.generation += 1
        generation = self.generation
        p = self.photos[index]
        def work(ctx):
            image = load_image(p.path, 1600)
            return image, scopes(image.rgb)
        def done(output):
            if generation != self.generation:
                return
            image, (parade, vector) = output
            self.title.setText(p.filename + "    /    " + image.representation)
            self.viewer.set_image(image.rgb, image.original_size)
            self.plot.display({"curves":[dict(title="RGB parade", x="Image columns", y="Code", scope="parade", data=parade),
                                         dict(title="Vectorscope", x="Cb", y="Cr", scope="vector", data=vector)]})
        self.w.tasks.submit(work, done, self.w.show_error)

    def capture(self):
        directory = QFileDialog.getExistingDirectory(self, "Capture one frame into a new folder here")
        if directory:
            self.w.run_task("Capturing…", lambda ctx: capture(directory), self.w.import_paths)

    def save(self):
        mode = self.mode.currentText()
        photos = list(self.photos)
        if not photos or mode == "Register" and len(photos)!=2:
            self.w.show_error("Select two photographs to register, or one or more for other operations.")
            return
        params = dict(align=self.align.isChecked(), linear=self.linear.isChecked(), ev=self.ev.value())
        filters = "16-bit TIFF (*.tif);;16-bit PNG (*.png)"
        if mode == "HDR merge":
            filters += ";;Radiance HDR (*.hdr)"
            if self.times.text().strip():
                try:
                    params["times"] = [float(t) for t in self.times.text().split(",")]
                    if len(params["times"]) != len(photos):
                        raise ValueError
                except ValueError:
                    self.w.show_error("Enter one shutter time per frame, in order.")
                    return
        if mode == "Lens correction":
            if not self.profile.currentData():
                self.w.show_error("Run a checkerboard calibration in Optical Lab first.")
                return
            params["profile"] = self.w.repository.measurement(self.profile.currentData())["result"]["calibration"]
        target, _ = QFileDialog.getSaveFileName(self, "Save as a new file", str(Path(photos[0].path).with_name(mode)), filters)
        if target:
            def done(path):
                if path.suffix.lower() != ".hdr":
                    self.w.import_paths([path])
                else:
                    self.w.message(f"Saved {path}")
            self.w.run_task("Rendering…", lambda ctx: render(photos, mode, target, context=ctx, **params), done)
