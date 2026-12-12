"""5단계 GUI 기능: 출력 포맷, 목표 용량, 전후 비교, 예상 감소율, 사용자 프리셋."""

from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtWidgets import QInputDialog, QMessageBox, QSpinBox
from pytestqt.qtbot import QtBot

from app.gui import strings
from app.gui.main_window import MainWindow
from app.jobs import PRESETS


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> MainWindow:
    """실제 사용자 환경설정에 접근하지 않는 테스트 창을 연다."""
    window = MainWindow(tmp_path / "settings.json")
    qtbot.addWidget(window)
    window.show()
    window.settings_panel.advanced.setChecked(True)
    return window


def _add(window: MainWindow, qtbot: QtBot, *paths: Path) -> None:
    """파일을 목록에 추가하고 첫 예상 감소율 계산까지 기다린다."""
    with qtbot.waitSignal(window.estimate_ready, timeout=15000):
        window.add_paths(list(paths))


def _compress(window: MainWindow, qtbot: QtBot) -> None:
    """압축을 실행하고 끝날 때까지 기다린다."""
    with qtbot.waitSignal(window.compression_finished, timeout=30000):
        qtbot.mouseClick(window.start_button, Qt.MouseButton.LeftButton)


def test_output_format_notices_and_webp_output(
    window: MainWindow, qtbot: QtBot, korean_path_jpeg: Path
) -> None:
    """포맷별 안내를 보이고 WebP로 변환해 저장한다."""
    panel = window.settings_panel
    assert [panel.output_format.itemData(i) for i in range(panel.output_format.count())] == [
        "keep",
        "jpeg",
        "webp",
        "avif",
    ]
    assert not panel.format_notice.isVisible()
    panel.output_format.setCurrentIndex(panel.output_format.findData("jpeg"))
    assert panel.format_notice.text() == strings.JPEG_NOTICE
    panel.output_format.setCurrentIndex(panel.output_format.findData("avif"))
    assert panel.format_notice.text() == strings.AVIF_NOTICE
    assert panel.preset is None

    panel.output_format.setCurrentIndex(panel.output_format.findData("webp"))
    _add(window, qtbot, korean_path_jpeg)
    _compress(window, qtbot)
    output = korean_path_jpeg.parent / "compressed" / f"{korean_path_jpeg.stem}.webp"
    with Image.open(output) as image:
        assert image.format == "WEBP"
    assert korean_path_jpeg.is_file()


def test_overwrite_with_format_change_is_blocked(
    window: MainWindow, qtbot: QtBot, small_jpeg: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """포맷 변경과 덮어쓰기를 함께 고르면 확인창 없이 시작하지 않는다."""
    original = small_jpeg.read_bytes()
    _add(window, qtbot, small_jpeg)
    panel = window.settings_panel
    panel.output_format.setCurrentIndex(panel.output_format.findData("webp"))
    panel.save_mode.setCurrentIndex(panel.save_mode.findData("overwrite"))
    assert panel.format_notice.text() == strings.FORMAT_OVERWRITE_NOTICE
    monkeypatch.setattr(QMessageBox, "exec", lambda dialog: pytest.fail("확인창이 열렸습니다."))
    qtbot.mouseClick(window.start_button, Qt.MouseButton.LeftButton)
    assert window.status.text() == strings.FORMAT_OVERWRITE_NOTICE
    assert window.model.index(0, 6).data() == strings.JOB_STATES["pending"]
    assert small_jpeg.read_bytes() == original


def test_target_size_mode(window: MainWindow, qtbot: QtBot, photo_jpeg: Path) -> None:
    """목표 용량을 켜면 품질 슬라이더를 끄고 결과를 목표 이하로 만든다."""
    panel = window.settings_panel
    assert panel.quality.isEnabled() and not panel.target_kb.isEnabled()
    panel.target_enabled.setChecked(True)
    panel.target_kb.setValue(250)
    assert not panel.quality.isEnabled() and panel.target_kb.isEnabled()
    assert panel.options().target_bytes == 250 * 1024
    assert panel.target_kb.buttonSymbols() == QSpinBox.ButtonSymbols.NoButtons
    assert panel.preset is None

    _add(window, qtbot, photo_jpeg)
    _compress(window, qtbot)
    output = photo_jpeg.parent / "compressed" / photo_jpeg.name
    assert output.stat().st_size <= 250 * 1024


def test_compare_window_opens_on_double_click(
    window: MainWindow, qtbot: QtBot, oriented_jpeg: Path
) -> None:
    """완료 행을 더블클릭하면 회전 반영된 비교 창을 열고 슬라이더와 확대가 동작한다."""
    _add(window, qtbot, oriented_jpeg)
    _compress(window, qtbot)
    rect = window.table.visualRect(window.model.index(0, 1))
    viewport = window.table.viewport()
    qtbot.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=rect.center())
    qtbot.mouseDClick(viewport, Qt.MouseButton.LeftButton, pos=rect.center())
    dialog = window.compare_dialog
    assert dialog is not None
    qtbot.waitUntil(lambda: not dialog.busy, timeout=8000)
    assert "80 × 120" in dialog.before_info.text()
    assert "80 × 120" in dialog.after_info.text()

    view = dialog.view
    view.resize(600, 400)
    middle = QPoint(int(view.split_x()), 200)
    qtbot.mousePress(view, Qt.MouseButton.LeftButton, pos=middle)
    qtbot.mouseMove(view, QPoint(150, 200))
    qtbot.mouseRelease(view, Qt.MouseButton.LeftButton, pos=QPoint(150, 200))
    assert view.split == pytest.approx(0.25, abs=0.02)

    before = view.image_rect()
    view.zoom_at(QPointF(300, 200), 2.0)
    after = view.image_rect()
    assert view.zoom == 2.0
    assert after.width() == pytest.approx(before.width() * 2)
    view.reset_view()
    assert view.zoom == 1.0
    dialog.close()
    qtbot.waitUntil(lambda: window.compare_dialog is None, timeout=5000)


def test_no_compare_for_pending_rows(window: MainWindow, qtbot: QtBot, small_jpeg: Path) -> None:
    """압축 전 행은 비교 창을 열지 않는다."""
    _add(window, qtbot, small_jpeg)
    window._open_compare(window.model.index(0, 1))
    assert window.compare_dialog is None


def test_estimate_updates_without_writing(
    window: MainWindow, qtbot: QtBot, photo_jpeg: Path
) -> None:
    """첫 파일로 예상 감소율을 보여 주고 설정이 바뀌면 다시 계산한다."""
    _add(window, qtbot, photo_jpeg)
    panel = window.settings_panel
    first = panel.estimate.text()
    assert first.startswith("약 ") and first.endswith("% 감소")
    assert "예상" not in first and "첫 사진" not in first
    assert "% 감소" in first and panel.estimate.isVisible()
    with qtbot.waitSignal(window.estimate_ready, timeout=15000):
        qtbot.mouseClick(panel.preset_buttons["최대 압축"], Qt.MouseButton.LeftButton)
    assert "% 감소" in panel.estimate.text()
    assert panel.estimate.text() != first
    assert not (photo_jpeg.parent / "compressed").exists()
    qtbot.mouseClick(window.clear_button, Qt.MouseButton.LeftButton)
    assert not panel.estimate.isVisible()


def test_user_presets_save_delete_and_restore(
    window: MainWindow, qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """현재 설정을 이름 붙여 저장하고, 다시 켜도 남으며, 기본 프리셋은 지울 수 없다."""
    panel = window.settings_panel
    assert not panel.delete_preset_button.isEnabled()
    assert not panel.delete_user_preset("균형")
    panel.quality.setValue(55)
    panel.output_format.setCurrentIndex(panel.output_format.findData("webp"))
    monkeypatch.setattr(QInputDialog, "getText", lambda *args: ("  블로그 업로드 ", True))
    qtbot.mouseClick(panel.save_preset_button, Qt.MouseButton.LeftButton)
    assert panel.preset == "블로그 업로드"
    assert panel.preset_buttons["블로그 업로드"].isChecked()
    assert panel.delete_preset_button.isEnabled()
    assert (tmp_path / "settings.json").is_file()

    qtbot.mouseClick(panel.preset_buttons["균형"], Qt.MouseButton.LeftButton)
    assert panel.options() == PRESETS["균형"]
    qtbot.mouseClick(panel.preset_buttons["블로그 업로드"], Qt.MouseButton.LeftButton)
    assert panel.options().quality == 55 and panel.options().output_format == "webp"

    monkeypatch.setattr(QInputDialog, "getText", lambda *args: ("고화질", True))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[2]))
    qtbot.mouseClick(panel.save_preset_button, Qt.MouseButton.LeftButton)
    assert warnings == [strings.PRESET_NAME_INVALID]

    restored = MainWindow(tmp_path / "settings.json")
    qtbot.addWidget(restored)
    assert "블로그 업로드" in restored.settings_panel.preset_buttons
    assert restored.settings_panel.preset == "블로그 업로드"

    assert panel.delete_user_preset("블로그 업로드")
    assert "블로그 업로드" not in panel.preset_buttons
    assert panel.preset is None and panel.custom_label.isVisible()
    assert "블로그 업로드" not in MainWindow(tmp_path / "settings.json").settings_panel.user_presets


def test_preset_keeps_save_mode(window: MainWindow) -> None:
    """프리셋을 골라도 사용자가 고른 저장 방식은 바뀌지 않는다."""
    panel = window.settings_panel
    panel.save_mode.setCurrentIndex(panel.save_mode.findData("suffix"))
    assert panel.preset == "균형"
    panel.preset_buttons["고화질"].click()
    assert panel.options().save_mode == "suffix"
    assert panel.options().quality == 90


def test_long_edge_follows_presets_without_control(window: MainWindow, tmp_path: Path) -> None:
    """최대 긴 변은 화면에 없고 프리셋 값이 그대로 적용되며, 저장된 직접 값도 오류 없이 쓴다."""
    panel = window.settings_panel
    assert not hasattr(panel, "max_edge")
    for name, edge in (("고화질", None), ("균형", 2560), ("최대 압축", 1920)):
        panel.preset_buttons[name].click()
        assert panel.options().max_long_edge == edge

    path = tmp_path / "old_settings.json"
    path.write_text('{"options": {"quality": 77, "max_long_edge": 1501}}', encoding="utf-8")
    restored = MainWindow(path)
    restored.deleteLater()
    assert restored.settings_panel.options().max_long_edge == 1501
    restored.settings_panel.preset_buttons["균형"].click()
    assert restored.settings_panel.options().max_long_edge == 2560


def test_footer_estimate_and_progress_visibility(
    window: MainWindow, qtbot: QtBot, small_jpeg: Path
) -> None:
    """감소율은 하단 상태줄에 보이고, 진행 막대는 압축 중에만 보인다."""
    assert not window.progress.isVisible()
    _add(window, qtbot, small_jpeg)
    estimate = window.settings_panel.estimate
    assert estimate.isVisible()
    assert estimate.parentWidget() is window.status.parentWidget()
    with qtbot.waitSignal(window.compression_finished, timeout=30000):
        qtbot.mouseClick(window.start_button, Qt.MouseButton.LeftButton)
        assert window.progress.isVisible()
    assert not window.progress.isVisible()


def test_combo_arrow_images_exist(window: MainWindow) -> None:
    """드롭다운 화살표 이미지가 만들어지고 스타일시트에 연결된다."""
    from app.gui.styles import window_style

    style = window_style()
    assert "@ARROW" not in style
    assert "arrow.png" in style and "arrow_disabled.png" in style
