# 1단계: 압축 엔진 + CLI

AGENTS.md와 docs/DESIGN.md를 먼저 읽어라. 이번 단계 범위는 `app/engine/`과 `app/cli.py`뿐이다. GUI와 병렬 처리는 만들지 않는다.

## 할 일
엔진을 4단계 함수로 나눠 `app/engine/` 안에 구현한다. 각 함수는 단독으로 테스트할 수 있어야 한다.

1. `reader.py` — `load_image(path) -> LoadedImage`
   - Pillow로 열고 포맷을 판별한다. 앱 시작 시 `pillow_heif.register_heif_opener()` 호출.
   - 손상·미지원 파일은 전용 예외(`UnsupportedImageError`)를 던진다.
   - 원본 EXIF, ICC 프로파일, 원본 포맷, 원본 바이트 크기를 함께 보관한다.
2. `transform.py`
   - `apply_orientation(img)`: `ImageOps.exif_transpose` 사용.
   - `resize_long_edge(img, max_long_edge)`: 비율 유지, LANCZOS, 원본이 더 작으면 그대로(확대 금지).
   - `build_metadata(exif, policy)`: `strip_all`이면 없음, `strip_gps`면 GPS IFD만 제거, `keep`이면 유지. 어느 경우든 Orientation은 1로 정리. ICC 프로파일은 색 보존을 위해 유지.
3. `encoder.py` — `encode(img, fmt, quality, metadata) -> bytes`
   - JPEG: `optimize=True, progressive=True`, RGBA/P 모드는 흰 배경에 합성 후 RGB로.
   - PNG: `optimize=True` (무손실). 품질 인자는 무시.
   - WebP: `quality` 적용, `method=6`. AVIF: `quality` 적용.
   - HEIC 입력에 `keep`이면 JPEG로 저장한다 (HEIC로 쓰지 않음).
4. `writer.py` — `write_result(data, job) -> Result`
   - 출력 경로 규칙: `folder`는 원본 옆 `compressed/` (하위 폴더 구조 유지), `suffix`는 `이름_compressed.확장자`, `overwrite`는 임시 파일에 쓴 뒤 `os.replace`.
   - 결과가 원본보다 크거나 같으면 원본 바이트를 그대로 복사하고 Result에 표시한다(ratio 0).
   - 같은 이름 파일이 있으면 `(1)`, `(2)`를 붙인다 (overwrite 제외).
5. `pipeline.py` — `compress_file(input_path, options, output_root=None) -> Result`
   - 위 4단계를 묶고, 모든 예외를 잡아 `Result.error`에 담는다. 처리 시간(ms)을 기록한다.
6. `app/cli.py` — `python -m app.cli <파일 또는 폴더...> [--preset balanced|high|max] [--quality N] [--max-edge PX] [--format keep|jpeg|webp|avif|png] [--metadata strip_all|strip_gps|keep] [--save folder|suffix|overwrite] [--recursive]`
   - 이번 단계는 순차 처리. 파일마다 한 줄(이름, 원본→결과 KB, 감소율), 마지막에 합계를 출력한다.
   - `overwrite`는 `--yes` 없으면 확인을 묻는다.
7. `tests/test_engine_*.py`
   - 회전: Orientation=6 사진이 결과에서 세로 방향 픽셀 크기로 저장되는지.
   - 메타데이터: strip_all이면 EXIF 없음, strip_gps면 GPS만 없음.
   - 확대 금지, 긴 변 리사이즈 정확성.
   - 역효과 방지: 이미 강하게 압축된 작은 JPEG가 커지지 않는지.
   - 원본 보호: folder/suffix 모드에서 원본 바이트·수정 시각이 그대로인지.
   - 한글·공백 경로, 손상 파일이 error로 기록되고 예외가 밖으로 나오지 않는지.
   - 균형 프리셋으로 4000x3000 샘플이 60% 이상 줄어드는지.
8. `scripts/measure.py` — 폴더를 받아 프리셋별 평균 감소율, 평균 처리 시간, 평균 SSIM(가능하면 간단한 구현, 외부 대형 의존성 금지)을 표로 출력한다. 프리셋 값을 조정할 근거로 쓴다.

## 완료 조건
- `ruff format .`, `ruff check .`, `pytest -q` 통과.
- `app/engine/` 안에 PySide6 import 없음.
- 보고: 샘플 기준 프리셋별 감소율과 처리 시간, 다음 단계 제안.
