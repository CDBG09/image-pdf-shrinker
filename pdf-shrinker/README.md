# PDF 용량 줄이기

Windows에서 PDF를 로컬로 압축합니다. 창에 PDF를 끌어다 놓거나 **파일 선택**을 누르고, 압축 방식을 고른 뒤 **압축 시작**을 누르세요. 결과 행을 선택하고 **결과 열기**를 누르면 기본 PDF 뷰어에서 확인할 수 있습니다.

| 압축 방식 | 동작 |
| --- | --- |
| 원본 화질 | PDF 내부 스트림을 무손실로 다시 압축합니다. |
| 균형 (기본값) | 재압축할 수 있는 RGB·그레이스케일 JPEG의 해상도를 유지하면서 용량을 줄입니다. |
| 최대 압축 | 같은 종류의 JPEG를 더 낮은 품질로 저장하고, 페이지에 표시되는 크기 기준 150dpi를 넘는 이미지는 그 해상도로 줄입니다. 표시 크기를 알 수 없는 이미지는 줄이지 않습니다. |

결과가 작아진 경우 `예제_압축.pdf`를 원본 옆에 저장합니다. 같은 이름이 있으면 번호를 붙입니다. 암호화되거나 전자서명이 포함된 PDF는 건너뜁니다. PDF/A로 표시된 문서에는 무손실 방식만 적용합니다. 다시 압축해도 10% 넘게 줄지 않는 JPEG는 화질 보호를 위해 그대로 둡니다. 이미 최적화되었거나 JPEG가 거의 없는 문서는 절감 폭이 작을 수 있습니다.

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
