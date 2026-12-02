"""Press exports: optimised PNG + WebP masters under press/, light WebP web copies under site/assets/presse/.

    .venv/bin/python press/src/optimize.py <folder of raw captures from capture.js>

Raw captures are named <shot>-<light|dark>.png (2x, real demo app). Masters keep the full 2x size; web copies are
resized to at most 1600 px wide so the press page stays light (site/README.md page-weight method).
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT.parent / "site" / "assets" / "presse"
WEB_MAX = 1600


def save_png(img: Image.Image, dest: Path) -> None:
    img.save(dest, "PNG", optimize=True)


def save_webp(img: Image.Image, dest: Path, quality: int) -> None:
    img.save(dest, "WEBP", quality=quality, method=6)


def web_copy(img: Image.Image, dest: Path, quality: int = 82) -> None:
    if img.width > WEB_MAX:
        img = img.resize((WEB_MAX, round(img.height * WEB_MAX / img.width)), Image.LANCZOS)
    save_webp(img, dest, quality)


def main(raw: Path) -> None:
    shots = ROOT / "screenshots"
    (shots / "png").mkdir(parents=True, exist_ok=True)
    (shots / "webp").mkdir(parents=True, exist_ok=True)
    SITE.mkdir(parents=True, exist_ok=True)
    for f in sorted(raw.glob("*.png")):
        img = Image.open(f).convert("RGB")
        name = f"bird-{f.stem}"
        save_png(img, shots / "png" / f"{name}.png")
        save_webp(img, shots / "webp" / f"{name}.webp", 90)
        web_copy(img, SITE / f"{name}.webp")
    vis = ROOT / "visuals"
    for f in sorted(vis.glob("*.png")):
        img = Image.open(f).convert("RGB")
        save_png(img, f)
        save_webp(img, f.with_suffix(".webp"), 90)
    # web copies of the visuals: the 1600 hero (both themes) and the OG image (PNG: every network reads it)
    for theme in ("dark", "light"):
        if (vis / f"bird-hero-1600x900-{theme}.png").exists():
            web_copy(Image.open(vis / f"bird-hero-1600x900-{theme}.png").convert("RGB"), SITE / f"bird-hero-{theme}.webp", 84)
    if (vis / "bird-og-1200x630.png").exists():
        shutil.copyfile(vis / "bird-og-1200x630.png", SITE / "bird-og-1200x630.png")
    for f in sorted((ROOT / "logos" / "png").glob("*.png")):
        Image.open(f).save(f, "PNG", optimize=True)
    zone = ROOT / "logos" / "bird-logo-zone-de-protection.png"
    if zone.exists():
        save_png(Image.open(zone).convert("RGB"), zone)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
