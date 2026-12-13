"""입력 이미지를 판별하고 디코딩한다."""

from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

import pillow_heif
from PIL import Image, UnidentifiedImageError

SUPPORTED_FORMATS = ("JPEG", "PNG", "WEBP", "AVIF", "BMP", "TIFF", "HEIF")
# Pillow는 이 값의 2배를 넘는 이미지를 압축 폭탄으로 보고 거부한다. 기본값(약 1.8억 화소)은
# 2억 화소 휴대폰 사진(16320x12240)까지 막으므로 4억 화소까지 허용한다.
MAX_IMAGE_PIXELS = 200_000_000
TOO_LARGE_MESSAGE = "이미지가 너무 큽니다 (4억 화소 초과)."
# 휴대폰·카메라 사진은 대표 이미지 뒤에 미리보기, 깊이, HDR 이미지를 함께 담는 경우가 많다.
# 이 포맷들은 애니메이션이 아니므로 대표(첫) 이미지만 압축한다.
PRIMARY_IMAGE_FORMATS = {"MPO": "JPEG", "HEIF": "HEIF"}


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


Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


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
                fmt = image.format or ""
                if fmt in PRIMARY_IMAGE_FORMATS:
                    fmt = PRIMARY_IMAGE_FORMATS[fmt]
                elif getattr(image, "is_animated", False):
                    raise UnsupportedImageError(
                        "움직이는 이미지나 여러 페이지(프레임) 이미지는 지원하지 않습니다."
                    )
                image.load()
                return LoadedImage(
                    image.copy(),
                    image.getexif(),
                    image.info.get("icc_profile"),
                    fmt,
                    input_bytes,
                )
        except Image.DecompressionBombError as error:
            raise UnsupportedImageError(TOO_LARGE_MESSAGE) from error
        except (
            EOFError,
            OSError,
            RuntimeError,
            SyntaxError,
            ValueError,
        ) as error:
            raise UnsupportedImageError("손상되었거나 지원하지 않는 이미지입니다.") from error
