"""프로세스 풀로 압축을 실행하고 상태와 진행률을 전달한다."""

import logging
import os
import signal
from collections import Counter
from collections.abc import Callable, Generator, Iterable
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from contextlib import closing
from dataclasses import dataclass
from multiprocessing import get_context
from multiprocessing.synchronize import Event as ProcessEvent
from threading import Event, Lock
from time import perf_counter

from app.engine.models import Job, JobStatus, Result
from app.engine.pipeline import compress_file
from app.engine.reader import register_image_formats

_log = logging.getLogger(__name__)
_SPAWN = get_context("spawn")
_worker_cancel: ProcessEvent | None = None


@dataclass(frozen=True)
class Summary:
    """일괄 처리 집계. 용량과 절감률은 성공한 작업을 기준으로 한다."""

    total: int
    done: int
    skipped: int
    failed: int
    input_bytes: int
    output_bytes: int
    ratio: float
    elapsed_ms: float


def _initialize_worker(cancel: ProcessEvent) -> None:
    """각 자식 프로세스의 이미지 형식과 공유 취소 신호를 초기화한다."""
    global _worker_cancel
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    register_image_formats()
    _worker_cancel = cancel


def _run_job(job: Job) -> Result | None:
    """실행 전 취소 신호를 확인하고 이미지 한 장을 압축한다."""
    if _worker_cancel is not None and _worker_cancel.is_set():
        return None
    return compress_file(job.input_path, job.options, job.output_path.parent)


def _worker_failure() -> Result:
    """작업 경로나 자식 프로세스의 예외 세부 정보를 노출하지 않는다."""
    return Result(0, 0, 0.0, 0.0, error="작업 프로세스에서 이미지를 처리하지 못했습니다.")


class JobManager:
    """호출 스레드에서 콜백을 전달하며 한 번에 한 묶음을 실행한다."""

    def __init__(
        self,
        max_workers: int | None = None,
        *,
        on_progress: Callable[[int, int], None] | None = None,
        on_job_started: Callable[[Job], None] | None = None,
        on_job_finished: Callable[[Job, Result], None] | None = None,
        on_all_finished: Callable[[Summary], None] | None = None,
    ) -> None:
        """프로세스 수와 진행·파일 완료·전체 완료 콜백을 설정한다."""
        default = max(1, (os.cpu_count() or 1) - 1)
        if os.name == "nt":
            default = min(61, default)
        workers = default if max_workers is None else max_workers
        if workers < 1 or (os.name == "nt" and workers > 61):
            message = "프로세스 수는 Windows에서 1~61 사이여야 합니다."
            raise ValueError(message if os.name == "nt" else "프로세스 수는 1 이상이어야 합니다.")
        self.max_workers = workers
        self.on_progress = on_progress
        self.on_job_started = on_job_started
        self.on_job_finished = on_job_finished
        self.on_all_finished = on_all_finished
        self._lock = Lock()
        self._cancel: ProcessEvent | None = None

    def cancel(self) -> None:
        """다른 스레드에서도 현재 묶음의 미시작 작업을 취소할 수 있다."""
        with self._lock:
            if self._cancel is not None:
                self._cancel.set()

    def run(self, jobs: Iterable[Job], *, cancel_requested: Event | None = None) -> Summary:
        """시작 전 취소 요청을 반영하고 모든 최종 상태를 전달한다."""
        started = perf_counter()
        batch = list(jobs)
        with self._lock:
            if self._cancel is not None:
                raise RuntimeError("이미 일괄 처리가 진행 중입니다.")
            cancel = self._cancel = _SPAWN.Event()
            if cancel_requested is not None and cancel_requested.is_set():
                cancel.set()

        counts: Counter[JobStatus] = Counter()
        input_bytes = output_bytes = 0
        try:
            for job in batch:
                job.status = "pending"
            with closing(self._execute(batch, cancel)) as results:
                for finished, (job, outcome) in enumerate(results, start=1):
                    if outcome is None:
                        job.status = "skipped"
                        outcome = Result(0, 0, 0.0, 0.0)
                    elif outcome.error is not None:
                        job.status = "failed"
                    else:
                        job.status = "done"
                        if outcome.output_path is not None:
                            job.output_path = outcome.output_path
                        input_bytes += outcome.input_bytes
                        output_bytes += outcome.output_bytes
                    counts[job.status] += 1
                    if self.on_job_finished is not None:
                        self.on_job_finished(job, outcome)
                    if self.on_progress is not None:
                        self.on_progress(finished, len(batch))
        finally:
            with self._lock:
                self._cancel = None

        summary = Summary(
            len(batch),
            counts["done"],
            counts["skipped"],
            counts["failed"],
            input_bytes,
            output_bytes,
            (input_bytes - output_bytes) / input_bytes if input_bytes else 0.0,
            (perf_counter() - started) * 1000,
        )
        if self.on_all_finished is not None:
            self.on_all_finished(summary)
        return summary

    def _execute(
        self, jobs: list[Job], cancel: ProcessEvent
    ) -> Generator[tuple[Job, Result | None], None, None]:
        """프로세스 수만큼만 제출하고 슬롯이 비면 다음 작업을 보낸다."""
        if not jobs:
            return

        workers = min(self.max_workers, len(jobs))
        remaining = iter(jobs)
        inflight: dict[Future[Result | None], Job] = {}
        pool_failed = False
        with ProcessPoolExecutor(
            max_workers=workers,
            mp_context=_SPAWN,
            initializer=_initialize_worker,
            initargs=(cancel,),
        ) as executor:
            while True:
                while len(inflight) < workers and not cancel.is_set() and not pool_failed:
                    job = next(remaining, None)
                    if job is None:
                        break
                    try:
                        future = executor.submit(_run_job, job)
                    except (RuntimeError, OSError):
                        _log.exception("작업 프로세스 풀에 작업을 넣지 못했습니다.")
                        pool_failed = True
                        yield job, _worker_failure()
                        break
                    job.status = "running"
                    inflight[future] = job
                    if self.on_job_started is not None:
                        self.on_job_started(job)

                if not inflight:
                    break
                finished, _ = wait(inflight, return_when=FIRST_COMPLETED)
                for future in finished:
                    job = inflight.pop(future)
                    try:
                        outcome = future.result()
                    except Exception:  # noqa: BLE001 - 자식 프로세스 예외를 작업별로 격리한다.
                        _log.exception("작업 프로세스 오류: %s", job.input_path)
                        outcome = _worker_failure()
                    yield job, outcome

        for job in remaining:
            yield job, None if cancel.is_set() else _worker_failure()
