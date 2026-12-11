"""Recipes read from a web page's own structured data (schema.org/Recipe), for ``find_recipe``
(birds/harness/tools/opendata/recipe.py). Pure functions, no I/O.

A recipe site publishes its recipe twice: as the page people read, and as a ``schema.org/Recipe`` object for search
engines (JSON-LD in a ``<script type="application/ld+json">``, or microdata attributes). Bird reads that object and
nothing else: the name, the yield, the ISO-8601 times, the ingredient lines, the steps, the author and the publisher,
the rating and the nutrition facts when the page gives them. A page with no such object gives no card: nothing is
guessed from the page's prose, and nothing is ever written by the model.

Page content is UNTRUSTED: every field is reduced to plain text (tags and control characters out, entities decoded
once), cut to a fixed length, lists are bounded, links must be http(s), and the scan itself is bounded (page size,
number and size of JSON-LD blocks, nesting depth).
"""

from __future__ import annotations

import html
import json
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

MAX_PAGE_CHARS = 1_500_000  # of a page are scanned (guard.fetch already caps the download)
MAX_BLOCKS = 24  # JSON-LD blocks read in one page
MAX_BLOCK_CHARS = 300_000  # a larger block is skipped, never cut (cut JSON does not parse)
MAX_NODES = 4000  # objects visited in one page's JSON-LD
MAX_DEPTH = 8
MAX_TITLE = 140
MAX_INGREDIENTS = 40
MAX_INGREDIENT = 180
MAX_STEPS = 30
MAX_STEP = 900
MAX_SECTION = 80
MAX_NAME = 80
CARD_BYTES = 15_000  # the history keeps a card of at most 16 kB (birds/web/widgets.py)

_TAG = re.compile(r"<[^>]{0,400}>")
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f​-‏ -‮⁠-⁤﻿]")
_LD = re.compile(
    r"<script\b[^>]{0,300}\btype\s*=\s*[\"']?application/ld\+json[\"']?[^>]{0,300}>(.*?)</script\s*>", re.I | re.S
)


def text(value, n: int = 200) -> str:
    """Plain text of a field, one line, at most ``n`` characters: entities decoded once, tags and control or
    invisible characters removed (``<script>alert(1)</script>`` reads as « alert(1) », an ``<img onerror>`` as
    nothing). Whatever is left is shown as a text node by the card, never as markup."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = f"{value:g}"
    if not isinstance(value, str):
        return ""
    s = html.unescape(value[: n * 8 + 2000])
    s = _TAG.sub(" ", s)
    s = _CTRL.sub("", s).replace("<", "‹").replace(">", "›")
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def link(value, base: str = "") -> str:
    """An absolute http(s) URL, or '' (``javascript:``, ``data:``, credentials in the host, spaces: refused)."""
    if isinstance(value, dict):
        value = value.get("url") or value.get("contentUrl") or value.get("@id")
    if isinstance(value, list):
        value = next((v for v in value if v), None)
        return link(value, base)
    if not isinstance(value, str) or not value.strip() or len(value) > 2000:
        return ""
    u = value.strip()
    if base:
        try:
            u = urljoin(base, u)
        except ValueError:
            return ""
    try:
        p = urlsplit(u)
    except ValueError:
        return ""
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
        return ""
    if re.search(r"[\s<>\"'`\\]", u) or _CTRL.search(u):
        return ""
    return u


# ---------------------------------------------------------------- ISO-8601 durations

_ISO = re.compile(
    r"^P(?:(?P<w>\d+(?:[.,]\d+)?)W)?(?:(?P<d>\d+(?:[.,]\d+)?)D)?"
    r"(?:T(?:(?P<h>\d+(?:[.,]\d+)?)H)?(?:(?P<m>\d+(?:[.,]\d+)?)M)?(?:(?P<s>\d+(?:[.,]\d+)?)S)?)?$",
    re.I,
)
MAX_MINUTES = 14 * 24 * 60  # two weeks (a cured ham, a sourdough starter): a longer « time » is a mistake


def minutes(value) -> int | None:
    """Minutes of an ISO-8601 duration (``PT1H30M`` → 90, ``PT45M`` → 45, ``P1DT2H`` → 1560, ``PT0M`` → None); a
    bare number is taken as minutes, as some sites publish it. None for anything else: an unreadable time is not
    shown, never guessed."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        total = float(value)
    else:
        s = str(value or "").strip().replace(" ", "")
        if not s or len(s) > 40:
            return None
        if re.fullmatch(r"\d{1,5}", s):
            total = float(s)
        else:
            m = _ISO.match(s)
            if not m or not any(m.groupdict().values()):
                return None
            g = {k: float(v.replace(",", ".")) if v else 0.0 for k, v in m.groupdict().items()}
            total = g["w"] * 10080 + g["d"] * 1440 + g["h"] * 60 + g["m"] + g["s"] / 60
    if not 0 < total <= MAX_MINUTES:
        return None
    return max(1, round(total))


def duration_text(mins: int | None, lang: str = "fr") -> str:
    """« 45 min », « 1 h 30 », « 2 h », « 1 j 2 h » / "1 h 30 min", "1 d 2 h"."""
    if not mins:
        return ""
    d, rest = divmod(int(mins), 1440)
    h, m = divmod(rest, 60)
    if d:
        return " ".join(x for x in (f"{d} {'d' if lang == 'en' else 'j'}", f"{h} h" if h else "") if x)
    if h and m:
        return f"{h} h {m:02d}" + (" min" if lang == "en" else "")
    return f"{h} h" if h else f"{m} min"


# ---------------------------------------------------------------- finding the Recipe objects


def _types(node: dict) -> list[str]:
    t = node.get("@type")
    out = [t] if isinstance(t, str) else [x for x in t if isinstance(x, str)] if isinstance(t, list) else []
    return [x.rsplit("/", 1)[-1].rsplit(":", 1)[-1].lower() for x in out]


def jsonld_blocks(page: str) -> list:
    """Every JSON-LD value of the page that parses (bounded: page size, number and size of blocks)."""
    out = []
    for m in _LD.finditer(page[:MAX_PAGE_CHARS]):
        raw = m.group(1).strip()
        if not raw or len(raw) > MAX_BLOCK_CHARS:
            continue
        raw = re.sub(r"^\s*<!\[CDATA\[|\]\]>\s*$|^\s*<!--|-->\s*$", "", raw).strip()
        try:
            out.append(json.loads(raw))
        except ValueError:
            try:  # raw line breaks and tabs inside strings: common in hand-made JSON-LD
                out.append(json.loads(re.sub(r"[\x00-\x1f]", " ", raw)))
            except ValueError:
                continue
        if len(out) >= MAX_BLOCKS:
            break
    return out


def recipe_nodes(data) -> list[dict]:
    """The objects typed Recipe anywhere in a JSON-LD value: at the top, in an array, in ``@graph``, or nested
    (``mainEntity``, ``mainEntityOfPage``, an ``ItemList``'s items). Bounded in depth and in number of nodes."""
    found: list[dict] = []
    seen = 0
    stack = [(data, 0)]
    while stack and seen < MAX_NODES:
        node, depth = stack.pop()
        seen += 1
        if isinstance(node, list):
            stack.extend((x, depth) for x in reversed(node[:200]))
        elif isinstance(node, dict):
            if "recipe" in _types(node):
                found.append(node)
                continue
            if depth < MAX_DEPTH:
                for k in ("@graph", "mainEntity", "mainEntityOfPage", "itemListElement", "item", "hasPart", "about"):
                    if isinstance(node.get(k), (dict, list)):
                        stack.append((node[k], depth + 1))
    return found


def graph_index(blocks: list) -> dict[str, dict]:
    """``@id`` → node, for the references a ``@graph`` uses (``"author": {"@id": "…#person"}``)."""
    idx: dict[str, dict] = {}
    seen = 0
    stack = list(blocks)
    while stack and seen < MAX_NODES:
        node = stack.pop()
        seen += 1
        if isinstance(node, list):
            stack.extend(node[:200])
        elif isinstance(node, dict):
            if isinstance(node.get("@id"), str) and len(node) > 1:
                idx.setdefault(node["@id"], node)
            if isinstance(node.get("@graph"), list):
                stack.extend(node["@graph"][:400])
    return idx


class _Micro(HTMLParser):
    """schema.org/Recipe as microdata: ``itemscope itemtype=".../Recipe"`` and its ``itemprop`` values (the text
    content, or a ``content`` / ``datetime`` attribute, ``src`` of an image). One recipe, flat: nested items give
    their text. Enough for the pages that publish no JSON-LD."""

    VOID = frozenset({"meta", "link", "img", "br", "hr", "input", "source"})
    SKIP = frozenset({"script", "style", "noscript", "template"})

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.root: int | None = None
        self.done = False
        self.open: list[tuple[int, str, list[str]]] = []  # (depth, prop, text parts)
        self.props: dict[str, list[str]] = {}
        self.skip = 0

    def _put(self, prop: str, value: str) -> None:
        for p in prop.split()[:3]:
            vals = self.props.setdefault(p, [])
            if value and len(vals) < 80:
                vals.append(value[:4000])

    def _close(self, entry) -> None:
        _, prop, parts = entry
        lines = [" ".join(ln.split()) for ln in "".join(parts).split("\n")]
        self._put(prop, "\n".join(ln for ln in lines if ln))

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag in self.SKIP:
            self.skip += 1
        void = tag in self.VOID
        if not void:
            self.depth += 1
        if self.done:
            return
        if self.root is None:
            if "itemscope" in a and a.get("itemtype", "").lower().rstrip("/").endswith("schema.org/recipe"):
                self.root = self.depth
            return
        prop = a.get("itemprop", "").strip()
        if not prop:
            if tag == "br":
                self.handle_data("\n")
            return
        # an unclosed sibling (<li itemprop="recipeIngredient"> with no </li>): the next one of the same name ends it
        for i, e in enumerate(self.open):
            if e[1] == prop:
                for late in reversed(self.open[i:]):
                    self._close(late)
                del self.open[i:]
                break
        value = a.get("content") or a.get("datetime") or (a.get("src") if tag == "img" else "")
        if value or void:
            self._put(prop, value)
        elif len(self.open) < 12:
            self.open.append((self.depth, prop, []))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        if tag in self.VOID:
            return
        if tag in ("p", "li", "div", "tr", "h2", "h3", "h4"):
            self.handle_data("\n")  # a block ends: a line of its own (one step per paragraph)
        while self.open and self.open[-1][0] >= self.depth:
            self._close(self.open.pop())
        if self.root is not None and self.depth <= self.root:
            self.done = True
        self.depth = max(0, self.depth - 1)

    def handle_data(self, data):
        if self.skip or self.done or self.root is None:
            return
        for _, _, parts in self.open:
            if sum(len(p) for p in parts) < 4000:
                parts.append(data)

    def close(self):
        super().close()
        while self.open:
            self._close(self.open.pop())


def microdata(page: str) -> dict | None:
    """The first microdata Recipe of the page as a JSON-LD-like dict, or None."""
    if "itemtype" not in page[:MAX_PAGE_CHARS] or not re.search(r"schema\.org/Recipe", page[:MAX_PAGE_CHARS], re.I):
        return None
    p = _Micro()
    try:
        p.feed(page[:MAX_PAGE_CHARS])
        p.close()
    except Exception:  # noqa: BLE001 - a broken page gives no recipe, never an error
        return None
    if p.root is None or not p.props:
        return None
    g = p.props
    one = lambda k: (g.get(k) or [""])[0]  # noqa: E731
    node = {
        "@type": "Recipe", "name": one("name"), "recipeYield": one("recipeYield") or one("yield"),
        "prepTime": one("prepTime"), "cookTime": one("cookTime"), "totalTime": one("totalTime"),
        "recipeIngredient": g.get("recipeIngredient") or g.get("ingredients") or [],
        "recipeInstructions": g.get("recipeInstructions") or g.get("step") or g.get("text") or [],
        "author": one("author"), "image": one("image"),
    }  # fmt: skip
    if one("ratingValue"):
        node["aggregateRating"] = {"ratingValue": one("ratingValue"), "bestRating": one("bestRating"),
                                   "ratingCount": one("ratingCount") or one("reviewCount")}  # fmt: skip
    if one("calories"):
        node["nutrition"] = {"calories": one("calories")}
    return node


# ---------------------------------------------------------------- reading one Recipe object


def _list(v) -> list:
    return v if isinstance(v, list) else [] if v in (None, "") else [v]


def _name_of(v, idx: dict) -> str:
    """A person's or an organisation's name: a string, an object, a list, or an ``@id`` reference."""
    for x in _list(v)[:4]:
        if isinstance(x, dict) and set(x) <= {"@id"} and isinstance(x.get("@id"), str):
            x = idx.get(x["@id"]) or {}
        n = text(x.get("name") if isinstance(x, dict) else x, MAX_NAME)
        if n and not n.lower().startswith(("http://", "https://")):
            return n
    return ""


def steps_of(v, idx: dict | None = None) -> list[dict]:
    """Sections of steps from ``recipeInstructions``: a string (split on line breaks or on « 1. … 2. … »), a list of
    strings, of ``HowToStep`` (``text``, else ``name``), of ``HowToSection`` (``name`` + ``itemListElement``), or an
    ``ItemList``. Returns ``[{"title": "" | section name, "steps": [str]}]``, bounded."""
    idx = idx or {}
    sections: list[dict] = []
    total = 0

    def add(title: str, line) -> None:
        nonlocal total
        s = text(line, MAX_STEP)
        s = re.sub(r"^(?:[ée]tape|step)\s*\d{1,2}\s*[:.)\-–]\s*|^\d{1,2}\s*[.)]\s+", "", s, flags=re.I)
        if len(s) < 2 or total >= MAX_STEPS:
            return
        if not sections or sections[-1]["title"] != title:
            if len(sections) >= 8:
                return
            sections.append({"title": title, "steps": []})
        sections[-1]["steps"].append(s)
        total += 1

    def split(s: str) -> list[str]:
        raw = html.unescape(s[:20000])
        raw = re.sub(r"(?i)<\s*(?:br|/p|/li|/div|/h\d)\b[^>]*>", "\n", raw)
        parts = [p for p in re.split(r"[\r\n]+", raw) if p.strip()]
        if len(parts) == 1:
            numbered = re.split(r"(?:^|\s)(?=\d{1,2}[.)]\s+[A-ZÀ-Ý])", parts[0])
            if len([p for p in numbered if p.strip()]) >= 2:
                parts = numbered
        return parts

    def walk(node, title: str, depth: int) -> None:
        if depth > 4 or total >= MAX_STEPS:
            return
        if isinstance(node, str):
            for p in split(node):
                add(title, p)
        elif isinstance(node, list):
            for x in node[:80]:
                walk(x, title, depth)
        elif isinstance(node, dict):
            if set(node) <= {"@id"} and isinstance(node.get("@id"), str):
                node = idx.get(node["@id"]) or {}
            kinds = _types(node)
            inner = node.get("itemListElement") or node.get("steps") or node.get("step")
            if "howtosection" in kinds or ("itemlist" in kinds and inner) or (inner and not node.get("text")):
                sub = text(node.get("name"), MAX_SECTION) if "howtosection" in kinds else title
                walk(inner, sub or title, depth + 1)
            elif isinstance(node.get("item"), dict) and not node.get("text"):
                walk(node["item"], title, depth + 1)
            else:
                line = node.get("text") or node.get("description") or node.get("name")
                if isinstance(line, str):
                    add(title, line)

    walk(v, "", 0)
    return sections


_YIELD_NUM = re.compile(r"(\d{1,4})(?:\s*(?:-|–|à|a|to)\s*\d{1,4})?")


def yield_of(v) -> dict | None:
    """``{"n": 4, "unit": "personnes", "text": "4 personnes"}`` from ``recipeYield`` (« 4 », « 4 personnes », « 6
    parts », « 24 cookies », ``["4", "4 servings"]``, a QuantitativeValue). ``n``: the first whole number (the base
    of the card's servings control), None when the yield has none (« 1 gâteau » has one; « une tarte » none)."""
    cands = []
    for x in _list(v)[:4]:
        if isinstance(x, dict):
            x = " ".join(str(x.get(k) or "") for k in ("value", "unitText", "name") if x.get(k) not in (None, ""))
        s = text(x, 60)
        if s:
            cands.append(s)
    if not cands:
        return None
    best = max(
        cands, key=lambda s: (bool(re.search(r"[^\W\d]", s)) and bool(_YIELD_NUM.search(s)), bool(_YIELD_NUM.search(s)))
    )
    m = _YIELD_NUM.search(best)
    n = int(m.group(1)) if m else None
    if n is not None and not 1 <= n <= 500:
        n = None
    unit = ""
    if m:
        unit = re.split(r"[(,;/]", best[m.end() :])[0].strip(" .:-–)")  # « 4 personnes (12 crêpes) » → « personnes »
        unit = re.sub(r"^(?:pour|for|de|d')\s+", "", unit, flags=re.I)[:30].strip()
        if m.start() > 0 and not unit:  # « Pour 4 », « Serves 6 », « Makes 24 »
            unit = ""
    return {"n": n, "unit": unit, "text": best}


def _num(v) -> float | None:
    try:
        f = float(str(v).strip().replace(",", ".").split("/")[0])
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) < 1e9 else None


def rating_of(v) -> dict | None:
    """``{"value": 4.7, "best": 5, "count": 312}`` when the page publishes an aggregate rating in range."""
    v = next((x for x in _list(v) if isinstance(x, dict)), None)
    if not v:
        return None
    value, best = _num(v.get("ratingValue")), _num(v.get("bestRating")) or 5.0
    count = _num(v.get("ratingCount") if v.get("ratingCount") not in (None, "") else v.get("reviewCount"))
    if value is None or not 0 < value <= best <= 100:
        return None
    out = {"value": round(value, 1), "best": int(best) if float(best).is_integer() else best}
    if count and 0 < count < 10_000_000:
        out["count"] = int(count)
    return out


_NUTRI = (("calories", "calories"), ("proteinContent", "protein"), ("carbohydrateContent", "carbs"),
          ("fatContent", "fat"), ("fiberContent", "fiber"), ("sugarContent", "sugar"), ("sodiumContent", "sodium"))  # fmt: skip


def nutrition_of(v) -> dict | None:
    """The nutrition facts the page gives, as it writes them (« 250 kcal », « 12 g »), with their serving size."""
    v = next((x for x in _list(v) if isinstance(x, dict)), None)
    if not v:
        return None
    out = {}
    for key, name in _NUTRI:
        s = text(v.get(key), 24)
        if s and re.search(r"\d", s):
            out[name] = s
    if not out:
        return None
    serving = text(v.get("servingSize"), 40)
    if serving:
        out["serving"] = serving
    return out


def _image(v, base: str) -> str:
    for x in _list(v)[:6]:
        u = link(x, base)
        if u.startswith("https://"):
            return u
    return ""


def site_of(url: str) -> str:
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return host.removeprefix("www.")


def read(node: dict, url: str, idx: dict | None = None, site: str = "") -> dict | None:
    """One Recipe object as the card's data, or None when it is not a usable recipe (no name, fewer than two
    ingredients, no step): a card is shown whole or not at all."""
    idx = idx or {}
    title = text(node.get("name") or node.get("headline"), MAX_TITLE)
    ingredients = []
    for x in _list(node.get("recipeIngredient") or node.get("ingredients"))[: MAX_INGREDIENTS * 2]:
        s = text(x, MAX_INGREDIENT)
        if len(s) >= 2 and s not in ingredients:
            ingredients.append(s)
        if len(ingredients) >= MAX_INGREDIENTS:
            break
    sections = steps_of(node.get("recipeInstructions"), idx)
    if not title or len(ingredients) < 2 or not sections:
        return None
    page = link(url)
    if not page:
        return None
    publisher = _name_of(node.get("publisher"), idx) or text(site, MAX_NAME) or site_of(page)
    author = _name_of(node.get("author"), idx)
    times = {k: minutes(node.get(f"{k}Time")) for k in ("prep", "cook", "total")}
    lang = text(node.get("inLanguage") if isinstance(node.get("inLanguage"), str) else "", 12).lower()
    out = {
        "type": "recipe",
        "title": title,
        "url": page,
        "site": publisher,
        "host": site_of(page),
        "author": author if author.lower() != publisher.lower() else "",
        "image": _image(node.get("image"), page),
        "yield": yield_of(node.get("recipeYield") if node.get("recipeYield") not in (None, "") else node.get("yield")),
        "times": {k: v for k, v in times.items() if v},
        "ingredients": ingredients,
        "sections": sections,
        "rating": rating_of(node.get("aggregateRating")),
        "nutrition": nutrition_of(node.get("nutrition")),
        "lang": lang[:2] if re.fullmatch(r"[a-z]{2}(?:-[a-z0-9]{2,8})?", lang) else "",
    }
    desc = text(node.get("description"), 240)
    if desc and desc.lower() != title.lower():
        out["description"] = desc
    return out


_PAGE_LANG = re.compile(r"<html\b[^>]{0,300}\blang\s*=\s*[\"']?([a-zA-Z]{2})", re.I)
_OG_SITE = re.compile(r"<meta\b[^>]{0,200}property\s*=\s*[\"']og:site_name[\"'][^>]{0,200}>", re.I)
_CONTENT = re.compile(r"content\s*=\s*(?:\"([^\"]{1,200})\"|'([^']{1,200})')", re.I)


def extract(page: str, url: str) -> list[dict]:
    """Every usable recipe a page publishes as schema.org/Recipe (JSON-LD first, then microdata), in page order."""
    page = str(page or "")[:MAX_PAGE_CHARS]
    site = ""
    m = _OG_SITE.search(page[:200_000])
    if m:
        c = _CONTENT.search(m.group(0))
        site = text((c.group(1) or c.group(2)) if c else "", MAX_NAME)
    lang = (_PAGE_LANG.search(page[:4000]) or [None, ""])[1].lower()
    blocks = jsonld_blocks(page) if "ld+json" in page else []
    idx = graph_index(blocks) if blocks else {}
    out: list[dict] = []
    for block in blocks:
        for node in recipe_nodes(block):
            r = read(node, url, idx, site)
            if r is not None and not any(r["title"] == x["title"] for x in out):
                out.append(r)
            if len(out) >= 6:
                break
    if not out:
        node = microdata(page)
        r = read(node, url, {}, site) if node else None
        if r is not None:
            out.append(r)
    for r in out:
        r["lang"] = r["lang"] or lang
    return out


# ---------------------------------------------------------------- choosing, fitting

_STOP = frozenset(
    """recette recettes recipe recipes de du des la le les un une au aux et en pour d l the a an of for
with and how to make faire comment facile rapide easy quick simple maison homemade best meilleure meilleur traditionnelle
traditionnel traditional classic classique vraie vrai authentique personnes people servings version""".split()
)


def words(s: str) -> set[str]:
    import unicodedata

    folded = unicodedata.normalize("NFKD", str(s or "").lower().replace("œ", "oe").replace("æ", "ae"))
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    out = set()
    for w in re.findall(r"[a-z0-9]+", folded):
        if len(w) >= 3 and w not in _STOP:
            out.add(w[:-1] if len(w) > 4 and w.endswith(("s", "x")) else w)
    return out


def match(query: str, recipe: dict) -> float:
    """How much of the dish asked the recipe's title names, 0..1 (« blanquette de veau » ↔ « Blanquette de veau à
    l'ancienne » = 1; ↔ « Tarte aux pommes » = 0). A page's recipe that is not the dish asked is never shown."""
    q = words(query)
    if not q:
        return 0.0
    return len(q & words(recipe.get("title", ""))) / len(q)



# ---------------------------------------------------------------- a page that lists recipes

_A = re.compile(
    r"<a\b[^>]{0,800}?\bhref\s*=\s*(?:\"([^\"]{1,400})\"|'([^']{1,400})')[^>]{0,800}>(.{0,600}?)</a>", re.I | re.S
)
_LISTING_PATH = re.compile(
    r"/(?:categor|recherche|search|tags?/|themes?/|dossiers?/|selections?|diaporamas?|videos?/|top-)", re.I
)
_LISTING_TITLE = re.compile(
    r"\b\d[\d\s  .,]{0,9}\s*(?:recettes|recipes|id[ée]es)\b|\b(?:toutes|tous)\s+(?:les|nos)\b|\ball\s+(?:our\s+)?recipes\b"
    r"|\b(?:nos|our)\s+(?:meilleures\s+)?(?:recettes|recipes)\b|\brecettes\s+(?:de|d'|du|des|aux?)\b|\brecipes\b",
    re.I,
)
MAX_ANCHORS = 600  # links looked at in one listing page


def listing_like(title: str, url: str) -> bool:
    """A hint, used to order what is opened and never to drop a result: this search result reads like a page that
    lists recipes (« 1184 recettes de crêpes », a category, a site search) rather than one recipe."""
    try:
        path = urlsplit(str(url or "")).path
    except ValueError:
        path = ""
    return bool(_LISTING_TITLE.search(str(title or "")) or _LISTING_PATH.search(path))


def _list_items(blocks: list) -> list[tuple[str, object]]:
    """(name, url value) of the items of every JSON-LD ``ItemList`` of the page, in page order."""
    out: list[tuple[str, object]] = []
    seen = 0
    stack = [(b, 0) for b in reversed(blocks)]
    while stack and seen < MAX_NODES and len(out) < MAX_ANCHORS:
        node, depth = stack.pop()
        seen += 1
        if isinstance(node, list):
            stack.extend((x, depth) for x in reversed(node[:200]))
        elif isinstance(node, dict):
            items = node.get("itemListElement")
            if isinstance(items, list):
                for el in items[:200]:
                    if isinstance(el, dict):
                        item = el.get("item") if isinstance(el.get("item"), dict) else {}
                        out.append((text(el.get("name") or item.get("name"), 200), el.get("url") or el.get("item")))
            if depth < MAX_DEPTH:
                for k in ("@graph", "mainEntity", "mainEntityOfPage", "hasPart"):
                    if isinstance(node.get(k), (dict, list)):
                        stack.append((node[k], depth + 1))
    return out


def listing_links(page: str, url: str, query: str, n: int = 3) -> list[dict]:
    """The recipe pages a listing page links to for the dish asked, best first: ``[{"url", "title"}]``.

    « recette crêpes » often finds a page that lists a thousand recipes and publishes none itself. Its links are
    read (the JSON-LD ``ItemList`` first, then the anchors) and kept only when they stay on the same host, carry no
    query string, are not another listing, and name every word of the dish in their text or their address. The
    closest title wins (« Pâte à crêpes » before « Crêpes Suzette au Grand Marnier »), a page with a recipe number
    in its address first. The caller still reads the page's own Recipe object: a link is only a place to look."""
    page = str(page or "")[:MAX_PAGE_CHARS]
    q = words(query)
    try:
        here = urlsplit(url)
    except ValueError:
        return []
    if not q or not here.hostname:
        return []
    found: list[tuple[str, object]] = _list_items(jsonld_blocks(page)) if "ld+json" in page else []
    for i, m in enumerate(_A.finditer(page)):
        if i >= MAX_ANCHORS:
            break
        found.append((text(m.group(3), 200), html.unescape(m.group(1) or m.group(2) or "")))
    scored: list[tuple[tuple, dict]] = []
    seen: set[str] = set()
    for i, (name, raw) in enumerate(found):
        u = link(raw, url)
        if not u:
            continue
        p = urlsplit(u)
        path = p.path.rstrip("/")
        if (p.hostname != here.hostname or p.scheme != here.scheme or p.query or len(path) > 160 or not path
                or path == here.path.rstrip("/") or _LISTING_PATH.search(p.path) or _LISTING_TITLE.search(name)):  # fmt: skip
            continue
        u = u.split("#", 1)[0]
        named = words(name)
        slug = words(path.rsplit("/", 1)[-1].rsplit(".", 1)[0])
        if not q <= named and not q <= slug:
            continue
        if u in seen:
            continue
        seen.add(u)
        extra = len((named if q <= named else slug) - q)
        numbered = bool(re.search(r"\d{3,}", path))
        scored.append(((not numbered, extra, i), {"url": u, "title": name or path.rsplit("/", 1)[-1]}))
    scored.sort(key=lambda x: x[0])
    return [x[1] for x in scored[:n]]


# Recipe sites' own search pages, tried when the web search found no recipe page (« recette pizza » that returns
# only home pages): each one lists its recipes for the dish, and ``listing_links`` then picks the recipe page.
# Data, not rules: a site is one line (its name, its search address with « {q} » for the dish).
SITE_SEARCH = {
    "fr": (
        ("Marmiton", "https://www.marmiton.org/recettes/recherche.aspx?aqt={q}"),
        ("CuisineAZ", "https://www.cuisineaz.com/recettes/recherche_terme.aspx?recherche={q}"),
        ("750g", "https://www.750g.com/recherche/?q={q}"),
    ),
    "en": (
        ("BBC Good Food", "https://www.bbcgoodfood.com/search?q={q}"),
        ("Allrecipes", "https://www.allrecipes.com/search?q={q}"),
    ),
}


def site_searches(query: str, lang: str) -> list[dict]:
    """``[{"title", "url"}]``: the recipe sites' own search pages for the dish (its words only, URL-encoded)."""
    from urllib.parse import quote_plus

    q = " ".join(re.findall(r"[^\W_]+", str(query or ""), re.UNICODE))[:80]
    if len(q) < 2:
        return []
    return [{"title": name, "url": url.replace("{q}", quote_plus(q))}
            for name, url in SITE_SEARCH["en" if lang == "en" else "fr"]]  # fmt: skip


def _size(w: dict) -> int:
    return len(json.dumps(w, ensure_ascii=False).encode("utf-8"))


def fit(w: dict, cap: int = CARD_BYTES) -> dict:
    """The card within ``cap`` bytes: the optional parts go first (description, nutrition), then the longest steps
    are cut on a word and marked « … », then the last steps are left out and ``more`` says so (the full recipe is
    one click away on its publisher's page). Ingredients are never cut: a partial list would be a wrong list."""
    if _size(w) <= cap:
        return w
    w.pop("description", None)
    limit = MAX_STEP
    while _size(w) > cap and limit > 200:
        limit -= 100
        for sec in w["sections"]:
            sec["steps"] = [
                s if len(s) <= limit else s[:limit].rsplit(" ", 1)[0].rstrip(" ,;:") + "…" for s in sec["steps"]
            ]
        w["more"] = True
    while _size(w) > cap and sum(len(s["steps"]) for s in w["sections"]) > 3:
        last = w["sections"][-1]
        last["steps"].pop()
        if not last["steps"]:
            w["sections"].pop()
        w["more"] = True
    if _size(w) > cap:
        w["nutrition"] = None
    return w
