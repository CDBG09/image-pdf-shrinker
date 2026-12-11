# 4단계: 패키징·배포

AGENTS.md를 먼저 읽어라. 이번 단계는 빌드 설정과 문서만 다룬다.

## 할 일
1. `packaging/image_shrinker.spec` (PyInstaller): `app/main.py` 진입, 창 모드(콘솔 없음), 아이콘 자리(`assets/icon.ico`, 없으면 기본), pillow-heif·Pillow AVIF 플러그인의 바이너리가 포함되는지 확인(hidden imports, collect_dynamic_libs).
2. `scripts/build.ps1`: venv 활성화 → 테스트 → PyInstaller 빌드 → `dist/` 결과 확인. 단일 폴더(onedir) 기본, `-OneFile` 옵션 지원.
3. `installer/image_shrinker.iss` (Inno Setup): 프로그램 파일 설치, 시작 메뉴·바탕화면 바로가기(선택), 제거 지원. 버전은 `pyproject.toml`에서 가져오도록 빌드 스크립트에서 전달.
4. 빌드 결과 스모크 테스트 스크립트: 빌드된 exe의 CLI 모드(`image-shrinker.exe --cli ...` 또는 별도 cli exe)로 샘플 3장을 압축해 성공 여부 확인. GUI exe와 CLI를 어떻게 나눌지 결정하고 이유를 README에 적는다.
5. README에 빌드 방법, 배포 파일 크기, 알려진 제한(예: Windows SmartScreen 경고 — 코드 서명 없음)을 적는다.
6. 서드파티 라이선스 고지 파일(`THIRD_PARTY_NOTICES.md`): PySide6(LGPL), Pillow, pillow-heif(libheif 포함) 등.

## 완료 조건
- 빌드 스크립트가 오류 없이 끝나고 스모크 테스트 통과.
- 보고: exe/설치 파일 크기, 깨끗한 Windows PC에서 확인해야 할 체크리스트.
