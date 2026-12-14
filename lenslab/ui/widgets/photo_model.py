from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QStyledItemDelegate, QStyle

from lenslab.core.cache import ThumbnailCache
from lenslab.core.metadata import human_value
from lenslab.core.workers import TaskManager
from lenslab.library.models import Photo

PHOTO_ROLE = Qt.ItemDataRole.UserRole + 1


class PhotoModel(QAbstractTableModel):
    COLUMNS = ("Filename", "Capture date", "Camera", "Lens", "ISO", "Aperture", "Shutter", "Focal length", "Resolution", "Size", "Quality", "Rating")

    def __init__(self, cache: ThumbnailCache, tasks: TaskManager, parent=None):
        super().__init__(parent)
        self.photos: list[Photo] = []
        self.cache, self.tasks = cache, tasks
        self.icons: OrderedDict[str, QIcon] = OrderedDict()
        self.pending: set[str] = set()
        self.failed: set[str] = set()
        self.token_rows = {}

    def set_photos(self, photos: list[Photo]):
        self.beginResetModel()
        self.photos = photos
        self.token_rows = {f"{p.path}:{p.mtime_ns}": i for i, p in enumerate(photos)}
        self.failed.clear()
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.photos)

    def columnCount(self, parent=QModelIndex()):
        return len(self.COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.COLUMNS[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.photos):
            return None
        photo = self.photos[index.row()]
        if role == PHOTO_ROLE:
            return photo
        if role == Qt.ItemDataRole.ToolTipRole:
            return photo.path + ("\nOriginal file is missing. Refresh or relink the library." if photo.missing else "")
        if role == Qt.ItemDataRole.DecorationRole and index.column() == 0:
            token = f"{photo.path}:{photo.mtime_ns}"
            if token in self.icons:
                self.icons.move_to_end(token)
                return self.icons[token]
            if token not in self.pending and token not in self.failed and not photo.missing:
                self.pending.add(token)
                self.tasks.submit(lambda ctx, p=photo: QImage(str(self.cache.get(Path(p.path)))),
                                  result=lambda img, t=token: self._thumbnail_ready(t, img),
                                  error=lambda _, t=token: self._thumbnail_failed(t))
            return QIcon()
        if role == Qt.ItemDataRole.DisplayRole:
            meta = photo.metadata
            values = [photo.filename, human_value("captured", meta.get("captured")), human_value("camera", meta.get("camera")),
                      human_value("lens", meta.get("lens")), human_value("iso", meta.get("iso")), human_value("aperture", meta.get("aperture")),
                      human_value("shutter", meta.get("shutter")), human_value("focal_length", meta.get("focal_length")),
                      f"{photo.width} × {photo.height}", human_value("file_size", photo.size), f"{photo.quality:.1f}" if photo.quality is not None else "—", str(photo.rating)]
            return values[index.column()]
        return None

    def _thumbnail_ready(self, token: str, image: QImage):
        self.pending.discard(token)
        if not image.isNull():
            self.icons[token] = QIcon(QPixmap.fromImage(image))
            while len(self.icons) > 256:
                self.icons.popitem(last=False)
        self._changed_token(token)

    def _thumbnail_failed(self, token: str):
        self.pending.discard(token)
        self.failed.add(token)
        self._changed_token(token)

    def _changed_token(self, token: str):
        row = self.token_rows.get(token)
        if row is not None:
            self.dataChanged.emit(self.index(row, 0), self.index(row, 0), [Qt.ItemDataRole.DecorationRole])


class PhotoDelegate(QStyledItemDelegate):
    def __init__(self, size=180, parent=None, *, filmstrip=False):
        super().__init__(parent)
        self.size, self.filmstrip = size, filmstrip

    def sizeHint(self, option, index):
        return QSize(self.size + 20, self.size + (20 if self.filmstrip else 72))

    def paint(self, painter, option, index):
        photo = index.data(PHOTO_ROLE)
        if not photo:
            return
        painter.save()
        rect = option.rect.adjusted(5, 5, -5, -5)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.setPen(option.palette.highlight().color() if selected else option.palette.alternateBase().color())
        painter.setBrush(option.palette.alternateBase() if selected else option.palette.base())
        painter.drawRoundedRect(rect, 5, 5)
        image_rect = rect.adjusted(7, 7, -7, -(12 if self.filmstrip else 59))
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if icon and not icon.isNull():
            pixmap = icon.pixmap(QSize(self.size * 2, self.size * 2))
            scaled = pixmap.size().scaled(image_rect.size(), Qt.AspectRatioMode.KeepAspectRatio)
            target = image_rect.adjusted(0, 0, 0, 0)
            target.setSize(scaled)
            target.moveCenter(image_rect.center())
            painter.drawPixmap(target, pixmap)
        else:
            painter.fillRect(image_rect, QColor("#12161d"))
            painter.setPen(QColor("#748297"))
            painter.drawText(image_rect, Qt.AlignmentFlag.AlignCenter, "Missing" if photo.missing else "…")
        if not self.filmstrip:
            painter.setPen(option.palette.text().color())
            text_rect = rect.adjusted(9, rect.height() - 52, -9, -30)
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, option.fontMetrics.elidedText(photo.filename, Qt.TextElideMode.ElideMiddle, text_rect.width()))
            painter.setPen(option.palette.placeholderText().color())
            painter.drawText(rect.adjusted(9, rect.height() - 29, -9, -8), Qt.AlignmentFlag.AlignLeft, f"{'★' * photo.rating}{'☆' * (5 - photo.rating)}  {'♥' if photo.favorite else ''}")
            painter.drawText(rect.adjusted(9, rect.height() - 29, -9, -8), Qt.AlignmentFlag.AlignRight, f"{photo.width}×{photo.height}")
        painter.restore()
