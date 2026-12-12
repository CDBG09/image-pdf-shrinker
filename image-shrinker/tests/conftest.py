"""실제 사진 없이 임시 경로에 테스트용 이미지를 만든다."""

import os
from io import BytesIO
from pathlib import Path
from random import Random

import pillow_heif
import pytest
from PIL import ExifTags, Image, ImageDraw
from PIL.TiffImagePlugin import IFDRational

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def photo_jpeg(tmp_path: Path) -> Path:
    """색상 그라디언트와 고정 시드 노이즈로 12MP JPEG를 만든다."""
    size = (4000, 3000)
    gradient = Image.linear_gradient("L")
    red = gradient.resize(size)
    blue = gradient.transpose(Image.Transpose.ROTATE_90).resize(size)
    green = Image.blend(red, blue, 0.5)
    noise = Image.frombytes("L", size, Random(42).randbytes(size[0] * size[1]))
    image = Image.blend(Image.merge("RGB", (red, green, blue)), noise.convert("RGB"), 0.15)
    path = tmp_path / "photo.jpg"
    image.save(path, quality=95)
    return path


@pytest.fixture
def oriented_jpeg(tmp_path: Path) -> Path:
    """회전 태그와 가상의 GPS 위치가 들어간 비대칭 JPEG를 만든다."""
    image = Image.new("RGB", (120, 80), "blue")
    ImageDraw.Draw(image).rectangle((0, 0, 39, 29), fill="red")
    exif = image.getexif()
    exif[ExifTags.Base.Orientation] = 6
    exif[ExifTags.Base.Make] = "Sample Camera"
    exif[ExifTags.IFD.Exif] = {ExifTags.Base.DateTimeOriginal: "2000:01:01 00:00:00"}
    coordinates = (IFDRational(0), IFDRational(0), IFDRational(0))
    exif[ExifTags.IFD.GPSInfo] = {
        ExifTags.GPS.GPSLatitudeRef: "N",
        ExifTags.GPS.GPSLatitude: coordinates,
        ExifTags.GPS.GPSLongitudeRef: "E",
        ExifTags.GPS.GPSLongitude: coordinates,
    }
    path = tmp_path / "oriented.jpg"
    image.save(path, exif=exif)
    return path


@pytest.fixture
def transparent_png(tmp_path: Path) -> Path:
    """투명 배경 위에 반투명 도형을 그린 PNG를 만든다."""
    image = Image.new("RGBA", (96, 64))
    ImageDraw.Draw(image).rectangle((16, 16, 79, 47), fill=(80, 160, 240, 128))
    path = tmp_path / "transparent.png"
    image.save(path)
    return path


@pytest.fixture
def screenshot_png(tmp_path: Path) -> Path:
    """단색 패널과 텍스트를 배치한 화면 형태의 PNG를 만든다."""
    image = Image.new("RGB", (640, 400), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 639, 47), fill="#26344a")
    draw.rectangle((0, 48, 159, 399), fill="#e8ecf2")
    draw.rectangle((184, 72, 615, 175), fill="#f1f4f8")
    draw.text((200, 90), "Sample dashboard", fill="#26344a")
    path = tmp_path / "screenshot.png"
    image.save(path)
    return path


@pytest.fixture
def small_jpeg(tmp_path: Path) -> Path:
    """800×600 JPEG를 만든다."""
    path = tmp_path / "small.jpg"
    Image.new("RGB", (800, 600), "green").save(path)
    return path


@pytest.fixture
def corrupt_jpeg(tmp_path: Path, small_jpeg: Path) -> Path:
    """JPEG 헤더 일부만 있는 손상 파일을 만든다."""
    path = tmp_path / "corrupt.jpg"
    path.write_bytes(small_jpeg.read_bytes()[:32])
    return path


@pytest.fixture
def korean_path_jpeg(tmp_path: Path, small_jpeg: Path) -> Path:
    """한글과 공백을 포함한 경로에 JPEG를 복사한다."""
    folder = tmp_path / "사진 폴더"
    folder.mkdir()
    path = folder / "작은 사진.jpg"
    path.write_bytes(small_jpeg.read_bytes())
    return path


@pytest.fixture
def heic_image(tmp_path: Path) -> Path:
    """HEIF 쓰기 인코더가 있는 환경에서 작은 HEIC를 만든다."""
    if not pillow_heif.libheif_info()["HEIF"]:
        pytest.skip("현재 pillow-heif 빌드에는 HEIC 쓰기 인코더가 없습니다.")

    image = pillow_heif.from_pillow(Image.new("RGB", (96, 64), "orange"))
    encoded = BytesIO()
    image.save(encoded, quality=85)
    path = tmp_path / "sample.heic"
    path.write_bytes(encoded.getbuffer())
    return path
