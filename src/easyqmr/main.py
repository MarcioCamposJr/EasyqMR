"""Desktop entry point; importing the core never imports Qt."""

import sys


def main() -> int:
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print('Install the desktop extra: pip install "easyqmr[desktop]"', file=sys.stderr)
        return 2

    from easyqmr.ui.theme import configure_theme
    from easyqmr.ui.window import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("EasyqMR")
    app.setOrganizationName("Inbrain Lab")
    configure_theme(app)
    window = MainWindow()
    window.show()
    return app.exec()
