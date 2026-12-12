# 서드파티 라이선스 고지

Windows 배포 폴더의 `licenses`에 설치된 wheel의 고지, GNU 라이선스 원문 및 `BUNDLED_VERSIONS.txt`를 포함합니다. 실행 파일과 함께 이 고지와 `licenses` 폴더를 보관하세요.

| 구성요소 | 라이선스 및 원본 자료 |
| --- | --- |
| Python | [PSF 라이선스 및 포함 구성요소 고지](https://docs.python.org/3/license.html) · [CPython 소스](https://github.com/python/cpython) |
| Qt, PySide6 Essentials, Shiboken6 | LGPL-3.0 공개 라이선스 옵션 · [Qt 라이선스](https://doc.qt.io/qt-6/licensing.html) · [Qt 소스 릴리스](https://download.qt.io/official_releases/qt/) · [PySide6·Shiboken6 소스](https://code.qt.io/cgit/pyside/pyside-setup.git/) |
| Pillow | [HPND 계열 라이선스 원문](https://github.com/python-pillow/Pillow/blob/main/LICENSE) · [Pillow 소스](https://github.com/python-pillow/Pillow) · [연결된 이미지 라이브러리](https://pillow.readthedocs.io/en/stable/installation/building-from-source.html#external-libraries) |
| pillow-heif | BSD-3-Clause 소스 · [소스 및 릴리스](https://github.com/bigcat88/pillow_heif) · [wheel에 포함된 라이브러리 고지](https://github.com/bigcat88/pillow_heif/blob/master/LICENSES_bundled.txt) |
| libheif, libde265, x265 | 설치된 pillow-heif의 `LICENSES_bundled.txt`에 버전별 소스 주소를 포함합니다. 검증에 사용한 Windows wheel은 libheif·libde265의 LGPL 고지와 x265의 GPLv2 고지를 포함합니다. 해당 wheel은 자체 고지에서 바이너리 라이선스를 GPLv2로 명시합니다. |
| PyInstaller 부트로더 | [GPLv2 및 패키지 배포 예외](https://www.pyinstaller.org/en/stable/license.html) · [PyInstaller 소스](https://github.com/pyinstaller/pyinstaller) |
| Inno Setup 설치 프로그램 | [Inno Setup 라이선스 및 소스](https://github.com/jrsoftware/issrc) · 빌드 도구의 라이선스 원문을 함께 제공합니다. |

기본 폴더형 빌드는 Qt 등 동적 라이브러리를 `_internal` 아래에 둡니다. 같은 ABI의 빌드로 해당 라이브러리를 교체할 수 있습니다. 단일 파일형은 교체한 의존성을 개발 가상환경에 설치한 뒤 `scripts\build.ps1 -OneFile`로 다시 묶을 수 있습니다. 외부에 배포할 때는 선택한 wheel의 고지를 기준으로 해당 버전의 대응 소스 제공과 재링크 조건을 확인하세요. [Qt 공개 라이선스 배포 조건](https://www.qt.io/development/open-source-lgpl-obligations)
