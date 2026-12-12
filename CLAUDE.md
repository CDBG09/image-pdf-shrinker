# CLAUDE.md

이 저장소의 공통 규칙은 AGENTS.md에 있다. Claude Code는 아래 import로 그 내용을 그대로 읽는다.

@AGENTS.md

## Claude Code 전용 메모

- 사진 프로그램은 `image-shrinker/`, PDF 프로그램은 `pdf-shrinker/` 폴더에 있다. 명령은 해당 폴더로 이동해서 실행한다.
- 설계 기준 문서: `image-shrinker/docs/DESIGN.md`. 단계별 작업 지시: `image-shrinker/docs/prompts/`.
- 작업을 시작하면 해당 단계 프롬프트의 "완료 조건"을 할 일 목록으로 먼저 만들고 하나씩 체크한다.
- 검증 명령은 AGENTS.md의 순서(`ruff format .` → `ruff check .` → `pytest -q`)를 따른다. 실패한 테스트만 골라 다시 돌릴 때는 `pytest -q tests/경로::테스트명`.
- GUI를 직접 띄워 확인할 수 없는 환경이면 `QT_QPA_PLATFORM=offscreen`으로 pytest-qt 테스트를 돌리고, 직접 확인하지 못했다는 사실을 보고에 적는다.
- Windows 경로 예시는 PowerShell 기준으로 안내한다 (예: `image-shrinker` 폴더에서 `.\.venv\Scripts\Activate.ps1`).
- AGENTS.md와 이 파일이 충돌하면 AGENTS.md를 따른다. 규칙을 바꿀 때는 AGENTS.md를 고친다.
