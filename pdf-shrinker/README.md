# PDF 용량 줄이기

Windows에서 PDF를 로컬로 압축합니다. 창에 PDF나 폴더를 끌어다 놓거나 **파일 선택**·**폴더 추가**를 누르고, 압축 방식을 고른 뒤 **압축 시작**을 누르세요. 폴더는 하위 폴더까지 PDF를 찾으며, 그 안의 `_압축` 결과 파일은 제외합니다. 목록에서 행을 골라 **선택 삭제**(또는 Delete 키)로 뺄 수 있고, **중지**를 누르면 처리 중인 파일도 바로 멈춥니다. 결과 행을 두 번 누르거나 **결과 열기**를 누르면 기본 PDF 뷰어에서, **폴더 열기**를 누르면 탐색기에서 확인할 수 있습니다. 상태 칸에 마우스를 올리면 건너뛰거나 실패한 이유가 나옵니다. 압축 방식과 저장 위치는 다음 실행 때도 기억합니다(`%APPDATA%\PDF-Shrinker\settings.json`).

| 압축 방식 | 동작 |
| --- | --- |
| 원본 화질 | PDF 내부 스트림을 무손실로 다시 압축하고, 객체 스트림으로 묶고, 쓰이지 않는 리소스를 정리합니다. |
| 균형 (기본값) | RGB·그레이스케일(ICC 프로필 포함) JPEG를 해상도를 유지한 채 다시 압축합니다. 무손실(Flate)로 저장된 사진 같은 이미지는 JPEG로 바꿉니다. 글자·도표처럼 무손실로 잘 줄어드는 그림은 그대로 둡니다. |
| 최대 압축 | 같은 종류의 이미지를 더 낮은 품질로 저장하고, 페이지에 표시되는 크기 기준 150dpi를 넘는 이미지는 그 해상도로 줄입니다. 표시 크기를 알 수 없는 이미지는 줄이지 않습니다. |

결과가 1% 이상 작아진 경우에만 `예제_압축.pdf`를 원본 옆(또는 **저장 위치**에서 고른 폴더)에 저장합니다. 같은 이름이 있으면 번호를 붙입니다. 같은 목록을 다시 압축하면 앞서 이 창에서 만든 결과 파일을 새 결과로 바꿉니다. 열 때 암호를 묻는 PDF와 전자서명이 포함된 PDF는 건너뜁니다. 암호 없이 열리지만 인쇄·복사·수정 제한이 걸린 PDF는 압축한 뒤 같은 제한을 결과 파일에 다시 겁니다. 교차 참조표만 어긋난 PDF는 뷰어처럼 복구해서 압축하지만, 뒤가 잘려 쪽이 빠졌을 수 있는 PDF는 처리하지 않습니다. PDF/A로 표시된 문서에는 무손실 방식만 적용합니다. 다시 압축해도 10% 넘게 줄지 않는 JPEG는 화질 보호를 위해 그대로 둡니다. 이미 최적화되었거나 JPEG가 거의 없는 문서는 절감 폭이 작을 수 있습니다.

## Windows에서 실행

`dist` 폴더에 있는 `PDF-Shrinker.exe`를 더블클릭합니다.

## 소스에서 실행 및 빌드

Python 3.12 이상을 설치하고 이 폴더에서 PowerShell을 실행합니다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev,build]'
.\.venv\Scripts\python.exe -m pdf_shrinker
```

```powershell
.\.venv\Scripts\ruff.exe format .
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm packaging/pdf_shrinker.spec
```

PDF 구조 처리에 pikepdf(QPDF), JPEG 처리에 Pillow, Windows 화면에 PySide6 Essentials를 사용합니다.
