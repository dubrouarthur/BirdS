"""Press kit for the site: gallery thumbnails, logo copies, and the downloadable archive.

    .venv/bin/python press/src/kit.py

Run after docs.py + pdf.js (press/pdf/) and optimize.py / render.js (screenshots, logos, visuals). Writes, under
site/assets/presse/: thumb/<shot>-<light|dark>.webp (960 px wide, the press page gallery), logos/*.svg (the official
SVGs), the release and fact-sheet PDFs, and bird-press-kit.zip (fixed timestamps: the same inputs give the same file).
"""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

from PIL import Image

PRESS = Path(__file__).resolve().parents[1]
SITE = PRESS.parent / "site" / "assets" / "presse"
THUMB_W = 960
SHOTS = ["chat-empty", "deck-canvas", "sourced-answer", "chart", "morning-brief", "reasoning", "studio"]
DOCS = [
    "communique-01-petit-modele-francais-fr",
    "release-01-small-french-model-en",
    "fiche-produit-fr",
    "fact-sheet-en",
    "messages-cles",
]
README = """Kit presse Bird / Bird press kit · askbird.io

Libre de droits pour la presse, citer Bird. / Free for press use, please credit Bird.

communiques/   Communiqués de presse et press releases (PDF et Markdown)
fiches/        Fiche produit (FR) et fact sheet (EN), une page ; messages clés et questions fréquentes (FR)
logos/         Logos officiels : SVG, PNG transparents (512, 1024, 2048 px), planche « zone de protection »
captures/      Captures de l'application réelle, échelle 2, thème clair et sombre (PNG)
visuels/       Visuels d'en-tête 1600 x 900 et 3200 x 1800, image de partage 1200 x 630 (PNG)
ASSETS.md      Liste détaillée des visuels : dimensions, poids, usage, droits
"""


def thumbs() -> None:
    out = SITE / "thumb"
    out.mkdir(parents=True, exist_ok=True)
    for shot in SHOTS:
        for theme in ("light", "dark"):
            img = Image.open(PRESS / "screenshots" / "png" / f"bird-{shot}-{theme}.png").convert("RGB")
            h = round(img.height * THUMB_W / img.width)
            img.resize((THUMB_W, h), Image.LANCZOS).save(out / f"bird-{shot}-{theme}.webp", "WEBP", quality=74, method=6)


def site_files() -> None:
    (SITE / "logos").mkdir(parents=True, exist_ok=True)
    for svg in sorted((PRESS / "logos" / "svg").glob("*.svg")):
        shutil.copyfile(svg, SITE / "logos" / svg.name)
    for name in DOCS:
        shutil.copyfile(PRESS / "pdf" / f"{name}.pdf", SITE / f"{name}.pdf")


def archive() -> list[tuple[str, Path]]:
    files: list[tuple[str, Path]] = []
    for name in DOCS:
        folder = "fiches" if name.startswith(("fi", "fact", "messages")) else "communiques"
        files += [(f"{folder}/{name}.pdf", PRESS / "pdf" / f"{name}.pdf"), (f"{folder}/{name}.md", PRESS / f"{name}.md")]
    files += [(f"logos/svg/{p.name}", p) for p in sorted((PRESS / "logos" / "svg").glob("*.svg"))]
    files += [(f"logos/png/{p.name}", p) for p in sorted((PRESS / "logos" / "png").glob("*.png"))]
    files += [(f"logos/{p.name}", p) for p in sorted((PRESS / "logos").glob("bird-logo-zone-de-protection.*"))]
    files += [(f"captures/{p.name}", p) for p in sorted((PRESS / "screenshots" / "png").glob("*.png"))]
    files += [(f"visuels/{p.name}", p) for p in sorted((PRESS / "visuals").glob("*.png"))]
    files.append(("ASSETS.md", PRESS / "ASSETS.md"))
    dest = SITE / "bird-press-kit.zip"
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        info = zipfile.ZipInfo("bird-press-kit/LISEZ-MOI.txt", date_time=(2026, 12, 2, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(info, README)
        for arc, src in files:
            info = zipfile.ZipInfo(f"bird-press-kit/{arc}", date_time=(2026, 12, 2, 0, 0, 0))
            info.compress_type = zipfile.ZIP_STORED if src.suffix == ".png" else zipfile.ZIP_DEFLATED
            z.writestr(info, src.read_bytes())
    return files


if __name__ == "__main__":
    thumbs()
    site_files()
    files = archive()
    by_folder: dict[str, list[int]] = {}
    for arc, src in files:
        key = arc.split("/")[0]
        by_folder.setdefault(key, []).append(src.stat().st_size)
    for k, v in by_folder.items():
        print(f"{k:12} {len(v):3} files {sum(v) / 1e6:6.2f} MB")
    print(f"zip {(SITE / 'bird-press-kit.zip').stat().st_size / 1e6:.2f} MB")
