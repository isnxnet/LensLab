from __future__ import annotations

import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QLabel, QPushButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget


class ToolsView(QWidget):
    action_requested = Signal(str)
    experiment_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        title = QLabel("Photography tools")
        title.setObjectName("Heading")
        layout.addWidget(title)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        workflow = QWidget()
        groups = QVBoxLayout(workflow)
        def group(title, description, actions):
            box = QGroupBox(title)
            content = QVBoxLayout(box)
            text = QLabel(description)
            text.setWordWrap(True)
            text.setObjectName("Muted")
            content.addWidget(text)
            row = QHBoxLayout()
            for caption, key in actions:
                button = QPushButton(caption)
                button.clicked.connect(lambda _, a=key: self.action_requested.emit(a))
                row.addWidget(button)
            row.addStretch()
            content.addLayout(row)
            groups.addWidget(box)
        group("Review and cull", "Analyze selected photos, inspect detected issues, and review similar shots manually. Ratings and flags are never assigned by an algorithm.",
              [("Analyze selected / library", "analyze"), ("Exact duplicates", "duplicates_exact"), ("Similar photographs", "duplicates_near"), ("Burst groups", "bursts")])
        group("Batch operations", "Conversion and export use saved adjustment recipes. Renaming and moving originals require a preview or an explicit confirmation.",
              [("Convert / export", "export"), ("Rename originals…", "rename"), ("Move to review folder…", "move"), ("Contact sheet", "contact")])
        group("Image extraction", "Extract from the current oriented source at full resolution. RAW preview extraction uses the embedded preview when one exists.",
              [("Export crop", "crop"), ("RGB channel", "channel"), ("Grayscale copy", "grayscale"), ("RAW preview", "raw_preview"), ("Diagnostic map", "heatmap")])
        group("Scientific reports", "Reports use actual measured results. HTML reports include metadata, a preview, histogram, detail map and palette. Numerical exports retain reproducible measurements.",
              [("HTML / PDF report", "report"), ("Analysis JSON / CSV", "analysis_export"), ("Metadata JSON / CSV / TXT", "metadata_export")])
        groups.addStretch()
        tabs.addTab(workflow, "Workflow")
        lab = QWidget()
        lab_layout = QVBoxLayout(lab)
        note = QLabel("CONTROLLED-SERIES LABORATORY\nUse the same target, framing, focus, lighting and processing throughout each series. Vignetting requires an evenly illuminated uniform target. Color-fringing overlays are experimental candidates, not a calibrated chromatic-aberration measurement.")
        note.setWordWrap(True)
        note.setObjectName("Muted")
        lab_layout.addWidget(note)
        row = QHBoxLayout()
        self.experiment = QComboBox()
        self.experiment.addItems(["Aperture sharpness", "ISO noise", "Focal length detail", "Vignetting · uniform target"])
        row.addWidget(self.experiment)
        run = QPushButton("Measure selected set")
        run.clicked.connect(lambda: self.experiment_requested.emit(self.experiment.currentText()))
        row.addWidget(run)
        self.use_roi = QCheckBox("Use Analyze ROI")
        self.use_roi.setToolTip("Apply the current Analyze region, in normalized source coordinates, to every photograph in the controlled set.")
        row.addWidget(self.use_roi)
        export = QPushButton("Export measurements CSV")
        export.clicked.connect(lambda: self.action_requested.emit("experiment_csv"))
        row.addWidget(export)
        png = QPushButton("Save plot PNG")
        png.clicked.connect(lambda: self.action_requested.emit("experiment_png"))
        row.addWidget(png)
        lab_layout.addLayout(row)
        self.lab_plot = pg.PlotWidget(background="#171c24")
        self.lab_plot.showGrid(x=True, y=True, alpha=0.15)
        self.lab_plot.addLegend()
        lab_layout.addWidget(self.lab_plot, 1)
        self.lab_summary = QLabel("Select a controlled series in Library, then measure the set. Analysis uses the global resolution and region settings.")
        self.lab_summary.setWordWrap(True)
        lab_layout.addWidget(self.lab_summary)
        tabs.addTab(lab, "Lens & camera lab")
        storage = QWidget()
        storage_layout = QVBoxLayout(storage)
        self.storage_summary = QLabel("Refresh to inspect library and cache storage.")
        self.storage_summary.setWordWrap(True)
        self.storage_summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        storage_layout.addWidget(self.storage_summary)
        for caption, key in (("Refresh storage report", "storage"), ("Clear thumbnail cache", "clear_thumbnails"), ("Clear cached analysis", "clear_analysis"), ("Refresh imported folders", "refresh"), ("Relink missing photograph…", "relink")):
            button = QPushButton(caption)
            button.clicked.connect(lambda _, a=key: self.action_requested.emit(a))
            storage_layout.addWidget(button)
        storage_layout.addStretch()
        tabs.addTab(storage, "Storage & sources")
