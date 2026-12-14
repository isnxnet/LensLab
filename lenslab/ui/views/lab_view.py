"""Common workspace for bench measurements and repeatable experiments."""
from pathlib import Path

from PySide6.QtCore import Qt, QRectF
from PySide6.QtWidgets import (QComboBox, QCheckBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QFrame, QHBoxLayout, QHeaderView, QLineEdit, QPlainTextEdit, QScrollArea,
    QInputDialog, QSpinBox, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from lenslab.core.image_loader import load_image, SUPPORTED_EXTENSIONS
from lenslab.services.experiments import OPTICS, VARIABLES, RESPONSES, measure, export_record
from lenslab.ui.widgets.scientific import ScientificPlot, button, combo, label, fmt
from lenslab.ui.widgets.viewer import ImageViewer


def number(low, high, default, digits=0):
    box = QDoubleSpinBox() if digits else QSpinBox()
    if digits:
        box.setDecimals(digits)
    box.setRange(low, high)
    box.setValue(default)
    return box


def table():
    widget = QTableWidget()
    widget.setAlternatingRowColors(True)
    widget.setShowGrid(False)
    widget.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    widget.verticalHeader().hide()
    widget.horizontalHeader().setStretchLastSection(True)
    widget.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return widget


def fill(widget, rows):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    widget.clear()
    widget.setColumnCount(len(keys))
    widget.setHorizontalHeaderLabels(keys)
    widget.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, key in enumerate(keys):
            widget.setItem(i, j, QTableWidgetItem(fmt(row.get(key, ""))))
    widget.resizeColumnsToContents()


class LabView(QWidget):
    def __init__(self, window, kind):
        super().__init__()
        self.w, self.kind = window, kind
        self.key = self.record = self.roi = None
        self.generation = 0
        self.inputs = []
        self.sensor = kind == "Sensor"
        self.optics = kind == "Optical Lab"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 12)
        top = QHBoxLayout()
        top.addWidget(label(kind, "Heading"))
        top.addStretch()
        top.addWidget(label("SESSION", "Eyebrow"))
        self.sessions = combo([])
        self.sessions.setMinimumWidth(200)
        self.sessions.activated.connect(self.restore)
        top.addWidget(self.sessions)
        self.export = button("Export report…", self.save_report)
        top.addWidget(self.export)
        layout.addLayout(top)
        split = QSplitter()
        layout.addWidget(split, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(280)
        self.panel = QFrame()
        self.panel.setObjectName("Panel")
        scroll.setWidget(self.panel)
        split.addWidget(scroll)
        controls = QVBoxLayout(self.panel)
        controls.setContentsMargins(14, 16, 14, 14)
        controls.setSpacing(10)
        controls.addWidget(label("01   INPUT FRAMES", "Eyebrow"))
        row = QHBoxLayout()
        if self.sensor:
            row.addWidget(button("+ Darks", lambda: self.browse("dark")))
            row.addWidget(button("+ Flats", lambda: self.browse("flat")))
        else:
            row.addWidget(button("Use selection", self.from_library))
            row.addWidget(button("Browse…", lambda: self.browse("")))
        controls.addLayout(row)
        self.files = table()
        self.files.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.files.setMinimumHeight(104)
        self.files.setMaximumHeight(205)
        self.files.setEditTriggers(QTableWidget.EditTrigger.DoubleClicked | QTableWidget.EditTrigger.EditKeyPressed)
        self.files.currentCellChanged.connect(self.preview)
        self.files.itemChanged.connect(self.update_input)
        controls.addWidget(self.files, 1)
        row = QHBoxLayout()
        self.count = label("")
        row.addWidget(self.count, 1)
        if not self.optics:
            row.addWidget(button("Set time" if self.sensor else "Set X", self.set_level))
        row.addWidget(button("Remove", self.remove))
        row.addWidget(button("Clear", lambda: self.set_inputs([])))
        controls.addLayout(row)
        controls.addWidget(label("02   MEASUREMENT", "Eyebrow"))
        self.form = QFormLayout()
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        controls.addLayout(self.form)
        self.fields = {}
        def field(key, name, widget):
            self.fields[key] = widget
            self.form.addRow(name, widget)
            return widget
        if self.sensor:
            self.channel = field("channel", "Plane", combo(["G1", "G2", "R", "B", "Mono"]))
            field("black", "Black (DN)", number(0, 65534, 0))
            field("white", "White (DN)", number(1, 65535, 65535))
            self.channel.currentIndexChanged.connect(self.options)
        else:
            if self.optics:
                self.test = field("test", "Target", combo(OPTICS))
                field("pitch", "Pitch (µm)", number(0, 500, 0, 3)).setSpecialValueText("Unknown")
                field("cols", "Inner columns", number(3, 40, 9))
                field("rows", "Inner rows", number(3, 40, 6))
                self.test.currentIndexChanged.connect(self.options)
            else:
                self.x = field("x", "Group by", combo(VARIABLES))
                field("y", "Measure", combo(RESPONSES))
                field("fit", "Curve fit", combo(["None", "Linear", "Quadratic"]))
                self.x.currentIndexChanged.connect(self.options)
            field("linear", "", QCheckBox("Raster input is already linear"))
            self.region = button("Draw region", lambda: None)
            self.region.setCheckable(True)
            row = QHBoxLayout()
            row.addWidget(self.region)
            row.addWidget(button("Full frame", lambda: self.set_roi(None)))
            controls.addLayout(row)
        self.hint = label("")
        self.hint.setWordWrap(True)
        controls.addWidget(self.hint)
        controls.addWidget(label("03   SESSION NOTES", "Eyebrow"))
        self.name = QLineEdit()
        self.name.setPlaceholderText("Session name")
        controls.addWidget(self.name)
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Target, temperature, lighting, lens…")
        self.notes.setFixedHeight(65)
        controls.addWidget(self.notes)
        self.annotate = button("Save notes to this run", self.save_notes)
        controls.addWidget(self.annotate)
        self.run = button("Run and save new session", self.start, True)
        controls.addWidget(self.run)
        right = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(right)
        self.summary = QWidget()
        cards = QHBoxLayout(self.summary)
        cards.setContentsMargins(0, 0, 0, 0)
        self.readings = []
        for _ in range(3):
            card = QFrame()
            card.setObjectName("Panel")
            inner = QVBoxLayout(card)
            title, value = label(""), label("", "Readout")
            inner.addWidget(title)
            inner.addWidget(value)
            self.readings.append((title, value))
            cards.addWidget(card, 1)
        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(6,0,0,0)
        body.addWidget(self.summary)
        self.tabs = QTabWidget()
        self.viewer = ImageViewer()
        self.chart = ScientificPlot()
        if not self.sensor:
            self.region.toggled.connect(self.viewer.set_roi_mode)
            self.region.toggled.connect(lambda on: self.tabs.setCurrentIndex(0) if on else None)
            self.viewer.roi_selected.connect(self.set_roi)
            self.tabs.addTab(self.viewer, "Source")
        self.tabs.addTab(self.chart, "Plot")
        self.data = table()
        self.groups = table()
        self.tabs.addTab(self.data, "Observations")
        if kind == "Experiments":
            self.tabs.addTab(self.groups, "Groups")
        body.addWidget(self.tabs, 1)
        right.addWidget(content)
        details = QWidget()
        lower = QVBoxLayout(details)
        lower.setContentsMargins(6, 8, 0, 0)
        self.status = label("")
        self.status.setWordWrap(True)
        lower.addWidget(self.status)
        self.metrics = table()
        lower.addWidget(self.metrics)
        right.addWidget(details)
        right.setSizes([520, 220])
        split.setSizes([340, 900])
        self.options()
        self.reset()

    def options(self):
        if self.sensor:
            for key in ("black", "white"):
                self.form.setRowVisible(self.fields[key], self.channel.currentText()=="Mono")
            text = ("Use linear 16-bit mono PNG/TIFF." if self.channel.currentText()=="Mono" else "Use native Bayer RAW.") + (
                " Two or more frames per exposure and role. Double-click seconds to override EXIF. Match ISO and temperature.")
        elif self.optics:
            i = self.test.currentIndex()
            self.form.setRowVisible(self.fields["pitch"], i==0)
            for key in ("rows", "cols"):
                self.form.setRowVisible(self.fields[key], i==3)
            self.region.setEnabled(i!=3)
            text = ["Draw around one edge tilted 2–12°. Leave ≥15 pixels on both sides.",
                    "Use an evenly detailed flat chart. Each cell is relative to the center.",
                    "Use uniform illumination. Avoid clipped highlights and shadows.",
                    "Select ≥5 different poses. Count interior corners. Uses full frames."][i]
        else:
            text = ("Double-click X to set each level." if self.x.currentText()=="Manual" else "Levels are grouped from EXIF.") + (
                " Repeat each level. All images use the same normalized region.")
        self.hint.setText(text)

    def reset(self, key=None):
        self.sessions.clear()
        self.sessions.addItem("New session", None)
        for item, title in self.w.repository.measurements(self.kind):
            self.sessions.addItem(f"{item}   ·   {title}", item)
        if key:
            self.sessions.setCurrentIndex(self.sessions.findData(key))
        self.restore()

    def restore(self):
        self.key = self.sessions.currentData()
        self.record = self.w.repository.measurement(self.key) if self.key else None
        record = self.record or {}
        self.name.setText(record.get("name", ""))
        self.notes.setPlainText(record.get("notes", ""))
        for key, value in record.get("settings", {}).items():
            widget = self.fields.get(key)
            if isinstance(widget, QCheckBox):
                widget.setChecked(value)
            elif isinstance(widget, QComboBox):
                widget.setCurrentText(value)
            elif widget is not None:
                widget.setValue(value)
        self.set_roi(record.get("settings", {}).get("roi"))
        self.set_inputs([dict(r) for r in record.get("inputs", [])])
        self.export.setEnabled(bool(record))
        self.annotate.setEnabled(bool(record))
        result = record.get("result", {})
        items = list(result.get("metrics", {}).items())
        self.summary.setVisible(bool(items))
        for (title,value),(key,v) in zip(self.readings, items):
            title.setText(key)
            value.setText(fmt(v))
        self.chart.display(result)
        fill(self.metrics, [{"Measurement":key, "Value":v} for key,v in result.get("metrics", {}).items()])
        if items:
            self.metrics.setColumnWidth(0, max(210, self.metrics.columnWidth(0)))
        fill(self.data, result.get("rows") or self.observations(result))
        fill(self.groups, result.get("groups", []))
        if record:
            self.status.setText(f"Saved run {self.key}   ·   {record['created']}     " + "  ".join(result.get("warnings", [])))
            self.tabs.setCurrentWidget(self.chart)
        else:
            self.status.setText("Add frames, configure the measurement and run. Every successful run is saved in this library.")
            self.tabs.setCurrentIndex(0)

    def observations(self, result):
        if "grid" in result:
            return [{"row":i, **{str(j):v for j,v in enumerate(row)}} for i,row in enumerate(result["grid"])]
        return [{"Curve":c["title"], "X":x, "Y":y} for c in result.get("curves", []) for x,y in c["points"]]

    def save_notes(self):
        name = self.name.text().strip() or self.record["name"]
        self.w.repository.annotate(self.key, name, self.notes.toPlainText())
        self.record.update(name=name, notes=self.notes.toPlainText())
        self.sessions.setItemText(self.sessions.currentIndex(), f"{self.key}   ·   {name}")
        self.w.message("Saved notes")

    def browse(self, role):
        suffixes = " ".join("*"+s for s in sorted(SUPPORTED_EXTENSIONS))
        files, _ = QFileDialog.getOpenFileNames(self, "Add input frames", "", f"Photographs ({suffixes})")
        if files:
            self.set_inputs(self.inputs + [dict(path=f, role=role) for f in files])

    def from_library(self):
        photos = self.w.require_photos()
        if photos:
            self.set_inputs([dict(path=p.path, sha256=p.sha256) for p in photos])

    def remove(self):
        selected = {i.row() for i in self.files.selectionModel().selectedRows()}
        self.set_inputs([v for i,v in enumerate(self.inputs) if i not in selected])

    def set_inputs(self, entries):
        self.generation += 1
        self.inputs = list({str(Path(v["path"]).resolve()):v for v in entries}.values())
        self.files.blockSignals(True)
        self.files.clear()
        self.files.setColumnCount(2)
        self.files.setHorizontalHeaderLabels(["Frame", "Seconds" if self.sensor else "X" if not self.optics else "Order"])
        self.files.setRowCount(len(self.inputs))
        for i, item in enumerate(self.inputs):
            name = Path(item["path"]).name
            if self.sensor:
                name = item["role"]+"  ·  "+name
            cell = QTableWidgetItem(name)
            cell.setToolTip(item["path"])
            cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.files.setItem(i, 0, cell)
            value = item.get("seconds", "EXIF") if self.sensor else i+1 if self.optics else item.get("manual", "—")
            cell = QTableWidgetItem(str(value))
            if self.optics:
                cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.files.setItem(i, 1, cell)
        self.files.horizontalHeader().setStretchLastSection(False)
        self.files.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.files.setColumnWidth(1, 76)
        self.files.blockSignals(False)
        self.count.setText("1 frame" if len(self.inputs) == 1 else f"{len(self.inputs)} frames")
        self.viewer.clear()
        if self.inputs and not self.sensor:
            self.files.blockSignals(True)
            self.files.setCurrentCell(0, 0)
            self.files.blockSignals(False)
            self.preview(0)
            self.tabs.setCurrentWidget(self.viewer)

    def set_level(self):
        rows = self.files.selectionModel().selectedRows()
        if not rows:
            self.w.message("Select one or more input rows first.")
            return
        value, ok = QInputDialog.getDouble(self, "Set selected frames",
            "Exposure in seconds" if self.sensor else "Independent variable",
            1, 1e-8 if self.sensor else -1e9, 999999 if self.sensor else 1e9, 8)
        if ok:
            if not self.sensor:
                self.x.setCurrentText("Manual")
            for index in rows:
                self.files.item(index.row(), 1).setText(f"{value:.12g}")

    def update_input(self, item):
        if item.column() == 1:
            key = "seconds" if self.sensor else "manual"
            text = item.text().strip()
            if text in ("EXIF", "—", ""):
                self.inputs[item.row()].pop(key, None)
            else:
                self.inputs[item.row()][key] = text
                if not self.sensor:
                    self.x.setCurrentText("Manual")

    def preview(self, row, *_):
        if row < 0 or self.sensor:
            return
        path = self.inputs[row]["path"]
        self.generation += 1
        generation = self.generation
        def done(image):
            if generation == self.generation:
                self.viewer.set_image(image.rgb, image.original_size)
                self.set_roi(self.roi)
        self.w.tasks.submit(lambda ctx: load_image(path, 1600), done, self.w.message)

    def set_roi(self, region):
        self.roi = region
        if not self.sensor:
            self.region.setText("Redraw region" if region else "Draw region")
            self.region.setChecked(False)
            rect = QRectF()
            if region and self.viewer.rgb is not None:
                x, y, u, v = region
                w, h = self.viewer.original_size
                rect = QRectF(w*x, h*y, w*(u-x), h*(v-y))
            self.viewer.selection.setRect(rect)

    def start(self):
        settings = {k:w.currentText() if isinstance(w,QComboBox) else w.isChecked() if isinstance(w,QCheckBox)
                    else w.value() for k,w in self.fields.items()}
        settings["roi"] = self.roi
        inputs = [dict(i) for i in self.inputs]
        name = self.name.text().strip() or settings.get("test") or settings.get("y") or settings.get("channel")
        notes = self.notes.toPlainText()
        repo = self.w.repository
        def work(ctx):
            result = measure(self.kind, inputs, settings, ctx)
            return repo.save_measurement(result, name, notes)
        self.panel.setEnabled(False)
        self.sessions.setEnabled(False)
        def finished():
            self.panel.setEnabled(True)
            self.sessions.setEnabled(True)
        def done(key):
            self.reset(key)
            self.w.message(f"Measurement saved   ·   {name}")
        job = self.w.run_task("Measuring…", work, done)
        job.signals.finished.connect(finished)

    def save_report(self):
        target, _ = QFileDialog.getSaveFileName(self, "Export saved run", f"run-{self.key}",
            "HTML report (*.html);;CSV data (*.csv);;JSON snapshot (*.json)")
        if target:
            record = self.record
            self.w.run_task("Exporting measurement", lambda ctx: export_record(record, target))
