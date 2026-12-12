# -*- mode: python ; coding: utf-8 -*-
"""Windows GUI와 콘솔 CLI의 PyInstaller 빌드를 정의한다."""

import argparse
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_delvewheel_libs_directory, collect_dynamic_libs

parser = argparse.ArgumentParser()
parser.add_argument("--onefile", action="store_true")
options = parser.parse_args()

root = Path(SPECPATH).resolve().parent
icon = root / "assets" / "icon.ico"
# 의존성 분석에서 다른 개발 도구의 DLL을 검색하지 않는다.
windows = Path(os.environ["SystemRoot"])
os.environ["PATH"] = os.pathsep.join(map(str, (Path(sys.executable).parent, windows / "System32", windows)))
hidden_imports = ["PIL.AvifImagePlugin", "PIL._avif", "pillow_heif.as_plugin", "_pillow_heif"]
datas, binaries = [], []
for package in ("PIL", "pillow_heif"):
    binaries.extend(collect_dynamic_libs(package))
    datas, binaries = collect_delvewheel_libs_directory(package, datas=datas, binaries=binaries)
if icon.is_file():
    datas.append((str(icon), "assets"))  # 창 제목줄 아이콘

# Qt의 Windows wheel은 OS가 제공하는 비버전 ICU DLL을 사용한다.
# PATH에서 같은 이름의 별도 ICU가 수집되면 Qt가 필요한 심볼을 찾지 못한다.
excluded_binaries = {"icu.dll", "icuin.dll", "icuuc.dll", "qt6virtualkeyboard.dll"}


def include_resource(item: tuple) -> bool:
    """Windows 기본 입력을 사용하는 앱에 불필요한 Qt 가상 키보드를 제외한다."""
    name = Path(item[0]).name.casefold()
    return name not in excluded_binaries and not name.startswith("qtvirtualkeyboard")


def build_executable(entry: str, name: str, *, console: bool) -> tuple:
    """GUI와 CLI가 각각 필요한 모듈을 포함한 실행 파일을 만든다."""
    analysis = Analysis(
        [str(root / "app" / entry)],
        pathex=[str(root)],
        binaries=binaries,
        datas=datas,
        hiddenimports=hidden_imports,
        excludes=["pytest", "pytestqt", "tkinter"],
    )
    analysis.binaries = [binary for binary in analysis.binaries if include_resource(binary)]
    analysis.datas = [data for data in analysis.datas if include_resource(data)]
    resources = (analysis.binaries, analysis.datas) if options.onefile else ()
    executable = EXE(
        PYZ(analysis.pure),
        analysis.scripts,
        *resources,
        exclude_binaries=not options.onefile,
        name=name,
        console=console,
        icon=str(icon) if icon.is_file() else None,
        upx=False,
    )
    return executable, analysis.binaries, analysis.datas


gui = build_executable("main.py", "image-shrinker", console=False)
cli = build_executable("cli.py", "image-shrinker-cli", console=True)
if not options.onefile:
    COLLECT(*gui, *cli, upx=False, name="image-shrinker")
