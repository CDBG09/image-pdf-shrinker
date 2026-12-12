# 0단계: 프로젝트 골격

AGENTS.md와 docs/DESIGN.md를 먼저 읽어라. 이번 단계에서는 기능 코드를 만들지 말고 골격만 만든다.

## 할 일
1. AGENTS.md의 폴더 구조대로 `app/engine`, `app/jobs`, `app/gui`, `tests` 패키지를 만든다 (`__init__.py` 포함).
2. `pyproject.toml`을 만든다: 프로젝트명 `image-shrinker`, Python >=3.12, 의존성 `Pillow>=11.3`, `pillow-heif`, `PySide6`; 개발 의존성 `pytest`, `pytest-qt`, `ruff`, `pyinstaller`. ruff 설정(line-length 100, 대상 py312)과 pytest 설정(`testpaths = ["tests"]`)을 넣는다.
3. `app/engine/models.py`에 AGENTS.md에 적힌 `CompressOptions`, `Job`, `Result` dataclass와 상태·포맷용 Enum(또는 Literal)을 정의한다. 기본값은 "균형" 프리셋(q=80, 2560px, 원본 포맷 유지, 메타데이터 전체 제거, 별도 폴더 저장).
4. `app/engine/presets.py`에 프리셋 3개(고화질 q=90 제한 없음 / 균형 q=80 2560px / 최대 압축 q=70 1920px)를 정의한다.
5. `tests/conftest.py`에 테스트 이미지 생성 fixture를 만든다 (tmp_path에 생성, 저장소에 파일 추가 금지):
   - 4000x3000 사진 같은 JPEG (그라디언트 + 노이즈, 품질 95)
   - EXIF Orientation=6과 GPS 정보가 들어간 JPEG
   - 투명도 있는 PNG, 스크린샷 같은 단색 위주 PNG
   - 작은 이미지(800x600), 손상 파일(앞부분만 자른 JPEG)
   - 한글과 공백이 들어간 폴더 경로(`tmp_path / "사진 폴더"`) 안의 파일
   - HEIC는 pillow-heif로 쓸 수 있으면 생성, 아니면 skip 표시
6. models와 presets에 대한 간단한 테스트, fixture가 파일을 제대로 만드는지 확인하는 테스트를 쓴다.
7. `README.md`에 Windows PowerShell 기준 설치·테스트 방법을 적는다 (`py -3.12 -m venv .venv`, `.\.venv\Scripts\Activate.ps1`, `pip install -e ".[dev]"`, `pytest`).
8. `.gitignore` (.venv, __pycache__, dist, build — 단 `packaging/*.spec`은 커밋한다).

## 완료 조건
- `ruff format .`, `ruff check .`, `pytest -q` 모두 통과.
- 엔진 로직(압축)은 아직 없다.
- 보고: 만든 파일 목록, 테스트 결과.
