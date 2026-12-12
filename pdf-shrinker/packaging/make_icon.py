"""PDF-Shrinker 앱 아이콘(app.ico)을 만든다. 사용법: python packaging/make_icon.py 큰 캔버스에 그린 뒤 줄여서 계단 현상을 없앤다."""

import sys
from pathlib import Path

from PIL import Image, ImageDraw

S = 1024  # 그리기 캔버스
BG_TOP = (118, 94, 222)
BG_BOTTOM = (65, 43, 145)
INK = (81, 57, 170)
PAPER = (255, 255, 255)
FOLD = (214, 207, 247)


def background(simple: bool) -> Image.Image:
    """보라색 그라디언트 둥근 사각형."""
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / (S - 1)
        c = tuple(round(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM))
        gd.line([(0, y), (S, y)], fill=(*c, 255))
    mask = Image.new("L", (S, S), 0)
    pad = 24 if simple else 56
    ImageDraw.Draw(mask).rounded_rectangle(
        [pad, pad, S - pad, S - pad], radius=200 if not simple else 170, fill=255
    )
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.paste(grad, (0, 0), mask)
    return out


def document(d: ImageDraw.ImageDraw, simple: bool) -> tuple[int, int, int, int]:
    """접힌 모서리가 있는 흰 문서."""
    if simple:
        x0, y0, x1, y1, f = 230, 120, 794, 904, 190
    else:
        x0, y0, x1, y1, f = 262, 170, 762, 854, 170
    d.rounded_rectangle([x0, y0, x1, y1], radius=40, fill=PAPER)
    d.polygon([(x1 - f, y0 - 2), (x1 + 2, y0 - 2), (x1 + 2, y0 + f)], fill=(0, 0, 0, 0))
    d.polygon([(x1 - f, y0), (x1 - f, y0 + f), (x1, y0 + f)], fill=FOLD)
    return x0, y0, x1, y1


def option_a(simple: bool) -> Image.Image:
    """문서 + 위아래에서 가운데 선으로 모이는 화살표 (세로로 눌러 줄임)."""
    img = background(simple)
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x0, y0, x1, y1 = document(d, simple)
    cx = (x0 + x1) // 2
    cy = (y0 + y1) // 2 + (30 if not simple else 40)
    w = 300 if not simple else 380  # 화살촉 너비
    h = 150 if not simple else 190
    stem = 70 if not simple else 110
    gap = 46 if not simple else 50
    bar = 34 if not simple else 70
    # 가운데 선
    d.rounded_rectangle(
        [cx - w // 2 - 10, cy - bar // 2, cx + w // 2 + 10, cy + bar // 2],
        radius=bar // 2,
        fill=INK,
    )
    # 위 화살표 (아래로)
    tip = cy - bar // 2 - gap
    d.polygon([(cx - w // 2, tip - h), (cx + w // 2, tip - h), (cx, tip)], fill=INK)
    if not simple:
        d.rectangle([cx - stem // 2, tip - h - 90, cx + stem // 2, tip - h + 2], fill=INK)
    # 아래 화살표 (위로)
    tip = cy + bar // 2 + gap
    d.polygon([(cx - w // 2, tip + h), (cx + w // 2, tip + h), (cx, tip)], fill=INK)
    if not simple:
        d.rectangle([cx - stem // 2, tip + h - 2, cx + stem // 2, tip + h + 90], fill=INK)
    return Image.alpha_composite(img, layer)


def render(fn, size: int) -> Image.Image:
    """크기에 맞춰 단순/상세 버전을 골라 줄인다."""
    return fn(size <= 32).resize((size, size), Image.LANCZOS)


SIZES = [16, 24, 32, 48, 64, 128, 256]


def save_ico(path: Path) -> None:
    """모든 크기를 한 .ico에 담는다."""
    images = {s: render(option_a, s) for s in SIZES}
    images[256].save(
        path,
        format="ICO",
        sizes=[(s, s) for s in SIZES],
        append_images=[images[s] for s in SIZES[:-1]],
    )


if __name__ == "__main__":
    target = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path(__file__).resolve().parents[1] / "pdf_shrinker" / "assets" / "app.ico"
    )
    save_ico(target)
    print(target)
