"""가짜 사진과 검색 가능한 텍스트를 포함한 PDF를 만든다."""

from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from reportlab.pdfgen.canvas import Canvas


@pytest.fixture
def sample_pdf(tmp_path: Path) -> Path:
    """한글과 공백이 포함된 경로에 2쪽짜리 가상 PDF를 만든다."""
    folder = tmp_path / "가상 문서"
    folder.mkdir()
    jpg = folder / "가상 사진.jpg"
    with Image.effect_noise((2400, 1800), 35) as image:
        image.save(jpg, quality=96)

    pdf = BytesIO()
    canvas = Canvas(pdf)
    canvas.setTitle("Synthetic sample")
    canvas.bookmarkPage("cover")
    canvas.addOutlineEntry("Synthetic cover", "cover")
    canvas.drawString(50, 750, "Synthetic PDF - page one")
    canvas.drawImage(str(jpg), 50, 380, width=450, height=337.5)
    canvas.linkURL("https://example.invalid/", (50, 740, 200, 765))
    canvas.showPage()
    canvas.drawString(50, 750, "Synthetic PDF - page two")
    canvas.save()
    path = folder / "압축 시험.pdf"
    path.write_bytes(pdf.getvalue())
    return path


@pytest.fixture(autouse=True)
def settings_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """테스트가 실제 사용자 설정 파일을 건드리지 않도록 임시 위치로 바꾼다."""
    path = tmp_path / "설정" / "settings.json"
    monkeypatch.setattr("pdf_shrinker.gui.default_settings_path", lambda: path)
    return path
