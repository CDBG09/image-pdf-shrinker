"""파일 선택에서 압축 결과 표시까지 확인한다."""

import time
from pathlib import Path

from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent

from pdf_shrinker.gui import Window


def test_drop_and_compress_batch(qtbot, sample_pdf: Path) -> None:
    """정상 PDF와 손상 PDF를 함께 추가해도 나머지 파일을 완료한다."""
    broken = sample_pdf.with_name("가상 손상.pdf")
    broken.write_bytes(b"not a PDF")
    window = Window()
    qtbot.addWidget(window)
    window.show()
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path)) for path in (broken, sample_pdf, sample_pdf)])
    args = (
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    enter = QDragEnterEvent(QPointF(5, 5), *args)
    window.dragEnterEvent(enter)
    assert enter.isAccepted()
    window.dropEvent(QDropEvent(QPointF(5, 5), *args))
    assert window.table.rowCount() == 2
    qtbot.mouseClick(window.start, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window.batch is None, timeout=10000)
    assert window.table.item(0, 3).text() == "PDF 처리 실패"
    assert window.table.item(1, 3).text().endswith(" 감소")
    assert "1개 저장" in window.summary.text()
    window.table.selectRow(1)
    assert window.open_result.isEnabled()


def test_unexpected_error_does_not_stop_batch(qtbot, sample_pdf: Path, monkeypatch) -> None:
    """한 파일에서 예상하지 못한 예외가 나도 다음 파일을 계속 처리한다."""
    from pdf_shrinker import gui

    failing = sample_pdf.with_name("가상 오류.pdf")
    failing.write_bytes(sample_pdf.read_bytes())
    real_compress = gui.compress

    def flaky(path: Path, preset, **options):
        if path.name == failing.name:
            raise MemoryError
        return real_compress(path, preset, **options)

    monkeypatch.setattr(gui, "compress", flaky)
    window = Window()
    qtbot.addWidget(window)
    window._add([failing, sample_pdf])
    qtbot.mouseClick(window.start, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window.batch is None, timeout=10000)
    assert window.table.item(0, 3).text() == "처리 중 오류"
    assert window.table.item(1, 3).text().endswith(" 감소")
    assert "중지됨" not in window.summary.text()


def test_folder_drop_remove_and_rerun_replaces_output(qtbot, sample_pdf: Path) -> None:
    """폴더를 펼쳐 추가하고, 선택 삭제와 재실행 시 이전 결과 교체를 확인한다."""
    folder = sample_pdf.parent
    (folder / "하위 폴더").mkdir()
    nested = folder / "하위 폴더" / "두번째 문서.PDF"
    nested.write_bytes(sample_pdf.read_bytes())
    (folder / "예전 결과_압축 (3).pdf").write_bytes(sample_pdf.read_bytes())
    window = Window()
    qtbot.addWidget(window)

    window._add([folder, Path(str(sample_pdf).upper())])
    names = sorted(path.name for path in window.paths)
    assert names == ["두번째 문서.PDF", "압축 시험.pdf"]
    assert "압축 결과 1개 제외" in window.summary.text()
    assert window.table.item(0, 1).text().endswith("MB")

    nested_row = next(row for row, path in enumerate(window.paths) if path.name == nested.name)
    window.table.selectRow(nested_row)
    qtbot.mouseClick(window.remove, Qt.MouseButton.LeftButton)
    assert [path.name for path in window.paths] == ["압축 시험.pdf"]

    for _ in range(2):
        qtbot.mouseClick(window.start, Qt.MouseButton.LeftButton)
        qtbot.waitUntil(lambda: window.batch is None, timeout=20000)
        assert window.results[0].output == folder / "압축 시험_압축.pdf"
    assert not (folder / "압축 시험_압축 (2).pdf").exists()


def test_output_folder_and_stop(qtbot, sample_pdf: Path, tmp_path: Path) -> None:
    """저장 폴더를 바꾸면 그곳에 저장하고, 중지하면 처리 중인 파일도 멈춘다."""
    output_dir = tmp_path / "결과 모음"
    output_dir.mkdir()
    window = Window()
    qtbot.addWidget(window)
    window._add([sample_pdf])
    window._set_output_dir(output_dir)
    qtbot.mouseClick(window.start, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window.batch is None, timeout=20000)
    assert window.results[0].output == output_dir / "압축 시험_압축.pdf"
    assert window.progress.value() == window.progress.maximum()

    window._start()
    window._stop()
    qtbot.waitUntil(lambda: window.batch is None, timeout=20000)
    assert "중지됨" in window.summary.text()


def test_status_colors_help_and_summary(qtbot, sample_pdf: Path) -> None:
    """결과 종류별로 색과 이유 설명을 붙이고, 요약을 쉬운 문구로 보여 준다."""
    from pdf_shrinker.gui import _COLORS

    broken = sample_pdf.with_name("가상 손상.pdf")
    broken.write_bytes(b"not a PDF")
    window = Window()
    qtbot.addWidget(window)
    window._add([broken, sample_pdf])
    qtbot.mouseClick(window.start, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window.batch is None, timeout=10000)

    failed, done = window.table.item(0, 3), window.table.item(1, 3)
    assert failed.foreground().color().name() == _COLORS["failed"]
    assert "손상" in failed.toolTip()
    assert done.foreground().color().name() == _COLORS["done"]
    assert str(window.results[1].output) in done.toolTip()
    summary = window.summary.text()
    assert "2개 중 1개 저장" in summary
    assert "실패 1개" in summary
    assert "미저장" not in summary


def test_open_folder_uses_result_location(qtbot, sample_pdf: Path, monkeypatch) -> None:
    """폴더 열기는 결과가 생긴 뒤에만 켜지고, 결과가 저장된 폴더를 연다."""
    from pdf_shrinker import gui

    opened: list[str] = []
    monkeypatch.setattr(gui.sys, "platform", "linux")
    monkeypatch.setattr(
        gui.QDesktopServices, "openUrl", lambda url: opened.append(url.toLocalFile()) or True
    )
    window = Window()
    qtbot.addWidget(window)
    window._add([sample_pdf])
    assert not window.open_folder.isEnabled()
    qtbot.mouseClick(window.start, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window.batch is None, timeout=20000)
    assert window.open_folder.isEnabled()
    qtbot.mouseClick(window.open_folder, Qt.MouseButton.LeftButton)
    assert Path(opened[-1]) == sample_pdf.parent

    window.table.selectRow(0)
    window.table.cellDoubleClicked.emit(0, 0)
    assert Path(opened[-1]) == window.results[0].output


def test_settings_are_remembered(qtbot, settings_file: Path, tmp_path: Path) -> None:
    """압축 방식, 고급 설정, 저장 폴더를 저장하고 다음 실행 때 다시 불러온다."""
    import json

    output_dir = tmp_path / "결과 모음"
    output_dir.mkdir()
    window = Window()
    qtbot.addWidget(window)
    window.preset.setCurrentIndex(2)
    window._set_output_dir(output_dir)
    assert json.loads(settings_file.read_text(encoding="utf-8")) == {
        "preset": 2,
        "output_dir": str(output_dir),
        "quality": 62,
        "dpi": 150,
        "advanced_open": False,
    }

    again = Window()
    qtbot.addWidget(again)
    assert again.preset.currentIndex() == 2
    assert again.output_dir == output_dir

    output_dir.rmdir()
    settings_file.write_text("{망가진 내용", encoding="utf-8")
    fallback = Window()
    qtbot.addWidget(fallback)
    assert fallback.preset.currentIndex() == 1
    assert fallback.output_dir is None


def test_add_feedback_and_folder_button(qtbot, sample_pdf: Path, monkeypatch) -> None:
    """PDF가 아닌 파일·중복은 이유와 함께 빼고, 폴더 추가 버튼으로 폴더를 넣는다."""
    from pdf_shrinker import gui

    note = sample_pdf.with_name("메모.txt")
    note.write_text("가상", encoding="utf-8")
    window = Window()
    qtbot.addWidget(window)
    window._add([note])
    assert window.table.rowCount() == 0
    assert "PDF가 아닌 파일 1개 제외" in window.summary.text()

    monkeypatch.setattr(
        gui.QFileDialog, "getExistingDirectory", lambda *args: str(sample_pdf.parent)
    )
    qtbot.mouseClick(window.select_folder, Qt.MouseButton.LeftButton)
    assert window.paths == [sample_pdf.resolve()]
    window._add([sample_pdf])
    assert "이미 목록에 있는 1개 제외" in window.summary.text()


def test_drop_highlight_and_progress_count(qtbot, sample_pdf: Path) -> None:
    """끌어오는 동안 놓기 영역을 강조하고, 처리 중에는 몇 번째 파일인지 보여 준다."""
    window = Window()
    qtbot.addWidget(window)
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(sample_pdf))])
    args = (
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    window.dragEnterEvent(QDragEnterEvent(QPointF(5, 5), *args))
    assert window.drop.property("active") is True
    window.dropEvent(QDropEvent(QPointF(5, 5), *args))
    assert window.drop.property("active") is False

    seen: list[str] = []
    window._start()
    window.batch.processing.connect(lambda _row: seen.append(window.summary.text()))
    qtbot.waitUntil(lambda: window.batch is None, timeout=20000)
    assert any("1 / 1개" in text for text in seen)


def test_close_while_running_asks_first(qtbot, sample_pdf: Path, monkeypatch) -> None:
    """처리 중에 창을 닫으면 먼저 묻고, 아니요를 고르면 계속 처리한다."""
    from pdf_shrinker import gui

    answers = [gui.QMessageBox.StandardButton.No, gui.QMessageBox.StandardButton.Yes]
    asked: list[str] = []

    def question(*args, **kwargs):
        asked.append(args[2])
        return answers.pop(0)

    def slow(path: Path, preset, *, cancelled, **options):
        while not cancelled():
            time.sleep(0.01)
        return gui.Result("중지됨")

    monkeypatch.setattr(gui.QMessageBox, "question", question)
    monkeypatch.setattr(gui, "compress", slow)
    window = Window()
    qtbot.addWidget(window)
    window.show()
    window._add([sample_pdf])
    window._start()
    window.close()
    assert window.isVisible() and window.batch is not None
    assert not window.batch.isInterruptionRequested()
    window.close()
    assert len(asked) == 2
    qtbot.waitUntil(lambda: not window.isVisible(), timeout=20000)


def test_previous_output_in_list_is_not_overwritten(qtbot, sample_pdf: Path) -> None:
    """이전 압축본을 같은 목록에 넣고 순서를 바꿔 다시 돌려도 두 입력 파일을 지킨다."""
    import hashlib

    def digest(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    window = Window()
    qtbot.addWidget(window)
    window._add([sample_pdf])
    qtbot.mouseClick(window.start, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window.batch is None, timeout=20000)
    previous = window.results[0].output
    assert previous == sample_pdf.with_name("압축 시험_압축.pdf")

    window._add([previous])
    for order in (None, "reverse"):
        if order == "reverse":
            window.paths.reverse()
            window.results.reverse()
        before = {path: digest(path) for path in window.paths}
        qtbot.mouseClick(window.start, Qt.MouseButton.LeftButton)
        qtbot.waitUntil(lambda: window.batch is None, timeout=20000)
        assert {path: digest(path) for path in window.paths} == before


def test_summary_does_not_say_nothing_to_shrink_when_all_failed(qtbot, tmp_path: Path) -> None:
    """모두 실패했으면 '줄일 수 있는 PDF가 없었습니다' 대신 실패 개수만 알린다."""
    broken = tmp_path / "가상 폴더" / "손상 문서.pdf"
    broken.parent.mkdir()
    broken.write_bytes(b"not a PDF")
    window = Window()
    qtbot.addWidget(window)
    window._add([broken])
    qtbot.mouseClick(window.start, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window.batch is None, timeout=10000)
    assert "줄일 수 있는 PDF가 없었습니다" not in window.summary.text()
    assert "실패 1개" in window.summary.text()


def test_advanced_settings_make_custom_preset(qtbot, settings_file: Path) -> None:
    """고급 설정 값을 바꾸면 사용자 지정이 되고, 그 값으로 압축하며 다음 실행에 남는다."""
    from pdf_shrinker.gui import CUSTOM, QUALITY_KEEP

    window = Window()
    qtbot.addWidget(window)
    assert not window.advanced_fields.isVisibleTo(window)
    window.advanced.click()
    assert window.advanced_fields.isVisibleTo(window)
    assert window.quality.value() == 78
    assert window.dpi.currentData() is None

    window.preset.setCurrentIndex(2)
    assert (window.quality.value(), window.dpi.currentData()) == (62, 150)
    assert window.preset.currentIndex() == 2

    window.quality.setValue(50)
    window.dpi.setCurrentIndex(window.dpi.findData(100))
    assert window.preset.currentIndex() == CUSTOM
    assert "문서마다 다름" in window.detail.text()
    preset = window.current_preset()
    assert (preset.quality, preset.target_dpi) == (50, 100)

    again = Window()
    qtbot.addWidget(again)
    assert again.preset.currentIndex() == CUSTOM
    assert (again.quality.value(), again.dpi.currentData()) == (50, 100)
    assert again.advanced.isChecked()

    again.quality.setValue(QUALITY_KEEP)
    assert again.quality_value.text() == "원본"
    assert not again.dpi.isEnabled()
    kept = again.current_preset()
    assert (kept.quality, kept.target_dpi) == (None, None)

    again.preset.setCurrentIndex(0)
    assert again.quality.value() == QUALITY_KEEP


def test_custom_preset_compresses_with_chosen_values(qtbot, sample_pdf: Path) -> None:
    """사용자 지정 값(낮은 품질, 72dpi)으로 실제 압축한다."""
    window = Window()
    qtbot.addWidget(window)
    window.quality.setValue(40)
    window.dpi.setCurrentIndex(window.dpi.findData(72))
    window._add([sample_pdf])
    qtbot.mouseClick(window.start, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window.batch is None, timeout=10000)
    result = window.results[0]
    assert result is not None and result.output_bytes is not None
    assert result.output_bytes < result.input_bytes / 2
