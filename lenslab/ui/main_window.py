from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from PySide6.QtCore import QByteArray, QItemSelectionModel, QTimer, Qt
from PySide6.QtGui import QAction, QCloseEvent, QIcon, QKeySequence
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QListView, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QSplitter, QStackedWidget, QTabBar, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from lenslab.analysis.pipeline import analyze_array, diagnostic_overlay
from lenslab.config import Settings, cache_dir, data_dir
from lenslab.core.cache import ThumbnailCache
from lenslab.core.image_loader import SUPPORTED_EXTENSIONS, load_image
from lenslab.core.raw_decoder import RAW_EXTENSIONS
from lenslab.core.workers import TaskManager
from lenslab.editing.adjustments import Adjustments, apply_adjustments
from lenslab.library.models import LibraryFilter
from lenslab.library.monitor import FolderMonitor
from lenslab.ui.views.lab_view import LabView
from lenslab.ui.views.studio_view import StudioView
from lenslab.library.repository import Repository
from lenslab.library.scanner import import_paths
from lenslab.services.analysis_service import analyze_batch, analyze_photo
from lenslab.ui.controllers.workflow import WorkflowController
from lenslab.ui.controllers.output import OutputController
from lenslab.ui.controllers.statistics import StatisticsController
from lenslab.ui.dialogs.filters import FilterDialog
from lenslab.ui.dialogs.fullscreen import FullscreenDialog
from lenslab.ui.themes import apply_theme
from lenslab.ui.views.analyze_view import AnalyzeView
from lenslab.ui.views.compare_view import CompareView
from lenslab.ui.views.edit_view import EditView
from lenslab.ui.views.library_view import LibraryView
from lenslab.ui.views.settings_view import SettingsView
from lenslab.ui.views.statistics_view import StatisticsView
from lenslab.ui.views.tools_view import ToolsView
from lenslab.ui.widgets.inspector import Inspector
from lenslab.ui.widgets.photo_model import PhotoDelegate, PhotoModel
from lenslab.ui.widgets.viewer import ImageViewer

log = logging.getLogger(__name__)
NAVIGATION = ["Library", "Analyze", "Compare", "Edit", "Studio", "Optical Lab", "Sensor",
              "Experiments", "Statistics", "Tools", "Settings"]
IMAGE_FILTER = "Photographs (" + " ".join("*" + ext for ext in sorted(SUPPORTED_EXTENSIONS)) + ")"


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, library: Path | None = None):
        super().__init__()
        self.settings = settings
        self.repository = Repository(library or settings.last_library or data_dir() / "library.sqlite")
        self.settings.last_library = str(self.repository.db.path.resolve())
        self.cache = ThumbnailCache(Path(settings.cache_location) if settings.cache_location else cache_dir(), settings.cache_limit_mb)
        self.tasks = TaskManager(self, 2)
        self.thumbnails = TaskManager(self, 2)
        self.model = PhotoModel(self.cache, self.thumbnails, self)
        self.filters = LibraryFilter()
        self.sort = "filename"
        self.sort_descending = False
        self.current = None
        self.loaded = None
        self.current_analysis = None
        self.last_roi = None
        self.preview_generation = 0
        self.edit_generation = 0
        self.query_generation = 0
        self.catalog_page = 0
        self.page_size = 1000
        self.last_query = None
        self.analysis_pending = set()
        self.busy_count = 0
        self.closing = False
        self.monitor = None
        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(3500)
        self.poll_timer.timeout.connect(self.poll_folder)
        self._closing_ready = False
        self.experiment_rows = []
        self.setWindowTitle("LensLab   /   Photography & Optical Science")
        self.resize(1500, 940)
        self.setMinimumSize(1050, 680)
        icon = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])) / "assets/icons/lenslab.svg"
        if icon.exists():
            self.setWindowIcon(QIcon(str(icon)))
        self.setAcceptDrops(True)
        self.workflow = WorkflowController(self)
        self.output = OutputController(self)
        self.statistics = StatisticsController(self)
        self.build_ui()
        self.build_menu()
        self.build_shortcuts()
        QApplication.instance().focusChanged.connect(self.update_shortcut_focus)
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(220)
        self.search_timer.timeout.connect(self.refresh_library)
        if settings.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(settings.window_geometry.encode()))
        if settings.panel_state:
            self.main_splitter.restoreState(QByteArray.fromBase64(settings.panel_state.encode()))
        self.sidebar.setVisible(settings.sidebar_visible)
        self.refresh_library()
        self.refresh_albums()
        self.update_presets()
        self.tasks.submit(lambda ctx: self.cache.prune(), error=lambda e: log.warning("Cache cleanup: %s", e))

    def build_ui(self):
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        top = QFrame()
        top.setObjectName("TopBar")
        bar = QHBoxLayout(top)
        bar.setContentsMargins(16, 0, 16, 0)
        toggle = QPushButton()
        toggle.setIcon(self.windowIcon())
        toggle.setToolTip("Show or hide library sidebar")
        toggle.clicked.connect(self.toggle_sidebar)
        bar.addWidget(toggle)
        logo = QLabel("LensLab")
        logo.setObjectName("Brand")
        bar.addWidget(logo)
        self.nav = QTabBar()
        self.nav.setObjectName("Navigation")
        for name in NAVIGATION:
            self.nav.addTab(name)
        self.nav.setExpanding(False)
        self.nav.setUsesScrollButtons(True)
        self.nav.setElideMode(Qt.TextElideMode.ElideNone)
        bar.addWidget(self.nav, 1)
        self.nav.setDrawBase(False)
        import_button = QPushButton("+  Import")
        import_button.setObjectName("Primary")
        import_button.clicked.connect(self.import_files)
        bar.addWidget(import_button)
        export = QPushButton("Export")
        export.clicked.connect(self.export_photos)
        bar.addWidget(export)
        layout.addWidget(top)
        self.main_splitter = QSplitter()
        self.sidebar = QWidget()
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(12, 20, 6, 10)
        label = QLabel("CATALOG")
        label.setObjectName("Eyebrow")
        side.addWidget(label)
        self.library_label = QLabel(self.repository.db.path.stem)
        self.library_label.setStyleSheet("font-size:16px;font-weight:600;padding:8px 0")
        self.library_label.setWordWrap(True)
        side.addWidget(self.library_label)
        self.sidebar_tree = QTreeWidget()
        self.sidebar_tree.setHeaderHidden(True)
        self.sidebar_tree.setRootIsDecorated(False)
        self.sidebar_tree.itemClicked.connect(self.sidebar_clicked)
        side.addWidget(self.sidebar_tree, 1)
        album_button = QPushButton("+  New album")
        album_button.clicked.connect(self.create_album)
        side.addWidget(album_button)
        folder_button = QPushButton("Import folder…")
        folder_button.clicked.connect(self.import_folder)
        side.addWidget(folder_button)
        refresh = QPushButton("Refresh sources")
        refresh.clicked.connect(self.refresh_sources)
        side.addWidget(refresh)
        self.watch = QPushButton("Watch folder…")
        self.watch.clicked.connect(self.watch_folder)
        side.addWidget(self.watch)
        privacy = QLabel("●  Offline & private\nOriginals stay where they are")
        privacy.setObjectName("Muted")
        privacy.setStyleSheet("font-size:10px;padding:15px 0 0 0")
        side.addWidget(privacy)
        self.sidebar.setMinimumWidth(170)
        self.main_splitter.addWidget(self.sidebar)
        center = QWidget()
        central = QVBoxLayout(center)
        central.setContentsMargins(0, 0, 0, 0)
        central.setSpacing(0)
        self.pages = QStackedWidget()
        self.library_view = LibraryView(self.model, self.settings.thumbnail_size)
        self.analyze_view = AnalyzeView()
        self.compare_view = CompareView(self.tasks, self.repository)
        self.edit_view = EditView()
        self.statistics_view = StatisticsView()
        self.tools_view = ToolsView()
        self.settings_view = SettingsView(self.settings)
        self.studio = StudioView(self)
        self.labs = [LabView(self, name) for name in NAVIGATION[5:8]]
        for page in (self.library_view, self.analyze_view, self.compare_view, self.edit_view, self.studio, *self.labs,
                     self.statistics_view, self.tools_view, self.settings_view):
            self.pages.addWidget(page)
        central.addWidget(self.pages, 1)
        self.filmstrip = QListView()
        self.filmstrip.setModel(self.model)
        self.filmstrip.setSelectionModel(self.library_view.selection)
        self.filmstrip.setFlow(QListView.Flow.LeftToRight)
        self.filmstrip.setWrapping(False)
        self.filmstrip.setItemDelegate(PhotoDelegate(84, self.filmstrip, filmstrip=True))
        self.filmstrip.setUniformItemSizes(True)
        self.filmstrip.setFixedHeight(114)
        self.filmstrip.setSelectionMode(QListView.SelectionMode.ExtendedSelection)
        self.filmstrip.hide()
        central.addWidget(self.filmstrip)
        self.main_splitter.addWidget(center)
        self.inspector = Inspector()
        self.main_splitter.addWidget(self.inspector)
        self.main_splitter.setSizes([190, 1000, 310])
        layout.addWidget(self.main_splitter, 1)
        self.setCentralWidget(root)
        self.status_label = QLabel("Ready · all processing stays local")
        self.statusBar().addWidget(self.status_label, 1)
        self.pixel_label = QLabel("")
        self.statusBar().addPermanentWidget(self.pixel_label)
        self.progress = QProgressBar()
        self.progress.setFixedWidth(170)
        self.progress.setTextVisible(False)
        self.progress.hide()
        self.statusBar().addPermanentWidget(self.progress)
        self.cancel = QPushButton("Cancel tasks")
        self.cancel.clicked.connect(self.tasks.cancel_all)
        self.cancel.hide()
        self.statusBar().addPermanentWidget(self.cancel)
        self.nav.currentChanged.connect(self.change_page)
        self.library_view.current_changed.connect(self.select_photo)
        self.library_view.selection_changed.connect(lambda photos: self.library_view.selection_label.setText(f"{len(photos)} selected"))
        self.library_view.search_changed.connect(self.search_changed)
        self.library_view.sort_changed.connect(self.sort_changed)
        self.library_view.column_sort_changed.connect(self.sort_column_changed)
        self.library_view.open_photo.connect(lambda: self.nav.setCurrentIndex(1))
        self.library_view.filter_requested.connect(self.show_filters)
        self.library_view.page_requested.connect(self.turn_page)
        self.library_view.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.library_view.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.library_view.grid.customContextMenuRequested.connect(lambda p: self.context_menu(self.library_view.grid, p))
        self.library_view.table.customContextMenuRequested.connect(lambda p: self.context_menu(self.library_view.table, p))
        self.analyze_view.analyze_requested.connect(self.analyze_selected)
        self.analyze_view.full_resolution.toggled.connect(lambda: self.analyze_current())
        self.analyze_view.overlay_changed.connect(self.update_overlay)
        self.analyze_view.roi_requested.connect(self.measure_roi)
        self.analyze_view.viewer.full_resolution_requested.connect(self.load_full_resolution)
        self.analyze_view.viewer.pixel_sampled.connect(self.pixel_sampled)
        self.edit_view.viewer.pixel_sampled.connect(self.pixel_sampled)
        self.edit_view.viewer.full_resolution_requested.connect(lambda: self.message("Editing uses a scaled interactive preview. Export renders the full-resolution source."))
        self.edit_view.recipe_changed.connect(self.recipe_changed)
        self.edit_view.preset_save_requested.connect(self.save_preset)
        self.edit_view.preset_apply_requested.connect(self.apply_preset)
        self.edit_view.crop_select.toggled.connect(lambda enabled: self.render_edit())
        self.compare_view.selection_requested.connect(self.compare_selection)
        self.compare_view.error.connect(self.show_error)
        self.inspector.organization_changed.connect(self.update_organization)
        self.inspector.text_saved.connect(self.save_text)
        self.inspector.metadata_export_requested.connect(self.export_metadata)
        self.inspector.palette_export_requested.connect(self.export_palette)
        self.statistics_view.refresh_requested.connect(self.refresh_statistics)
        self.statistics_view.csv_requested.connect(self.export_stats)
        self.statistics_view.png_requested.connect(lambda: self.save_plot(self.statistics_view.plot))
        self.tools_view.action_requested.connect(self.tool_action)
        self.tools_view.experiment_requested.connect(self.run_experiment)
        self.settings_view.saved.connect(self.apply_settings)
        self.settings_view.error.connect(self.show_error)

    def build_menu(self):
        file_menu = self.menuBar().addMenu("File")
        for title, callback in (("Import photographs…", self.import_files), ("Import folder…", self.import_folder), ("Open library…", self.open_library), ("Create library…", self.new_library), ("Refresh sources", self.refresh_sources), ("Export photographs…", self.export_photos), ("Export metadata…", self.export_metadata), ("Quit", self.close)):
            file_menu.addAction(title, callback)
        review = self.menuBar().addMenu("Photo")
        for title, callback in (("Analyze selected", self.analyze_selected), ("Full-screen preview", self.fullscreen_preview), ("Compare selected", self.compare_selection), ("Add selected to album…", self.add_to_album), ("Remove selected from album", self.remove_from_album), ("Remove library references…", self.remove_references), ("Relink missing source…", self.relink)):
            review.addAction(title, callback)
        workspaces = self.menuBar().addMenu("Workspace")
        for i, name in enumerate(NAVIGATION):
            workspaces.addAction(name, lambda checked=False, index=i: self.nav.setCurrentIndex(index))
        help_menu = self.menuBar().addMenu("Help")
        help_menu.addAction("Keyboard shortcuts", self.show_shortcuts)
        help_menu.addAction("Optical and sensor protocols", self.show_protocols)
        help_menu.addAction("Measurement limitations", self.show_limitations)
        help_menu.addAction("About LensLab", lambda: QMessageBox.about(self, "LensLab", "LensLab 0.2.0\nOffline photography and optical science.\nOriginal project code: MIT. See THIRD_PARTY_NOTICES.md for dependency terms."))

    def build_shortcuts(self):
        bindings = [("Ctrl+O", self.import_files), ("Ctrl+Shift+O", self.import_folder), ("Ctrl+F", self.focus_search), ("Ctrl+A", self.select_all),
                    ("Left", lambda: self.navigate(-1)), ("Right", lambda: self.navigate(1)), ("Space", self.fullscreen_preview),
                    ("F", lambda: self.active_viewer().fit_image()), ("Z", lambda: self.active_viewer().toggle_actual()),
                    ("P", lambda: self.update_organization({"flag": "accepted"})), ("X", lambda: self.update_organization({"flag": "rejected"})),
                    ("C", self.compare_selection), ("H", lambda: self.analyze_view.histogram_panel.setVisible(not self.analyze_view.histogram_panel.isVisible())),
                    ("Ctrl+Z", self.edit_view.undo), ("Ctrl+Shift+Z", self.edit_view.redo), ("Ctrl+E", self.export_photos), ("Escape", self.escape)]
        bindings += [(str(i), lambda n=i: self.update_organization({"rating": n})) for i in range(6)]
        self.shortcut_actions = []
        for key, callback in bindings:
            action = QAction(self)
            action.setShortcut(QKeySequence(key))
            action.triggered.connect(lambda _, fn=callback, k=key: self.shortcut(fn, k))
            self.addAction(action)
            self.shortcut_actions.append(action)

    def shortcut(self, callback, key):
        if 4 <= self.nav.currentIndex() <= 7 and key in ("P","X","C","H","Ctrl+Z","Ctrl+Shift+Z","Left","Right","Space","Ctrl+A","0","1","2","3","4","5"):
            return
        from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QLineEdit, QPlainTextEdit, QTextEdit
        focus = QApplication.focusWidget()
        if key != "Ctrl+F" and isinstance(focus, (QLineEdit, QPlainTextEdit, QTextEdit, QAbstractSpinBox, QComboBox)):
            return
        callback()

    def update_shortcut_focus(self, previous, current):
        from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QLineEdit, QPlainTextEdit, QTextEdit
        text_input = isinstance(current, (QLineEdit, QPlainTextEdit, QTextEdit, QAbstractSpinBox, QComboBox))
        for action in self.shortcut_actions:
            action.setEnabled(not text_input or action.shortcut().toString() == "Ctrl+F")

    def active_viewer(self):
        if 4 <= self.nav.currentIndex() <= 7:
            return self.pages.currentWidget().viewer
        if self.nav.currentIndex() == 3:
            return self.edit_view.viewer
        if self.nav.currentIndex() == 2:
            return self.compare_view.viewers[0]
        return self.analyze_view.viewer

    def focus_search(self):
        self.nav.setCurrentIndex(0)
        self.library_view.search.setFocus()
        self.library_view.search.selectAll()

    def select_all(self):
        self.library_view.grid.selectAll()

    def escape(self):
        self.analyze_view.roi.setChecked(False)
        self.edit_view.crop_select.setChecked(False)
        if self.isFullScreen():
            self.showNormal()

    def message(self, text):
        self.status_label.setText(text)

    def show_error(self, text):
        if self.closing:
            return
        if text.startswith("Operation cancelled"):
            self.message(text)
            return
        log.warning("User-visible error: %s", text)
        QMessageBox.warning(self, "LensLab", text[:4000])

    def run_task(self, title, function, done=None):
        self.busy_count += 1
        self.progress.show()
        self.progress.setRange(0, 0)
        self.cancel.show()
        self.message(title)
        def success(result):
            if not self.closing:
                if done:
                    done(result)
                else:
                    self.message(title + " · complete")
        def finished():
            self.busy_count = max(0, self.busy_count - 1)
            if not self.busy_count:
                self.progress.hide()
                self.cancel.hide()
        return self.tasks.submit(function, success, self.show_error, self.task_progress, finished)

    def task_progress(self, done, total, message):
        if total:
            self.progress.setRange(0, total)
            self.progress.setValue(done)
        else:
            self.progress.setRange(0, 0)
        self.message(message)

    def selected(self, *, all_if_empty=False):
        photos = self.library_view.selected_photos()
        if not photos and self.current:
            photos = [self.current]
        if not photos and all_if_empty:
            photos = list(self.model.photos)
        return photos

    def require_photos(self, *, all_if_empty=False):
        photos = self.selected(all_if_empty=all_if_empty)
        if not photos:
            self.message("Import and select photographs in Library first.")
        return photos

    def turn_page(self, delta):
        self.catalog_page = max(0, self.catalog_page + delta)
        self.refresh_library()

    def refresh_library(self):
        self.query_generation += 1
        generation = self.query_generation
        from dataclasses import replace
        repository, filters, sort, descending = self.repository, replace(self.filters), self.sort, self.sort_descending
        query = (repository, filters, sort, descending)
        if query != self.last_query:
            self.catalog_page = 0
            self.last_query = query
        page, size = self.catalog_page, self.page_size
        unpaged = self.library_view.all_pages.isChecked()
        def work(ctx):
            total = repository.query(filters, count_only=True)
            number = 0 if unpaged else min(page, max(0, (total-1)//size))
            ctx.check()
            return number, total, repository.query(filters, sort=sort, descending=descending,
                                                   limit=None if unpaged else size, offset=number*size)
        def done(result):
            if generation == self.query_generation and repository is self.repository:
                self.catalog_page, total, photos = result
                self.library_view.set_photos(photos)
                self.library_view.show_page(self.catalog_page, total, size)
                if self.current:
                    updated = next((p for p in photos if p.id == self.current.id), None)
                    if updated:
                        self.current = updated
                        self.inspector.set_photo(updated)
                    else:
                        self.clear_current()
                self.message(f"{total:,} photographs · {self.repository.db.path.name}")
        self.tasks.submit(work, done, self.show_error)

    def refresh_albums(self):
        self.sidebar_tree.clear()
        for caption, key in (("All photographs", "all"), ("♥  Favorites", "favorite"), ("✓  Accepted", "accepted"), ("×  Rejected", "rejected"), ("◉  Needs review", "review"), ("Missing originals", "missing")):
            item = QTreeWidgetItem([caption])
            item.setData(0, Qt.ItemDataRole.UserRole, key)
            self.sidebar_tree.addTopLevelItem(item)
        heading = QTreeWidgetItem(["ALBUMS"])
        heading.setFlags(Qt.ItemFlag.NoItemFlags)
        self.sidebar_tree.addTopLevelItem(heading)
        for album_id, name, count in self.repository.albums():
            item = QTreeWidgetItem([f"{name}  ({count})"])
            item.setData(0, Qt.ItemDataRole.UserRole, album_id)
            self.sidebar_tree.addTopLevelItem(item)

    def sidebar_clicked(self, item, column):
        key = item.data(0, Qt.ItemDataRole.UserRole)
        self.filters.favorite = key == "favorite"
        self.filters.flag = key if key in ("accepted", "rejected", "review") else ""
        self.filters.missing_only = key == "missing"
        self.filters.album_id = key if isinstance(key, int) else None
        self.nav.setCurrentIndex(0)
        self.refresh_library()

    def search_changed(self, text):
        self.filters.search = text
        self.search_timer.start()

    def sort_changed(self, key):
        self.sort = key
        self.sort_descending = key in ("rating", "quality", "size", "resolution")
        self.refresh_library()

    def sort_column_changed(self, key, descending):
        self.sort = key
        self.sort_descending = descending
        self.refresh_library()

    def show_filters(self):
        def done(photos):
            dialog = FilterDialog(self.filters, photos, self)
            if dialog.exec():
                try:
                    self.filters = dialog.result_filter()
                    self.refresh_library()
                except ValueError as error:
                    self.show_error(str(error))
        self.tasks.submit(lambda ctx: self.repository.query(), done, self.show_error)

    def import_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Import photographs", self.settings.import_folder, IMAGE_FILTER)
        if files:
            self.import_paths([Path(f) for f in files])

    def import_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Import folder recursively", self.settings.import_folder)
        if folder:
            self.settings.import_folder = folder
            self.import_paths([Path(folder)])

    def toggle_sidebar(self):
        self.sidebar.setVisible(not self.sidebar.isVisible())
        if self.nav.currentIndex() not in range(4, 8):
            self.settings.sidebar_visible = self.sidebar.isVisible()

    def stop_monitor(self):
        self.poll_timer.stop()
        self.monitor = None
        self.watch.setText("Watch folder…")
        self.watch.setToolTip("")

    def watch_folder(self):
        if self.monitor:
            self.stop_monitor()
            return
        folder = QFileDialog.getExistingDirectory(self, "Automatically import this folder and subfolders")
        if folder:
            self.monitor = FolderMonitor(folder)
            self.watch.setText("Stop watching")
            self.watch.setToolTip(folder)
            self.poll_timer.start()
            self.poll_folder()

    def poll_folder(self):
        if self.closing or self.busy_count or not self.monitor or getattr(self, "polling", False):
            return
        self.polling = True
        monitor, repo = self.monitor, self.repository
        def done(result):
            if result and repo is self.repository and not self.closing:
                self.refresh_library()
                self.message(f"Watched folder · {result['imported']} imported · {len(result['errors'])} retrying")
        def failed(error):
            if self.monitor is monitor:
                self.stop_monitor()
                self.message(error)
        self.tasks.submit(lambda ctx: monitor.poll(repo, ctx), done, failed,
                          finished=lambda: setattr(self, "polling", False))

    def import_paths(self, paths):
        repository = self.repository
        def done(result):
            self.refresh_library()
            self.refresh_albums()
            self.message(f"Imported {result['imported']} · unchanged {result['unchanged']} · relocated {result['relocated']} · missing {result['missing']}")
            if result["errors"]:
                self.show_error("Some files could not be imported:\n\n" + "\n".join(result["errors"][:20]))
        self.run_task("Scanning photographs…", lambda ctx: import_paths(repository, paths, ctx), done)

    def refresh_sources(self):
        repository = self.repository
        def work(ctx):
            roots = repository.roots()
            roots += [Path(p.path) for p in repository.query() if Path(p.path).exists() and not any(Path(p.path).is_relative_to(root) for root in roots)]
            return import_paths(repository, roots, ctx)
        self.run_task("Refreshing imported sources…", work, lambda result: (self.refresh_library(), self.message(f"Refresh complete · {result['imported']} updated · {result['relocated']} relocated · {result['missing']} missing"), self.show_error("\n".join(result["errors"][:15])) if result["errors"] else None))

    def clear_current(self):
        self.preview_generation += 1
        self.current = self.loaded = self.current_analysis = None
        self.analyze_view.viewer.clear()
        self.edit_view.viewer.clear()
        self.inspector.set_photo(None)
        self.inspector.set_analysis(None)
        self.analyze_view.set_analysis(None)

    def select_photo(self, photo):
        if not photo or self.closing:
            return
        if self.edit_view.timer.isActive():
            self.edit_view.commit()
        self.preview_generation += 1
        generation = self.preview_generation
        self.current, self.loaded, self.current_analysis = photo, None, None
        self.last_roi = None
        self.inspector.set_photo(photo)
        self.inspector.set_analysis(None)
        self.analyze_view.set_analysis(None)
        self.analyze_view.viewer.clear()
        self.edit_view.viewer.clear()
        self.analyze_view.title.setText(photo.filename)
        self.edit_view.set_photo(photo.id, self.repository.recipe(photo.id))
        if photo.missing:
            self.message("Original is missing. Use Tools → Storage & sources → Relink.")
            return
        raw_preview = self.settings.raw_preview and self.nav.currentIndex() != 1
        def done(loaded):
            if generation != self.preview_generation:
                return
            self.loaded = loaded
            self.analyze_view.viewer.set_image(loaded.rgb, loaded.original_size)
            self.analyze_view.representation.setText(loaded.representation)
            self.render_edit()
            if self.nav.currentIndex() == 1:
                self.analyze_current()
        self.tasks.submit(lambda ctx: load_image(photo.path, 1600, raw_preview=raw_preview), done, self.show_error)
        self.filmstrip.scrollTo(self.library_view.selection.currentIndex())

    def change_page(self, index):
        self.pages.setCurrentIndex(index)
        self.sidebar.setVisible(self.settings.sidebar_visible and index not in range(4, 8))
        self.pixel_label.clear()
        if index in range(4, 8):
            self.message("Select inputs from Library or use the workspace controls.")
        self.inspector.setVisible(index in (0, 1))
        self.filmstrip.setVisible(index in (1, 3))
        if index == 0:
            self.refresh_library()
        elif index == 1 and self.current:
            if self.loaded and self.current.path.lower().endswith(tuple(RAW_EXTENSIONS)) and "embedded" in self.loaded.representation:
                self.select_photo(self.current)
            else:
                self.analyze_current()
        elif index == 2 and not self.compare_view.photos:
            self.compare_selection()
        elif index == 3:
            self.render_edit()
        elif index == 8:
            self.refresh_statistics(self.statistics_view.selection_only.isChecked())
        elif index == 4:
            self.studio.select()
        elif index in (5, 7):
            lab = self.pages.currentWidget()
            if not lab.inputs and self.selected():
                lab.from_library()

    def analyze_current(self):
        if not self.current or self.current.missing:
            return
        photo, repository, options = self.current, self.repository, self.analysis_options()
        pending_key = (photo.id, json.dumps(options, sort_keys=True))
        if pending_key in self.analysis_pending:
            return
        generation = self.preview_generation
        self.analysis_pending.add(pending_key)
        def done(result):
            if generation == self.preview_generation and self.current and self.current.id == photo.id and options == self.analysis_options():
                self.current_analysis = result
                self.inspector.set_analysis(result)
                self.inspector.setCurrentIndex(1)
                self.analyze_view.set_analysis(result)
                self.update_overlay(self.analyze_view.overlay.currentText())
                self.message(f"Measured {result['analysis_size'][0]} × {result['analysis_size'][1]} · {result['representation']}")
        worker = self.tasks.submit(lambda ctx: analyze_photo(repository, photo, options), done, self.show_error)
        worker.signals.finished.connect(lambda: self.analysis_pending.discard(pending_key))

    def analysis_options(self):
        options = self.settings.analysis_options()
        if self.analyze_view.full_resolution.isChecked():
            options["max_size"] = None
        return options

    def analyze_selected(self):
        photos = self.require_photos(all_if_empty=True)
        if not photos:
            return
        repository, options = self.repository, self.analysis_options()
        def done(result):
            self.refresh_library()
            if self.current and self.current.id in result["results"]:
                self.current_analysis = result["results"][self.current.id]
                self.inspector.set_analysis(self.current_analysis)
                self.analyze_view.set_analysis(self.current_analysis)
                self.update_overlay(self.analyze_view.overlay.currentText())
            self.message(f"Analyzed {len(result['results'])} photographs")
            if result["errors"]:
                self.show_error("\n".join(result["errors"][:20]))
        self.run_task("Analyzing photographs…", lambda ctx: analyze_batch(repository, photos, options, ctx), done)

    def update_overlay(self, mode):
        if not self.loaded:
            return
        image, analysis, generation = self.loaded, self.current_analysis, self.preview_generation
        if mode in ("Sharpness map", "Noise map") and analysis is None:
            self.analyze_current()
            return
        shadow, highlight = self.settings.shadow_threshold, self.settings.highlight_threshold
        def done(rgb):
            if generation == self.preview_generation and mode == self.analyze_view.overlay.currentText():
                self.analyze_view.viewer.set_image(rgb, image.original_size, preserve=True)
        self.tasks.submit(lambda ctx: diagnostic_overlay(image.rgb, mode, analysis, shadow, highlight), done, self.show_error)

    def load_full_resolution(self):
        if not self.current:
            return
        photo, generation = self.current, self.preview_generation
        mode = self.analyze_view.overlay.currentText()
        analysis = self.current_analysis
        def work(ctx):
            image = load_image(photo.path, raw_preview=False)
            return image, diagnostic_overlay(image.rgb, mode, analysis, self.settings.shadow_threshold, self.settings.highlight_threshold)
        def done(result):
            if generation == self.preview_generation:
                image, rgb = result
                self.analyze_view.viewer.set_image(rgb, image.original_size, preserve=True)
                self.message("Full-resolution pixels loaded · sample values refer to the current rendered view")
        self.run_task("Loading full-resolution photograph…", work, done)

    def measure_roi(self, roi):
        self.last_roi = roi
        if not self.current:
            return
        photo, generation, options = self.current, self.preview_generation, self.settings.analysis_options()
        options.pop("max_size")
        def work(ctx):
            loaded = load_image(photo.path, raw_preview=False)
            x1, y1, x2, y2 = roi
            h, w = loaded.rgb.shape[:2]
            crop = loaded.rgb[int(y1 * h):max(int(y1 * h) + 1, int(y2 * h)), int(x1 * w):max(int(x1 * w) + 1, int(x2 * w))]
            # Explicitly resize the ROI to the configured standard for comparison.
            image = Image.fromarray(crop)
            image.thumbnail((self.settings.analysis_size, self.settings.analysis_size))
            result = analyze_array(np.array(image), original_size=(crop.shape[1], crop.shape[0]), **options)
            result["representation"] = "Selected ROI · " + loaded.representation
            return result
        def done(result):
            if generation == self.preview_generation:
                self.inspector.set_analysis(result)
                self.analyze_view.set_analysis(result)
                self.message("ROI measurements shown. Global cached measurements are unchanged. Select another photo to restore the global view.")
        self.run_task("Measuring selected region…", work, done)

    def pixel_sampled(self, x, y, r, g, b):
        if self.settings.units == "normalized" and self.loaded:
            coordinates = f"{x / max(1, self.loaded.original_size[0]):.3f}, {y / max(1, self.loaded.original_size[1]):.3f}"
        else:
            coordinates = f"{x}, {y}"
        self.last_sample = f"#{r:02X}{g:02X}{b:02X}"
        self.pixel_label.setText(f"({coordinates})  RGB {r} {g} {b}  {self.last_sample}")
        self.pixel_label.setToolTip("Rendered view values; previews may be resampled. Use 100% for full-resolution samples. Click to copy HEX.")
        self.pixel_label.mousePressEvent = lambda event: QApplication.clipboard().setText(self.last_sample)

    def recipe_changed(self, recipe):
        if not self.current or self.edit_view.photo_id != self.current.id:
            return
        self.repository.save_recipe(self.current.id, recipe)
        self.render_edit()

    def render_edit(self):
        if not self.loaded:
            return
        self.edit_generation += 1
        generation, preview = self.edit_generation, self.preview_generation
        rgb = self.loaded.rgb
        recipe = self.edit_view.adjustments.to_dict()
        original = self.edit_view.before.isChecked() or self.edit_view.crop_select.isChecked()
        def done(edited):
            if generation == self.edit_generation and preview == self.preview_generation:
                # Edited previews use pixel coordinates in the edited preview, not source coordinates.
                self.edit_view.viewer.set_image(edited, preserve=not self.edit_view.crop_select.isChecked())
        self.tasks.submit(lambda ctx: rgb.copy() if original else apply_adjustments(rgb, Adjustments.from_dict(recipe)), done, self.show_error)

    def navigate(self, step):
        index = self.library_view.selection.currentIndex().row()
        self.library_view.select_row(max(0, min(len(self.model.photos) - 1, index + step)))

    def update_organization(self, changes):
        photos = self.require_photos()
        if photos:
            self.repository.update([p.id for p in photos], **changes)
            if self.current:
                self.current = self.repository.get(self.current.id)
                self.inspector.set_photo(self.current)
            self.refresh_library()

    def save_text(self, tags, notes):
        if self.current:
            self.repository.update([self.current.id], tags=tags, notes=notes)
            self.current = self.repository.get(self.current.id)
            self.refresh_library()

    def create_album(self):
        name, ok = QInputDialog.getText(self, "Create virtual album", "Album name")
        if ok and name.strip():
            self.repository.create_album(name)
            self.refresh_albums()

    def add_to_album(self):
        photos = self.require_photos()
        if not photos:
            return
        names = [name for _, name, _ in self.repository.albums()]
        name, ok = QInputDialog.getItem(self, "Add to virtual album", "Choose or enter an album", names, 0, True)
        if ok and name.strip():
            album_id = self.repository.create_album(name)
            self.repository.album_members(album_id, [p.id for p in photos])
            self.refresh_albums()

    def remove_from_album(self):
        if self.filters.album_id is not None:
            self.repository.album_members(self.filters.album_id, [p.id for p in self.selected()], remove=True)
            self.refresh_library()
            self.refresh_albums()

    def remove_references(self):
        photos = self.require_photos()
        if photos and QMessageBox.question(self, "Remove library references", f"Remove {len(photos)} photo references and their local notes, ratings and recipes? Source files remain on disk.") == QMessageBox.StandardButton.Yes:
            self.repository.remove_references([p.id for p in photos])
            self.clear_current()
            self.refresh_library()
            self.refresh_albums()

    def compare_selection(self, photos=None):
        photos = photos if isinstance(photos, list) else self.require_photos()
        if photos:
            self.compare_view.set_photos(photos[:4])
            self.nav.setCurrentIndex(2)

    def fullscreen_preview(self):
        if not self.loaded:
            self.message("Select a photograph first.")
            return
        photos = list(self.model.photos)
        index = next((i for i, photo in enumerate(photos) if photo.id == self.current.id), 0)
        dialog = FullscreenDialog(photos, index, self.loaded, self.tasks, self.settings.raw_preview, self)
        dialog.error.connect(self.show_error)
        dialog.showFullScreen()
        dialog.exec()
        selected_index = dialog.index
        dialog.release()
        dialog.deleteLater()
        if selected_index != index:
            self.library_view.select_row(selected_index)

    def export_photos(self):
        return self.output.export_photos()

    def export_completed(self, result):
        return self.output.export_completed(result)

    def export_metadata(self):
        return self.output.export_metadata()

    def export_palette(self):
        return self.output.export_palette()

    def save_preset(self):
        return self.output.save_preset()

    def update_presets(self):
        return self.output.update_presets()

    def apply_preset(self, name):
        return self.output.apply_preset(name)

    def refresh_statistics(self, selected_only=False):
        return self.statistics.refresh_statistics(selected_only)

    def export_stats(self):
        return self.statistics.export_stats()

    def save_plot(self, plot):
        return self.statistics.save_plot(plot)

    def tool_action(self, action):
        return self.workflow.tool_action(action)

    def find_duplicates(self, mode):
        return self.workflow.find_duplicates(mode)

    def rename_photos(self):
        return self.workflow.rename_photos()

    def move_photos(self, photos=None):
        return self.workflow.move_photos(photos)

    def create_contact_sheet(self):
        return self.workflow.create_contact_sheet()

    def create_report(self):
        return self.output.create_report()

    def export_analysis(self):
        return self.output.export_analysis()

    def extract_image(self, action):
        return self.workflow.extract_image(action)

    def storage_report(self):
        return self.workflow.storage_report()

    def clear_thumbnails(self):
        return self.workflow.clear_thumbnails()

    def clear_analysis(self):
        return self.workflow.clear_analysis()

    def relink(self):
        return self.workflow.relink()

    def run_experiment(self, kind):
        return self.statistics.run_experiment(kind)

    def export_experiment(self):
        return self.statistics.export_experiment()

    def apply_settings(self, settings):
        analysis_changed = settings.analysis_options() != self.settings.analysis_options()
        self.settings = settings
        apply_theme(QApplication.instance(), settings.theme, settings.accent)
        self.library_view.size_slider.setValue(settings.thumbnail_size)
        self.cache = ThumbnailCache(Path(settings.cache_location) if settings.cache_location else cache_dir(), settings.cache_limit_mb)
        self.model.cache = self.cache
        if analysis_changed:
            self.clear_analysis()
        self.message("Preferences saved")

    def open_library(self):
        target, _ = QFileDialog.getOpenFileName(self, "Open LensLab library", "", "LensLab library (*.sqlite *.db)")
        if target:
            self.switch_library(Path(target))

    def new_library(self):
        target, _ = QFileDialog.getSaveFileName(self, "Create LensLab library", "photographs.sqlite", "LensLab library (*.sqlite)")
        if target:
            self.switch_library(Path(target))

    def switch_library(self, path):
        if self.tasks.workers:
            self.message("Wait for current background tasks to finish before switching libraries.")
            return
        try:
            self.repository = Repository(path)
            self.stop_monitor()
            self.studio.reset()
            for lab in self.labs:
                lab.reset()
            self.settings.last_library = str(path.resolve())
            self.compare_view.repository = self.repository
            self.compare_view.photos = []
            self.clear_current()
            self.filters = LibraryFilter()
            self.library_view.search.clear()
            self.library_label.setText(path.stem)
            self.refresh_library()
            self.refresh_albums()
            self.update_presets()
            self.settings.save()
        except Exception as error:
            self.show_error(f"Could not open this library: {error}")

    def context_menu(self, view, point):
        index = view.indexAt(point)
        if index.isValid() and not self.library_view.selection.isSelected(index):
            self.library_view.selection.setCurrentIndex(index, QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows)
        menu = QMenu(self)
        for caption, callback in (("Analyze", lambda: self.nav.setCurrentIndex(1)), ("Full-screen preview", self.fullscreen_preview), ("Compare selected", self.compare_selection), ("Edit", lambda: self.nav.setCurrentIndex(3)), ("Add to album…", self.add_to_album), ("Export…", self.export_photos)):
            menu.addAction(caption, callback)
        ratings = menu.addMenu("Rating")
        for i in range(6):
            ratings.addAction(str(i) + " stars", lambda n=i: self.update_organization({"rating": n}))
        menu.exec(view.viewport().mapToGlobal(point))

    def show_shortcuts(self):
        QMessageBox.information(self, "Keyboard shortcuts", "Ctrl+O  Import files\nCtrl+Shift+O  Import folder\nCtrl+F  Search\nCtrl+A  Select all\nLeft / Right  Previous / next photo\nSpace  Full-screen preview\nF  Fit image\nZ  Toggle 100%\n0–5  Set rating\nP / X  Accept / reject\nC  Compare selection\nH  Toggle histogram\nCtrl+Z / Ctrl+Shift+Z  Undo / redo edit\nCtrl+E  Export\nEscape  Exit full-screen / region selection\n\nPhoto shortcuts are suppressed while editing text.")

    def show_protocols(self):
        from PySide6.QtWidgets import QTextBrowser
        path = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])) / "docs/PROTOCOLS.md"
        if not path.exists():
            self.show_error("Missing docs/PROTOCOLS.md. Reinstall the full distribution.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("LensLab   /   Measurement protocols")
        layout = QVBoxLayout(dialog)
        guide = QTextBrowser()
        guide.setOpenExternalLinks(True)
        guide.setMarkdown(path.read_text(encoding="utf-8"))
        layout.addWidget(guide)
        dialog.resize(810, 700)
        dialog.exec()

    def show_limitations(self):
        from lenslab.services.reports import LIMITATIONS
        QMessageBox.information(self, "Measurement limitations", LIMITATIONS + "\n\nAnalyze uses a demosaiced sRGB rendering. Use Sensor for controlled Bayer darks and flats. Dynamic range there is a saturation-headroom estimate. Warm/cool balance is descriptive and does not recover calibrated scene temperature. Difference/SSIM require aligned images. Lens laboratory tests require controlled targets. See docs/ALGORITHMS.md for formulas and thresholds.")

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            self.import_paths(paths)
            event.acceptProposedAction()

    def closeEvent(self, event: QCloseEvent):
        if not self._closing_ready and (self.tasks.workers or self.thumbnails.workers):
            self.closing = True
            self.tasks.cancel_all()
            self.thumbnails.cancel_all()
            self.message("Finishing active image work before closing…")
            event.ignore()
            QTimer.singleShot(100, self.close_when_idle)
            return
        try:
            if self.edit_view.timer.isActive():
                self.edit_view.commit()
            self.settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
            self.settings.panel_state = bytes(self.main_splitter.saveState().toBase64()).decode()
            if self.nav.currentIndex() not in range(4, 8):
                self.settings.sidebar_visible = self.sidebar.isVisible()
            self.settings.thumbnail_size = self.library_view.size_slider.value()
            self.settings.save()
        except (ValueError, OSError):
            log.exception("Could not save preferences while closing")
        event.accept()

    def close_when_idle(self):
        if self.tasks.workers or self.thumbnails.workers:
            QTimer.singleShot(100, self.close_when_idle)
        else:
            self._closing_ready = True
            self.close()
