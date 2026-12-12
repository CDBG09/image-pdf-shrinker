"""압축 대기 목록과 파일별 결과를 테이블 모델로 노출한다."""

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap

from app.gui import strings
from app.jobs import METADATA_WARNING, CompressOptions, ImagePreview, Job, JobStatus, Result

_NAME = 1
_STATUS = 6
_STATE_COLORS = {"done": "#006453", "failed": "#a22c38", "running": "#075c84"}
_WARNING_COLOR = "#8a5a00"
_ROOT_INDEX = QModelIndex()


@dataclass
class FileRow:
    """선택 경로, 계획된 저장 폴더, 미리보기와 현재 상태."""

    key: Path
    source: Job
    input_bytes: int | None = None
    dimensions: tuple[int, int] | None = None
    thumbnail: QIcon | None = None
    status: JobStatus = "pending"
    result: Result | None = None


class FileTableModel(QAbstractTableModel):
    """메인 스레드에서 파일 목록 상태를 관리한다."""

    def __init__(self) -> None:
        """빈 파일 목록을 만든다."""
        super().__init__()
        self._rows: list[FileRow] = []
        self._indices: dict[Path, int] = {}

    def rowCount(self, parent: QModelIndex = _ROOT_INDEX) -> int:
        """표의 파일 수를 돌려준다."""
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = _ROOT_INDEX) -> int:
        """표의 열 수를 돌려준다."""
        return 0 if parent.isValid() else len(strings.HEADERS)

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> str | Qt.AlignmentFlag | None:
        """파일 표의 가로 열 이름을 표시한다."""
        if orientation != Qt.Orientation.Horizontal or not 0 <= section < len(strings.HEADERS):
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return strings.HEADERS[section]
        if role == Qt.ItemDataRole.TextAlignmentRole and section == _NAME:
            return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        """표의 행, 썸네일 및 상태 도구 설명을 제공한다."""
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        column = index.column()
        if role == Qt.ItemDataRole.DecorationRole:
            return row.thumbnail if column == 0 else None
        warned = row.status == "done" and row.result is not None and bool(row.result.warning)
        if role == Qt.ItemDataRole.ForegroundRole and column == _STATUS:
            if warned:
                return QColor(_WARNING_COLOR)
            if row.status in _STATE_COLORS:
                return QColor(_STATE_COLORS[row.status])
        if role == Qt.ItemDataRole.TextAlignmentRole and column != _NAME:
            return Qt.AlignmentFlag.AlignCenter
        if role == Qt.ItemDataRole.ToolTipRole:
            if column == _STATUS and row.result is not None:
                if row.result.error:
                    return row.result.error
                warning = row.result.warning or ""
                notes = [warning] if warning else []
                # 메타데이터 경고가 이미 원본 사용을 알리므로 같은 안내를 반복하지 않는다.
                if row.result.used_original and METADATA_WARNING not in warning:
                    notes.append(strings.ORIGINAL_USED)
                if self.compare_paths(index.row()) is not None:
                    notes.append(strings.COMPARE_TOOLTIP)
                return "\n".join(notes) or None
            if column == _NAME:
                name = strings.file_name(row.source.input_path.name)
                if self.compare_paths(index.row()) is not None:
                    return f"{name}\n{strings.COMPARE_TOOLTIP}"
                return name
        if role != Qt.ItemDataRole.DisplayRole:
            return None

        result = row.result if row.status == "done" else None
        return (
            "",
            strings.file_name(row.source.input_path.name),
            strings.dimensions(row.dimensions),
            strings.file_size(row.input_bytes),
            strings.file_size(result.output_bytes if result else None),
            f"{result.ratio:.1%}" if result else strings.MISSING,
            strings.DONE_WITH_WARNING if warned else strings.JOB_STATES[row.status],
        )[column]

    def existing_keys(self) -> set[Path]:
        """다른 경로로 이미 추가한 입력을 찾는 데 사용할 경로 집합."""
        return {row.key for row in self._rows}

    def append_inputs(self, entries: list[tuple[Path, Job]]) -> None:
        """배경 스캔에서 발견한 새 작업을 목록에 추가한다."""
        if not entries:
            return
        start = len(self._rows)
        self.beginInsertRows(QModelIndex(), start, start + len(entries) - 1)
        for key, source in entries:
            self._indices[source.input_path] = len(self._rows)
            self._rows.append(FileRow(key, source))
        self.endInsertRows()

    def set_preview(self, path: Path, preview: ImagePreview, image: QImage) -> None:
        """배경에서 읽은 크기와 썸네일을 해당 행에 적용한다."""
        index = self._indices.get(path)
        if index is None:
            return
        row = self._rows[index]
        row.input_bytes = preview.input_bytes
        row.dimensions = preview.dimensions
        if not image.isNull():
            row.thumbnail = QIcon(QPixmap.fromImage(image))
        self._notify_row(index)

    def remove_selected(self, indices: list[int]) -> None:
        """선택 행만 제거하고 인덱스를 다시 구성한다."""
        for index in sorted(set(indices), reverse=True):
            self.beginRemoveRows(QModelIndex(), index, index)
            del self._rows[index]
            self.endRemoveRows()
        self._indices = {row.source.input_path: index for index, row in enumerate(self._rows)}

    def clear(self) -> None:
        """파일 시스템을 수정하지 않고 화면의 대기 목록을 비운다."""
        self.beginResetModel()
        self._rows.clear()
        self._indices.clear()
        self.endResetModel()

    def prepare_jobs(self, options: CompressOptions) -> list[Job]:
        """현재 선택과 폴더의 상대 구조를 유지해 압축 작업을 만든다."""
        if self._rows:
            for row in self._rows:
                row.status = "pending"
                row.result = None
            self.dataChanged.emit(self.index(0, 4), self.index(len(self._rows) - 1, _STATUS))
        return [Job(row.source.input_path, row.source.output_path, options) for row in self._rows]

    def mark_job(self, path: Path, status: JobStatus, result: Result | None = None) -> None:
        """JobManager가 전달한 상태와 실제 출력 경로를 기록한다."""
        index = self._indices.get(path)
        if index is None:
            return
        row = self._rows[index]
        row.status = status
        row.result = result
        if result is not None and (result.input_bytes or row.input_bytes is None):
            row.input_bytes = result.input_bytes if result.input_bytes else None
        self._notify_row(index)

    def first_input(self) -> Path | None:
        """예상 감소율 계산에 쓸 첫 번째 파일 경로."""
        return self._rows[0].source.input_path if self._rows else None

    def compare_paths(self, index: int) -> tuple[Path, Path, Result] | None:
        """완료된 행의 원본, 결과 경로와 결과를 돌려준다. 비교할 수 없으면 None."""
        if not 0 <= index < len(self._rows):
            return None
        row = self._rows[index]
        result = row.result
        if row.status != "done" or result is None or result.output_path is None:
            return None
        if result.output_path == row.source.input_path:
            return None
        return row.source.input_path, result.output_path, result

    def result_folder(self, selected_rows: list[int]) -> Path | None:
        """선택한 성공 결과 또는 목록의 첫 성공 결과가 있는 폴더를 고른다."""
        for index in [*selected_rows, *range(len(self._rows))]:
            result = self._rows[index].result
            if result is not None and result.output_path is not None:
                return result.output_path.parent
        return None

    def _notify_row(self, index: int) -> None:
        """행 전체의 데이터가 바뀌었음을 알린다."""
        self.dataChanged.emit(self.index(index, 0), self.index(index, _STATUS))
