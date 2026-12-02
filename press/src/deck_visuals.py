"""Bird's own visuals for a deck or a document about Bird (birds/canvas/brand.py): drawn from the official logos
(press/logos/png) at the design system's colours, never a photo or a stock picture. No text on the covers (the
deck's title sits beside them); the scale figure carries its two labels, in French and in English, and only the
press kit's figures (« environ 100 fois plus petit », Bird S 4B).

  .venv/bin/python press/src/deck_visuals.py      # writes birds/canvas/brand/*.jpg|png
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
LOGOS = ROOT / "press" / "logos" / "png"
TYPE = ROOT / "birds" / "web" / "static" / "type"
OUT = ROOT / "birds" / "canvas" / "brand"
W, H = 1600, 900
OBSIDIAN, OBSIDIAN_2, AZURE = (13, 13, 16), (20, 20, 24), (147, 197, 253)
PAPER, INK, COBALT = (250, 250, 252), (13, 13, 16), (29, 78, 216)


def _font(name: str, size: int, weight: int) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(TYPE / name), size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:  # noqa: BLE001 - a static font: its own weight
        pass
    return f


def _glow(size, centre, radius, colour, alpha) -> Image.Image:
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x, y = centre
    d.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(*colour, alpha))
    return layer.filter(ImageFilter.GaussianBlur(radius * 0.55))


def _mark(name: str, height: int) -> Image.Image:
    im = Image.open(LOGOS / name).convert("RGBA")
    im = im.crop(im.getbbox())
    return im.resize((round(im.width * height / im.height), height), Image.LANCZOS)


def cover(dark: bool) -> Image.Image:
    bg = Image.new("RGB", (W, H), OBSIDIAN if dark else PAPER)
    d = ImageDraw.Draw(bg)
    for y in range(H):  # a quiet vertical gradient
        t = y / (H - 1)
        a, b = (OBSIDIAN, OBSIDIAN_2) if dark else (PAPER, (238, 241, 248))
        d.line([(0, y), (W, y)], fill=tuple(round(a[k] + (b[k] - a[k]) * t) for k in range(3)))
    im = bg.convert("RGBA")
    im = Image.alpha_composite(im, _glow((W, H), (W * 0.5, H * 0.5), 360, AZURE if dark else COBALT,
                                         70 if dark else 34))  # fmt: skip
    mark = _mark("bird-mark-light-on-dark-2048.png" if dark else "bird-mark-dark-on-light-2048.png", 420)
    im.alpha_composite(mark, (round(W * 0.5 - mark.width / 2), round(H * 0.5 - mark.height / 2)))
    return im.convert("RGB")


def logo() -> Image.Image:
    im = Image.new("RGBA", (W, H), (*PAPER, 255))
    lg = _mark("bird-logo-stacked-dark-on-light-2048.png", 560)
    im.alpha_composite(lg, ((W - lg.width) // 2, (H - lg.height) // 2))
    return im.convert("RGB")


SCALE = {"fr": ("Un grand modèle", "à la même échelle", "Bird S 4B", "environ 100 fois plus petit"),
         "en": ("A large model", "at the same scale", "Bird S 4B", "about 100 times smaller")}  # fmt: skip


def scale(lang: str) -> Image.Image:
    """The « À l'échelle » figure of the site and the press header: a large model as a big circle, Bird S 4B as a
    small dot (areas about 100 to 1). Square and centred: a slide's image half (3:4) or a page's figure keeps it
    whole."""
    big_t, big_s, small_t, small_s = SCALE[lang]
    S = 1200
    im = Image.new("RGBA", (S, S), (*PAPER, 255))
    im = Image.alpha_composite(im, _glow((S, S), (600, 420), 330, COBALT, 18))
    d = ImageDraw.Draw(im)
    R, cx, cy = 300, 600, 400
    d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=(236, 238, 245), outline=(200, 204, 216), width=3)
    r = round(R / 10)  # area ratio 100:1
    sx, sy = 600, 850
    for y in range(cy + R + 14, sy - r - 22, 18):  # a dotted leader, as on the site
        d.line([(cx, y), (cx, y + 8)], fill=(120, 126, 140), width=3)
    d.ellipse((sx - r - 14, sy - r - 14, sx + r + 14, sy + r + 14), outline=(180, 196, 236), width=3)
    d.ellipse((sx - r, sy - r, sx + r, sy + r), fill=COBALT)
    bold = "plus-jakarta-sans-latin-wght-normal.woff2"
    f1, f2, f3 = _font(bold, 64, 700), _font("dm-sans-latin-wght-normal.woff2", 38, 400), _font(bold, 52, 700)
    for text, font, y, col in ((big_t, f1, cy - 52, INK), (big_s, f2, cy + 32, (92, 98, 112)),
                               (small_s, f2, sy + r + 34, (92, 98, 112))):  # fmt: skip
        w = d.textlength(text, font=font)
        d.text((cx - w / 2, y), text, font=font, fill=col)
    d.text((sx + r + 34, sy - 34), small_t, font=f3, fill=COBALT)
    return im.convert("RGB")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    cover(True).save(OUT / "cover-dark.jpg", "JPEG", quality=86, optimize=True, progressive=True)
    cover(False).save(OUT / "cover-light.jpg", "JPEG", quality=86, optimize=True, progressive=True)
    logo().save(OUT / "logo.png", "PNG", optimize=True)
    for lg in ("fr", "en"):
        scale(lg).save(OUT / f"scale-{lg}.png", "PNG", optimize=True)
    for p in sorted(OUT.iterdir()):
        print(p.name, p.stat().st_size)
    return 0


if __name__ == "__main__":
    sys.exit(main())
