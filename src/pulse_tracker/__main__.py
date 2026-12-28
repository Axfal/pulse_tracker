"""Entry point for launching the Pulse Tracker desktop application."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from pulse_tracker.config import APP_NAME, APP_SLUG
from pulse_tracker.ui.brand import get_logo_icon
from pulse_tracker.ui.main_window import MainWindow
from pulse_tracker.ui.theme import build_stylesheet, load_google_fonts


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_SLUG)
    app.setWindowIcon(get_logo_icon())

    ui_fam, mono_fam = load_google_fonts(app)
    app.setStyleSheet(build_stylesheet(ui_fam, mono_fam))

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
