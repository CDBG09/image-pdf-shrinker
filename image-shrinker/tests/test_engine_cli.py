"""명령줄의 입력 탐색, 결과 표기, 덮어쓰기 확인을 검증한다."""

import signal
from pathlib import Path

import pytest
from PIL import Image

from app.cli import _job_line, main
from app.jobs import CompressOptions, Job, Result


def test_cli_preserves_subfolders_and_continues_on_error(
    tmp_path: Path, korean_path_jpeg: Path, corrupt_jpeg: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """손상 파일이 있어도 압축을 계속하고 다음 실행에서 출력 폴더는 건너뛴다."""
    root = tmp_path / "사진 폴더"
    corrupt = root / corrupt_jpeg.name
    corrupt.write_bytes(corrupt_jpeg.read_bytes())
    nested = root / "가상 하위 폴더"
    nested.mkdir()
    source = nested / "하위 사진.jpg"
    source.write_bytes(korean_path_jpeg.read_bytes())

    options = ["--recursive", "--max-edge", "240", "--workers", "2"]
    assert main([str(root), str(source), *options]) == 1
    assert main([str(root), *options]) == 1
    output = root / "compressed" / source.relative_to(root)
    assert output.is_file()
    assert output.with_stem("하위 사진 (1)").is_file()
    assert not (root / "compressed" / "compressed").exists()
    with Image.open(output) as image:
        assert image.size == (240, 180)

    console = capsys.readouterr().out
    assert console.count("성공 2개, 실패 1개") == 2
    assert console.count("진행 3/3 (100%)") == 2
    assert console.count("하위 사진.jpg |") == 2
    assert "corrupt.jpg | 실패" in console
    assert "작은 사진.jpg |" in console


def test_cli_requires_overwrite_confirmation(
    small_jpeg: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """거절 시 원본을 보존하고 --yes로 명시하면 덮어쓴다."""
    original = small_jpeg.read_bytes()
    monkeypatch.setattr("builtins.input", lambda _: "아니요")
    args = [str(small_jpeg), "--save", "overwrite", "--max-edge", "100"]
    assert main(args) == 1
    assert "취소" in capsys.readouterr().out
    assert small_jpeg.read_bytes() == original
    assert main([*args, "--yes"]) == 0
    with Image.open(small_jpeg) as image:
        assert image.size == (100, 75)


def test_cli_interrupt_cancels_waiting_files(
    small_jpeg: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Ctrl+C로 취소해도 완료한 파일과 최종 진행률을 표시한다."""
    second = small_jpeg.with_name("waiting.jpg")
    second.write_bytes(small_jpeg.read_bytes())

    def interrupt_after_first(job: Job, result: Result) -> str:
        """첫 결과가 기록된 시점에 중단 요청을 보낸다."""
        if job.status == "done":
            signal.raise_signal(signal.SIGINT)
        return _job_line(job, result)

    monkeypatch.setattr("app.cli._job_line", interrupt_after_first)
    assert main([str(small_jpeg), str(second), "--workers", "1"]) == 130
    console = capsys.readouterr().out
    assert "진행 2/2 (100%)" in console
    assert "성공 1개, 실패 0개, 건너뜀 1개" in console
    output = small_jpeg.parent / "compressed"
    assert (output / small_jpeg.name).is_file()
    assert not (output / second.name).exists()


def test_cli_line_shows_warning(tmp_path: Path) -> None:
    """경고가 있으면 파일 줄 끝에 한 줄로 이어 표시한다."""
    job = Job(tmp_path / "가상.jpg", tmp_path / "out.jpg", CompressOptions())
    job.status = "done"
    result = Result(1024, 1024, 0.0, 1, used_original=True, warning="첫째\n둘째")
    assert _job_line(job, result).endswith("| 원본 복사 | 경고: 첫째 / 둘째")
