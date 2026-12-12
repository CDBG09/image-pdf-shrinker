"""압축 모델의 기본값과 프리셋을 검증한다."""

from pathlib import Path

import pytest

from app.engine.models import CompressOptions, Job, Result
from app.engine.presets import PRESETS


def test_default_options() -> None:
    """기본값은 원본 보호 설정이 적용된 균형 프리셋이다."""
    options = CompressOptions()
    assert options.quality == 80
    assert options.max_long_edge == 2560
    assert options.output_format == "keep"
    assert options.metadata == "strip_all"
    assert options.save_mode == "folder"
    assert options == PRESETS["균형"]


@pytest.mark.parametrize("quality", [0, 101])
def test_invalid_quality(quality: int) -> None:
    """범위를 벗어난 품질을 거부한다."""
    with pytest.raises(ValueError, match="품질"):
        CompressOptions(quality=quality)


def test_invalid_long_edge() -> None:
    """0픽셀 제한을 거부한다."""
    with pytest.raises(ValueError, match="긴 변"):
        CompressOptions(max_long_edge=0)


def test_presets() -> None:
    """세 프리셋의 품질과 긴 변 제한을 확인한다."""
    assert {
        name: (options.quality, options.max_long_edge) for name, options in PRESETS.items()
    } == {
        "고화질": (90, None),
        "균형": (80, 2560),
        "최대 압축": (70, 1920),
    }


def test_job_and_result() -> None:
    """작업은 대기 상태에서 시작하고 결과는 오류 없이 생성할 수 있다."""
    source = Path("photo.jpg")
    target = Path("compressed") / source
    job = Job(source, target, CompressOptions())
    result = Result(input_bytes=200, output_bytes=100, ratio=0.5, elapsed_ms=5)

    assert (job.input_path, job.output_path, job.status) == (source, target, "pending")
    assert (result.input_bytes, result.output_bytes, result.ratio, result.elapsed_ms) == (
        200,
        100,
        0.5,
        5,
    )
    assert result.error is None
