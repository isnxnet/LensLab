from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QSplitter, QVBoxLayout, QWidget

from lenslab.ui.widgets.viewer import ImageViewer


class AnalyzeView(QWidget):
    analyze_requested = Signal()
    overlay_changed = Signal(str)
    roi_requested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 0)
        toolbar = QHBoxLayout()
        self.title = QLabel("Image laboratory")
        self.title.setObjectName("Heading")
        toolbar.addWidget(self.title)
        toolbar.addStretch()
        self.full_resolution = QCheckBox("Full-resolution analysis")
        self.full_resolution.setToolTip("Measure the complete rendered source instead of a standardized preview. Uses more memory; compare the same dimensions and settings.")
        toolbar.addWidget(self.full_resolution)
        run = QPushButton("Analyze selection")
        run.setObjectName("Primary")
        run.clicked.connect(self.analyze_requested)
        toolbar.addWidget(run)
        layout.addLayout(toolbar)
        controls = QHBoxLayout()
        self.overlay = QComboBox()
        self.overlay.addItems(["Original", "Clipping", "Highlights", "Shadows", "Zebras", "False color", "Focus peaking", "Sharpness map", "Noise map", "Saturation", "Color fringing"])
        self.overlay.currentTextChanged.connect(self.overlay_changed)
        self.overlay.setToolTip("Diagnostic overlays show measured code values and scene-dependent detail.")
        controls.addWidget(self.overlay)
        self.grid = QComboBox()
        self.grid.addItems(["None", "Thirds", "Golden ratio", "Grid", "Crosshair"])
        self.grid.setToolTip("Composition overlay")
        controls.addWidget(self.grid)
        self.roi = QPushButton("Select ROI")
        self.roi.setCheckable(True)
        self.roi.setToolTip("Drag a rectangle to measure a region of interest.")
        controls.addWidget(self.roi)
        fit = QPushButton("Fit")
        actual = QPushButton("100%")
        controls.addWidget(fit)
        controls.addWidget(actual)
        rotate = QPushButton("Rotate")
        rotate.setToolTip("Rotate only the viewing orientation. Measurements and exports use the source or saved editing recipe.")
        rotate.clicked.connect(lambda: self.viewer.rotate_preview())
        controls.addWidget(rotate)
        self.zoom = QComboBox()
        self.zoom.addItems(["25%", "50%", "100%", "200%", "400%"])
        self.zoom.setCurrentText("100%")
        self.zoom.activated.connect(lambda i: self.viewer.set_zoom(int(self.zoom.itemText(i).rstrip("%"))))
        controls.addWidget(self.zoom)
        controls.addStretch()
        layout.addLayout(controls)
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.viewer = ImageViewer()
        self.splitter.addWidget(self.viewer)
        self.histogram_panel = QWidget()
        hist_layout = QVBoxLayout(self.histogram_panel)
        hist_layout.setContentsMargins(0, 6, 0, 0)
        hist_controls = QHBoxLayout()
        hist_controls.addWidget(QLabel("Histogram"))
        self.channel = QComboBox()
        self.channel.addItems(["RGB channels", "Luminance", "Combined RGB", "Red", "Green", "Blue", "Hue", "Saturation"])
        hist_controls.addWidget(self.channel)
        self.log_scale = QCheckBox("Logarithmic")
        hist_controls.addWidget(self.log_scale)
        hist_controls.addStretch()
        self.representation = QLabel("Display-referred measurements · no sensor dynamic-range claim")
        self.representation.setObjectName("Muted")
        hist_controls.addWidget(self.representation)
        hist_layout.addLayout(hist_controls)
        self.plot = pg.PlotWidget(background="#171c24")
        self.plot.setMinimumHeight(120)
        self.plot.setLabel("bottom", "Display code value")
        self.plot.setLabel("left", "Pixels")
        self.plot.showGrid(x=False, y=True, alpha=0.12)
        hist_layout.addWidget(self.plot)
        self.splitter.addWidget(self.histogram_panel)
        self.splitter.setSizes([650, 200])
        layout.addWidget(self.splitter, 1)
        self.analysis = None
        self.channel.currentTextChanged.connect(self.update_histogram)
        self.log_scale.toggled.connect(self.update_histogram)
        self.grid.currentTextChanged.connect(self.set_grid)
        self.roi.toggled.connect(self.viewer.set_roi_mode)
        self.viewer.roi_selected.connect(self.roi_requested)
        fit.clicked.connect(self.viewer.fit_image)
        actual.clicked.connect(self.viewer.actual_size)

    def set_grid(self, text):
        self.viewer.grid = text
        self.viewer.viewport().update()

    def set_analysis(self, analysis):
        self.analysis = analysis
        self.update_histogram()

    def update_histogram(self, *_):
        self.plot.clear()
        if not self.analysis:
            return
        selected = self.channel.currentText()
        mapping = {"RGB channels": ["red", "green", "blue"], "Luminance": ["luminance"], "Combined RGB": ["rgb"], "Red": ["red"], "Green": ["green"], "Blue": ["blue"]}
        colors = {"red": "#ff7084", "green": "#80d6ad", "blue": "#74acff", "luminance": "#e3e9f1", "rgb": "#b89cf5"}
        if selected in ("Hue", "Saturation"):
            values = self.analysis["color"]["hue_histogram" if selected == "Hue" else "saturation_histogram"]
            points = np.linspace(0, 360 if selected == "Hue" else 255, len(values))
            self.plot.plot(points, np.log1p(values) if self.log_scale.isChecked() else values, pen=pg.mkPen("#91bcff", width=1.5))
        else:
            for channel in mapping[selected]:
                values = np.array(self.analysis["exposure"]["histogram"][channel])
                self.plot.plot(np.arange(256), np.log1p(values) if self.log_scale.isChecked() else values, pen=pg.mkPen(colors[channel], width=1.3))
        self.plot.setLabel("bottom", "Hue (degrees)" if selected == "Hue" else "Saturation" if selected == "Saturation" else "Display code value")
        self.plot.setLabel("left", "log(1 + count)" if self.log_scale.isChecked() else "Count")
