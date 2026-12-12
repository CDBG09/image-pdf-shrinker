# 2단계: 일괄 처리 (JobManager)

AGENTS.md와 docs/DESIGN.md를 먼저 읽어라. 범위는 `app/jobs/`와 CLI 연결뿐이다. 엔진의 공개 함수 시그니처는 바꾸지 않는다.

## 할 일
1. `app/jobs/collector.py` — 파일·폴더 목록을 받아 `Job` 목록으로 만든다.
   - 지원 확장자만 (대소문자 무시: jpg, jpeg, png, webp, heic, heif, bmp), `recursive` 옵션, 중복 경로 제거.
   - `compressed/` 출력 폴더는 다시 수집하지 않는다.
2. `app/jobs/manager.py` — `JobManager`
   - `ProcessPoolExecutor(max_workers=os.cpu_count() - 1, 최소 1)`로 `compress_file`을 병렬 실행.
   - 콜백 인터페이스(Qt 비의존): `on_progress(done, total)`, `on_job_finished(job, result)`, `on_all_finished(summary)`.
   - `cancel()`: 아직 시작하지 않은 작업은 취소, 진행 중인 작업은 끝나면 결과를 버리지 않고 기록. 취소된 작업은 `skipped`.
   - 한 작업의 예외가 다른 작업에 영향을 주지 않는다.
   - `Summary`: 총 개수, 완료/건너뜀/실패 수, 원본 합계, 결과 합계, 절감률, 총 소요 시간.
   - Windows의 spawn 방식에서도 동작하도록 작업 함수는 모듈 최상위 함수로 둔다.
3. CLI를 JobManager로 바꾸고 `--workers N` 옵션을 추가한다. 진행률을 한 줄로 갱신 표시한다.
4. 테스트
   - 작은 이미지 30장 병렬 처리 결과가 순차 처리 결과와 같은지.
   - 손상 파일이 섞여도 나머지가 모두 처리되는지.
   - cancel 호출 후 남은 작업이 skipped가 되고 프로세스가 정리되는지.
   - 진행 콜백이 total번 호출되는지.
5. `scripts/measure.py`에 100장 일괄 처리 시간 측정 옵션 추가.

## 완료 조건
- `ruff format .`, `ruff check .`, `pytest -q` 통과.
- 12MP 사진 100장 기준 1분 이내 (측정 환경과 결과를 보고에 적기).
