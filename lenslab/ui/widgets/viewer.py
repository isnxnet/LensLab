from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsScene, QGraphicsView


def array_to_image(rgb: np.ndarray) -> QImage:
    rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
    return QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format.Format_RGB888).copy()


class ImageViewer(QGraphicsView):
    pixel_sampled = Signal(int, int, int, int, int)
    roi_selected = Signal(object)
    view_changed = Signal(float, float, float)
    full_resolution_requested = Signal()
    zoom_changed = Signal(str)
    double_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.item = QGraphicsPixmapItem()
        self.scene().addItem(self.item)
        self.selection = QGraphicsRectItem()
        self.selection.setPen(QPen(QColor("#80b6ff"), 0))
        self.selection.setBrush(QColor(90, 150, 255, 30))
        self.scene().addItem(self.selection)
        self.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QColor("#101319"))
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.rgb: np.ndarray | None = None
        self.original_size = (1, 1)
        self.grid = "None"
        self.roi_mode = False
        self.roi_start: QPointF | None = None
        self.fit_mode = True
        self._applying = False
        self.setMinimumSize(160, 140)

    def set_image(self, rgb: np.ndarray, original_size: tuple[int, int] | None = None, *, preserve: bool = False):
        state = self.view_state() if preserve and self.rgb is not None else None
        self.rgb = rgb
        self.original_size = original_size or (rgb.shape[1], rgb.shape[0])
        if not preserve:
            self.item.setRotation(0)
        self.item.setPixmap(QPixmap.fromImage(array_to_image(rgb)))
        self.item.setTransformOriginPoint(self.item.boundingRect().center())
        self.item.setScale(self.original_size[0] / rgb.shape[1])
        self.scene().setSceneRect(self.item.sceneBoundingRect())
        self.selection.setRect(QRectF())
        if state:
            self.apply_view_state(*state)
        else:
            self.fit_image()
        self.viewport().update()

    def clear(self):
        self.rgb = None
        self.item.setPixmap(QPixmap())
        self.selection.setRect(QRectF())
        self.viewport().update()

    def fit_scale(self) -> float:
        rect = self.sceneRect()
        return min(self.viewport().width() / max(rect.width(), 1), self.viewport().height() / max(rect.height(), 1)) * 0.96

    def rotate_preview(self):
        if self.rgb is not None:
            self.item.setRotation((self.item.rotation() + 90) % 360)
            self.scene().setSceneRect(self.item.sceneBoundingRect())
            self.fit_image()

    def fit_image(self):
        if self.rgb is not None:
            self.resetTransform()
            self.scale(self.fit_scale(), self.fit_scale())
            self.centerOn(self.sceneRect().center())
        self.fit_mode = True
        self._emit_view()

    def actual_size(self):
        self.fit_mode = False
        self.resetTransform()
        if self.rgb is not None and self.rgb.shape[1] < self.original_size[0]:
            self.full_resolution_requested.emit()
        self._emit_view()

    def toggle_actual(self):
        self.fit_image() if abs(self.transform().m11() - 1) < 0.01 else self.actual_size()

    def set_zoom(self, percent: int):
        self.fit_mode = False
        self.resetTransform()
        self.scale(percent / 100, percent / 100)
        if percent >= 100 and self.rgb is not None and self.rgb.shape[1] < self.original_size[0]:
            self.full_resolution_requested.emit()
        self._emit_view()

    def view_state(self) -> tuple[float, float, float]:
        center = self.mapToScene(self.viewport().rect().center())
        rect = self.sceneRect()
        return self.transform().m11() / max(self.fit_scale(), 1e-9), (center.x() - rect.left()) / max(rect.width(), 1), (center.y() - rect.top()) / max(rect.height(), 1)

    def apply_view_state(self, zoom: float, x: float, y: float):
        self._applying = True
        self.resetTransform()
        self.scale(zoom * self.fit_scale(), zoom * self.fit_scale())
        rect = self.sceneRect()
        self.centerOn(rect.left() + x * rect.width(), rect.top() + y * rect.height())
        self.fit_mode = False
        self._applying = False
        self.zoom_changed.emit(f"{self.transform().m11() * 100:.0f}%")

    def _emit_view(self):
        self.zoom_changed.emit(f"{self.transform().m11() * 100:.0f}%")
        if not self._applying and self.rgb is not None:
            self.view_changed.emit(*self.view_state())

    def set_roi_mode(self, enabled: bool):
        self.roi_mode = enabled
        self.setDragMode(QGraphicsView.DragMode.NoDrag if enabled else QGraphicsView.DragMode.ScrollHandDrag)
        self.setCursor(Qt.CursorShape.CrossCursor if enabled else Qt.CursorShape.ArrowCursor)

    def wheelEvent(self, event):
        if self.rgb is None:
            return
        factor = 1.2 ** (event.angleDelta().y() / 120)
        target = self.transform().m11() * factor
        if 0.005 <= target <= 32:
            self.scale(factor, factor)
            self.fit_mode = False
            self._emit_view()
        event.accept()

    def mouseDoubleClickEvent(self, event):
        self.toggle_actual()
        self.double_clicked.emit()
        event.accept()

    def mousePressEvent(self, event):
        if self.roi_mode and event.button() == Qt.MouseButton.LeftButton:
            self.roi_start = self.mapToScene(event.position().toPoint())
            self.selection.setRect(QRectF(self.roi_start, self.roi_start))
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        point = self.mapToScene(event.position().toPoint())
        if self.roi_start is not None:
            self.selection.setRect(QRectF(self.roi_start, point).normalized().intersected(self.sceneRect()))
        if self.rgb is not None and self.sceneRect().contains(point):
            local = self.item.mapFromScene(point)
            x = min(self.rgb.shape[1] - 1, max(0, int(local.x())))
            y = min(self.rgb.shape[0] - 1, max(0, int(local.y())))
            r, g, b = map(int, self.rgb[y, x])
            self.pixel_sampled.emit(int(local.x() * self.item.scale()), int(local.y() * self.item.scale()), r, g, b)
        super().mouseMoveEvent(event)
        if event.buttons() & Qt.MouseButton.LeftButton and not self.roi_mode:
            self._emit_view()

    def mouseReleaseEvent(self, event):
        if self.roi_start is not None:
            self.roi_start = None
            rect = self.selection.rect().intersected(self.sceneRect())
            if rect.width() >= 2 and rect.height() >= 2:
                rect = self.item.mapRectFromScene(rect).intersected(self.item.boundingRect())
                full = self.item.boundingRect()
                self.roi_selected.emit((rect.left() / full.width(), rect.top() / full.height(), rect.right() / full.width(), rect.bottom() / full.height()))
            return
        super().mouseReleaseEvent(event)
        self._emit_view()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.fit_mode:
            self.fit_image()

    def drawForeground(self, painter, rect):
        super().drawForeground(painter, rect)
        if self.rgb is None:
            painter.save()
            painter.resetTransform()
            painter.setPen(QColor("#8492a6"))
            painter.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter, "Select a photograph to begin\n\nImport files or drop a folder into LensLab")
            painter.restore()
            return
        if self.grid == "None":
            return
        full = self.sceneRect()
        painter.setPen(QPen(QColor(230, 237, 247, 145), 0))
        fractions = {"Thirds": [1 / 3, 2 / 3], "Golden ratio": [0.382, 0.618], "Grid": [0.25, 0.5, 0.75]}.get(self.grid, [])
        for fraction in fractions:
            painter.drawLine(QPointF(full.left() + full.width() * fraction, full.top()), QPointF(full.left() + full.width() * fraction, full.bottom()))
            painter.drawLine(QPointF(full.left(), full.top() + full.height() * fraction), QPointF(full.right(), full.top() + full.height() * fraction))
        if self.grid == "Crosshair":
            c = full.center()
            size = min(full.width(), full.height()) * 0.04
            painter.drawLine(c - QPointF(size, 0), c + QPointF(size, 0))
            painter.drawLine(c - QPointF(0, size), c + QPointF(0, size))
