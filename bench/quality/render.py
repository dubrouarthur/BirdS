"""Review locally rendered PDFs from the eight synthetic briefs. No office process here."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from unicodedata import normalize
from xml.etree import ElementTree as ET

# Named text anchors must be visible to the PDF text extractor on the intended page.
# This check complements the OOXML rubric. It is not a perceptual quality measurement.
PAGES = {
    "slides-lighthouse": [["VIGIE / 2027", "Veille côtière", "Sécurité des ports"]],
    "slides-repairs": [["On-time repairs", "84", "92", "76", "88", "East leads South", "16 pts"]],
    "slides-reuse": [["Seconde vie", "Atelier pilote", "1/3"], ["Matière sauvée", "240 kg", "180 kg", "2/3"],
                     ["Suite du pilote", "75%", "3/3"]],
    "slides-briefing": [["Service recovery", "April review"], ["Backlog", "March 240", "April 180", "Reduction 25%"]],
    "word-briefing": [["Bilan des ateliers", "75%"], ["Prochaine session", "Invitations", "Relance"]],
    "word-policy": [["LOG-04", "Déclenchement", "Page 1 sur 3"], ["LOG-04", "Mode dégradé", "Page 2 sur 3"],
                    ["LOG-04", "Reprise", "Page 3 sur 3"]],
}
FLOW = {
    "word-minutes": ["Atlas", "Décisions", "Decisions", "L-17", "L-23", "12 June 2027"],
    "word-sourcing": ["Supply decision", "Quotes", "Cobalt", "Indigo", "Ochre", "Recommendation"],
}


def compact(text):
    return re.sub(r"\s+", "", normalize("NFKC", text).casefold()).replace("‑", "-").replace("‐", "-")


def review(task, pdf):
    """Use a fresh PDF exported from the matching saved document in an isolated converter."""
    path = Path(pdf).resolve(strict=True)
    raw = subprocess.run(["pdftotext", "-bbox", str(path), "-"], check=True, capture_output=True, timeout=20).stdout
    tree = ET.fromstring(raw)
    pages = []
    outside = 0
    for page in tree.findall(".//{*}page"):
        w, h = float(page.attrib["width"]), float(page.attrib["height"])
        words = []
        for item in page.findall(".//{*}word"):
            a = item.attrib
            if (float(a["xMin"]) < -1 or float(a["xMax"]) > w+1
                    or float(a["yMin"]) < -1 or float(a["yMax"]) > h+1):
                outside += 1
            words.append(item.text or "")
        pages.append(compact(" ".join(words)))
    if task in FLOW:
        groups, actual = [FLOW[task]], ["".join(pages)]
    else:
        groups, actual = PAGES[task], pages
    missing = sum(compact(key) not in (actual[i] if i < len(actual) else "")
                  for i, group in enumerate(groups) for key in group)
    return {"nonempty_pages": bool(pages) and all(pages), "page_count": len(groups) == len(actual),
            "anchors": missing == 0, "inside_page": outside == 0}
