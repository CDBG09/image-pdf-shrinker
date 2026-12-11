"""파일 스캔, 압축, 예상 감소율과 비교 이미지 읽기를 Qt 스레드 및 시그널로 연결한다."""

import logging
from collections.abc import Sequence
from pathlib import Path
from threading import Event

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtGui import QImage

from app.jobs import (
    CompressOptions,
    DisplayImage,
    Job,
    JobManager,
    Result,
    UnsupportedImageError,
    collect_jobs,
    estimate_file,
    load_display_image,
    load_preview,
)

_log = logging.getLogger(__name__)


class InputThread(QThread):
    """파일을 수집하고 썸네일을 읽는 배경 스레드."""

    collected = Signal(object, bool)
    preview_ready = Signal(object, object, QImage)
    failed = Signal()

    def __init__(
        self,
        paths: Sequence[Path],
        recursive: bool,
        known: set[Path],
        parent: QObject | None = None,
    ) -> None:
        """현재 입력과 목록에 이미 있는 경로를 복사한다."""
        super().__init__(parent)
        self._paths = tuple(paths)
        self._recursive = recursive
        self._known = known

    def run(self) -> None:
        """먼저 행을 전달한 뒤 해상도와 썸네일을 순차적으로 불러온다."""
        try:
            jobs = collect_jobs(self._paths, CompressOptions(), recursive=self._recursive)
            entries = [(job.input_path.resolve(), job) for job in jobs]
            new_entries = [(key, job) for key, job in entries if key not in self._known]
            self.collected.emit(new_entries, bool(entries))
            for _, job in new_entries:
                if self.isInterruptionRequested():
                    return
                preview = load_preview(job.input_path)
                thumb = QImage.fromData(preview.thumbnail) if preview.thumbnail else QImage()
                self.preview_ready.emit(job.input_path, preview, thumb)
        except Exception:  # noqa: BLE001 - UI 스레드에는 경로를 포함하지 않은 오류만 전달한다.
            _log.exception("배경 작업 오류")
            self.failed.emit()


class BatchThread(QThread):
    """JobManager를 실행하며 UI가 쓸 완료 및 진행률 시그널을 보낸다."""

    started_job = Signal(object)
    finished_job = Signal(object, str, object)
    progress = Signal(int, int)
    summary_ready = Signal(object)
    failed = Signal()

    def __init__(self, jobs: list[Job], parent: QObject | None = None) -> None:
        """일괄 작업과 Qt 시그널에 연결한 관리자를 준비한다."""
        super().__init__(parent)
        self._jobs = jobs
        self._cancel_requested = Event()
        self._manager = JobManager(
            on_job_started=self._job_started,
            on_job_finished=self._job_finished,
            on_progress=self.progress.emit,
        )

    def run(self) -> None:
        """압축 프로세스가 정리된 뒤 요약을 전달한다."""
        try:
            summary = self._manager.run(self._jobs, cancel_requested=self._cancel_requested)
        except Exception:  # noqa: BLE001 - GUI 스레드에는 국문화된 오류만 표시한다.
            _log.exception("배경 작업 오류")
            self.failed.emit()
        else:
            self.summary_ready.emit(summary)

    def cancel(self) -> None:
        """Qt 이벤트 큐를 기다리지 않고 다른 스레드에서 취소를 요청한다."""
        self._cancel_requested.set()
        self._manager.cancel()

    def _job_started(self, job: Job) -> None:
        """가변 Job 대신 파일 경로만 시그널로 전달한다."""
        self.started_job.emit(job.input_path)

    def _job_finished(self, job: Job, result: Result) -> None:
        """작업의 최종 상태와 결과를 보낸다."""
        self.finished_job.emit(job.input_path, job.status, result)


class EstimateThread(QThread):
    """첫 파일을 파일 쓰기 없이 메모리에서 압축해 예상 결과를 보낸다."""

    estimated = Signal(int, object)

    def __init__(
        self, generation: int, path: Path, options: CompressOptions, parent: QObject | None = None
    ) -> None:
        """요청 번호, 파일과 옵션을 복사한다."""
        super().__init__(parent)
        self._generation = generation
        self._path = path
        self._options = options

    def run(self) -> None:
        """예상 결과를 요청 번호와 함께 전달한다."""
        try:
            result = estimate_file(self._path, self._options)
        except Exception:  # noqa: BLE001 - 예상 실패는 안내 문구로만 표시한다.
            _log.exception("배경 작업 오류")
            result = Result(0, 0, 0.0, 0.0, error="")
        self.estimated.emit(self._generation, result)


def to_qimage(image: DisplayImage) -> QImage:
    """RGBA 픽셀을 Qt 이미지로 복사한다."""
    width, height = image.pixel_size
    return QImage(image.rgba, width, height, width * 4, QImage.Format.Format_RGBA8888).copy()


class CompareLoadThread(QThread):
    """비교 창에 쓸 원본과 결과 이미지를 배경에서 읽는다."""

    loaded = Signal(object, QImage, object, QImage)
    failed = Signal()

    def __init__(self, before: Path, after: Path, parent: QObject | None = None) -> None:
        """비교할 두 파일 경로를 보관한다."""
        super().__init__(parent)
        self._before = before
        self._after = after

    def run(self) -> None:
        """두 이미지를 회전 반영 후 Qt 이미지로 바꿔 보낸다."""
        try:
            before = load_display_image(self._before)
            after = load_display_image(self._after)
            self.loaded.emit(before, to_qimage(before), after, to_qimage(after))
        except (UnsupportedImageError, OSError, ValueError):
            self.failed.emit()
