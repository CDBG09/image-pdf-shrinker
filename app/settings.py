"""압축 환경설정과 창 크기를 사용자별 JSON 파일에 저장한다."""

import json
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, QStandardPaths

from app.jobs import PRESETS, CompressOptions

APP_NAME = "image-shrinker"
DEFAULT_PRESET = "균형"


@dataclass(frozen=True)
class Settings:
    """파일 경로를 포함하지 않는 마지막 화면 상태."""

    options: CompressOptions = PRESETS[DEFAULT_PRESET]
    preset: str | None = DEFAULT_PRESET
    window_size: tuple[int, int] = (1150, 750)
    recursive: bool = False
    advanced_open: bool = False


def settings_path() -> Path:
    """앱의 로밍 설정 디렉터리에 있는 JSON 파일 경로를 돌려준다."""
    directory = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    return Path(directory) / "settings.json"


def _positive_int(value: object, default: int, maximum: int = 2_147_483_647) -> int:
    """JSON 수치 중 Qt 입력 범위에 들어오는 양의 정수만 사용한다."""
    return value if type(value) is int and 1 <= value <= maximum else default


def load_settings(path: Path | None = None) -> Settings:
    """저장한 설정을 불러오고 누락되거나 손상된 값은 기본값으로 채운다."""
    defaults = Settings()
    try:
        payload = json.loads(
            (path if path is not None else settings_path()).read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return defaults
    if not isinstance(payload, dict):
        return defaults

    saved = payload.get("options")
    if not isinstance(saved, dict):
        saved = {}
    edge = saved.get("max_long_edge", defaults.options.max_long_edge)
    metadata = saved.get("metadata")
    save_mode = saved.get("save_mode")
    options = CompressOptions(
        quality=_positive_int(saved.get("quality"), defaults.options.quality, 100),
        max_long_edge=None if edge is None else _positive_int(edge, 2560),
        metadata=metadata
        if metadata in ("strip_all", "strip_gps", "keep")
        else defaults.options.metadata,
        save_mode=save_mode
        if save_mode in ("folder", "suffix", "overwrite")
        else defaults.options.save_mode,
    )

    preset = payload.get("preset", defaults.preset)
    if not isinstance(preset, str) or PRESETS.get(preset) != options:
        preset = None
    width, height = defaults.window_size
    size = payload.get("window_size")
    if isinstance(size, list) and len(size) == 2:
        width, height = _positive_int(size[0], width), _positive_int(size[1], height)
    return Settings(
        options,
        preset,
        (width, height),
        payload.get("recursive") is True,
        payload.get("advanced_open") is True,
    )


def save_settings(settings: Settings, path: Path | None = None) -> bool:
    """설정 파일을 원자적으로 교체하고 저장 성공 여부를 돌려준다."""
    destination = path if path is not None else settings_path()
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False

    options = settings.options
    payload = {
        "options": {
            "quality": options.quality,
            "max_long_edge": options.max_long_edge,
            "metadata": options.metadata,
            "save_mode": options.save_mode,
        },
        "preset": settings.preset,
        "window_size": settings.window_size,
        "recursive": settings.recursive,
        "advanced_open": settings.advanced_open,
    }
    data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    output = QSaveFile(str(destination))
    if not output.open(QIODevice.OpenModeFlag.WriteOnly):
        return False
    if output.write(data) != len(data):
        output.cancelWriting()
        return False
    return output.commit()
