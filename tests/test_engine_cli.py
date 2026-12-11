"""명령줄의 입력 탐색, 결과 표기, 덮어쓰기 확인을 검증한다."""

from pathlib import Path

import pytest
from PIL import Image

from app.cli import main


def test_cli_preserves_subfolders_and_continues_on_error(
    tmp_path: Path, korean_path_jpeg: Path, corrupt_jpeg: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """손상 파일이 있어도 압축을 계속하고 다음 실행에서 출력 폴더는 건너뛴다."""
    root = tmp_path / "사진 폴더"
    corrupt = root / corrupt_jpeg.name
    corrupt.write_bytes(corrupt_jpeg.read_bytes())
    nested = root / "가상 하위 폴더"
    nested.mkdir()
    source = nested / "하위 사진.jpg"
    source.write_bytes(korean_path_jpeg.read_bytes())

    assert main([str(root), str(source), "--recursive", "--max-edge", "240"]) == 1
    assert main([str(root), "--recursive", "--max-edge", "240"]) == 1
    output = root / "compressed" / source.relative_to(root)
    assert output.is_file()
    assert output.with_stem("하위 사진 (1)").is_file()
    assert not (root / "compressed" / "compressed").exists()
    with Image.open(output) as image:
        assert image.size == (240, 180)

    console = capsys.readouterr().out
    assert console.count("성공 2개, 실패 1개") == 2
    assert console.count("하위 사진.jpg |") == 2
    assert "corrupt.jpg | 실패" in console
    assert "작은 사진.jpg |" in console


def test_cli_requires_overwrite_confirmation(
    small_jpeg: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """거절 시 원본을 보존하고 --yes로 명시하면 덮어쓴다."""
    original = small_jpeg.read_bytes()
    monkeypatch.setattr("builtins.input", lambda _: "아니요")
    args = [str(small_jpeg), "--save", "overwrite", "--max-edge", "100"]
    assert main(args) == 1
    assert "취소" in capsys.readouterr().out
    assert small_jpeg.read_bytes() == original
    assert main([*args, "--yes"]) == 0
    with Image.open(small_jpeg) as image:
        assert image.size == (100, 75)
