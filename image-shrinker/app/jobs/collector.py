"""파일과 폴더 선택에서 압축 작업을 수집한다."""

from collections.abc import Iterable, Iterator
from pathlib import Path

from app.engine.encoder import FORMAT_EXTENSIONS, resolve_format
from app.engine.models import CompressOptions, Job
from app.engine.writer import plan_output_path

INPUT_FORMATS = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
    ".heic": "HEIF",
    ".heif": "HEIF",
    ".bmp": "BMP",
}


def _inside_output_folder(path: Path) -> bool:
    """경로가 예약된 `compressed` 폴더 안에 있는지 확인한다."""
    return any(part.casefold() == "compressed" for part in path.parts)


def iter_folder_files(folder: Path, recursive: bool) -> Iterator[Path]:
    """하위 결과 폴더와 정션을 건너뛰며 일반 파일을 찾는다."""
    if _inside_output_folder(folder.resolve()):
        return
    for directory, children, filenames in folder.walk():
        children[:] = (
            sorted(
                name
                for name in children
                if name.casefold() != "compressed" and not (directory / name).is_junction()
            )
            if recursive
            else []
        )
        for name in sorted(filenames):
            path = directory / name
            if path.is_file():
                yield path


def collect_jobs(
    inputs: Iterable[Path],
    options: CompressOptions,
    *,
    recursive: bool = False,
    output_root: Path | None = None,
) -> list[Job]:
    """중복 없이 작업을 만들고 폴더 선택의 하위 경로를 저장 경로에 유지한다."""
    jobs: dict[Path, Job] = {}
    for source in inputs:
        directory = source.is_dir()
        paths = iter_folder_files(source, recursive) if directory else (source,)
        for path in paths:
            source_format = INPUT_FORMATS.get(path.suffix.lower())
            if source_format is None:
                continue
            canonical = path.resolve()
            if canonical in jobs or _inside_output_folder(canonical.parent):
                continue

            folder = output_root
            if directory:
                root = output_root if output_root is not None else source / "compressed"
                folder = root / path.relative_to(source).parent

            fmt = resolve_format(source_format, options.output_format)
            extensions = FORMAT_EXTENSIONS[fmt]
            extension = path.suffix if path.suffix.lower() in extensions else extensions[0]
            output = plan_output_path(path, options.save_mode, extension, folder)
            jobs[canonical] = Job(path, output, options)
    return list(jobs.values())
