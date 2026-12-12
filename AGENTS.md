# AGENTS.md

이 파일은 이 저장소에서 작업하는 AI 코딩 에이전트(Codex 등)를 위한 규칙이다.
제품 요구사항과 설계의 기준 문서는 `image-shrinker/docs/DESIGN.md`이며, 이 파일과 충돌하면 사용자 지시 > AGENTS.md > DESIGN.md 순으로 따른다.

## 저장소 구성

이 저장소에는 서로 독립된 프로그램 두 개가 폴더별로 들어 있다. 각 폴더가 자기 `pyproject.toml`, `.venv`, 테스트, 빌드 결과(`build/`, `dist/`)를 따로 가진다.

- `image-shrinker/`: 사진 용량 줄이기. 아래 규칙은 주로 이 프로그램 기준이다.
- `pdf-shrinker/`: PDF 용량 줄이기. 자세한 내용은 `pdf-shrinker/README.md`.

명령(검증, 빌드)은 작업하는 프로그램 폴더 안에서 실행한다. 한 프로그램의 코드가 다른 프로그램 폴더를 import하지 않는다.

## 프로젝트 한 줄 요약

사진을 끌어다 놓으면 로컬에서만 처리해 용량을 50~80% 줄여 주는 Windows 데스크톱 프로그램.
이름(가칭): **image-shrinker**. 사용자 대상 문구는 모두 한국어.

## 기술 스택 (확정)

- Python 3.12 이상
- UI: PySide6 (Qt 6)
- 이미지: Pillow 11.3 이상 (JPEG/PNG/WebP/AVIF), pillow-heif (HEIC 읽기)
- 병렬 처리: `concurrent.futures.ProcessPoolExecutor`
- 테스트: pytest
- 린트/포맷: ruff (`ruff check`, `ruff format`)
- 패키징: PyInstaller (단일 exe), 설치 파일은 Inno Setup
- 의존성 관리: `pyproject.toml` + `requirements*.txt` 또는 uv. 새 의존성은 이유를 커밋 메시지에 적는다.

## 폴더 구조

```
image-shrinker/
  app/
    engine/      # 읽기·변환·인코딩·저장. UI 의존성 금지 (PySide6 import 금지)
    jobs/        # 작업 큐, 병렬 처리, 진행 이벤트, 취소
    gui/         # PySide6 화면. 엔진은 jobs를 통해서만 호출
    cli.py       # 명령줄 진입점
    settings.py  # 프리셋·마지막 설정 저장 (JSON)
  tests/
    samples/     # 테스트용 이미지 (작은 크기로 유지)
  docs/
    DESIGN.md
    prompts/     # 단계별 개발 프롬프트
```

## 아키텍처 규칙 (반드시 지킬 것)

1. **계층 방향**: `gui` → `jobs` → `engine`, `cli` → `jobs` → `engine`. 역방향 import 금지.
2. `app/engine/`은 순수 Python 모듈이다. Qt, 전역 상태, print 출력 없이 입력(경로, `CompressOptions`)을 받아 `Result`를 돌려준다.
3. 엔진 파이프라인은 4단계: **읽기 → 변환(EXIF 회전 반영, 리사이즈, 메타데이터 정리) → 인코딩 → 저장**. 단계마다 함수를 분리해 단독 테스트가 가능하게 한다.
4. 핵심 데이터 구조는 `dataclass`로 정의하고 이름을 바꾸지 않는다.
   - `CompressOptions`: quality(1~100), max_long_edge(px, None이면 리사이즈 안 함), output_format(`keep`/`jpeg`/`webp`/`avif`/`png`), metadata(`strip_all`/`strip_gps`/`keep`), save_mode(`folder`/`suffix`/`overwrite`)
   - `Job`: input_path, output_path, options, status(`pending`/`running`/`done`/`skipped`/`failed`)
   - `Result`: input_bytes, output_bytes, ratio, elapsed_ms, error(문자열 또는 None)
5. GUI 스레드에서 이미지 처리를 하지 않는다. 진행 상황은 Qt Signal로 전달한다.

## 동작 규칙 (제품 요구사항 중 깨지기 쉬운 것)

- **원본 보호**: `save_mode == "overwrite"`가 아니면 원본 파일을 절대 수정·삭제하지 않는다. 덮어쓰기도 임시 파일에 쓴 뒤 교체한다.
- **역효과 방지**: 결과 파일이 원본보다 크면 원본을 그대로 복사하고 Result에 표시한다.
- **회전**: EXIF Orientation을 픽셀에 먼저 반영(`ImageOps.exif_transpose`)한 뒤 메타데이터를 제거한다.
- **확대 금지**: 원본이 `max_long_edge`보다 작으면 리사이즈하지 않는다. 리사이즈는 LANCZOS.
- **실패 격리**: 손상 파일·미지원 포맷은 `skipped`/`failed`로 기록하고 전체 작업은 계속한다.
- **한글 경로**: `pathlib.Path`만 사용하고, 한글·공백이 들어간 가상 경로(예: `D:\예제\사진 작업\`)를 테스트에 포함한다.
- **오프라인**: 네트워크 호출 코드 금지. 텔레메트리 금지.
- 기본 저장 위치는 원본 옆 `compressed` 폴더, 기본 출력 포맷은 원본 유지.
- 프리셋 기본값: 고화질(q=90, 긴 변 제한 없음), 균형(q=80, 2560px), 최대 압축(q=70, 1920px). 1단계 측정 후 조정 가능.

## 작업 방식

- 한 번에 한 단계(`image-shrinker/docs/prompts/` 의 프롬프트 하나)만 진행한다. 범위 밖 기능은 만들지 않는다.
- 코드를 바꾸면 반드시 해당 프로그램 폴더에서 다음을 실행하고 통과시킨 뒤 끝낸다:
  ```
  ruff format .
  ruff check .
  pytest -q
  ```
- 테스트를 건너뛰거나 지워서 통과시키지 않는다.
- 새 기능에는 테스트를 함께 추가한다. 엔진 함수는 단위 테스트, 작업 관리자는 작은 이미지 여러 장으로 통합 테스트.
- 테스트 샘플 이미지는 코드로 생성(Pillow로 그라디언트·노이즈 이미지 생성)하는 것을 우선하고, 저장소에 넣는 파일은 장당 200KB 이하로 유지한다.
- 함수와 모듈에는 짧은 docstring을 단다. 주석과 docstring은 한국어로 써도 된다. 식별자는 영어.
- 타입 힌트를 모든 공개 함수에 단다.
- 커밋 메시지: `단계N: 무엇을 했는지` 형식, 한국어 가능.
- 작업이 끝나면 무엇을 바꿨고, 테스트 결과가 어땠는지, 다음 단계에서 할 일을 짧게 보고한다.

## 하지 말 것

- 설계에 없는 대형 의존성 추가 (OpenCV, ImageMagick 바인딩 등) — 필요하면 먼저 제안만 한다.
- GUI 코드 안에 압축 로직 작성.
- 사용자 파일 경로를 하드코딩.
- 원본 덮어쓰기를 기본값으로 설정.
