"""PDF 선택, 압축 설정과 결과를 표시하는 Windows 화면."""

import json
import os
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, Qt, QThread, QUrl, Signal
from PySide6.QtGui import (
    QBrush,
    QCloseEvent,
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QIcon,
    QKeySequence,
    QPainter,
    QPaintEvent,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pdf_shrinker.engine import PRESETS, FileStamp, Preset, Result, compress

DEFAULT_PRESET = 1
# 압축 방식 목록 끝의 "사용자 지정" 항목. 고급 설정 값으로 압축한다.
CUSTOM = len(PRESETS)
CUSTOM_LABEL = "사용자 지정"
CUSTOM_EXPECTED = "예상 축소는 문서마다 다름 (사진이 많을수록 많이 줄어듦)"
# 사진 품질 슬라이더 범위. 끝값(QUALITY_KEEP)은 사진을 다시 압축하지 않는다는 뜻이다.
QUALITY_MIN = 30
QUALITY_KEEP = 100
DEFAULT_QUALITY = 78
# 사진 해상도 상한 선택지 (dpi, 표시 이름). None은 해상도를 줄이지 않는다.
DPI_CHOICES: tuple[tuple[int | None, str], ...] = (
    (None, "줄이지 않음"),
    (300, "300dpi (고품질 인쇄)"),
    (200, "200dpi"),
    (150, "150dpi (일반 인쇄)"),
    (100, "100dpi"),
    (72, "72dpi (화면용)"),
)
ICON = Path(__file__).resolve().parent / "assets" / "app.ico"
EMPTY_HINT = "PDF나 폴더를 끌어다 놓거나 위의 버튼으로 추가하세요"
# 이 프로그램이 만든 결과 파일 이름 (예: "보고서_압축.pdf", "보고서_압축 (2).pdf").
_RESULT_NAME = re.compile(r"_압축(?: \(\d+\))?$")

# 결과 종류별 상태 글자색: 저장됨(초록), 건너뜀(회색), 실패(빨강).
_COLORS = {"done": "#1d7a3c", "skipped": "#5f6880", "failed": "#b42318"}

# 압축하지 않은 이유와 사용자가 할 수 있는 일. 상태 칸 툴팁으로 보여 준다.
_SKIPPED = {
    "줄어든 용량 없음": "이미 최적화된 PDF라 더 줄일 수 없었습니다. 원본을 그대로 쓰면 됩니다.",
    "열기 암호 있음": "열 때 암호를 묻는 PDF는 압축하지 않습니다. 암호를 해제한 뒤 다시 시도하세요.",
    "전자서명 포함": "압축하면 전자서명이 무효가 되므로 건드리지 않았습니다.",
    "페이지 없음": "페이지가 없는 PDF라 압축할 내용이 없습니다.",
    "중지됨": "중지해서 처리하지 않았습니다. 압축 시작을 누르면 다시 처리합니다.",
}
_FAILED = {
    "PDF 처리 실패": "파일이 손상되었거나 PDF 형식이 아닐 수 있습니다. "
    "다른 PDF 뷰어에서 열리는지 확인하세요.",
    "처리 중 오류": "예상하지 못한 오류가 났습니다. 다시 시도하고, 반복되면 이 파일만 따로 "
    "압축해 보세요.",
    "결과 권한 확인 실패": "압축한 결과에 원본의 인쇄·복사·수정 제한을 똑같이 걸지 못해 "
    "저장하지 않았습니다. 원본은 그대로입니다.",
    "결과 페이지 확인 실패": "압축한 결과의 페이지 수가 원본과 달라 저장하지 않았습니다. "
    "원본은 그대로입니다.",
    "파일을 찾을 수 없음": "파일이 옮겨졌거나 삭제되었습니다. 목록에서 빼고 다시 추가하세요.",
    "저장 폴더를 찾을 수 없음": "저장 위치 폴더가 없습니다. 저장 위치를 다시 고르세요.",
    "파일을 열 수 없음 (사용 중이거나 권한 없음)": "다른 프로그램에서 연 PDF라면 닫고 "
    "다시 시도하세요.",
    "저장 폴더에 쓸 수 없음 (권한 확인)": "저장 위치에 쓸 권한이 없습니다. "
    "다른 폴더를 저장 위치로 고르세요.",
    "파일 읽기 실패": "파일을 읽지 못했습니다. USB나 네트워크 드라이브라면 PC로 복사한 뒤 "
    "다시 시도하세요.",
    "저장 실패 (디스크 공간·경로 확인)": "디스크 공간이 부족하거나 경로가 너무 깁니다. "
    "공간을 비우거나 다른 저장 위치를 고르세요.",
}


def result_kind(result: Result) -> str:
    """결과를 저장됨(done), 건너뜀(skipped), 실패(failed) 중 하나로 나눈다."""
    if result.output_bytes is not None:
        return "done"
    return "skipped" if result.message in _SKIPPED else "failed"


def result_help(result: Result) -> str:
    """상태 칸 툴팁에 쓸 설명."""
    if result.output is not None:
        return f"저장됨: {result.output}"
    return _SKIPPED.get(result.message) or _FAILED.get(result.message) or result.message


STYLE = """
QWidget#window { background: #f7f8fc; color: #1c233a; }
QWidget { font-size: 13px; }
QLabel#title { font-size: 22px; font-weight: 700; }
QLabel#detail { color: #4d5873; }
QWidget#drop { background: #eeefff; border: 1px dashed #8479ca; border-radius: 12px; }
QWidget#drop[active="true"] { background: #ddd8ff; border: 2px solid #5139aa; }
QLabel#dropText { color: #322466; font-size: 16px; font-weight: 600; }
QPushButton, QComboBox { background: white; border: 1px solid #c8cede; border-radius: 7px;
                       padding: 7px 13px; min-height: 20px; }
QPushButton:hover, QComboBox:hover { background: #eeefff; }
QPushButton:focus, QComboBox:focus { border: 2px solid #624ac0; padding: 6px 12px; }
QPushButton#start { background: #5139aa; color: white; border-color: #5139aa; font-weight: 700; }
QPushButton#start:hover { background: #412b91; }
QPushButton#start:focus { border: 2px solid #241659; }
QComboBox { padding-right: 34px; }
QComboBox:focus { padding-right: 33px; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: center right;
                       width: 30px; border: 0; background: transparent; }
QComboBox::down-arrow { image: none; width: 0; height: 0; }
QComboBox QAbstractItemView { background: white; border: 1px solid #c8cede; padding: 4px;
                              outline: 0; selection-background-color: #e3e1fc;
                              selection-color: #22143f; }
QComboBox:disabled { background: #eef0f6; color: #626c83; border-color: #d7dbea; }
QToolButton#advanced { background: transparent; border: 0; color: #3a4561;
                       font-weight: 600; padding: 2px 0; }
QToolButton#advanced:hover { color: #5139aa; }
QToolButton#advanced:focus { color: #5139aa; text-decoration: underline; }
QWidget#advancedFields { background: white; border: 1px solid #d7dbea; border-radius: 8px; }
QWidget#advancedFields QLabel { background: transparent; }
QSlider::groove:horizontal { height: 4px; background: #dfe2ee; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #634bc0; border-radius: 2px; }
QSlider::handle:horizontal { background: white; border: 2px solid #5139aa; width: 12px;
                             height: 12px; margin: -6px 0; border-radius: 8px; }
QSlider::handle:horizontal:disabled { border-color: #a3abbe; }
QSlider::sub-page:horizontal:disabled { background: #c8cede; }
QPushButton:disabled, QPushButton#start:disabled { background: #eef0f6; color: #626c83;
                                                 border-color: #d7dbea; }
QTableWidget { background: white; alternate-background-color: #f8f9fd;
               border: 1px solid #d7dbea; border-radius: 8px; selection-background-color: #e3e1fc;
               selection-color: #22143f; outline: 0; }
QTableWidget::item { border: 0; padding: 0 6px; }
QTableWidget::item:selected { background: #e3e1fc; color: #22143f; }
QHeaderView::section { background: #eff1f8; color: #3a4561; border: 0;
                       padding: 8px; font-weight: 600; }
QProgressBar { background: #e5e8f3; border: 0; border-radius: 4px; }
QProgressBar::chunk { background: #634bc0; border-radius: 4px; }
"""


class Batch(QThread):
    """별도 스레드에서 PDF를 처리하고 파일별 진행률과 결과를 보낸다."""

    processing = Signal(int)
    file_progress = Signal(int, int)
    completed = Signal(int, object)

    def __init__(
        self,
        tasks: tuple[tuple[Path, Path | None, FileStamp | None], ...],
        preset: Preset,
        output_dir: Path | None,
        parent: QWidget,
    ) -> None:
        """처리할 (파일, 바꿀 이전 결과, 그 결과의 크기·수정 시각) 목록과 설정을 고정한다."""
        super().__init__(parent)
        self.tasks = tasks
        self.preset = preset
        self.output_dir = output_dir

    def run(self) -> None:
        """파일을 차례로 처리한다. 중지 요청은 파일 안에서도 확인한다."""
        for row, (path, replace, stamp) in enumerate(self.tasks):
            if self.isInterruptionRequested():
                break
            self.processing.emit(row)
            try:
                result = compress(
                    path,
                    self.preset,
                    output_dir=self.output_dir,
                    replace=replace,
                    replace_stamp=stamp,
                    progress=lambda percent, row=row: self.file_progress.emit(row, percent),
                    cancelled=self.isInterruptionRequested,
                )
            except Exception:  # noqa: BLE001 - 한 파일의 예외로 나머지 작업을 멈추지 않는다.
                result = Result("처리 중 오류")
            self.completed.emit(row, result)


def _size(size: int) -> str:
    """파일 바이트 수를 읽기 쉬운 단위로 표시한다."""
    if size < 1024:
        return f"{size} B"
    if size < 1024**2:
        return f"{size / 1024:.1f} KB"
    return f"{size / 1024**2:.1f} MB"


def _key(path: Path) -> str:
    """Windows에서 대소문자·상대 경로 차이를 무시한 중복 비교용 키."""
    return os.path.normcase(str(path.resolve()))


def is_result_name(path: Path) -> bool:
    """이 프로그램이 만든 결과 파일 이름인지 확인한다."""
    return bool(_RESULT_NAME.search(path.stem))


def default_settings_path() -> Path:
    """설정 파일 위치. Windows에서는 %APPDATA%\\PDF-Shrinker\\settings.json."""
    base = os.environ.get("APPDATA")
    return (Path(base) if base else Path.home() / ".config") / "PDF-Shrinker" / "settings.json"


@dataclass(frozen=True, slots=True)
class Settings:
    """다음 실행 때 되살릴 화면 설정."""

    preset: int = DEFAULT_PRESET
    output_dir: Path | None = None
    quality: int = DEFAULT_QUALITY
    dpi: int | None = None
    advanced_open: bool = False


def custom_preset(quality: int, dpi: int | None) -> Preset:
    """고급 설정 값으로 만든 압축 방식. 품질이 QUALITY_KEEP이면 사진을 다시 압축하지 않는다."""
    return Preset(
        CUSTOM_LABEL,
        CUSTOM_EXPECTED,
        "고급 설정에서 고른 사진 품질과 해상도로 압축합니다.",
        None if quality >= QUALITY_KEEP else quality,
        None if quality >= QUALITY_KEEP else dpi,
    )


def load_settings(path: Path) -> Settings:
    """저장해 둔 설정을 읽는다. 없거나 잘못된 값은 기본값으로 바꾼다."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    if not isinstance(data, dict):
        return Settings()
    preset = data.get("preset")
    if not isinstance(preset, int) or isinstance(preset, bool) or not 0 <= preset <= CUSTOM:
        preset = DEFAULT_PRESET
    folder = data.get("output_dir")
    output_dir = Path(folder) if isinstance(folder, str) and folder else None
    if output_dir is not None and not output_dir.is_dir():
        output_dir = None
    quality = data.get("quality")
    if (
        not isinstance(quality, int)
        or isinstance(quality, bool)
        or not QUALITY_MIN <= quality <= QUALITY_KEEP
    ):
        quality = DEFAULT_QUALITY
    dpi = data.get("dpi")
    if dpi not in {value for value, _ in DPI_CHOICES} or isinstance(dpi, bool):
        dpi = None
    advanced_open = data.get("advanced_open") is True
    return Settings(preset, output_dir, quality, dpi, advanced_open)


def save_settings(path: Path, settings: Settings) -> None:
    """설정을 저장한다. 실패해도 프로그램 동작에는 영향이 없다."""
    data = {
        "preset": settings.preset,
        "output_dir": str(settings.output_dir) if settings.output_dir else None,
        "quality": settings.quality,
        "dpi": settings.dpi,
        "advanced_open": settings.advanced_open,
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


class FileTable(QTableWidget):
    """비어 있을 때 추가 방법을 가운데에 안내하는 파일 표."""

    def paintEvent(self, event: QPaintEvent) -> None:
        """행이 없으면 안내 문구를 그린다."""
        super().paintEvent(event)
        if self.rowCount() == 0:
            painter = QPainter(self.viewport())
            painter.setPen(QColor("#7a849c"))
            painter.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter, EMPTY_HINT)
            painter.end()


class ChevronComboBox(QComboBox):
    """기본 화살표 대신 오른쪽에 얇은 꺾쇠(⌄)를 그리는 드롭다운."""

    def paintEvent(self, event: QPaintEvent) -> None:
        """스타일시트로 그린 상자 위에 상태에 맞는 색으로 꺾쇠를 그린다."""
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = "#4d5873" if self.isEnabled() else "#a3abbe"
        pen = QPen(QColor(color), 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        x = self.width() - 19
        y = self.height() / 2
        painter.drawPolyline(
            [QPointF(x - 4.5, y - 2.2), QPointF(x, y + 2.3), QPointF(x + 4.5, y - 2.2)]
        )
        painter.end()


def _expand(paths: Iterable[Path]) -> tuple[list[Path], int, int]:
    """폴더는 하위 폴더까지 PDF를 찾아 펼친다.

    (찾은 PDF, 폴더 속 압축 결과라 뺀 개수, 직접 넣었지만 PDF가 아니라 뺀 개수)를 돌려준다.
    """
    found: list[Path] = []
    excluded = 0
    ignored = 0
    for path in paths:
        if path.is_dir():
            for child in sorted(path.rglob("*")):
                if child.is_file() and child.suffix.lower() == ".pdf":
                    if is_result_name(child):
                        excluded += 1
                    else:
                        found.append(child)
        elif path.suffix.lower() == ".pdf":
            found.append(path)
        else:
            ignored += 1
    return found, excluded, ignored


class Window(QWidget):
    """한국어 드래그 앤 드롭 압축 화면."""

    def __init__(self, settings_path: Path | None = None) -> None:
        """파일 목록, 압축 옵션과 작업 버튼을 배치한다. 마지막 설정을 불러온다."""
        super().__init__()
        self.setObjectName("window")
        self.setWindowTitle("PDF 용량 줄이기")
        if ICON.is_file():
            self.setWindowIcon(QIcon(str(ICON)))
        self.settings_path = settings_path or default_settings_path()
        saved = load_settings(self.settings_path)
        self._applying = False
        self.setAcceptDrops(True)
        self.setMinimumSize(660, 560)
        self.resize(780, 620)
        self.setStyleSheet(STYLE)
        self.paths: list[Path] = []
        self.results: list[Result | None] = []
        self.output_dir: Path | None = None
        self.batch: Batch | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 21)
        layout.setSpacing(12)
        title = QLabel("PDF 용량 줄이기", objectName="title")
        layout.addWidget(title)

        drop = self.drop = QWidget(objectName="drop")
        drop_layout = QHBoxLayout(drop)
        drop_layout.setContentsMargins(17, 14, 17, 14)
        drop_layout.addWidget(
            QLabel("PDF나 폴더를 여기에 끌어다 놓으세요", objectName="dropText"), 1
        )
        self.select = QPushButton("파일 선택")
        self.select.clicked.connect(self._pick_files)
        drop_layout.addWidget(self.select)
        self.select_folder = QPushButton("폴더 추가")
        self.select_folder.setToolTip("폴더와 하위 폴더 속 PDF를 모두 추가합니다.")
        self.select_folder.clicked.connect(self._pick_folder)
        drop_layout.addWidget(self.select_folder)
        layout.addWidget(drop)

        self.table = FileTable(0, 4)
        self.table.setAccessibleName("PDF 목록")
        self.table.setHorizontalHeaderLabels(["파일", "원본 용량", "압축 후", "상태"])
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, width in ((1, 90), (2, 90), (3, 210)):
            header.resizeSection(column, width)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.table.setWordWrap(False)
        self.table.cellDoubleClicked.connect(lambda _row, _column: self._open_result())
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.itemSelectionChanged.connect(self._sync_buttons)
        layout.addWidget(self.table, 1)
        delete = QShortcut(QKeySequence.StandardKey.Delete, self.table)
        delete.setContext(Qt.ShortcutContext.WidgetShortcut)
        delete.activated.connect(self._remove_selected)

        options = QHBoxLayout()
        self.preset = ChevronComboBox()
        self.preset.addItems([preset.label for preset in PRESETS] + [CUSTOM_LABEL])
        for index, preset in enumerate(PRESETS):
            self.preset.setItemData(index, preset.description, Qt.ItemDataRole.ToolTipRole)
        self.preset.setItemData(
            CUSTOM,
            "고급 설정에서 고른 사진 품질과 해상도로 압축합니다.",
            Qt.ItemDataRole.ToolTipRole,
        )
        preset_label = QLabel("압축 방식")
        preset_label.setBuddy(self.preset)
        self.preset.setAccessibleName("압축 방식")
        options.addWidget(preset_label)
        options.addWidget(self.preset)
        self.detail = QLabel(objectName="detail")
        self.detail.setWordWrap(True)
        options.addWidget(self.detail, 1)
        self.advanced = QToolButton(objectName="advanced")
        self.advanced.setCheckable(True)
        self.advanced.setAccessibleName("고급 설정")
        self.advanced.setToolTip("사진 품질과 해상도를 직접 정합니다.")
        options.addWidget(self.advanced)
        layout.addLayout(options)

        self.advanced_fields = QWidget(objectName="advancedFields")
        form = QFormLayout(self.advanced_fields)
        form.setContentsMargins(14, 10, 14, 10)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        self.quality = QSlider(Qt.Orientation.Horizontal)
        self.quality.setRange(QUALITY_MIN, QUALITY_KEEP)
        self.quality.setPageStep(5)
        self.quality.setAccessibleName("사진 품질")
        self.quality.setToolTip(
            "낮출수록 더 많이 줄지만 사진이 거칠어집니다. 맨 오른쪽은 사진을 다시 압축하지 않습니다."
        )
        self.quality_value = QLabel()
        self.quality_value.setMinimumWidth(34)
        self.quality_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        quality_row = QHBoxLayout()
        quality_row.addWidget(self.quality, 1)
        quality_row.addWidget(self.quality_value)
        form.addRow("사진 품질", quality_row)
        self.dpi = ChevronComboBox()
        for value, label in DPI_CHOICES:
            self.dpi.addItem(label, value)
        self.dpi.setAccessibleName("사진 해상도")
        self.dpi.setToolTip(
            "문서 속 사진을 이 해상도 이하로 줄입니다. 낮을수록 더 많이 줄어듭니다."
        )
        form.addRow("사진 해상도", self.dpi)
        layout.addWidget(self.advanced_fields)

        self._apply_fields(saved.quality, saved.dpi)
        self.preset.setCurrentIndex(saved.preset)
        if saved.preset != CUSTOM:
            self._load_preset_fields(saved.preset)
        self._set_preset_detail(saved.preset)
        self.preset.currentIndexChanged.connect(self._preset_changed)
        self.quality.valueChanged.connect(self._fields_changed)
        self.dpi.currentIndexChanged.connect(self._fields_changed)
        self.advanced.setChecked(saved.advanced_open)
        self._toggle_advanced(saved.advanced_open)
        self.advanced.toggled.connect(self._toggle_advanced)

        location = QHBoxLayout()
        location.addWidget(QLabel("저장 위치"))
        self.location = QLabel(objectName="detail")
        self.location.setWordWrap(True)
        location.addWidget(self.location, 1)
        self.choose_dir = QPushButton("폴더 선택…")
        self.choose_dir.clicked.connect(self._pick_output_dir)
        location.addWidget(self.choose_dir)
        self.reset_dir = QPushButton("기본 위치로")
        self.reset_dir.setToolTip("결과를 원본 PDF와 같은 폴더에 저장합니다.")
        self.reset_dir.clicked.connect(lambda: self._set_output_dir(None))
        location.addWidget(self.reset_dir)
        layout.addLayout(location)

        self.progress = QProgressBar()
        self.progress.setAccessibleName("압축 진행률")
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        self.progress.hide()
        layout.addWidget(self.progress)

        # 요약은 길어질 수 있어 버튼 줄과 나눠 한 줄을 따로 쓴다.
        self.summary = QLabel("PDF를 추가하세요.", objectName="detail")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)

        actions = QHBoxLayout()
        actions.addStretch(1)
        self.remove = QPushButton("선택 삭제")
        self.remove.clicked.connect(self._remove_selected)
        actions.addWidget(self.remove)
        self.clear = QPushButton("목록 비우기")
        self.clear.clicked.connect(self._clear)
        actions.addWidget(self.clear)
        self.open_result = QPushButton("결과 열기")
        self.open_result.setToolTip("선택한 결과 PDF를 엽니다. 행을 두 번 눌러도 열립니다.")
        self.open_result.clicked.connect(self._open_result)
        actions.addWidget(self.open_result)
        self.open_folder = QPushButton("폴더 열기")
        self.open_folder.setToolTip("결과 PDF가 저장된 폴더를 엽니다.")
        self.open_folder.clicked.connect(self._open_folder)
        actions.addWidget(self.open_folder)
        self.stop = QPushButton("중지")
        self.stop.clicked.connect(self._stop)
        self.stop.hide()
        actions.addWidget(self.stop)
        self.start = QPushButton("압축 시작", objectName="start")
        self.start.clicked.connect(self._start)
        actions.addWidget(self.start)
        layout.addLayout(actions)
        self._set_output_dir(saved.output_dir)

    def _set_drop_active(self, active: bool) -> None:
        """끌어다 놓는 동안 놓기 영역을 강조한다."""
        self.drop.setProperty("active", active)
        self.drop.style().unpolish(self.drop)
        self.drop.style().polish(self.drop)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """로컬 파일이나 폴더 드롭을 받는다. PDF가 아닌 파일은 놓은 뒤 안내하고 뺀다."""
        if self.batch is None and any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()
            self._set_drop_active(True)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        """창 밖으로 나가면 강조를 끈다."""
        self._set_drop_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        """드롭한 PDF와 폴더 속 PDF를 처리 목록에 추가한다."""
        self._set_drop_active(False)
        if self.batch is None:
            self._add(
                [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
            )
            event.acceptProposedAction()

    def closeEvent(self, event: QCloseEvent) -> None:
        """처리 중이면 확인을 받은 뒤 중지하고, 작업이 멈추면 창을 닫는다."""
        if self.batch is None:
            self._save_settings()
            event.accept()
            return
        event.ignore()
        if self.batch.isInterruptionRequested():
            return
        answer = QMessageBox.question(
            self,
            "압축 중",
            "아직 압축 중입니다. 중지하고 창을 닫을까요?\n"
            "처리 중인 파일은 저장되지 않고, 원본은 그대로 남습니다.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes and self.batch is not None:
            self.batch.finished.connect(self.close)
            self._stop()

    def _save_settings(self) -> None:
        """압축 방식, 고급 설정, 저장 폴더를 다음 실행을 위해 저장한다."""
        save_settings(
            self.settings_path,
            Settings(
                self.preset.currentIndex(),
                self.output_dir,
                self.quality.value(),
                self.dpi.currentData(),
                self.advanced.isChecked(),
            ),
        )

    def _pick_folder(self) -> None:
        """폴더를 골라 그 안의 PDF를 하위 폴더까지 추가한다."""
        folder = QFileDialog.getExistingDirectory(self, "PDF가 있는 폴더 선택")
        if folder:
            self._add([Path(folder)])

    def _pick_files(self) -> None:
        """파일 선택 창을 열고 선택 항목을 추가한다."""
        paths, _ = QFileDialog.getOpenFileNames(self, "PDF 파일 선택", "", "PDF 파일 (*.pdf)")
        self._add([Path(path) for path in paths])

    def _pick_output_dir(self) -> None:
        """결과를 모아 저장할 폴더를 고른다."""
        start = str(self.output_dir) if self.output_dir else ""
        folder = QFileDialog.getExistingDirectory(self, "저장 폴더 선택", start)
        if folder:
            self._set_output_dir(Path(folder))

    def _set_output_dir(self, folder: Path | None) -> None:
        """저장 위치를 바꾸고 표시한다. None이면 원본 옆에 저장한다."""
        self.output_dir = folder
        where = str(folder) if folder else "원본 PDF와 같은 폴더"
        self.location.setText(f"{where}\n'파일 이름_압축.pdf'로 저장 · 원본은 그대로")
        self.location.setToolTip(str(folder) if folder else "")
        self._sync_buttons()
        self._save_settings()

    def _add(self, paths: list[Path]) -> None:
        """중복과 미지원 파일을 제외한 PDF를 표시한다. 폴더는 펼친다."""
        found, excluded, ignored = _expand(paths)
        known = {_key(path) for path in self.paths}
        added = 0
        duplicates = 0
        for path in found:
            path = path.resolve()
            key = _key(path)
            if key in known:
                duplicates += 1
                continue
            known.add(key)
            row = len(self.paths)
            self.paths.append(path)
            self.results.append(None)
            self.table.insertRow(row)
            item = QTableWidgetItem(path.name)
            item.setToolTip(str(path))
            self.table.setItem(row, 0, item)
            try:
                size = _size(path.stat().st_size)
            except OSError:
                size = ""
            self.table.setItem(row, 1, QTableWidgetItem(size))
            self._write_row(row, "", "대기")
            added += 1
        if paths:
            notes = [f"PDF {len(self.paths)}개"] if self.paths else []
            if not added:
                notes.append("새로 추가한 PDF가 없습니다")
            if duplicates:
                notes.append(f"이미 목록에 있는 {duplicates}개 제외")
            if ignored:
                notes.append(f"PDF가 아닌 파일 {ignored}개 제외")
            if excluded:
                notes.append(f"폴더 속 압축 결과 {excluded}개 제외")
            self.summary.setText(" · ".join(notes))
        self.table.viewport().update()
        self._sync_buttons()

    def _write_row(
        self, row: int, output_size: str, status: str, result: Result | None = None
    ) -> None:
        """압축 후 용량과 상태를 표시한다. 결과가 있으면 종류별 색과 설명을 붙인다."""
        self.table.setItem(row, 2, QTableWidgetItem(output_size))
        item = QTableWidgetItem(status)
        if result is not None:
            item.setForeground(QBrush(QColor(_COLORS[result_kind(result)])))
            item.setToolTip(f"{status}\n{result_help(result)}")
        else:
            item.setToolTip(status)
        self.table.setItem(row, 3, item)

    def _set_preset_detail(self, index: int) -> None:
        """선택한 압축 방식의 예상 축소 비율을 표시한다."""
        self.detail.setText(CUSTOM_EXPECTED if index == CUSTOM else PRESETS[index].expected)

    def current_preset(self) -> Preset:
        """지금 선택한 압축 방식. 사용자 지정이면 고급 설정 값으로 만든다."""
        index = self.preset.currentIndex()
        if index == CUSTOM:
            return custom_preset(self.quality.value(), self.dpi.currentData())
        return PRESETS[index]

    def _apply_fields(self, quality: int, dpi: int | None) -> None:
        """고급 설정 칸에 값을 넣는다. 이때는 사용자 지정으로 바꾸지 않는다."""
        self._applying = True
        self.quality.setValue(quality)
        self.dpi.setCurrentIndex(max(0, self.dpi.findData(dpi)))
        self._applying = False
        self._refresh_fields()

    def _load_preset_fields(self, index: int) -> None:
        """기본 압축 방식의 품질과 해상도를 고급 설정 칸에 보여 준다."""
        preset = PRESETS[index]
        quality = QUALITY_KEEP if preset.quality is None else preset.quality
        self._apply_fields(quality, preset.target_dpi)

    def _preset_changed(self, index: int) -> None:
        """압축 방식을 바꾸면 설명과 고급 설정 칸을 맞추고 저장한다."""
        if index != CUSTOM:
            self._load_preset_fields(index)
        self._set_preset_detail(index)
        self._save_settings()

    def _fields_changed(self) -> None:
        """고급 설정 값을 직접 바꾸면 압축 방식을 사용자 지정으로 바꾼다."""
        self._refresh_fields()
        if self._applying:
            return
        if self.preset.currentIndex() != CUSTOM:
            self.preset.setCurrentIndex(CUSTOM)
        else:
            self._save_settings()

    def _refresh_fields(self) -> None:
        """품질 숫자를 표시하고, 사진을 다시 압축하지 않을 때는 해상도 칸을 끈다."""
        quality = self.quality.value()
        keep = quality >= QUALITY_KEEP
        self.quality_value.setText("원본" if keep else str(quality))
        self.dpi.setEnabled(not keep and self.batch is None)

    def _toggle_advanced(self, expanded: bool) -> None:
        """고급 설정을 접거나 펼친다."""
        self.advanced_fields.setVisible(expanded)
        self.advanced.setText("고급 설정 ▴" if expanded else "고급 설정 ▾")
        self._save_settings()

    def _selected_rows(self) -> list[int]:
        """선택한 행 번호를 오름차순으로 돌려준다."""
        return sorted({index.row() for index in self.table.selectionModel().selectedRows()})

    def _remove_selected(self) -> None:
        """선택한 행을 목록에서 뺀다. 파일은 건드리지 않는다."""
        if self.batch is not None:
            return
        rows = self._selected_rows()
        for row in reversed(rows):
            self.table.removeRow(row)
            del self.paths[row]
            del self.results[row]
        if rows:
            self.summary.setText(f"PDF {len(self.paths)}개" if self.paths else "PDF를 추가하세요.")
        self._sync_buttons()

    def _clear(self) -> None:
        """화면의 입력 목록과 결과 표시를 비운다."""
        self.paths.clear()
        self.results.clear()
        self.table.setRowCount(0)
        self.progress.reset()
        self.progress.hide()
        self.summary.setText("PDF를 추가하세요.")
        self._sync_buttons()

    def _current_result(self) -> Result | None:
        """현재 행의 결과."""
        row = self.table.currentRow()
        return self.results[row] if 0 <= row < len(self.results) else None

    def _sync_buttons(self) -> None:
        """작업 상태와 목록 선택에 맞춰 조작을 제한한다."""
        idle = self.batch is None
        self.select.setEnabled(idle)
        self.select_folder.setEnabled(idle)
        self.preset.setEnabled(idle)
        self.quality.setEnabled(idle)
        self._refresh_fields()
        self.choose_dir.setEnabled(idle)
        self.reset_dir.setEnabled(idle and self.output_dir is not None)
        self.remove.setEnabled(idle and bool(self._selected_rows()))
        self.clear.setEnabled(idle and bool(self.paths))
        self.start.setEnabled(idle and bool(self.paths))
        self.stop.setVisible(not idle)
        result = self._current_result()
        self.open_result.setEnabled(result is not None and result.output is not None)
        self.open_folder.setEnabled(self._result_folder() is not None)

    def _replace_target(self, row: int, inputs: set[str]) -> tuple[Path | None, FileStamp | None]:
        """다시 압축할 때 덮어쓸 이전 결과와 그 크기·수정 시각.

        같은 저장 위치에 남아 있고 이번 목록의 입력 파일이 아닐 때만 쓴다. 결과가 그 뒤로
        바뀌었는지는 엔진이 저장 직전에 stamp로 다시 확인한다.
        """
        previous = self.results[row]
        if previous is None or previous.output is None:
            return None, None
        directory = self.output_dir or self.paths[row].parent
        if previous.output.parent != directory or not previous.output.is_file():
            return None, None
        if _key(previous.output) in inputs:
            return None, None
        return previous.output, previous.stamp

    def _start(self) -> None:
        """현재 목록의 압축을 백그라운드에서 시작한다."""
        inputs = {_key(path) for path in self.paths}
        tasks = tuple(
            (path, *self._replace_target(row, inputs)) for row, path in enumerate(self.paths)
        )
        self.results = [None] * len(self.paths)
        for row in range(len(self.paths)):
            self._write_row(row, "", "대기")
        self.progress.setRange(0, len(self.paths) * 100)
        self.progress.setValue(0)
        self.progress.show()
        self.summary.setText("압축 준비 중…")
        self.batch = Batch(tasks, self.current_preset(), self.output_dir, self)
        self.batch.processing.connect(self._processing)
        self.batch.file_progress.connect(self._file_progress)
        self.batch.completed.connect(self._completed)
        self.batch.finished.connect(self._finished)
        self.batch.finished.connect(self.batch.deleteLater)
        self.stop.setEnabled(True)
        self._sync_buttons()
        self.batch.start()

    def _stop(self) -> None:
        """처리 중인 파일을 멈추고 작업을 중지한다."""
        if self.batch is not None:
            self.batch.requestInterruption()
            self.stop.setEnabled(False)
            self.summary.setText("중지하는 중…")

    def _processing(self, row: int) -> None:
        """현재 처리 중인 행을 표시한다."""
        self._write_row(row, "", "압축 중…")
        if not self.batch or not self.batch.isInterruptionRequested():
            self.summary.setText(
                f"압축 중… {row + 1} / {len(self.paths)}개 · {self.paths[row].name}"
            )

    def _file_progress(self, row: int, percent: int) -> None:
        """처리 중인 파일의 진행률을 전체 진행 막대와 상태 칸에 반영한다."""
        self.progress.setValue(row * 100 + percent)
        self._write_row(row, "", f"압축 중… {percent}%")

    def _completed(self, row: int, result: Result) -> None:
        """완료한 파일의 크기와 감소율을 표시한다."""
        self.results[row] = result
        if result.input_bytes:
            self.table.setItem(row, 1, QTableWidgetItem(_size(result.input_bytes)))
        output, status = "", result.message
        if result.output_bytes is not None:
            output = _size(result.output_bytes)
            saved = (result.input_bytes - result.output_bytes) / result.input_bytes
            status = f"{saved:.1%} 감소"
        self._write_row(row, output, status, result)
        self.progress.setValue((row + 1) * 100)
        self._sync_buttons()

    def _finished(self) -> None:
        """작업 결과를 집계하고 후속 조작을 활성화한다."""
        self.batch = None
        stopped = False
        for row, result in enumerate(self.results):
            if result is None or result.message == "중지됨":
                stopped = True
                self.results[row] = Result("중지됨", result.input_bytes if result else 0)
                self._write_row(row, "", "중지됨", self.results[row])
        self.summary.setText(self._summary_text(stopped))
        self._sync_buttons()

    def _summary_text(self, stopped: bool) -> str:
        """작업 결과를 한 줄로 요약한다. 예: "3개 중 1개 저장 · 1.2 MB 절약 (35%) · 실패 1개"."""
        done = [result for result in self.results if result is not None]
        kinds = [result_kind(result) for result in done]
        outputs = [result for result in done if result.output_bytes is not None]
        parts = ["중지됨"] if stopped else []
        if outputs:
            before = sum(result.input_bytes for result in outputs)
            saved = sum(result.input_bytes - result.output_bytes for result in outputs)
            parts.append(f"{len(self.paths)}개 중 {len(outputs)}개 저장")
            parts.append(f"{_size(saved)} 절약 ({saved / before:.0%})")
        elif not stopped and "failed" not in kinds:
            parts.append("줄일 수 있는 PDF가 없었습니다")
        skipped = sum(
            kind == "skipped" and result.message != "중지됨"
            for kind, result in zip(kinds, done, strict=True)
        )
        if skipped:
            parts.append(f"줄이지 못함 {skipped}개")
        if failed := kinds.count("failed"):
            parts.append(f"실패 {failed}개 (상태 칸에 마우스를 올려 이유 확인)")
        return " · ".join(parts)

    def _open_result(self) -> None:
        """선택한 결과 PDF를 기본 뷰어로 연다."""
        result = self._current_result()
        if result is None or result.output is None:
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(result.output))):
            self.summary.setText("결과 파일을 열 수 없습니다.")

    def _result_folder(self) -> Path | None:
        """열 결과 폴더. 선택한 행의 결과가 우선이고, 없으면 저장된 첫 결과의 폴더."""
        current = self._current_result()
        if current is not None and current.output is not None:
            return current.output.parent
        for result in self.results:
            if result is not None and result.output is not None:
                return result.output.parent
        return None

    def _open_folder(self) -> None:
        """결과 폴더를 탐색기로 열고, 선택한 결과 파일이 있으면 그 파일을 선택해 둔다."""
        folder = self._result_folder()
        if folder is None:
            return
        current = self._current_result()
        if sys.platform == "win32" and current is not None and current.output is not None:
            subprocess.Popen(["explorer", f"/select,{current.output}"])
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            self.summary.setText("결과 폴더를 열 수 없습니다.")
