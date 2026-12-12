"""image-shrinker 앱 아이콘(assets/icon.ico)을 만든다.

사용법: python packaging/make_icon.py [저장 경로] [--option a|b]
큰 캔버스에 그린 뒤 줄여서 계단 현상을 없앤다. pdf-shrinker의 make_icon.py와 같은 방식이다.
"""

import argparse
from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageDraw

S = 1024  # 그리기 캔버스
# 앱 화면(styles.py)의 청록색 계열
BG_TOP = (44, 170, 140)
BG_BOTTOM = (0, 96, 80)
INK = (0, 108, 90)
PAPER = (255, 255, 255)
SKY = (220, 242, 235)
HILL_BACK = (112, 200, 172)
SUN = (255, 193, 77)


def background(simple: bool) -> Image.Image:
    """청록색 그라디언트 둥근 사각형."""
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / (S - 1)
        c = tuple(round(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM))
        gd.line([(0, y), (S, y)], fill=(*c, 255))
    mask = Image.new("L", (S, S), 0)
    pad = 24 if simple else 56
    ImageDraw.Draw(mask).rounded_rectangle(
        [pad, pad, S - pad, S - pad], radius=170 if simple else 200, fill=255
    )
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.paste(grad, (0, 0), mask)
    return out


def photo(d: ImageDraw.ImageDraw, box: tuple[int, int, int, int], simple: bool) -> None:
    """흰 테두리 안에 해와 산이 있는 사진."""
    x0, y0, x1, y1 = box
    w = x1 - x0
    border = round(w * (0.075 if simple else 0.06))
    d.rounded_rectangle(box, radius=round(w * 0.07), fill=PAPER)
    ix0, iy0, ix1, iy1 = x0 + border, y0 + border, x1 - border, y1 - border
    d.rounded_rectangle([ix0, iy0, ix1, iy1], radius=round(w * 0.03), fill=SKY)
    iw, ih = ix1 - ix0, iy1 - iy0
    # 해
    r = round(iw * (0.13 if simple else 0.11))
    sx, sy = ix0 + round(iw * 0.74), iy0 + round(ih * 0.28)
    d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=SUN)
    # 뒷산 (상세 버전만)
    if not simple:
        d.polygon(
            [
                (ix0 + iw * 0.38, iy1),
                (ix0 + iw * 0.70, iy0 + ih * 0.42),
                (ix1, iy0 + ih * 0.72),
                (ix1, iy1),
            ],
            fill=HILL_BACK,
        )
    # 앞산
    d.polygon(
        [
            (ix0, iy1),
            (ix0, iy0 + ih * 0.78),
            (ix0 + iw * 0.32, iy0 + ih * 0.36),
            (ix0 + iw * 0.72, iy1),
        ],
        fill=INK,
    )


def corner_arrow(
    d: ImageDraw.ImageDraw, corner: tuple[int, int], dx: int, dy: int, size: int, width: int
) -> None:
    """모서리에서 안쪽(dx, dy 방향)을 가리키는 꺾쇠 화살표. 꺾쇠의 꼭짓점이 안쪽 끝이다."""
    cx, cy = corner
    tip = (cx + dx * size, cy + dy * size)
    # 꺾쇠: 꼭짓점에서 바깥 방향으로 뻗는 두 팔
    arm_a = (tip[0] - dx * size, tip[1])
    arm_b = (tip[0], tip[1] - dy * size)
    d.line([arm_a, tip, arm_b], fill=PAPER, width=width, joint="curve")
    for p in (arm_a, tip, arm_b):
        r = width // 2
        d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=PAPER)
    # 대각선 몸통
    tail = (cx - dx * size * 0.15, cy - dy * size * 0.15)
    d.line([tail, tip], fill=PAPER, width=width)
    r = width // 2
    d.ellipse([tail[0] - r, tail[1] - r, tail[0] + r, tail[1] + r], fill=PAPER)


def option_a(simple: bool) -> Image.Image:
    """가운데 사진 + 네 모서리에서 안쪽으로 모이는 화살표 (사방에서 줄임)."""
    img = background(simple)
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if simple:
        photo(d, (262, 302, 762, 722), simple)
        m, size, width = 120, 120, 64
    else:
        photo(d, (302, 337, 722, 687), simple)
        m, size, width = 150, 115, 44
    for cx, dx in ((m, 1), (S - m, -1)):
        for cy, dy in ((m, 1), (S - m, -1)):
            corner_arrow(d, (cx, cy), dx, dy, size, width)
    return Image.alpha_composite(img, layer)


def option_b(simple: bool) -> Image.Image:
    """큰 사진 윤곽 → 작은 사진 (오른쪽 위에서 왼쪽 아래로 줄어듦)."""
    img = background(simple)
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    ghost = (*PAPER, 120)
    if simple:
        big, line = (150, 150, 874, 874), 54
        small = (150, 444, 580, 874)
    else:
        big, line = (190, 190, 834, 834), 34
        small = (190, 474, 550, 834)
    # 큰 사진 윤곽(원래 크기)
    d.rounded_rectangle(big, radius=70, outline=ghost, width=line)
    img = Image.alpha_composite(img, layer)
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    # 줄어든 사진
    photo(d, small, simple)
    # 오른쪽 위 → 줄어든 사진 모서리로 향하는 화살표
    w = 70 if simple else 46
    start = (big[2] - (110 if simple else 120), big[1] + (110 if simple else 120))
    end = (small[2] + (70 if simple else 60), small[1] - (70 if simple else 60))
    d.line([start, end], fill=PAPER, width=w)
    r = w // 2
    d.ellipse([start[0] - r, start[1] - r, start[0] + r, start[1] + r], fill=PAPER)
    head = 150 if simple else 120
    d.polygon(
        [
            (end[0] - w // 2, end[1] + w // 2),
            (end[0] - w // 2, end[1] - head),
            (end[0] + head, end[1] + w // 2),
        ],
        fill=PAPER,
    )
    return Image.alpha_composite(img, layer)


OPTIONS: dict[str, Callable[[bool], Image.Image]] = {"a": option_a, "b": option_b}
SIZES = [16, 24, 32, 48, 64, 128, 256]


def render(fn: Callable[[bool], Image.Image], size: int) -> Image.Image:
    """크기에 맞춰 단순/상세 버전을 골라 줄인다."""
    return fn(size <= 32).resize((size, size), Image.LANCZOS)


def save_ico(path: Path, option: str = "a") -> None:
    """모든 크기를 한 .ico에 담는다."""
    fn = OPTIONS[option]
    images = {s: render(fn, s) for s in SIZES}
    path.parent.mkdir(parents=True, exist_ok=True)
    images[256].save(
        path,
        format="ICO",
        sizes=[(s, s) for s in SIZES],
        append_images=[images[s] for s in SIZES[:-1]],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target", nargs="?", type=Path)
    parser.add_argument("--option", choices=sorted(OPTIONS), default="a")
    args = parser.parse_args()
    target = args.target or Path(__file__).resolve().parents[1] / "assets" / "icon.ico"
    save_ico(target, args.option)
    print(target)
