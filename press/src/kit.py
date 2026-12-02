"""Press kit for the site: logo copies, the public PDFs, the downloadable archive and the internal asset list.

    .venv/bin/python press/src/kit.py

Run after docs.py + pdf.js (press/pdf/) and render.js / optimize.py (logos, drawn visuals). Writes, under
site/assets/presse/: logos/*.svg (the official SVGs), the public PDFs, and bird-press-kit.zip (fixed timestamps: the
same inputs give the same file). No screenshot anywhere in the kit (owner decision, December 2026): logos and drawn
illustrations only.

What a journalist gets is press-facing only: the Markdown of the ZIP is docs.public() (no « À compléter »
placeholder), the ZIP carries a public file list (FICHIERS.md: dimensions, weight, use, credits and licences) and
never press/ASSETS.md (build recipe) nor press/interne/ (spokesperson guide). The logo clear-space sheet stays out
until the brand owner signs its rules off. Sizes use the site's page-weight convention: 1 Ko = 1000 octets.
"""

from __future__ import annotations

import re
import shutil
import sys
import zipfile
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from docs import public, typo  # noqa: E402

PRESS = Path(__file__).resolve().parents[1]
ROOT = PRESS.parent
SITE = ROOT / "site" / "assets" / "presse"
STAMP = (2026, 12, 2, 0, 0, 0)
DOCS = {  # name -> (zip folder, lang)
    "communique-01-petit-modele-francais-fr": ("communiques", "fr"),
    "release-01-small-french-model-en": ("communiques", "en"),
    "fiche-produit-fr": ("fiches", "fr"),
    "fact-sheet-en": ("fiches", "en"),
    "messages-cles-faq-fr": ("fiches", "fr"),
    "key-messages-faq-en": ("fiches", "en"),
}
RIGHTS_FR = (
    "Textes et visuels : reproduction autorisée pour un usage éditorial consacré à Bird, avec la mention « Bird ». "
    "Le nom Bird et les logos sont des signes distinctifs de Bird Models : usage éditorial uniquement, sans modification, "
    "n’impliquant ni partenariat ni approbation."
)
RIGHTS_EN = (
    "Texts and visuals: reproduction allowed for editorial use about Bird, credited “Bird”. The Bird name and logos are "
    "distinctive signs of Bird Models: editorial use only, unmodified, implying no partnership or endorsement."
)
README = f"""Kit presse Bird / Bird press kit · askbird.io

{RIGHTS_FR}

{RIGHTS_EN}

communiques/   Communiqué de presse (FR) et press release (EN), PDF et Markdown
fiches/        Fiche produit (FR) et fact sheet (EN), une page ; messages clés et questions fréquentes (FR et EN)
logos/         Logos officiels : SVG et PNG transparents (512, 1024, 2048 px), pour fond clair et pour fond sombre
visuels/       Visuels dessinés : en-têtes 1600 x 900 et 3200 x 1800, thème clair et sombre ; image de partage 1200 x 630 (PNG)
FICHIERS.md    Liste des fichiers : dimensions, poids, usage, crédits et licences / File list with credits and licences
"""


def ko(n: int) -> str:
    return "< 1 Ko" if n < 1000 else f"{round(n / 1000)} Ko"


def dims(p: Path) -> str:
    if p.suffix == ".svg":
        m = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', p.read_text(encoding="utf-8"))
        return f"vectoriel ({m.group(1)} × {m.group(2)})" if m else "vectoriel"
    if p.suffix == ".pdf":
        return "A4"
    with Image.open(p) as im:
        return f"{im.width} × {im.height} px"


def site_files() -> None:
    (SITE / "logos").mkdir(parents=True, exist_ok=True)
    for svg in sorted((PRESS / "logos" / "svg").glob("*.svg")):
        shutil.copyfile(svg, SITE / "logos" / svg.name)
    for name in DOCS:
        shutil.copyfile(PRESS / "pdf" / f"{name}.pdf", SITE / f"{name}.pdf")


def entries() -> list[tuple[str, Path | bytes, str, str]]:
    """(path in the archive, source file or bytes, use, credits)."""
    out: list[tuple[str, Path | bytes, str, str]] = []
    for name, (folder, lang) in DOCS.items():
        md = typo(public((PRESS / f"{name}.md").read_text(encoding="utf-8")), lang).encode("utf-8")
        out += [(f"{folder}/{name}.pdf", PRESS / "pdf" / f"{name}.pdf", "Texte presse (PDF)", "Bird"),
                (f"{folder}/{name}.md", md, "Texte presse (Markdown, à reprendre)", "Bird")]
    for p in sorted((PRESS / "logos" / "svg").glob("*.svg")) + sorted((PRESS / "logos" / "png").glob("*.png")):
        bg = "fond clair / light background" if "dark-on-light" in p.name else "fond sombre / dark background"
        out.append((f"logos/{p.suffix[1:]}/{p.name}", p, f"Logo, {bg}", "Bird Models, usage éditorial sans modification"))
    for p in sorted((PRESS / "visuals").glob("*.png")):
        use = "Image de partage / Share image" if "og-" in p.name else "Visuel d’en-tête, illustration dessinée / Header visual, drawn illustration"
        out.append((f"visuels/{p.name}", p, use, "Bird"))
    return out


def file_list(items: list[tuple[str, Path | bytes, str, str]]) -> str:
    rows = []
    for arc, src, use, cred in items:
        n = len(src) if isinstance(src, bytes) else src.stat().st_size
        d = "texte" if isinstance(src, bytes) else dims(src)
        rows.append(f"| `{arc}` | {d} | {ko(n)} | {use} | {cred} |")
    return (
        "# Kit presse Bird : liste des fichiers / file list\n\n"
        f"{RIGHTS_FR}\n\n{RIGHTS_EN}\n\n"
        "Poids : 1 Ko = 1000 octets.\n\n"
        "| Fichier | Dimensions | Poids | Usage | Crédits et licences |\n|---|---|---|---|---|\n" + "\n".join(rows) + "\n"
    )


def archive(items: list[tuple[str, Path | bytes, str, str]]) -> None:
    dest = SITE / "bird-press-kit.zip"

    def put(z: zipfile.ZipFile, arc: str, data: bytes, stored: bool = False) -> None:
        info = zipfile.ZipInfo(f"bird-press-kit/{arc}", date_time=STAMP)
        info.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
        z.writestr(info, data)

    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        put(z, "LISEZ-MOI.txt", README.encode("utf-8"))
        put(z, "FICHIERS.md", file_list(items).encode("utf-8"))
        for arc, src, _, _ in items:
            data = src if isinstance(src, bytes) else src.read_bytes()
            put(z, arc, data, stored=arc.endswith(".png"))


def internal_assets(items: list[tuple[str, Path | bytes, str, str]]) -> None:
    """press/ASSETS.md (internal, never zipped): the build notes by hand above the marker, the table regenerated below."""
    path = PRESS / "ASSETS.md"
    head = path.read_text(encoding="utf-8").split("<!-- table:start -->")[0]
    web = [(f"site/assets/presse/{p.name}", p) for p in sorted(SITE.glob("*.*")) if p.suffix in (".webp", ".png", ".pdf", ".zip")]
    rows = [f"| `{a}` | {'texte' if isinstance(s, bytes) else dims(s)} | {ko(len(s) if isinstance(s, bytes) else s.stat().st_size)} | {u} |" for a, s, u, _ in items]
    rows += [f"| `{a}` | {dims(p) if p.suffix != '.zip' else 'archive'} | {ko(p.stat().st_size)} | Page Presse du site |" for a, p in web]
    path.write_text(head + "<!-- table:start -->\n| Fichier | Dimensions | Poids | Usage |\n|---|---|---|---|\n" + "\n".join(rows) + "\n", encoding="utf-8")


if __name__ == "__main__":
    site_files()
    items = entries()
    archive(items)
    internal_assets(items)
    print(f"{len(items) + 2} files, zip {(SITE / 'bird-press-kit.zip').stat().st_size / 1e6:.2f} MB")
