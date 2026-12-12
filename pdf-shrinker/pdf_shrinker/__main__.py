"""PDF 축소 앱 실행 진입점."""

import sys

from PySide6.QtWidgets import QApplication

from pdf_shrinker.gui import Window


def main() -> int:
    """Windows 데스크톱 앱을 실행한다."""
    app = QApplication(sys.argv)
    window = Window()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
