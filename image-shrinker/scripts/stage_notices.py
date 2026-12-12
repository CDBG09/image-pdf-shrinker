"""빌드 환경의 라이선스 고지와 버전을 배포 폴더에 복사한다."""

import argparse
import shutil
import sys
from collections.abc import Sequence
from importlib.metadata import distribution
from pathlib import Path
from platform import python_version

import pillow_heif
from PIL import features

_PACKAGES = ("PySide6-Essentials", "shiboken6", "Pillow", "pillow-heif", "PyInstaller")


def _copy_wheel_notices(package: str, destination: Path) -> str:
    """설치한 wheel의 라이선스 파일과 배포 버전을 보존한다."""
    installed = distribution(package)
    for entry in installed.files or ():
        if ".dist-info" not in entry.parts[0]:
            continue
        if "licenses" in entry.parts:
            relative = Path(*entry.parts[entry.parts.index("licenses") + 1 :])
        elif entry.name.upper().startswith(("LICENSE", "COPYING", "NOTICE")):
            relative = Path(entry.name)
        else:
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(installed.locate_file(entry), target)
    return installed.version


def stage_notices(bundle: Path, iscc: Path) -> None:
    """실행 파일과 함께 배포할 고지 및 설치 환경 정보를 준비한다."""
    root = Path(__file__).resolve().parents[1]
    shutil.copyfile(root / "THIRD_PARTY_NOTICES.md", bundle / "THIRD_PARTY_NOTICES.md")
    licenses = bundle / "licenses"
    licenses.mkdir(exist_ok=True)
    for source in (root / "packaging" / "licenses").glob("*.txt"):
        shutil.copyfile(source, licenses / source.name)

    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", licenses / "Python-LICENSE.txt")
    shutil.copyfile(iscc.with_name("license.txt"), licenses / "Inno-Setup-LICENSE.txt")

    versions = [f"Python: {python_version()}"]
    for package in _PACKAGES:
        version = _copy_wheel_notices(package, licenses / package)
        versions.append(f"{package}: {version}")
    version_data = pillow_heif.libheif_info()
    versions.append(f"libheif: {version_data['libheif']}")
    for kind in ("encoders", "decoders"):
        versions.extend(f"libheif {kind}: {codec}" for codec in version_data.get(kind, {}).values())
    for module in ("jpg", "avif", "webp", "jpg_2000", "libtiff", "zlib", "littlecms2"):
        if version := features.version(module):
            versions.append(f"Pillow {module}: {version}")
    (licenses / "BUNDLED_VERSIONS.txt").write_text("\n".join(versions) + "\n", encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    """지정한 배포 폴더에 고지 파일을 모은다."""
    parser = argparse.ArgumentParser(description="배포 폴더에 서드파티 고지를 추가합니다.")
    parser.add_argument("bundle", type=Path)
    parser.add_argument("iscc", type=Path)
    args = parser.parse_args(argv)
    stage_notices(args.bundle, args.iscc)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
