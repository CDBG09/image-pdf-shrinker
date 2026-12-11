"""휴대용 또는 설치된 CLI 실행 파일로 세 이미지 포맷을 검증한다."""

import argparse
import os
import subprocess
import sys
from collections.abc import Sequence
from io import BytesIO
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

import pillow_heif
from PIL import Image, features


def _create_samples(folder: Path) -> list[Path]:
    """12MP 미만의 가상 JPEG, PNG, HEIC 이미지 세 장을 만든다."""
    if not pillow_heif.libheif_info()["HEIF"]:
        raise RuntimeError("스모크 테스트 이미지를 만들 HEIC 인코더가 필요합니다.")

    size = (768, 512)
    random = Random(4)
    image = Image.frombytes("RGB", size, random.randbytes(size[0] * size[1] * 3))
    paths = [folder / "가상 JPEG.jpg", folder / "가상 PNG.png", folder / "가상 HEIC.heic"]
    image.save(paths[0], quality=95)
    image.save(paths[1])
    with BytesIO() as encoded:
        pillow_heif.from_pillow(image).save(encoded, quality=90)
        paths[2].write_bytes(encoded.getbuffer())
    return paths


def verify(cli: Path, work_root: Path | None = None) -> None:
    """동결된 CLI가 가상 원본 세 장을 보존하고 AVIF로 출력하는지 검사한다."""
    cli = cli.resolve()
    if not cli.is_file():
        raise RuntimeError("빌드된 CLI 실행 파일을 찾지 못했습니다.")
    if not features.check("avif"):
        raise RuntimeError("AVIF 결과를 확인할 수 있는 빌드 환경이 필요합니다.")

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    for key in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        env.pop(key, None)
    system_root = Path(os.environ["SystemRoot"])
    env["PATH"] = os.pathsep.join((str(system_root / "System32"), str(system_root)))
    with TemporaryDirectory(dir=work_root, prefix="image-shrinker-smoke-") as temporary:
        folder = Path(temporary) / "가상 사진 폴더"
        folder.mkdir()
        inputs = _create_samples(folder)
        originals = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in inputs}
        completed = subprocess.run(
            [str(cli), str(folder), "--format", "avif", "--max-edge", "128", "--workers", "2"],
            cwd=temporary,
            env=env,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if completed.returncode:
            print(completed.stdout + completed.stderr, file=sys.stderr, end="")
            raise RuntimeError(f"CLI 스모크 테스트 실패 (종료 코드 {completed.returncode}).")

        output_folder = folder / "compressed"
        expected = {output_folder / path.with_suffix(".avif").name for path in inputs}
        if not output_folder.is_dir() or set(output_folder.iterdir()) != expected:
            raise RuntimeError("AVIF 결과 파일 3장을 확인하지 못했습니다.")
        for output in expected:
            with Image.open(output) as image:
                image.load()
                if image.format != "AVIF" or image.size != (128, 85):
                    raise RuntimeError("압축 결과의 이미지 포맷 또는 해상도가 다릅니다.")
        if any(
            (path.read_bytes(), path.stat().st_mtime_ns) != original
            for path, original in originals.items()
        ):
            raise RuntimeError("스모크 테스트의 가상 원본이 변경되었습니다.")
    print("가상 JPEG·PNG·HEIC 3장 압축, AVIF 결과 열기 및 원본 보존 확인.")


def main(argv: Sequence[str] | None = None) -> int:
    """실행 파일 경로를 받아 패키징 스모크 테스트를 실행한다."""
    parser = argparse.ArgumentParser(description="Windows CLI 빌드의 이미지 압축을 확인합니다.")
    parser.add_argument("cli", metavar="실행파일", type=Path)
    parser.add_argument("--work-root", type=Path, metavar="임시작업폴더")
    args = parser.parse_args(argv)
    try:
        verify(args.cli, args.work_root)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
        message = (
            str(error)
            if isinstance(error, RuntimeError)
            else "스모크 테스트를 실행하지 못했습니다."
        )
        parser.exit(1, f"{message}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
