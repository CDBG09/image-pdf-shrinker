"""PySide6 데스크톱 앱 진입점."""

import sys
from multiprocessing import freeze_support

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from app.gui import strings
from app.gui.main_window import MainWindow
from app.jobs import register_image_formats
from app.settings import APP_NAME


def main() -> int:
    """Windows 앱 정보를 설정하고 메인 창을 연다."""
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(strings.TITLE)
    app.setStyle("Fusion")
    app.setFont(QFont("맑은 고딕", 10))
    register_image_formats()
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    freeze_support()
    raise SystemExit(main())
