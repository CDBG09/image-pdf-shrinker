"""입력 이미지를 판별하고 디코딩한다."""

from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

import pillow_heif
from PIL import Image, UnidentifiedImageError

SUPPORTED_FORMATS = ("JPEG", "PNG", "WEBP", "AVIF", "BMP", "HEIF")


class UnsupportedImageError(Exception):
    """지원하지 않거나 디코딩할 수 없는 이미지."""


@dataclass
class LoadedImage:
    """열린 파일과 독립적인 픽셀 및 원본 이미지 정보."""

    image: Image.Image
    exif: Image.Exif
    icc_profile: bytes | None
    format: str
    input_bytes: int


def register_image_formats() -> None:
    """앱 시작 시 Pillow에 HEIF 읽기 플러그인을 등록한다."""
    pillow_heif.register_heif_opener()


def _open_image(source: BinaryIO) -> Image.Image:
    """Pillow로 형식을 판별하고, 초기화 없이 호출된 경우에도 HEIF를 연다."""
    Image.init()
    formats = tuple(fmt for fmt in SUPPORTED_FORMATS if fmt in Image.OPEN)
    try:
        return Image.open(source, formats=formats)
    except UnidentifiedImageError:
        source.seek(0)
        if not pillow_heif.is_supported(source):
            raise
        source.seek(0)
        heif = pillow_heif.open_heif(source)
        if len(heif) > 1:
            raise UnsupportedImageError("여러 프레임이 있는 이미지입니다.") from None
        width, height = heif.size
        if Image.MAX_IMAGE_PIXELS is not None and width * height > 2 * Image.MAX_IMAGE_PIXELS:
            raise Image.DecompressionBombError from None
        image = heif.to_pillow()
        image.format = "HEIF"
        return image


def load_image(path: Path) -> LoadedImage:
    """픽셀을 디코딩하고 EXIF, ICC 프로파일, 포맷과 크기를 보관한다."""
    with path.open("rb") as source:
        input_bytes = source.seek(0, 2)
        source.seek(0)
        try:
            with _open_image(source) as image:
                if getattr(image, "is_animated", False):
                    raise UnsupportedImageError("여러 프레임이 있는 이미지입니다.")
                image.load()
                return LoadedImage(
                    image.copy(),
                    image.getexif(),
                    image.info.get("icc_profile"),
                    image.format or "",
                    input_bytes,
                )
        except (
            Image.DecompressionBombError,
            EOFError,
            OSError,
            RuntimeError,
            SyntaxError,
            ValueError,
        ) as error:
            raise UnsupportedImageError("손상되었거나 지원하지 않는 이미지입니다.") from error
