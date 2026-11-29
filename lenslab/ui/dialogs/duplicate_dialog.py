from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton, QSplitter, QTreeWidget, QTreeWidgetItem, QVBoxLayout

from lenslab.core.image_loader import load_image
from lenslab.core.metadata import human_value
from lenslab.services.duplicate_detection import rank_group
from lenslab.ui.widgets.viewer import ImageViewer


class DuplicateDialog(QDialog):
    compare_requested = Signal(object)
    move_requested = Signal(object)

    def __init__(self, groups, tasks, title, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(1180, 720)
        self.tasks = tasks
        self.generation = 0
        layout = QVBoxLayout(self)
        caption = QLabel(f"{len(groups)} groups · check photographs for comparison or a confirmed move. Suggestions never change ratings or flags. Similarity groups are connected components, so distant members may exceed the pair threshold.")
        caption.setWordWrap(True)
        layout.addWidget(caption)
        split = QSplitter()
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Photo / group", "Resolution", "Size", "Capture date", "Score", "pHash Δ to first", "Original path"])
        self.items = []
        for number, group in enumerate(groups, 1):
            ranked = rank_group(group)
            first = group[0]
            parent_item = QTreeWidgetItem([f"Group {number} · {len(group)} photographs"])
            self.tree.addTopLevelItem(parent_item)
            for photo in ranked:
                delta = (int(first.phash, 16) ^ int(photo.phash, 16)).bit_count() if first.phash and photo.phash else None
                best = photo.id == ranked[0].id and photo.quality is not None
                item = QTreeWidgetItem([photo.filename + (" · suggested candidate" if best else ""), f"{photo.width}×{photo.height}", human_value("file_size", photo.size), str(photo.metadata.get("captured", "Unavailable")), str(photo.quality) if photo.quality is not None else "Not analyzed", str(delta) if delta is not None else "—", photo.path])
                item.setData(0, Qt.ItemDataRole.UserRole, photo)
                item.setCheckState(0, Qt.CheckState.Unchecked)
                parent_item.addChild(item)
                self.items.append(item)
            parent_item.setExpanded(True)
        self.tree.setColumnWidth(0, 245)
        split.addWidget(self.tree)
        self.viewer = ImageViewer()
        split.addWidget(self.viewer)
        split.setSizes([720, 420])
        layout.addWidget(split)
        self.tree.currentItemChanged.connect(self.preview)
        row = QHBoxLayout()
        compare = QPushButton("Compare checked")
        compare.clicked.connect(self.compare)
        move = QPushButton("Move checked to review folder…")
        move.clicked.connect(self.move)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(compare)
        row.addWidget(move)
        row.addStretch()
        row.addWidget(close)
        layout.addLayout(row)

    def checked(self):
        return [item.data(0, Qt.ItemDataRole.UserRole) for item in self.items if item.checkState(0) == Qt.CheckState.Checked]

    def preview(self, item, previous):
        if not item:
            return
        photo = item.data(0, Qt.ItemDataRole.UserRole)
        if not photo:
            return
        self.generation += 1
        generation = self.generation
        self.tasks.submit(lambda ctx: load_image(photo.path, 1200, raw_preview=True),
                          lambda image: self.viewer.set_image(image.rgb, image.original_size) if generation == self.generation else None)

    def compare(self):
        if self.checked():
            self.compare_requested.emit(self.checked()[:4])
            self.accept()

    def move(self):
        if self.checked():
            self.move_requested.emit(self.checked())
            self.accept()
