"""Shared curve, spatial map and scope plots."""
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QRectF, Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

MINT = "#59dcc1"
AMBER = "#ffb86b"


def button(label, slot, primary=False):
    widget = QPushButton(label)
    widget.clicked.connect(slot)
    if primary:
        widget.setObjectName("Primary")
    return widget


def combo(items):
    box = QComboBox()
    box.addItems(list(items))
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(8)
    return box


def label(text, name="Muted"):
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    return widget


def fmt(value):
    if value is None:
        return "Unavailable"
    if isinstance(value, float):
        return f"{value:.6g}"
    return str(value)


class ScientificPlot(QWidget):
    def __init__(self):
        super().__init__()
        self.curves = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.selector = combo([])
        self.selector.currentIndexChanged.connect(self.draw)
        row.addWidget(self.selector, 1)
        self.reading = label("Scroll to zoom · drag to pan")
        row.addWidget(self.reading)
        layout.addLayout(row)
        self.plot = pg.PlotWidget(background="#10161f")
        for axis in ("bottom","left"):
            self.plot.getAxis(axis).enableAutoSIPrefix(False)
        row.addWidget(button("Fit", lambda: self.plot.autoRange()))
        self.plot.showGrid(x=True, y=True, alpha=.13)
        self.plot.scene().sigMouseMoved.connect(self.track)
        layout.addWidget(self.plot, 1)
        self.caption = label("")
        self.caption.setWordWrap(True)
        layout.addWidget(self.caption)

    def track(self, point):
        if self.plot.sceneBoundingRect().contains(point):
            pos = self.plot.getViewBox().mapSceneToView(point)
            self.reading.setText(f"x   {pos.x():.5g}      y   {pos.y():.5g}")

    def display(self, result):
        self.curves = list(result.get("curves", []))
        if "grid" in result:
            self.curves.append(dict(title=result["unit"], grid=result["grid"], x="Column", y="Row"))
        self.selector.clear()
        self.selector.addItems([c["title"] for c in self.curves])
        if not self.curves:
            self.plot.clear()
            self.caption.clear()

    def draw(self, index):
        if index < 0:
            return
        c = self.curves[index]
        p = self.plot
        p.clear()
        p.getViewBox().invertY("grid" in c or "shape" in c or c.get("scope") == "parade")
        p.getViewBox().setAspectLocked("grid" in c or "shape" in c or c.get("scope") == "vector")
        p.setLabel("bottom", c["x"])
        p.setLabel("left", c["y"])
        self.caption.setText("Scroll to zoom   /   drag to pan")
        if "grid" in c or "scope" in c:
            a = np.asarray(c["grid"] if "grid" in c else c["data"])
            img = pg.ImageItem(a, axisOrder="row-major")
            if a.ndim == 2:
                img.setColorMap(pg.colormap.get("viridis"))
            p.addItem(img)
            if "grid" in c:
                for (y, x), value in np.ndenumerate(a):
                    text = pg.TextItem(f"{value:.2f}", anchor=(.5, .5), color="#fff", fill=(10, 20, 30, 170))
                    text.setPos(x+.5, y+.5)
                    p.addItem(text)
                self.caption.setText(f"Upper left is the image origin   /   {a.min():.3g} – {a.max():.3g}   /   {c['title']}")
            elif c["scope"] == "vector":
                img.setImage(a[::-1])
                img.setRect(QRectF(-.5, -.5, 1, 1))
                p.addLine(x=0, pen="#627288")
                p.addLine(y=0, pen="#627288")
                for rgb, title in zip(np.vstack((np.eye(3), 1-np.eye(3))), "RGBCMY"):
                    y = rgb @ [.2126, .7152, .0722]
                    text = pg.TextItem(title, anchor=(.5, .5), color="#ffffff")
                    text.setPos(.87*(rgb[2]-y)/1.8556, .87*(rgb[0]-y)/1.5748)
                    p.addItem(text)
                self.caption.setText("BT.709 chroma · log density · center is neutral")
            else:
                p.getViewBox().invertY(False)
                img.setImage(a[::-1])
                p.addLine(x=256)
                p.addLine(x=512)
                self.caption.setText("Red   /   Green   /   Blue     ·     each trace spans the preview width")
        else:
            if c.get("samples"):
                p.plot(*np.array(c["samples"]).T, pen=None, symbol="o", symbolSize=6, symbolBrush="#94a9c9")
                self.caption.setText("Blue samples   /   teal means ± SEM   /   orange fit   /   red flags retained")
            if c.get("outliers"):
                p.plot(*np.array(c["outliers"]).T, pen=None, symbol="x", symbolPen="#ff6464", symbolSize=14)
            if c.get("points"):
                x, y = np.array(c["points"]).T
                if c.get("errors"):
                    e = np.asarray([v or 0 for v in c["errors"]])
                    p.addItem(pg.ErrorBarItem(x=x, y=y, top=e, bottom=e, pen=pg.mkPen(MINT, width=2)))
                if c.get("scatter"):
                    p.plot(x, y, pen=None, symbol="s", symbolSize=4, symbolBrush=AMBER)
                else:
                    p.plot(x, y, pen=pg.mkPen(MINT, width=2), antialias=True, symbol="o" if len(x)<80 else None,
                           symbolBrush=MINT, symbolSize=8)
            if c.get("fit"):
                p.plot(*np.array(c["fit"]).T, antialias=True, pen=pg.mkPen(AMBER, width=2, style=Qt.PenStyle.DashLine))
        p.autoRange()
        if "shape" in c:
            h, w = c["shape"]
            p.setRange(xRange=(0, w), yRange=(0, h))
            self.caption.setText(f"{len(c['points']):,} candidates · zero-based visible sensor coordinates")
