def wait_task(window):
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    while window.task is not None:
        window.task.finished.connect(loop.quit)
        timer.start(30000)
        loop.exec()
        assert timer.isActive() or window.task is None, (
            "Background operation did not finish in time"
        )
        timer.stop()
