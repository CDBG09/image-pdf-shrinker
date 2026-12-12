"""PDF 선택, 압축 설정과 결과를 표시하는 Windows 화면."""

import os
import re
from collections.abc import Iterable
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QKeySequence,
    QShortcut,
)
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

DEFAULT_PRESET = 1
# 이 프로그램이 만든 결과 파일 이름 (예: "보고서_압축.pdf", "보고서_압축 (2).pdf").
_RESULT_NAME = re.compile(r"_압축(?: \(\d+\))?$")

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
    """별도 스레드에서 PDF를 처리하고 파일별 진행률과 결과를 보낸다."""

    processing = Signal(int)
    file_progress = Signal(int, int)
    completed = Signal(int, object)

    def __init__(
        self,
        tasks: tuple[tuple[Path, Path | None], ...],
        preset: Preset,
        output_dir: Path | None,
        parent: QWidget,
    ) -> None:
        """처리할 (파일, 바꿀 이전 결과) 목록과 압축 설정을 고정한다."""
        super().__init__(parent)
        self.tasks = tasks
        self.preset = preset
        self.output_dir = output_dir

    def run(self) -> None:
        """파일을 차례로 처리한다. 중지 요청은 파일 안에서도 확인한다."""
        for row, (path, replace) in enumerate(self.tasks):
            if self.isInterruptionRequested():
                break
            self.processing.emit(row)
            try:
                result = compress(
                    path,
                    self.preset,
                    output_dir=self.output_dir,
                    replace=replace,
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


def _expand(paths: Iterable[Path]) -> tuple[list[Path], int]:
    """폴더는 하위 폴더까지 PDF를 찾아 펼친다. 폴더 안의 압축 결과 파일은 제외한 개수를 센다."""
    found: list[Path] = []
    excluded = 0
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
    return found, excluded


class Window(QWidget):
    """한국어 드래그 앤 드롭 압축 화면."""

    def __init__(self) -> None:
        """파일 목록, 압축 옵션과 작업 버튼을 배치한다."""
        super().__init__()
        self.setObjectName("window")
        self.setWindowTitle("PDF 용량 줄이기")
        self.setAcceptDrops(True)
        self.setMinimumSize(660, 500)
        self.resize(780, 580)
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
        layout.addWidget(
            QLabel("내 PC에서만 압축하고 원본은 그대로 둡니다.", objectName="subtitle")
        )

        drop = QWidget(objectName="drop")
        drop_layout = QHBoxLayout(drop)
        drop_layout.setContentsMargins(17, 14, 17, 14)
        drop_layout.addWidget(
            QLabel("PDF나 폴더를 여기에 끌어다 놓으세요", objectName="dropText"), 1
        )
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
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.itemSelectionChanged.connect(self._sync_buttons)
        layout.addWidget(self.table, 1)
        delete = QShortcut(QKeySequence.StandardKey.Delete, self.table)
        delete.setContext(Qt.ShortcutContext.WidgetShortcut)
        delete.activated.connect(self._remove_selected)

        options = QHBoxLayout()
        self.preset = QComboBox()
        self.preset.addItems([preset.label for preset in PRESETS])
        self.preset.setCurrentIndex(DEFAULT_PRESET)
        preset_label = QLabel("압축 방식")
        preset_label.setBuddy(self.preset)
        self.preset.setAccessibleName("압축 방식")
        options.addWidget(preset_label)
        options.addWidget(self.preset)
        self.detail = QLabel(PRESETS[DEFAULT_PRESET].description, objectName="detail")
        self.detail.setWordWrap(True)
        self.preset.currentIndexChanged.connect(self._set_preset_detail)
        options.addWidget(self.detail, 1)
        layout.addLayout(options)

        location = QHBoxLayout()
        location.addWidget(QLabel("저장 위치"))
        self.location = QLabel(objectName="detail")
        self.location.setWordWrap(True)
        location.addWidget(self.location, 1)
        self.choose_dir = QPushButton("폴더 선택…")
        self.choose_dir.clicked.connect(self._pick_output_dir)
        location.addWidget(self.choose_dir)
        self.reset_dir = QPushButton("원본 옆")
        self.reset_dir.clicked.connect(lambda: self._set_output_dir(None))
        location.addWidget(self.reset_dir)
        layout.addLayout(location)

        self.progress = QProgressBar()
        self.progress.setAccessibleName("압축 진행률")
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        layout.addWidget(self.progress)

        actions = QHBoxLayout()
        self.summary = QLabel("PDF를 추가하세요.", objectName="detail")
        actions.addWidget(self.summary, 1)
        self.remove = QPushButton("선택 삭제")
        self.remove.clicked.connect(self._remove_selected)
        actions.addWidget(self.remove)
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
        self._set_output_dir(None)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """로컬 PDF나 폴더가 포함된 드롭을 받는다."""
        if self.batch is None and any(
            url.isLocalFile()
            and (
                Path(url.toLocalFile()).suffix.lower() == ".pdf" or Path(url.toLocalFile()).is_dir()
            )
            for url in event.mimeData().urls()
        ):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        """드롭한 PDF와 폴더 속 PDF를 처리 목록에 추가한다."""
        if self.batch is None:
            self._add(
                [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
            )
            event.acceptProposedAction()

    def closeEvent(self, event: QCloseEvent) -> None:
        """처리 중이면 중지를 요청하고 작업이 멈춘 뒤 창을 닫는다."""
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

    def _pick_output_dir(self) -> None:
        """결과를 모아 저장할 폴더를 고른다."""
        start = str(self.output_dir) if self.output_dir else ""
        folder = QFileDialog.getExistingDirectory(self, "저장 폴더 선택", start)
        if folder:
            self._set_output_dir(Path(folder))

    def _set_output_dir(self, folder: Path | None) -> None:
        """저장 위치를 바꾸고 표시한다. None이면 원본 옆에 저장한다."""
        self.output_dir = folder
        self.location.setText(str(folder) if folder else "원본 옆 (같은 폴더)")
        self.location.setToolTip(str(folder) if folder else "")
        self._sync_buttons()

    def _add(self, paths: list[Path]) -> None:
        """중복과 미지원 파일을 제외한 PDF를 표시한다. 폴더는 펼친다."""
        found, excluded = _expand(paths)
        known = {_key(path) for path in self.paths}
        added = 0
        for path in found:
            path = path.resolve()
            key = _key(path)
            if key in known:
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
        if added or excluded:
            text = f"PDF {len(self.paths)}개"
            if excluded:
                text += f" · 폴더 속 압축 결과 {excluded}개 제외"
            self.summary.setText(text)
        self._sync_buttons()

    def _write_row(self, row: int, output_size: str, status: str) -> None:
        """압축 후 용량과 상태를 표시한다. 원본 용량 칸은 그대로 둔다."""
        self.table.setItem(row, 2, QTableWidgetItem(output_size))
        self.table.setItem(row, 3, QTableWidgetItem(status))

    def _set_preset_detail(self, index: int) -> None:
        """선택한 압축 방식의 설명을 표시한다."""
        self.detail.setText(PRESETS[index].description)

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
        self.preset.setEnabled(idle)
        self.choose_dir.setEnabled(idle)
        self.reset_dir.setEnabled(idle and self.output_dir is not None)
        self.remove.setEnabled(idle and bool(self._selected_rows()))
        self.clear.setEnabled(idle and bool(self.paths))
        self.start.setEnabled(idle and bool(self.paths))
        self.stop.setVisible(not idle)
        result = self._current_result()
        self.open_result.setEnabled(result is not None and result.output is not None)

    def _replace_target(self, row: int) -> Path | None:
        """다시 압축할 때 덮어쓸 이전 결과. 같은 저장 위치에 남아 있을 때만 쓴다."""
        previous = self.results[row]
        if previous is None or previous.output is None:
            return None
        directory = self.output_dir or self.paths[row].parent
        if previous.output.parent != directory or not previous.output.is_file():
            return None
        return previous.output

    def _start(self) -> None:
        """현재 목록의 압축을 백그라운드에서 시작한다."""
        tasks = tuple((path, self._replace_target(row)) for row, path in enumerate(self.paths))
        self.results = [None] * len(self.paths)
        for row in range(len(self.paths)):
            self._write_row(row, "", "대기")
        self.progress.setRange(0, len(self.paths) * 100)
        self.progress.setValue(0)
        self.summary.setText("압축 중…")
        self.batch = Batch(tasks, PRESETS[self.preset.currentIndex()], self.output_dir, self)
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
        self._write_row(row, output, status)
        self.progress.setValue((row + 1) * 100)
        self._sync_buttons()

    def _finished(self) -> None:
        """작업 결과를 집계하고 후속 조작을 활성화한다."""
        self.batch = None
        done = [result for result in self.results if result is not None]
        for row, result in enumerate(self.results):
            if result is None:
                self._write_row(row, "", "중지됨")
        outputs = [result for result in done if result.output_bytes is not None]
        saved = sum(result.input_bytes - result.output_bytes for result in outputs)
        text = f"{len(outputs)}개 저장 · {_size(saved)} 절약"
        skipped = len(done) - len(outputs)
        if skipped:
            text += f" · {skipped}개 미저장"
        if len(done) < len(self.paths) or any(result.message == "중지됨" for result in done):
            text += " · 중지됨"
        self.summary.setText(text)
        self._sync_buttons()

    def _open_result(self) -> None:
        """선택한 결과 PDF를 기본 뷰어로 연다."""
        result = self._current_result()
        if result is None or result.output is None:
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(result.output))):
            self.summary.setText("결과 파일을 열 수 없습니다.")
