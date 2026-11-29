from __future__ import annotations

import pyqtgraph as pg
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class StatisticsView(QWidget):
    refresh_requested = Signal(bool)
    csv_requested = Signal()
    png_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.statistics = None
        layout = QVBoxLayout(self)
        heading = QHBoxLayout()
        title = QLabel("Your photography, in numbers")
        title.setObjectName("Heading")
        heading.addWidget(title)
        heading.addStretch()
        refresh = QPushButton("Refresh statistics")
        refresh.clicked.connect(lambda: self.refresh_requested.emit(self.selection_only.isChecked()))
        heading.addWidget(refresh)
        layout.addLayout(heading)
        self.summary = QLabel("Import photographs to explore your shooting habits.")
        self.summary.setObjectName("Metric")
        layout.addWidget(self.summary)
        controls = QHBoxLayout()
        self.chart = QComboBox()
        self.chart.addItems(["File type", "Camera", "Lens", "ISO", "Aperture", "Shutter speed", "Focal length", "Capture day", "Capture month", "Capture year", "Capture hour", "Orientation", "Rating", "Technical quality", "Camera settings", "Storage by format", "Sharpness by aperture", "Noise by ISO"])
        self.chart.currentTextChanged.connect(self.render_chart)
        controls.addWidget(self.chart)
        self.selection_only = QCheckBox("Selected photos only")
        self.selection_only.toggled.connect(self.refresh_requested)
        controls.addWidget(self.selection_only)
        controls.addStretch()
        csv = QPushButton("Export CSV")
        csv.clicked.connect(self.csv_requested)
        controls.addWidget(csv)
        png = QPushButton("Save chart PNG")
        png.clicked.connect(self.png_requested)
        controls.addWidget(png)
        layout.addLayout(controls)
        self.plot = pg.PlotWidget(background="#171c24")
        self.plot.showGrid(x=False, y=True, alpha=0.12)
        layout.addWidget(self.plot, 1)
        note = QLabel("Statistics follow the current Library filters, including camera, lens, dates, album, file type and rating. Correlations across uncontrolled photographs are affected by scene content, rendering and shooting conditions; they do not establish causation. Noise/ISO and sharpness/aperture plots use analyzed photographs only.")
        note.setWordWrap(True)
        note.setObjectName("Muted")
        layout.addWidget(note)

    def set_statistics(self, statistics):
        self.statistics = statistics
        self.summary.setText(f"{statistics['total']:,} photos    ·    {statistics['bytes'] / 1024 ** 3:.2f} GB referenced")
        self.render_chart()

    def render_chart(self, *_):
        self.plot.clear()
        if not self.statistics:
            return
        label = self.chart.currentText()
        keys = {"Storage by format": "storage", "Sharpness by aperture": "sharpness_by_aperture", "Noise by ISO": "noise_by_iso"}
        values = self.statistics[keys[label]] if label in keys else self.statistics["counts"][label]
        def sort_key(pair):
            try:
                return (0, float(pair[0]))
            except ValueError:
                return (1, pair[0])
        items = sorted(values.items(), key=sort_key)
        if label in ("Camera settings", "Camera", "Lens"):
            items = sorted(items, key=lambda pair: pair[1], reverse=True)[:30]
        positions = list(range(len(items)))
        heights = [v / 1024 ** 2 if label == "Storage by format" else v for _, v in items]
        bar = pg.BarGraphItem(x=positions, height=heights, width=0.65, brush="#73acff", pen=None)
        self.plot.addItem(bar)
        self.plot.getAxis("bottom").setTicks([[(i, str(k)[:28]) for i, (k, _) in enumerate(items)]])
        self.plot.setLabel("left", "MB" if label == "Storage by format" else "Laplacian variance" if label == "Sharpness by aperture" else "Estimated σ" if label == "Noise by ISO" else "Photos")
        self.plot.setTitle(label if items else f"{label} · no comparable measurements available")
        self.plot.enableAutoRange()
