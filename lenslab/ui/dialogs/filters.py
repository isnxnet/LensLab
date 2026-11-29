from __future__ import annotations

from dataclasses import asdict

from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLineEdit, QSpinBox

from lenslab.library.models import LibraryFilter


class FilterDialog(QDialog):
    def __init__(self, filters: LibraryFilter, photos, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Filter photographs")
        self.resize(420, 450)
        self.original = filters
        form = QFormLayout(self)
        self.controls = {}
        for key, caption in (("camera", "Camera"), ("lens", "Lens"), ("file_type", "File type")):
            combo = QComboBox()
            combo.addItem("Any", "")
            meta_key = "file_format" if key == "file_type" else key
            values = sorted({str(p.metadata[meta_key]) for p in photos if p.metadata.get(meta_key)})
            for value in values:
                combo.addItem(value, value)
            index = combo.findData(getattr(filters, key))
            combo.setCurrentIndex(max(0, index))
            form.addRow(caption, combo)
            self.controls[key] = combo
        rating = QSpinBox()
        rating.setRange(0, 5)
        rating.setValue(filters.min_rating)
        form.addRow("Minimum rating", rating)
        self.controls["min_rating"] = rating
        for key, caption in (("date_from", "From capture date"), ("date_to", "To capture date")):
            edit = QLineEdit(getattr(filters, key))
            edit.setPlaceholderText("YYYY-MM-DD (blank = any)")
            form.addRow(caption, edit)
            self.controls[key] = edit
        for key, caption in (("iso_min", "Minimum ISO"), ("iso_max", "Maximum ISO"), ("focal_min", "Minimum focal length (mm)"), ("focal_max", "Maximum focal length (mm)")):
            spin = QDoubleSpinBox()
            spin.setRange(0, 10_000_000)
            spin.setSpecialValueText("Any")
            spin.setValue(getattr(filters, key) or 0)
            form.addRow(caption, spin)
            self.controls[key] = spin
        issue = QComboBox()
        issue.addItems(["", "highlight clipping", "shadow clipping", "Low measured edge", "noise", "resolution", "corner"])
        issue.setCurrentText(filters.issue)
        form.addRow("Detected issue", issue)
        self.controls["issue"] = issue
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Reset)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.Reset).clicked.connect(self.reset)
        form.addRow(buttons)

    def reset(self):
        for control in self.controls.values():
            if isinstance(control, QComboBox):
                control.setCurrentIndex(0)
            elif isinstance(control, QLineEdit):
                control.clear()
            else:
                control.setValue(0)

    def result_filter(self):
        values = asdict(self.original)
        for key, control in self.controls.items():
            values[key] = control.currentData() if key in ("camera", "lens", "file_type") else control.currentText() if isinstance(control, QComboBox) else control.text().strip() if isinstance(control, QLineEdit) else control.value()
            if key in ("iso_min", "iso_max", "focal_min", "focal_max") and values[key] == 0:
                values[key] = None
        from datetime import date
        for key in ("date_from", "date_to"):
            if values[key]:
                date.fromisoformat(values[key])
        if values["date_from"] and values["date_to"] and values["date_from"] > values["date_to"]:
            raise ValueError("The date range ends before it starts.")
        return LibraryFilter(**values)
