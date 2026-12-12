"""원본과 압축 결과를 겹쳐 놓고 슬라이더로 비교하는 창."""

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal, Slot
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QImage,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from app.gui import strings
from app.gui.workers import CompareLoadThread
from app.jobs import DisplayImage, Result

_HANDLE_GRAB = 8
_MIN_ZOOM = 1.0
_MAX_ZOOM = 16.0
_WHEEL_STEP = 1.25


class CompareView(QWidget):
    """두 이미지를 같은 영역에 그려 확대와 이동이 항상 함께 움직이게 한다."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """빈 비교 영역을 만든다."""
        super().__init__(parent)
        self.setMinimumSize(480, 320)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._before = QImage()
        self._after = QImage()
        self._canvas = (1, 1)
        self.split = 0.5
        self.zoom = 1.0
        self.offset = QPointF(0, 0)
        self._drag: str | None = None
        self._last = QPointF()

    def set_images(self, before: QImage, after: QImage, canvas: tuple[int, int]) -> None:
        """원본 해상도 비율의 캔버스에 두 이미지를 맞춰 그린다."""
        self._before = before
        self._after = after
        self._canvas = (max(1, canvas[0]), max(1, canvas[1]))
        self.reset_view()

    def reset_view(self) -> None:
        """확대와 이동을 처음 상태로 되돌린다."""
        self.zoom = 1.0
        self.offset = QPointF(0, 0)
        self.update()

    def image_rect(self) -> QRectF:
        """현재 확대와 이동을 반영한 이미지 영역."""
        width, height = self._canvas
        fit = min(self.width() / width, self.height() / height)
        scale = fit * self.zoom
        size_w, size_h = width * scale, height * scale
        left = (self.width() - size_w) / 2 + self.offset.x()
        top = (self.height() - size_h) / 2 + self.offset.y()
        return QRectF(left, top, size_w, size_h)

    def split_x(self) -> float:
        """화면 기준 비교선의 x 좌표."""
        return self.width() * self.split

    def paintEvent(self, event: QPaintEvent) -> None:
        """비교선 왼쪽에 원본, 오른쪽에 결과를 그린다."""
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#1d2b30"))
        if self._before.isNull() or self._after.isNull():
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.zoom < 4)
        target = self.image_rect()
        x = self.split_x()
        painter.save()
        painter.setClipRect(QRectF(0, 0, x, self.height()))
        painter.drawImage(target, self._before)
        painter.restore()
        painter.save()
        painter.setClipRect(QRectF(x, 0, self.width() - x, self.height()))
        painter.drawImage(target, self._after)
        painter.restore()

        painter.setPen(QPen(QColor("#ffffff"), 2))
        painter.drawLine(QPointF(x, 0), QPointF(x, self.height()))
        painter.setBrush(QColor("#13836e"))
        painter.drawEllipse(QPointF(x, self.height() / 2), 9, 9)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(QPointF(12, 22), strings.BEFORE)
        label_width = painter.fontMetrics().horizontalAdvance(strings.AFTER)
        painter.drawText(QPointF(self.width() - label_width - 12, 22), strings.AFTER)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """비교선 근처는 선 이동, 나머지는 화면 이동을 시작한다."""
        if event.button() != Qt.MouseButton.LeftButton:
            return
        position = event.position()
        self._drag = "split" if abs(position.x() - self.split_x()) <= _HANDLE_GRAB else "pan"
        self._last = position
        if self._drag == "pan":
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """끄는 동작에 따라 비교선이나 화면을 옮긴다."""
        position = event.position()
        if self._drag == "split":
            self.split = min(1.0, max(0.0, position.x() / max(1, self.width())))
            self.update()
        elif self._drag == "pan":
            self.offset += position - self._last
            self._last = position
            self.update()
        elif abs(position.x() - self.split_x()) <= _HANDLE_GRAB:
            self.setCursor(Qt.CursorShape.SplitHCursor)
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """끄는 동작을 마친다."""
        self._drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        """두 번 클릭하면 화면에 맞춘다."""
        self.reset_view()

    def wheelEvent(self, event: QWheelEvent) -> None:
        """마우스 위치를 기준으로 두 이미지를 함께 확대·축소한다."""
        steps = event.angleDelta().y() / 120
        if not steps:
            return
        self.zoom_at(event.position(), _WHEEL_STEP**steps)
        event.accept()

    def zoom_at(self, anchor: QPointF, factor: float) -> None:
        """anchor 아래의 이미지 지점이 그대로 있도록 확대 배율을 바꾼다."""
        zoom = min(_MAX_ZOOM, max(_MIN_ZOOM, self.zoom * factor))
        if zoom == self.zoom:
            return
        center = QPointF(self.width() / 2, self.height() / 2)
        ratio = zoom / self.zoom
        self.offset = (self.offset + center - anchor) * ratio + anchor - center
        self.zoom = zoom
        if zoom == _MIN_ZOOM:
            self.offset = QPointF(0, 0)
        self.update()


class CompareDialog(QDialog):
    """원본·결과 정보와 비교 화면을 보여 주는 창."""

    loaded = Signal()

    def __init__(self, before: Path, after: Path, result: Result, parent: QWidget | None = None):
        """두 이미지를 배경에서 읽기 시작한다."""
        super().__init__(parent)
        self.setWindowTitle(f"{strings.COMPARE_TITLE} - {strings.file_name(before.name)}")
        self.resize(1000, 720)
        self._result = result
        self._closing = False

        layout = QVBoxLayout(self)
        info = QHBoxLayout()
        self.before_info = QLabel(strings.BEFORE)
        self.after_info = QLabel(strings.AFTER)
        self.after_info.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        info.addWidget(self.before_info)
        info.addStretch()
        info.addWidget(self.after_info)
        layout.addLayout(info)

        self.stack = QStackedLayout()
        self.message = QLabel(strings.COMPARE_LOADING)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view = CompareView()
        self.stack.addWidget(self.message)
        self.stack.addWidget(self.view)
        layout.addLayout(self.stack, 1)

        footer = QHBoxLayout()
        hint = QLabel(strings.COMPARE_HINT)
        footer.addWidget(hint, 1)
        self.reset_button = QPushButton(strings.RESET_VIEW)
        self.reset_button.clicked.connect(self.view.reset_view)
        self.reset_button.setEnabled(False)
        close = QPushButton(strings.CLOSE)
        close.clicked.connect(self.close)
        footer.addWidget(self.reset_button)
        footer.addWidget(close)
        layout.addLayout(footer)

        self._thread: CompareLoadThread | None = CompareLoadThread(before, after, self)
        self._thread.loaded.connect(self._show_images)
        self._thread.failed.connect(self._show_error)
        self._thread.finished.connect(self._thread_finished)
        self._thread.start()

    @property
    def busy(self) -> bool:
        """이미지를 아직 읽는 중이면 참."""
        return self._thread is not None

    @Slot(object, QImage, object, QImage)
    def _show_images(
        self, before: DisplayImage, before_image: QImage, after: DisplayImage, after_image: QImage
    ) -> None:
        """읽은 이미지와 해상도·용량 정보를 표시한다."""
        self.before_info.setText(
            strings.image_info(
                strings.BEFORE, (before.width, before.height), before.file_bytes, None
            )
        )
        ratio = self._result.ratio if not self._result.used_original else 0.0
        self.after_info.setText(
            strings.image_info(strings.AFTER, (after.width, after.height), after.file_bytes, ratio)
        )
        self.view.set_images(before_image, after_image, (before.width, before.height))
        self.stack.setCurrentWidget(self.view)
        self.reset_button.setEnabled(True)
        self.loaded.emit()

    @Slot()
    def _show_error(self) -> None:
        """이미지를 읽지 못했음을 알린다."""
        self.message.setText(strings.COMPARE_ERROR)
        self.loaded.emit()

    @Slot()
    def _thread_finished(self) -> None:
        """읽기 스레드를 정리하고 닫기 요청이 있었다면 창을 닫는다."""
        if self._thread is not None:
            self._thread.deleteLater()
        self._thread = None
        if self._closing:
            self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        """읽기 스레드가 끝난 뒤에 창을 닫는다."""
        if self._thread is not None:
            self._closing = True
            event.ignore()
            return
        super().closeEvent(event)
