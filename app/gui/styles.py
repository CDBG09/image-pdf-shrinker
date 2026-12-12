"""메인 창의 Qt 위젯 스타일."""

import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPolygonF

_WINDOW_STYLE_TEMPLATE = """
QWidget#workspace { background: #f2f6f7; color: #17323a; }
QLabel { color: #23424b; }
QLabel#title { color: #122e36; font-size: 27px; font-weight: bold; }
QLabel#sectionTitle { color: #17323a; font-size: 16px; font-weight: bold; }
QLabel#fileCount, QLabel#customPreset {
    color: #005f50; background: #e6f3ee; border-radius: 8px;
    padding: 4px 9px; font-weight: bold;
}
QFrame#card { background: #ffffff; border: 1px solid #d7e3e6; border-radius: 13px; }
QFrame#divider { color: #e3ebed; }
QFrame#dropArea {
    background: #f7fbfa; border: 1px dashed #94bbb2; border-radius: 12px;
}
QLabel#dropHint { color: #23454b; font-size: 17px; font-weight: bold; }
QLabel#dropMark {
    color: #0a6758; background: #e3f1ed; border-radius: 14px;
    font-size: 28px; font-weight: bold;
}
QLabel#statusText { color: #294852; }
QLabel#qualityValue { color: #006959; min-width: 28px; font-weight: bold; }
QScrollArea#settingsScroll, QWidget#settingsInner { background: transparent; }
QLabel#notice {
    color: #7a4b00; background: #fff6e0; border-radius: 7px; padding: 6px 8px;
}
QLabel#estimate {
    color: #005f50; background: #e6f3ee; border-radius: 8px;
    padding: 7px 9px; font-weight: bold;
}
QPushButton {
    color: #233f49; background: #ffffff; border: 1px solid #bdced3;
    border-radius: 7px; min-height: 19px; padding: 7px 12px;
}
QPushButton:hover { background: #eaf4f2; border-color: #6eaa9d; }
QPushButton:focus, QComboBox:focus, QSpinBox:focus, QToolButton:focus { border-color: #13836e; }
QPushButton:pressed { background: #dcece8; }
QPushButton:disabled { color: #637981; background: #f1f5f6; border-color: #dce5e7; }
QPushButton#primary { color: #ffffff; background: #006c5a; border-color: #006c5a; font-weight: bold; }
QPushButton#primary:hover, QPushButton#primary:focus { background: #005545; border-color: #005545; }
QPushButton#primary:disabled { color: #58716e; background: #e1ebe8; border-color: #d5e4df; }
QCheckBox, QRadioButton { color: #23424b; spacing: 8px; }
QCheckBox:disabled, QRadioButton:disabled, QLabel:disabled { color: #667e85; }
QToolButton#advanced {
    padding: 8px 9px; border-radius: 7px; border: 1px solid #dbe7e9;
    background: #f5f8f9; color: #274650; font-weight: bold;
}
QToolButton#advanced:hover { background: #eaf4f2; }
QComboBox, QSpinBox {
    padding: 5px 6px; border: 1px solid #bacdd3; border-radius: 6px;
    color: #17363f; background: #ffffff;
}
QComboBox:disabled, QSpinBox:disabled { color: #667e85; background: #f2f6f7; }
QSpinBox:disabled { color: #b4c3c7; background: #f5f8f9; border-color: #e2eaec; }
QComboBox::drop-down {
    subcontrol-origin: padding; subcontrol-position: center right;
    width: 22px; border: 0; background: transparent;
}
QComboBox::down-arrow { image: url("@ARROW@"); width: 10px; height: 6px; }
QComboBox::down-arrow:disabled { image: url("@ARROW_DISABLED@"); }
QSlider::groove:horizontal { background: #dce7e8; border-radius: 2px; height: 4px; }
QSlider::sub-page:horizontal { background: #369982; border-radius: 2px; }
QSlider::handle:horizontal {
    background: #ffffff; border: 1px solid #15816d; border-radius: 7px;
    height: 12px; width: 12px; margin: -5px 0;
}
QSlider:disabled::sub-page:horizontal { background: #a6c9c1; }
QSlider:disabled::handle:horizontal { border-color: #99b6b0; background: #f2f6f7; }
QTableView {
    color: #1f3e47; background: #ffffff; alternate-background-color: #f5f9fa;
    border: 1px solid #dce7ea; border-radius: 7px;
    selection-color: #16453d; selection-background-color: #dcefe8;
}
QHeaderView::section {
    color: #425e66; background: #edf4f5; border: 0; border-bottom: 1px solid #dbe7ea;
    padding: 7px 4px; font-weight: bold;
}
QProgressBar {
    color: #193c42; background: #e8eff0; border: 0; border-radius: 6px;
    text-align: center; min-height: 17px;
}
QProgressBar::chunk { background: #70c8ac; border-radius: 6px; }
"""


def _arrow_image(path: Path, color: str) -> str:
    """드롭다운용 아래 화살표 PNG를 만들고 스타일시트에 쓸 경로를 돌려준다."""
    image = QImage(20, 12, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawPolygon(QPolygonF([QPointF(1, 1), QPointF(19, 1), QPointF(10, 11)]))
    painter.end()
    image.save(str(path), "PNG")
    return path.as_posix()


def window_style() -> str:
    """화살표 이미지를 임시 폴더에 만든 뒤 메인 창 스타일시트를 돌려준다."""
    folder = Path(tempfile.gettempdir()) / "image-shrinker-ui"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        arrow = _arrow_image(folder / "arrow.png", "#4f6d75")
        disabled = _arrow_image(folder / "arrow_disabled.png", "#b4c3c7")
    except OSError:
        arrow = disabled = ""
    return _WINDOW_STYLE_TEMPLATE.replace("@ARROW_DISABLED@", disabled).replace("@ARROW@", arrow)
