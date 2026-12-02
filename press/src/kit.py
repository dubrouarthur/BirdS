"""Press kit for the site: gallery thumbnails, logo copies, the downloadable archive and the internal asset list.

    .venv/bin/python press/src/kit.py

Run after docs.py + pdf.js (press/pdf/) and optimize.py / render.js (screenshots, logos, visuals). Writes, under
site/assets/presse/: thumb/<shot>-<light|dark>.webp (960 px wide, the press page gallery), logos/*.svg (the official
SVGs), the public PDFs, and bird-press-kit.zip (fixed timestamps: the same inputs give the same file).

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
THUMB_W = 960
STAMP = (2026, 12, 2, 0, 0, 0)
SHOTS = ["chat-empty", "deck-canvas", "sourced-answer", "chart", "morning-brief", "reasoning", "studio"]
DOCS = {  # name -> (zip folder, lang)
    "communique-01-petit-modele-francais-fr": ("communiques", "fr"),
    "release-01-small-french-model-en": ("communiques", "en"),
    "fiche-produit-fr": ("fiches", "fr"),
    "fact-sheet-en": ("fiches", "en"),
    "messages-cles-faq-fr": ("fiches", "fr"),
    "key-messages-faq-en": ("fiches", "en"),
}
RIGHTS_FR = (
    "Textes, captures et visuels : reproduction autorisée pour un usage éditorial consacré à Bird, avec la mention "
    "« Bird ». Les captures et les visuels d’en-tête montrent des données tierces sous licence, à créditer comme indiqué "
    "ci-dessous. Le nom Bird et les logos sont des signes distinctifs de Bird AI : usage éditorial uniquement, sans "
    "modification, n’impliquant ni partenariat ni approbation."
)
RIGHTS_EN = (
    "Texts, screenshots and visuals: reproduction allowed for editorial use about Bird, credited “Bird”. The screenshots "
    "and header visuals show licensed third-party data, to be credited as listed below. The Bird name and logos are "
    "distinctive signs of Bird AI: editorial use only, unmodified, implying no partnership or endorsement."
)
DEMO_FR = (
    "Captures : l’interface réelle de Bird, sur un scénario de démonstration ; les cartes affichent les données publiques "
    "enregistrées pour ce scénario, avec leur source et leur licence."
)
DEMO_EN = (
    "Screenshots: Bird’s real interface, on a demonstration scenario; the cards show the public data recorded for that "
    "scenario, with their source and licence."
)
CREDITS = {  # shot -> credits to carry with the image (as shown in the card itself)
    "sourced-answer": "OpenAlex (CC0)",
    "chart": "Eurostat (réutilisation autorisée avec mention de la source / reuse authorised, source credited)",
    "morning-brief": "MET Norway (CC BY 4.0) ; calendrier.api.gouv.fr, data.education.gouv.fr (Licence Ouverte 2.0) ; BCE / ECB",
    "hero": "MET Norway (CC BY 4.0) ; Eurostat ; calendrier.api.gouv.fr, data.education.gouv.fr (Licence Ouverte 2.0) ; BCE / ECB",
}
USE = {
    "chat-empty": "Accueil du chat, vue bureau / Chat home, desktop view",
    "deck-canvas": "Présentation dans le canevas, export .pptx / A deck in the canvas, .pptx export",
    "sourced-answer": "Réponse sourcée, publications scientifiques / Sourced answer, scientific papers",
    "chart": "Graphique d’une statistique publique / Chart of a public statistic",
    "morning-brief": "Brief du matin / Morning brief",
    "reasoning": "Niveaux de réflexion / Reasoning levels",
    "studio": "Bird AI Studio, création d’un agent / Building an agent",
}
README = f"""Kit presse Bird / Bird press kit · askbird.io

{RIGHTS_FR}
{DEMO_FR}

{RIGHTS_EN}
{DEMO_EN}

communiques/   Communiqué de presse (FR) et press release (EN), PDF et Markdown
fiches/        Fiche produit (FR) et fact sheet (EN), une page ; messages clés et questions fréquentes (FR et EN)
logos/         Logos officiels : SVG et PNG transparents (512, 1024, 2048 px), pour fond clair et pour fond sombre
captures/      Captures de l'interface, échelle 2, thème clair et sombre (PNG)
visuels/       Visuels d'en-tête 1600 x 900 et 3200 x 1800, image de partage 1200 x 630 (PNG)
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


def entries() -> list[tuple[str, Path | bytes, str, str]]:
    """(path in the archive, source file or bytes, use, credits)."""
    out: list[tuple[str, Path | bytes, str, str]] = []
    for name, (folder, lang) in DOCS.items():
        md = typo(public((PRESS / f"{name}.md").read_text(encoding="utf-8")), lang).encode("utf-8")
        out += [(f"{folder}/{name}.pdf", PRESS / "pdf" / f"{name}.pdf", "Texte presse (PDF)", "Bird"),
                (f"{folder}/{name}.md", md, "Texte presse (Markdown, à reprendre)", "Bird")]
    for p in sorted((PRESS / "logos" / "svg").glob("*.svg")) + sorted((PRESS / "logos" / "png").glob("*.png")):
        bg = "fond clair / light background" if "dark-on-light" in p.name else "fond sombre / dark background"
        out.append((f"logos/{p.suffix[1:]}/{p.name}", p, f"Logo, {bg}", "Bird AI, usage éditorial sans modification"))
    for p in sorted((PRESS / "screenshots" / "png").glob("*.png")):
        shot = re.sub(r"^bird-|-(light|dark)\.png$", "", p.name)
        out.append((f"captures/{p.name}", p, USE[shot], "Bird" + (f" ; {CREDITS[shot]}" if shot in CREDITS else "")))
    for p in sorted((PRESS / "visuals").glob("*.png")):
        use = "Image de partage / Share image" if "og-" in p.name else "Visuel d’en-tête / Header visual"
        out.append((f"visuels/{p.name}", p, use, "Bird" + ("" if "og-" in p.name else f" ; {CREDITS['hero']}")))
    return out


def file_list(items: list[tuple[str, Path | bytes, str, str]]) -> str:
    rows = []
    for arc, src, use, cred in items:
        n = len(src) if isinstance(src, bytes) else src.stat().st_size
        d = "texte" if isinstance(src, bytes) else dims(src)
        rows.append(f"| `{arc}` | {d} | {ko(n)} | {use} | {cred} |")
    return (
        "# Kit presse Bird : liste des fichiers / file list\n\n"
        f"{RIGHTS_FR}\n\n{DEMO_FR}\n\n{RIGHTS_EN}\n\n{DEMO_EN}\n\n"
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
    thumbs()
    site_files()
    items = entries()
    archive(items)
    internal_assets(items)
    print(f"{len(items) + 2} files, zip {(SITE / 'bird-press-kit.zip').stat().st_size / 1e6:.2f} MB")
