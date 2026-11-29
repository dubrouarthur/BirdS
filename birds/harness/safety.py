"""Adult content kept out of Bird: search results, pages read and images.

Search engines are asked for their strictest filter (SearXNG ``safesearch=2``, Brave ``safesearch=strict``), and,
because a meta search can still let one through (seen 29/11/2026: pornhub.com and pornicom.com among the sources
of a research on cargo bikes), every result is checked here before the model or the page ever sees it. Hosts are
read label by label (« essex.ac.uk » is not « sex »), titles and snippets by whole words.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

# well-known adult sites (registrable names), matched on the host or any of its parents
ADULT_HOSTS = frozenset(
    """
    pornhub.com pornhub.org xvideos.com xvideos2.com xnxx.com xhamster.com xhamster.desi youporn.com redtube.com
    tube8.com spankbang.com pornicom.com youjizz.com porn.com beeg.com eporner.com txxx.com hclips.com
    tnaflix.com drtuber.com sunporno.com motherless.com thumbzilla.com porntrex.com hqporner.com
    chaturbate.com stripchat.com bongacams.com livejasmin.com cam4.com camsoda.com myfreecams.com
    onlyfans.com fansly.com manyvids.com clips4sale.com brazzers.com bangbros.com realitykings.com
    naughtyamerica.com mofos.com digitalplayground.com playboy.com hentaihaven.xxx nhentai.net
    rule34.xxx rule34.paheal.net e-hentai.org exhentai.org gelbooru.com fapello.com erome.com
    jacquieetmichel.net jacquieetmicheltv.net dorcel.com dorcelvision.com tukif.com xhamster.fr
    """.split()
)
# a host label that says it on its own (« pornhub », « xxxvideos », « sexcam ») ; « sex » alone is too common
_HOST_LABEL = re.compile(r"porn|xxx|hentai|nsfw|sexcam|sextube|camgirl|escort|fetish|milf|nude|xvideo|xnxx")
_ADULT_TLDS = (".xxx", ".porn", ".adult", ".sex")
# whole words in a title or a snippet (French and English)
_TEXT = re.compile(
    r"\b(?:porn\w*|pornographi\w*|xxx|hentai|nsfw|sex\s*tube|sexe\s+(?:gratuit|amateur|hard|xxx)|"
    r"vid[ée]os?\s+(?:de\s+)?sexe|sex\s+videos?|nude[sz]?|naked|nues?|camgirls?|escorts?|milf|"
    r"onlyfans|x-rated|adult\s+(?:videos?|content|site))\b",
    re.I,
)


def is_adult_host(host: str | None) -> bool:
    host = (host or "").lower().strip(".")
    if not host:
        return False
    if host.endswith(_ADULT_TLDS):
        return True
    parts = host.split(".")
    if any(".".join(parts[i:]) in ADULT_HOSTS for i in range(len(parts) - 1)):
        return True
    return any(_HOST_LABEL.search(label) for label in re.split(r"[.-]", host))


def is_adult_url(url: str | None) -> bool:
    try:
        return is_adult_host(urlsplit(str(url or "")).hostname)
    except ValueError:
        return False


def is_adult_text(*texts: str | None) -> bool:
    return any(_TEXT.search(str(t or "")) for t in texts)


def is_adult_result(row: dict) -> bool:
    """A search result to drop: an adult site, or an adult title (a snippet alone decides only with the title)."""
    if not isinstance(row, dict):
        return False
    if is_adult_url(row.get("url")) or is_adult_url(row.get("image")):
        return True
    return is_adult_text(row.get("title"))


def clean_results(rows: list) -> list:
    return [r for r in rows or [] if not is_adult_result(r)]
