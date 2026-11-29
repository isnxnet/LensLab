from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from lenslab.core.image_loader import load_image
from lenslab.ui.widgets.viewer import ImageViewer


class FullscreenDialog(QDialog):
    error = Signal(str)

    def __init__(self, photos, index, initial, tasks, raw_preview=True, parent=None):
        super().__init__(parent)
        self.photos, self.index, self.tasks = photos, index, tasks
        self.raw_preview = raw_preview
        self.generation = 0
        self.workers = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.viewer = ImageViewer()
        self.viewer.set_image(initial.rgb, initial.original_size)
        self.viewer.full_resolution_requested.connect(self.full_resolution)
        layout.addWidget(self.viewer, 1)
        controls = QHBoxLayout()
        self.caption = QLabel(self.photos[index].filename)
        controls.addWidget(self.caption, 1)
        self.zoom = QLabel("")
        self.viewer.zoom_changed.connect(self.zoom.setText)
        controls.addWidget(self.zoom)
        for title, callback in (("Previous", lambda: self.navigate(-1)), ("Next", lambda: self.navigate(1)), ("Fit", self.viewer.fit_image),
                                ("100%", self.viewer.actual_size), ("Rotate preview", self.viewer.rotate_preview), ("Close", self.accept)):
            button = QPushButton(title)
            button.clicked.connect(callback)
            controls.addWidget(button)
        layout.addLayout(controls)
        for key, callback in (("Left", lambda: self.navigate(-1)), ("Right", lambda: self.navigate(1)), ("F", self.viewer.fit_image),
                              ("Z", self.viewer.toggle_actual), ("Space", self.accept)):
            action = QAction(self)
            action.setShortcut(QKeySequence(key))
            action.triggered.connect(callback)
            self.addAction(action)

    def navigate(self, step):
        self.index = max(0, min(len(self.photos) - 1, self.index + step))
        self.load(False)

    def full_resolution(self):
        self.load(True)

    def load(self, full):
        self.generation += 1
        generation, photo = self.generation, self.photos[self.index]
        self.caption.setText("Loading " + photo.filename + "…")
        def done(loaded):
            if generation == self.generation and self.isVisible():
                self.viewer.set_image(loaded.rgb, loaded.original_size, preserve=full)
                self.caption.setText(photo.filename + " · " + loaded.representation)
        worker = self.tasks.submit(lambda ctx: load_image(photo.path, None if full else 1600, raw_preview=self.raw_preview and not full), done, self.error.emit)
        self.workers.append(worker)

    def release(self):
        self.generation += 1
        for worker in self.workers:
            worker.context.cancelled.set()
        self.workers.clear()
        self.viewer.clear()
