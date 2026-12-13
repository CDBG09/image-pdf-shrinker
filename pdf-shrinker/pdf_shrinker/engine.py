"""페이지 구조를 유지하며 로컬 PDF를 압축한다."""

import os
import re
from base64 import a85decode
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from math import ceil, hypot
from pathlib import Path
from secrets import token_hex, token_urlsafe

import pikepdf
from pikepdf import Name
from PIL import Image


@dataclass(frozen=True, slots=True)
class Preset:
    """PDF 속 이미지에 적용할 설정.

    expected는 화면에 그대로 보여 줄 예상 축소 비율, description은 목록 항목 툴팁용 설명.
    """

    label: str
    expected: str
    description: str
    quality: int | None = None
    target_dpi: int | None = None


PRESETS = (
    Preset(
        "원본 화질",
        "예상 축소 약 0~10%",
        "화질은 그대로 두고 PDF 내부 데이터만 정리합니다.",
    ),
    Preset(
        "균형",
        "예상 축소 약 20~50% (사진이 많은 문서 기준)",
        "사진 화질을 눈에 띄지 않게 낮춥니다.",
        78,
    ),
    Preset(
        "최대 압축",
        "예상 축소 약 50~80% (사진이 많은 문서 기준)",
        "사진을 화면·인쇄용 해상도(150dpi)로 줄여 조금 흐려질 수 있습니다.",
        62,
        150,
    ),
)

# 다시 인코딩한 JPEG가 원래보다 이 비율 이하일 때만 교체한다. 손실 재압축은 화질을 깎으므로
# 절감 폭이 작으면 원본 데이터를 유지한다.
MIN_JPEG_RATIO = 0.9

# Flate 이미지는 원래 데이터가 무압축 픽셀의 이 비율 이상일 때만(사진처럼 잘 압축되지 않을 때)
# JPEG 변환을 시도하고, JPEG가 원래의 이 비율 이하일 때만 바꾼다. 글자·도표 같은 그림은
# Flate로 잘 줄어들므로 대상이 되지 않아 번짐이 생기지 않는다.
MIN_FLATE_PHOTO_RATIO = 0.3
MAX_FLATE_TO_JPEG_RATIO = 0.5

# 결과가 원본보다 이 비율 이상 작아질 때만 저장한다. 거의 같은 크기의 사본을 만들지 않는다.
MIN_SAVING_RATIO = 0.01

# 표시 크기 계산에 쓰는 PDF 행렬 (a, b, c, d, e, f).
Matrix = tuple[float, float, float, float, float, float]
_IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
# 이전 결과가 그 뒤로 바뀌지 않았는지 확인하는 (크기, 수정 시각 ns).
FileStamp = tuple[int, int]
_MAX_FORM_DEPTH = 12


@dataclass(frozen=True, slots=True)
class Result:
    """한 파일의 압축 결과와 화면에 표시할 상태."""

    message: str
    input_bytes: int = 0
    output_bytes: int | None = None
    output: Path | None = None
    stamp: FileStamp | None = None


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


_BLOCKING_KEYS = ("/Mask", "/SMask", "/SMaskInData", "/ImageMask", "/Decode", "/Alternates")


def _mask_images(pdf: pikepdf.Pdf) -> set[tuple[int, int]]:
    """다른 이미지의 /SMask·/Mask로 쓰이는 이미지 객체 번호를 모은다.

    마스크는 투명도와 경계를 정하므로 JPEG로 바꾸면 반투명 영역과 가장자리가 번진다.
    """
    masks: set[tuple[int, int]] = set()
    for obj in pdf.objects:
        if not isinstance(obj, pikepdf.Stream) or obj.get("/Subtype") != Name.Image:
            continue
        for key in ("/SMask", "/Mask"):
            mask = obj.get(key)
            if isinstance(mask, pikepdf.Stream):
                masks.add(mask.objgen)
    return masks


def _color_mode(colorspace: object) -> str | None:
    """PDF 색 공간을 Pillow 모드로 바꾼다. 다시 인코딩할 수 없는 색 공간이면 None."""
    if colorspace == Name.DeviceRGB:
        return "RGB"
    if colorspace == Name.DeviceGray:
        return "L"
    if (
        isinstance(colorspace, pikepdf.Array)
        and len(colorspace) == 2
        and colorspace[0] == Name.ICCBased
        and isinstance(colorspace[1], pikepdf.Stream)
    ):
        # ICC 프로필 자체는 /ColorSpace에 그대로 남기고 픽셀만 다시 인코딩한다.
        return {1: "L", 3: "RGB"}.get(colorspace[1].get("/N"))
    return None


def _filters(obj: pikepdf.Stream) -> list[object]:
    """스트림의 필터 목록."""
    value = obj.get("/Filter")
    if isinstance(value, pikepdf.Array):
        return list(value)
    return [] if value is None else [value]


def _recompress_image(
    obj: pikepdf.Object, preset: Preset, shown_inches: tuple[float, float] | None = None
) -> None:
    """단순한 구성의 8비트 RGB·그레이스케일 이미지를 JPEG로 다시 인코딩한다.

    - JPEG(DCT): 10% 이상 줄 때만 교체한다.
    - Flate: 잘 압축되지 않는 사진 같은 이미지만, JPEG로 절반 이하가 될 때 바꾼다.
    shown_inches가 있으면 preset.target_dpi에 맞춰 해상도를 낮춘다. 없으면 크기를 유지한다.
    """
    if not isinstance(obj, pikepdf.Stream) or obj.get("/Subtype") != Name.Image:
        return
    if obj.get("/BitsPerComponent") != 8 or any(key in obj for key in _BLOCKING_KEYS):
        return
    mode = _color_mode(obj.get("/ColorSpace"))
    size = (obj.get("/Width"), obj.get("/Height"))
    if mode is None or not all(isinstance(value, int) and value > 0 for value in size):
        return

    try:
        length = int(obj.get("/Length", 0))
        filters = _filters(obj)
        if filters in ([Name.DCTDecode], [Name.ASCII85Decode, Name.DCTDecode]):
            if "/DecodeParms" in obj:
                return
            data = obj.read_raw_bytes()
            if filters[0] == Name.ASCII85Decode:
                # PDF의 ASCII85는 끝 표시(~>)만 있고 시작 표시(<~)가 없다.
                data = a85decode(data.strip().removesuffix(b"~>"))
            source = Image.open(BytesIO(data), formats=["JPEG"])
            limit = length * MIN_JPEG_RATIO
        elif filters == [Name.FlateDecode]:
            pixels = obj.read_bytes()
            channels = 3 if mode == "RGB" else 1
            if len(pixels) != size[0] * size[1] * channels:
                return
            if length < len(pixels) * MIN_FLATE_PHOTO_RATIO:
                return
            source = Image.frombytes(mode, size, pixels)
            limit = length * MAX_FLATE_TO_JPEG_RATIO
        else:
            return
        with source, BytesIO() as output:
            if source.mode != mode or source.size != size:
                return
            image = source
            if preset.target_dpi is not None and shown_inches is not None:
                target = _target_size(source.size, shown_inches, preset.target_dpi)
                if target is not None:
                    image = source.resize(target, Image.Resampling.LANCZOS)
            # EXIF는 PDF에서 쓰이지 않고 위치 정보가 남을 수 있어 넣지 않는다.
            image.save(
                output,
                format="JPEG",
                quality=preset.quality,
                optimize=True,
                icc_profile=source.info.get("icc_profile"),
            )
            encoded = output.getvalue()
            width, height = image.size
    except (OSError, ValueError, TypeError, pikepdf.PikepdfError, Image.DecompressionBombError):
        return

    if len(encoded) <= limit:
        obj.write(encoded, filter=Name.DCTDecode)
        if "/DecodeParms" in obj:
            del obj["/DecodeParms"]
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


class Cancelled(Exception):
    """사용자가 처리 중인 파일의 압축을 중지했다."""


def _report(progress: Callable[[int], None] | None, percent: float) -> None:
    """진행률(0~100)을 알린다."""
    if progress is not None:
        progress(max(0, min(100, int(percent))))


def _check(cancelled: Callable[[], bool] | None) -> None:
    """중지 요청이 있으면 Cancelled를 일으킨다."""
    if cancelled is not None and cancelled():
        raise Cancelled


def _stamp(path: Path) -> FileStamp:
    """파일의 크기와 수정 시각."""
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns


def _can_replace(
    replace: Path | None, stamp: FileStamp | None, source: Path, directory: Path
) -> bool:
    """이전 결과를 덮어써도 되는지 본다.

    저장 위치가 같고, 원본과 다른 파일이며, 저장한 뒤 바뀌지 않았을 때만 허용한다.
    확인할 수 없으면 덮어쓰지 않는다.
    """
    if replace is None or stamp is None or replace.parent != directory:
        return False
    try:
        return replace.is_file() and not replace.samefile(source) and _stamp(replace) == stamp
    except OSError:
        return False


def _create_temp(directory: Path) -> tuple[int, Path]:
    """저장 폴더에 임시 파일을 새로 만들어 (파일 기술자, 경로)를 돌려준다.

    tempfile은 Windows에서 쓰기 권한이 없을 때 생기는 PermissionError를 이름 충돌로 보고
    사실상 끝없이 다시 시도한다. 여기서는 이름 충돌만 다시 시도하고 권한 오류는 바로 올린다.
    """
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    for _ in range(100):
        path = directory / f".pdf-shrinker-{token_hex(8)}.tmp"
        try:
            return os.open(path, flags, 0o600), path
        except FileExistsError:
            continue
    raise FileExistsError(f"임시 파일 이름을 만들지 못했습니다: {directory}")


def _publish(
    temp_path: Path,
    source: Path,
    directory: Path,
    replace: Path | None,
    stamp: FileStamp | None = None,
) -> Path:
    """완성 파일을 비어 있는 이름(또는 바뀌지 않은 이전 결과 자리)으로 원자적으로 옮긴다."""
    if _can_replace(replace, stamp, source, directory):
        return temp_path.replace(replace)
    index = 1
    while True:
        suffix = "_압축" if index == 1 else f"_압축 ({index})"
        target = directory / f"{source.stem}{suffix}.pdf"
        try:
            return temp_path.rename(target)
        except FileExistsError:
            index += 1


def _open_pdf(source: Path) -> tuple[pikepdf.Pdf, bool]:
    """PDF를 연다. 교차 참조표가 어긋나 그냥 열리지 않으면 뷰어처럼 복구해서 연다.

    (열린 PDF, 복구했는지)를 돌려준다. 열기 암호가 있으면 PasswordError를 그대로 올린다.
    """
    try:
        return pikepdf.open(source, attempt_recovery=False), False
    except pikepdf.PasswordError:
        raise
    except pikepdf.PdfError:
        return pikepdf.open(source), True


def _may_have_lost_pages(source: Path, pages: int) -> bool:
    """복구로 연 PDF가 뒤가 잘렸거나 원래 선언한 쪽수보다 적으면 참.

    복구는 찾지 못한 페이지를 조용히 빼므로, 끝 표시(%%EOF)가 없거나 파일 안의 가장 큰
    /Count가 복구된 쪽수보다 크면 쪽이 빠졌을 수 있다고 보고 압축하지 않는다.
    """
    data = source.read_bytes()
    if b"%%EOF" not in data[-2048:]:
        return True
    counts = [int(value) for value in re.findall(rb"/Count\s+(\d+)", data)]
    return bool(counts) and max(counts) > pages


def _restrictions(pdf: pikepdf.Pdf) -> pikepdf.Encryption | None:
    """열기 암호 없이 권한 제한만 걸린 PDF에 결과에도 똑같이 걸 암호화 설정.

    원래 소유자 암호는 알 수 없으므로 아무도 모르는 임의의 소유자 암호를 새로 만든다.
    열기 암호는 원본처럼 비워 두고, 인쇄·복사·수정 등의 허용 범위는 원본 그대로 옮긴다.
    암호화되지 않은 PDF면 None.
    """
    if not pdf.is_encrypted:
        return None
    return pikepdf.Encryption(owner=token_urlsafe(32), user="", R=6, allow=pdf.allow)


def compress(
    source: Path,
    preset: Preset,
    *,
    output_dir: Path | None = None,
    replace: Path | None = None,
    replace_stamp: FileStamp | None = None,
    progress: Callable[[int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> Result:
    """용량이 줄어든 경우에만 새 PDF를 저장한다.

    output_dir가 없으면 원본 옆에 저장한다. replace는 이 프로그램이 앞서 만든 결과 파일,
    replace_stamp는 그때 돌려준 Result.stamp다. 같은 폴더에 있고 그 뒤로 바뀌지 않았으며
    원본이 아니면 번호를 늘리지 않고 그 파일을 새 결과로 바꾼다. 아니면 새 이름으로 저장한다.
    """
    input_bytes = 0
    temp_path = None
    directory = output_dir if output_dir is not None else source.parent
    phase = "read"
    try:
        input_bytes = source.stat().st_size
        _report(progress, 0)
        pdf, recovered = _open_pdf(source)
        with pdf:
            # 열기 암호가 있는 PDF는 위 open에서 PasswordError로 걸러진다. 여기까지 온 암호화
            # PDF는 권한 제한만 있는 경우이므로 압축하고 같은 제한을 다시 건다.
            encryption = _restrictions(pdf)
            allow = pdf.allow
            if _has_signature(pdf):
                return Result("전자서명 포함", input_bytes)
            pages = len(pdf.pages)
            if recovered and _may_have_lost_pages(source, pages):
                return Result("PDF 처리 실패", input_bytes)
            if pages == 0:
                return Result("페이지 없음", input_bytes)
            pdfa_part = str(pdf.open_metadata().get("pdfaid:part") or "")
            _report(progress, 5)
            if preset.quality is not None and not pdfa_part:
                shown: dict[tuple[int, int], tuple[float, float]] = {}
                if preset.target_dpi is not None:
                    try:
                        shown, unsafe = _display_sizes(pdf)
                    except (pikepdf.PikepdfError, TypeError, ValueError, RecursionError):
                        shown, unsafe = {}, set()
                    for key in unsafe:
                        shown.pop(key, None)
                masks = _mask_images(pdf)
                objects = list(pdf.objects)
                for index, obj in enumerate(objects):
                    _check(cancelled)
                    # 정수 같은 간접 객체도 섞여 있으므로 스트림만 다룬다.
                    if isinstance(obj, pikepdf.Stream) and obj.objgen not in masks:
                        _recompress_image(obj, preset, shown.get(obj.objgen))
                    _report(progress, 10 + 70 * (index + 1) / len(objects))
            _check(cancelled)
            pdf.remove_unreferenced_resources()
            phase = "write"
            descriptor, temp_path = _create_temp(directory)
            with os.fdopen(descriptor, "wb") as temporary:
                # PDF/A-1(PDF 1.4)은 객체 스트림을 허용하지 않는다.
                streams = (
                    pikepdf.ObjectStreamMode.preserve
                    if pdfa_part == "1"
                    else pikepdf.ObjectStreamMode.generate
                )
                pdf.save(
                    temporary,
                    recompress_flate=True,
                    fix_metadata_version=False,
                    object_stream_mode=streams,
                    encryption=encryption if encryption is not None else False,
                    progress=lambda percent: _report(progress, 80 + percent * 0.15),
                )

        _check(cancelled)
        output_bytes = temp_path.stat().st_size
        if output_bytes > input_bytes * (1 - MIN_SAVING_RATIO):
            return Result("줄어든 용량 없음", input_bytes)
        with pikepdf.open(temp_path, attempt_recovery=False) as output:
            if len(output.pages) != pages:
                return Result("결과 페이지 확인 실패", input_bytes)
            if encryption is not None and (not output.is_encrypted or output.allow != allow):
                return Result("결과 권한 확인 실패", input_bytes)
        published = _publish(temp_path, source, directory, replace, replace_stamp)
        try:
            stamp: FileStamp | None = _stamp(published)
        except OSError:
            stamp = None
        _report(progress, 100)
        return Result("완료", input_bytes, output_bytes, published, stamp)
    except Cancelled:
        return Result("중지됨", input_bytes)
    except pikepdf.PasswordError:
        return Result("열기 암호 있음", input_bytes)
    except pikepdf.PikepdfError:
        return Result("PDF 처리 실패", input_bytes)
    except FileNotFoundError:
        if phase == "read":
            return Result("파일을 찾을 수 없음", input_bytes)
        return Result("저장 폴더를 찾을 수 없음", input_bytes)
    except PermissionError:
        if phase == "read":
            return Result("파일을 열 수 없음 (사용 중이거나 권한 없음)", input_bytes)
        return Result("저장 폴더에 쓸 수 없음 (권한 확인)", input_bytes)
    except OSError:
        if phase == "read":
            return Result("파일 읽기 실패", input_bytes)
        return Result("저장 실패 (디스크 공간·경로 확인)", input_bytes)
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
