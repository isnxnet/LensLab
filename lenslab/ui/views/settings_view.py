from __future__ import annotations

from dataclasses import asdict

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget

from lenslab.config import Settings


class SettingsView(QWidget):
    saved = Signal(object)
    error = Signal(str)

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        layout = QVBoxLayout(self)
        title = QLabel("Studio preferences")
        title.setObjectName("Heading")
        layout.addWidget(title)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        groups = QVBoxLayout(content)
        self.controls = {}
        def group(title):
            box = QGroupBox(title)
            form = QFormLayout(box)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            groups.addWidget(box)
            return form
        appearance = group("Appearance and folders")
        self.add_combo(appearance, "theme", "Theme", ["dark", "light"])
        self.add_text(appearance, "accent", "Accent HEX color")
        self.add_text(appearance, "import_folder", "Default import folder", folder=True)
        self.add_text(appearance, "export_folder", "Default export folder", folder=True)
        self.add_spin(appearance, "thumbnail_size", "Thumbnail size (px)", 80, 360)
        self.add_combo(appearance, "units", "Pixel coordinates", ["pixels", "normalized"])
        analysis = group("Measurement settings")
        self.add_spin(analysis, "analysis_size", "Analysis maximum dimension (px)", 256, 8192)
        self.add_spin(analysis, "shadow_threshold", "Shadow clipping threshold", 0, 254)
        self.add_spin(analysis, "highlight_threshold", "Highlight clipping threshold", 1, 255)
        self.add_spin(analysis, "region_grid", "Sharpness grid divisions", 2, 16)
        self.add_spin(analysis, "palette_size", "Dominant palette colors", 3, 12)
        self.add_spin(analysis, "noise_confidence", "Minimum noise confidence", 0, 1, floating=True)
        weights = group("Technical review weights · 0 disables a category")
        self.weight_controls = {}
        for key in Settings().quality_weights:
            spin = QDoubleSpinBox()
            spin.setRange(0, 10)
            spin.setSingleStep(0.5)
            spin.setValue(settings.quality_weights.get(key, 0))
            weights.addRow(key.title(), spin)
            self.weight_controls[key] = spin
        storage = group("Cache, RAW and export")
        self.add_text(storage, "cache_location", "Thumbnail cache folder (blank = system)", folder=True)
        self.add_spin(storage, "cache_limit_mb", "Thumbnail cache limit (MB)", 16, 65536)
        raw = QCheckBox("Use embedded RAW previews for browsing")
        raw.setChecked(settings.raw_preview)
        storage.addRow(raw)
        self.controls["raw_preview"] = raw
        self.add_spin(storage, "export_quality", "Default JPEG / WebP quality", 1, 100)
        text = QLabel("Changing analysis settings clears cached photo measurements. Analyze uses rendered RGB and Edit exports 8-bit sRGB. Use Studio for 16-bit output and Sensor for Bayer measurements. Saved lab sessions are kept.")
        text.setObjectName("Muted")
        text.setWordWrap(True)
        groups.addWidget(text)
        groups.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)
        row = QHBoxLayout()
        reset = QPushButton("Reset preferences")
        reset.clicked.connect(self.reset)
        save = QPushButton("Save preferences")
        save.setObjectName("Primary")
        save.clicked.connect(self.save)
        row.addWidget(reset)
        row.addStretch()
        row.addWidget(save)
        layout.addLayout(row)

    def add_combo(self, form, key, label, options):
        widget = QComboBox()
        widget.addItems(options)
        widget.setCurrentText(getattr(self.settings, key))
        self.controls[key] = widget
        form.addRow(label, widget)

    def add_text(self, form, key, label, folder=False):
        edit = QLineEdit(str(getattr(self.settings, key)))
        self.controls[key] = edit
        if folder:
            row = QHBoxLayout()
            row.addWidget(edit)
            browse = QPushButton("Browse…")
            browse.clicked.connect(lambda: self.browse_folder(edit))
            row.addWidget(browse)
            form.addRow(label, row)
        else:
            form.addRow(label, edit)

    def browse_folder(self, edit):
        folder = QFileDialog.getExistingDirectory(self, "Choose folder", edit.text())
        if folder:
            edit.setText(folder)

    def add_spin(self, form, key, label, low, high, floating=False):
        widget = QDoubleSpinBox() if floating else QSpinBox()
        widget.setRange(low, high)
        if floating:
            widget.setSingleStep(0.05)
        widget.setValue(getattr(self.settings, key))
        self.controls[key] = widget
        form.addRow(label, widget)

    def values(self):
        values = asdict(self.settings)
        for key, widget in self.controls.items():
            values[key] = widget.isChecked() if isinstance(widget, QCheckBox) else widget.currentText() if isinstance(widget, QComboBox) else widget.text() if isinstance(widget, QLineEdit) else widget.value()
        values["quality_weights"] = {key: control.value() for key, control in self.weight_controls.items()}
        return Settings(**values)

    def save(self):
        try:
            settings = self.values()
            settings.validate()
            settings.save()
            self.settings = settings
            self.saved.emit(settings)
        except (OSError, ValueError) as error:
            self.error.emit(str(error))

    def reset(self):
        defaults = Settings()
        for key, widget in self.controls.items():
            value = getattr(defaults, key)
            if isinstance(widget, QCheckBox):
                widget.setChecked(value)
            elif isinstance(widget, QComboBox):
                widget.setCurrentText(value)
            elif isinstance(widget, QLineEdit):
                widget.setText(str(value))
            else:
                widget.setValue(value)
        for key, control in self.weight_controls.items():
            control.setValue(defaults.quality_weights[key])
