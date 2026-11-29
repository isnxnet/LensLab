from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QVBoxLayout

from lenslab.services.export import ExportOptions


class ExportDialog(QDialog):
    def __init__(self, count: int, settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Export {count} photograph{'s' if count != 1 else ''}")
        self.resize(560, 670)
        layout = QVBoxLayout(self)
        label = QLabel("Create processed copies · originals remain referenced by the library")
        label.setWordWrap(True)
        layout.addWidget(label)
        form = QFormLayout()
        self.folder = QLineEdit(settings.export_folder)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.choose_folder)
        folder_row.addWidget(browse)
        form.addRow("Destination", folder_row)
        self.format = QComboBox()
        self.format.addItems(["JPEG", "PNG", "TIFF", "WEBP"])
        form.addRow("Format", self.format)
        self.quality = QSpinBox()
        self.quality.setRange(1, 100)
        self.quality.setValue(settings.export_quality)
        form.addRow("JPEG / WebP quality", self.quality)
        self.resize_mode = QComboBox()
        self.resize_mode.addItems(["Original", "Maximum dimension", "Width", "Height", "Percentage"])
        form.addRow("Resize", self.resize_mode)
        self.resize_value = QSpinBox()
        self.resize_value.setRange(1, 30000)
        self.resize_value.setValue(2048)
        form.addRow("Size (px or %)", self.resize_value)
        self.suffix = QLineEdit("_edited")
        form.addRow("Filename suffix", self.suffix)
        self.metadata = QComboBox()
        self.metadata.addItems(["Remove all", "Preserve except GPS", "Preserve including GPS"])
        form.addRow("Metadata", self.metadata)
        self.remove_fields = QLineEdit()
        self.remove_fields.setPlaceholderText("Artist, Copyright, BodySerialNumber")
        form.addRow("Also remove EXIF fields", self.remove_fields)
        self.watermark = QLineEdit()
        self.watermark.setPlaceholderText("Optional watermark text")
        form.addRow("Watermark text", self.watermark)
        self.watermark_image = QLineEdit()
        image_row = QHBoxLayout()
        image_row.addWidget(self.watermark_image)
        browse_image = QPushButton("Image…")
        browse_image.clicked.connect(self.choose_image)
        image_row.addWidget(browse_image)
        form.addRow("Or watermark image", image_row)
        self.opacity = QSpinBox()
        self.opacity.setRange(0, 100)
        self.opacity.setValue(65)
        form.addRow("Watermark opacity (%)", self.opacity)
        self.mark_size = QSpinBox()
        self.mark_size.setRange(1, 50)
        self.mark_size.setValue(5)
        form.addRow("Watermark height (%)", self.mark_size)
        self.position = QComboBox()
        self.position.addItems(["Bottom right", "Bottom left", "Top right", "Top left", "Center"])
        form.addRow("Watermark position", self.position)
        layout.addLayout(form)
        note = QLabel("Outputs are 8-bit sRGB with an embedded sRGB profile. Alpha is composited over gray. Original ICC profiles are converted when readable; unsupported profiles fall back to RGB. RAW EXIF preservation is limited to metadata readable by Pillow. Existing destination names receive a numeric suffix.")
        note.setWordWrap(True)
        note.setObjectName("Muted")
        layout.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Export copies")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Export destination", self.folder.text())
        if folder:
            self.folder.setText(folder)

    def choose_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "Watermark image", "", "Images (*.png *.jpg *.webp *.bmp)")
        if path:
            self.watermark_image.setText(path)

    def options(self):
        return ExportOptions(format=self.format.currentText(), quality=self.quality.value(), resize_mode=self.resize_mode.currentText(),
                             resize_value=self.resize_value.value(), metadata=self.metadata.currentText(), suffix=self.suffix.text(),
                             remove_fields=tuple(t.strip() for t in self.remove_fields.text().split(",") if t.strip()),
                             watermark=self.watermark.text(), watermark_image=self.watermark_image.text(),
                             watermark_opacity=self.opacity.value(), watermark_size=self.mark_size.value(), watermark_position=self.position.currentText())
