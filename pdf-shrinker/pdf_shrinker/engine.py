"""페이지 구조를 유지하며 로컬 PDF를 압축한다."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

import pikepdf
from pikepdf import Name
from PIL import Image


@dataclass(frozen=True, slots=True)
class Preset:
    """PDF 속 JPEG에 적용할 설정."""

    label: str
    description: str
    quality: int | None = None
    max_long_edge: int | None = None


PRESETS = (
    Preset("원본 화질", "이미지 화질을 유지하면서 PDF 내부 데이터를 정리합니다."),
    Preset("균형", "PDF 속 JPEG를 기존 해상도에서 다시 압축합니다.", 78),
    Preset("최대 압축", "PDF 속 큰 JPEG의 긴 변을 최대 2,000px로 줄입니다.", 62, 2000),
)


@dataclass(frozen=True, slots=True)
class Result:
    """한 파일의 압축 결과와 화면에 표시할 상태."""

    message: str
    input_bytes: int = 0
    output_bytes: int | None = None
    output: Path | None = None


def _publish(temp_path: Path, source: Path) -> Path:
    """Windows에서 이름이 비어 있는 경로로 완성 파일을 원자적으로 옮긴다."""
    index = 1
    while True:
        suffix = "_압축" if index == 1 else f"_압축 ({index})"
        target = source.with_name(f"{source.stem}{suffix}.pdf")
        try:
            return temp_path.rename(target)
        except FileExistsError:
            index += 1


def _recompress_jpeg(obj: pikepdf.Object, preset: Preset) -> None:
    """표준 색 공간과 단순한 구성을 가진 JPEG만 다시 인코딩한다."""
    if not isinstance(obj, pikepdf.Stream) or obj.get("/Subtype") != Name.Image:
        return
    if obj.get("/BitsPerComponent") != 8:
        return
    colorspace = obj.get("/ColorSpace")
    original_size = (obj.get("/Width"), obj.get("/Height"))
    if colorspace not in (Name.DeviceRGB, Name.DeviceGray):
        return
    if any(
        key in obj
        for key in (
            "/Mask",
            "/SMask",
            "/SMaskInData",
            "/ImageMask",
            "/Decode",
            "/DecodeParms",
            "/Alternates",
        )
    ):
        return

    try:
        embedded = pikepdf.PdfImage(obj)
        if embedded.filters not in (["/DCTDecode"], ["/ASCII85Decode", "/DCTDecode"]):
            return
        with BytesIO() as raw:
            if embedded.extract_to(stream=raw) != ".jpg":
                return
            with Image.open(raw, formats=["JPEG"]) as image, BytesIO() as output:
                expected_mode = "RGB" if colorspace == Name.DeviceRGB else "L"
                if image.mode != expected_mode or image.size != original_size:
                    return
                edge = preset.max_long_edge
                if edge is not None:
                    image.thumbnail((edge, edge), Image.Resampling.LANCZOS)
                image.save(
                    output,
                    format="JPEG",
                    quality=preset.quality,
                    optimize=True,
                    icc_profile=image.info.get("icc_profile"),
                    exif=image.info.get("exif", b""),
                )
                encoded = output.getvalue()
                width, height = image.size
    except (OSError, ValueError, pikepdf.PikepdfError, Image.DecompressionBombError):
        return

    if len(encoded) < obj.get("/Length", 0):
        obj.write(encoded, filter=Name.DCTDecode)
        obj["/Width"] = width
        obj["/Height"] = height


def _has_signature(pdf: pikepdf.Pdf) -> bool:
    """재저장 시 유효성을 잃을 수 있는 서명과 타임스탬프를 찾는다."""
    return any(
        isinstance(obj, pikepdf.Dictionary)
        and (
            obj.get("/Type") in (Name.Sig, Name.DocTimeStamp)
            or ("/ByteRange" in obj and "/Contents" in obj)
            or (obj.get("/FT") == Name.Sig and obj.get("/V") is not None)
        )
        for obj in pdf.objects
    )


def compress(source: Path, preset: Preset) -> Result:
    """용량이 줄어든 경우에만 원본 옆에 새 PDF를 저장한다."""
    input_bytes = 0
    temp_path = None
    try:
        input_bytes = source.stat().st_size
        with pikepdf.open(source, attempt_recovery=False) as pdf:
            if pdf.is_encrypted:
                return Result("보호된 PDF", input_bytes)
            if _has_signature(pdf):
                return Result("전자서명 포함", input_bytes)
            pages = len(pdf.pages)
            if pages == 0:
                return Result("페이지 없음", input_bytes)
            if preset.quality is not None and not pdf.open_metadata().get("pdfaid:part"):
                for obj in pdf.objects:
                    _recompress_jpeg(obj, preset)
            with NamedTemporaryFile(
                dir=source.parent, prefix=".pdf-shrinker-", suffix=".tmp", delete=False
            ) as temporary:
                temp_path = Path(temporary.name)
                pdf.save(temporary, recompress_flate=True, fix_metadata_version=False)

        output_bytes = temp_path.stat().st_size
        if output_bytes >= input_bytes:
            return Result("줄어든 용량 없음", input_bytes)
        with pikepdf.open(temp_path, attempt_recovery=False) as output:
            if len(output.pages) != pages:
                return Result("결과 페이지 확인 실패", input_bytes)
        return Result("완료", input_bytes, output_bytes, _publish(temp_path, source))
    except pikepdf.PasswordError:
        return Result("보호된 PDF", input_bytes)
    except pikepdf.PikepdfError:
        return Result("PDF 처리 실패", input_bytes)
    except OSError:
        return Result("파일 읽기·저장 실패", input_bytes)
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
