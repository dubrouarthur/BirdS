"""The press kit block of the newsroom (site/presse.html, site/en/press.html), with real file sizes.

    .venv/bin/python press/src/page.py

Run after kit.py. Rewrites only what sits between <!-- kit:start --> and <!-- kit:end --> (below press release n°1,
whose text is never touched), plus two download lines: the page hero's (<!-- kit-hero:start/end -->) and the
release's PDFs under its boilerplate (<!-- kit-release:start/end -->).
Wording rules (owner, December 2026): the only figures are « 4 milliards de paramètres » and « environ 100 fois plus
petit qu'un grand modèle »; no per-request energy or water figure, no launch date, no em dash.
"""

from __future__ import annotations

import re
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
ASSETS = SITE / "assets" / "presse"
SHOTS = ["deck-canvas", "sourced-answer", "chart", "morning-brief", "reasoning", "studio", "chat-empty"]
NB = " "


def size(path: Path, lang: str) -> str:
    n = path.stat().st_size
    if n >= 1_000_000:
        v = f"{n / 1e6:.1f}"
        return (v.replace(".", ",") + f"{NB}Mo") if lang == "fr" else f"{v}{NB}MB"
    return f"{round(n / 1000)}{NB}Ko" if lang == "fr" else f"{round(n / 1000)}{NB}KB"


def dims(name: str) -> tuple[int, int]:
    with Image.open(ASSETS / "thumb" / f"bird-{name}-light.webp") as im:
        return im.size


T = {
    "fr": {
        "hero": "Télécharger le kit presse",
        "fiche_pdf": "fiche-produit-fr.pdf",
        "fiche_lbl": "Fiche produit",
        "release_dl": "Télécharger le communiqué",
        "release_other": ("release-01-small-french-model-en.pdf", "en", "English version"),
        "release_self": "communique-01-petit-modele-francais-fr.pdf",
        "facts_eb": "Fiche produit",
        "facts_h": "Bird en bref.",
        "facts_p": "Bird est un assistant d’intelligence artificielle construit sur Bird S 4B, un petit modèle de langage en français et en anglais, conçu en France par Bird AI. Léger, il s’installe où vous voulez : chez vous ou dans le centre de votre choix, sur des sources d’énergie variées. Il est pensé pour les énergies renouvelables.",
        "facts": [
            ("Modèle", "4 milliards", "de paramètres, en français et en anglais"),
            ("Taille", "Environ 100{NB}fois plus petit", "qu’un grand modèle"),
            ("Énergie", "Moins d’énergie", "qu’un grand modèle ; en veille quand personne ne l’utilise, pensé pour tourner au plus près d’une énergie propre"),
            ("Entreprise", "Bird AI", "cofondée par Arthur Dubrou ; siège à Paris"),
        ],
        "feats": [
            ("Rédiger et produire", ["De vraies présentations PowerPoint, des documents Word, des tableurs Excel et du code avec aperçu en direct, affinés au fil de l’échange, avec l’historique des versions.", "Mode Agent : une équipe d’agents (recherche, lecture, rédaction, vérification), plan affiché et modifiable avant le lancement.", "Bird rédige vos mails ; il ne les envoie jamais à votre place."]),
            ("Chercher et vérifier", ["Réponses sourcées : Bird cite d’où vient l’information ; une page lue reste une donnée, jamais un ordre.", "Fiches de données publiques avec leur source et leur licence : météo, calendrier, entreprises, statistiques officielles en graphique, appels d’offres, publications scientifiques, eau du robinet, itinéraires, devises.", "Brief du matin, sur demande : météo, soleil, jours fériés et vacances, taux de change de référence (BCE), actualités de votre ville."]),
            ("À votre main", ["Cinq niveaux de réflexion, du Colibri à l’Albatros, ou « Auto ».", "Instructions personnalisées, conversations temporaires, épingler et archiver, lecture à voix haute.", "Bird AI Studio : vos propres agents, avec consignes, outils, compétences et serveurs MCP."]),
            ("Sobre et à vous", ["Sous chaque réponse, une ligne discrète indique ce qu’elle a demandé de calcul.", "Les conversations restent dans votre navigateur.", "Bird local, le modèle sur votre ordinateur, est en bêta fermée, sur invitation.", "Bird Documents, l’API de lecture de documents, est en accès anticipé, sur invitation."]),
        ],
        "fiche_dl": [("fiche-produit-fr.pdf", None, "Fiche produit"), ("fact-sheet-en.pdf", "en", "Fact sheet, in English")],
        "msg_eb": "Messages clés",
        "msg_h": "Ce que Bird défend.",
        "msg_p": "Trois messages et les réponses aux questions qu’on nous pose le plus.",
        "msgs": [
            ("Un petit modèle français pour de vrais usages.", "L’essentiel du travail de bureau (un mail, un compte rendu, une synthèse, un tableau, une recherche) n’a pas besoin d’un géant. Une IA utile est à la taille de la tâche."),
            ("Léger, donc libre.", "Environ 100{NB}fois plus petit qu’un grand modèle, Bird consomme moins d’énergie et s’installe où l’on veut, au plus près d’une énergie propre. Il est pensé pour les énergies renouvelables."),
            ("Mesuré avant d’être promis.", "Réponses sourcées, chiffres tirés de données publiques avec leur licence, étapes visibles, et chaque changement mesuré avant et après sur un jeu fixe."),
        ],
        "faq": [
            ("Où tourne le modèle ?", "Bird, c’est d’abord la liberté d’installer nos modèles où vous voulez : chez vous ou dans le centre de votre choix, sur des sources d’énergie variées, au plus près d’une énergie propre. Nous ne communiquons pas sur l’infrastructure de notre service en ligne."),
            ("Sur quel modèle de base Bird S 4B est-il construit ?", "Nous ne le communiquons pas. Ce qui compte, c’est ce que Bird fait sur vos tâches réelles, mesuré avant d’être promis."),
            ("Bird fonctionne-t-il à l’énergie renouvelable ?", "Il est pensé pour : parce qu’il est léger, il consomme moins d’énergie et peut être installé au plus près d’une énergie propre (solaire, hydraulique, éolienne), chez vous ou dans le centre de votre choix."),
            ("Que deviennent mes conversations ?", "Elles restent dans votre navigateur. Bird n’agit jamais à votre place : il rédige vos mails, il ne les envoie pas."),
            ("Que peuvent en faire les entreprises ?", "L’utiliser pour le travail de tous les jours, créer leurs propres agents avec Bird AI Studio, et faire entraîner Bird sur leurs documents, leurs formats et leur ton, pour un coût bien inférieur à celui d’un grand modèle, vérifié sur leurs cas réels avant toute mise en service."),
        ],
        "msg_dl": [("messages-cles-faq-fr.pdf", None, "Messages clés et questions fréquentes"), ("key-messages-faq-en.pdf", "en", "Key messages and FAQ, in English")],
        "logos_eb": "Logos",
        "logos_h": "L’oiseau à deux ailes.",
        "logos_p": "Le symbole officiel de Bird et son mot-symbole, en version pour fond clair et pour fond sombre. Formats SVG ici ; PNG transparents (512, 1024 et 2048{NB}px) dans le kit presse.",
        "logo_light": ("Pour fond clair", "Logo Bird, version pour fond clair"),
        "logo_dark": ("Pour fond sombre", "Logo Bird, version pour fond sombre"),
        "logo_kinds": ("Horizontal", "Vertical", "Symbole"),
        "rules": ["Utilisez les fichiers tels quels : pas de déformation, de recoloration ni d’effet.", "La version sombre va sur fond clair, la version claire sur fond sombre.", "Laissez de l’espace autour du logo ; le nom Bird et le logo ne suggèrent ni partenariat ni approbation."],
        "shots_eb": "Captures",
        "shots_h": "L’interface, en images.",
        "shots_p": "L’interface réelle de Bird sur un scénario de démonstration, en thème clair et sombre (cette page montre celles de votre thème). Les cartes affichent les données publiques enregistrées pour ce scénario, avec leur source et leur licence, à créditer. Versions haute définition (PNG, échelle 2) dans le kit presse.",
        "open": "ouvrir en grand",
        "shots": {
            "deck-canvas": ("Capture : présentation dans le canevas de Bird", "<strong>Canevas.</strong> Une présentation dans le canevas, diapositives modifiables, export .pptx."),
            "sourced-answer": ("Capture : réponse sourcée avec publications scientifiques", "<strong>Réponse sourcée.</strong> Publications scientifiques (données OpenAlex, CC0), citations numérotées."),
            "chart": ("Capture : graphique Eurostat dans Bird", "<strong>Graphique.</strong> Statistique publique d’Eurostat (réutilisation autorisée avec mention de la source)."),
            "morning-brief": ("Capture : brief du matin de Bird", "<strong>Brief du matin.</strong> Météo (MET Norway, CC BY 4.0), calendrier (Licence Ouverte 2.0), taux de change de référence (BCE)."),
            "reasoning": ("Capture : choix du niveau de réflexion", "<strong>Niveaux de réflexion.</strong> Cinq oiseaux, du Colibri à l’Albatros."),
            "studio": ("Capture : Bird AI Studio", "<strong>Bird AI Studio.</strong> Créer un agent : consignes, outils, compétences, serveurs MCP."),
            "chat-empty": ("Capture : accueil du chat Bird", "<strong>Accueil du chat.</strong> Une conversation vide, vue bureau."),
        },
        "dl_eb": "Téléchargements",
        "dl_h": "Le kit presse.",
        "dl_p": "Reproduction autorisée pour un usage éditorial consacré à Bird, avec la mention « Bird ». Les données tierces des captures se créditent comme indiqué ; le nom et les logos de Bird s’utilisent sans modification.",
        "kit": "Kit presse complet",
        "kit_list": "Communiqué, fiche produit, messages clés et questions fréquentes, en français et en anglais (PDF et Markdown) · 6{NB}logos SVG et 18{NB}PNG transparents · 14{NB}captures haute définition, thème clair et sombre (PNG) · 5{NB}visuels : en-têtes 1600{NB}×{NB}900 et 3200{NB}×{NB}1800, image de partage 1200{NB}×{NB}630 (PNG) · liste des fichiers, crédits et droits d’usage.",
        "rows": [
            ("Communiqué : Bird, l’IA française qui a choisi de rester petite", [("communique-01-petit-modele-francais-fr.pdf", None, "FR"), ("release-01-small-french-model-en.pdf", "en", "EN")]),
            ("Fiche produit, une page", [("fiche-produit-fr.pdf", None, "FR"), ("fact-sheet-en.pdf", "en", "EN")]),
            ("Messages clés et questions fréquentes", [("messages-cles-faq-fr.pdf", None, "FR"), ("key-messages-faq-en.pdf", "en", "EN")]),
            (f"Visuel d’en-tête, 1600{NB}×{NB}900", [("bird-hero-dark.webp", None, "Sombre"), ("bird-hero-light.webp", None, "Clair")]),
            (f"Image de partage, 1200{NB}×{NB}630", [("bird-og-1200x630.png", None, "PNG")]),
        ],
    },
    "en": {
        "hero": "Download the press kit",
        "fiche_pdf": "fact-sheet-en.pdf",
        "fiche_lbl": "Fact sheet",
        "release_dl": "Download the release",
        "release_other": ("communique-01-petit-modele-francais-fr.pdf", "fr", "Version française"),
        "release_self": "release-01-small-french-model-en.pdf",
        "facts_eb": "Fact sheet",
        "facts_h": "Bird at a glance.",
        "facts_p": "Bird is an artificial intelligence assistant built on Bird S 4B, a small language model working in French and English, designed in France by Bird AI. Light, it installs wherever you want: on your premises or in the data centre of your choice, on varied energy sources. It is designed for renewable energy.",
        "facts": [
            ("Model", "4 billion", "parameters, in French and English"),
            ("Size", "About 100 times smaller", "than a large model"),
            ("Energy", "Less energy", "than a large model; idle when nobody uses it, designed to run as close as possible to clean energy"),
            ("Company", "Bird AI", "co-founded by Arthur Dubrou; headquartered in Paris"),
        ],
        "feats": [
            ("Write and produce", ["Real PowerPoint decks, Word documents, Excel sheets and code with a live preview, refined turn by turn, with version history.", "Agent Mode: a team of agents (research, reading, drafting, verification), with a plan shown and editable before launch.", "Bird drafts your emails; it never sends them for you."]),
            ("Search and check", ["Sourced answers: Bird cites where information comes from; a page it reads stays data, never an order.", "Public-data cards with their source and licence: weather, calendar, companies, official statistics as charts, public tenders, scientific papers, tap water, routes, currencies.", "Morning brief, on request: weather, sunrise and sunset, holidays, reference exchange rates (ECB), news for your town."]),
            ("Yours to shape", ["Five reasoning levels, from the Hummingbird to the Albatross, or “Auto”.", "Custom instructions, temporary chats, pin and archive, read aloud.", "Bird AI Studio: your own agents, with instructions, tools, skills and MCP servers."]),
            ("Frugal and yours", ["Under every answer, a discreet line shows the compute it took.", "Conversations stay in your browser.", "Bird local, the model on your own computer, is in closed beta, by invitation.", "Bird Documents, the document-reading API, is in early access, by invitation."]),
        ],
        "fiche_dl": [("fact-sheet-en.pdf", None, "Fact sheet"), ("fiche-produit-fr.pdf", "fr", "Fiche produit, en français")],
        "msg_eb": "Key messages",
        "msg_h": "What Bird stands for.",
        "msg_p": "Three messages and answers to the questions we are asked most.",
        "msgs": [
            ("A small French model for real work.", "Most office work (an email, meeting notes, a summary, a spreadsheet, a search) does not need a giant. Useful AI fits the task."),
            ("Light, therefore free.", "About 100 times smaller than a large model, Bird uses less energy and installs wherever you want, as close as possible to clean energy. It is designed for renewable energy."),
            ("Measured before promised.", "Sourced answers, figures from public data with their licence, visible steps, and every change measured before and after on a fixed set."),
        ],
        "faq": [
            ("Where does the model run?", "Bird is, first, the freedom to install our models wherever you want: on your premises or in the data centre of your choice, on varied energy sources, as close as possible to clean energy. We do not disclose the infrastructure of our online service."),
            ("Which base model is Bird S 4B built on?", "We do not disclose it. What matters is what Bird does on your real tasks, measured before it is promised."),
            ("Does Bird run on renewable energy?", "It is designed for it: because it is light, it uses less energy and can be installed as close as possible to clean energy (solar, hydro, wind), on your premises or in the data centre of your choice."),
            ("What happens to my conversations?", "They stay in your browser. Bird never acts in your place: it drafts your emails, it never sends them."),
            ("What can companies do with it?", "Use it for everyday work, build their own agents with Bird AI Studio, and have Bird trained on their documents, formats and tone, at a far lower cost than a large model, checked on their real cases before going live."),
        ],
        "msg_dl": [("key-messages-faq-en.pdf", None, "Key messages and FAQ"), ("messages-cles-faq-fr.pdf", "fr", "Messages clés, en français")],
        "logos_eb": "Logos",
        "logos_h": "The two-winged bird.",
        "logos_p": "Bird’s official mark and wordmark, for light and for dark backgrounds. SVG files here; transparent PNGs (512, 1024 and 2048{NB}px) are in the press kit.",
        "logo_light": ("For light backgrounds", "Bird logo, for light backgrounds"),
        "logo_dark": ("For dark backgrounds", "Bird logo, for dark backgrounds"),
        "logo_kinds": ("Horizontal", "Stacked", "Mark"),
        "rules": ["Use the files as they are: no stretching, recolouring or effects.", "The dark version goes on light backgrounds, the light version on dark backgrounds.", "Leave space around the logo; the Bird name and logo imply no partnership or endorsement."],
        "shots_eb": "Screenshots",
        "shots_h": "The interface, in pictures.",
        "shots_p": "Bird’s real interface on a demonstration scenario, in light and dark themes (this page shows the ones for your theme). The cards show the public data recorded for that scenario, with their source and licence, to be credited. High-resolution versions (PNG, 2×) are in the press kit.",
        "open": "open full size",
        "shots": {
            "deck-canvas": ("Screenshot: a deck in Bird’s canvas", "<strong>Canvas.</strong> A deck in the canvas, editable slides, .pptx export."),
            "sourced-answer": ("Screenshot: sourced answer with scientific papers", "<strong>Sourced answer.</strong> Scientific papers (OpenAlex data, CC0), numbered citations."),
            "chart": ("Screenshot: Eurostat chart in Bird", "<strong>Chart.</strong> Public statistic from Eurostat (reuse authorised, source credited)."),
            "morning-brief": ("Screenshot: Bird’s morning brief", "<strong>Morning brief.</strong> Weather (MET Norway, CC BY 4.0), calendar (Licence Ouverte 2.0), ECB reference rates."),
            "reasoning": ("Screenshot: choosing the reasoning level", "<strong>Reasoning levels.</strong> Five birds, from the Hummingbird to the Albatross."),
            "studio": ("Screenshot: Bird AI Studio", "<strong>Bird AI Studio.</strong> Building an agent: instructions, tools, skills, MCP servers."),
            "chat-empty": ("Screenshot: Bird chat home", "<strong>Chat home.</strong> An empty conversation, desktop view."),
        },
        "dl_eb": "Downloads",
        "dl_h": "The press kit.",
        "dl_p": "Reproduction allowed for editorial use about Bird, credited “Bird”. Third-party data in the screenshots is credited as shown; the Bird name and logos are used unmodified.",
        "kit": "Full press kit",
        "kit_list": "Press release, fact sheet, key messages and FAQ, in French and English (PDF and Markdown) · 6{NB}SVG logos and 18 transparent PNGs · 14 high-resolution screenshots, light and dark themes (PNG) · 5{NB}visuals: headers 1600{NB}×{NB}900 and 3200{NB}×{NB}1800, share image 1200{NB}×{NB}630 (PNG) · file list, credits and usage rights.",
        "rows": [
            ("Press release: Bird, the French AI that chose to stay small", [("release-01-small-french-model-en.pdf", None, "EN"), ("communique-01-petit-modele-francais-fr.pdf", "fr", "FR")]),
            ("Fact sheet, one page", [("fact-sheet-en.pdf", None, "EN"), ("fiche-produit-fr.pdf", "fr", "FR")]),
            ("Key messages and FAQ", [("key-messages-faq-en.pdf", None, "EN"), ("messages-cles-faq-fr.pdf", "fr", "FR")]),
            (f"Header visual, 1600{NB}×{NB}900", [("bird-hero-dark.webp", None, "Dark"), ("bird-hero-light.webp", None, "Light")]),
            (f"Share image, 1200{NB}×{NB}630", [("bird-og-1200x630.png", None, "PNG")]),
        ],
    },
}


def typo_fr(s: str) -> str:
    """No-break space before : and », after «; narrow no-break space before ; ! ? (HTML text, idempotent)."""
    s = re.sub(r" ([;!?])", "&#8239;\\1", s)
    s = re.sub(r" ([:»])", "&nbsp;\\1", s)
    return s.replace("« ", "«&nbsp;")


def esc(s: str) -> str:
    s = s.replace("« ", "«" + NB).replace(" »", NB + "»")
    return s.replace("&", "&amp;").replace(NB, "&nbsp;").replace("{NB}", "&nbsp;")


def kind(fn: str) -> str:
    return fn.rsplit(".", 1)[1].upper().replace("WEBP", "WebP")


def link(fn: str, hl: str | None, label: str, lang: str, cls: str = "") -> str:
    h = f' hreflang="{hl}" lang="{hl}"' if hl else ""
    c = f' class="{cls}"' if cls else ""
    k = kind(fn)
    meta = f"{k}, {size(ASSETS / fn, lang)}" if label not in (k,) else size(ASSETS / fn, lang)
    return f'<a{c} href="/assets/presse/{fn}"{h} download>{esc(label)} <span class="dl-size">{esc(meta)}</span></a>'


def head(eb: str, h_id: str, h: str, p: str) -> str:
    return f'    <div class="press-head">\n      <p class="eyebrow">{esc(eb)}</p>\n      <h2 class="h2" id="{h_id}">{esc(h)}</h2>\n      <p class="prose">{esc(p)}</p>\n    </div>\n'


def block(lang: str) -> str:
    t = T[lang]
    ids = ("fiche", "messages", "logos", "captures", "telechargements") if lang == "fr" else ("fact-sheet", "key-messages", "logos", "screenshots", "downloads")
    o = []
    # fact sheet
    facts = "".join(f"<div><dt>{esc(a)}</dt><dd>{esc(b.replace(' ', NB, 1) if b[0].isdigit() else b)}<small>{esc(c)}</small></dd></div>" for a, b, c in t["facts"])
    feats = "".join(f'<div><h3 class="h3">{esc(h)}</h3><ul>' + "".join(f"<li>{esc(x)}</li>" for x in items) + "</ul></div>" for h, items in t["feats"])
    dl = "".join(link(fn, hl, lb, lang, "link-arrow") for fn, hl, lb in t["fiche_dl"])
    o.append(f'<section class="section" id="{ids[0]}" aria-labelledby="fiche-h">\n  <div class="wrap">\n' + head(t["facts_eb"], "fiche-h", t["facts_h"], t["facts_p"]) + f'    <dl class="press-facts">{facts}</dl>\n    <div class="press-feats">{feats}</div>\n    <p class="press-dl">{dl}</p>\n  </div>\n</section>\n')
    # key messages
    msgs = "".join(f"<li><strong>{esc(a)}</strong>{esc(b)}</li>" for a, b in t["msgs"])
    faq = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in t["faq"])
    mdl = "".join(link(fn, hl, lb, lang, "link-arrow") for fn, hl, lb in t["msg_dl"])
    o.append(f'<section class="section" id="{ids[1]}" aria-labelledby="msg-h">\n  <div class="wrap">\n' + head(t["msg_eb"], "msg-h", t["msg_h"], t["msg_p"]) + f'    <ul class="press-msgs">{msgs}</ul>\n    <div class="press-faq">{faq}</div>\n    <p class="press-dl">{mdl}</p>\n  </div>\n</section>\n')
    # logos
    k1, k2, k3 = t["logo_kinds"]

    def logo(variant: str, cap: tuple[str, str], dark: bool) -> str:
        art = "press-logo-art is-dark" if dark else "press-logo-art"
        return (f'<figure class="press-logo"><div class="{art}"><img src="/assets/presse/logos/bird-logo-horizontal-{variant}.svg" width="240" height="76" alt="{esc(cap[1])}"></div>'
                f'<figcaption><span>{esc(cap[0])}</span><span><a href="/assets/presse/logos/bird-logo-horizontal-{variant}.svg" download>{k1}</a> · '
                f'<a href="/assets/presse/logos/bird-logo-stacked-{variant}.svg" download>{k2}</a> · <a href="/assets/presse/logos/bird-mark-{variant}.svg" download>{k3}</a> <span class="dl-size">SVG</span></span></figcaption></figure>')

    rules = "".join(f"<li>{esc(r)}</li>" for r in t["rules"])
    o.append(f'<section class="section" id="{ids[2]}" aria-labelledby="logos-h">\n  <div class="wrap">\n' + head(t["logos_eb"], "logos-h", t["logos_h"], t["logos_p"]) + f'    <div class="press-logos">{logo("dark-on-light", t["logo_light"], False)}{logo("light-on-dark", t["logo_dark"], True)}</div>\n    <ul class="press-rules">{rules}</ul>\n  </div>\n</section>\n')
    # screenshots
    figs = []
    for s in SHOTS:
        alt, cap = t["shots"][s]
        w, h = dims(s)
        load = "lazy"  # eager would load the other theme's thumbnails too (hidden, never shown): heavier page
        # one link per theme, shown with its thumbnail: the full-size image matches the theme the reader sees
        links = "".join(
            f'<a class="th-{th[0]}" href="/assets/presse/bird-{s}-{th}.webp" aria-label="{esc(alt)}, {t["open"]}">'
            f'<img src="/assets/presse/thumb/bird-{s}-{th}.webp" width="{w}" height="{h}" loading="{load}" decoding="async" alt="{esc(alt)}"></a>'
            for th in ("light", "dark")
        )
        figs.append(f'      <figure class="press-shot">{links}<figcaption>{esc(cap)}</figcaption></figure>\n')
    o.append(f'<section class="section" id="{ids[3]}" aria-labelledby="captures-h">\n  <div class="wrap">\n' + head(t["shots_eb"], "captures-h", t["shots_h"], t["shots_p"]) + '    <div class="press-shots">\n' + "".join(figs) + "    </div>\n  </div>\n</section>\n")
    # downloads
    zp = ASSETS / "bird-press-kit.zip"
    rows = [f'      <li class="is-kit"><span>{esc(t["kit"])}</span><a href="/assets/presse/bird-press-kit.zip" download>ZIP <span class="dl-size">{esc(size(zp, lang))}</span></a><p>{esc(t["kit_list"])}</p></li>\n']
    for label, files in t["rows"]:
        ls = " · ".join(link(fn, hl, lb, lang) for fn, hl, lb in files)
        rows.append(f"      <li><span>{esc(label)}</span><span>{ls}</span></li>\n")
    o.append(f'<section class="section" id="{ids[4]}" aria-labelledby="dl-h">\n  <div class="wrap">\n' + head(t["dl_eb"], "dl-h", t["dl_h"], t["dl_p"]) + '    <ul class="press-files">\n' + "".join(rows) + "    </ul>\n  </div>\n</section>\n")
    return "".join(o)


def release(lang: str) -> str:
    t = T[lang]
    return f'<p class="press-dl">{link(t["release_self"], None, t["release_dl"], lang, "link-arrow")}{link(*t["release_other"], lang, "link-arrow")}</p>'


def hero(lang: str) -> str:
    t = T[lang]
    zp = ASSETS / "bird-press-kit.zip"
    return (f'<div class="cta-row hero-ctas"><a class="btn" href="/assets/presse/bird-press-kit.zip" download>{esc(t["hero"])} <span class="dl-size">ZIP, {esc(size(zp, lang))}</span></a>'
            f'{link(t["fiche_pdf"], None, t["fiche_lbl"], lang, "link-arrow")}</div>')


def patch(page: Path, lang: str) -> None:
    s = page.read_text(encoding="utf-8")
    s, n1 = re.subn(r"<!-- kit:start -->.*?<!-- kit:end -->\n", lambda _: "<!-- kit:start -->\n" + block(lang) + "<!-- kit:end -->\n", s, flags=re.S)
    s, n2 = re.subn(r"<!-- kit-hero:start -->.*?<!-- kit-hero:end -->", lambda _: "<!-- kit-hero:start -->" + hero(lang) + "<!-- kit-hero:end -->", s, flags=re.S)
    s, n3 = re.subn(r"<!-- kit-release:start -->.*?<!-- kit-release:end -->", lambda _: "<!-- kit-release:start -->" + release(lang) + "<!-- kit-release:end -->", s, flags=re.S)
    if not (n1 and n2 and n3):
        raise SystemExit(f"{page}: kit markers missing")
    if lang == "fr":  # French typography on the text of <main> (release n°1 included: spaces only, never a word)
        s = re.sub(r"<main\b.*?</main>", lambda m: re.sub(r">([^<]+)<", lambda t: ">" + typo_fr(t.group(1)) + "<", m.group(0)), s, flags=re.S)
    page.write_text(s, encoding="utf-8")
    print(page)


if __name__ == "__main__":
    patch(SITE / "presse.html", "fr")
    patch(SITE / "en" / "press.html", "en")
