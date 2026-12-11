"""읽기, 변환, 인코딩, 저장을 한 파일의 압축 작업으로 묶는다."""

from pathlib import Path
from stat import S_ISREG
from time import perf_counter

from app.engine.encoder import FORMAT_EXTENSIONS, encode, resolve_format
from app.engine.models import CompressOptions, Job, Result
from app.engine.reader import UnsupportedImageError, load_image
from app.engine.transform import apply_orientation, build_metadata, resize_long_edge
from app.engine.writer import plan_output_path, write_result


def compress_file(
    input_path: Path, options: CompressOptions, output_root: Path | None = None
) -> Result:
    """이미지를 압축하고 파일 단위의 성공 또는 오류를 반환한다."""
    started = perf_counter()
    input_bytes = 0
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

        image = resize_long_edge(apply_orientation(loaded.image), options.max_long_edge)
        metadata = build_metadata(loaded.exif, options.metadata, loaded.icc_profile)
        data = encode(image, fmt, options.quality, metadata)
        extensions = FORMAT_EXTENSIONS[fmt]
        suffix = input_path.suffix
        extension = suffix if suffix.lower() in extensions else extensions[0]
        output = plan_output_path(input_path, options.save_mode, extension, output_root)
        result = write_result(data, Job(input_path, output, options))
    except UnsupportedImageError as error:
        result = Result(input_bytes, 0, 0.0, 0, error=str(error))
    except FileNotFoundError:
        result = Result(input_bytes, 0, 0.0, 0, error="입력 파일이나 저장 경로를 찾을 수 없습니다.")
    except PermissionError:
        result = Result(input_bytes, 0, 0.0, 0, error="파일을 읽거나 저장할 권한이 없습니다.")
    except Exception:  # noqa: BLE001 - 파일 단위 실패 격리 경계.
        result = Result(input_bytes, 0, 0.0, 0, error="이미지를 처리하거나 저장하지 못했습니다.")
    result.elapsed_ms = (perf_counter() - started) * 1000
    return result
