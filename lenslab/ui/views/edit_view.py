from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSlider, QSplitter, QVBoxLayout, QWidget

from lenslab.editing.adjustments import Adjustments
from lenslab.editing.history import EditHistory
from lenslab.ui.widgets.viewer import ImageViewer


class EditView(QWidget):
    recipe_changed = Signal(object)
    preset_save_requested = Signal()
    preset_apply_requested = Signal(str)

    PARAMETERS = [("exposure", "Exposure (stops)", -50, 50, 10), ("brightness", "Brightness", -100, 100, 1),
                  ("contrast", "Contrast", -100, 100, 1), ("highlights", "Highlights", -100, 100, 1), ("shadows", "Shadows", -100, 100, 1),
                  ("saturation", "Saturation", -100, 100, 1), ("vibrance", "Vibrance", -100, 100, 1), ("gamma", "Gamma", 10, 300, 100),
                  ("temperature", "Temperature balance", -100, 100, 1), ("tint", "Tint balance", -100, 100, 1), ("sharpness", "Sharpness", 0, 100, 1),
                  ("luminance_nr", "Luminance smoothing", 0, 100, 1), ("color_nr", "Color smoothing", 0, 100, 1)]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.adjustments = Adjustments()
        self.history = EditHistory(self.adjustments.to_dict())
        self.loading = False
        self.photo_id = None
        self.last_roi = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(180)
        self.timer.timeout.connect(self.commit)
        layout = QVBoxLayout(self)
        toolbar = QHBoxLayout()
        title = QLabel("Develop")
        title.setObjectName("Heading")
        toolbar.addWidget(title)
        toolbar.addStretch()
        self.before = QCheckBox("Before")
        self.before.toggled.connect(lambda: self.recipe_changed.emit(self.adjustments.to_dict()))
        toolbar.addWidget(self.before)
        undo, redo, reset = QPushButton("Undo"), QPushButton("Redo"), QPushButton("Reset all")
        undo.clicked.connect(self.undo)
        redo.clicked.connect(self.redo)
        reset.clicked.connect(lambda: self.apply_recipe(Adjustments().to_dict()))
        for button in (undo, redo, reset):
            toolbar.addWidget(button)
        layout.addLayout(toolbar)
        split = QSplitter()
        self.viewer = ImageViewer()
        split.addWidget(self.viewer)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        panel = QWidget()
        controls = QVBoxLayout(panel)
        controls.setSpacing(10)
        self.sliders = {}
        for key, label, low, high, factor in self.PARAMETERS:
            row = QHBoxLayout()
            caption = QLabel(label)
            row.addWidget(caption)
            row.addStretch()
            value_label = QLabel("0")
            value_label.setObjectName("Muted")
            row.addWidget(value_label)
            reset_one = QPushButton("↺")
            reset_one.setFixedWidth(28)
            reset_one.setToolTip(f"Reset {label.lower()}")
            reset_one.clicked.connect(lambda _, k=key, f=factor: self.sliders[k].setValue(round(getattr(Adjustments(), k) * f)))
            row.addWidget(reset_one)
            controls.addLayout(row)
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(low, high)
            slider.setValue(round(getattr(self.adjustments, key) * factor))
            slider.valueChanged.connect(lambda value, k=key, f=factor, label=value_label: self.parameter_changed(k, value / f, label))
            slider.sliderReleased.connect(self.commit)
            self.sliders[key] = slider
            value_label.setText(f"{getattr(self.adjustments, key):g}")
            controls.addWidget(slider)
        self.grayscale = QCheckBox("Grayscale")
        self.grayscale.toggled.connect(lambda value: self.parameter_changed("grayscale", value))
        controls.addWidget(self.grayscale)
        row = QHBoxLayout()
        for label, callback in (("Rotate ↻", self.rotate), ("Flip ↔", lambda: self.toggle("flip_h")), ("Flip ↕", lambda: self.toggle("flip_v"))):
            button = QPushButton(label)
            button.clicked.connect(callback)
            row.addWidget(button)
        controls.addLayout(row)
        self.crop_select = QPushButton("Select crop on original")
        self.crop_select.setCheckable(True)
        self.crop_select.toggled.connect(self.viewer.set_roi_mode)
        controls.addWidget(self.crop_select)
        crop_row = QHBoxLayout()
        crop = QPushButton("Apply crop")
        crop.clicked.connect(self.apply_crop)
        clear_crop = QPushButton("Clear crop")
        clear_crop.clicked.connect(lambda: self.parameter_changed("crop", None))
        crop_row.addWidget(crop)
        crop_row.addWidget(clear_crop)
        controls.addLayout(crop_row)
        self.viewer.roi_selected.connect(self.set_crop_roi)
        self.presets = QComboBox()
        self.presets.addItem("Choose preset…")
        self.presets.activated.connect(lambda i: self.preset_apply_requested.emit(self.presets.itemText(i)) if i else None)
        controls.addWidget(self.presets)
        save_preset = QPushButton("Save adjustment preset")
        save_preset.clicked.connect(self.preset_save_requested)
        controls.addWidget(save_preset)
        help_text = QLabel("Edits are saved in your library. Export creates an 8-bit sRGB copy at full source resolution. Temperature and tint are visual adjustments. Crop coordinates refer to the oriented original.")
        help_text.setWordWrap(True)
        help_text.setObjectName("Muted")
        controls.addWidget(help_text)
        controls.addStretch()
        scroll.setWidget(panel)
        scroll.setMinimumWidth(260)
        split.addWidget(scroll)
        split.setSizes([850, 280])
        layout.addWidget(split)

    def set_photo(self, photo_id, recipe):
        if self.photo_id is not None and self.timer.isActive():
            self.commit()
        self.photo_id = photo_id
        self.adjustments = Adjustments.from_dict(recipe)
        self.history = EditHistory(self.adjustments.to_dict())
        self.last_roi = None
        self.sync_controls()

    def sync_controls(self):
        self.loading = True
        for key, _, _, _, factor in self.PARAMETERS:
            self.sliders[key].setValue(round(getattr(self.adjustments, key) * factor))
        self.grayscale.setChecked(self.adjustments.grayscale)
        self.loading = False

    def parameter_changed(self, key, value, label=None):
        if label:
            label.setText(f"{value:g}")
        if not self.loading:
            setattr(self.adjustments, key, value)
            self.timer.start()

    def commit(self):
        self.timer.stop()
        if self.photo_id is None:
            return
        self.history.push(self.adjustments.to_dict())
        self.recipe_changed.emit(self.adjustments.to_dict())

    def apply_recipe(self, recipe):
        self.adjustments = Adjustments.from_dict(recipe)
        self.sync_controls()
        self.commit()

    def undo(self):
        self.timer.stop()
        self.adjustments = Adjustments.from_dict(self.history.undo())
        self.sync_controls()
        self.recipe_changed.emit(self.adjustments.to_dict())

    def redo(self):
        self.timer.stop()
        self.adjustments = Adjustments.from_dict(self.history.redo())
        self.sync_controls()
        self.recipe_changed.emit(self.adjustments.to_dict())

    def rotate(self):
        self.parameter_changed("rotation", (self.adjustments.rotation + 90) % 360)

    def toggle(self, key):
        self.parameter_changed(key, not getattr(self.adjustments, key))

    def set_crop_roi(self, roi):
        self.last_roi = roi

    def apply_crop(self):
        if self.last_roi:
            self.parameter_changed("crop", self.last_roi)
            self.crop_select.setChecked(False)
