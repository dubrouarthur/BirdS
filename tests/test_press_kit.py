"""The press kit (press/, site/presse.html, site/en/press.html, site/assets/presse/): press-facing only, no withdrawn
figure, no unfinished placeholder, no screenshot anywhere (page, ZIP, PDF), no em dash, no quote but Arthur Dubrou's,
and the newsroom's language switch on the right page."""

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
# No per-request energy or water, no comparison with another assistant, no « N fois moins », no launch date or
# webinar, never the hardware, the base model or where the model runs.
BANNED = re.compile(
    r"\bWh\b|\bkWh\b|\bmL\b|millilit|0,07|0,011|0\.07|0\.011|Gemini|ChatGPT|OpenAI|Altman|Claude\b|"
    r"\bfois moins\b|\btimes less\b|\btimes fewer\b|\d+\s?[x×] moins|\d+\s?[x×] less|"
    r"15 décembre|15 December|December 15|webinaire|webinar|\bGPU|cartes? graphiques?|graphics cards?|Nvidia|\bH100\b|"
    r"modèle de base|base model|Où tourne|Where does the model run|hébergé en France|entraîné en France|100 % français",
    re.I,
)
SCREENSHOT = re.compile(r"captures? d[’']écran|\bcaptures?\b|screenshots?|screen captures?|\bthumb/", re.I)
QUOTE_FR = (
    "« On nous a habitués à croire qu’une IA performante devait être gigantesque. Nous pensons l’inverse : la bonne IA "
    "est celle qui a la bonne taille pour la tâche, et qui peut tourner sur une énergie propre, produite près de chez "
    "nous. Bird est petit par conviction. »"
)
QUOTE_EN = (
    "“We have been taught to believe that a powerful AI must be gigantic. We think the opposite: the right AI is the "
    "one sized for the task, and able to run on clean energy produced close to home. Bird is small by conviction.”"
)
# what the kit publishes (site/assets/presse/): logos (SVG), drawn visuals, the share image, the PDFs and the ZIP
ALLOWED_ASSETS = re.compile(
    r"logos/bird-(logo-(horizontal|stacked)|mark)-(dark-on-light|light-on-dark)\.svg|bird-hero-(light|dark)\.webp|"
    r"bird-og-1200x630\.png|[\w-]+\.pdf|bird-press-kit\.zip"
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


def _kit_only(lang: str) -> str:
    """What page.py writes: the kit below release n°1, the hero's download line and the release's PDF links."""
    s = PAGES[lang].read_text(encoding="utf-8")
    parts = re.findall(r"<!-- kit(?:-hero|-release)?:start -->(.*?)<!-- kit(?:-hero|-release)?:end -->", s, re.S)
    assert len(parts) == 3
    return "".join(parts)


def _norm(t: str) -> str:
    return " ".join(t.replace("\u00a0", " ").replace("\u202f", " ").split())


def _pdf_text(pdf: Path) -> str:
    return subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True, check=True).stdout


def _kit_texts() -> dict[str, str]:
    """Every text a journalist reads: the press Markdown, the pages' <main> and meta, the ZIP's texts, the PDFs."""
    public = _docs().public  # the drafts keep the owner's « À compléter » fields; the public text never does
    out = {name: public((PRESS / name).read_text(encoding="utf-8")) for name in PUBLIC_MD}
    for lang, page in PAGES.items():
        s = page.read_text(encoding="utf-8")
        out[f"page-{lang}"] = _text(_kit_block(lang))
        out[f"meta-{lang}"] = " ".join(re.findall(r'<meta (?:name|property)="(?:description|og:description)" content="([^"]+)"', s))
    out.update(_zip_texts())
    if shutil.which("pdftotext"):
        out.update({pdf.name: _pdf_text(pdf) for pdf in sorted(ASSETS.glob("*.pdf"))})
    return out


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
    assert "visuels/" in texts["bird-press-kit/LISEZ-MOI.txt"]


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
    assert len(hrefs) >= 15
    for h in hrefs:
        assert (SITE / h.lstrip("/")).is_file(), h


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
    for t in re.findall(r">([^<]+)<", _kit_only("fr")):
        assert not re.search(r" [:;?!»]|« ", t), t


def test_header_language_link_matches_the_alternate():
    for page in sorted(SITE.glob("*.html")) + sorted((SITE / "en").glob("*.html")):
        s = page.read_text(encoding="utf-8")
        other = "fr" if page.parent.name == "en" else "en"
        alt = re.search(rf'<link rel="alternate" hreflang="{other}" href="([^"]+)"', s)
        if not alt:
            continue
        header = re.search(r'<header class="site-header">.*?</header>', s, re.S).group(0)  # « EN » / « FR », always shown
        link = re.search(rf'<a class="lang-link" href="([^"]+)" hreflang="{other}"', header)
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


# ---- owner rules (December 2026): no screenshot anywhere, no unreliable figure, no em dash, no invented quote


def test_no_screenshot_file_in_the_kit():
    """« Pas de captures d'écran nulle part, ni en communication » : logos and drawn visuals only."""
    assert not (PRESS / "screenshots").exists()
    assert not (ASSETS / "thumb").exists()
    assert not (PRESS / "src" / "capture.js").exists()
    for p in ASSETS.rglob("*"):
        if p.is_file():
            assert ALLOWED_ASSETS.fullmatch(p.relative_to(ASSETS).as_posix()), p
    for p in (PRESS / "visuals").iterdir():
        assert re.fullmatch(r"bird-(hero-(1600x900|3200x1800)-(light|dark)|og-1200x630)\.(png|webp)", p.name), p
    for src in ("hero.html", "og.html"):  # the visuals are drawn: no raster image but the official logo SVGs
        for img in re.findall(r'src="([^"]+)"', (PRESS / "src" / src).read_text(encoding="utf-8")):
            assert img.startswith("../logos/svg/") and img.endswith(".svg"), (src, img)


def test_no_screenshot_in_the_zip():
    with _zip() as z:
        names = [n.removeprefix("bird-press-kit/") for n in z.namelist()]
    assert not any(n.startswith("captures/") for n in names)
    for n in names:
        if n.endswith((".png", ".webp", ".jpg", ".jpeg")):
            assert n.startswith(("logos/png/", "visuels/bird-hero-", "visuels/bird-og-")), n
    for name, text in _zip_texts().items():
        assert not SCREENSHOT.search(text), (name, SCREENSHOT.search(text).group(0))


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_no_screenshot_on_the_press_page(lang):
    s = PAGES[lang].read_text(encoding="utf-8")
    for src in re.findall(r'<(?:img|source)\b[^>]*\b(?:src|srcset)="([^"]+)"', s):
        assert src.endswith(".svg"), src
    assert "press-shot" not in s and "/thumb/" not in s
    text = _text(_kit_block(lang)) + " " + _kit_texts()[f"meta-{lang}"]
    assert not SCREENSHOT.search(text), SCREENSHOT.search(text).group(0)


@pytest.mark.skipif(not shutil.which("pdfimages"), reason="pdfimages not installed")
def test_no_image_inside_the_pdfs():
    for pdf in [*sorted(ASSETS.glob("*.pdf")), *sorted((PRESS / "pdf").glob("*.pdf"))]:
        rows = subprocess.run(["pdfimages", "-list", str(pdf)], capture_output=True, text=True, check=True).stdout
        assert len(rows.strip().splitlines()) <= 2, pdf.name  # header lines only: no embedded raster


def test_every_kit_text_keeps_the_owner_rules():
    texts = _kit_texts()
    assert len(texts) >= len(PUBLIC_MD) + 4
    for name, text in texts.items():
        assert not BANNED.search(text), (name, BANNED.search(text).group(0))
        assert not PLACEHOLDER.search(text), name
        assert "—" not in text, name
        assert not SCREENSHOT.search(text), (name, SCREENSHOT.search(text).group(0))


def test_the_only_quote_is_arthur_dubrous():
    """No invented quote or spokesperson: one quote, word for word, signed Arthur Dubrou, cofounder."""
    for name in PUBLIC_MD:
        md = (PRESS / name).read_text(encoding="utf-8")
        quotes = [_norm(q) for q in re.findall(r"^> ([«“].+[»”])$", md, re.M)]
        assert quotes in ([], [_norm(QUOTE_FR)], [_norm(QUOTE_EN)]), name
        assert len(re.findall(r"^>", md, re.M)) in (0, 3), name  # the quote, a blank line, the signature
        for sig in re.findall(r"^> ([^«“\n].+)$", md, re.M):
            assert sig in ("Arthur Dubrou, cofondateur de Bird Models", "Arthur Dubrou, co-founder of Bird Models"), sig
    for lang in PAGES:
        main = _kit_block(lang)
        assert len(re.findall(r"<blockquote\b", main)) == 1
        assert _norm(QUOTE_FR if lang == "fr" else QUOTE_EN)[1:-1] in _norm(_text(main))
    for name, text in _kit_texts().items():  # a cofounder, a CEO, a spokesperson: only ever Arthur Dubrou
        flat = _norm(text)
        for m in re.finditer(r"co-?fondat\w*|co-?found\w*|cofond\w*|\bPDG\b|\bCEO\b|porte-parole|spokesperson", flat, re.I):
            window = flat[max(0, m.start() - 60) : m.end() + 40]
            assert "Arthur Dubrou" in window, (name, window)


def test_release_one_stays_as_published():
    """The kit goes below release n°1: page.py never rewrites it (no word, no space), only adds its PDF links."""
    s = PAGES["fr"].read_text(encoding="utf-8")
    assert s.index('id="communique-01"') < s.index("<!-- kit:start -->")
    release = re.search(r'<section class="section press-release".*?</section>', s, re.S).group(0)
    assert "Bird, l’IA française qui a choisi de rester petite : un assistant 100&nbsp;fois plus léger" in release


def test_press_contact_is_arthur_everywhere():
    """Owner decision (December 2026): the press contact is Arthur Dubrou, dubrou.arthur@gmail.com, in every release,
    fact sheet, PDF and on both newsroom pages, visible without config.js."""
    mail = "dubrou.arthur@gmail.com"
    docs = _docs()
    for name in ("communique-01-petit-modele-francais-fr", "release-01-small-french-model-en", "fiche-produit-fr",
                 "fact-sheet-en"):
        text = docs.public((PRESS / f"{name}.md").read_text(encoding="utf-8"))
        assert mail in text and "Arthur Dubrou" in text.split("## ")[-1], name
    for lang, page in PAGES.items():
        s = page.read_text(encoding="utf-8")
        sec = re.search(r'<section class="section contact" id="contact"[^>]*>.*?</section>', s, re.S).group(0)
        assert "hidden" not in sec.split(">")[0] and f'href="mailto:{mail}?subject=' in sec, lang
    assert f'href="mailto:{mail}"' in docs.inline(mail)
    for lang, page in PAGES.items():  # not only at the bottom: the hero, under the release, under the downloads
        s = page.read_text(encoding="utf-8")
        assert s.count('class="press-reach"') == 3 and s.count(f'href="mailto:{mail}?subject=') == 4, lang
        assert s.index('class="press-reach"') < s.index('class="section press-release"'), lang
