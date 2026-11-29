from __future__ import annotations

import logging
import threading
import traceback
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

log = logging.getLogger(__name__)


class Cancelled(Exception):
    pass


class TaskContext:
    def __init__(self, progress: Callable[[int, int, str], None] | None = None):
        self.cancelled = threading.Event()
        self._progress = progress or (lambda *_: None)

    def check(self):
        if self.cancelled.is_set():
            raise Cancelled("Operation cancelled. Completed outputs have been retained.")

    def progress(self, done: int, total: int, message: str):
        self.check()
        self._progress(done, total, message)


class WorkerSignals(QObject):
    result = Signal(object)
    error = Signal(str)
    progress = Signal(int, int, str)
    finished = Signal()


class Worker(QRunnable):
    def __init__(self, function: Callable):
        super().__init__()
        self.function = function
        self.signals = WorkerSignals()
        self.context = TaskContext(self.signals.progress.emit)

    @Slot()
    def run(self):
        try:
            self.context.check()
            self.signals.result.emit(self.function(self.context))
        except Cancelled as error:
            self.signals.error.emit(str(error))
        except Exception as error:
            log.error("Background operation failed: %s\n%s", error, traceback.format_exc())
            self.signals.error.emit(str(error) or "The operation could not be completed. See the application log.")
        finally:
            self.signals.finished.emit()


class TaskManager(QObject):
    """Own workers until completion; all UI callbacks use queued signal connections."""
    def __init__(self, parent=None, threads: int = 3):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(threads)
        self.workers: list[Worker] = []

    def submit(self, function, result=None, error=None, progress=None, finished=None) -> Worker:
        worker = Worker(function)
        self.workers.append(worker)
        if result:
            worker.signals.result.connect(result)
        if error:
            worker.signals.error.connect(error)
        if progress:
            worker.signals.progress.connect(progress)
        if finished:
            worker.signals.finished.connect(finished)
        worker.signals.finished.connect(lambda w=worker: self.workers.remove(w) if w in self.workers else None)
        self.pool.start(worker)
        return worker

    def cancel_all(self):
        for worker in list(self.workers):
            worker.context.cancelled.set()
