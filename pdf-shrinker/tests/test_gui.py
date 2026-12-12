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
