"""EXIF 회전, 색상 프로파일과 해상도 변환을 검증한다."""

from pathlib import Path

import pytest
from PIL import ExifTags, Image

from app.engine.models import MetadataMode
from app.engine.reader import load_image
from app.engine.transform import apply_orientation, build_metadata, resize_long_edge


def test_apply_orientation(oriented_jpeg: Path) -> None:
    """가로 사진의 왼쪽 위 도형이 회전 후 오른쪽 위에 놓인다."""
    loaded = load_image(oriented_jpeg)
    rotated = apply_orientation(loaded.image)
    red, _, blue = rotated.getpixel((69, 10))
    assert red > 200 and blue < 50
    assert rotated.size == (80, 120)
    assert apply_orientation(rotated).size == (80, 120)
    assert loaded.image.size == (120, 80)
    assert loaded.exif[ExifTags.Base.Orientation] == 6


@pytest.mark.parametrize(
    ("size", "limit", "expected"),
    [
        ((20, 10), 9, (9, 4)),
        ((10, 20), 9, (4, 9)),
        ((1, 100), 2, (1, 2)),
        ((20, 10), 100, (20, 10)),
        ((20, 10), None, (20, 10)),
    ],
)
def test_resize_long_edge(
    size: tuple[int, int], limit: int | None, expected: tuple[int, int]
) -> None:
    """긴 변을 정확히 제한하고 짧은 변은 최소 1픽셀을 유지한다."""
    assert resize_long_edge(Image.new("RGB", size), limit).size == expected


@pytest.mark.parametrize("policy", ["strip_all", "strip_gps", "keep"])
def test_build_metadata(oriented_jpeg: Path, policy: MetadataMode) -> None:
    """EXIF 정책은 원본에 영향을 주지 않고 ICC 프로파일을 유지한다."""
    exif = load_image(oriented_jpeg).exif
    profile = b"test-icc"
    metadata = build_metadata(exif, policy, profile)
    assert metadata.icc_profile == profile
    assert exif[ExifTags.Base.Orientation] == 6
    assert ExifTags.IFD.GPSInfo in exif
    if policy == "strip_all":
        assert metadata.exif is None
        return

    assert metadata.exif is not None
    output = Image.Exif()
    output.load(metadata.exif)
    assert output[ExifTags.Base.Orientation] == 1
    assert output[ExifTags.Base.Make] == "Sample Camera"
    assert (
        output.get_ifd(ExifTags.IFD.Exif)[ExifTags.Base.DateTimeOriginal] == "2000:01:01 00:00:00"
    )
    assert (ExifTags.IFD.GPSInfo in output) == (policy == "keep")
