"""파일 선택에서 압축 결과 표시까지 확인한다."""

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
