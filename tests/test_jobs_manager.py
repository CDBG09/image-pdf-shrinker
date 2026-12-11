"""가상 이미지로 병렬 실행, 상태 콜백과 취소를 검증한다."""

from concurrent.futures import ThreadPoolExecutor
from multiprocessing import active_children
from pathlib import Path
from time import monotonic, sleep

import pytest
from PIL import Image

from app.jobs import CompressOptions, Job, JobManager, Result, Summary, collect_jobs, compress_file


def _create_batch(folder: Path, count: int) -> list[Path]:
    """각 파일의 색상과 크기가 다른 가상 JPEG를 만든다."""
    folder.mkdir()
    paths = []
    for index in range(count):
        path = folder / f"{index:02}.jpg"
        Image.new("RGB", (140 + index, 90), (index * 7 % 256, 50, 180)).save(path, quality=95)
        paths.append(path)
    return paths


def _raise_on_selected_job(job: Job) -> Result:
    """스폰된 프로세스에서 선택한 작업만 예외로 끝낸다."""
    if job.input_path.name == "raise.jpg":
        raise ValueError("가상 작업 예외")
    return compress_file(job.input_path, job.options, job.output_path.parent)


def _gated_job(job: Job) -> Result:
    """첫 작업을 시작한 상태로 유지해 취소 시점을 고정한다."""
    if job.input_path.name == "00.jpg":
        job.input_path.with_suffix(".started").touch()
        release = job.input_path.with_suffix(".release")
        deadline = monotonic() + 10
        while not release.exists() and monotonic() < deadline:
            sleep(0.01)
        if not release.exists():
            raise TimeoutError("가상 작업 대기 시간 초과")
    return compress_file(job.input_path, job.options, job.output_path.parent)


def test_parallel_matches_serial_and_calls_progress_for_each_job(tmp_path: Path) -> None:
    """작은 JPEG 30장의 바이트와 집계가 순차 처리와 같다."""
    paths = _create_batch(tmp_path / "가상 입력", 30)
    options = CompressOptions(max_long_edge=80)
    jobs = collect_jobs(paths, options, output_root=tmp_path / "병렬")
    serial = {path: compress_file(path, options, tmp_path / "순차") for path in paths}
    progress = []
    finished = {}
    summaries = []

    def job_finished(job: Job, result: Result) -> None:
        """콜백에서 이미 반영된 상태와 실제 결과 경로를 기록한다."""
        assert job.status == "done"
        assert job.output_path == result.output_path
        finished[job.input_path] = result

    manager = JobManager(
        3,
        on_progress=lambda done, total: progress.append((done, total)),
        on_job_finished=job_finished,
        on_all_finished=summaries.append,
    )
    summary = manager.run(jobs)

    assert progress == [(done, 30) for done in range(1, 31)]
    assert summaries == [summary]
    assert (summary.total, summary.done, summary.skipped, summary.failed) == (30, 30, 0, 0)
    assert summary.input_bytes == sum(result.input_bytes for result in serial.values())
    assert summary.output_bytes == sum(result.output_bytes for result in serial.values())
    assert summary.ratio == (summary.input_bytes - summary.output_bytes) / summary.input_bytes
    assert summary.elapsed_ms > 0
    assert len(finished) == 30
    for path, expected in serial.items():
        actual = finished[path]
        assert actual.error is expected.error is None
        assert actual.output_path is not None and expected.output_path is not None
        assert actual.output_path.read_bytes() == expected.output_path.read_bytes()


def test_corrupt_file_and_worker_exception_do_not_stop_batch(
    tmp_path: Path, corrupt_jpeg: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """디코딩 실패와 자식 프로세스 예외를 해당 파일에만 기록한다."""
    paths = _create_batch(tmp_path / "synthetic", 4)
    raised = tmp_path / "raise.jpg"
    raised.write_bytes(paths[0].read_bytes())
    options = CompressOptions()
    jobs = collect_jobs([corrupt_jpeg, raised, *paths], options, output_root=tmp_path / "output")
    monkeypatch.setattr("app.jobs.manager._run_job", _raise_on_selected_job)
    outcomes = {}
    manager = JobManager(
        2, on_job_finished=lambda job, result: outcomes.update({job.input_path: result})
    )
    summary = manager.run(jobs)

    assert (summary.total, summary.done, summary.failed, summary.skipped) == (6, 4, 2, 0)
    assert [job.status for job in jobs] == ["failed", "failed", "done", "done", "done", "done"]
    assert outcomes[corrupt_jpeg].error == "손상되었거나 지원하지 않는 이미지입니다."
    assert outcomes[raised].error == "작업 프로세스에서 이미지를 처리하지 못했습니다."
    assert all(job.output_path.is_file() for job in jobs if job.status == "done")


def test_cancel_keeps_running_result_and_joins_processes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """실행 중인 작업은 보존하고 나머지는 건너뛴 뒤 자식 프로세스를 정리한다."""
    paths = _create_batch(tmp_path / "synthetic", 6)
    jobs = collect_jobs(paths, CompressOptions(), output_root=tmp_path / "output")
    progress = []
    outcomes = []
    original_children = {process.pid for process in active_children()}
    finished_children = []

    def all_finished(summary: Summary) -> None:
        """전체 완료 알림 전에 자식 프로세스가 정리되었는지 기록한다."""
        finished_children.extend(process.pid for process in active_children())

    manager = JobManager(
        1,
        on_progress=lambda done, total: progress.append((done, total)),
        on_job_finished=lambda job, result: outcomes.append((job.status, result)),
        on_all_finished=all_finished,
    )
    monkeypatch.setattr("app.jobs.manager._run_job", _gated_job)

    started = paths[0].with_suffix(".started")
    release = paths[0].with_suffix(".release")
    with ThreadPoolExecutor(max_workers=1) as coordinator:
        future = coordinator.submit(manager.run, jobs)
        deadline = monotonic() + 10
        try:
            while not started.exists() and not future.done() and monotonic() < deadline:
                sleep(0.01)
            assert started.exists()
            assert [job.status for job in jobs] == ["running", *(["pending"] * 5)]
            spawned = {process.pid for process in active_children()} - original_children
            assert len(spawned) == 1
            manager.cancel()
        finally:
            release.touch()
        summary = future.result(timeout=10)

    assert (summary.done, summary.failed, summary.skipped) == (1, 0, 5)
    assert [status for status, _ in outcomes] == ["done", *(["skipped"] * 5)]
    assert all(result.error is None for _, result in outcomes)
    assert progress == [(done, 6) for done in range(1, 7)]
    assert not spawned.intersection(finished_children)
    assert jobs[0].output_path.is_file()
    assert all(not job.output_path.exists() for job in jobs[1:])
    assert manager.run(jobs[1:2]).done == 1
