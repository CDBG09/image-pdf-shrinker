"""페이지 구조를 유지하며 로컬 PDF를 압축한다."""

from dataclasses import dataclass
from io import BytesIO
from math import ceil, hypot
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
    target_dpi: int | None = None


PRESETS = (
    Preset("원본 화질", "이미지 화질을 유지하면서 PDF 내부 데이터를 정리합니다."),
    Preset("균형", "PDF 속 JPEG를 기존 해상도에서 다시 압축합니다.", 78),
    Preset("최대 압축", "PDF 속 JPEG를 페이지에 표시되는 크기 기준 150dpi로 줄입니다.", 62, 150),
)

# 다시 인코딩한 JPEG가 원래보다 이 비율 이하일 때만 교체한다. 손실 재압축은 화질을 깎으므로
# 절감 폭이 작으면 원본 데이터를 유지한다.
MIN_JPEG_RATIO = 0.9

# 표시 크기 계산에 쓰는 PDF 행렬 (a, b, c, d, e, f).
Matrix = tuple[float, float, float, float, float, float]
_IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
_MAX_FORM_DEPTH = 12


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


def _multiply(first: Matrix, second: Matrix) -> Matrix:
    """PDF 규칙대로 first를 먼저 적용한 뒤 second를 적용하는 행렬을 만든다."""
    a, b, c, d, e, f = first
    p, q, r, s, t, u = second
    return (
        a * p + b * r,
        a * q + b * s,
        c * p + d * r,
        c * q + d * s,
        e * p + f * r + t,
        e * q + f * s + u,
    )


def _as_matrix(values: object) -> Matrix | None:
    """숫자 6개로 된 PDF 배열·피연산자를 행렬로 바꾼다. 형식이 다르면 None."""
    try:
        numbers = tuple(float(value) for value in values)  # type: ignore[attr-defined]
    except (TypeError, ValueError):
        return None
    return numbers if len(numbers) == 6 else None  # type: ignore[return-value]


def _inherited_resources(page: pikepdf.Dictionary) -> pikepdf.Dictionary | None:
    """페이지 또는 상위 페이지 트리에서 /Resources를 찾는다."""
    node: object = page
    for _ in range(64):
        if not isinstance(node, pikepdf.Dictionary):
            return None
        resources = node.get("/Resources")
        if isinstance(resources, pikepdf.Dictionary):
            return resources
        node = node.get("/Parent")
    return None


def _reachable_images(resources: object, found: set[tuple[int, int]], depth: int = 0) -> None:
    """리소스에서 도달할 수 있는 모든 이미지를 found에 모은다."""
    if depth > _MAX_FORM_DEPTH or not isinstance(resources, pikepdf.Dictionary):
        return
    for key in ("/XObject", "/Pattern"):
        group = resources.get(key)
        if not isinstance(group, pikepdf.Dictionary):
            continue
        for item in group.values():
            if not isinstance(item, pikepdf.Stream):
                continue
            if item.get("/Subtype") == Name.Image:
                found.add(item.objgen)
            else:
                _reachable_images(item.get("/Resources"), found, depth + 1)


def _walk_content(
    content: pikepdf.Page | pikepdf.Stream,
    resources: pikepdf.Dictionary | None,
    ctm: Matrix,
    user_unit: float,
    shown: dict[tuple[int, int], tuple[float, float]],
    unsafe: set[tuple[int, int]],
    chain: frozenset[tuple[int, int]] = frozenset(),
) -> None:
    """콘텐츠 스트림을 따라가며 이미지가 그려지는 최대 크기(인치)를 기록한다.

    해석할 수 없는 부분이 있으면 그 리소스의 이미지를 unsafe에 넣어 줄이지 않게 한다.
    """
    try:
        instructions = pikepdf.parse_content_stream(content)
    except pikepdf.PikepdfError:
        _reachable_images(resources, unsafe)
        return
    xobjects = resources.get("/XObject") if isinstance(resources, pikepdf.Dictionary) else None
    stack: list[Matrix] = []
    current = ctm
    for instruction in instructions:
        operator = str(instruction.operator)
        if operator == "q":
            stack.append(current)
        elif operator == "Q":
            if stack:
                current = stack.pop()
        elif operator == "cm":
            matrix = _as_matrix(instruction.operands)
            if matrix is None:
                _reachable_images(resources, unsafe)
                return
            current = _multiply(matrix, current)
        elif operator == "Do" and instruction.operands and isinstance(xobjects, pikepdf.Dictionary):
            item = xobjects.get(instruction.operands[0])
            if not isinstance(item, pikepdf.Stream):
                continue
            if item.get("/Subtype") == Name.Image:
                a, b, c, d, _, _ = current
                size = (hypot(a, b) * user_unit / 72, hypot(c, d) * user_unit / 72)
                old = shown.get(item.objgen, (0.0, 0.0))
                shown[item.objgen] = (max(old[0], size[0]), max(old[1], size[1]))
            elif item.get("/Subtype") == Name.Form:
                form_resources = item.get("/Resources")
                if not isinstance(form_resources, pikepdf.Dictionary):
                    # 오래된 PDF는 폼이 페이지 리소스를 그대로 쓴다.
                    form_resources = resources
                matrix = _as_matrix(item.get("/Matrix", _IDENTITY))
                if matrix is None or item.objgen in chain or len(chain) >= _MAX_FORM_DEPTH:
                    _reachable_images(form_resources, unsafe)
                    continue
                _walk_content(
                    item,
                    form_resources,
                    _multiply(matrix, current),
                    user_unit,
                    shown,
                    unsafe,
                    chain | {item.objgen},
                )


def _display_sizes(
    pdf: pikepdf.Pdf,
) -> tuple[dict[tuple[int, int], tuple[float, float]], set[tuple[int, int]]]:
    """이미지별 최대 표시 크기(인치)와 크기를 알 수 없어 줄이면 안 되는 이미지를 구한다."""
    shown: dict[tuple[int, int], tuple[float, float]] = {}
    unsafe: set[tuple[int, int]] = set()
    for page in pdf.pages:
        resources = _inherited_resources(page.obj)
        try:
            user_unit = float(page.obj.get("/UserUnit", 1))
        except (TypeError, ValueError):
            user_unit = 1.0
        _walk_content(page, resources, _IDENTITY, user_unit, shown, unsafe)
        # 주석 모양에 쓰인 이미지는 표시 크기를 따로 계산하지 않고 그대로 둔다.
        annots = page.obj.get("/Annots")
        if not isinstance(annots, pikepdf.Array):
            continue
        for annot in annots:
            appearance = annot.get("/AP") if isinstance(annot, pikepdf.Dictionary) else None
            if not isinstance(appearance, pikepdf.Dictionary):
                continue
            for state in appearance.values():
                streams = state.values() if isinstance(state, pikepdf.Dictionary) else [state]
                for stream in streams:
                    if isinstance(stream, pikepdf.Stream):
                        _reachable_images(stream.get("/Resources"), unsafe)
    return shown, unsafe


def _target_size(
    pixels: tuple[int, int], shown_inches: tuple[float, float], dpi: int
) -> tuple[int, int] | None:
    """표시 크기에서 dpi를 넘는 만큼만 줄인 픽셀 크기. 줄일 필요가 없으면 None."""
    width, height = pixels
    shown_width, shown_height = shown_inches
    scale = max(shown_width * dpi / width, shown_height * dpi / height)
    if scale >= 1:
        return None
    return max(1, ceil(width * scale)), max(1, ceil(height * scale))


def _recompress_jpeg(
    obj: pikepdf.Object, preset: Preset, shown_inches: tuple[float, float] | None = None
) -> None:
    """표준 색 공간과 단순한 구성을 가진 JPEG만 다시 인코딩한다.

    shown_inches가 있으면 preset.target_dpi에 맞춰 해상도를 낮춘다. 없으면 크기를 유지한다.
    """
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
                if preset.target_dpi is not None and shown_inches is not None:
                    target = _target_size(image.size, shown_inches, preset.target_dpi)
                    if target is not None:
                        image = image.resize(target, Image.Resampling.LANCZOS)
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

    if len(encoded) <= obj.get("/Length", 0) * MIN_JPEG_RATIO:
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
                shown: dict[tuple[int, int], tuple[float, float]] = {}
                if preset.target_dpi is not None:
                    try:
                        shown, unsafe = _display_sizes(pdf)
                    except (pikepdf.PikepdfError, TypeError, ValueError, RecursionError):
                        shown, unsafe = {}, set()
                    for key in unsafe:
                        shown.pop(key, None)
                for obj in pdf.objects:
                    _recompress_jpeg(obj, preset, shown.get(obj.objgen))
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
