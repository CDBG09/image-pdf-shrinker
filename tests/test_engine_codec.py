"""지원 포맷의 읽기와 인코딩 동작을 검증한다."""

from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageCms

from app.engine.encoder import encode
from app.engine.reader import UnsupportedImageError, load_image
from app.engine.transform import ImageMetadata


def test_load_image_detects_format(tmp_path: Path, screenshot_png: Path) -> None:
    """파일명 확장자 대신 실제 포맷을 읽는다."""
    sample = tmp_path / "사진 데이터.bin"
    sample.write_bytes(screenshot_png.read_bytes())
    loaded = load_image(sample)
    assert loaded.format == "PNG"
    assert loaded.input_bytes == sample.stat().st_size
    assert loaded.image.size == (640, 400)


def test_reader_rejects_corruption(corrupt_jpeg: Path) -> None:
    """손상된 파일에 전용 예외를 사용한다."""
    with pytest.raises(UnsupportedImageError):
        load_image(corrupt_jpeg)


def test_reader_rejects_animated_webp(tmp_path: Path) -> None:
    """여러 프레임을 가진 이미지는 조용히 첫 장으로 축소하지 않는다."""
    path = tmp_path / "animated.webp"
    first = Image.new("RGB", (24, 16), "red")
    second = Image.new("RGB", (24, 16), "blue")
    first.save(path, save_all=True, append_images=[second], duration=100)
    with pytest.raises(UnsupportedImageError, match="프레임"):
        load_image(path)


@pytest.mark.parametrize("mode", ["RGBA", "P"])
def test_jpeg_composites_transparency(transparent_png: Path, mode: str) -> None:
    """투명 픽셀은 JPEG에서 흰색이며 점진 인코딩과 색상 프로파일을 적용한다."""
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    with Image.open(transparent_png) as image:
        data = encode(image.convert(mode), "JPEG", 80, ImageMetadata(icc_profile=profile))
    with Image.open(BytesIO(data)) as result:
        assert result.mode == "RGB"
        assert result.info["progressive"]
        assert result.info["icc_profile"] == profile
        assert all(channel > 248 for channel in result.getpixel((0, 0)))


@pytest.mark.parametrize("fmt", ["WEBP", "AVIF"])
def test_lossy_encoder_applies_quality(fmt: str) -> None:
    """WebP와 AVIF에서 품질이 반영되고 투명 채널이 유지된다."""
    image = Image.linear_gradient("L").convert("RGBA")
    image.putalpha(128)
    low = encode(image, fmt, 20, ImageMetadata())
    high = encode(image, fmt, 95, ImageMetadata())
    assert low != high
    with Image.open(BytesIO(high)) as result:
        assert result.format == fmt
        assert result.getchannel("A").getextrema() == (128, 128)


def test_png_is_lossless(transparent_png: Path) -> None:
    """PNG 인코딩은 품질 값과 무관하며 픽셀을 보존한다."""
    with Image.open(transparent_png) as image:
        data = encode(image, "PNG", 1, ImageMetadata())
        assert data == encode(image, "PNG", 100, ImageMetadata())
        with Image.open(BytesIO(data)) as result:
            assert result.tobytes() == image.tobytes()


def test_reader_uses_primary_image_of_multi_picture_jpeg(tmp_path: Path) -> None:
    """휴대폰 사진처럼 보조 이미지가 붙은 JPEG(MPO)는 대표 이미지만 JPEG로 읽는다."""
    path = tmp_path / "휴대폰 사진.jpg"
    primary = Image.new("RGB", (64, 48), "red")
    extra = Image.new("RGB", (32, 24), "blue")
    primary.save(path, format="MPO", save_all=True, append_images=[extra])
    with Image.open(path) as check:
        assert check.format == "MPO" and check.n_frames == 2
    loaded = load_image(path)
    assert loaded.format == "JPEG"
    assert loaded.image.size == (64, 48)
    assert loaded.image.getpixel((5, 5))[0] > 200
