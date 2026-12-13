"""인코딩된 결과나 원본을 원자적으로 저장한다."""

import os
import secrets
from itertools import count
from pathlib import Path
from shutil import copyfileobj
from time import perf_counter

from app.engine.models import Job, Result, SaveMode


def plan_output_path(
    source: Path, save_mode: SaveMode, extension: str, output_root: Path | None = None
) -> Path:
    """저장 방식에 맞춰 충돌 검사 전의 출력 경로를 고른다."""
    if save_mode == "overwrite":
        return source
    if save_mode == "suffix":
        return source.with_name(f"{source.stem}_compressed{extension}")
    folder = output_root if output_root is not None else source.parent / "compressed"
    return folder / f"{source.stem}{extension}"


_TEMP_ATTEMPTS = 100


def create_temp_file(
    directory: Path, prefix: str = "tmp", suffix: str = ".tmp"
) -> tuple[int, Path]:
    """임시 파일을 새로 만들어 (파일 기술자, 경로)를 돌려준다.

    tempfile은 Windows에서 쓰기 권한이 없을 때 생기는 PermissionError를 이름 충돌로 보고
    사실상 끝없이 다시 시도한다. 여기서는 이름 충돌만 다시 시도하고 권한 오류는 바로 올린다.
    """
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    for _ in range(_TEMP_ATTEMPTS):
        path = directory / f"{prefix}{secrets.token_hex(8)}{suffix}"
        try:
            return os.open(path, flags, 0o600), path
        except FileExistsError:
            continue
    raise FileExistsError(f"임시 파일 이름을 만들지 못했습니다: {directory}")


def _publish_new_file(temporary: Path, destination: Path) -> Path:
    """원자적으로 공개하고 기존 이름과 충돌하면 다음 번호를 사용한다."""
    for index in count():
        candidate = (
            destination
            if index == 0
            else destination.with_name(f"{destination.stem} ({index}){destination.suffix}")
        )
        try:
            if os.name == "nt":
                temporary.rename(candidate)
            else:
                candidate.hardlink_to(temporary)
            return candidate
        except FileExistsError:
            continue


def write_result(data: bytes, job: Job) -> Result:
    """용량을 비교해 결과를 안전하게 쓰고 실제 저장 경로와 감소율을 돌려준다."""
    started = perf_counter()
    source = job.input_path
    input_bytes = source.stat().st_size
    use_source = len(data) >= input_bytes
    overwrite = job.options.save_mode == "overwrite"
    if overwrite and use_source:
        return Result(
            input_bytes,
            input_bytes,
            0.0,
            (perf_counter() - started) * 1000,
            output_path=source,
            used_original=True,
        )

    destination = source if overwrite else job.output_path
    if use_source:
        destination = destination.with_suffix(source.suffix)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        descriptor, temporary = create_temp_file(destination.parent)
        with os.fdopen(descriptor, "wb") as stream:
            if use_source:
                with source.open("rb") as original:
                    copyfileobj(original, stream)
            else:
                stream.write(data)
        if overwrite:
            os.replace(temporary, destination)
        else:
            destination = _publish_new_file(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

    output_bytes = input_bytes if use_source else len(data)
    ratio = (input_bytes - output_bytes) / input_bytes
    return Result(
        input_bytes,
        output_bytes,
        ratio,
        (perf_counter() - started) * 1000,
        output_path=destination,
        used_original=use_source,
    )
