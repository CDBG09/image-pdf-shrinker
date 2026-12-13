"""PDF 압축 결과와 원본 보호를 검증한다."""

import hashlib
import sys
import zlib
from io import BytesIO
from pathlib import Path

import pikepdf
import pytest
from pikepdf import Array, Dictionary, Name, String
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from pdf_shrinker.engine import PRESETS, _recompress_image, _target_size, compress


# 가상 사진(2400x1800px)은 450x337.5pt(6.25x4.6875in)로 그려진다. 150dpi면 938x704px.
@pytest.mark.parametrize(("preset_index", "width", "height"), [(1, 2400, 1800), (2, 938, 704)])
def test_compress_preserves_document(
    sample_pdf: Path, preset_index: int, width: int, height: int
) -> None:
    """텍스트 스트림, 페이지 크기, 링크, 책갈피와 원본을 보존한다."""
    original = sample_pdf.read_bytes()
    result = compress(sample_pdf, PRESETS[preset_index])
    assert result.output is not None, result.message
    assert result.output.name == "압축 시험_압축.pdf"
    assert result.output.stat().st_size == result.output_bytes < len(original)
    assert sample_pdf.read_bytes() == original
    with pikepdf.open(sample_pdf) as before, pikepdf.open(result.output) as after:
        assert len(after.pages) == 2
        for old_page, new_page in zip(before.pages, after.pages, strict=True):
            assert new_page.MediaBox == old_page.MediaBox
            assert new_page.Contents.read_bytes() == old_page.Contents.read_bytes()
        assert after.pages[0].Annots[0].A.URI == before.pages[0].Annots[0].A.URI
        assert after.Root.Outlines.First.Title == before.Root.Outlines.First.Title
        assert after.docinfo["/Title"] == before.docinfo["/Title"]
        image = next(iter(after.pages[0].get_images().values()))
        assert image.Width == width
        assert image.Height == height


def test_lossless_keeps_image(sample_pdf: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """무손실 모드에서 JPEG 픽셀과 크기를 유지한다."""
    # 샘플은 무손실로 1% 미만 줄어 최소 절감 기준을 끄고 결과 내용만 본다.
    monkeypatch.setattr("pdf_shrinker.engine.MIN_SAVING_RATIO", 0)
    result = compress(sample_pdf, PRESETS[0])
    assert result.output is not None, result.message
    with pikepdf.open(sample_pdf) as before, pikepdf.open(result.output) as after:
        old_image = next(iter(before.pages[0].get_images().values()))
        new_image = next(iter(after.pages[0].get_images().values()))
        with (
            pikepdf.PdfImage(old_image).as_pil_image() as old_pixels,
            pikepdf.PdfImage(new_image).as_pil_image() as new_pixels,
        ):
            assert new_pixels.size == old_pixels.size
            assert new_pixels.tobytes() == old_pixels.tobytes()


def test_existing_output_is_preserved(sample_pdf: Path) -> None:
    """결과 이름이 같으면 기존 파일을 두고 번호를 붙인다."""
    existing = sample_pdf.with_name("압축 시험_압축.pdf")
    existing.write_bytes(b"existing output")
    result = compress(sample_pdf, PRESETS[1])
    assert result.output == sample_pdf.with_name("압축 시험_압축 (2).pdf")
    assert existing.read_bytes() == b"existing output"


def test_non_reducing_input_leaves_no_copy(tmp_path: Path) -> None:
    """이미 최적화된 PDF를 처리한 뒤 결과와 임시 파일을 남기지 않는다."""
    seed = tmp_path / "seed.pdf"
    source = tmp_path / "small.pdf"
    with pikepdf.Pdf.new() as pdf:
        pdf.add_blank_page()
        pdf.save(seed)
    with pikepdf.open(seed) as pdf:
        pdf.save(source, recompress_flate=True, fix_metadata_version=False)
    seed.unlink()
    result = compress(source, PRESETS[0])
    assert result.message == "줄어든 용량 없음"
    assert list(tmp_path.iterdir()) == [source]


def test_open_password_pdf_is_skipped(sample_pdf: Path) -> None:
    """열 때 암호를 묻는 PDF는 건너뛰고 이유를 알린다."""
    source = sample_pdf.with_name("encrypted.pdf")
    with pikepdf.open(sample_pdf) as pdf:
        pdf.save(source, encryption=pikepdf.Encryption(owner="owner", user="example"))
    result = compress(source, PRESETS[1])
    assert result.message == "열기 암호 있음"
    assert result.output is None
    assert sorted(path.name for path in source.parent.glob("*.pdf")) == [
        "encrypted.pdf",
        "압축 시험.pdf",
    ]


@pytest.mark.parametrize("revision", [3, 6])
def test_restricted_pdf_keeps_restrictions(sample_pdf: Path, revision: int) -> None:
    """열기 암호 없이 권한 제한만 있는 PDF는 압축하고 같은 제한을 결과에 다시 건다."""
    source = sample_pdf.with_name("제한 문서.pdf")
    allow = pikepdf.Permissions(
        extract=False, modify_annotation=False, modify_other=False, print_highres=True
    )
    with pikepdf.open(sample_pdf) as pdf:
        pdf.save(
            source,
            encryption=pikepdf.Encryption(
                owner="owner",
                user="",
                R=revision,
                allow=allow,
                aes=revision >= 4,
                metadata=revision >= 4,
            ),
        )
    original = source.read_bytes()
    result = compress(source, PRESETS[1])
    assert result.message == "완료"
    assert result.output is not None
    assert result.output_bytes < result.input_bytes
    assert source.read_bytes() == original
    with pikepdf.open(result.output) as output:
        assert output.is_encrypted
        assert output.allow == allow
        assert len(output.pages) == 2
    with pytest.raises(pikepdf.PasswordError):
        pikepdf.open(result.output, password="owner").close()  # 원래 소유자 암호는 쓰지 않는다


def test_unencrypted_pdf_stays_unencrypted(sample_pdf: Path) -> None:
    """암호화되지 않은 PDF의 결과에는 암호화를 걸지 않는다."""
    result = compress(sample_pdf, PRESETS[1])
    assert result.output is not None
    with pikepdf.open(result.output) as output:
        assert not output.is_encrypted


def _pdf_with_indirect_length(path: Path, photo: bytes) -> None:
    """이미지 스트림 길이를 정수 간접 객체로 둔 PDF를 직접 쓴다 (일부 스캐너 PDF 구조)."""
    content = b"q 300 0 0 225 50 400 cm /Im0 Do Q"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /XObject << /Im0 5 0 R >> >> /Contents 4 0 R >>"
        ),
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /XObject /Subtype /Image /Width 1200 /Height 900 /ColorSpace /DeviceRGB "
        b"/BitsPerComponent 8 /Filter /DCTDecode /Length 6 0 R >>\nstream\n"
        + photo
        + b"\nendstream",
        str(len(photo)).encode(),
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(data)
    data += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        data += b"%010d 00000 n \n" % offset
    data += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    path.write_bytes(bytes(data))


def test_indirect_integer_objects_do_not_break_compression(tmp_path: Path) -> None:
    """정수 간접 객체(예: 스트림 길이)가 있는 PDF도 오류 없이 압축한다."""
    photo = BytesIO()
    with Image.effect_noise((1200, 900), 35).convert("RGB") as image:
        image.save(photo, "JPEG", quality=97)
    source = tmp_path / "가상 스캔 문서.pdf"
    _pdf_with_indirect_length(source, photo.getvalue())
    with pikepdf.open(source) as pdf:
        assert any(isinstance(obj, int) for obj in pdf.objects)
    result = compress(source, PRESETS[1])
    assert result.message == "완료"
    assert result.output_bytes < result.input_bytes


def test_signature_dictionary_is_skipped(sample_pdf: Path) -> None:
    """가상의 PDF 서명 사전이 있는 파일은 재저장하지 않는다."""
    source = sample_pdf.with_name("signed.pdf")
    with pikepdf.open(sample_pdf) as pdf:
        signature = pdf.make_indirect(
            Dictionary(
                Type=Name.Sig, ByteRange=Array([0, 1, 3, 1]), Contents=String("dummy signature")
            )
        )
        field = pdf.make_indirect(
            Dictionary(FT=Name.Sig, T=String("Synthetic signature"), V=signature)
        )
        pdf.Root.AcroForm = Dictionary(Fields=Array([field]))
        pdf.save(source)
    result = compress(source, PRESETS[1])
    assert result.message == "전자서명 포함"
    assert result.output is None


def test_target_size_only_shrinks_above_dpi() -> None:
    """표시 크기 기준 dpi를 넘는 이미지만 줄이고 확대하지 않는다."""
    assert _target_size((3000, 1500), (10.0, 5.0), 150) == (1500, 750)
    assert _target_size((1000, 500), (10.0, 5.0), 150) is None
    assert _target_size((1500, 750), (10.0, 5.0), 150) is None


def test_max_preset_keeps_resolution_for_largest_placement(tmp_path: Path) -> None:
    """같은 이미지가 작게·크게 쓰이면 가장 크게 보이는 곳에 맞춰 해상도를 유지한다."""
    folder = tmp_path / "가상 문서"
    folder.mkdir()
    jpg = folder / "가상 사진.jpg"
    with Image.effect_noise((2400, 1800), 35) as image:
        image.save(jpg, quality=96)
    pdf = BytesIO()
    canvas = Canvas(pdf, pagesize=(1300, 1000))
    canvas.drawImage(str(jpg), 10, 10, width=120, height=90)
    canvas.showPage()
    # 1200pt = 16.7in. 150dpi로는 2500px이 필요하므로 2400px 원본을 줄이면 안 된다.
    canvas.drawImage(str(jpg), 50, 50, width=1200, height=900)
    canvas.showPage()
    canvas.save()
    source = folder / "큰 그림.pdf"
    source.write_bytes(pdf.getvalue())

    result = compress(source, PRESETS[2])
    assert result.output is not None, result.message
    with pikepdf.open(result.output) as after:
        images = [img for page in after.pages for img in page.get_images().values()]
        assert {(img.Width, img.Height) for img in images} == {(2400, 1800)}


def test_small_jpeg_saving_keeps_original_stream() -> None:
    """다시 인코딩해도 10% 미만으로 줄면 원래 JPEG 데이터를 유지한다."""
    with Image.effect_noise((600, 400), 35) as noise, BytesIO() as buffer:
        noise.convert("RGB").save(buffer, format="JPEG", quality=78, optimize=True)
        data = buffer.getvalue()
    with pikepdf.Pdf.new() as pdf:
        stream = pdf.make_stream(data)
        stream.Type = Name.XObject
        stream.Subtype = Name.Image
        stream.Width, stream.Height = 600, 400
        stream.ColorSpace = Name.DeviceRGB
        stream.BitsPerComponent = 8
        stream.Filter = Name.DCTDecode
        _recompress_image(stream, PRESETS[1])
        assert stream.read_raw_bytes() == data


def _image_stream(pdf: pikepdf.Pdf, data: bytes, colorspace: object, **extra) -> object:
    """테스트용 이미지 XObject를 만든다."""
    stream = pdf.make_stream(data)
    stream.Type = Name.XObject
    stream.Subtype = Name.Image
    stream.Width, stream.Height = 600, 400
    stream.ColorSpace = colorspace
    stream.BitsPerComponent = 8
    for key, value in extra.items():
        stream[f"/{key}"] = value
    return stream


def test_iccbased_jpeg_is_recompressed_and_keeps_colorspace() -> None:
    """ICCBased(N=3) JPEG도 다시 압축하고 색 공간 정의는 그대로 둔다."""
    with Image.effect_noise((600, 400), 35) as noise, BytesIO() as buffer:
        noise.convert("RGB").save(buffer, format="JPEG", quality=97, exif=b"Exif\x00\x00MM")
        data = buffer.getvalue()
    with pikepdf.Pdf.new() as pdf:
        profile = pdf.make_stream(b"fake profile", N=3)
        colorspace = Array([Name.ICCBased, profile])
        stream = _image_stream(pdf, data, colorspace, Filter=Name.DCTDecode)
        _recompress_image(stream, PRESETS[1])
        new = stream.read_raw_bytes()
        assert len(new) < len(data) * 0.9
        assert stream.ColorSpace[0] == Name.ICCBased
        with Image.open(BytesIO(new)) as image:
            assert "exif" not in image.info


def test_photo_like_flate_becomes_jpeg_but_line_art_does_not() -> None:
    """잘 압축되지 않는 Flate 사진은 JPEG로 바꾸고, 단순한 그림은 그대로 둔다."""
    with pikepdf.Pdf.new() as pdf:
        with Image.effect_noise((600, 400), 20) as noise:
            photo = noise.convert("RGB").tobytes()
        photo_stream = _image_stream(pdf, b"", Name.DeviceRGB)
        photo_stream.write(zlib.compress(photo), filter=Name.FlateDecode)
        _recompress_image(photo_stream, PRESETS[1])
        assert photo_stream.Filter == Name.DCTDecode

        line_art = Image.new("L", (600, 400), 255)
        line_art.paste(0, (100, 100, 500, 120))
        art_stream = _image_stream(pdf, b"", Name.DeviceGray)
        art_stream.write(zlib.compress(line_art.tobytes()), filter=Name.FlateDecode)
        _recompress_image(art_stream, PRESETS[2])
        assert art_stream.Filter == Name.FlateDecode


def test_output_dir_and_error_messages(sample_pdf: Path, tmp_path: Path) -> None:
    """저장 폴더를 지정할 수 있고, 실패 원인별로 다른 메시지를 준다."""
    output_dir = tmp_path / "결과 모음"
    output_dir.mkdir()
    result = compress(sample_pdf, PRESETS[1], output_dir=output_dir)
    assert result.output == output_dir / "압축 시험_압축.pdf"
    assert not sample_pdf.with_name("압축 시험_압축.pdf").exists()

    missing = compress(sample_pdf.with_name("없는 파일.pdf"), PRESETS[1])
    assert missing.message == "파일을 찾을 수 없음"
    no_dir = compress(sample_pdf, PRESETS[1], output_dir=tmp_path / "없는 폴더")
    assert no_dir.message == "저장 폴더를 찾을 수 없음"
    assert [p.name for p in sample_pdf.parent.iterdir() if p.suffix == ".tmp"] == []


def test_progress_and_cancel(sample_pdf: Path) -> None:
    """진행률을 0~100으로 알리고, 중지 요청 시 결과와 임시 파일을 남기지 않는다."""
    seen: list[int] = []
    result = compress(sample_pdf, PRESETS[1], progress=seen.append)
    assert result.output is not None
    assert seen[0] == 0 and seen[-1] == 100 and seen == sorted(seen)

    before = set(sample_pdf.parent.iterdir())
    stopped = compress(sample_pdf, PRESETS[1], cancelled=lambda: True)
    assert stopped.message == "중지됨"
    assert set(sample_pdf.parent.iterdir()) == before


def test_object_streams_are_generated(sample_pdf: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """무손실 모드에서도 객체 스트림으로 저장한다."""
    # 샘플은 무손실로 1% 미만 줄어 최소 절감 기준을 끄고 결과 내용만 본다.
    monkeypatch.setattr("pdf_shrinker.engine.MIN_SAVING_RATIO", 0)
    result = compress(sample_pdf, PRESETS[0])
    assert result.output is not None
    assert b"/ObjStm" in result.output.read_bytes()


def test_soft_mask_is_not_lossy_compressed(tmp_path: Path) -> None:
    """투명도 마스크 픽셀은 그대로 두고, 마스크가 없는 사진은 계속 압축한다."""
    source = tmp_path / "가상 투명 문서.pdf"
    with Image.effect_noise((600, 400), 20) as noise:
        photo = noise.convert("RGB").tobytes()
        # 반투명 그라데이션 위에 잡음과 뚜렷한 경계를 넣어 JPEG 변환 조건을 충족시킨다.
        mask = Image.linear_gradient("L").resize((600, 400))
        mask.paste(noise.crop((0, 0, 300, 400)), (0, 0))
        mask.paste(0, (450, 100, 550, 300))
        alpha = mask.tobytes()
    with pikepdf.Pdf.new() as pdf:
        soft_mask = _image_stream(pdf, b"", Name.DeviceGray)
        soft_mask.write(zlib.compress(alpha), filter=Name.FlateDecode)
        masked = _image_stream(pdf, b"", Name.DeviceRGB)
        masked.write(zlib.compress(photo), filter=Name.FlateDecode)
        masked.SMask = soft_mask
        plain = _image_stream(pdf, b"", Name.DeviceRGB)
        plain.write(zlib.compress(photo), filter=Name.FlateDecode)
        page = pdf.add_blank_page(page_size=(612, 792))
        page.Resources = Dictionary(XObject=Dictionary(Im0=masked, Im1=plain))
        page.Contents = pdf.make_stream(
            b"q 300 0 0 200 0 0 cm /Im0 Do Q q 300 0 0 200 0 400 cm /Im1 Do Q"
        )
        pdf.save(source)

    # 마스크만 따로 보면 JPEG 변환 조건을 충족한다(제외하지 않으면 손실 압축된다).
    with pikepdf.Pdf.new() as pdf:
        alone = _image_stream(pdf, b"", Name.DeviceGray)
        alone.write(zlib.compress(alpha), filter=Name.FlateDecode)
        _recompress_image(alone, PRESETS[1])
        assert alone.Filter == Name.DCTDecode

    result = compress(source, PRESETS[1])
    assert result.output is not None, result.message
    with pikepdf.open(result.output) as after:
        images = after.pages[0].Resources.XObject
        assert images.Im0.SMask.Filter == Name.FlateDecode
        assert images.Im0.SMask.read_bytes() == alpha
        assert images.Im1.Filter == Name.DCTDecode


def _digest(path: Path) -> str:
    """파일 내용 해시."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_source_is_never_replace_target(sample_pdf: Path) -> None:
    """원본이나 원본을 가리키는 다른 표기를 교체 대상으로 줘도 원본을 지킨다."""
    original = _digest(sample_pdf)
    stamp = (sample_pdf.stat().st_size, sample_pdf.stat().st_mtime_ns)
    aliases = [sample_pdf, sample_pdf.parent / "." / sample_pdf.name]
    if sys.platform == "win32":
        aliases.append(Path(str(sample_pdf).upper()))
    for alias in aliases:
        result = compress(sample_pdf, PRESETS[1], replace=alias, replace_stamp=stamp)
        assert result.output is not None, result.message
        assert result.output != sample_pdf
        assert _digest(sample_pdf) == original


def test_changed_previous_output_is_kept(sample_pdf: Path) -> None:
    """이전 결과가 그 뒤로 바뀌었으면 덮어쓰지 않고, 그대로면 갱신한다."""
    first = compress(sample_pdf, PRESETS[1])
    assert first.output is not None and first.stamp is not None

    same = compress(sample_pdf, PRESETS[1], replace=first.output, replace_stamp=first.stamp)
    assert same.output == first.output
    assert same.stamp is not None

    same.output.write_bytes(b"%PDF- edited elsewhere")
    edited = compress(sample_pdf, PRESETS[1], replace=same.output, replace_stamp=same.stamp)
    assert edited.output == sample_pdf.with_name("압축 시험_압축 (2).pdf")
    assert same.output.read_bytes() == b"%PDF- edited elsewhere"

    unknown = compress(sample_pdf, PRESETS[1], replace=edited.output)
    assert unknown.output == sample_pdf.with_name("압축 시험_압축 (3).pdf")
