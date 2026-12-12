"""PDF 압축 결과와 원본 보호를 검증한다."""

from pathlib import Path

import pikepdf
import pytest
from pikepdf import Array, Dictionary, Name, String

from pdf_shrinker.engine import PRESETS, compress


@pytest.mark.parametrize(("preset_index", "width"), [(1, 2400), (2, 2000)])
def test_compress_preserves_document(sample_pdf: Path, preset_index: int, width: int) -> None:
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
        assert image.Height == width * 3 // 4


def test_lossless_keeps_image(sample_pdf: Path) -> None:
    """무손실 모드에서 JPEG 픽셀과 크기를 유지한다."""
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


@pytest.mark.parametrize("password", ["example", ""])
def test_encrypted_pdf_is_skipped(sample_pdf: Path, password: str) -> None:
    """사용자 암호 없이 열리는 암호화 PDF도 건너뛴다."""
    source = sample_pdf.with_name("encrypted.pdf")
    with pikepdf.open(sample_pdf) as pdf:
        pdf.save(source, encryption=pikepdf.Encryption(owner="owner", user=password))
    result = compress(source, PRESETS[1])
    assert result.message == "보호된 PDF"
    assert result.output is None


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
