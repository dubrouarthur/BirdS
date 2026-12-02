"""The fixed read_page bench: 26 pages as a server would send them (bytes + headers), built deterministically here so
the bench needs no network and no binary in the repository. Each page says what a good reading must contain.

Kinds: ``article`` (text expected, accents intact, title, often a date), ``pdf`` (text expected), ``pdf_scan`` (a
PDF with no text layer: an explicit « no text » message expected), ``js`` and ``consent`` (an explicit « unreadable
without a browser » message expected, never the noise of the page).

Cases come from what French public and press sites really send: windows-1252 declared only in the HTTP header, a
<meta charset> after 2 KB of <head>, a BOM, no declaration at all, PDF notices (service-public, Insee, Journal
officiel, Cour des comptes), JavaScript shells and cookie walls.
"""

from __future__ import annotations

LOREM_FR = (
    "Le dispositif concerne les ménages modestes et les propriétaires bailleurs. Les démarches se font en ligne, "
    "après création d'un compte, et l'instruction du dossier prend en général deux à trois mois. Les pièces "
    "justificatives sont l'avis d'imposition, un devis détaillé et une preuve de propriété. "
)


def _article(title: str, body: str, *, date: str | None = None, date_style: str = "meta", head_pad: int = 0,
             charset_meta: str | None = None, nav: bool = False) -> str:  # fmt: skip
    meta = f'<meta charset="{charset_meta}">' if charset_meta else ""
    pad = "<script>var x = '" + ("a" * head_pad) + "';</script>" if head_pad else ""
    dmeta = f'<meta property="article:published_time" content="{date}T07:30:00+01:00">' if date and \
        date_style == "meta" else ""  # fmt: skip
    ld = (f'<script type="application/ld+json">{{"@type":"NewsArticle","datePublished":"{date}T09:00:00+01:00",'
          f'"headline":"{title}"}}</script>') if date and date_style == "ld" else ""  # fmt: skip
    tdate = f'<p class="date"><time datetime="{date}">{date}</time></p>' if date and date_style == "time" else ""
    navs = "<nav>" + " ".join(f"<a href='/r{i}'>Rubrique {i}</a>" for i in range(40)) + "</nav>" if nav else ""
    paras = "".join(f"<p>{p}</p>" for p in body.split("\n\n"))
    return (f"<!DOCTYPE html><html lang=fr><head>{pad}{meta}<title>{title}</title>{dmeta}{ld}</head><body>{navs}"
            f"<header>Menu Connexion</header><main><article><h1>{title}</h1>{tdate}{paras}</article></main>"
            f"<footer>Mentions légales - Plan du site</footer></body></html>")  # fmt: skip


def _pdf(lines: list[str]) -> bytes:
    """A minimal one-page PDF whose text layer holds ``lines`` (Helvetica, WinAnsi: accents survive)."""
    text = "BT /F1 11 Tf 50 780 Td 14 TL " + " ".join(
        "(" + ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") '" for ln in lines
    ) + " ET"  # fmt: skip
    stream = text.encode("cp1252")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> "
        b"/Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{off:010d} 00000 n \n".encode() for off in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def _pdf_scan() -> bytes:
    return _pdf([""])


def pages() -> list[dict]:
    p: list[dict] = []

    def add(pid, kind, url, body: bytes, ctype: str, must: list[str], date: str | None = None, title: str = ""):
        p.append({"id": pid, "kind": kind, "url": url, "body": body, "headers": {"content-type": ctype},
                  "must": must, "date": date, "title": title})  # fmt: skip

    body = "Les aides à la rénovation énergétique évoluent : le décret précise les plafonds.\n\n" + LOREM_FR * 3
    add("cp1252-header", "article", "https://www.mairie-exemple.fr/aides",
        _article("Aides à la rénovation énergétique", body).encode("cp1252"), "text/html; charset=windows-1252",
        ["rénovation énergétique", "ménages"], title="Aides à la rénovation énergétique")
    add("latin1-header", "article", "https://www.prefecture-exemple.gouv.fr/titres",
        _article("Délivrance des titres d'identité", "Délai moyen de délivrance : 18 jours.\n\n" + LOREM_FR * 3)
        .encode("latin-1"), "text/html; charset=ISO-8859-1", ["Délai moyen", "démarches"],
        title="Délivrance des titres d'identité")
    add("meta-late", "article", "https://www.journal-ancien.fr/article",
        _article("Élections : les résultats définitifs", "Le dépouillement s'est achevé à 23 h.\n\n" + LOREM_FR * 3,
                 head_pad=3000, charset_meta="windows-1252").encode("cp1252"), "text/html",
        ["dépouillement s'est achevé"], title="Élections : les résultats définitifs")
    add("bom-utf8", "article", "https://www.asso-exemple.org/page",
        b"\xef\xbb\xbf" + _article("Bénévolat : où s'adresser", "Les bénévoles reçoivent une formation.\n\n" +
                                   LOREM_FR * 3).encode("utf-8"), "text/html",
        ["bénévoles reçoivent"], title="Bénévolat : où s'adresser")
    add("nodecl-cp1252", "article", "https://www.vieux-site.fr/horaires",
        _article("Horaires d'été de la médiathèque", "La médiathèque ouvre à 10 h du mardi au samedi. Fermée "
                 "le lundi et les jours fériés ; accès réservé aux adhérents munis de leur carte.\n\n" + LOREM_FR * 3)
        .encode("cp1252"), "text/html", ["médiathèque ouvre", "fériés"], title="Horaires d'été de la médiathèque")
    add("header-wins", "article", "https://www.site-mixte.fr/a",
        _article("Économie : la croissance ralentit", "La croissance s'établit à 0,2 % au troisième trimestre.\n\n"
                 + LOREM_FR * 3, charset_meta="iso-8859-1").encode("utf-8"), "text/html; charset=utf-8",
        ["croissance s'établit"], title="Économie : la croissance ralentit")
    add("cp1252-meta-first", "article", "https://www.bulletin.fr/n12",
        _article("Bulletin municipal n° 12", "Travaux de voirie : la rue Pasteur fermée jusqu'au 15 décembre.\n\n"
                 + LOREM_FR * 3, charset_meta="windows-1252").encode("cp1252"), "text/html",
        ["voirie", "décembre"], title="Bulletin municipal n° 12")
    for i, (site, _title, lines) in enumerate([
        ("www.service-public.fr", "Fiche pratique", ["Fiche pratique : déménagement", "Signalez votre changement "
                                                     "d'adresse aux organismes publics en une seule démarche."]),
        ("www.insee.fr", "Note de conjoncture", ["Note de conjoncture - décembre 2026", "L'activité économique "
                                                 "progresserait de 0,3 % au quatrième trimestre."]),
        ("www.legifrance.gouv.fr", "Journal officiel", ["Décret n° 2026-1102 relatif au télétravail",
                                                        "Article 1er : les agents publics peuvent bénéficier de "
                                                        "trois jours de télétravail par semaine."]),
        ("www.ccomptes.fr", "Rapport public", ["Rapport public annuel 2026", "La Cour des comptes relève une "
                                               "dérive des dépenses de fonctionnement."]),
        ("www.impots.gouv.fr", "Barème", ["Barème de l'impôt sur le revenu 2026", "Tranche à 11 % : de 11 498 € "
                                          "à 29 315 € de revenu imposable par part."]),
    ]):  # fmt: skip
        add(f"pdf-{i + 1}", "pdf", f"https://{site}/docs/notice-{i + 1}.pdf", _pdf(lines), "application/pdf",
            [lines[1][:30]])
    add("pdf-scan", "pdf_scan", "https://www.mairie-exemple.fr/scan.pdf", _pdf_scan(), "application/pdf", [])
    add("js-shell", "js", "https://app.exemple-spa.fr/", (
        b"<!doctype html><html><head><title>Exemple</title><script src=/main.js></script></head><body>"
        b"<noscript>You need to enable JavaScript to run this app.</noscript><div id=root></div></body></html>")
, "text/html; charset=utf-8", [])
    add("consent", "consent", "https://www.presse-exemple.fr/article-42", (
        "<!doctype html><html><head><title>Votre vie privée</title></head><body><div class=cmp><h2>Nous respectons "
        "votre vie privée</h2><p>Nous et nos partenaires utilisons des cookies. Cliquez sur Accepter pour "
        "continuer ou Paramétrer vos choix de consentement.</p><button>Accepter</button><button>Refuser</button>"
        "</div></body></html>").encode(), "text/html; charset=utf-8", [])
    for i, (style, title, lead) in enumerate([
        ("meta", "Grève SNCF : le trafic perturbé jeudi", "Le trafic sera très perturbé jeudi sur les TGV."),
        ("ld", "Le prix du gazole repasse sous 1,70 €", "Le gazole coûte en moyenne 1,69 € le litre."),
        ("time", "Canicule : vigilance orange dans 12 départements", "Météo-France place 12 départements en "
                                                                     "vigilance orange."),
        ("meta", "Municipales : la liste d'union arrive en tête", "La liste d'union obtient 38 % des voix."),
        ("ld", "Livret A : le taux maintenu à 2,4 %", "Le taux du Livret A reste fixé à 2,4 %."),
    ]):  # fmt: skip
        date = f"2026-11-{20 + i}"
        add(f"press-{i + 1}", "article", f"https://www.quotidien-exemple.fr/actu/{i + 1}",
            _article(title, lead + "\n\n" + LOREM_FR * 4, date=date, date_style=style, nav=True).encode(),
            "text/html; charset=utf-8", [lead[:25]], date=date, title=title)
    long = "\n\n".join(
        (f"Section {k}. " + LOREM_FR) if k != 17 else "Le montant de la prime atteint 4 000 € pour les ménages "
        "aux revenus très modestes, selon le barème publié en novembre." for k in range(30))  # fmt: skip
    add("long", "article", "https://www.guide-renovation.fr/prime", _article("Guide de la prime", long).encode(),
        "text/html; charset=utf-8", ["4 000 €"], title="Guide de la prime")
    p[-1]["query"] = "montant prime rénovation revenus très modestes"  # the search before: its passages are kept
    add("plain", "article", "https://www.exemple.fr/notice.txt", ("Notice d'utilisation\n\nBranchez l'appareil, "
        "puis appuyez sur le bouton « Marche ». " + LOREM_FR * 3).encode("utf-8"), "text/plain; charset=utf-8",
        ["« Marche »"])  # fmt: skip
    add("xhtml", "article", "https://www.exemple-xhtml.fr/p", _article("Page XHTML", "Les données sont "
        "publiées chaque trimestre.\n\n" + LOREM_FR * 3).encode(), "application/xhtml+xml; charset=utf-8",
        ["publiées chaque trimestre"], title="Page XHTML")  # fmt: skip
    add("gov-nav", "article", "https://www.ville-exemple.fr/demarches/etat-civil", _article(
        "Acte de naissance", "Demandez votre acte de naissance en ligne, gratuitement.\n\n" + LOREM_FR * 3,
        nav=True).encode(), "text/html; charset=utf-8", ["acte de naissance en ligne"], title="Acte de naissance")
    add("encyclo", "article", "https://encyclo.exemple.org/wiki/Loire", _article(
        "Loire", "La Loire est le plus long fleuve coulant entièrement en France, avec 1 006 km.\n\n" +
        LOREM_FR * 3).encode(), "text/html; charset=utf-8", ["1 006 km"], title="Loire")
    return p
