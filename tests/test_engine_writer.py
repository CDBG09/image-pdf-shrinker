"""저장 단계의 용량 방어와 이름 충돌 동작을 검증한다."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.engine.models import CompressOptions, Job
from app.engine.writer import write_result


@pytest.mark.parametrize("data", [b"equal", b"larger data"])
def test_fallback_uses_original_extension(tmp_path: Path, data: bytes) -> None:
    """변환 결과를 버릴 때 실제 파일과 일치하는 원본 확장자를 쓴다."""
    source = tmp_path / "sample.jpg"
    source.write_bytes(b"input")
    output = tmp_path / "compressed" / "sample.png"
    result = write_result(data, Job(source, output, CompressOptions(output_format="png")))
    assert result.output_path == output.with_suffix(".jpg")
    assert result.output_path.read_bytes() == b"input"
    assert result.used_original and result.ratio == 0
    assert not output.exists()


def test_concurrent_writes_do_not_replace_an_existing_result(tmp_path: Path) -> None:
    """서로 같은 출력 이름으로 저장해도 각 결과를 따로 남긴다."""
    source = tmp_path / "sample.jpg"
    source.write_bytes(b"original")
    job = Job(source, tmp_path / "compressed" / "sample.jpg", CompressOptions())
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(write_result, b"first", job)
        second = executor.submit(write_result, b"second", job)
        paths = [first.result().output_path, second.result().output_path]
    assert set(paths) == {job.output_path, job.output_path.with_stem("sample (1)")}
    assert {path.read_bytes() for path in paths if path is not None} == {b"first", b"second"}
    assert sorted(job.output_path.parent.iterdir()) == sorted(path for path in paths if path)


def test_failed_atomic_replace_preserves_original(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """교체가 실패하면 원본을 보존하고 임시 파일을 치운다."""
    source = tmp_path / "sample.jpg"
    source.write_bytes(b"original")

    def reject_replace(temporary: Path, destination: Path) -> None:
        """기록을 마친 임시 파일의 교체를 실패시킨다."""
        assert temporary.parent == destination.parent == source.parent
        assert temporary.read_bytes() == b"new"
        raise PermissionError

    monkeypatch.setattr("app.engine.writer.os.replace", reject_replace)
    job = Job(source, source, CompressOptions(save_mode="overwrite"))
    with pytest.raises(PermissionError):
        write_result(b"new", job)
    assert source.read_bytes() == b"original"
    assert list(tmp_path.iterdir()) == [source]
