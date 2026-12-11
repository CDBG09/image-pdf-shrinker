"""이미지 작업 관리 패키지."""

from app.engine.models import CompressOptions, Job, JobStatus, MetadataMode, Result, SaveMode
from app.engine.pipeline import compress_file
from app.engine.presets import PRESETS
from app.engine.reader import register_image_formats
from app.jobs.collector import INPUT_FORMATS, collect_jobs
from app.jobs.manager import JobManager, Summary
from app.jobs.preview import ImagePreview, load_preview

__all__ = [
    "INPUT_FORMATS",
    "PRESETS",
    "CompressOptions",
    "ImagePreview",
    "Job",
    "JobManager",
    "JobStatus",
    "MetadataMode",
    "Result",
    "SaveMode",
    "Summary",
    "collect_jobs",
    "compress_file",
    "load_preview",
    "register_image_formats",
]
