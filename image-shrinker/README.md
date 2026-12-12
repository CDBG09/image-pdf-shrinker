# image-shrinker

사진 용량을 줄이는 오프라인 Windows 데스크톱 프로그램입니다.

## 개발 환경 설치

Python 3.12 이상이 필요합니다. Windows PowerShell에서 이 폴더를 열고 다음 명령을 실행합니다.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

`py`에서 Python 3.12를 찾지 못하면 `python --version`으로 버전을 확인한 뒤 `python -m venv .venv`로 가상환경을 만들 수 있습니다.

## 테스트

```powershell
ruff format .
ruff check .
pytest -q
```

테스트 이미지는 실행 중 임시 폴더에 생성됩니다.

## 주요 기능 (2차)

- **출력 포맷**: 고급 설정에서 원본 유지/JPEG/WebP/AVIF 선택. 투명한 부분은 JPEG 변환 시 흰 배경으로 채웁니다. 포맷을 바꿀 때는 원본 덮어쓰기를 쓸 수 없습니다.
- **최대 긴 변**: 화면에서 직접 고르지 않고 프리셋이 정합니다(고화질 제한 없음, 균형 2560px, 최대 압축 1920px).
- **목표 용량**: "목표 용량"을 켜고 KB를 입력하면 장당 그 용량 이하가 되도록 품질(1~95, 최대 7회 탐색)과 해상도(15%씩 최대 3회)를 자동으로 맞춥니다. 끝내 넘으면 가장 작은 결과를 저장하고 상태 칸에 경고를 표시합니다.
- **전후 비교**: 완료된 행을 더블클릭하면 비교 창이 열립니다. 가운데 선을 끌어 비교하고, 휠로 확대, 끌어서 이동합니다.
- **예상 감소율**: 설정을 바꾸면 0.3초 뒤 목록의 첫 사진을 메모리에서만 압축해 "약 68% 감소"처럼 감소율을 보여 줍니다. 파일은 쓰지 않습니다.
- **사용자 프리셋**: "현재 설정 저장"으로 이름을 붙여 저장하고 "프리셋 삭제"로 지웁니다. 기본 프리셋 3개는 지울 수 없습니다. 프리셋은 저장 방식을 바꾸지 않습니다.
- 원본 덮어쓰기는 안전을 위해 프로그램을 다시 켜면 "별도 폴더"로 돌아갑니다.

## Windows 설치 및 실행

`image-shrinker-setup-0.1.0.exe`를 실행하면 현재 사용자 계정에 설치됩니다. 설치 후 시작 메뉴에서 **이미지 용량 줄이기**를 실행하세요. 바탕 화면 바로가기는 설치 중 선택할 수 있습니다. 제거는 Windows의 **설치된 앱**에서 할 수 있습니다.

이 패키지는 Windows 10 1809 이상 또는 Windows 11의 x64 환경을 대상으로 합니다. 검증은 Windows 11에서 진행했습니다. [Qt 6.12 Windows 지원 범위](https://doc.qt.io/qt-6.12/windows.html)

폴더형을 그대로 실행할 때는 `dist\onedir\image-shrinker` 폴더의 구성 전체를 유지하세요. 단일 파일형 `image-shrinker.exe`는 독립적으로 실행되며 시작할 때 임시 폴더에 포함 라이브러리를 풉니다. 배포할 때 [서드파티 고지](THIRD_PARTY_NOTICES.md)와 `licenses` 폴더를 함께 제공하세요.

GUI의 `image-shrinker.exe`는 콘솔 창 없이 열립니다. 명령줄 처리에는 `image-shrinker-cli.exe`를 사용합니다. 분리된 CLI는 표준 출력, 종료 코드, Ctrl+C 취소를 유지하며 단일 파일형 CLI에 Qt를 묶을 필요가 없습니다.

```powershell
.\dist\onedir\image-shrinker\image-shrinker-cli.exe ".\사진 폴더" --recursive
```

## Windows 빌드

Windows x64에서 위 개발 환경을 만든 뒤 [Inno Setup](https://jrsoftware.org/inno-setup/downloads)을 준비합니다. Inno Setup 6.7.4로 빌드를 검증했습니다. PowerShell에서 설치한 `ISCC.exe` 경로를 지정하세요. `ISCC.exe`가 `PATH`에 있으면 `-IsccPath`를 생략할 수 있습니다.

```powershell
$iscc = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
.\scripts\build.ps1 -IsccPath $iscc
.\scripts\build.ps1 -OneFile -IsccPath $iscc
```

빌드 스크립트는 가상환경에서 Ruff와 pytest를 실행하고, 실행 파일에 가상 JPEG·PNG·HEIC 3장을 넣어 AVIF 결과와 원본 보존을 확인합니다. 설치 프로그램의 버전은 `pyproject.toml`에서 가져옵니다.

| 빌드 | 실행 파일 폴더 | 설치 프로그램 |
| --- | --- | --- |
| 기본 폴더형 | `dist\onedir\image-shrinker` | `dist\installer\image-shrinker-setup-0.1.0.exe` |
| 단일 파일형 | `dist\onefile\image-shrinker` | `dist\installer\image-shrinker-setup-0.1.0-onefile.exe` |

Windows x64에서 빌드한 0.1.0의 크기입니다. 빌드 환경과 라이브러리 버전에 따라 달라질 수 있습니다.

| 빌드 | GUI EXE | CLI EXE | 설치 프로그램 |
| --- | ---: | ---: | ---: |
| 기본 폴더형 | 2.75 MiB | 2.70 MiB | 38.74 MiB |
| 단일 파일형 | 56.91 MiB | 20.36 MiB | 78.53 MiB |

기본 폴더형에서 `_internal`과 라이선스까지 포함한 전체 폴더는 154.21 MiB입니다.

빌드 또는 설치된 CLI만 다시 확인하려면 개발 가상환경에서 실행 파일 경로를 넘깁니다.

```powershell
python .\scripts\smoke_build.py .\dist\onedir\image-shrinker\image-shrinker-cli.exe
```

이 빌드에는 코드 서명이 없어 다운로드한 실행 파일을 열 때 Windows SmartScreen 경고가 표시될 수 있습니다. [Microsoft의 SmartScreen 설명](https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation)

### 별도 Windows PC 확인 항목

- Python과 빌드 도구가 설치되지 않은 Windows x64에서 일반 사용자 계정으로 설치하고 시작 메뉴에서 실행합니다.
- 바탕 화면 바로가기 선택을 바꿔 설치하고, 선택했을 때 바로가기가 생성되는지 봅니다.
- 한글과 공백이 들어간 가상 폴더에서 JPEG·PNG·HEIC를 압축하고, `compressed`의 결과와 원본이 모두 열리는지 봅니다.
- Windows의 **설치된 앱**에서 제거하고, 설치 파일과 바로가기가 정리되며 가상 원본과 압축 결과가 남아 있는지 봅니다.

## 단계별 개발 프롬프트

Codex(또는 Claude Code)에 아래 파일을 순서대로 하나씩 붙여 넣어 진행한다.
한 단계가 끝나고 테스트가 통과한 것을 확인한 뒤 커밋하고 다음 단계로 넘어간다.

| 순서 | 파일 | 내용 |
| --- | --- | --- |
| 0 | 00-setup.md | 프로젝트 골격, 도구 설정, 테스트 샘플 생성기 |
| 1 | 01-engine-cli.md | 압축 엔진 4단계 + CLI |
| 2 | 02-batch.md | 일괄 처리 JobManager |
| 3 | 03-gui-mvp.md | PySide6 GUI MVP |
| 4 | 04-packaging.md | exe 빌드와 설치 파일 |
| 5 | 05-phase2.md | 2차 기능 (포맷 변환, 목표 용량, 전후 비교, 프리셋) |

공통 머리말: 각 프롬프트는 "AGENTS.md와 docs/DESIGN.md를 먼저 읽어라"로 시작한다. 에이전트가 규칙을 어기면
"AGENTS.md의 ○○ 규칙을 다시 읽고 고쳐 줘"라고 짧게 지적하면 된다.
