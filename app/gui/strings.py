"""GUI의 한국어 문구와 숫자 표시 형식을 모아 둔다."""

from app.jobs import Summary

TITLE = "이미지 용량 줄이기"
FILES_TITLE = "사진 목록"
DROP_HINT = "사진이나 폴더를 여기에 끌어다 놓으세요"
DROP_MARK = "↓"
PICK_FILES = "파일 선택"
PICK_FOLDER = "폴더 선택"
SUBFOLDERS = "하위 폴더 포함"
CLEAR = "목록 비우기"
IMAGE_FILTER = "이미지 파일"
SETTINGS = "압축 설정"
CUSTOM_PRESET = "사용자 지정"
ADVANCED = "고급 설정"
QUALITY = "품질"
LONG_EDGE = "최대 긴 변"
NO_LIMIT = "제한 없음"
CUSTOM_EDGE = "직접 입력"
PIXELS = " px"
METADATA = "메타데이터"
METADATA_CHOICES = {
    "strip_all": "전체 제거",
    "strip_gps": "GPS만 제거",
    "keep": "유지",
}
SAVE_MODE = "저장 방식"
SAVE_CHOICES = {
    "folder": "별도 폴더",
    "suffix": "접미사 추가",
    "overwrite": "원본 덮어쓰기",
}
START = "압축 시작"
CANCEL = "취소"
OPEN_RESULTS = "결과 폴더 열기"
READY = "압축할 사진을 추가하세요."
LOADING = "사진 정보를 읽는 중…"
ACTIVE = "사진을 압축하는 중…"
CANCELLING = "진행 중인 작업이 끝나면 취소합니다."
NO_INPUTS = "추가할 수 있는 이미지가 없습니다."
DUPLICATES = "선택한 사진은 이미 목록에 있습니다."
INPUT_ERROR = "사진 목록을 읽지 못했습니다."
BATCH_ERROR = "압축 작업을 완료하지 못했습니다."
FOLDER_ERROR = "결과 폴더를 열지 못했습니다."
OVERWRITE_TITLE = "원본 덮어쓰기 확인"
OVERWRITE_QUESTION = "압축한 사진으로 원본을 덮어씁니다. 계속하시겠습니까?"
OVERWRITE_ACTION = "덮어쓰기"
HEADERS = ("썸네일", "파일명", "해상도", "원본 용량", "결과 용량", "감소율", "상태")
JOB_STATES = {
    "pending": "대기",
    "running": "처리 중",
    "done": "완료",
    "skipped": "건너뜀",
    "failed": "실패",
}
ORIGINAL_USED = "압축 결과가 더 작지 않아 원본을 보존했습니다."
MISSING = "—"


def file_name(name: str) -> str:
    """파일명 중 화면에 표시할 수 없는 문자를 바꾼다."""
    return "".join(character if character.isprintable() else "?" for character in name)


def file_size(size: int | None) -> str:
    """바이트를 읽기 쉬운 단위로 표시한다."""
    if size is None:
        return MISSING
    if size >= 1024**2:
        return f"{size / 1024**2:.2f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"


def dimensions(size: tuple[int, int] | None) -> str:
    """이미지 너비와 높이를 표시한다."""
    return MISSING if size is None else f"{size[0]} × {size[1]}"


def selected(count: int) -> str:
    """현재 목록 수를 표시한다."""
    return f"{count:,}장"


def ready(count: int) -> str:
    """현재 큐 상태에 맞는 안내를 돌려준다."""
    return f"사진 {count:,}장이 준비됐습니다." if count else READY


def summary_text(summary: Summary) -> str:
    """일괄 압축의 완료, 건너뜀 및 실패를 보여 준다."""
    text = (
        f"{summary.done:,}장, {file_size(summary.input_bytes)} → {file_size(summary.output_bytes)}"
        f" ({summary.ratio:.0%} 절감)"
    )
    if summary.skipped:
        text += f" · 건너뜀 {summary.skipped:,}장"
    if summary.failed:
        text += f" · 실패 {summary.failed:,}장"
    return text
