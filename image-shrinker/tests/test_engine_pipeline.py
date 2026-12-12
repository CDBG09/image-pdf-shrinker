"""실제 가상 이미지로 압축 파이프라인과 원본 보존을 검증한다."""

from dataclasses import replace
from pathlib import Path

import pytest
from PIL import ExifTags, Image
from PIL.TiffImagePlugin import IFDRational

from app.engine.models import CompressOptions, MetadataMode, SaveMode
from app.engine.pipeline import METADATA_WARNING, compress_file, estimate_file
from app.engine.presets import PRESETS


def test_balanced_compresses_photo(photo_jpeg: Path) -> None:
    """기본 설정으로 12MP 샘플을 60% 이상 줄인다."""
    result = compress_file(photo_jpeg, PRESETS["균형"])
    assert result.error is None
    assert result.ratio >= 0.60
    assert result.output_path == photo_jpeg.parent / "compressed" / photo_jpeg.name
    assert result.output_bytes == result.output_path.stat().st_size
    assert result.elapsed_ms > 0
    with Image.open(result.output_path) as image:
        assert image.size == (2560, 1920)


@pytest.mark.parametrize("policy", ["strip_all", "strip_gps", "keep"])
def test_pipeline_orientation_and_metadata(oriented_jpeg: Path, policy: MetadataMode) -> None:
    """방향을 먼저 반영하고 저장된 파일에 메타데이터 정책을 적용한다."""
    result = compress_file(oriented_jpeg, CompressOptions(metadata=policy))
    assert result.error is None
    assert result.output_path is not None
    assert not result.used_original
    with Image.open(result.output_path) as image:
        assert image.size == (80, 120)
        exif = image.getexif()
        if policy == "strip_all":
            assert not exif
        else:
            assert exif[ExifTags.Base.Orientation] == 1
            assert exif[ExifTags.Base.Make] == "Sample Camera"
            assert (ExifTags.IFD.GPSInfo in exif) == (policy == "keep")


@pytest.mark.parametrize("mode", ["folder", "suffix"])
def test_non_overwrite_modes_preserve_original(small_jpeg: Path, mode: SaveMode) -> None:
    """별도 저장은 원본 바이트와 수정 시각을 유지한다."""
    original = small_jpeg.read_bytes()
    modified = small_jpeg.stat().st_mtime_ns
    result = compress_file(small_jpeg, CompressOptions(save_mode=mode))
    assert result.error is None
    assert result.output_path == (
        small_jpeg.parent / "compressed" / "small.jpg"
        if mode == "folder"
        else small_jpeg.with_name("small_compressed.jpg")
    )
    assert small_jpeg.read_bytes() == original
    assert small_jpeg.stat().st_mtime_ns == modified
    with Image.open(result.output_path) as image:
        assert image.size == (800, 600)


def test_already_optimized_jpeg_uses_original(tmp_path: Path) -> None:
    """같은 크기가 나온 JPEG의 원본 바이트를 복사한다."""
    source = tmp_path / "optimized.jpg"
    Image.new("RGB", (80, 60), "green").save(source, quality=30, optimize=True, progressive=True)
    options = CompressOptions(quality=30)
    result = compress_file(source, options)
    assert result.error is None
    assert result.output_path is not None
    assert result.used_original
    assert result.ratio == 0
    assert result.output_path.read_bytes() == source.read_bytes()


def test_overwrite_only_when_smaller(small_jpeg: Path) -> None:
    """덮어쓰기는 작은 결과를 교체하고 이후 동일 크기의 결과는 그대로 둔다."""
    options = CompressOptions(save_mode="overwrite", max_long_edge=200)
    first = compress_file(small_jpeg, options)
    assert first.error is None and first.ratio > 0
    assert first.output_path == small_jpeg
    modified = small_jpeg.stat().st_mtime_ns
    with Image.open(small_jpeg) as image:
        assert image.size == (200, 150)
    second = compress_file(small_jpeg, replace(options, quality=100))
    assert second.error is None and second.used_original
    assert small_jpeg.stat().st_mtime_ns == modified
    assert list(small_jpeg.parent.iterdir()) == [small_jpeg]


def test_korean_path_and_unique_output(korean_path_jpeg: Path) -> None:
    """사용자 지정 폴더가 입력 폴더와 같아도 원본을 건드리지 않는다."""
    original = korean_path_jpeg.read_bytes()
    options = CompressOptions()
    first = compress_file(korean_path_jpeg, options, output_root=korean_path_jpeg.parent)
    second = compress_file(korean_path_jpeg, options, output_root=korean_path_jpeg.parent)
    assert first.output_path == korean_path_jpeg.with_stem("작은 사진 (1)")
    assert second.output_path == korean_path_jpeg.with_stem("작은 사진 (2)")
    assert korean_path_jpeg.read_bytes() == original


def test_corrupt_file_returns_error(corrupt_jpeg: Path) -> None:
    """디코딩 오류에는 경로가 없고 결과 파일도 생기지 않는다."""
    result = compress_file(corrupt_jpeg, CompressOptions())
    assert result.error == "손상되었거나 지원하지 않는 이미지입니다."
    assert result.input_bytes == corrupt_jpeg.stat().st_size
    assert result.output_bytes == 0
    assert result.output_path is None
    assert not (corrupt_jpeg.parent / "compressed").exists()


def test_heic_to_jpeg(heic_image: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """부모 프로세스에서 HEIF를 등록하지 않아도 JPEG로 변환한다."""
    monkeypatch.delitem(Image.OPEN, "HEIF", raising=False)
    with heic_image.open("ab") as stream:
        stream.write((8200).to_bytes(4, "big") + b"free" + bytes(8192))
    result = compress_file(heic_image, CompressOptions())
    assert result.error is None
    assert result.output_path is not None
    assert result.output_path.suffix == ".jpg"
    with Image.open(result.output_path) as image:
        assert image.format == "JPEG"
    assert heic_image.is_file()


def test_format_change_with_overwrite_is_rejected(small_jpeg: Path) -> None:
    """형식 변경을 요청하면 원본 확장자에 다른 형식의 데이터를 쓰지 않는다."""
    original = small_jpeg.read_bytes()
    result = compress_file(small_jpeg, CompressOptions(save_mode="overwrite", output_format="webp"))
    assert result.error == "포맷을 바꾸려면 별도 폴더 또는 접미사로 저장하세요."
    assert small_jpeg.read_bytes() == original


def test_multi_picture_jpeg_is_compressed(tmp_path: Path) -> None:
    """보조 이미지가 있는 JPEG도 실패 없이 .jpg로 압축한다."""
    path = tmp_path / "IMG_0001.jpg"
    primary = Image.effect_noise((1600, 1200), 60).convert("RGB")
    primary.save(
        path, format="MPO", save_all=True, append_images=[primary.resize((320, 240))], quality=95
    )
    result = compress_file(path, CompressOptions())
    assert result.error is None
    assert result.output_path == tmp_path / "compressed" / "IMG_0001.jpg"
    with Image.open(result.output_path) as image:
        assert image.format == "JPEG" and image.size == (1600, 1200)


def _optimized_gps_jpeg(path: Path) -> Path:
    """다시 압축해도 작아지지 않도록 낮은 품질로 저장한 가상 GPS JPEG를 만든다."""
    exif = Image.Exif()
    exif[ExifTags.Base.Make] = "Sample Camera"
    zero = (IFDRational(0), IFDRational(0), IFDRational(0))
    exif[ExifTags.IFD.GPSInfo] = {
        ExifTags.GPS.GPSLatitudeRef: "N",
        ExifTags.GPS.GPSLatitude: zero,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (80, 60), "green").save(path, quality=30, optimize=True, exif=exif)
    return path


@pytest.mark.parametrize("mode", ["folder", "overwrite"])
@pytest.mark.parametrize("policy", ["strip_all", "strip_gps", "keep"])
def test_original_with_metadata_strip_warns(
    tmp_path: Path, mode: SaveMode, policy: MetadataMode
) -> None:
    """원본을 그대로 쓰면 요청한 메타데이터 제거가 빠졌다고 경고한다."""
    source = _optimized_gps_jpeg(tmp_path / "가상 사진 폴더" / "위치.jpg")
    options = CompressOptions(quality=100, max_long_edge=None, metadata=policy, save_mode=mode)
    result = compress_file(source, options)
    assert result.error is None and result.used_original
    with Image.open(result.output_path) as image:
        assert ExifTags.IFD.GPSInfo in image.getexif()
    if policy == "keep":
        assert result.warning is None
    else:
        assert result.warning == METADATA_WARNING
    estimate = estimate_file(source, options)
    assert estimate.used_original and estimate.warning == result.warning


def test_compressed_result_has_no_metadata_warning(oriented_jpeg: Path) -> None:
    """실제로 다시 인코딩한 결과에는 메타데이터 경고를 붙이지 않는다."""
    result = compress_file(oriented_jpeg, CompressOptions(metadata="strip_gps"))
    assert not result.used_original and result.warning is None
