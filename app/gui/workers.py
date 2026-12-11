"""파일 스캔과 압축 콜백을 Qt 스레드 및 시그널로 연결한다."""

from collections.abc import Sequence
from pathlib import Path
from threading import Event

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtGui import QImage

from app.jobs import CompressOptions, Job, JobManager, Result, collect_jobs, load_preview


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
