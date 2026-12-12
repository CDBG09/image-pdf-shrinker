"""PDF 선택, 압축 설정과 결과를 표시하는 Windows 화면."""

from pathlib import Path

from PySide6.QtCore import QThread, QUrl, Signal
from PySide6.QtGui import QCloseEvent, QDesktopServices, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pdf_shrinker.engine import PRESETS, Preset, Result, compress

STYLE = """
QWidget#window { background: #f7f8fc; color: #1c233a; }
QWidget { font-size: 13px; }
QLabel#title { font-size: 30px; font-weight: 700; }
QLabel#subtitle, QLabel#detail { color: #4d5873; }
QWidget#drop { background: #eeefff; border: 1px dashed #8479ca; border-radius: 12px; }
QLabel#dropText { color: #322466; font-size: 16px; font-weight: 600; }
QPushButton, QComboBox { background: white; border: 1px solid #c8cede; border-radius: 7px;
                       padding: 7px 13px; min-height: 20px; }
QPushButton:hover, QComboBox:hover { background: #eeefff; }
QPushButton:focus, QComboBox:focus { border: 2px solid #624ac0; padding: 6px 12px; }
QPushButton#start { background: #5139aa; color: white; border-color: #5139aa; font-weight: 700; }
QPushButton#start:hover { background: #412b91; }
QPushButton#start:focus { border: 2px solid #241659; }
QPushButton:disabled, QPushButton#start:disabled { background: #eef0f6; color: #626c83;
                                                 border-color: #d7dbea; }
QTableWidget { background: white; alternate-background-color: #f8f9fd;
               border: 1px solid #d7dbea; border-radius: 8px; selection-background-color: #e3e1fc;
               selection-color: #22143f; }
QHeaderView::section { background: #eff1f8; color: #3a4561; border: 0;
                       padding: 8px; font-weight: 600; }
QProgressBar { background: #e5e8f3; border: 0; border-radius: 3px; }
QProgressBar::chunk { background: #634bc0; border-radius: 3px; }
"""


class Batch(QThread):
    """별도 스레드에서 PDF를 처리하고 파일별 결과를 보낸다."""

    processing = Signal(int)
    completed = Signal(int, object)

    def __init__(self, paths: tuple[Path, ...], preset: Preset, parent: QWidget) -> None:
        """처리할 파일과 압축 설정을 고정한다."""
        super().__init__(parent)
        self.paths = paths
        self.preset = preset

    def run(self) -> None:
        """파일 사이에서 중지 요청을 확인한다."""
        for row, path in enumerate(self.paths):
            if self.isInterruptionRequested():
                break
            self.processing.emit(row)
            try:
                result = compress(path, self.preset)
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


class Window(QWidget):
    """한국어 드래그 앤 드롭 압축 화면."""

    def __init__(self) -> None:
        """파일 목록, 압축 옵션과 작업 버튼을 배치한다."""
        super().__init__()
        self.setObjectName("window")
        self.setWindowTitle("PDF 용량 줄이기")
        self.setAcceptDrops(True)
        self.setMinimumSize(660, 470)
        self.resize(760, 550)
        self.setStyleSheet(STYLE)
        self.paths: list[Path] = []
        self.results: dict[int, Result] = {}
        self.batch: Batch | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 21)
        layout.setSpacing(12)
        title = QLabel("PDF 용량 줄이기", objectName="title")
        layout.addWidget(title)
        layout.addWidget(QLabel("내 PC에서 압축하고 원본 옆에 저장합니다.", objectName="subtitle"))

        drop = QWidget(objectName="drop")
        drop_layout = QHBoxLayout(drop)
        drop_layout.setContentsMargins(17, 14, 17, 14)
        drop_layout.addWidget(QLabel("PDF를 여기에 끌어다 놓으세요", objectName="dropText"), 1)
        self.select = QPushButton("파일 선택")
        self.select.clicked.connect(self._pick_files)
        drop_layout.addWidget(self.select)
        layout.addWidget(drop)

        self.table = QTableWidget(0, 4)
        self.table.setAccessibleName("PDF 목록")
        self.table.setHorizontalHeaderLabels(["파일", "원본 용량", "압축 후", "상태"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.itemSelectionChanged.connect(self._sync_buttons)
        layout.addWidget(self.table, 1)

        options = QHBoxLayout()
        self.preset = QComboBox()
        self.preset.addItems([preset.label for preset in PRESETS])
        self.preset.setCurrentIndex(1)
        preset_label = QLabel("압축 방식")
        preset_label.setBuddy(self.preset)
        self.preset.setAccessibleName("압축 방식")
        options.addWidget(preset_label)
        options.addWidget(self.preset)
        self.detail = QLabel(PRESETS[1].description, objectName="detail")
        self.detail.setWordWrap(True)
        self.preset.currentIndexChanged.connect(self._set_preset_detail)
        options.addWidget(self.detail, 1)
        layout.addLayout(options)

        self.progress = QProgressBar()
        self.progress.setAccessibleName("압축 진행률")
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        layout.addWidget(self.progress)

        actions = QHBoxLayout()
        self.summary = QLabel("PDF를 추가하세요.", objectName="detail")
        actions.addWidget(self.summary, 1)
        self.clear = QPushButton("목록 비우기")
        self.clear.clicked.connect(self._clear)
        actions.addWidget(self.clear)
        self.open_result = QPushButton("결과 열기")
        self.open_result.clicked.connect(self._open_result)
        actions.addWidget(self.open_result)
        self.stop = QPushButton("중지")
        self.stop.clicked.connect(self._stop)
        self.stop.hide()
        actions.addWidget(self.stop)
        self.start = QPushButton("압축 시작", objectName="start")
        self.start.clicked.connect(self._start)
        actions.addWidget(self.start)
        layout.addLayout(actions)
        self._sync_buttons()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """로컬 PDF가 포함된 드롭을 받는다."""
        if self.batch is None and any(
            url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() == ".pdf"
            for url in event.mimeData().urls()
        ):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        """드롭한 PDF를 처리 목록에 추가한다."""
        if self.batch is None:
            self._add(
                [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
            )
            event.acceptProposedAction()

    def closeEvent(self, event: QCloseEvent) -> None:
        """처리 중인 파일을 마치고 창을 닫는다."""
        if self.batch is None:
            event.accept()
        else:
            self.batch.finished.connect(self.close)
            self._stop()
            event.ignore()

    def _pick_files(self) -> None:
        """파일 선택 창을 열고 선택 항목을 추가한다."""
        paths, _ = QFileDialog.getOpenFileNames(self, "PDF 파일 선택", "", "PDF 파일 (*.pdf)")
        self._add([Path(path) for path in paths])

    def _add(self, paths: list[Path]) -> None:
        """중복과 미지원 확장자를 제외한 파일을 표시한다."""
        count = len(self.paths)
        known = set(self.paths)
        for path in paths:
            path = path.absolute()
            if path.suffix.lower() != ".pdf" or path in known:
                continue
            known.add(path)
            row = len(self.paths)
            self.paths.append(path)
            self.table.insertRow(row)
            item = QTableWidgetItem(path.name)
            item.setToolTip(str(path))
            self.table.setItem(row, 0, item)
            self._write_row(row, "", "", "대기")
        if len(self.paths) != count:
            self.summary.setText(f"PDF {len(self.paths)}개")
        self._sync_buttons()

    def _write_row(self, row: int, input_size: str, output_size: str, status: str) -> None:
        """압축 전후 용량과 상태를 표시한다."""
        for column, value in enumerate((input_size, output_size, status), 1):
            self.table.setItem(row, column, QTableWidgetItem(value))

    def _set_preset_detail(self, index: int) -> None:
        """선택한 압축 방식의 설명을 표시한다."""
        self.detail.setText(PRESETS[index].description)

    def _clear(self) -> None:
        """화면의 입력 목록과 결과 표시를 비운다."""
        self.paths.clear()
        self.results.clear()
        self.table.setRowCount(0)
        self.progress.reset()
        self.summary.setText("PDF를 추가하세요.")
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        """작업 상태와 목록 선택에 맞춰 조작을 제한한다."""
        idle = self.batch is None
        self.select.setEnabled(idle)
        self.preset.setEnabled(idle)
        self.clear.setEnabled(idle and bool(self.paths))
        self.start.setEnabled(idle and bool(self.paths))
        self.stop.setVisible(not idle)
        result = self.results.get(self.table.currentRow())
        self.open_result.setEnabled(result is not None and result.output is not None)

    def _start(self) -> None:
        """현재 목록의 압축을 백그라운드에서 시작한다."""
        self.results.clear()
        for row in range(len(self.paths)):
            self._write_row(row, "", "", "대기")
        self.progress.setRange(0, len(self.paths))
        self.progress.setValue(0)
        self.summary.setText("압축 중…")
        self.batch = Batch(tuple(self.paths), PRESETS[self.preset.currentIndex()], self)
        self.batch.processing.connect(self._processing)
        self.batch.completed.connect(self._completed)
        self.batch.finished.connect(self._finished)
        self.batch.finished.connect(self.batch.deleteLater)
        self.stop.setEnabled(True)
        self._sync_buttons()
        self.batch.start()

    def _stop(self) -> None:
        """현재 파일을 저장하거나 건너뛴 뒤 작업을 중지한다."""
        if self.batch is not None:
            self.batch.requestInterruption()
            self.stop.setEnabled(False)
            self.summary.setText("현재 파일을 마치는 중…")

    def _processing(self, row: int) -> None:
        """현재 처리 중인 행을 표시한다."""
        self._write_row(row, "", "", "압축 중…")

    def _completed(self, row: int, result: Result) -> None:
        """완료한 파일의 크기와 감소율을 표시한다."""
        self.results[row] = result
        original = _size(result.input_bytes) if result.input_bytes else ""
        output, status = "", result.message
        if result.output_bytes is not None:
            output = _size(result.output_bytes)
            saved = (result.input_bytes - result.output_bytes) / result.input_bytes
            status = f"{saved:.1%} 감소"
        self._write_row(row, original, output, status)
        self.progress.setValue(len(self.results))
        self._sync_buttons()

    def _finished(self) -> None:
        """작업 결과를 집계하고 후속 조작을 활성화한다."""
        self.batch = None
        for row in range(len(self.results), len(self.paths)):
            self._write_row(row, "", "", "중지됨")
        outputs = [result for result in self.results.values() if result.output_bytes is not None]
        saved = sum(result.input_bytes - result.output_bytes for result in outputs)
        text = f"{len(outputs)}개 저장 · {_size(saved)} 절약"
        skipped = len(self.results) - len(outputs)
        if skipped:
            text += f" · {skipped}개 미저장"
        if len(self.results) < len(self.paths):
            text += " · 중지됨"
        self.summary.setText(text)
        self._sync_buttons()

    def _open_result(self) -> None:
        """선택한 결과 PDF를 기본 뷰어로 연다."""
        result = self.results.get(self.table.currentRow())
        if result is None or result.output is None:
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(result.output))):
            self.summary.setText("결과 파일을 열 수 없습니다.")
