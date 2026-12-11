"""기본·사용자 프리셋과 접을 수 있는 고급 옵션을 편집한다."""

from dataclasses import replace

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.gui import strings
from app.jobs import PRESETS, CompressOptions
from app.settings import Settings, clean_preset_name, same_preset

_EDGE_VALUES = (3840, 2560, 1920, 1280)
_DEFAULT_TARGET_KB = 500
_MAX_TARGET_KB = 1_000_000


class SettingsPanel(QFrame):
    """선택한 프리셋과 고급 옵션을 압축 설정으로 제공한다."""

    options_changed = Signal()
    presets_changed = Signal()

    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        """프리셋 버튼과 고급 설정을 구성하고 이전 값을 복원한다."""
        super().__init__(parent)
        self.setObjectName("card")
        self.setMinimumWidth(310)
        self.setMaximumWidth(330)
        self._applying_preset = False
        self._preset = settings.preset
        self._user_presets: dict[str, CompressOptions] = dict(settings.user_presets)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(17, 17, 17, 17)
        outer.setSpacing(9)
        scroll = QScrollArea()
        scroll.setObjectName("settingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("settingsInner")
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(9)
        title = QLabel(strings.SETTINGS)
        title.setObjectName("sectionTitle")
        layout.addWidget(title)

        self.presets = QButtonGroup(self)
        self.preset_buttons: dict[str, QRadioButton] = {}
        for name in PRESETS:
            button = QRadioButton(name)
            self.presets.addButton(button)
            self.preset_buttons[name] = button
            layout.addWidget(button)
        self.user_preset_box = QVBoxLayout()
        self.user_preset_box.setContentsMargins(0, 0, 0, 0)
        self.user_preset_box.setSpacing(9)
        layout.addLayout(self.user_preset_box)
        self.custom_label = QLabel(strings.CUSTOM_PRESET)
        self.custom_label.setObjectName("customPreset")
        layout.addWidget(self.custom_label, alignment=Qt.AlignmentFlag.AlignLeft)

        preset_actions = QHBoxLayout()
        preset_actions.setSpacing(6)
        self.save_preset_button = QPushButton(strings.SAVE_PRESET)
        self.save_preset_button.clicked.connect(self._ask_save_preset)
        self.delete_preset_button = QPushButton(strings.DELETE_PRESET)
        self.delete_preset_button.clicked.connect(self._ask_delete_preset)
        preset_actions.addWidget(self.save_preset_button)
        preset_actions.addWidget(self.delete_preset_button)
        layout.addLayout(preset_actions)

        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(divider)

        self.advanced = QToolButton()
        self.advanced.setObjectName("advanced")
        self.advanced.setText(strings.ADVANCED)
        self.advanced.setCheckable(True)
        self.advanced.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        layout.addWidget(self.advanced)

        self.advanced_fields = QWidget()
        form = QFormLayout(self.advanced_fields)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(9)
        form.setVerticalSpacing(9)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self.quality = QSlider(Qt.Orientation.Horizontal)
        self.quality.setRange(1, 100)
        self.quality.setAccessibleName(strings.QUALITY)
        self.quality_value = QLabel()
        self.quality_value.setObjectName("qualityValue")
        self.quality_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        quality_row = QHBoxLayout()
        quality_row.addWidget(self.quality, 1)
        quality_row.addWidget(self.quality_value)
        form.addRow(strings.QUALITY, quality_row)

        self.target_enabled = QCheckBox()
        self.target_enabled.setAccessibleName(strings.TARGET_SIZE)
        self.target_enabled.setToolTip(strings.TARGET_HINT)
        self.target_kb = QSpinBox()
        self.target_kb.setRange(1, _MAX_TARGET_KB)
        self.target_kb.setValue(_DEFAULT_TARGET_KB)
        self.target_kb.setSuffix(strings.TARGET_SUFFIX)
        self.target_kb.setAccessibleName(strings.TARGET_SIZE)
        self.target_kb.setToolTip(strings.TARGET_HINT)
        target_row = QHBoxLayout()
        target_row.addWidget(self.target_enabled)
        target_row.addWidget(self.target_kb, 1)
        form.addRow(strings.TARGET_SIZE, target_row)

        self.max_edge = QComboBox()
        self.max_edge.addItem(strings.NO_LIMIT, None)
        for value in _EDGE_VALUES:
            self.max_edge.addItem(f"{value}{strings.PIXELS}", value)
        self.max_edge.addItem(strings.CUSTOM_EDGE, "custom")
        self.custom_edge = QSpinBox()
        self.custom_edge.setRange(1, 2_147_483_647)
        self.custom_edge.setValue(2560)
        self.custom_edge.setSuffix(strings.PIXELS)
        self.custom_edge.setAccessibleName(strings.LONG_EDGE)
        edge_layout = QVBoxLayout()
        edge_layout.setSpacing(5)
        edge_layout.addWidget(self.max_edge)
        edge_layout.addWidget(self.custom_edge)
        form.addRow(strings.LONG_EDGE, edge_layout)

        self.output_format = QComboBox()
        for value, label in strings.FORMAT_CHOICES.items():
            self.output_format.addItem(label, value)
        form.addRow(strings.OUTPUT_FORMAT, self.output_format)

        self.metadata = QComboBox()
        for value, label in strings.METADATA_CHOICES.items():
            self.metadata.addItem(label, value)
        form.addRow(strings.METADATA, self.metadata)
        self.save_mode = QComboBox()
        for value, label in strings.SAVE_CHOICES.items():
            self.save_mode.addItem(label, value)
        form.addRow(strings.SAVE_MODE, self.save_mode)
        self.format_notice = QLabel()
        self.format_notice.setObjectName("notice")
        self.format_notice.setWordWrap(True)
        form.addRow(self.format_notice)
        layout.addWidget(self.advanced_fields)
        layout.addStretch()

        self.estimate = QLabel()
        self.estimate.setObjectName("estimate")
        self.estimate.setWordWrap(True)
        self.estimate.hide()
        outer.addWidget(self.estimate)

        self._rebuild_user_presets()
        self._set_options(settings.options, include_save_mode=True)
        self._check_current_preset()
        self.advanced.setChecked(settings.advanced_open)
        self._toggle_advanced(settings.advanced_open)

        self.presets.buttonClicked.connect(self._select_preset)
        self.advanced.toggled.connect(self._toggle_advanced)
        self.quality.valueChanged.connect(self._option_changed)
        self.target_enabled.toggled.connect(self._option_changed)
        self.target_kb.valueChanged.connect(self._option_changed)
        self.max_edge.currentIndexChanged.connect(self._option_changed)
        self.custom_edge.valueChanged.connect(self._option_changed)
        self.output_format.currentIndexChanged.connect(self._option_changed)
        self.metadata.currentIndexChanged.connect(self._option_changed)
        self.save_mode.currentIndexChanged.connect(self._save_mode_changed)

    @property
    def preset(self) -> str | None:
        """현재 선택한 기본 또는 사용자 프리셋의 이름을 돌려준다."""
        return self._preset

    @property
    def user_presets(self) -> dict[str, CompressOptions]:
        """사용자 프리셋의 복사본을 돌려준다."""
        return dict(self._user_presets)

    def options(self) -> CompressOptions:
        """현재 고급 설정을 압축 옵션으로 변환한다."""
        edge = self.max_edge.currentData()
        return CompressOptions(
            quality=self.quality.value(),
            max_long_edge=self.custom_edge.value() if edge == "custom" else edge,
            output_format=self.output_format.currentData(),
            metadata=self.metadata.currentData(),
            save_mode=self.save_mode.currentData(),
            target_bytes=self.target_kb.value() * 1024 if self.target_enabled.isChecked() else None,
        )

    def set_estimate(self, text: str | None) -> None:
        """예상 감소율 문구를 표시하거나 숨긴다."""
        self.estimate.setText(text or "")
        self.estimate.setVisible(bool(text))

    def save_user_preset(self, name: str) -> str | None:
        """현재 설정을 사용자 프리셋으로 저장하고 실제 이름을 돌려준다."""
        cleaned = clean_preset_name(name)
        if cleaned is None:
            return None
        self._user_presets[cleaned] = replace(self.options(), save_mode="folder")
        self._preset = cleaned
        self._rebuild_user_presets()
        self._check_current_preset()
        self.presets_changed.emit()
        return cleaned

    def delete_user_preset(self, name: str) -> bool:
        """사용자 프리셋을 지운다. 기본 프리셋은 지울 수 없다."""
        if name in PRESETS or name not in self._user_presets:
            return False
        del self._user_presets[name]
        if self._preset == name:
            self._preset = None
        self._rebuild_user_presets()
        self._check_current_preset()
        self.presets_changed.emit()
        return True

    def _all_presets(self) -> dict[str, CompressOptions]:
        """기본 프리셋 뒤에 사용자 프리셋을 붙여 돌려준다."""
        return PRESETS | self._user_presets

    def _rebuild_user_presets(self) -> None:
        """사용자 프리셋 버튼을 현재 목록으로 다시 만든다."""
        for name in [name for name in self.preset_buttons if name not in PRESETS]:
            button = self.preset_buttons.pop(name)
            self.presets.removeButton(button)
            self.user_preset_box.removeWidget(button)
            button.deleteLater()
        for name in self._user_presets:
            button = QRadioButton(name)
            button.setObjectName("userPreset")
            self.presets.addButton(button)
            self.preset_buttons[name] = button
            self.user_preset_box.addWidget(button)

    def _check_current_preset(self) -> None:
        """현재 프리셋에 맞춰 라디오 버튼, 사용자 지정 표시와 삭제 버튼을 맞춘다."""
        checked = self.presets.checkedButton()
        if self._preset in self.preset_buttons:
            self.preset_buttons[self._preset].setChecked(True)
        elif checked is not None:
            self.presets.setExclusive(False)
            checked.setChecked(False)
            self.presets.setExclusive(True)
        self.custom_label.setVisible(self._preset is None)
        self.delete_preset_button.setEnabled(self._preset in self._user_presets)

    def _set_options(self, options: CompressOptions, *, include_save_mode: bool) -> None:
        """프리셋 또는 저장된 설정을 위젯에 반영한다. 프리셋은 저장 방식을 바꾸지 않는다."""
        self._applying_preset = True
        self.quality.setValue(options.quality)
        self.target_enabled.setChecked(options.target_bytes is not None)
        if options.target_bytes is not None:
            self.target_kb.setValue(max(1, round(options.target_bytes / 1024)))
        edge = options.max_long_edge
        if edge is not None and edge not in _EDGE_VALUES:
            self.custom_edge.setValue(edge)
            edge = "custom"
        self.max_edge.setCurrentIndex(self.max_edge.findData(edge))
        index = self.output_format.findData(options.output_format)
        self.output_format.setCurrentIndex(max(0, index))
        self.metadata.setCurrentIndex(self.metadata.findData(options.metadata))
        if include_save_mode:
            self.save_mode.setCurrentIndex(self.save_mode.findData(options.save_mode))
        self._refresh_fields()
        self._applying_preset = False
        self.options_changed.emit()

    def _select_preset(self, button: QAbstractButton) -> None:
        """선택한 프리셋을 고급 설정에 반영한다."""
        name = next(key for key, value in self.preset_buttons.items() if value is button)
        self._preset = name
        self._set_options(self._all_presets()[name], include_save_mode=False)
        self._check_current_preset()

    @Slot()
    def _save_mode_changed(self) -> None:
        """저장 방식은 프리셋과 별개이므로 안내만 갱신한다."""
        self._refresh_fields()
        if not self._applying_preset:
            self.options_changed.emit()

    @Slot()
    def _option_changed(self) -> None:
        """고급 값을 직접 바꾸면 현재 설정을 사용자 지정으로 표시한다."""
        self._refresh_fields()
        if self._applying_preset:
            return
        if self._preset is not None and not same_preset(
            self.options(), self._all_presets()[self._preset]
        ):
            self._preset = None
            self._check_current_preset()
        self.options_changed.emit()

    def _refresh_fields(self) -> None:
        """슬라이더 수치, 직접 입력란, 목표 용량과 포맷 안내를 갱신한다."""
        targeted = self.target_enabled.isChecked()
        self.quality.setEnabled(not targeted)
        self.quality_value.setEnabled(not targeted)
        self.target_kb.setEnabled(targeted)
        self.quality_value.setText(str(self.quality.value()))
        self.custom_edge.setVisible(self.max_edge.currentData() == "custom")
        fmt = self.output_format.currentData()
        notice = ""
        if fmt != "keep" and self.save_mode.currentData() == "overwrite":
            notice = strings.FORMAT_OVERWRITE_NOTICE
        elif fmt == "jpeg":
            notice = strings.JPEG_NOTICE
        elif fmt == "avif":
            notice = strings.AVIF_NOTICE
        self.format_notice.setText(notice)
        self.format_notice.setVisible(bool(notice))

    @Slot()
    def _ask_save_preset(self) -> None:
        """이름을 입력받아 현재 설정을 사용자 프리셋으로 저장한다."""
        name, accepted = QInputDialog.getText(
            self, strings.PRESET_NAME_TITLE, strings.PRESET_NAME_LABEL
        )
        if not accepted:
            return
        cleaned = clean_preset_name(name)
        if cleaned is None:
            QMessageBox.warning(self, strings.PRESET_NAME_TITLE, strings.PRESET_NAME_INVALID)
            return
        if cleaned in self._user_presets and not self._confirm(
            strings.PRESET_REPLACE, strings.REPLACE
        ):
            return
        self.save_user_preset(cleaned)

    @Slot()
    def _ask_delete_preset(self) -> None:
        """선택한 사용자 프리셋을 확인 후 삭제한다."""
        if self._preset in self._user_presets and self._confirm(
            strings.PRESET_DELETE_QUESTION, strings.DELETE
        ):
            self.delete_user_preset(self._preset)

    def _confirm(self, question: str, action: str) -> bool:
        """취소가 기본인 확인 창을 띄운다."""
        dialog = QMessageBox(QMessageBox.Icon.Question, strings.SETTINGS, question, parent=self)
        accept = dialog.addButton(action, QMessageBox.ButtonRole.AcceptRole)
        cancel = dialog.addButton(strings.CANCEL, QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(cancel)
        dialog.exec()
        return dialog.clickedButton() is accept

    @Slot(bool)
    def _toggle_advanced(self, expanded: bool) -> None:
        """고급 설정을 접거나 펼치고 접기 표시를 갱신한다."""
        self.advanced_fields.setVisible(expanded)
        self.advanced.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
