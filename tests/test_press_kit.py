"""The press kit (press/, site/presse.html, site/en/press.html, site/assets/presse/): press-facing only, no withdrawn
figure, no unfinished placeholder, honest captions, and the newsroom's language switch on the right page."""

from __future__ import annotations

import html
import importlib.util
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PRESS = ROOT / "press"
SITE = ROOT / "site"
ASSETS = SITE / "assets" / "presse"
PAGES = {"fr": SITE / "presse.html", "en": SITE / "en" / "press.html"}
PUBLIC_MD = [
    "communique-01-petit-modele-francais-fr.md",
    "release-01-small-french-model-en.md",
    "fiche-produit-fr.md",
    "fact-sheet-en.md",
    "messages-cles-faq-fr.md",
    "key-messages-faq-en.md",
]
# Owner decision: the kit's only figures are « 4 milliards de paramètres » and « environ 100 fois plus petit ».
BANNED = re.compile(
    r"\bWh\b|\bmL\b|0,07|0,011|0\.07|0\.011|Gemini|ChatGPT|OpenAI|15 décembre|15 December|webinaire|webinar|\bGPU|"
    r"cartes? graphiques?|hébergé en France|entraîné en France|100 % français",
    re.I,
)
PLACEHOLDER = re.compile(r"À compléter|To be completed", re.I)


def _docs():
    spec = importlib.util.spec_from_file_location("press_docs", PRESS / "src" / "docs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _kit_block(lang: str) -> str:
    s = PAGES[lang].read_text(encoding="utf-8")
    return re.search(r"<main\b.*?</main>", s, re.S).group(0)


def _text(fragment: str) -> str:
    t = re.sub(r"<[^>]+>", " ", fragment)
    return " ".join(html.unescape(t).replace(" ", " ").replace(" ", " ").split())


def _zip() -> zipfile.ZipFile:
    return zipfile.ZipFile(ASSETS / "bird-press-kit.zip")


def _zip_texts() -> dict[str, str]:
    with _zip() as z:
        return {n: z.read(n).decode("utf-8") for n in z.namelist() if n.endswith((".md", ".txt"))}


def test_public_strips_every_placeholder_line():
    docs = _docs()
    md = "# T\n\n- a : ok\n- Tarifs : [À compléter : prix]\n- b [À compléter : x] · [To be completed: y]\n\n| A | B |\n|---|---|\n| SIREN | [À compléter : s] |\n| ok | ok |\n\n## Contact presse\n\n[À compléter : contact]\n"
    out = docs.public(md)
    assert not PLACEHOLDER.search(out)
    assert "Tarifs" not in out and "SIREN" not in out and "Contact presse" not in out
    assert "- a : ok" in out and "- b" in out and "| ok | ok |" in out


@pytest.mark.parametrize("name", PUBLIC_MD)
def test_press_texts_carry_no_withdrawn_figure_or_em_dash(name):
    md = (PRESS / name).read_text(encoding="utf-8")
    assert not BANNED.search(md), BANNED.search(md).group(0)
    assert "—" not in md


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_press_page_has_no_withdrawn_figure_placeholder_or_em_dash(lang):
    main = _kit_block(lang)
    text = _text(main)
    assert not BANNED.search(text), BANNED.search(text).group(0)
    assert not PLACEHOLDER.search(text)
    assert "—" not in text
    # the public FAQ never states what Bird runs on today, nor that no per-request figure exists (the site shows one)
    assert "certifiée" not in text and "certified" not in text
    assert "chiffre par requête" not in text and "per-request figure" not in text


def test_nothing_public_holds_a_placeholder():
    for p in SITE.rglob("*"):
        if p.suffix in (".html", ".md", ".txt", ".json", ".js", ".css"):
            assert not PLACEHOLDER.search(p.read_text(encoding="utf-8", errors="ignore")), p
    for name, text in _zip_texts().items():
        assert not PLACEHOLDER.search(text), name
        assert not BANNED.search(text), (name, BANNED.search(text).group(0))


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="pdftotext not installed")
def test_public_pdfs_hold_no_placeholder_or_withdrawn_figure():
    pdfs = sorted(ASSETS.glob("*.pdf"))
    assert len(pdfs) == 6
    for pdf in pdfs:
        text = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
        assert not PLACEHOLDER.search(text), pdf.name
        assert not BANNED.search(text), (pdf.name, BANNED.search(text).group(0))


def test_zip_is_press_facing_only():
    with _zip() as z:
        names = z.namelist()
        assert z.testzip() is None
    flat = " ".join(names)
    assert "bird-press-kit/LISEZ-MOI.txt" in names and "bird-press-kit/FICHIERS.md" in names
    for internal in ("ASSETS.md", "interne", "porte-parole", "zone-de-protection", "messages-cles.md", "messages-cles.pdf"):
        assert internal not in flat, internal
    for name in PUBLIC_MD:
        assert any(n.endswith(name) for n in names) and any(n.endswith(name.replace(".md", ".pdf")) for n in names), name
    texts = _zip_texts()
    for t in texts.values():
        assert "serve.py" not in t and "--demo" not in t and "/tmp/" not in t
    assert "scénario de démonstration" in texts["bird-press-kit/LISEZ-MOI.txt"]
    assert "MET Norway (CC BY 4.0)" in texts["bird-press-kit/FICHIERS.md"]


def test_internal_spokesperson_guide_stays_internal():
    assert (PRESS / "interne" / "messages-cles-porte-parole.md").exists()
    assert not (PRESS / "messages-cles.md").exists()
    for page in PAGES.values():
        s = page.read_text(encoding="utf-8")
        assert "porte-parole" not in s and "messages-cles.pdf" not in s


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_every_press_asset_link_exists(lang):
    s = PAGES[lang].read_text(encoding="utf-8")
    hrefs = set(re.findall(r'(?:href|src)="(/assets/presse/[^"]+)"', s))
    assert len(hrefs) > 20
    for h in hrefs:
        assert (SITE / h.lstrip("/")).is_file(), h


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_gallery_full_size_link_matches_the_theme(lang):
    s = PAGES[lang].read_text(encoding="utf-8")
    figs = re.findall(r'<figure class="press-shot">(.*?)</figure>', s)
    assert len(figs) == 7
    for f in figs:
        links = re.findall(r'<a class="th-(l|d)" href="/assets/presse/bird-[\w-]+-(light|dark)\.webp"[^>]*><img src="/assets/presse/thumb/bird-[\w-]+-(light|dark)\.webp"', f)
        assert sorted(x[0] for x in links) == ["d", "l"], f
        for cls, full, thumb in links:
            assert full == thumb and full[0] == cls


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_captions_say_demonstration_scenario(lang):
    text = _text(_kit_block(lang))
    assert ("scénario de démonstration" if lang == "fr" else "demonstration scenario") in text
    assert "application réelle" not in text and "real app" not in text
    assert "présentation générée" not in text and "generated deck" not in text


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_size_figure_keeps_its_qualifier(lang):
    s = PAGES[lang].read_text(encoding="utf-8")
    dd = re.findall(r"<dd>(.*?)<small>", s)
    size = [d for d in dd if "100" in d]
    assert size and _text(size[0]).startswith("Environ 100" if lang == "fr" else "About 100")


def test_release_one_matches_the_kit_text():
    """Release n°1 on /presse is the live text: the kit's Markdown carries the same headline, quote and boilerplate."""
    md = (PRESS / "communique-01-petit-modele-francais-fr.md").read_text(encoding="utf-8")
    page = _text(PAGES["fr"].read_text(encoding="utf-8"))
    head = re.search(r"^# (.+)$", md, re.M).group(1)
    quote = re.search(r"^> (« .+ »)$", md, re.M).group(1)
    about = re.search(r"## À propos de Bird\n\n(.+)", md).group(1)
    for part in (head, quote, about):
        assert " ".join(part.split()) in page, part[:60]


def test_french_typography_in_the_newsroom():
    main = _kit_block("fr")
    for t in re.findall(r">([^<]+)<", main):
        assert not re.search(r" [:;?!»]|« ", t), t


def test_header_language_link_matches_the_alternate():
    for page in sorted(SITE.glob("*.html")) + sorted((SITE / "en").glob("*.html")):
        s = page.read_text(encoding="utf-8")
        other = "fr" if page.parent.name == "en" else "en"
        alt = re.search(rf'<link rel="alternate" hreflang="{other}" href="([^"]+)"', s)
        if not alt:
            continue
        nav = re.search(r'<nav class="nav".*?</nav>', s, re.S).group(0)
        link = re.search(rf'<a href="([^"]+)" hreflang="{other}"', nav)
        assert link and link.group(1) == alt.group(1), (page.name, link and link.group(1), alt.group(1))


def test_site_css_braces_balance():
    """An unclosed rule swallows every rule after it (the press and Bird Documents styles were lost that way)."""
    css = re.sub(r"/\*.*?\*/", "", (SITE / "assets" / "site.css").read_text(encoding="utf-8"), flags=re.S)
    depth = 0
    for line in css.split("\n"):
        depth += line.count("{") - line.count("}")
        assert depth >= 0
        if re.match(r"^[.#:a-z\[]", line) and "{" in line:
            assert depth == 1, line
    assert depth == 0
