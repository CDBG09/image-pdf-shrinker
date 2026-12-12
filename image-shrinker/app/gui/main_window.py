"""사진 선택부터 압축 결과 확인까지 제공하는 메인 창."""

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QModelIndex, QSize, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import (
    QCloseEvent,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QIcon,
    QImage,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.gui import strings
from app.gui.compare_window import CompareDialog
from app.gui.file_model import FileTableModel
from app.gui.settings_panel import SettingsPanel
from app.gui.styles import window_style
from app.gui.workers import BatchThread, EstimateThread, InputThread
from app.jobs import INPUT_FORMATS, ImagePreview, Job, JobStatus, Result, Summary
from app.settings import Settings, load_settings, save_settings

# 개발 환경에서는 저장소의 assets, 빌드본에서는 PyInstaller가 푼 assets를 가리킨다.
APP_ICON = Path(__file__).resolve().parents[2] / "assets" / "icon.ico"


class MainWindow(QMainWindow):
    """메인 창에서 입력 목록, 압축 옵션과 진행 상태를 관리한다."""

    inputs_ready = Signal()
    compression_finished = Signal(object)
    estimate_ready = Signal()

    ESTIMATE_DELAY_MS = 300

    def __init__(self, settings_file: Path | None = None) -> None:
        """마지막 설정을 적용해 빈 작업 화면을 만든다."""
        super().__init__()
        self._settings_file = settings_file
        settings = load_settings(settings_file)
        self._input_thread: InputThread | None = None
        self._batch_thread: BatchThread | None = None
        self._estimate_thread: EstimateThread | None = None
        self._estimate_generation = 0
        self._estimate_pending = False
        self.compare_dialog: CompareDialog | None = None
        self._load_notice: str | None = None
        self._summary: Summary | None = None
        self._cancelling = False
        self._closing = False
        self._pick_buttons: list[QPushButton] = []
        self.model = FileTableModel()
        self.setWindowTitle(strings.TITLE)
        if APP_ICON.is_file():
            self.setWindowIcon(QIcon(str(APP_ICON)))
        self.setMinimumSize(950, 580)
        self.resize(*settings.window_size)
        self.setAcceptDrops(True)
        self.setStyleSheet(window_style())

        workspace = QWidget()
        workspace.setObjectName("workspace")
        layout = QVBoxLayout(workspace)
        layout.setContentsMargins(20, 15, 20, 16)
        layout.setSpacing(13)
        title = QLabel(strings.TITLE)
        title.setObjectName("title")
        layout.addWidget(title)

        middle = QHBoxLayout()
        middle.setSpacing(13)
        middle.addWidget(self._create_file_card(settings.recursive), 1)
        self.settings_panel = SettingsPanel(settings)
        middle.addWidget(self.settings_panel)
        layout.addLayout(middle, 1)
        layout.addWidget(self._create_footer())
        self.setCentralWidget(workspace)
        self._estimate_timer = QTimer(self)
        self._estimate_timer.setSingleShot(True)
        self._estimate_timer.setInterval(self.ESTIMATE_DELAY_MS)
        self._estimate_timer.timeout.connect(self._start_estimate)
        self.settings_panel.options_changed.connect(self._schedule_estimate)
        self.settings_panel.presets_changed.connect(self._save_settings)
        self._refresh_list()

    def _picker_row(self) -> QHBoxLayout:
        """현재 화면에서 쓸 파일 및 폴더 선택 버튼을 만든다."""
        row = QHBoxLayout()
        row.setSpacing(7)
        files = QPushButton(strings.PICK_FILES)
        files.clicked.connect(self._choose_files)
        folder = QPushButton(strings.PICK_FOLDER)
        folder.clicked.connect(self._choose_folder)
        row.addWidget(files)
        row.addWidget(folder)
        self._pick_buttons.extend((files, folder))
        return row

    def _create_file_card(self, recursive: bool) -> QFrame:
        """빈 드롭 화면과 파일 표를 같은 영역에 배치한다."""
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(11)

        header = QHBoxLayout()
        title = QLabel(strings.FILES_TITLE)
        title.setObjectName("sectionTitle")
        self.file_count = QLabel()
        self.file_count.setObjectName("fileCount")
        self.recursive = QCheckBox(strings.SUBFOLDERS)
        self.recursive.setChecked(recursive)
        header.addWidget(title)
        header.addWidget(self.file_count)
        header.addStretch()
        header.addWidget(self.recursive)
        layout.addLayout(header)

        self.file_stack = QStackedWidget()
        self.empty_page = QFrame()
        self.empty_page.setObjectName("dropArea")
        empty_layout = QVBoxLayout(self.empty_page)
        empty_layout.setSpacing(12)
        empty_layout.addStretch()
        mark = QLabel(strings.DROP_MARK)
        mark.setObjectName("dropMark")
        mark.setFixedSize(50, 50)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(mark, alignment=Qt.AlignmentFlag.AlignHCenter)
        hint = QLabel(strings.DROP_HINT)
        hint.setObjectName("dropHint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        empty_layout.addWidget(hint)
        empty_buttons = QHBoxLayout()
        empty_buttons.addStretch()
        empty_buttons.addLayout(self._picker_row())
        empty_buttons.addStretch()
        empty_layout.addLayout(empty_buttons)
        empty_layout.addStretch()
        self.file_stack.addWidget(self.empty_page)

        self.table_page = QWidget()
        page_layout = QVBoxLayout(self.table_page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(9)
        table_buttons = self._picker_row()
        table_buttons.addStretch()
        self.clear_button = QPushButton(strings.CLEAR)
        self.clear_button.clicked.connect(self._clear_files)
        table_buttons.addWidget(self.clear_button)
        page_layout.addLayout(table_buttons)
        self.table = self._create_table()
        page_layout.addWidget(self.table)
        self.file_stack.addWidget(self.table_page)
        layout.addWidget(self.file_stack, 1)
        return card

    def _create_table(self) -> QTableView:
        """테이블 표시 방식과 Delete 단축키를 설정한다."""
        table = QTableView()
        table.setModel(self.model)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.setIconSize(QSize(48, 36))
        table.setWordWrap(False)
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(48)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        header.setMinimumSectionSize(58)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for column, width in ((0, 62), (2, 93), (3, 82), (4, 82), (5, 62), (6, 77)):
            table.setColumnWidth(column, width)
        self.delete_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Delete), table)
        self.delete_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.delete_shortcut.activated.connect(self._remove_selected)
        table.doubleClicked.connect(self._open_compare)
        return table

    def _create_footer(self) -> QFrame:
        """하단에 실행 버튼, 결과 폴더와 진행률을 배치한다."""
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 10, 14, 11)
        layout.setSpacing(8)
        row = QHBoxLayout()
        self.status = QLabel(strings.READY)
        self.status.setObjectName("statusText")
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)
        row.addWidget(self.settings_panel.estimate)
        self.result_button = QPushButton(strings.OPEN_RESULTS)
        self.result_button.clicked.connect(self._open_results)
        row.addWidget(self.result_button)
        self.cancel_button = QPushButton(strings.CANCEL)
        self.cancel_button.clicked.connect(self._cancel)
        row.addWidget(self.cancel_button)
        self.start_button = QPushButton(strings.START)
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(self.start_compression)
        row.addWidget(self.start_button)
        layout.addLayout(row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.hide()
        layout.addWidget(self.progress)
        return card

    @Slot()
    def _choose_files(self) -> None:
        """시스템 파일 선택창에서 여러 장을 추가한다."""
        patterns = " ".join(f"*{suffix}" for suffix in INPUT_FORMATS)
        files, _ = QFileDialog.getOpenFileNames(
            self, strings.PICK_FILES, "", f"{strings.IMAGE_FILTER} ({patterns})"
        )
        self.add_paths([Path(path) for path in files])

    @Slot()
    def _choose_folder(self) -> None:
        """시스템 폴더 선택창에서 고른 폴더를 추가한다."""
        folder = QFileDialog.getExistingDirectory(self, strings.PICK_FOLDER)
        if folder:
            self.add_paths([Path(folder)])

    def add_paths(self, paths: Sequence[Path]) -> None:
        """파일 선택과 드롭을 같은 배경 수집 과정으로 처리한다."""
        if not paths or self._input_thread is not None or self._batch_thread is not None:
            return
        self._load_notice = None
        self.status.setText(strings.LOADING)
        thread = InputThread(paths, self.recursive.isChecked(), self.model.existing_keys(), self)
        self._input_thread = thread
        thread.collected.connect(self._append_inputs)
        thread.preview_ready.connect(self._show_preview)
        thread.failed.connect(self._input_failed)
        thread.finished.connect(self._input_finished)
        thread.finished.connect(thread.deleteLater)
        self._sync_controls()
        thread.start()

    @Slot(object, bool)
    def _append_inputs(self, entries: list[tuple[Path, Job]], had_candidates: bool) -> None:
        """발견한 파일을 표시하고 추가할 수 없는 경우 안내를 고른다."""
        self.model.append_inputs(entries)
        if not entries:
            self._load_notice = strings.DUPLICATES if had_candidates else strings.NO_INPUTS
        self._refresh_list()
        self._schedule_estimate()

    @Slot(object, object, QImage)
    def _show_preview(self, path: Path, preview: ImagePreview, image: QImage) -> None:
        """해당 행에 썸네일과 이미지 정보를 적용한다."""
        self.model.set_preview(path, preview, image)

    @Slot()
    def _input_failed(self) -> None:
        """실패한 입력 스캔의 안내를 기억한다."""
        self._load_notice = strings.INPUT_ERROR

    @Slot()
    def _input_finished(self) -> None:
        """수집 스레드 정리 후 실행과 편집 버튼을 활성화한다."""
        self._input_thread = None
        self.status.setText(self._load_notice or strings.ready(self.model.rowCount()))
        self._sync_controls()
        if self._closing:
            self.close()
        else:
            self.inputs_ready.emit()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """편집 가능한 경우 파일 탐색기 드롭을 수락한다."""
        if self._drop_paths(event) and self._input_thread is None and self._batch_thread is None:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        """드롭한 로컬 파일과 폴더를 스캔한다."""
        paths = self._drop_paths(event)
        if paths and self._input_thread is None and self._batch_thread is None:
            self.add_paths(paths)
            event.acceptProposedAction()
        else:
            event.ignore()

    @staticmethod
    def _drop_paths(event: QDropEvent) -> list[Path]:
        """Qt 드롭 데이터에서 로컬 파일시스템 경로를 읽는다."""
        return [
            Path(url.toLocalFile())
            for url in event.mimeData().urls()
            if url.isLocalFile() and not url.host()
        ]

    @Slot()
    def _remove_selected(self) -> None:
        """선택된 행을 대기 목록에서 제거한다."""
        if self._input_thread is None and self._batch_thread is None:
            rows = self._selected_rows()
            if rows:
                self.model.remove_selected(rows)
                self._list_edited()

    @Slot()
    def _clear_files(self) -> None:
        """대기 목록을 비운다."""
        if self._input_thread is None and self._batch_thread is None:
            self.model.clear()
            self._list_edited()

    def _list_edited(self) -> None:
        """목록 편집 후 입력 상태와 진행률을 갱신한다."""
        self.status.setText(strings.ready(self.model.rowCount()))
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self._refresh_list()
        self._schedule_estimate()

    def _refresh_list(self) -> None:
        """목록 수에 맞춰 표와 빈 드롭 화면을 전환한다."""
        count = self.model.rowCount()
        self.file_count.setText(strings.selected(count))
        self.file_count.setVisible(count > 0)
        self.file_stack.setCurrentWidget(self.table_page if count else self.empty_page)
        self._sync_controls()

    def _sync_controls(self) -> None:
        """스캔 또는 실행 중에 바꿀 수 있는 동작을 조정한다."""
        running = self._batch_thread is not None
        can_edit = not running and self._input_thread is None and not self._closing
        has_files = self.model.rowCount() > 0
        for button in self._pick_buttons:
            button.setEnabled(can_edit)
        self.recursive.setEnabled(can_edit)
        self.clear_button.setEnabled(can_edit and has_files)
        self.delete_shortcut.setEnabled(can_edit and has_files)
        self.start_button.setEnabled(can_edit and has_files)
        self.cancel_button.setVisible(running)
        self.progress.setVisible(running)
        self.cancel_button.setEnabled(running and not self._cancelling)
        self.settings_panel.setEnabled(not running and not self._closing)
        self.result_button.setVisible(not running and self.model.result_folder([]) is not None)

    @Slot()
    def start_compression(self) -> None:
        """설정을 확인한 뒤 백그라운드에서 전체 목록을 압축한다."""
        if not self.start_button.isEnabled():
            return
        options = self.settings_panel.options()
        if options.save_mode == "overwrite" and options.output_format != "keep":
            self.status.setText(strings.FORMAT_OVERWRITE_NOTICE)
            return
        if options.save_mode == "overwrite" and not self._confirm_overwrite():
            return
        jobs = self.model.prepare_jobs(options)
        self._summary = None
        self._cancelling = False
        thread = BatchThread(jobs, self)
        self._batch_thread = thread
        thread.started_job.connect(self._job_started)
        thread.finished_job.connect(self._job_finished)
        thread.progress.connect(self._update_progress)
        thread.summary_ready.connect(self._record_summary)
        thread.failed.connect(self._batch_failed)
        thread.finished.connect(self._batch_finished)
        thread.finished.connect(thread.deleteLater)
        self.progress.setRange(0, len(jobs))
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        self.status.setText(strings.ACTIVE)
        self._sync_controls()
        thread.start()

    def _confirm_overwrite(self) -> bool:
        """원본을 바꾸는 저장 방식에 별도의 동의를 요청한다."""
        dialog = QMessageBox(
            QMessageBox.Icon.Warning,
            strings.OVERWRITE_TITLE,
            strings.OVERWRITE_QUESTION,
            parent=self,
        )
        dialog.addButton(strings.OVERWRITE_ACTION, QMessageBox.ButtonRole.AcceptRole)
        cancel = dialog.addButton(strings.CANCEL, QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(cancel)
        dialog.exec()
        return dialog.clickedButton() is not None and dialog.clickedButton() != cancel

    @Slot(object)
    def _job_started(self, path: Path) -> None:
        """배정된 작업의 행을 처리 중으로 표시한다."""
        self.model.mark_job(path, "running")

    @Slot(object, str, object)
    def _job_finished(self, path: Path, status: JobStatus, result: Result) -> None:
        """파일별 상태, 용량 및 실제 출력 위치를 표시한다."""
        self.model.mark_job(path, status, result)

    @Slot(int, int)
    def _update_progress(self, done: int, total: int) -> None:
        """완료, 실패 및 건너뜀을 포함한 처리 수를 반영한다."""
        self.progress.setMaximum(total)
        self.progress.setValue(done)

    @Slot(object)
    def _record_summary(self, summary: Summary) -> None:
        """전체 절감량을 표시한다."""
        self._summary = summary
        self.status.setText(strings.summary_text(summary))

    @Slot()
    def _batch_failed(self) -> None:
        """작업 관리자 시작 또는 처리 중 발생한 오류를 안내한다."""
        self.status.setText(strings.BATCH_ERROR)

    @Slot()
    def _batch_finished(self) -> None:
        """프로세스와 스레드가 종료된 뒤 다음 작업이 가능하도록 한다."""
        self._batch_thread = None
        self._sync_controls()
        if self._closing:
            self.close()
            return
        if self._estimate_pending:
            self._schedule_estimate()
        if self._summary is not None:
            self.compression_finished.emit(self._summary)

    @Slot()
    def _cancel(self) -> None:
        """대기 작업을 취소하고 시작된 압축은 끝까지 기다린다."""
        if self._batch_thread is not None and not self._cancelling:
            self._cancelling = True
            self._batch_thread.cancel()
            self.status.setText(strings.CANCELLING)
            self._sync_controls()

    def _selected_rows(self) -> list[int]:
        """현재 테이블에서 선택된 행 번호를 반환한다."""
        return sorted(index.row() for index in self.table.selectionModel().selectedRows())

    @Slot()
    def _open_results(self) -> None:
        """선택한 성공 결과가 있는 폴더를 시스템 탐색기로 연다."""
        folder = self.model.result_folder(self._selected_rows())
        if folder is not None and not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            self.status.setText(strings.FOLDER_ERROR)

    @Slot()
    def _schedule_estimate(self) -> None:
        """설정이나 목록이 바뀌면 잠시 기다렸다가 예상 감소율을 다시 계산한다."""
        self._estimate_generation += 1
        if self.model.rowCount() == 0:
            self._estimate_timer.stop()
            self._estimate_pending = False
            self.settings_panel.set_estimate(None)
            return
        self._estimate_pending = True
        self._estimate_timer.start()

    @Slot()
    def _start_estimate(self) -> None:
        """첫 파일을 배경에서 메모리로만 압축한다. 다른 작업 중이면 끝난 뒤로 미룬다."""
        path = self.model.first_input()
        if path is None or self._closing:
            return
        if self._estimate_thread is not None or self._batch_thread is not None:
            self._estimate_pending = True
            return
        self._estimate_pending = False
        self.settings_panel.set_estimate(strings.ESTIMATING)
        thread = EstimateThread(
            self._estimate_generation, path, self.settings_panel.options(), self
        )
        self._estimate_thread = thread
        thread.estimated.connect(self._show_estimate)
        thread.finished.connect(self._estimate_finished)
        thread.finished.connect(thread.deleteLater)
        thread.start()

    @Slot(int, object)
    def _show_estimate(self, generation: int, result: Result) -> None:
        """최신 요청의 결과만 표시한다."""
        if generation != self._estimate_generation or self.model.rowCount() == 0:
            return
        if result.error is not None:
            self.settings_panel.set_estimate(result.error or strings.ESTIMATE_FAILED)
        else:
            self.settings_panel.set_estimate(
                strings.estimate_text(result.ratio, result.used_original)
            )
        self.estimate_ready.emit()

    @Slot()
    def _estimate_finished(self) -> None:
        """예상 스레드를 정리하고 밀린 요청이 있으면 다시 계산한다."""
        self._estimate_thread = None
        if self._closing:
            self.close()
        elif self._estimate_pending:
            self._estimate_timer.start()

    @Slot(QModelIndex)
    def _open_compare(self, index: QModelIndex) -> None:
        """완료된 행을 더블클릭하면 전후 비교 창을 연다."""
        paths = self.model.compare_paths(index.row())
        if paths is None:
            return
        before, after, result = paths
        if self.compare_dialog is not None:
            self.compare_dialog.close()
        dialog = CompareDialog(before, after, result, self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.destroyed.connect(self._compare_closed)
        self.compare_dialog = dialog
        dialog.show()

    @Slot()
    def _compare_closed(self) -> None:
        """닫힌 비교 창의 참조를 지우고, 종료를 기다리던 중이면 다시 닫는다."""
        self.compare_dialog = None
        if self._closing:
            self.close()

    @Slot()
    def _save_settings(self) -> bool:
        """현재 설정, 사용자 프리셋과 창 크기를 저장한다."""
        size = self.normalGeometry().size() if self.isMaximized() else self.size()
        return save_settings(
            Settings(
                self.settings_panel.options(),
                self.settings_panel.preset,
                (size.width(), size.height()),
                self.recursive.isChecked(),
                self.settings_panel.advanced.isChecked(),
                self.settings_panel.user_presets,
            ),
            self._settings_file,
        )

    def closeEvent(self, event: QCloseEvent) -> None:
        """실행 중 스레드를 정리하고 마지막 설정과 창 크기를 저장한다."""
        self._estimate_timer.stop()
        compare_busy = self.compare_dialog is not None and self.compare_dialog.busy
        if (
            self._input_thread is not None
            or self._batch_thread is not None
            or self._estimate_thread is not None
            or compare_busy
        ):
            self._closing = True
            if self._input_thread is not None:
                self._input_thread.requestInterruption()
            self._cancel()
            if self.compare_dialog is not None:
                self.compare_dialog.close()
            self._sync_controls()
            event.ignore()
            return

        if self.compare_dialog is not None:
            self.compare_dialog.close()
        self._save_settings()
        super().closeEvent(event)
