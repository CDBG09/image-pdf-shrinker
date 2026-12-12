"""이미지 작업 관리 패키지."""

from app.engine.models import CompressOptions, Job, JobStatus, MetadataMode, Result, SaveMode
from app.engine.pipeline import (
    METADATA_WARNING,
    compress_file,
    compress_to_target,
    estimate_file,
)
from app.engine.presets import PRESETS
from app.engine.reader import UnsupportedImageError, register_image_formats
from app.jobs.collector import INPUT_FORMATS, collect_jobs
from app.jobs.manager import JobManager, Summary
from app.jobs.preview import DisplayImage, ImagePreview, load_display_image, load_preview

__all__ = [
    "INPUT_FORMATS",
    "METADATA_WARNING",
    "PRESETS",
    "CompressOptions",
    "DisplayImage",
    "ImagePreview",
    "Job",
    "JobManager",
    "JobStatus",
    "MetadataMode",
    "Result",
    "SaveMode",
    "Summary",
    "UnsupportedImageError",
    "collect_jobs",
    "compress_file",
    "compress_to_target",
    "estimate_file",
    "load_display_image",
    "load_preview",
    "register_image_formats",
]
