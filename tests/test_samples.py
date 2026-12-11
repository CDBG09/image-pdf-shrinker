"""생성한 샘플 이미지의 크기, 형식과 특성을 검증한다."""

from pathlib import Path

import pillow_heif
import pytest
from PIL import ExifTags, Image


def test_photo_jpeg(photo_jpeg: Path) -> None:
    """12MP JPEG의 픽셀을 읽을 수 있다."""
    with Image.open(photo_jpeg) as image:
        assert image.format == "JPEG"
        assert image.size == (4000, 3000)
        image.load()


def test_oriented_jpeg(oriented_jpeg: Path) -> None:
    """회전과 GPS 값이 JPEG에 쓰인다."""
    with Image.open(oriented_jpeg) as image:
        assert image.format == "JPEG"
        exif = image.getexif()
        assert exif[ExifTags.Base.Orientation] == 6
        gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
        assert gps[ExifTags.GPS.GPSLatitude] == (0, 0, 0)
        assert gps[ExifTags.GPS.GPSLongitude] == (0, 0, 0)


def test_transparent_png(transparent_png: Path) -> None:
    """PNG에 투명 픽셀과 반투명 픽셀이 들어 있다."""
    with Image.open(transparent_png) as image:
        assert image.format == "PNG"
        assert image.mode == "RGBA"
        assert image.getpixel((0, 0))[3] == 0
        assert image.getpixel((20, 20))[3] == 128


def test_screenshot_png(screenshot_png: Path) -> None:
    """화면 샘플의 패널과 배경 색이 다르다."""
    with Image.open(screenshot_png) as image:
        assert image.format == "PNG"
        assert image.size == (640, 400)
        assert image.getpixel((0, 0)) != image.getpixel((639, 399))


def test_small_jpeg(small_jpeg: Path) -> None:
    """작은 JPEG의 크기는 800×600이다."""
    with Image.open(small_jpeg) as image:
        assert image.format == "JPEG"
        assert image.size == (800, 600)


def test_corrupt_jpeg(corrupt_jpeg: Path) -> None:
    """앞부분만 남은 JPEG를 디코딩하면 오류가 난다."""
    with pytest.raises(OSError), Image.open(corrupt_jpeg) as image:
        image.load()


def test_korean_path_jpeg(korean_path_jpeg: Path) -> None:
    """한글과 공백이 들어간 경로에서도 JPEG를 읽을 수 있다."""
    assert korean_path_jpeg.parent.name == "사진 폴더"
    assert korean_path_jpeg.name == "작은 사진.jpg"
    with Image.open(korean_path_jpeg) as image:
        image.load()
        assert image.format == "JPEG"


def test_heic_image(heic_image: Path) -> None:
    """생성한 HEIC 이미지를 다시 디코딩할 수 있다."""
    image = pillow_heif.open_heif(heic_image.read_bytes()).to_pillow()
    assert image.size == (96, 64)
