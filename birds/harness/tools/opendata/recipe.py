"""find_recipe: a recipe from the web, shown as a card built from the page's own structured data.

« Recette de la blanquette de veau », « comment faire des crêpes ? », "a recipe for banana bread": the harness
searches the web with Bird's own search (birds/harness/tools/search.py), opens the best result pages through the
guarded page fetch of ``read_page`` (birds/harness/tools/web.py ``_fetch``: egress guard, taint rule, site memo; no
other HTTP client), and reads the ``schema.org/Recipe`` object each page publishes (birds/harness/recipes.py: JSON-LD
with ``@graph`` and arrays, else microdata). The first page whose recipe is the dish asked gives the card: title,
publisher and link, times, yield, ingredient lines, numbered steps, rating and nutrition when the page gives them.

Nothing is written by the model and nothing is guessed from a page's prose: when no page carries a Recipe object the
tool says so plainly and hands the search results back, so the model answers from them as after any web search.
The recipe's text belongs to its publisher: the card names it, links to the page and says so. Page content is
untrusted: fields are plain text of bounded length (recipes.text), links are validated, and the text returned to the
model goes through the harness's usual defang / redact / injection scan / untrusted wrapper (agent.py, EXTERNAL_TOOLS).
"""

from __future__ import annotations

import re
import time

from birds.harness import recipes as R
from birds.harness.guard import Blocked, ToolError

from . import http

MAX_PAGES = 3  # result pages opened for one ask, in the search's order
MAX_RESULTS = 6  # search results considered
MAX_FOLLOW = 2  # recipe pages opened from pages that only list recipes, for one ask
BUDGET_S = 14.0  # wall clock for the pages (the search has its own deadline)
MIN_MATCH = 0.66  # share of the dish's words the recipe's title must name (every word of a one- or two-word dish)
MAX_SERVINGS = 100
RECORDED = "bird-recipe:"  # the scripted demo's and the tests' recorded answers: « bird-recipe:search:<dish> », « …:page:<url> »
SHOPPING = re.compile(r"\bliste\s+(?:de\s+|des\s+)?courses\b|\bshopping\s+list\b|\bgrocery\s+list\b", re.I)
_HAS_WORD = re.compile(r"\b(?:recettes?|recipes?)\b", re.I)
_BAD_IMAGE = re.compile(r"logo|favicon|sprite|icon|avatar|placeholder|default|blank|pixel|spacer", re.I)


def servings_of(v) -> int | None:
    """The number of servings asked (1 to 100), or None."""
    try:
        n = int(float(str(v).strip().replace(",", ".")))
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= MAX_SERVINGS else None


def search_query(q: str, lang: str) -> str:
    """The dish with the word that makes search engines return recipe pages (« recette … » / "… recipe")."""
    if _HAS_WORD.search(q):
        return q
    return f"{q} recipe" if lang == "en" else f"recette {q}"


def _search(ctx, q: str, lang: str) -> list[dict]:
    """Search results for the dish: Bird's own search chain (the same as web_search), adult sites out."""
    recorded = getattr(ctx, "recorded", None)
    if recorded is not None:  # the scripted demo and the tests: recorded results, no network
        got = recorded(f"{RECORDED}search:{q}")
        return (
            [r for r in got if isinstance(r, dict) and R.link(r.get("url"))][:MAX_RESULTS]
            if isinstance(got, list)
            else []
        )
    if ctx.search is None:
        raise ToolError("web search is not configured on this deployment")
    from birds.harness import safety
    from birds.harness.tools import search as S
    from birds.harness.tools import web

    query = search_query(q, lang)
    if web.tainted(ctx):
        web.check_untrusted_query(query, ctx)
    try:
        results, info = S.search_many(ctx.search, [query], MAX_RESULTS + 2, ctx.lang, deadline=S.Deadline())
    except Exception as e:  # noqa: BLE001 - the chain's own errors: one calm sentence, as web_search
        raise ToolError(web.UNAVAILABLE) from e
    ctx.recipe_search = {k: info.get(k) for k in ("backend", "label") if info.get(k)}
    out = []
    for r in safety.clean_results(results)[:MAX_RESULTS]:
        url = R.link(r.get("url"))
        if url:
            out.append({"title": R.text(r.get("title"), 150), "url": url, "snippet": R.text(r.get("snippet"), 300)})
    return out


def _page(ctx, url: str) -> tuple[str, str]:
    """(final URL, HTML) of a result page through read_page's guarded fetch; ('', '') when it is not HTML."""
    recorded = getattr(ctx, "recorded", None)
    if recorded is not None:
        got = recorded(f"{RECORDED}page:{url}")
        return (url, got) if isinstance(got, str) else ("", "")
    from birds.harness import safety
    from birds.harness.tools import web

    final, ctype, body = web._fetch(ctx, url)
    if safety.is_adult_url(final) or body[:5] == b"%PDF-":
        return "", ""
    page = web.decode_page(body, ctype)
    if "html" not in ctype.lower() and not page.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
        return "", ""
    return final, page


def image_ok(src: str, page: str) -> bool:
    """The policy of the pictures shown under web answers (web.add_image): https, not an adult site, not a logo or
    a placeholder. The web app then serves it through its signed same-origin proxy, never from the third party."""
    from birds.harness import safety

    return bool(src.startswith("https://") and not _BAD_IMAGE.search(src) and not safety.is_adult_url(src)
                and not safety.is_adult_url(page))  # fmt: skip


def pick(found: list[dict], q: str) -> dict | None:
    """The recipe of a page that is the dish asked: the best title match, naming every word of a one- or two-word
    dish and two thirds of a longer one (« blanquette végétarienne » is never answered by a « blanquette de veau »)."""
    best = max(found, key=lambda r: R.match(q, r), default=None)
    return best if best is not None and R.match(q, best) >= MIN_MATCH else None


def lookup(ctx, q: str, results: list[dict]) -> tuple[dict | None, list[dict]]:
    """(the first usable recipe of the result pages, what happened on each page tried).

    Results that read like one recipe are opened before those that read like a list of recipes (the search's order
    is kept inside each group). A page that lists recipes and publishes none itself is followed once: the recipe
    page it links to for the dish asked (recipes.listing_links: same host, no query string) is opened through the
    same guarded fetch, and only its own Recipe object is read. No link is followed once the run holds untrusted
    content (the taint rule of read_page)."""
    from birds.harness import safety
    from birds.harness.tools import web

    tried: list[dict] = []
    until = time.monotonic() + BUDGET_S
    follows = 0
    opened = 0
    may_follow = getattr(ctx, "recorded", None) is not None or not web.tainted(ctx)

    def read(url: str, via: str = "") -> tuple[dict | None, str, str]:
        """(the recipe or None, the page's final URL, its HTML), with the line of the trace."""
        step = {"url": url, **({"via": via} if via else {})}
        try:
            final, page = _page(ctx, url)
        except (ToolError, Blocked) as e:
            tried.append({**step, "code": "unreachable", "why": str(e)[:80]})
            return None, "", ""
        if not page:
            tried.append({**step, "code": "not_html"})
            return None, "", ""
        got = pick(R.extract(page, final or url), q)
        if got is None or safety.is_adult_text(got["title"]):
            tried.append({**step, "code": "no_recipe"})
            return None, final or url, page
        tried.append({**step, "code": "recipe"})
        return got, final or url, page

    ordered = sorted(results, key=lambda r: R.listing_like(r.get("title"), r["url"]))  # stable: one recipe first
    for r in ordered:
        if opened >= MAX_PAGES or time.monotonic() > until:
            break
        url = r["url"]
        if safety.is_adult_url(url) or safety.is_adult_text(r.get("title")):
            continue
        opened += 1
        got, final, page = read(url)
        if got is not None:
            return got, tried
        if not page or not may_follow:
            continue
        for cand in R.listing_links(page, final, q, MAX_FOLLOW - follows):
            if follows >= MAX_FOLLOW or time.monotonic() > until:
                break
            if safety.is_adult_url(cand["url"]) or safety.is_adult_text(cand["title"]):
                continue
            follows += 1
            tried[-1]["code"] = "listing"
            got, _, _ = read(cand["url"], via=url)
            if got is not None:
                return got, tried
    return None, tried


def asks(w: dict, lang: str) -> list[dict]:
    """2-3 next asks (the continuity rule): the same recipe for more people (a new version of the card), a
    vegetarian version (a new search), the shopping list (written from this recipe's own ingredient lines)."""
    fr = lang != "en"
    title = w["title"]
    short = title if len(title) <= 60 else title[:59].rsplit(" ", 1)[0] + "…"
    out = []
    n = (w.get("yield") or {}).get("n")
    shown = w.get("servings") or n
    if n and shown:
        more = min(MAX_SERVINGS, shown * 2 if shown < 8 else shown + 4)
        if more != shown:
            out.append({"label": f"Pour {more} personnes" if fr else f"For {more} people",
                        "prompt": (f"Recette de {short} pour {more} personnes" if fr
                                   else f"Recipe for {short} for {more} people")})  # fmt: skip
    if not re.search(r"v[ée]g[ée]|vegan|vegetarian", title, re.I):
        out.append({"label": "Version végétarienne" if fr else "Vegetarian version",
                    "prompt": (f"Recette de {short} en version végétarienne" if fr
                               else f"Recipe for vegetarian {short}")})  # fmt: skip
    out.append({"label": "Liste de courses" if fr else "Shopping list",
                "prompt": (f"Liste de courses pour la recette de {short}" if fr
                           else f"Shopping list for the recipe for {short}")})  # fmt: skip
    return out[:3]


def card(recipe: dict, servings: int | None, lang: str) -> dict:
    w = dict(recipe)
    if not image_ok(w.get("image") or "", w["url"]):
        w["image"] = ""
    w["source"] = {"label": w["site"] or w["host"], "url": w["url"]}
    if servings and (w.get("yield") or {}).get("n"):
        w["servings"] = servings
    w["asks"] = asks(w, lang)
    return R.fit(w)


def _facts(w: dict, lang: str, cap: int) -> str:
    fr = lang != "en"
    y, t = w.get("yield") or {}, w.get("times") or {}
    c = " : " if fr else ": "
    lines = [f"{'Recette' if fr else 'Recipe'}{c}{w['title']}",
             f"{'Publiée par' if fr else 'Published by'}{c}{w['site'] or w['host']}"
             + (f" ({'auteur' if fr else 'author'}{c}{w['author']})" if w.get("author") else "")]  # fmt: skip
    if y.get("text"):
        lines.append(f"{'Quantités pour' if fr else 'Quantities for'}{c}{y['text']}")
    names = (("prep", "Préparation", "Prep"), ("cook", "Cuisson", "Cooking"), ("total", "Total", "Total"))
    times = [f"{f if fr else e} {R.duration_text(t[k], lang)}" for k, f, e in names if t.get(k)]
    if times:
        lines.append(("Temps : " if fr else "Times: ") + ", ".join(times))
    lines.append("Ingrédients :" if fr else "Ingredients:")
    lines += [f"- {x}" for x in w["ingredients"]]
    lines.append("Étapes :" if fr else "Steps:")
    i = 0
    for sec in w["sections"]:
        if sec["title"]:
            lines.append(f"[{sec['title']}]")
        for s in sec["steps"]:
            i += 1
            lines.append(f"{i}. {s if len(s) <= 320 else s[:319].rstrip() + '…'}")
    out = "\n".join(lines)
    return out if len(out) <= cap else out[:cap].rsplit("\n", 1)[0] + "\n[…]"


def _results_text(results: list[dict]) -> str:
    return "\n".join(
        f"{i}. {r['title']}\n   {r['url']}\n   {r.get('snippet') or ''}" for i, r in enumerate(results[:5], 1)
    )


def find_recipe(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    q = R.text(args.get("query") or args.get("dish") or args.get("name"), 120)
    servings = servings_of(args.get("servings"))
    if len(q) < 2:
        raise ToolError("query is empty: ask the user which dish")
    results = _search(ctx, q, lang)
    for r in results:  # as web_search: pages the search returned may be read by read_page afterwards
        if r["url"] not in ctx.found:
            ctx.found.append(r["url"])
    info = dict(getattr(ctx, "recipe_search", None) or {})
    if not results:
        ctx.step_info = {**info, "found": 0, "code": "empty"}
        return (f"Aucune page de recette trouvée pour « {q} ». Dis-le simplement et propose de préciser le plat ; "
                "n'invente ni ingrédient, ni quantité, ni temps de cuisson." if lang == "fr" else
                f"No recipe page was found for '{q}'. Say so and offer to name the dish more precisely; invent no "
                "ingredient, quantity or cooking time.")  # fmt: skip
    recipe, tried = lookup(ctx, q, results)
    if recipe is None:
        ctx.step_info = {**info, "found": 0, "tried": tried,
                         "results": [{"title": r["title"], "url": r["url"]} for r in results[:5]]}  # fmt: skip
        head = (f"Aucune des pages ouvertes pour « {q} » ne publie de recette structurée (schema.org/Recipe) : aucune "
                "fiche recette n'est affichée. Résultats de la recherche (réponds à partir d'eux, ou lis une page "
                "avec read_page ; n'invente ni quantité ni temps de cuisson) :" if lang == "fr" else
                f"None of the pages opened for '{q}' publishes a structured recipe (schema.org/Recipe): no recipe "
                "card is shown. Search results (answer from them, or read a page with read_page; invent no quantity "
                "and no cooking time):")  # fmt: skip
        return head + "\n" + _results_text(results)
    w = card(recipe, servings, lang)
    n = http.cite(ctx, w["url"])
    ctx.step_info = {**info, "widget": w, "label": w["site"] or w["host"], "found": 1, "tried": tried,
                     "page": {"url": w["url"], "title": w["title"], "site": w["site"]}}  # fmt: skip
    cap = max(1200, int(getattr(ctx.config, "max_result_chars", 6000)) - 900)
    base = (w.get("yield") or {}).get("n")
    site = w["site"] or w["host"]
    shopping = bool(SHOPPING.search(str(getattr(ctx, "request", "") or "")))
    ctx.step_info["mode"] = "shopping" if shopping else "recipe"
    if lang == "fr":
        scale = (f" L'utilisateur demande {servings} personnes : la fiche recalcule elle-même les quantités pour "
                 f"{servings} ; ne recalcule aucune quantité toi-même, dis seulement que la fiche est réglée sur "
                 f"{servings}." if servings and base and servings != base else "")  # fmt: skip
        if shopping:
            return (f"{_facts(w, lang, cap)}\nLa fiche recette est affichée de nouveau sous ta réponse.{scale} "
                    f"Écris la liste de courses : les lignes d'ingrédients ci-dessus, telles quelles (mêmes "
                    f"quantités, pour {(w.get('yield') or {}).get('text') or 'la recette'}), regroupées par rayon ; "
                    f"n'ajoute aucun ingrédient et ne change aucune quantité. Source à citer : [{n}].")  # fmt: skip
        return (f"{_facts(w, lang, cap)}\nUne fiche recette est affichée sous ta réponse (ingrédients à cocher, "
                f"étapes numérotées, réglage du nombre de personnes).{scale} Réponds en 2 à 4 phrases : le plat, "
                f"d'où vient la recette ({site}), les temps s'ils sont donnés ; ne recopie pas la "
                f"liste, n'ajoute ni ingrédient, ni quantité, ni conseil absent de la recette. Source à citer : [{n}].")  # fmt: skip
    scale = (f" The user asks for {servings} people: the card rescales the quantities for {servings} itself; do not "
             f"compute any quantity yourself, only say the card is set to {servings}."
             if servings and base and servings != base else "")  # fmt: skip
    if shopping:
        return (f"{_facts(w, lang, cap)}\nThe recipe card is shown again under your answer.{scale} Write the "
                f"shopping list: the ingredient lines above as they are (same quantities, for "
                f"{(w.get('yield') or {}).get('text') or 'the recipe'}), grouped by aisle; add no ingredient and "
                f"change no quantity. Source to cite: [{n}].")  # fmt: skip
    return (f"{_facts(w, lang, cap)}\nA recipe card is shown under your answer (checkable ingredients, numbered "
            f"steps, a servings control).{scale} Answer in 2 to 4 sentences: the dish, where the recipe comes from "
            f"({site}), the times when given; do not copy the list, add no ingredient, quantity or "
            f"tip the recipe does not give. Source to cite: [{n}].")  # fmt: skip
