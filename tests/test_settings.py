"""설정 파일의 복원 규칙과 사용자 프리셋 저장을 검증한다."""

import json
from pathlib import Path

from app.jobs import PRESETS, CompressOptions
from app.settings import Settings, clean_preset_name, load_settings, save_settings


def test_overwrite_is_not_restored_as_default(tmp_path: Path) -> None:
    """마지막 저장 방식이 덮어쓰기여도 다시 켜면 별도 폴더로 시작한다."""
    path = tmp_path / "설정 폴더" / "settings.json"
    options = CompressOptions(quality=75, save_mode="overwrite")
    assert save_settings(Settings(options, None), path)
    restored = load_settings(path)
    assert restored.options.save_mode == "folder"
    assert restored.options.quality == 75


def test_round_trip_format_target_and_user_presets(tmp_path: Path) -> None:
    """출력 포맷, 목표 용량과 사용자 프리셋을 저장하고 복원한다."""
    path = tmp_path / "settings.json"
    mine = CompressOptions(quality=65, max_long_edge=1600, output_format="webp", target_bytes=500)
    settings = Settings(
        CompressOptions(output_format="avif", save_mode="suffix"),
        None,
        user_presets={"블로그용": mine},
    )
    assert save_settings(settings, path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert "save_mode" not in payload["user_presets"]["블로그용"]
    restored = load_settings(path)
    assert restored.options == settings.options
    assert restored.user_presets == {"블로그용": mine}


def test_user_preset_selection_survives_restart(tmp_path: Path) -> None:
    """저장 방식만 다르면 선택한 사용자 프리셋을 그대로 표시한다."""
    path = tmp_path / "settings.json"
    mine = CompressOptions(quality=50)
    current = CompressOptions(quality=50, save_mode="suffix")
    save_settings(Settings(current, "웹 업로드", user_presets={"웹 업로드": mine}), path)
    assert load_settings(path).preset == "웹 업로드"


def test_invalid_user_presets_are_dropped(tmp_path: Path) -> None:
    """기본 프리셋 이름, 빈 이름과 손상된 값은 무시하거나 기본값으로 채운다."""
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "user_presets": {
                    "균형": {"quality": 10},
                    "  ": {},
                    "깨진 값": {"quality": "high", "output_format": "gif", "target_bytes": -1},
                }
            }
        ),
        encoding="utf-8",
    )
    restored = load_settings(path)
    assert restored.user_presets == {"깨진 값": PRESETS["균형"]}


def test_clean_preset_name() -> None:
    """공백을 정리하고 기본 프리셋과 같거나 너무 긴 이름을 거부한다."""
    assert clean_preset_name("  여행   사진 ") == "여행 사진"
    assert clean_preset_name("고화질") is None
    assert clean_preset_name("") is None
    assert clean_preset_name("가" * 31) is None


def test_old_png_format_falls_back_to_keep(tmp_path: Path) -> None:
    """GUI에서 뺀 PNG 출력이 저장돼 있어도 원본 유지로 불러온다."""
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "options": {"output_format": "png"},
                "user_presets": {"옛 프리셋": {"output_format": "png", "quality": 60}},
            }
        ),
        encoding="utf-8",
    )
    restored = load_settings(path)
    assert restored.options.output_format == "keep"
    assert restored.user_presets["옛 프리셋"].output_format == "keep"
