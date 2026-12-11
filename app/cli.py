"""명령줄에서 파일과 폴더를 순차 압축한다."""

import argparse
import sys
from collections.abc import Iterator, Sequence
from dataclasses import replace
from pathlib import Path

from app.jobs import PRESETS, compress_file, register_image_formats

PRESET_NAMES = {"balanced": "균형", "high": "고화질", "max": "최대 압축"}


class KoreanArgumentParser(argparse.ArgumentParser):
    """사용법과 잘못된 옵션 안내를 한국어로 표시한다."""

    def format_help(self) -> str:
        """한국어 제목을 붙인 도움말을 반환한다."""
        return super().format_help().replace("usage:", "사용법:", 1)

    def format_usage(self) -> str:
        """한국어 제목을 붙인 사용법을 반환한다."""
        return super().format_usage().replace("usage:", "사용법:", 1)

    def error(self, message: str) -> None:
        """사용자가 입력한 값을 반복하지 않고 오류를 알린다."""
        self.print_usage(sys.stderr)
        self.exit(2, "명령줄 입력이 올바르지 않습니다. --help로 사용법을 확인하세요.\n")


def _make_parser() -> KoreanArgumentParser:
    """지원하는 압축 옵션을 정의한다."""
    parser = KoreanArgumentParser(
        prog="python -m app.cli", description="사진 용량을 줄입니다.", add_help=False
    )
    group = parser.add_argument_group("입력 및 옵션")
    group.add_argument("inputs", nargs="+", type=Path, metavar="경로", help="파일 또는 폴더")
    group.add_argument("-h", "--help", action="help", help="도움말을 표시합니다.")
    group.add_argument("--preset", choices=PRESET_NAMES, default="balanced", help="압축 프리셋")
    group.add_argument("--quality", type=int, metavar="N", help="압축 품질 (1~100)")
    group.add_argument("--max-edge", type=int, metavar="PX", help="긴 변의 최대 픽셀 수")
    group.add_argument(
        "--format",
        choices=("keep", "jpeg", "webp", "avif", "png"),
        default="keep",
        help="출력 포맷",
    )
    group.add_argument(
        "--metadata",
        choices=("strip_all", "strip_gps", "keep"),
        default="strip_all",
        help="메타데이터 처리 방식",
    )
    group.add_argument(
        "--save", choices=("folder", "suffix", "overwrite"), default="folder", help="저장 방식"
    )
    group.add_argument(
        "--recursive", action="store_true", help="선택한 폴더의 하위 폴더도 처리합니다."
    )
    group.add_argument("--yes", action="store_true", help="덮어쓰기 확인을 생략합니다.")
    return parser


def iter_folder_files(folder: Path, recursive: bool) -> Iterator[Path]:
    """생성된 결과 폴더를 제외하고 입력 파일을 안정적인 순서로 찾는다."""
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


def _input_files(inputs: Sequence[Path], recursive: bool) -> dict[Path, tuple[Path, Path | None]]:
    """선택 폴더 기준의 저장 경로를 정하고 중복 입력을 한 번만 포함한다."""
    files = {}
    for source in inputs:
        if source.is_dir():
            for path in iter_folder_files(source, recursive):
                output_root = source / "compressed" / path.relative_to(source).parent
                files.setdefault(path.resolve(), (path, output_root))
        else:
            files.setdefault(source.resolve(), (source, None))
    return files


def _confirm_overwrite() -> bool:
    """덮어쓰기 확인에 동의했는지 확인한다."""
    try:
        answer = input("원본 파일을 덮어씁니다. 계속하시겠습니까? [예/아니요] ")
    except (EOFError, KeyboardInterrupt):
        return False
    return answer.strip().casefold() in {"예", "y", "yes"}


def _display_name(path: Path) -> str:
    """경로와 제어 문자를 빼고 파일 이름만 표시한다."""
    return "".join(character if character.isprintable() else "?" for character in path.name)


def main(argv: Sequence[str] | None = None) -> int:
    """명령줄 옵션을 적용하고 파일별 결과와 합계를 출력한다."""
    parser = _make_parser()
    args = parser.parse_args(argv)
    preset = PRESETS[PRESET_NAMES[args.preset]]
    try:
        options = replace(
            preset,
            quality=args.quality if args.quality is not None else preset.quality,
            max_long_edge=args.max_edge if args.max_edge is not None else preset.max_long_edge,
            output_format=args.format,
            metadata=args.metadata,
            save_mode=args.save,
        )
    except ValueError as error:
        parser.exit(2, f"{error}\n")

    files = _input_files(args.inputs, args.recursive)
    if not files:
        print("처리할 파일이 없습니다.", file=sys.stderr)
        return 1
    if args.save == "overwrite" and not args.yes and not _confirm_overwrite():
        print("덮어쓰기를 취소했습니다.")
        return 1

    register_image_formats()
    input_bytes = output_bytes = successes = failures = 0
    for path, output_root in files.values():
        result = compress_file(path, options, output_root)
        name = _display_name(path)
        if result.error:
            print(f"{name} | 실패 | {result.error}")
            failures += 1
            continue
        marker = ""
        if result.used_original:
            marker = " | 원본 유지" if args.save == "overwrite" else " | 원본 복사"
        print(
            f"{name} | {result.input_bytes / 1024:.2f} → {result.output_bytes / 1024:.2f} KB"
            f" ({result.ratio:.1%} 절감){marker}"
        )
        input_bytes += result.input_bytes
        output_bytes += result.output_bytes
        successes += 1

    ratio = (input_bytes - output_bytes) / input_bytes if input_bytes else 0
    print(
        f"합계 | 성공 {successes}개, 실패 {failures}개 | "
        f"{input_bytes / 1024:.2f} → {output_bytes / 1024:.2f} KB ({ratio:.1%} 절감)"
    )
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
