"""읽기, 변환, 인코딩, 저장을 한 파일의 압축 작업으로 묶는다."""

import logging
from dataclasses import replace
from pathlib import Path
from stat import S_ISREG
from time import perf_counter

from PIL import Image

from app.engine.encoder import FORMAT_EXTENSIONS, encode, resolve_format
from app.engine.models import CompressOptions, Job, Result
from app.engine.reader import UnsupportedImageError, load_image
from app.engine.transform import (
    ImageMetadata,
    apply_orientation,
    build_metadata,
    resize_long_edge,
)
from app.engine.writer import plan_output_path, write_result

_log = logging.getLogger(__name__)

LOSSY_FORMATS = frozenset({"JPEG", "WEBP", "AVIF"})
TARGET_QUALITY_RANGE = (1, 95)
MAX_QUALITY_STEPS = 7
MAX_SHRINK_STEPS = 3
SHRINK_FACTOR = 0.85
TARGET_WARNING = "목표 용량까지 줄이지 못해 가장 작게 압축한 결과를 저장했습니다."
# Windows의 긴 경로 설정이 꺼져 있으면 260자 이상 경로에 파일을 만들 수 없다.
MAX_PATH = 260
PATH_TOO_LONG = "저장 경로가 너무 깁니다. 더 짧은 폴더에 저장하세요."
# 다른 프로그램이 파일을 공유 없이 열어 둔 경우의 Windows 오류 번호.
ERROR_SHARING_VIOLATION = 32
FILE_IN_USE = "다른 프로그램에서 파일을 사용 중입니다. 그 프로그램을 닫고 다시 시도하세요."
METADATA_WARNING = (
    "용량이 줄지 않아 원본을 사용했습니다. 선택한 메타데이터 제거가 적용되지 않았습니다."
)


def _search_quality(
    image: Image.Image, fmt: str, metadata: ImageMetadata, target_bytes: int
) -> tuple[bytes | None, bytes]:
    """품질을 이진 탐색해 목표 이하인 가장 높은 품질 결과와 가장 작은 결과를 돌려준다."""
    low, high = TARGET_QUALITY_RANGE
    best: bytes | None = None
    smallest = b""
    for _ in range(MAX_QUALITY_STEPS):
        if low > high:
            break
        quality = (low + high) // 2
        data = encode(image, fmt, quality, metadata)
        if not smallest or len(data) < len(smallest):
            smallest = data
        if len(data) <= target_bytes:
            best = data
            low = quality + 1
        else:
            high = quality - 1
    return best, smallest


def encode_to_target(
    image: Image.Image,
    fmt: str,
    options: CompressOptions,
    metadata: ImageMetadata,
    target_bytes: int,
) -> tuple[bytes, bool]:
    """목표 용량 이하가 되도록 품질과 해상도를 줄이고 달성 여부를 함께 돌려준다.

    품질 1~95를 최대 7회 이진 탐색한다. 최저 품질로도 넘으면 긴 변을 15%씩 줄여
    최대 3회 다시 탐색하고, 끝내 넘으면 가장 작은 결과를 돌려준다.
    무손실 포맷(PNG, BMP)은 품질 대신 해상도만 줄인다.
    """
    edge = options.max_long_edge
    smallest = b""
    for step in range(MAX_SHRINK_STEPS + 1):
        resized = resize_long_edge(image, edge)
        if fmt in LOSSY_FORMATS:
            best, candidate = _search_quality(resized, fmt, metadata, target_bytes)
        else:
            candidate = encode(resized, fmt, options.quality, metadata)
            best = candidate if len(candidate) <= target_bytes else None
        if best is not None:
            return best, True
        if not smallest or len(candidate) < len(smallest):
            smallest = candidate
        longest = max(resized.size)
        if step == MAX_SHRINK_STEPS or longest <= 1:
            break
        edge = max(1, round(longest * SHRINK_FACTOR))
    return smallest, False


def _process(
    input_path: Path, options: CompressOptions, output_root: Path | None, write: bool
) -> Result:
    """한 파일을 압축하고, write가 거짓이면 저장하지 않고 예상 결과만 돌려준다."""
    started = perf_counter()
    input_bytes = 0
    output: Path | None = None
    try:
        stat = input_path.stat()
        if not S_ISREG(stat.st_mode):
            raise UnsupportedImageError("일반 파일만 처리할 수 있습니다.")
        input_bytes = stat.st_size
        loaded = load_image(input_path)
        input_bytes = loaded.input_bytes
        fmt = resolve_format(loaded.format, options.output_format)
        if options.save_mode == "overwrite" and fmt != loaded.format:
            raise UnsupportedImageError("포맷을 바꾸려면 별도 폴더 또는 접미사로 저장하세요.")

        image = apply_orientation(loaded.image)
        metadata = build_metadata(loaded.exif, options.metadata, loaded.icc_profile)
        target = options.target_bytes
        if target is None:
            resized = resize_long_edge(image, options.max_long_edge)
            data = encode(resized, fmt, options.quality, metadata)
        else:
            data, _ = encode_to_target(image, fmt, options, metadata, target)

        if write:
            extensions = FORMAT_EXTENSIONS[fmt]
            suffix = input_path.suffix
            extension = suffix if suffix.lower() in extensions else extensions[0]
            output = plan_output_path(input_path, options.save_mode, extension, output_root)
            result = write_result(data, Job(input_path, output, options))
        else:
            used_original = len(data) >= input_bytes
            output_bytes = input_bytes if used_original else len(data)
            ratio = (input_bytes - output_bytes) / input_bytes if input_bytes else 0.0
            result = Result(input_bytes, output_bytes, ratio, 0, used_original=used_original)
        warnings = []
        if target is not None and result.output_bytes > target:
            warnings.append(TARGET_WARNING)
        if result.used_original and options.metadata != "keep" and loaded.format != "BMP":
            # 원본 바이트를 그대로 쓰면 GPS·EXIF도 그대로 남는다. BMP에는 EXIF가 없다.
            warnings.append(METADATA_WARNING)
        if warnings:
            result.warning = "\n".join(warnings)
    except UnsupportedImageError as error:
        _log.info("건너뛴 파일: %s (%s)", input_path, error)
        result = Result(input_bytes, 0, 0.0, 0, error=str(error))
    except FileNotFoundError:
        _log.warning("경로 없음: %s", input_path, exc_info=True)
        message = "입력 파일이나 저장 경로를 찾을 수 없습니다."
        if output is not None and len(str(output)) >= MAX_PATH and input_path.exists():
            message = PATH_TOO_LONG
        result = Result(input_bytes, 0, 0.0, 0, error=message)
    except PermissionError as error:
        _log.warning("권한 오류: %s", input_path, exc_info=True)
        message = "파일을 읽거나 저장할 권한이 없습니다."
        if getattr(error, "winerror", None) == ERROR_SHARING_VIOLATION:
            message = FILE_IN_USE
        result = Result(input_bytes, 0, 0.0, 0, error=message)
    except Exception:  # noqa: BLE001 - 파일 단위 실패 격리 경계.
        _log.exception("압축 실패: %s", input_path)
        result = Result(input_bytes, 0, 0.0, 0, error="이미지를 처리하거나 저장하지 못했습니다.")
    result.elapsed_ms = (perf_counter() - started) * 1000
    return result


def compress_file(
    input_path: Path, options: CompressOptions, output_root: Path | None = None
) -> Result:
    """이미지를 압축하고 파일 단위의 성공 또는 오류를 반환한다.

    `options.target_bytes`가 있으면 목표 용량 모드로 압축한다.
    """
    return _process(input_path, options, output_root, write=True)


def compress_to_target(
    input_path: Path,
    options: CompressOptions,
    target_bytes: int,
    output_root: Path | None = None,
) -> Result:
    """결과가 target_bytes 이하가 되도록 품질과 해상도를 찾아 압축한다."""
    return compress_file(input_path, replace(options, target_bytes=target_bytes), output_root)


def estimate_file(input_path: Path, options: CompressOptions) -> Result:
    """파일을 쓰지 않고 메모리에서만 압축해 예상 결과 용량과 감소율을 돌려준다."""
    return _process(input_path, options, None, write=False)
