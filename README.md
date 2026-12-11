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
