"""상황별 테스트에서 찾은 문제(쓰기 금지 폴더, 조금 손상된 PDF, 미미한 절감)의 재발을 막는다."""

import errno
import os
from pathlib import Path

import pikepdf
import pytest
from PIL import Image

from pdf_shrinker import engine
from pdf_shrinker.engine import PRESETS, compress


def test_unwritable_folder_fails_instead_of_hanging(
    sample_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """임시 파일을 만들 권한이 없으면 무한히 재시도하지 않고 바로 실패한다."""
    calls = []

    def deny(path: str, *args: object) -> int:
        calls.append(path)
        raise PermissionError(errno.EACCES, "access denied", path)

    monkeypatch.setattr(engine.os, "open", deny)
    original = sample_pdf.read_bytes()
    result = compress(sample_pdf, PRESETS[1])
    assert result.message == "저장 폴더에 쓸 수 없음 (권한 확인)"
    assert len(calls) == 1
    assert sample_pdf.read_bytes() == original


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

    monkeypatch.setattr(engine.os, "open", collide_twice)
    descriptor, path = engine._create_temp(tmp_path)
    os.close(descriptor)
    assert len(attempts) == 3
    assert path.parent == tmp_path and path.name.startswith(".pdf-shrinker-")


def _broken_xref(sample_pdf: Path) -> Path:
    """끝은 온전하지만 startxref 위치가 틀린 PDF. 대부분의 뷰어는 복구해서 연다."""
    data = sample_pdf.read_bytes()
    index = data.rfind(b"startxref")
    path = sample_pdf.with_name("xref 틀림.pdf")
    path.write_bytes(data[:index] + b"startxref\n12345\n%%EOF\n")
    return path


def test_slightly_damaged_pdf_is_recovered(sample_pdf: Path) -> None:
    """교차 참조표만 어긋난 PDF는 복구해서 압축하고 쪽수를 유지한다."""
    source = _broken_xref(sample_pdf)
    original = source.read_bytes()
    result = compress(source, PRESETS[1])
    assert result.output is not None, result.message
    assert source.read_bytes() == original
    with pikepdf.open(result.output, attempt_recovery=False) as output:
        assert len(output.pages) == 2


@pytest.mark.parametrize("fraction", [0.3, 0.6, 0.9])
def test_truncated_pdf_is_not_saved_with_missing_pages(tmp_path: Path, fraction: float) -> None:
    """뒤가 잘린 PDF는 복구하면 쪽이 빠질 수 있으므로 결과를 만들지 않는다."""
    pages = [Image.effect_noise((400, 300), 30 + index).convert("RGB") for index in range(5)]
    full = tmp_path / "full.pdf"
    pages[0].save(full, save_all=True, append_images=pages[1:])
    data = full.read_bytes()
    source = tmp_path / "잘림.pdf"
    source.write_bytes(data[: int(len(data) * fraction)])
    result = compress(source, PRESETS[2])
    assert result.output is None
    assert result.message == "PDF 처리 실패"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["full.pdf", "잘림.pdf"]


def test_declared_page_count_guards_recovery(tmp_path: Path) -> None:
    """복구된 쪽수가 파일에 선언된 /Count보다 적으면 쪽이 빠진 것으로 본다."""
    path = tmp_path / "a.pdf"
    path.write_bytes(b"%PDF-1.4\n1 0 obj<</Type/Pages/Count 5>>endobj\n%%EOF\n")
    assert engine._may_have_lost_pages(path, 3)
    assert not engine._may_have_lost_pages(path, 5)
    path.write_bytes(b"%PDF-1.4\n1 0 obj<</Type/Pages/Count 5>>endobj\n")
    assert engine._may_have_lost_pages(path, 5)


def test_tiny_saving_leaves_no_copy(sample_pdf: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """1% 미만으로 줄면 거의 같은 사본을 만들지 않는다."""
    real_save = pikepdf.Pdf.save
    size = sample_pdf.stat().st_size

    def nearly_same(self: pikepdf.Pdf, stream: object, **kwargs: object) -> None:
        real_save(self, stream, **kwargs)
        stream.seek(0, 2)  # type: ignore[attr-defined]
        written = stream.tell()  # type: ignore[attr-defined]
        stream.write(b"\n" * max(0, int(size * 0.995) - written))  # type: ignore[attr-defined]

    monkeypatch.setattr(pikepdf.Pdf, "save", nearly_same)
    result = compress(sample_pdf, PRESETS[1])
    assert result.message == "줄어든 용량 없음"
    assert result.output is None
    assert sorted(path.name for path in sample_pdf.parent.iterdir()) == [
        "가상 사진.jpg",
        "압축 시험.pdf",
    ]
