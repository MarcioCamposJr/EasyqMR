"""Desktop entry point; importing the core never imports Qt."""

import sys


def main() -> int:
    try:
        from PySide6.QtWidgets import QApplication
        from vtkmodules.vtkCommonCore import vtkVersion  # noqa: F401
    except ImportError:
        print(
            "Run from the project directory with uv run easyqmr.\n"
            'To install with pip, run pip install ".[desktop,brain]".',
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
