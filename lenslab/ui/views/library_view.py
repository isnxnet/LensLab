from __future__ import annotations

from PySide6.QtCore import QItemSelection, QItemSelectionModel, QSize, Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListView, QPushButton, QSlider, QStackedWidget, QTableView, QVBoxLayout, QWidget

from lenslab.ui.widgets.photo_model import PHOTO_ROLE, PhotoDelegate, PhotoModel


class LibraryView(QWidget):
    current_changed = Signal(object)
    selection_changed = Signal(object)
    search_changed = Signal(str)
    sort_changed = Signal(str)
    column_sort_changed = Signal(str, bool)
    open_photo = Signal()
    filter_requested = Signal()
    page_requested = Signal(int)

    def __init__(self, model: PhotoModel, size: int, parent=None):
        super().__init__(parent)
        self.model = model
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 10)
        heading = QHBoxLayout()
        title = QLabel("Your library")
        title.setObjectName("Heading")
        heading.addWidget(title)
        heading.addStretch()
        self.count = QLabel("0 photographs")
        self.count.setObjectName("Muted")
        heading.addWidget(self.count)
        layout.addLayout(heading)
        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search filenames, tags, notes, camera settings…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.search_changed)
        toolbar.addWidget(self.search, 1)
        filters = QPushButton("Filters")
        filters.clicked.connect(self.filter_requested)
        toolbar.addWidget(filters)
        sort = QComboBox()
        for title, key in (("Filename", "filename"), ("Capture date", "captured"), ("Rating", "rating"), ("Technical score", "quality"), ("File size", "size"), ("Resolution", "resolution"), ("ISO", "iso")):
            sort.addItem(title, key)
        sort.currentIndexChanged.connect(lambda: self.sort_changed.emit(sort.currentData()))
        toolbar.addWidget(sort)
        self.view_mode = QComboBox()
        self.view_mode.addItems(["Grid", "Details"])
        toolbar.addWidget(self.view_mode)
        layout.addLayout(toolbar)
        self.stack = QStackedWidget()
        self.grid = QListView()
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setLayoutMode(QListView.LayoutMode.Batched)
        self.grid.setBatchSize(300)
        self.delegate = PhotoDelegate(size, self.grid)
        self.grid.setItemDelegate(self.delegate)
        self.grid.setModel(model)
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table = QTableView()
        self.table.setModel(model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(False)
        self.table.horizontalHeader().setSectionsClickable(True)
        self.table.horizontalHeader().setSortIndicatorShown(True)
        self.table.horizontalHeader().setSortIndicator(0, Qt.SortOrder.AscendingOrder)
        self.last_sort_section = 0
        self.header_descending = False
        self.table.horizontalHeader().sectionClicked.connect(self.sort_column)
        self.table.verticalHeader().hide()
        self.table.setIconSize(QSize(50, 42))
        self.table.verticalHeader().setDefaultSectionSize(50)
        self.table.setColumnWidth(0, 230)
        self.selection = self.grid.selectionModel()
        self.table.setSelectionModel(self.selection)
        self.selection.currentChanged.connect(lambda current, previous: self.current_changed.emit(current.data(PHOTO_ROLE)) if current.isValid() else None)
        self.selection.selectionChanged.connect(lambda: self.selection_changed.emit(self.selected_photos()))
        self.grid.doubleClicked.connect(self.open_photo)
        self.table.doubleClicked.connect(self.open_photo)
        self.stack.addWidget(self.grid)
        self.stack.addWidget(self.table)
        self.view_mode.currentIndexChanged.connect(self.stack.setCurrentIndex)
        layout.addWidget(self.stack, 1)
        self.empty = QLabel("Your photographs stay on your computer.\nImport files or drop a folder here to start building your library.")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setObjectName("Muted")
        self.empty.setWordWrap(True)
        layout.addWidget(self.empty)
        bottom = QHBoxLayout()
        self.selection_label = QLabel("Nothing selected")
        self.selection_label.setObjectName("Muted")
        bottom.addWidget(self.selection_label)
        bottom.addStretch()
        self.pagination = QWidget()
        pages = QHBoxLayout(self.pagination)
        pages.setContentsMargins(0,0,0,0)
        self.previous = QPushButton("Previous")
        self.next_page = QPushButton("Next")
        self.all_pages = QPushButton("Show all")
        self.all_pages.setCheckable(True)
        self.all_pages.toggled.connect(lambda _: self.page_requested.emit(0))
        self.previous.clicked.connect(lambda: self.page_requested.emit(-1))
        self.next_page.clicked.connect(lambda: self.page_requested.emit(1))
        self.page_label = QLabel()
        pages.addWidget(self.previous)
        pages.addWidget(self.page_label)
        pages.addWidget(self.next_page)
        pages.addWidget(self.all_pages)
        self.pagination.hide()
        bottom.addWidget(self.pagination)
        bottom.addStretch()
        bottom.addWidget(QLabel("Thumbnail size"))
        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(80, 360)
        self.size_slider.setValue(size)
        self.size_slider.setMaximumWidth(140)
        self.size_slider.valueChanged.connect(self.set_thumbnail_size)
        bottom.addWidget(self.size_slider)
        layout.addLayout(bottom)

    def set_thumbnail_size(self, value):
        self.delegate.size = value
        self.grid.doItemsLayout()

    def show_page(self, page, total, size):
        pages = (total+size-1)//size
        self.pagination.setVisible(pages > 1)
        show_all = self.all_pages.isChecked()
        self.page_label.setText("All" if show_all else f"{page+1} / {pages}")
        self.all_pages.setText("Page results" if show_all else "Show all")
        self.previous.setVisible(not show_all)
        self.next_page.setVisible(not show_all)
        self.count.setText(f"{total:,} photographs")
        self.previous.setEnabled(page > 0)
        self.next_page.setEnabled(page+1 < pages)

    def sort_column(self, section):
        keys = ("filename", "captured", "camera", "lens", "iso", "aperture", "shutter", "focal_length", "resolution", "size", "quality", "rating")
        self.header_descending = not self.header_descending if section == self.last_sort_section else False
        self.last_sort_section = section
        self.table.horizontalHeader().setSortIndicator(section, Qt.SortOrder.DescendingOrder if self.header_descending else Qt.SortOrder.AscendingOrder)
        self.column_sort_changed.emit(keys[section], self.header_descending)

    def selected_photos(self):
        return [index.data(PHOTO_ROLE) for index in sorted(self.selection.selectedRows(), key=lambda i: i.row())]

    def set_photos(self, photos):
        previous = self.selection.currentIndex().data(PHOTO_ROLE)
        selected_ids = {p.id for p in self.selected_photos()}
        self.model.set_photos(photos)
        self.count.setText(f"{len(photos):,} photographs")
        self.empty.setVisible(not photos)
        selection = QItemSelection()
        for row, photo in enumerate(photos):
            if photo.id in selected_ids:
                selection.select(self.model.index(row, 0), self.model.index(row, self.model.columnCount()-1))
            if previous and photo.id == previous.id:
                self.selection.setCurrentIndex(self.model.index(row, 0), QItemSelectionModel.SelectionFlag.NoUpdate)
        self.selection.select(selection, QItemSelectionModel.SelectionFlag.Select)

    def select_row(self, row: int):
        if 0 <= row < self.model.rowCount():
            index = self.model.index(row, 0)
            self.selection.setCurrentIndex(index, QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows)
            self.grid.scrollTo(index)
            self.table.scrollTo(index)
