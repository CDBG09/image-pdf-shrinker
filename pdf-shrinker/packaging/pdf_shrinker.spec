"""Windows용 단일 실행 파일을 빌드한다."""

import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_delvewheel_libs_directory

root = Path(SPECPATH).resolve().parent
windows = Path(os.environ["SystemRoot"])
os.environ["PATH"] = os.pathsep.join(map(str, (Path(sys.executable).parent, windows / "System32", windows)))
datas, binaries = collect_delvewheel_libs_directory("pikepdf")
icon = root / "pdf_shrinker" / "assets" / "app.ico"
datas = [*datas, (str(icon), "pdf_shrinker/assets")]
analysis = Analysis(
    [str(root / "pdf_shrinker" / "__main__.py")],
    pathex=[str(root)],
    binaries=binaries,
    datas=datas,
)

# Qt는 Windows의 ICU를 사용한다. 다른 도구의 동명 DLL이 대신 로드되지 않도록 한다.
icu_names = {"icu.dll", "icuin.dll", "icuuc.dll"}
analysis.binaries = [item for item in analysis.binaries if Path(item[0]).name.lower() not in icu_names]

exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    name="PDF-Shrinker",
    console=False,
    icon=str(icon),
    upx=False,
)
