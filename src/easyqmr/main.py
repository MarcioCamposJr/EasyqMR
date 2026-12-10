"""Desktop entry point; importing the core never imports Qt."""

import sys


def main() -> int:
    try:
        from PySide6.QtWidgets import QApplication
        from vtkmodules.vtkCommonCore import vtkVersion  # noqa: F401
    except ImportError:
        print(
            "Run with desktop support: uv run --extra desktop easyqmr\n"
            'To install with pip, run from the project: pip install ".[desktop]"',
            file=sys.stderr,
        )
        return 2

    from easyqmr.ui.theme import configure_theme
    from easyqmr.ui.window import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("EasyqMR")
    app.setOrganizationName("Inbrain Lab")
    configure_theme(app)
    window = MainWindow()
    window.showMaximized()
    return app.exec()
