"""회전, 해상도와 EXIF를 출력 옵션에 맞게 변환한다."""

from dataclasses import dataclass

from PIL import ExifTags, Image, ImageOps

from app.engine.models import MetadataMode


@dataclass(frozen=True)
class ImageMetadata:
    """인코더에 전달할 EXIF와 색상 프로파일."""

    exif: bytes | None = None
    icc_profile: bytes | None = None


def apply_orientation(img: Image.Image) -> Image.Image:
    """EXIF 회전 및 반전을 픽셀에 한 번 반영한다."""
    return ImageOps.exif_transpose(img)


def resize_long_edge(img: Image.Image, max_long_edge: int | None) -> Image.Image:
    """종횡비를 유지하면서 긴 변을 LANCZOS로 줄인다."""
    longest = max(img.size)
    if max_long_edge is None or longest <= max_long_edge:
        return img

    size = tuple(max(1, round(edge * max_long_edge / longest)) for edge in img.size)
    if img.mode in {"1", "L"} and "transparency" in img.info:
        alpha = img.convert("RGBA").getchannel("A")
        img = img.convert("L")
        img.putalpha(alpha)
    elif img.mode == "P" or "transparency" in img.info:
        img = img.convert("RGBA" if img.has_transparency_data else "RGB")
    elif img.mode == "1":
        img = img.convert("L")
    return img.resize(size, Image.Resampling.LANCZOS)


def build_metadata(
    exif: Image.Exif, policy: MetadataMode, icc_profile: bytes | None = None
) -> ImageMetadata:
    """원본 EXIF를 보존하고 출력용 복사본에 메타데이터 정책을 적용한다."""
    if policy == "strip_all" or not exif:
        return ImageMetadata(icc_profile=icc_profile)

    output = Image.Exif()
    output.load(exif.tobytes())
    if policy == "strip_gps":
        output.pop(ExifTags.IFD.GPSInfo, None)
    if ExifTags.Base.Orientation in output:
        output[ExifTags.Base.Orientation] = 1
    return ImageMetadata(output.tobytes() if output else None, icc_profile)
