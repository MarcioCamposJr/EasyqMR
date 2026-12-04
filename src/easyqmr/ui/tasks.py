"""One background task at a time, with cooperative cancellation and Qt signals."""

from PySide6.QtCore import QThread, Signal

from easyqmr.core.t2 import ProcessingCancelled


class Task(QThread):
    succeeded = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    progress = Signal(int, int)

    def __init__(self, operation, parent=None):
        super().__init__(parent)
        self.operation = operation

    def run(self):
        try:
            result = self.operation(self.progress.emit, self.isInterruptionRequested)
        except ProcessingCancelled:
            self.cancelled.emit()
        except Exception as error:
            self.failed.emit(str(error))
        else:
            self.succeeded.emit(result)
