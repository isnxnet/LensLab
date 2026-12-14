from __future__ import annotations

import argparse
import logging
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from lenslab.config import Settings, data_dir
from lenslab.ui.main_window import MainWindow
from lenslab.ui.themes import apply_theme


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LensLab — offline native photography studio")
    parser.add_argument("paths", nargs="*", type=Path, help="Photographs or folders to import")
    parser.add_argument("--library", type=Path, help="SQLite library to open")
    parser.add_argument("--smoke-test", action="store_true", help="Launch the real window, then close after background tasks settle")
    args = parser.parse_args(argv)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("LensLab")
    app.setOrganizationName("LensLab")
    app.setApplicationVersion("0.2.0")
    handler = RotatingFileHandler(data_dir() / "lenslab.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
    settings = Settings.load()
    apply_theme(app, settings.theme, settings.accent)
    try:
        window = MainWindow(settings, args.library)
    except Exception as error:
        logging.exception("Unable to start LensLab")
        QMessageBox.critical(None, "LensLab could not open the library", f"{error}\n\nTry a new library using: python main.py --library new-library.sqlite")
        return 1
    window.show()
    if args.paths:
        QTimer.singleShot(0, lambda: window.import_paths(args.paths))
    if args.smoke_test:
        smoke_start = time.monotonic()
        smoke_status = {"code": 0}
        def smoke_step():
            if time.monotonic() - smoke_start > 45:
                logging.error("Smoke verification timed out")
                smoke_status["code"] = 1
                window.close()
            elif window.tasks.workers or window.thumbnails.workers:
                QTimer.singleShot(100, smoke_step)
            elif window.model.rowCount() and window.current is None:
                window.library_view.select_row(0)
                window.nav.setCurrentIndex(1)
                QTimer.singleShot(100, smoke_step)
            elif window.current and window.current_analysis is None:
                QTimer.singleShot(100, smoke_step)
            elif window.current and not smoke_status.get("studio"):
                smoke_status["studio"] = True
                window.nav.setCurrentIndex(4)
                QTimer.singleShot(120, smoke_step)
            elif window.current and not smoke_status.get("scopes"):
                if window.studio.plot.selector.count() != 2:
                    logging.error("Studio scope generation failed")
                    smoke_status["code"] = 1
                    window.close()
                    return
                window.studio.plot.selector.setCurrentIndex(1)
                smoke_status["scopes"] = True
                logging.info("Studio scopes loaded")
                QTimer.singleShot(100, smoke_step)
            else:
                if args.paths and not window.model.rowCount():
                    smoke_status["code"] = 1
                logging.info("Smoke verification complete: %s photos; analysis=%s", window.model.rowCount(), bool(window.current_analysis))
                window.close()
        QTimer.singleShot(500, smoke_step)
        app.exec()
        return smoke_status["code"]
    return app.exec()
