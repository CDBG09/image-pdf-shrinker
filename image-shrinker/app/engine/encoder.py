"""이미지를 메모리에서 출력 포맷으로 인코딩한다."""

from io import BytesIO

from PIL import Image, ImageCms

from app.engine.models import OutputFormat
from app.engine.transform import ImageMetadata

FORMAT_EXTENSIONS = {
    "JPEG": (".jpg", ".jpeg", ".jpe", ".jfif"),
    "PNG": (".png",),
    "WEBP": (".webp",),
    "AVIF": (".avif",),
    "BMP": (".bmp", ".dib"),
}


# 원본 유지를 골랐을 때 그대로 쓸 수 없거나 압축되지 않는 포맷을 바꿀 대상.
# HEIF는 쓰기를 지원하지 않고, BMP·TIFF는 PNG로 바꿔야 무손실로 용량이 준다.
KEEP_REPLACEMENTS = {"HEIF": "JPEG", "BMP": "PNG", "TIFF": "PNG"}


def resolve_format(source_format: str, requested: OutputFormat) -> str:
    """출력 포맷을 고르고 원본 유지 요청은 KEEP_REPLACEMENTS에 따라 바꾼다."""
    if requested != "keep":
        return requested.upper()
    return KEEP_REPLACEMENTS.get(source_format, source_format)


def _to_8bit(img: Image.Image) -> Image.Image:
    """16비트 회색조(I;16, I) 이미지를 밝기 비율을 유지한 8비트 회색조로 바꾼다.

    그냥 변환하면 255를 넘는 값이 모두 흰색으로 잘린다.
    """
    return img.convert("I").point(lambda value: value / 256).convert("L")


def _to_rgb(img: Image.Image, profile: bytes | None) -> tuple[Image.Image, bytes | None]:
    """회색조나 CMYK 프로파일이 있으면 색상을 sRGB로 변환한다."""
    if img.mode in {"CMYK", "L"} and profile:
        try:
            source = ImageCms.ImageCmsProfile(BytesIO(profile))
            target = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
            return ImageCms.profileToProfile(
                img, source, target, outputMode="RGB"
            ), target.tobytes()
        except (ImageCms.PyCMSError, OSError):
            return img.convert("RGB"), None
    return img.convert("RGB"), profile


def _jpeg_image(img: Image.Image, profile: bytes | None) -> tuple[Image.Image, bytes | None]:
    """JPEG가 지원하지 않는 투명 픽셀을 흰 배경에 합성한다."""
    if img.has_transparency_data:
        rgba, profile = _rgb_with_alpha(img, profile)
        white = Image.new("RGB", img.size, "white")
        white.paste(rgba, mask=rgba.getchannel("A"))
        return white, profile
    if img.mode in {"L", "RGB", "CMYK"}:
        return img, profile
    return _to_rgb(img, profile)


def _rgb_with_alpha(img: Image.Image, profile: bytes | None) -> tuple[Image.Image, bytes | None]:
    """RGB 계열로 변환하면서 알파 또는 투명색을 보존한다."""
    if not img.has_transparency_data:
        return _to_rgb(img, profile)

    rgba = img.convert("RGBA")
    if img.mode not in {"L", "LA"}:
        return rgba, profile

    rgb, profile = _to_rgb(img.convert("L"), profile)
    rgb.putalpha(rgba.getchannel("A"))
    return rgb, profile


def encode(img: Image.Image, fmt: str, quality: int, metadata: ImageMetadata) -> bytes:
    """포맷별 압축 설정과 지정된 EXIF, ICC를 적용한다."""
    fmt = fmt.upper()
    profile = metadata.icc_profile
    settings = {}
    if img.mode.startswith("I") and fmt != "PNG":
        img = _to_8bit(img)
    if fmt == "JPEG":
        img, profile = _jpeg_image(img, profile)
        settings.update(optimize=True, progressive=True, quality=quality)
    elif fmt == "PNG":
        if img.mode == "CMYK":
            img, profile = _to_rgb(img, profile)
        settings["optimize"] = True
    elif fmt in {"WEBP", "AVIF"}:
        if img.mode not in {"RGB", "RGBA"} or "transparency" in img.info:
            img, profile = _rgb_with_alpha(img, profile)
        settings["quality"] = quality
        if fmt == "WEBP":
            settings["method"] = 6
    elif fmt != "BMP":
        raise ValueError("지원하지 않는 출력 포맷입니다.")

    with BytesIO() as buffer:
        img.save(buffer, format=fmt, exif=metadata.exif or b"", icc_profile=profile, **settings)
        return buffer.getvalue()
