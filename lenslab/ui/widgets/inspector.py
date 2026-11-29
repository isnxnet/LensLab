from __future__ import annotations

import json

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from lenslab.core.metadata import human_value


class Inspector(QTabWidget):
    organization_changed = Signal(object)
    text_saved = Signal(str, str)
    metadata_export_requested = Signal()
    palette_export_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(265)
        info = QWidget()
        layout = QVBoxLayout(info)
        layout.setContentsMargins(12, 10, 12, 10)
        self.filename = QLabel("No photograph selected")
        self.filename.setWordWrap(True)
        self.filename.setStyleSheet("font-weight: 600; font-size: 14px")
        layout.addWidget(self.filename)
        self.metadata_tree = QTreeWidget()
        self.metadata_tree.setHeaderLabels(["Property", "Value"])
        self.metadata_tree.setColumnWidth(0, 115)
        self.metadata_tree.setRootIsDecorated(False)
        layout.addWidget(self.metadata_tree, 1)
        row = QHBoxLayout()
        copy = QPushButton("Copy")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(json.dumps(self.metadata, indent=2, ensure_ascii=False)))
        export = QPushButton("Export metadata")
        export.clicked.connect(self.metadata_export_requested)
        row.addWidget(copy)
        row.addWidget(export)
        layout.addLayout(row)
        self.addTab(info, "Metadata")
        analysis_widget = QWidget()
        measures = QVBoxLayout(analysis_widget)
        self.score = QLabel("Not analyzed")
        self.score.setObjectName("Metric")
        measures.addWidget(self.score)
        caption = QLabel("Technical review aid · scene dependent")
        caption.setObjectName("Muted")
        measures.addWidget(caption)
        self.measurements = QTreeWidget()
        self.measurements.setHeaderLabels(["Measurement", "Value"])
        self.measurements.setColumnWidth(0, 155)
        measures.addWidget(self.measurements, 1)
        self.issues = QLabel("Analyze a photograph to see measurements and review suggestions.")
        self.issues.setWordWrap(True)
        self.issues.setObjectName("Muted")
        measures.addWidget(self.issues)
        self.palette_layout = QHBoxLayout()
        measures.addLayout(self.palette_layout)
        palette_export = QPushButton("Export palette")
        palette_export.clicked.connect(self.palette_export_requested)
        measures.addWidget(palette_export)
        self.addTab(analysis_widget, "Analysis")
        organize = QWidget()
        org = QVBoxLayout(organize)
        form = QFormLayout()
        self.rating = QComboBox()
        self.rating.addItems(["Unrated", "★", "★★", "★★★", "★★★★", "★★★★★"])
        form.addRow("Rating", self.rating)
        self.favorite = QCheckBox("Favorite")
        form.addRow(self.favorite)
        self.flag = QComboBox()
        self.flag.addItems(["review", "accepted", "rejected"])
        form.addRow("Flag", self.flag)
        self.tags = QLineEdit()
        self.tags.setPlaceholderText("landscape, travel, portfolio")
        form.addRow("Tags", self.tags)
        org.addLayout(form)
        org.addWidget(QLabel("Private notes"))
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Notes stay in the local library.")
        org.addWidget(self.notes, 1)
        save = QPushButton("Save tags and notes")
        save.clicked.connect(lambda: self.text_saved.emit(self.tags.text(), self.notes.toPlainText()))
        org.addWidget(save)
        help_label = QLabel("Ratings, favorites and flags apply to all selected photos. Tags and notes apply to the current photo.")
        help_label.setWordWrap(True)
        help_label.setObjectName("Muted")
        org.addWidget(help_label)
        self.addTab(organize, "Organize")
        self.rating.activated.connect(lambda n: self.organization_changed.emit({"rating": n}))
        self.favorite.clicked.connect(lambda value: self.organization_changed.emit({"favorite": value}))
        self.flag.activated.connect(lambda: self.organization_changed.emit({"flag": self.flag.currentText()}))
        self.metadata = {}
        self.current_analysis = None

    def set_photo(self, photo):
        self.metadata = photo.metadata if photo else {}
        self.filename.setText(photo.filename if photo else "No photograph selected")
        self.metadata_tree.clear()
        if photo:
            fields = [("make", "Manufacturer"), ("camera", "Camera"), ("lens_make", "Lens maker"), ("lens", "Lens"), ("captured", "Capture date"), ("iso", "ISO"), ("aperture", "Aperture"),
                      ("shutter", "Shutter"), ("exposure_bias", "Exposure bias"), ("focal_length", "Focal length"), ("focal_35mm", "35mm equivalent"), ("exposure_program", "Exposure program"),
                      ("metering", "Metering mode"), ("white_balance", "White balance"), ("flash", "Flash"), ("width", "Width"), ("height", "Height"), ("bit_depth", "Source bit depth"),
                      ("color_space", "Color space"), ("file_format", "Format"), ("file_size", "File size"), ("gps", "GPS coordinates"), ("software", "Software")]
            for key, label in fields:
                item = QTreeWidgetItem([label, human_value(key, self.metadata.get(key))])
                item.setToolTip(1, item.text(1))
                self.metadata_tree.addTopLevelItem(item)
            self.rating.setCurrentIndex(photo.rating)
            self.favorite.setChecked(photo.favorite)
            self.flag.setCurrentText(photo.flag)
            self.tags.setText(photo.tags)
            self.notes.setPlainText(photo.notes)
        self.widget(2).setEnabled(photo is not None)

    def set_analysis(self, analysis):
        self.current_analysis = analysis
        self.measurements.clear()
        while self.palette_layout.count():
            item = self.palette_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not analysis:
            self.score.setText("Not analyzed")
            self.issues.setText("Analyze a photograph to see measured characteristics.")
            return
        score = analysis["quality"]["score"]
        self.score.setText(f"{score:.1f} / 100" if score is not None else "Score disabled")
        definitions = {
            "Exposure": ("exposure", [("mean", "Mean code value", "Rec.709 weighted display RGB values, range 0–255."), ("median", "Median code value", "Half the pixels are above and half below this value."), ("shadow_pct", "Shadow clipping %", "Pixels at or below the configured luminance threshold."), ("highlight_pct", "Highlight clipping %", "Pixels at or above the configured luminance threshold."), ("any_channel_highlight_pct", "Any channel clipped %", "At least one RGB channel reaches the highlight threshold."), ("tonal_spread", "P99 − P01", "Display code spread; not sensor dynamic range."), ("contrast", "RMS contrast", "Standard deviation divided by 255.")]),
            "Sharpness": ("sharpness", [("laplacian", "Laplacian variance", "Detail energy; increases with sharp edges and also noise."), ("tenengrad", "Tenengrad", "Mean squared Sobel gradient; compare consistent image sizes and subjects."), ("edge_density", "Edge density", "Fraction of Canny edge pixels."), ("center", "Center detail", "Laplacian variance in the center quarter."), ("corner_mean", "Corner detail", "Average Laplacian variance in corner patches."), ("uniformity", "Detail uniformity", "Min/max center and corner detail ratio; scene content affects it."), ("local_contrast", "Local contrast", "Standard deviation of the Gaussian high-pass residual."), ("high_frequency_fraction", "High-frequency energy", "Windowed FFT energy above a radial frequency cutoff.")]),
            "Noise estimate": ("noise", [("luminance_sigma", "Luma σ (code units)", "MAD-based diagonal Haar estimate in flat, unclipped regions."), ("chroma_sigma", "Chroma σ", "Mean Cr/Cb residual estimate in the same patches."), ("snr_db", "Estimated SNR (dB)", "Mean patch code level divided by estimated noise; processed-image estimate."), ("confidence", "Patch confidence", "Evidence from patch count, flat coverage and estimate consistency."), ("flat_fraction", "Flat patch fraction", "Fraction of sampled patches satisfying the flatness criterion.")]),
            "Color": ("color", [("colorfulness", "Colorfulness", "Opponent-color metric; descriptive, not a quality score."), ("saturation_mean", "Mean saturation", "Average HSV saturation."), ("warm_fraction", "Warm hue fraction", "Saturation-weighted warm hues; not scene color temperature."), ("cool_fraction", "Cool hue fraction", "Saturation-weighted cool hues."), ("highly_saturated_pct", "Highly saturated %", "Pixels with HSV saturation at least 230/255.")])}
        for label, (section, fields) in definitions.items():
            root = QTreeWidgetItem([label])
            self.measurements.addTopLevelItem(root)
            for key, caption, tip in fields:
                value = analysis[section][key]
                item = QTreeWidgetItem([caption, "Unavailable" if value is None else f"{value:.3f}" if isinstance(value, (int, float)) else str(value)])
                item.setToolTip(0, tip)
                root.addChild(item)
            root.setExpanded(True)
        details = QTreeWidgetItem(["Channel clipping & percentiles"])
        self.measurements.addTopLevelItem(details)
        for name, values in analysis["exposure"]["channel_clipping"].items():
            for label, value in values.items():
                details.addChild(QTreeWidgetItem([f"{name.title()} {label.replace('_pct', '').replace('_', ' ')} %", f"{value:.3f}"]))
        for key, value in analysis["exposure"]["percentiles"].items():
            details.addChild(QTreeWidgetItem([key.upper() + " luminance", f"{value:.3f}"]))
        for name, value in zip(("Red", "Green", "Blue"), analysis["color"]["channel_means"]):
            details.addChild(QTreeWidgetItem([name + " mean", f"{value:.3f}"]))
        self.issues.setText("\n\n".join(analysis["quality"]["issues"]) or "No configured heuristic thresholds were exceeded. This does not establish correct focus or exposure.")
        for color in analysis["color"]["palette"]:
            swatch = QPushButton("")
            swatch.setMinimumSize(26, 26)
            swatch.setMaximumWidth(50)
            swatch.setStyleSheet(f"background:{color['hex']};border:1px solid #65748a;border-radius:4px;padding:0")
            swatch.setToolTip(f"{color['hex']} · RGB {color['rgb']} · {color['fraction']:.1%}\nClick to copy HEX")
            swatch.clicked.connect(lambda _, c=color: QApplication.clipboard().setText(c["hex"]))
            self.palette_layout.addWidget(swatch)
