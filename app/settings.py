"""압축 환경설정, 사용자 프리셋과 창 크기를 사용자별 JSON 파일에 저장한다."""

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, QStandardPaths

from app.jobs import PRESETS, CompressOptions

APP_NAME = "image-shrinker"
DEFAULT_PRESET = "균형"
MAX_PRESET_NAME = 30
# GUI에서 고를 수 있는 출력 포맷. 예전 설정의 "png"는 원본 유지로 돌린다.
_FORMATS = ("keep", "jpeg", "webp", "avif")
_METADATA = ("strip_all", "strip_gps", "keep")
_SAVE_MODES = ("folder", "suffix", "overwrite")
_MAX_INT = 2_147_483_647


@dataclass(frozen=True)
class Settings:
    """파일 경로를 포함하지 않는 마지막 화면 상태와 사용자 프리셋."""

    options: CompressOptions = PRESETS[DEFAULT_PRESET]
    preset: str | None = DEFAULT_PRESET
    window_size: tuple[int, int] = (1150, 750)
    recursive: bool = False
    advanced_open: bool = False
    user_presets: dict[str, CompressOptions] = field(default_factory=dict)


def settings_path() -> Path:
    """앱의 로밍 설정 디렉터리에 있는 JSON 파일 경로를 돌려준다."""
    directory = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    return Path(directory) / "settings.json"


def same_preset(options: CompressOptions, preset: CompressOptions) -> bool:
    """저장 방식은 프리셋에 속하지 않으므로 빼고 압축 옵션이 같은지 비교한다."""
    return replace(options, save_mode=preset.save_mode) == preset


def clean_preset_name(name: str) -> str | None:
    """사용자 프리셋 이름을 다듬어 쓸 수 있으면 돌려주고, 아니면 None을 돌려준다."""
    name = " ".join(name.split())
    if not name or len(name) > MAX_PRESET_NAME or name in PRESETS or not name.isprintable():
        return None
    return name


def _positive_int(value: object, default: int | None, maximum: int = _MAX_INT) -> int | None:
    """JSON 수치 중 Qt 입력 범위에 들어오는 양의 정수만 사용한다."""
    return value if type(value) is int and 1 <= value <= maximum else default


def _options_from_json(saved: object, defaults: CompressOptions) -> CompressOptions:
    """JSON 값을 검사해 압축 옵션으로 바꾸고 잘못된 값은 기본값으로 채운다.

    원본 덮어쓰기는 프로그램을 다시 켰을 때 기본값이 되지 않도록 복원하지 않는다.
    """
    if not isinstance(saved, dict):
        saved = {}
    edge = saved.get("max_long_edge", defaults.max_long_edge)
    output_format = saved.get("output_format")
    metadata = saved.get("metadata")
    save_mode = saved.get("save_mode")
    return CompressOptions(
        quality=_positive_int(saved.get("quality"), defaults.quality, 100) or defaults.quality,
        max_long_edge=None if edge is None else _positive_int(edge, 2560),
        output_format=output_format if output_format in _FORMATS else defaults.output_format,
        metadata=metadata if metadata in _METADATA else defaults.metadata,
        save_mode=save_mode
        if save_mode in _SAVE_MODES and save_mode != "overwrite"
        else defaults.save_mode,
        target_bytes=_positive_int(saved.get("target_bytes"), None),
    )


def _options_to_json(options: CompressOptions, *, include_save_mode: bool = True) -> dict:
    """압축 옵션을 JSON으로 저장할 사전으로 바꾼다."""
    payload: dict[str, object] = {
        "quality": options.quality,
        "max_long_edge": options.max_long_edge,
        "output_format": options.output_format,
        "metadata": options.metadata,
        "target_bytes": options.target_bytes,
    }
    if include_save_mode:
        payload["save_mode"] = options.save_mode
    return payload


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

    options = _options_from_json(payload.get("options"), defaults.options)
    user_presets: dict[str, CompressOptions] = {}
    saved_presets = payload.get("user_presets")
    if isinstance(saved_presets, dict):
        for raw_name, saved in saved_presets.items():
            name = clean_preset_name(raw_name) if isinstance(raw_name, str) else None
            if name is not None and name not in user_presets:
                user_presets[name] = _options_from_json(saved, defaults.options)

    preset = payload.get("preset", defaults.preset)
    known = PRESETS | user_presets
    if (
        not isinstance(preset, str)
        or preset not in known
        or not same_preset(options, known[preset])
    ):
        preset = None
    width, height = defaults.window_size
    size = payload.get("window_size")
    if isinstance(size, list) and len(size) == 2:
        width = _positive_int(size[0], width) or width
        height = _positive_int(size[1], height) or height
    return Settings(
        options,
        preset,
        (width, height),
        payload.get("recursive") is True,
        payload.get("advanced_open") is True,
        user_presets,
    )


def save_settings(settings: Settings, path: Path | None = None) -> bool:
    """설정 파일을 원자적으로 교체하고 저장 성공 여부를 돌려준다."""
    destination = path if path is not None else settings_path()
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False

    payload = {
        "options": _options_to_json(settings.options),
        "preset": settings.preset,
        "window_size": settings.window_size,
        "recursive": settings.recursive,
        "advanced_open": settings.advanced_open,
        "user_presets": {
            name: _options_to_json(options, include_save_mode=False)
            for name, options in settings.user_presets.items()
        },
    }
    data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    output = QSaveFile(str(destination))
    if not output.open(QIODevice.OpenModeFlag.WriteOnly):
        return False
    if output.write(data) != len(data):
        output.cancelWriting()
        return False
    return output.commit()
