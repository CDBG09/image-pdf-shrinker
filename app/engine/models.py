"""이미지 압축 옵션, 작업, 결과 형식을 정의한다."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

type OutputFormat = Literal["keep", "jpeg", "webp", "avif", "png"]
type MetadataMode = Literal["strip_all", "strip_gps", "keep"]
type SaveMode = Literal["folder", "suffix", "overwrite"]
type JobStatus = Literal["pending", "running", "done", "skipped", "failed"]


@dataclass(frozen=True)
class CompressOptions:
    """균형 프리셋을 기본값으로 사용하는 압축 옵션."""

    quality: int = 80
    max_long_edge: int | None = 2560
    output_format: OutputFormat = "keep"
    metadata: MetadataMode = "strip_all"
    save_mode: SaveMode = "folder"
    target_bytes: int | None = None

    def __post_init__(self) -> None:
        """품질, 해상도 제한과 목표 용량의 범위를 검사한다."""
        if not 1 <= self.quality <= 100:
            raise ValueError("품질은 1에서 100 사이여야 합니다.")
        if self.max_long_edge is not None and self.max_long_edge < 1:
            raise ValueError("긴 변 제한은 1픽셀 이상이어야 합니다.")
        if self.target_bytes is not None and self.target_bytes < 1:
            raise ValueError("목표 용량은 1바이트 이상이어야 합니다.")


@dataclass
class Job:
    """입력 이미지 한 장과 그 작업 상태."""

    input_path: Path
    output_path: Path
    options: CompressOptions
    status: JobStatus = "pending"


@dataclass
class Result:
    """한 작업의 입출력 용량, 감소율(0~1), 처리 시간, 오류와 경고."""

    input_bytes: int
    output_bytes: int
    ratio: float
    elapsed_ms: float
    error: str | None = None
    output_path: Path | None = None
    used_original: bool = False
    warning: str | None = None
