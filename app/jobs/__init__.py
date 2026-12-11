"""이미지 작업 관리 패키지."""

from app.engine.models import CompressOptions, Job, Result
from app.engine.pipeline import compress_file
from app.engine.presets import PRESETS
from app.engine.reader import register_image_formats
from app.jobs.collector import collect_jobs
from app.jobs.manager import JobManager, Summary

__all__ = [
    "PRESETS",
    "CompressOptions",
    "Job",
    "JobManager",
    "Result",
    "Summary",
    "collect_jobs",
    "compress_file",
    "register_image_formats",
]
