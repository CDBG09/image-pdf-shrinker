"""기본 프리셋과 접을 수 있는 고급 옵션을 편집한다."""

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QRadioButton,
    QSlider,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.gui import strings
from app.jobs import PRESETS, CompressOptions
from app.settings import Settings

_EDGE_VALUES = (3840, 2560, 1920, 1280)


class SettingsPanel(QFrame):
    """선택한 프리셋과 고급 옵션을 압축 설정으로 제공한다."""

    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        """프리셋 버튼과 고급 설정을 구성하고 이전 값을 복원한다."""
        super().__init__(parent)
        self.setObjectName("card")
        self.setMinimumWidth(264)
        self.setMaximumWidth(310)
        self._applying_preset = False
        self._preset = settings.preset

        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 17, 17, 17)
        layout.setSpacing(11)
        title = QLabel(strings.SETTINGS)
        title.setObjectName("sectionTitle")
        layout.addWidget(title)

        self.presets = QButtonGroup(self)
        self.preset_buttons = {}
        for name in PRESETS:
            button = QRadioButton(name)
            self.presets.addButton(button)
            self.preset_buttons[name] = button
            layout.addWidget(button)
        self.custom_label = QLabel(strings.CUSTOM_PRESET)
        self.custom_label.setObjectName("customPreset")
        layout.addWidget(self.custom_label, alignment=Qt.AlignmentFlag.AlignLeft)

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
        form.setVerticalSpacing(10)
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

        self.metadata = QComboBox()
        for value, label in strings.METADATA_CHOICES.items():
            self.metadata.addItem(label, value)
        form.addRow(strings.METADATA, self.metadata)
        self.save_mode = QComboBox()
        for value, label in strings.SAVE_CHOICES.items():
            self.save_mode.addItem(label, value)
        form.addRow(strings.SAVE_MODE, self.save_mode)
        layout.addWidget(self.advanced_fields)
        layout.addStretch()

        self._set_options(settings.options)
        if settings.preset in self.preset_buttons:
            self.preset_buttons[settings.preset].setChecked(True)
        self.custom_label.setVisible(settings.preset is None)
        self.advanced.setChecked(settings.advanced_open)
        self._toggle_advanced(settings.advanced_open)

        self.presets.buttonClicked.connect(self._select_preset)
        self.advanced.toggled.connect(self._toggle_advanced)
        self.quality.valueChanged.connect(self._option_changed)
        self.max_edge.currentIndexChanged.connect(self._option_changed)
        self.custom_edge.valueChanged.connect(self._option_changed)
        self.metadata.currentIndexChanged.connect(self._option_changed)
        self.save_mode.currentIndexChanged.connect(self._option_changed)

    @property
    def preset(self) -> str | None:
        """현재 선택한 기본 프리셋의 이름을 돌려준다."""
        return self._preset

    def options(self) -> CompressOptions:
        """현재 고급 설정을 압축 옵션으로 변환한다."""
        edge = self.max_edge.currentData()
        return CompressOptions(
            quality=self.quality.value(),
            max_long_edge=self.custom_edge.value() if edge == "custom" else edge,
            metadata=self.metadata.currentData(),
            save_mode=self.save_mode.currentData(),
        )

    def _set_options(self, options: CompressOptions) -> None:
        """프리셋 또는 저장된 설정을 위젯에 반영한다."""
        self._applying_preset = True
        self.quality.setValue(options.quality)
        edge = options.max_long_edge
        if edge is not None and edge not in _EDGE_VALUES:
            self.custom_edge.setValue(edge)
            edge = "custom"
        self.max_edge.setCurrentIndex(self.max_edge.findData(edge))
        self.metadata.setCurrentIndex(self.metadata.findData(options.metadata))
        self.save_mode.setCurrentIndex(self.save_mode.findData(options.save_mode))
        self._refresh_fields()
        self._applying_preset = False

    def _select_preset(self, button: QRadioButton) -> None:
        """선택한 기본 프리셋을 고급 설정에 반영한다."""
        self._preset = button.text()
        self.custom_label.hide()
        self._set_options(PRESETS[self._preset])

    @Slot()
    def _option_changed(self) -> None:
        """고급 값을 직접 바꾸면 현재 설정을 사용자 지정으로 표시한다."""
        self._refresh_fields()
        if self._applying_preset or self._preset is None:
            return
        checked = self.presets.checkedButton()
        if checked is not None:
            self.presets.setExclusive(False)
            checked.setChecked(False)
            self.presets.setExclusive(True)
        self._preset = None
        self.custom_label.show()

    def _refresh_fields(self) -> None:
        """슬라이더 수치와 직접 입력란을 갱신한다."""
        self.quality_value.setText(str(self.quality.value()))
        self.custom_edge.setVisible(self.max_edge.currentData() == "custom")

    @Slot(bool)
    def _toggle_advanced(self, expanded: bool) -> None:
        """고급 설정을 접거나 펼치고 접기 표시를 갱신한다."""
        self.advanced_fields.setVisible(expanded)
        self.advanced.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
