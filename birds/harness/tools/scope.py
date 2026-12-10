"""The person's search sources and speed (« + Outils » › Recherche in the chat, search-scope-data.js).

The model still decides whether and what to search; this is only how ``web_search`` searches when it does:

- sources « web » (default): the whole web, as before;
- « public »: French public sources and the encyclopedia (gouv.fr and its services, data.gouv.fr, service-public.fr,
  INSEE, Wikipedia / Wikidata, the European Union's sites);
- « academic »: open scholarly sources (HAL, theses.fr, OpenEdition, Persée, Cairn, Érudit, arXiv, PubMed…);
- speed « fast » (default): at most five results; « deep »: at least eight, and with « public » / « academic » the
  second query takes the model's other phrasing (``alt_query``).

For « public » and « academic », both queries carry a ``site:`` hint for the preset's two main domains and the
results are filtered on the preset's allowlist: a result from elsewhere never reaches the model, whatever the engine
did with the hint. Everything sent by the page is checked here again (:func:`parse`): unknown values are dropped.
"""

from __future__ import annotations

from urllib.parse import urlsplit

SOURCES = ("web", "public", "academic")
DEPTHS = ("fast", "deep")

# (the two domains the queries point at, the allowlist the results are filtered on)
PRESETS: dict[str, tuple[tuple[str, str], tuple[str, ...]]] = {
    "public": (
        ("gouv.fr", "wikipedia.org"),
        ("gouv.fr", "service-public.fr", "insee.fr", "wikipedia.org", "wikidata.org", "europa.eu", "vie-publique.fr",
         "legifrance.gouv.fr", "banque-france.fr", "ademe.fr", "meteofrance.com", "ign.fr"),
    ),  # fmt: skip
    "academic": (
        ("hal.science", "arxiv.org"),
        ("hal.science", "archives-ouvertes.fr", "theses.fr", "openedition.org", "persee.fr", "cairn.info", "erudit.org",
         "arxiv.org", "biorxiv.org", "medrxiv.org", "doaj.org", "ncbi.nlm.nih.gov", "europepmc.org", "scholar.archive.org",
         "semanticscholar.org", "openalex.org", "zenodo.org", "inria.fr", "cnrs.fr", "inserm.fr", "inrae.fr", "nature.com",
         "plos.org", "springer.com", "sciencedirect.com", "wiley.com", "jstor.org"),
    ),  # fmt: skip
}

FAST_MAX = 5  # results the model sees with « Rapide » (its own max_results lowered to this)
DEEP_MIN = 8  # and at least this many with « Approfondi »


def parse(raw) -> dict | None:
    """The scope the page sent, checked; None for the default (web, fast) or anything unknown."""
    if not isinstance(raw, dict):
        return None
    sources = raw.get("sources") if raw.get("sources") in SOURCES else "web"
    depth = raw.get("depth") if raw.get("depth") in DEPTHS else "fast"
    if sources == "web" and depth == "fast":
        return None
    return {"sources": sources, "depth": depth}


def count(n: int, scope: dict | None) -> int:
    """How many results the model gets for ``max_results`` = n."""
    if not scope:
        return n
    return min(n, FAST_MAX) if scope["depth"] == "fast" else max(n, DEEP_MIN)


def queries(query: str, alt: str, scope: dict | None) -> tuple[str, str]:
    """The main query and the alternative, as asked under this scope."""
    if not scope:
        return query, alt
    preset = PRESETS.get(scope["sources"])
    if preset is None:  # the whole web: the model's two phrasings, as by default
        return query, alt
    first, second = preset[0]
    # the two main domains, one per query; « Approfondi » points the second at the model's other phrasing
    other = alt if scope["depth"] == "deep" and alt else query
    return f"{query} site:{first}", f"{other} site:{second}"


def allowed(url: str, scope: dict | None) -> bool:
    """Whether a result's address is within the chosen sources."""
    if not scope or scope["sources"] not in PRESETS:
        return True
    try:
        host = (urlsplit(str(url)).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    return any(host == d or host.endswith("." + d) for d in PRESETS[scope["sources"]][1])


LABELS = {
    "fr": {"web": "Web", "public": "Sources publiques", "academic": "Académique", "fast": "Rapide",
           "deep": "Approfondi"},
    "en": {"web": "Web", "public": "Public sources", "academic": "Academic", "fast": "Quick", "deep": "In depth"},
}  # fmt: skip


def label(scope: dict | None, lang: str = "fr") -> str:
    """« Sources publiques · Rapide »: the step line of a search made under the person's choice ("" by default)."""
    s = parse(scope)
    if not s:
        return ""
    words = LABELS["en" if lang == "en" else "fr"]
    return f"{words[s['sources']]} · {words[s['depth']]}"
