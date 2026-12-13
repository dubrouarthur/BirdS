"""Small original HTML/CSS examples shared by the canvas picker and the optional project skill.

They work without kit.css or JavaScript. Keep the two languages on the same markup.
Only the catalogue titles are sent before selection. No project file is written by a pattern.
"""

from __future__ import annotations

from string import Template

from .lucide import LINKS


def _pattern(fr: str, en: str, example: str, **copy: tuple[str, str]) -> dict[str, str]:
    template = Template(example.strip())
    return {
        "fr": fr,
        "en": en,
        "code": template.substitute({key: pair[0] for key, pair in copy.items()}),
        "code_en": template.substitute({key: pair[1] for key, pair in copy.items()}),
    }


WEB_PATTERNS = {
    "page-nav": _pattern(
        "site multipage, accès direct au contenu et page active",
        "multi-page navigation, skip link and current page",
        """
<a class="skip" href="#content">$skip</a>
<nav class="routes" aria-label="$primary">
  <a aria-current="page" href="index.html">$home</a>
  <a href="guide.html">$guide</a><a href="journal.html">$journal</a>
</nav>
<main id="content" tabindex="-1"><!-- $content --></main>
<style>
.skip:not(:focus){position:absolute;clip-path:inset(50%)}
.routes{display:flex;flex-wrap:wrap;gap:0 1.25rem;padding:0 5%;background:var(--banner,#183e39)}
.routes a{display:flex;align-items:center;min-height:44px;color:var(--banner-text,white);text-decoration:none}
.routes :is([aria-current],a:hover){text-decoration:underline .15em;text-underline-offset:.35em}
.routes a:focus-visible{outline:2px solid currentColor;outline-offset:2px}
</style>""",
        skip=("Aller au contenu", "Skip to content"),
        primary=("Navigation principale", "Main navigation"),
        home=("Accueil", "Home"),
        guide=("Itinéraires", "Routes"),
        journal=("Carnet", "Journal"),
        content=("Contenu de la page", "Page content"),
    ),
    "editorial": _pattern(
        "ouverture de magazine, titre fluide et paysage SVG",
        "magazine opening, fluid headline and inline SVG landscape",
        """
<header class="spread">
  <div><small>$series</small><h1>$title</h1><p>$intro</p></div>
  <svg aria-hidden="true" viewBox="0 0 320 240">
    <path fill="#f3d9aa" d="M0 0H320V240H0Z"/><circle fill="#c74a20" cx="208" cy="92" r="52"/>
    <path fill="#21514b" d="M0 82Q84 175 200 130T320 96V240H0Z"/>
    <path fill="#e1f3ea" d="M194 136Q40 155 139 177T74 240H226Q287 203 174 180T194 136"/>
  </svg>
</header>
<style>
.spread{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,18rem),1fr));gap:2rem;align-items:center}
.spread h1{font:clamp(2.4rem,6vw,5rem)/1.04 Georgia,serif;letter-spacing:-.04em;margin:.25em 0;overflow-wrap:anywhere}
.spread svg{width:100%;height:auto}
</style>""",
        series=("Carnets de voyage", "Travel journals"),
        title=("Au fil du fleuve", "Along the river"),
        intro=(
            "Un sentier entre les saules mène au vieux pont.",
            "A path through the willows leads to the old bridge.",
        ),
    ),
    "chapter-map": _pattern(
        "article long, sommaire latéral puis horizontal sur mobile",
        "long read, side index that wraps above the article on mobile",
        """
<div class="chapters">
  <nav aria-label="$index"><a href="#walk">$start</a><a href="#bridge">$end</a></nav>
  <article>
    <h2 id="walk" tabindex="-1">$start</h2><p>$first</p>
    <h2 id="bridge" tabindex="-1">$end</h2><p>$last</p>
  </article>
</div>
<style>
.chapters nav{display:flex;gap:0 1rem;flex-wrap:wrap}
.chapters a{display:flex;align-items:center;min-height:44px;color:inherit;text-underline-offset:.3em}
.chapters h2{font:2rem Georgia,serif;margin-block-end:.35em;scroll-margin-block-start:5rem}
.chapters h2:target{border-inline-start:.2em solid;padding-inline-start:.4em}
@media(min-width:48rem){
.chapters{display:grid;grid-template-columns:12rem minmax(0,62ch);gap:3rem}
.chapters nav{position:sticky;top:2rem;align-self:start;flex-direction:column}
}
</style>""",
        index=("Dans cette page", "On this page"),
        start=("La promenade", "The walk"),
        end=("Le pont", "The bridge"),
        first=("Le chemin longe les jardins.", "The path follows the gardens."),
        last=("Depuis le pont, on aperçoit le moulin.", "The mill comes into view from the bridge."),
    ),
    "compare-routes": _pattern(
        "comparatif lisible sur mobile, en-têtes de ligne et de colonne",
        "mobile comparison with column and row headers",
        """
<table class="choices">
  <caption>$caption</caption>
  <thead><tr><th scope="col">$feature</th><th scope="col">$river</th><th scope="col">$hill</th></tr></thead>
  <tbody>
    <tr><th scope="row">$terrain</th><td>$flat</td><td>$slope</td></tr>
    <tr><th scope="row">$view</th><td>$mill</td><td>$valley</td></tr>
  </tbody>
</table>
<style>
.choices{border-collapse:collapse;table-layout:fixed;width:100%;text-align:start}
.choices caption{text-align:start;font:bold 1.45rem Georgia,serif;margin-block-end:1rem}
.choices :is(th,td){text-align:start;overflow-wrap:anywhere;padding:.8em .4em;border-bottom:1px solid}
.choices thead{background:var(--banner,#183e39);color:var(--banner-text,white)}
</style>""",
        caption=("Quel sentier choisir ?", "Which path to take?"),
        feature=("Critère", "Feature"),
        river=("Berges", "Riverside"),
        hill=("Colline", "Hill"),
        terrain=("Terrain", "Terrain"),
        flat=("Plat", "Flat"),
        slope=("En pente", "Uphill"),
        view=("Vue", "View"),
        mill=("Moulin", "Mill"),
        valley=("Vallée", "Valley"),
    ),
}


STANDALONE = {**WEB_PATTERNS, "lucide-links": LINKS}


def snippet(pattern: dict[str, str], lang: str) -> str:
    return pattern.get("code_en", pattern["code"]) if lang == "en" else pattern["code"]


def project_example(kit: dict | None, lang: str) -> str:
    """Keep the loop's first prompt small. No inferred snippet, user text or project instructions."""
    if not kit or kit.get("source") != "model":
        return ""
    for name in kit.get("patterns") or []:
        if isinstance(name, str) and name in STANDALONE:
            item = STANDALONE[name]
            head = (
                "Optional example. Adapt or skip it. Replace sample text and links."
                if lang == "en"
                else "Exemple facultatif à adapter ou ignorer. Remplace les textes et liens."
            )
            return f"{head} ({item[lang]})\n```html\n{snippet(item, lang)}\n```"
    return ""


def project_guide(lang: str) -> str:
    intro = (
        "# Motifs web facultatifs\n"
        "Choisis, combine ou ignore ces exemples fictifs. Adapte les textes, couleurs, liens et identifiants. "
        "Sur chaque page, relie le CSS commun, place aria-current sur le bon lien et donne un titre distinct. "
        "Sur une seule page, préfère des ancres existantes. Vérifie le passage entre les pages et le retour. "
        "Contrôle le rendu des éléments visés après modification. Un jeton CSS inutilisé ne change rien."
        if lang == "fr"
        else "# Optional web patterns\n"
        "Use, combine or skip these fictional examples. Adapt copy, colours, links and IDs. "
        "Link the shared CSS on each page, move aria-current to the right link and give each page a distinct title. "
        "For a single page, prefer existing anchors. Test navigation out and back. "
        "Check the actual elements after edits. An unused CSS token changes nothing."
    )
    return (
        intro
        + "".join(
            f"\n\n## {item[lang][0].upper() + item[lang][1:]}\n```html\n{snippet(item, lang)}\n```"
            for item in WEB_PATTERNS.values()
        )
        + "\n"
    )
