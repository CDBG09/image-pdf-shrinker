"""가상 폴더와 파일로 작업 수집 규칙을 검증한다."""

from pathlib import Path

from app.jobs import CompressOptions, collect_jobs


def test_collect_jobs_filters_and_keeps_relative_paths(tmp_path: Path) -> None:
    """지원 확장자만 수집하고 중복 경로와 기존 결과는 제외한다."""
    folder = tmp_path / "사진 폴더"
    nested = folder / "하위 폴더"
    generated = folder / "Compressed"
    nested.mkdir(parents=True)
    generated.mkdir()
    top = folder / "가상 사진.JPG"
    child = nested / "가상 사진.PNG"
    heic = nested / "sample.HEIC"
    existing = generated / "result.jpg"
    for path in (top, child, heic, existing, folder / "notes.txt", folder / "clip.gif"):
        path.touch()

    options = CompressOptions()
    jobs = collect_jobs([folder, child, existing, generated], options, recursive=True)
    assert [job.input_path for job in jobs] == [top, heic, child]
    assert [job.output_path for job in jobs] == [
        folder / "compressed" / top.name,
        folder / "compressed" / nested.name / "sample.jpg",
        folder / "compressed" / nested.name / child.name,
    ]
    assert [job.input_path for job in collect_jobs([folder], options)] == [top]
    assert [job.input_path for job in collect_jobs([top, top.resolve()], options)] == [top]


def test_collect_jobs_plans_save_modes(tmp_path: Path) -> None:
    """파일 변환과 저장 방식에 맞는 경로를 미리 계산한다."""
    source = tmp_path / "source.jpeg"
    source.touch()
    root = tmp_path / "결과 폴더"
    (converted,) = collect_jobs([source], CompressOptions(output_format="webp"), output_root=root)
    (suffix,) = collect_jobs([source], CompressOptions(save_mode="suffix"), output_root=root)
    (overwrite,) = collect_jobs([source], CompressOptions(save_mode="overwrite"), output_root=root)
    assert converted.output_path == root / "source.webp"
    assert suffix.output_path == source.with_stem("source_compressed")
    assert overwrite.output_path == source
