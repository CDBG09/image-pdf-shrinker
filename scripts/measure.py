"""가상 샘플 폴더에서 압축 프리셋의 크기, 속도, 화질을 비교한다."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

from PIL import Image

from app.engine.reader import UnsupportedImageError, load_image
from app.engine.transform import apply_orientation, resize_long_edge
from app.jobs import PRESETS, JobManager, collect_jobs, compress_file, register_image_formats
from app.jobs.collector import iter_folder_files


def _window_ssim(left: bytes, right: bytes) -> float:
    """같은 크기의 회색조 영역에서 SSIM을 계산한다."""
    left_mean, right_mean = mean(left), mean(right)
    left_var = mean((value - left_mean) ** 2 for value in left)
    right_var = mean((value - right_mean) ** 2 for value in right)
    covariance = mean((a - left_mean) * (b - right_mean) for a, b in zip(left, right, strict=True))
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    return ((2 * left_mean * right_mean + c1) * (2 * covariance + c2)) / (
        (left_mean**2 + right_mean**2 + c1) * (left_var + right_var + c2)
    )


def _luminance(img: Image.Image) -> Image.Image:
    """알파 채널을 흰 배경에 합성하고 밝기를 얻는다."""
    if img.has_transparency_data:
        rgba = img.convert("RGBA")
        img = Image.new("RGB", rgba.size, "white")
        img.paste(rgba, mask=rgba.getchannel("A"))
    return img.convert("L")


def approximate_ssim(reference: Image.Image, result: Image.Image) -> float:
    """동일 크기의 최대 256px 밝기 이미지에서 8×8 구간별 SSIM을 평균한다."""
    left = resize_long_edge(_luminance(reference), 256)
    right = _luminance(result).resize(left.size, Image.Resampling.LANCZOS)
    scores = []
    for y in range(0, left.height, 8):
        for x in range(0, left.width, 8):
            box = (x, y, min(x + 8, left.width), min(y + 8, left.height))
            scores.append(_window_ssim(left.crop(box).tobytes(), right.crop(box).tobytes()))
    return mean(scores)


def _measure_batch(folder: Path, workers: int | None) -> int:
    """가상 이미지 100장의 균형 프리셋 일괄 처리 시간을 잰다."""
    try:
        manager = JobManager(workers)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2

    with TemporaryDirectory() as temporary:
        jobs = collect_jobs([folder], PRESETS["균형"], recursive=True, output_root=Path(temporary))[
            :100
        ]
        if len(jobs) < 100:
            print(
                f"일괄 측정에는 지원 이미지 100장이 필요합니다 ({len(jobs)}장 발견).",
                file=sys.stderr,
            )
            return 2
        summary = manager.run(jobs)

    print(f"균형 프리셋 | 프로세스 {min(manager.max_workers, summary.total)}개")
    print(
        f"{summary.total}장 | 완료 {summary.done}장 | 실패 {summary.failed}장 | "
        f"건너뜀 {summary.skipped}장 | 총 {summary.elapsed_ms / 1000:.2f}초 | "
        f"{summary.ratio:.1%} 절감"
    )
    return int(summary.done != 100)


def main(argv: Sequence[str] | None = None) -> int:
    """샘플을 프리셋별로 압축하고 평균 감소율, 시간과 SSIM을 출력한다."""
    parser = argparse.ArgumentParser(description="가상 샘플의 압축 프리셋을 비교합니다.")
    parser.add_argument("folder", type=Path, metavar="폴더", help="가상 이미지 샘플 폴더")
    parser.add_argument(
        "--batch", action="store_true", help="샘플 100장의 일괄 처리 시간을 측정합니다."
    )
    parser.add_argument("--workers", type=int, metavar="N", help="일괄 측정의 작업 프로세스 수")
    args = parser.parse_args(argv)
    if not args.folder.is_dir():
        parser.exit(2, "샘플 폴더를 찾을 수 없습니다.\n")
    if args.batch:
        return _measure_batch(args.folder, args.workers)
    if args.workers is not None:
        parser.exit(2, "--workers 옵션은 --batch와 함께 사용하세요.\n")

    register_image_formats()
    measurements = {name: [] for name in PRESETS}
    failures = dict.fromkeys(PRESETS, 0)
    skipped = 0
    with TemporaryDirectory() as temporary:
        for index, source in enumerate(iter_folder_files(args.folder, recursive=True)):
            try:
                reference = apply_orientation(load_image(source).image)
            except (UnsupportedImageError, OSError):
                skipped += 1
                continue
            for name, preset in PRESETS.items():
                result = compress_file(source, preset, Path(temporary) / name / str(index))
                if result.output_path is None:
                    failures[name] += 1
                    continue
                try:
                    output = apply_orientation(load_image(result.output_path).image)
                except (UnsupportedImageError, OSError):
                    failures[name] += 1
                    continue
                similarity = approximate_ssim(reference, output)
                measurements[name].append((result.ratio, result.elapsed_ms, similarity))

    print("프리셋 | 성공 | 실패 | 평균 감소율 | 평균 처리 시간 | 평균 SSIM (근사)")
    for name, rows in measurements.items():
        prefix = f"{name} | {len(rows)} | {failures[name]}"
        if not rows:
            print(f"{prefix} | — | — | —")
            continue
        ratios, times, similarities = zip(*rows, strict=True)
        print(f"{prefix} | {mean(ratios):.1%} | {mean(times):.1f} ms | {mean(similarities):.4f}")
    if skipped:
        print(f"읽을 수 없어 건너뛴 파일 {skipped}개")
    return int(any(failures.values()) or not all(measurements.values()))


if __name__ == "__main__":
    raise SystemExit(main())
