"""명령줄에서 파일과 폴더를 일괄 압축한다."""

import argparse
import signal
import sys
from collections.abc import Sequence
from dataclasses import replace
from multiprocessing import freeze_support
from pathlib import Path
from threading import current_thread, main_thread
from types import FrameType

from app.jobs import PRESETS, Job, JobManager, Result, collect_jobs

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
    group.add_argument("--workers", type=int, metavar="N", help="동시에 사용할 작업 프로세스 수")
    group.add_argument("--yes", action="store_true", help="덮어쓰기 확인을 생략합니다.")
    return parser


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


def _job_line(job: Job, result: Result) -> str:
    """파일 하나의 최종 상태를 표시한다."""
    name = _display_name(job.input_path)
    if job.status == "skipped":
        return f"{name} | 건너뜀 | 취소됨"
    if result.error is not None:
        return f"{name} | 실패 | {result.error}"
    marker = ""
    if result.used_original:
        marker = " | 원본 유지" if job.options.save_mode == "overwrite" else " | 원본 복사"
    if result.warning:
        marker += " | 경고: " + " / ".join(result.warning.splitlines())
    return (
        f"{name} | {result.input_bytes / 1024:.2f} → {result.output_bytes / 1024:.2f} KB"
        f" ({result.ratio:.1%} 절감){marker}"
    )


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

    jobs = collect_jobs(args.inputs, options, recursive=args.recursive)
    if not jobs:
        print("처리할 파일이 없습니다.", file=sys.stderr)
        return 1
    if args.save == "overwrite" and not args.yes and not _confirm_overwrite():
        print("덮어쓰기를 취소했습니다.")
        return 1

    interactive = sys.stdout.isatty()
    progress = ""
    interrupted = False

    def request_cancel(signum: int, frame: FrameType | None) -> None:
        """신호 처리기에서는 취소 요청만 표시한다."""
        nonlocal interrupted
        interrupted = True

    def on_job_finished(job: Job, result: Result) -> None:
        """한 줄 진행률을 지운 뒤 완료된 파일을 표시한다."""
        if progress:
            print(f"\r{' ' * (len(progress) + 2)}\r", end="")
        print(_job_line(job, result))

    def on_progress(done: int, total: int) -> None:
        """터미널의 진행률 줄을 갱신하고 취소 요청을 전달한다."""
        nonlocal progress
        if interrupted:
            manager.cancel()
        if interactive or done == total:
            progress = f"진행 {done}/{total} ({done / total:.0%})"
            print(progress, end="" if done < total else "\n", flush=True)

    try:
        manager = JobManager(args.workers, on_progress=on_progress, on_job_finished=on_job_finished)
    except ValueError as error:
        parser.exit(2, f"{error}\n")

    previous_handler = None
    if current_thread() is main_thread():
        previous_handler = signal.signal(signal.SIGINT, request_cancel)
    try:
        summary = manager.run(jobs)
    finally:
        if previous_handler is not None:
            signal.signal(signal.SIGINT, previous_handler)

    print(
        f"합계 | 성공 {summary.done}개, 실패 {summary.failed}개, 건너뜀 {summary.skipped}개 | "
        f"{summary.input_bytes / 1024:.2f} → {summary.output_bytes / 1024:.2f} KB"
        f" ({summary.ratio:.1%} 절감)"
    )
    return 130 if interrupted else int(summary.failed > 0)


if __name__ == "__main__":
    freeze_support()
    raise SystemExit(main())
