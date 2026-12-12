"""실제 PySide6 화면에서 가상 이미지 목록과 압축 흐름을 검증한다."""

from pathlib import Path
from threading import Event

import pytest
from PIL import Image
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QPushButton
from pytestqt.qtbot import QtBot

from app.gui import strings
from app.gui.main_window import MainWindow
from app.gui.workers import BatchThread


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> MainWindow:
    """실제 사용자 환경설정에 접근하지 않는 테스트 창을 연다."""
    window = MainWindow(tmp_path / "settings.json")
    qtbot.addWidget(window)
    window.show()
    return window


def _button(window: MainWindow, label: str) -> QPushButton:
    """현재 화면에 보이는 버튼을 찾는다."""
    return next(
        button
        for button in window.findChildren(QPushButton)
        if button.text() == label and button.isVisible()
    )


def test_pick_files_to_compression_completion(
    window: MainWindow,
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    korean_path_jpeg: Path,
    oriented_jpeg: Path,
    corrupt_jpeg: Path,
) -> None:
    """파일을 선택해 썸네일을 확인하고 실제 작업 결과와 실패 이유를 본다."""
    originals = [korean_path_jpeg, oriented_jpeg, corrupt_jpeg]
    contents = [(path.read_bytes(), path.stat().st_mtime_ns) for path in originals]
    monkeypatch.setattr(
        QFileDialog, "getOpenFileNames", lambda *args: ([str(path) for path in originals], "")
    )

    def unexpected_confirmation(dialog: QMessageBox) -> int:
        """기본 별도 저장으로 시작할 때는 확인이 필요 없다."""
        pytest.fail("기본 저장 방식에서 덮어쓰기 확인창이 열렸습니다.")

    monkeypatch.setattr(QMessageBox, "exec", unexpected_confirmation)
    assert window.file_stack.currentWidget() is window.empty_page
    assert not window.start_button.isEnabled()
    with qtbot.waitSignal(window.inputs_ready, timeout=8000):
        qtbot.mouseClick(_button(window, strings.PICK_FILES), Qt.MouseButton.LeftButton)

    assert window.model.rowCount() == 3
    assert window.model.index(0, 1).data() == korean_path_jpeg.name
    assert window.model.index(0, 2).data() == "800 × 600"
    assert window.model.index(1, 2).data() == "80 × 120"
    thumbnail = window.model.index(0, 0).data(Qt.ItemDataRole.DecorationRole)
    assert thumbnail is not None and not thumbnail.isNull()

    with qtbot.waitSignal(window.compression_finished, timeout=15000) as completed:
        qtbot.mouseClick(window.start_button, Qt.MouseButton.LeftButton)
        assert not window.settings_panel.isEnabled()
        assert not window.clear_button.isEnabled()
        assert window.cancel_button.isEnabled()
    (summary,) = completed.args
    assert (summary.done, summary.failed, summary.skipped) == (2, 1, 0)
    assert window.progress.value() == window.progress.maximum() == 3
    assert window.settings_panel.isEnabled()
    assert window.model.index(0, 6).data() == strings.JOB_STATES["done"]
    assert window.model.index(2, 6).data() == strings.JOB_STATES["failed"]
    assert "손상" in window.model.index(2, 6).data(Qt.ItemDataRole.ToolTipRole)
    assert "실패 1장" in window.status.text()

    oriented_output = oriented_jpeg.parent / "compressed" / oriented_jpeg.name
    with Image.open(oriented_output) as result:
        assert result.size == (80, 120)
    assert [(path.read_bytes(), path.stat().st_mtime_ns) for path in originals] == contents
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: (opened.append(url), True)[1])
    window.table.selectRow(1)
    qtbot.mouseClick(window.result_button, Qt.MouseButton.LeftButton)
    assert [Path(url.toLocalFile()) for url in opened] == [oriented_output.parent]


def test_drop_folder_delete_and_clear(
    window: MainWindow, qtbot: QtBot, korean_path_jpeg: Path
) -> None:
    """드롭한 폴더의 하위 사진을 읽고 Delete와 목록 비우기로 행을 제거한다."""
    folder = korean_path_jpeg.parent
    child = folder / "하위 폴더"
    child.mkdir()
    nested = child / "샘플.jpg"
    nested.write_bytes(korean_path_jpeg.read_bytes())
    qtbot.mouseClick(window.recursive, Qt.MouseButton.LeftButton)
    assert window.recursive.isChecked()

    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(folder))])
    press = QDragEnterEvent(
        QPointF(45, 80),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    drop = QDropEvent(
        QPointF(45, 80),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    with qtbot.waitSignal(window.inputs_ready, timeout=8000):
        QApplication.sendEvent(window, press)
        QApplication.sendEvent(window, drop)
    assert press.isAccepted() and drop.isAccepted()
    assert window.model.rowCount() == 2
    assert window.model.index(1, 1).data() == nested.name
    window.table.selectRow(0)
    window.table.setFocus()
    qtbot.keyClick(window.table, Qt.Key.Key_Delete)
    qtbot.waitUntil(lambda: window.model.rowCount() == 1)
    qtbot.mouseClick(window.clear_button, Qt.MouseButton.LeftButton)
    assert window.file_stack.currentWidget() is window.empty_page
    assert window.model.rowCount() == 0
    assert korean_path_jpeg.is_file() and nested.is_file()


def test_overwrite_confirmation_can_decline(
    window: MainWindow, qtbot: QtBot, small_jpeg: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """사용자가 확인을 취소하면 덮어쓰기를 시작하지 않는다."""
    original = small_jpeg.read_bytes()
    with qtbot.waitSignal(window.inputs_ready, timeout=8000):
        window.add_paths([small_jpeg])
    panel = window.settings_panel
    panel.save_mode.setCurrentIndex(panel.save_mode.findData("overwrite"))
    prompts = []

    def decline(dialog: QMessageBox) -> int:
        """실제 확인창의 제목과 기본 버튼을 확인하고 닫는다."""
        prompts.append((dialog.windowTitle(), dialog.defaultButton().text()))
        return int(QMessageBox.StandardButton.Cancel)

    monkeypatch.setattr(QMessageBox, "exec", decline)
    qtbot.mouseClick(window.start_button, Qt.MouseButton.LeftButton)
    assert prompts == [(strings.OVERWRITE_TITLE, strings.CANCEL)]
    assert window.model.index(0, 6).data() == strings.JOB_STATES["pending"]
    assert window.start_button.isEnabled()
    assert small_jpeg.read_bytes() == original


def test_presets_and_settings_round_trip(window: MainWindow, qtbot: QtBot, tmp_path: Path) -> None:
    """프리셋의 고급 값과 수동 옵션, 창 크기를 복원한다."""
    panel = window.settings_panel
    assert panel.preset == "균형"
    assert panel.options().quality == 80
    qtbot.mouseClick(panel.preset_buttons["고화질"], Qt.MouseButton.LeftButton)
    assert panel.options().quality == 90
    assert panel.options().max_long_edge is None
    qtbot.mouseClick(panel.preset_buttons["최대 압축"], Qt.MouseButton.LeftButton)
    assert panel.options().quality == 70
    assert panel.options().max_long_edge == 1920

    qtbot.mouseClick(panel.advanced, Qt.MouseButton.LeftButton)
    assert panel.advanced_fields.isVisible()
    panel.quality.setValue(77)
    panel.metadata.setCurrentIndex(panel.metadata.findData("strip_gps"))
    panel.save_mode.setCurrentIndex(panel.save_mode.findData("suffix"))
    window.recursive.setChecked(True)
    window.resize(1101, 672)
    assert panel.preset is None and panel.custom_label.isVisible()
    expected = panel.options()
    assert expected.max_long_edge == 1920
    window.close()

    restored = MainWindow(tmp_path / "settings.json")
    qtbot.addWidget(restored)
    restored.show()
    assert restored.settings_panel.options() == expected
    assert restored.settings_panel.preset is None
    assert restored.settings_panel.advanced.isChecked()
    assert restored.recursive.isChecked()
    assert restored.size() == window.size()


def test_cancel_before_worker_starts(
    window: MainWindow, qtbot: QtBot, small_jpeg: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """시작 직후 취소해도 대기 작업을 건너뛰고 편집을 다시 활성화한다."""
    start = Event()
    run = BatchThread.run

    def gated_run(thread: BatchThread) -> None:
        """테스트가 취소 요청을 보낼 때까지 배경 스레드를 기다리게 한다."""
        if start.wait(5):
            run(thread)

    monkeypatch.setattr(BatchThread, "run", gated_run)
    with qtbot.waitSignal(window.inputs_ready, timeout=8000):
        window.add_paths([small_jpeg])
    with qtbot.waitSignal(window.compression_finished, timeout=8000) as completed:
        qtbot.mouseClick(window.start_button, Qt.MouseButton.LeftButton)
        try:
            qtbot.mouseClick(window.cancel_button, Qt.MouseButton.LeftButton)
        finally:
            start.set()
    (summary,) = completed.args
    assert (summary.done, summary.failed, summary.skipped) == (0, 0, 1)
    assert window.model.index(0, 6).data() == strings.JOB_STATES["skipped"]
    assert window.start_button.isEnabled()
    assert not (small_jpeg.parent / "compressed").exists()


def test_status_shows_metadata_warning(qtbot: QtBot, tmp_path: Path) -> None:
    """원본을 써서 메타데이터 제거가 빠지면 상태 칸과 설명에 경고를 보인다."""
    from app.gui.file_model import FileTableModel
    from app.jobs import METADATA_WARNING, CompressOptions, Job, Result

    model = FileTableModel()
    paths = [tmp_path / "가상 사진" / "경고.jpg", tmp_path / "가상 사진" / "정상.jpg"]
    model.append_inputs([(path, Job(path, path, CompressOptions())) for path in paths])
    warned = Result(100, 100, 0.0, 1, used_original=True, warning=METADATA_WARNING)
    kept = Result(100, 100, 0.0, 1, used_original=True)
    model.mark_job(paths[0], "done", warned)
    model.mark_job(paths[1], "done", kept)

    assert model.index(0, 6).data() == strings.DONE_WITH_WARNING
    assert model.index(0, 6).data(Qt.ItemDataRole.ToolTipRole) == METADATA_WARNING
    assert model.index(1, 6).data() == strings.JOB_STATES["done"]
    assert model.index(1, 6).data(Qt.ItemDataRole.ToolTipRole) == strings.ORIGINAL_USED


def test_window_uses_app_icon(window: MainWindow) -> None:
    """앱 아이콘 파일이 모든 크기를 담고 메인 창에 적용된다."""
    from app.gui.main_window import APP_ICON

    assert APP_ICON.is_file()
    with Image.open(APP_ICON) as icon:
        assert {16, 24, 32, 48, 64, 128, 256} <= {w for w, _ in icon.info["sizes"]}
    assert not window.windowIcon().isNull()
