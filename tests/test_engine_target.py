"""목표 용량 모드와 저장 없는 예상 압축을 검증한다."""

from pathlib import Path

import pytest
from PIL import Image

from app.engine import pipeline
from app.engine.models import CompressOptions
from app.engine.pipeline import (
    MAX_QUALITY_STEPS,
    MAX_SHRINK_STEPS,
    TARGET_WARNING,
    compress_file,
    compress_to_target,
    estimate_file,
)


def _count_encodes(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, tuple[int, int]]]:
    """파이프라인의 인코딩 호출마다 품질과 해상도를 기록한다."""
    calls: list[tuple[int, tuple[int, int]]] = []
    original = pipeline.encode

    def counted(image: Image.Image, fmt: str, quality: int, metadata: object) -> bytes:
        calls.append((quality, image.size))
        return original(image, fmt, quality, metadata)

    monkeypatch.setattr(pipeline, "encode", counted)
    return calls


@pytest.mark.parametrize("output_format", ["keep", "webp"])
def test_target_result_is_within_target(
    photo_jpeg: Path, monkeypatch: pytest.MonkeyPatch, output_format: str
) -> None:
    """결과가 목표 이하이고 품질 탐색은 7회를 넘지 않는다."""
    calls = _count_encodes(monkeypatch)
    target = 300 * 1024
    options = CompressOptions(max_long_edge=1920, output_format=output_format)
    result = compress_to_target(photo_jpeg, options, target)
    assert result.error is None and result.warning is None
    assert result.output_path is not None
    assert result.output_bytes == result.output_path.stat().st_size <= target
    assert 1 <= len(calls) <= MAX_QUALITY_STEPS
    assert all(1 <= quality <= 95 for quality, _ in calls)


def test_target_shrinks_long_edge_when_quality_is_not_enough(
    photo_jpeg: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """최저 품질로도 넘으면 긴 변을 15%씩 줄여 다시 탐색한다."""
    calls = _count_encodes(monkeypatch)
    probe = estimate_file(photo_jpeg, CompressOptions(quality=1, max_long_edge=1000))
    target = int(probe.output_bytes * 0.8)
    result = compress_to_target(photo_jpeg, CompressOptions(max_long_edge=1000), target)
    assert result.error is None and result.warning is None
    assert result.output_bytes <= target
    edges = sorted({max(size) for _, size in calls}, reverse=True)
    assert edges[0] == 1000 and edges[1] == 850
    with Image.open(result.output_path) as image:
        assert max(image.size) < 1000


def test_unreachable_target_keeps_smallest_with_warning(
    photo_jpeg: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """반복 상한에 도달하면 가장 작은 결과를 저장하고 경고를 남긴다."""
    calls = _count_encodes(monkeypatch)
    result = compress_to_target(photo_jpeg, CompressOptions(max_long_edge=2000), 10)
    assert result.error is None
    assert result.warning == TARGET_WARNING
    assert len(calls) <= MAX_QUALITY_STEPS * (MAX_SHRINK_STEPS + 1)
    assert len({max(size) for _, size in calls}) == MAX_SHRINK_STEPS + 1
    smallest = min(calls, key=lambda call: call[1][0])
    with Image.open(result.output_path) as image:
        assert image.size == smallest[1]
    assert photo_jpeg.is_file()


def test_lossless_target_only_resizes(
    screenshot_png: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PNG는 품질 탐색 없이 해상도만 줄인다."""
    calls = _count_encodes(monkeypatch)
    result = compress_to_target(screenshot_png, CompressOptions(max_long_edge=None), 10)
    assert result.warning == TARGET_WARNING
    assert len(calls) == MAX_SHRINK_STEPS + 1


def test_compress_file_uses_target_option(small_jpeg: Path) -> None:
    """옵션에 목표 용량이 있으면 일반 압축도 목표 용량 모드로 동작한다."""
    result = compress_file(small_jpeg, CompressOptions(target_bytes=4000))
    assert result.error is None
    assert result.output_bytes <= 4000


def test_estimate_does_not_write(photo_jpeg: Path) -> None:
    """예상 압축은 결과 폴더나 파일을 만들지 않는다."""
    before = sorted(photo_jpeg.parent.iterdir())
    result = estimate_file(photo_jpeg, CompressOptions())
    assert result.error is None and result.output_path is None
    assert result.ratio >= 0.6
    assert sorted(photo_jpeg.parent.iterdir()) == before


def test_estimate_reports_original_when_larger(tmp_path: Path) -> None:
    """결과가 더 크면 실제 저장과 같이 감소율 0으로 예상한다."""
    path = tmp_path / "tiny.jpg"
    Image.new("RGB", (8, 8), "white").save(path, quality=10, optimize=True)
    result = estimate_file(path, CompressOptions(quality=100))
    assert result.used_original and result.ratio == 0.0


@pytest.mark.parametrize("value", [0, -5])
def test_invalid_target(value: int) -> None:
    """목표 용량은 양수여야 한다."""
    with pytest.raises(ValueError, match="목표 용량"):
        CompressOptions(target_bytes=value)


def test_png_output_from_screenshot(screenshot_png: Path) -> None:
    """그래픽 PNG를 PNG로 다시 저장하면 무손실로 줄이고 픽셀이 같다."""
    result = compress_file(screenshot_png, CompressOptions(output_format="png", max_long_edge=None))
    assert result.error is None
    with Image.open(result.output_path) as output, Image.open(screenshot_png) as source:
        assert output.format == "PNG"
        assert output.convert("RGB").tobytes() == source.convert("RGB").tobytes()
