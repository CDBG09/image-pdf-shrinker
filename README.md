# 용량 축소 프로그램 모음

파일을 로컬에서만 처리해 용량을 줄여 주는 Windows 데스크톱 프로그램 두 개가 폴더별로 들어 있습니다.
두 프로그램은 서로 독립적이며, 각 폴더에 자기 가상환경(`.venv`), 테스트, 빌드 결과가 따로 있습니다.

| 폴더 | 프로그램 | 설명서 |
| --- | --- | --- |
| `image-shrinker/` | 사진 용량 줄이기 (JPEG·PNG·WebP·AVIF·HEIC) | [image-shrinker/README.md](image-shrinker/README.md) |
| `pdf-shrinker/` | PDF 용량 줄이기 | [pdf-shrinker/README.md](pdf-shrinker/README.md) |

설치·테스트·빌드 명령은 각 프로그램 폴더로 이동한 뒤 실행합니다.

```powershell
cd image-shrinker
.\.venv\Scripts\Activate.ps1
pytest -q
```

AI 코딩 에이전트용 공통 규칙은 [AGENTS.md](AGENTS.md)에 있습니다.
