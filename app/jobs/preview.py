"""파일 목록에 필요한 이미지 정보를 압축 작업과 별도로 읽는다."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from app.engine.reader import UnsupportedImageError, load_image
from app.engine.transform import apply_orientation, resize_long_edge


@dataclass(frozen=True)
class ImagePreview:
    """용량, 회전을 반영한 해상도와 작은 썸네일."""

    input_bytes: int | None = None
    dimensions: tuple[int, int] | None = None
    thumbnail: bytes | None = None


def load_preview(path: Path) -> ImagePreview:
    """지원 이미지의 목록 정보를 읽고 손상 파일이면 용량만 표시한다."""
    try:
        size = path.stat().st_size
    except OSError:
        return ImagePreview()

    try:
        loaded = load_image(path)
        image = apply_orientation(loaded.image)
        thumb = resize_long_edge(image, 96).convert("RGBA")
        thumb.info.clear()
        with BytesIO() as output:
            thumb.save(output, format="PNG")
            return ImagePreview(loaded.input_bytes, image.size, output.getvalue())
    except (UnsupportedImageError, OSError, ValueError):
        return ImagePreview(size)
