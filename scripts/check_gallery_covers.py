"""Render eight native PPTX covers with LibreOffice, then identify the nearest About artwork.

The sampled RGB agreement detects wrong themes or layouts. It is not a typography
score or a live model evaluation. --production reads only the public contact sheet.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx
import pypdfium2 as pdf
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from birds.canvas.birddeck import Deck  # noqa: E402
from birds.harness import agentfirst  # noqa: E402

# French titles in gallery order. Short captions exercise the cover's text layout, not exact transcription.
CASES = (
    ("Les forêts d’altitude", "À la lisière des alpages", "Atlas du vivant"),
    ("La forme des fleurs", "Ce que voit un pollinisateur", "Cahiers botaniques"),
    ("Le verre en couleurs", "La lumière du vitrail", "Arts du verre"),
    ("L’art de la gravure", "Du dessin à l’épreuve sur papier", "Cabinet des estampes"),
    ("Une saison au jardin", "Les floraisons du printemps", "Observatoire du jardin"),
    ("Terres d’ocre", "Les pigments du Luberon", "Carnets d’atelier"),
    ("Affiches en ville", "Lire la rue en grand", "Arts graphiques"),
    ("Jardins du littoral", "Cultiver entre le vent et les embruns", "Promenades"),
)


def build(folder, i, title, subtitle, kicker):
    prompt = f"Crée une présentation sur les ventes dans le style de « {title} » sur la page À propos."
    hint, tools = agentfirst.hint(prompt, False, "fr", {"make_slides"}, deck=True)
    themes = re.findall(r'theme="([a-z]+)"', hint)
    if "make_deck" not in tools or len(themes) != 1 or 'motif="auto"' not in hint or 'layout="auto"' not in hint:
        raise ValueError(f"{title}: missing or ambiguous native direction")
    deck = Deck(title, subtitle, theme=themes[0], folder=folder)
    deck.cover(kicker=kicker)
    deck.save(f"{i}.pptx", sources_slide=False)
    return themes[0]


def sample(image, left=0, top=0):
    return [image.getpixel((x+left, y+top))[:3] for y in range(5, 720, 10) for x in range(5, 1280, 10)]


def agreement(pixels, reference):
    matches = sum(max(abs(a-b) for a, b in zip(p, q, strict=True)) <= 12
                  for p, q in zip(pixels, reference, strict=True))
    return 100 * matches / len(reference)


def check(folder, sheet):
    if sheet.size != (2592, 2944):
        raise ValueError("The About contact sheet geometry changed")
    samples = [sample(sheet, 8 + i % 2 * 1296, 8 + i // 2 * 736) for i in range(len(CASES))]
    themes = [build(folder, i, *case) for i, case in enumerate(CASES)]
    subprocess.run(["soffice", "--headless", f"-env:UserInstallation={folder.as_uri()}/profile",
                    "--convert-to", "pdf", "--outdir", str(folder), *sorted(folder.glob("*.pptx"))],
                   check=True, timeout=120, stdout=subprocess.DEVNULL)
    failed = []
    for i, theme in enumerate(themes):
        with pdf.PdfDocument(folder / f"{i}.pdf") as doc:
            page = doc[0]
            pixels = sample(page.render(scale=1280/page.get_width()).to_pil())
        scores = [agreement(pixels, ref) for ref in samples]
        other = max(score for j, score in enumerate(scores) if j != i)
        print(f"{theme} {scores[i]:.1f}% (closest other artwork {other:.1f}%)")
        if scores[i] <= other or scores[i] < 80:
            failed.append(theme)
    if failed:
        raise SystemExit("Inspect the rendered covers: " + ", ".join(failed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--production", action="store_true")
    args = parser.parse_args()
    data = (ROOT / "site/assets/office/couvertures.webp").read_bytes()
    if args.production:
        url = "https://www.askbird.io/a-propos/assets/office/couvertures.webp"
        if httpx.get(url, timeout=30, follow_redirects=False).raise_for_status().content != data:
            raise SystemExit("The public contact sheet differs from this checkout")
    print("About gallery SHA-256", hashlib.sha256(data).hexdigest())
    with tempfile.TemporaryDirectory() as directory, Image.open(io.BytesIO(data)) as sheet:
        check(Path(directory).resolve(), sheet)


if __name__ == "__main__":
    main()
