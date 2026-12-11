"""기본 압축 프리셋을 정의한다."""

from app.engine.models import CompressOptions

PRESETS = {
    "고화질": CompressOptions(quality=90, max_long_edge=None),
    "균형": CompressOptions(),
    "최대 압축": CompressOptions(quality=70, max_long_edge=1920),
}
