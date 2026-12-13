"""상황별 테스트에서 찾은 문제(쓰기 금지 폴더, 16비트, 큰 이미지 등)의 재발을 막는다."""

import errno
import os
import struct
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from app.engine import pipeline, reader, writer
from app.engine.encoder import encode
from app.engine.models import CompressOptions
from app.engine.pipeline import FILE_IN_USE, METADATA_WARNING, PATH_TOO_LONG, compress_file
from app.engine.reader import TOO_LARGE_MESSAGE
from app.engine.transform import ImageMetadata
from app.jobs import collect_jobs


def _gray16(path: Path, width: int = 400, height: int = 50) -> Path:
    """왼쪽 0에서 오른쪽 65535까지 밝아지는 16비트 회색조 PNG를 만든다."""
    row = b"".join(struct.pack("<H", x * 65535 // (width - 1)) for x in range(width))
    Image.frombytes("I;16", (width, height), row * height).save(path)
    return path


def test_unwritable_folder_fails_instead_of_hanging(
    small_jpeg: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """임시 파일을 만들 권한이 없으면 무한히 재시도하지 않고 바로 실패한다."""
    calls = []

    def deny(path: str, *args: object) -> int:
        calls.append(path)
        raise PermissionError(errno.EACCES, "access denied", path)

    monkeypatch.setattr(writer.os, "open", deny)
    original = small_jpeg.read_bytes()
    result = compress_file(small_jpeg, CompressOptions(quality=30, save_mode="suffix"))
    assert result.error == "파일을 읽거나 저장할 권한이 없습니다."
    assert len(calls) == 1
    assert small_jpeg.read_bytes() == original


def test_temp_file_retries_only_name_collisions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """이름이 겹칠 때만 다시 시도하고 결국 새 이름으로 만든다."""
    real_open = os.open
    attempts = []

    def collide_twice(path: str, *args: object) -> int:
        attempts.append(path)
        if len(attempts) <= 2:
            raise FileExistsError(errno.EEXIST, "exists", path)
        return real_open(path, *args)

    monkeypatch.setattr(writer.os, "open", collide_twice)
    descriptor, path = writer.create_temp_file(tmp_path)
    os.close(descriptor)
    assert len(attempts) == 3
    assert path.parent == tmp_path and path.is_file()


@pytest.mark.parametrize("fmt", ["JPEG", "WEBP", "AVIF"])
def test_16bit_gray_keeps_brightness_in_lossy_formats(tmp_path: Path, fmt: str) -> None:
    """16비트 회색조를 손실 포맷으로 바꿔도 하얗게 잘리지 않고 밝기 순서를 유지한다."""
    with Image.open(_gray16(tmp_path / "scan16.png")) as source:
        data = encode(source, fmt, 95, ImageMetadata())
    with Image.open(BytesIO(data)) as image:
        gray = image.convert("L")
        values = [gray.getpixel((x, 25)) for x in (0, 100, 200, 300, 399)]
    assert values[0] < 10 and values[-1] > 245
    assert 50 < values[1] < 80 and 115 < values[2] < 140 and 180 < values[3] < 205


def test_16bit_png_stays_16bit_when_kept(tmp_path: Path) -> None:
    """PNG로 그대로 저장할 때는 16비트 값을 유지한다."""
    source = _gray16(tmp_path / "scan16.png", 3000)
    result = compress_file(source, CompressOptions(save_mode="suffix"))
    assert result.error is None
    with Image.open(result.output_path) as image:
        assert image.mode.startswith("I")
        assert image.getpixel((image.width - 1, 0)) > 65000


def test_pixel_limit_allows_200mp_phone_photos() -> None:
    """2억 화소 휴대폰 사진(16320x12240)은 Pillow 거부 한도(설정값의 2배) 안에 있다."""
    assert Image.MAX_IMAGE_PIXELS == reader.MAX_IMAGE_PIXELS
    assert 16320 * 12240 <= 2 * reader.MAX_IMAGE_PIXELS


def test_too_large_image_has_its_own_message(
    small_jpeg: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """한도를 넘는 이미지는 손상 파일이 아니라 너무 크다고 안내한다."""
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10)
    result = compress_file(small_jpeg, CompressOptions())
    assert result.error == TOO_LARGE_MESSAGE


def _noisy(path: Path, fmt: str, size: tuple[int, int] = (300, 200)) -> Path:
    """잘 압축되지 않는 노이즈 이미지를 저장한다."""
    Image.effect_noise(size, 40).convert("RGB").save(path, fmt)
    return path


def test_bmp_is_saved_as_png_when_kept(tmp_path: Path) -> None:
    """BMP는 원본 유지일 때 PNG로 바꿔 무손실로 줄이고 엉뚱한 경고를 띄우지 않는다."""
    source = _noisy(tmp_path / "스캔.bmp", "BMP")
    jobs = collect_jobs([source], CompressOptions())
    assert jobs[0].output_path.suffix == ".png"
    result = compress_file(source, CompressOptions(max_long_edge=None))
    assert result.error is None
    assert not result.used_original and result.output_path.suffix == ".png"
    assert result.output_bytes < result.input_bytes
    with Image.open(result.output_path) as out, Image.open(source) as src:
        assert out.format == "PNG" and out.tobytes() == src.convert("RGB").tobytes()


def test_bmp_copy_has_no_metadata_warning(tmp_path: Path) -> None:
    """BMP에는 EXIF가 없으므로 원본을 복사해도 메타데이터 경고를 띄우지 않는다."""
    source = tmp_path / "random.bmp"
    Image.frombytes("RGB", (64, 64), os.urandom(64 * 64 * 3)).save(source)
    result = compress_file(source, CompressOptions())
    assert result.used_original
    assert result.warning is None or METADATA_WARNING not in result.warning


def test_bmp_overwrite_explains_format_change(tmp_path: Path) -> None:
    """덮어쓰기는 포맷을 바꿀 수 없으므로 BMP 원본을 건드리지 않고 이유를 알린다."""
    source = _noisy(tmp_path / "scan.bmp", "BMP")
    original = source.read_bytes()
    result = compress_file(source, CompressOptions(save_mode="overwrite"))
    assert result.error == "포맷을 바꾸려면 별도 폴더 또는 접미사로 저장하세요."
    assert source.read_bytes() == original


def test_user_folder_named_compressed_is_collected(tmp_path: Path) -> None:
    """위쪽에 사용자가 만든 'Compressed' 폴더가 있어도 사진을 빠뜨리지 않는다."""
    album = tmp_path / "Compressed" / "2024 여행"
    album.mkdir(parents=True)
    photo = _noisy(album / "바다.jpg", "JPEG")
    assert len(collect_jobs([album], CompressOptions())) == 1
    assert len(collect_jobs([photo], CompressOptions())) == 1


def test_program_output_folder_is_still_skipped(tmp_path: Path) -> None:
    """이 프로그램이 만든 compressed 폴더의 결과는 다시 넣어도 처리하지 않는다."""
    output = tmp_path / "compressed"
    output.mkdir()
    result = _noisy(output / "a.jpg", "JPEG")
    assert collect_jobs([output], CompressOptions()) == []
    assert collect_jobs([result], CompressOptions()) == []
    _noisy(tmp_path / "b.jpg", "JPEG")
    assert [job.input_path.name for job in collect_jobs([tmp_path], CompressOptions())] == ["b.jpg"]


@pytest.mark.parametrize(
    ("name", "fmt", "out_suffix"),
    [
        ("a.avif", "AVIF", ".avif"),
        ("b.jfif", "JPEG", ".jfif"),
        ("c.jpe", "JPEG", ".jpe"),
        ("d.tif", "TIFF", ".png"),
        ("e.tiff", "TIFF", ".png"),
    ],
)
def test_more_input_extensions(tmp_path: Path, name: str, fmt: str, out_suffix: str) -> None:
    """AVIF·JFIF·JPE·TIFF도 목록에 넣고 압축한다. TIFF는 PNG로 저장한다."""
    source = _noisy(tmp_path / name, fmt, (1200, 800))
    jobs = collect_jobs([tmp_path], CompressOptions())
    assert [job.input_path for job in jobs] == [source]
    result = compress_file(source, CompressOptions())
    assert result.error is None
    assert result.output_path.suffix == (source.suffix if result.used_original else out_suffix)


def test_multi_page_tiff_is_rejected_with_clear_message(tmp_path: Path) -> None:
    """여러 페이지 TIFF는 움직이는 이미지와 같이 건너뛰고 이유를 알린다."""
    pages = [Image.new("RGB", (50, 50), color) for color in ("red", "blue")]
    source = tmp_path / "pages.tif"
    pages[0].save(source, save_all=True, append_images=pages[1:])
    result = compress_file(source, CompressOptions())
    assert result.error == "움직이는 이미지나 여러 페이지(프레임) 이미지는 지원하지 않습니다."


def test_locked_file_message(small_jpeg: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """다른 프로그램이 잠근 파일은 권한 문제가 아니라 사용 중이라고 안내한다."""

    def locked(path: Path) -> None:
        error = PermissionError(errno.EACCES, "used by another process", str(path))
        error.winerror = 32  # type: ignore[attr-defined]
        raise error

    monkeypatch.setattr(pipeline, "load_image", locked)
    assert compress_file(small_jpeg, CompressOptions()).error == FILE_IN_USE


def test_long_output_path_message(small_jpeg: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """저장 경로가 260자를 넘어 실패하면 경로가 길다고 안내한다."""
    deep = small_jpeg.parent / ("긴폴더" * 100)

    def plan(source: Path, *args: object) -> Path:
        return deep / source.name

    def missing(data: bytes, job: object) -> None:
        raise FileNotFoundError(errno.ENOENT, "not found")

    monkeypatch.setattr(pipeline, "plan_output_path", plan)
    monkeypatch.setattr(pipeline, "write_result", missing)
    assert compress_file(small_jpeg, CompressOptions()).error == PATH_TOO_LONG


def test_missing_input_keeps_old_message(tmp_path: Path) -> None:
    """입력 파일이 없을 때는 기존 안내를 그대로 쓴다."""
    result = compress_file(tmp_path / "없음.jpg", CompressOptions())
    assert result.error == "입력 파일이나 저장 경로를 찾을 수 없습니다."
