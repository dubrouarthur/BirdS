"""« Vos droits et démarches »: the official fiches of Service-Public.gouv.fr (DILA), read from the DILA's own XML
datasets (Licence Ouverte 2.0) into a compact local index, searched with BM25. No network here: the index is built
server side by ``scripts/demarches_import.py`` (weekly) and only read at question time, so the module also works in
Bird local and, once imported, in the secure mode (offline by the OS).

The datasets (« Fiches pratiques et ressources de Service-Public.gouv.fr », data.gouv.fr) are one zip of XML files
per audience, schema « COPERIA » 3.4: ``lecomarquage.service-public.fr/vdd/3.4/part/zip/vosdroits-latest.zip``
(Particuliers) and ``…/pro/zip/…`` (Entreprendre / Professionnels). Each fiche ``F*.xml`` is a ``<Publication>``:

- ``dc:title``, ``dc:description``, ``dc:date`` (« modified 2024-01-01 »: the date the fiche was last checked),
  ``spUrl`` (its page), ``Audience``, ``Theme``, ``DossierPere``;
- ``Texte`` with ``Chapitre`` (a section: its ``Titre``, ``Paragraphe``, ``Liste``, ``BlocCas`` / ``Cas`` for the
  cases inside it, ``ANoter`` / ``Attention``…), or ``ListeSituations`` / ``Situation`` (« Vous êtes salarié »,
  « Vous êtes né à l'étranger »: the tabs of the page), each with its own ``Texte``;
- ``ServiceEnLigne`` (``type="Formulaire"`` with ``numerocerfa``: the CERFA; ``Téléservice``, ``Simulateur``…),
  ``OuSAdresser`` and ``QuiPeutMAider`` (the competent body), ``QuestionReponse`` (related questions).

The harness extracts from it, and only from it, what the « Fiche démarche » card shows: the situations, each with its
numbered sections (« étapes »), the cases inside them, the CERFA forms with their links, the online services, the
competent body, the deadlines written in the text, and the date the fiche was updated. A ``FragmentConditionne``
(text shown only after answers to the page's own questionnaire) is left out and the fiche is marked ``partial``; a
« Recherche guidée » (a questionnaire, no text) is not indexed. Pure functions except ``load`` (reads one file).
"""

from __future__ import annotations

import io
import json
import math
import os
import re
import tempfile
import threading
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

FORMAT = 1  # the index file's own version: a reader refuses another
LICENSE = {"label": "Licence Ouverte 2.0", "url": "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"}
SOURCE_LABEL = "Service-Public.gouv.fr (DILA)"
# the DILA's datasets, in the order tried; 3.4 is the schema Etalab's own pipelines read (etalab-ia/mediatech)
DATASETS = {
    "part": ("https://lecomarquage.service-public.fr/vdd/3.4/part/zip/vosdroits-latest.zip",),
    "pro": ("https://lecomarquage.service-public.fr/vdd/3.4/pro/zip/vosdroits-latest.zip",),
}
SPURL_HOSTS = ("www.service-public.fr", "service-public.fr", "entreprendre.service-public.fr",
               "www.service-public.gouv.fr", "service-public.gouv.fr")  # fmt: skip
SKIP_TYPES = ("Recherche guidée",)  # a questionnaire: no text of its own

MAX_LINE = 420  # one paragraph of a section
MAX_LINES = 16  # paragraphs of a section kept (the rest: « lire la fiche complète »)
MAX_STEPS = 10
MAX_CASES = 5
MAX_CASE_LINES = 4
MAX_SITUATIONS = 6
MAX_LINKS = 6
MAX_XML_BYTES = 2_000_000  # one fiche; the largest real one is about 200 kB

_WS = re.compile(r"\s+")


def clean(text, n: int = MAX_LINE) -> str:
    t = _WS.sub(" ", unicodedata.normalize("NFKC", str(text or ""))).strip()
    t = re.sub(r"\s+([,.)])", r"\1", t).replace("( ", "(")  # « salarié , » from inline tags joined with spaces
    t = re.sub(r"([a-zàâäéèêëîïôöùûüç])\((?=[a-zàâäéèêëîïôöùûüç]{3})", r"\1 (", t)  # « naissance(sauf » (a tag edge)
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


def _text(e: ET.Element | None) -> str:
    """All the text of an element (links, emphasis, superscripts inline), spaces normalised."""
    if e is None:
        return ""
    return clean("".join(_flat(e)), 10_000)


# block elements are separated by a space; inline ones (links, emphasis, « 1<Exposant>er</Exposant> ») are not
_BLOCKS = {"Paragraphe", "Item", "Titre", "Cellule", "Liste", "Rangée", "Cas", "Chapitre", "SousChapitre", "Texte"}


def _flat(e: ET.Element) -> list[str]:
    out = [e.text or ""]
    for c in e:
        sep = " " if c.tag in _BLOCKS else ""
        out += [sep, *_flat(c), sep, c.tail or ""]
    return out


def _title(e: ET.Element | None) -> str:
    return clean(_text(e.find("Titre")) if e is not None else "", 160)


def _dc(root: ET.Element, name: str) -> str:
    e = root.find("{http://purl.org/dc/elements/1.1/}" + name)
    return clean(e.text if e is not None else "", 600)


def _date(root: ET.Element) -> str:
    """The date the fiche was last checked (« modified 2024-01-01 »), else its last important change."""
    m = re.search(r"modified\s+(\d{4}-\d\d-\d\d)", _dc(root, "date"))
    if m:
        return m.group(1)
    m = re.match(r"(\d{4}-\d\d-\d\d)", root.get("dateDerniereModificationImportante") or "")
    return m.group(1) if m else ""


def _https(u) -> str:
    u = str(u or "").strip()
    return u if re.match(r"https://[\w.-]+(?:/|$)", u) and len(u) <= 500 and not re.search(r"\s", u) else ""


def _sp_url(u: str) -> str:
    u = _https(u)
    host = re.match(r"https://([\w.-]+)", u)
    return u if host and host.group(1).lower() in SPURL_HOSTS else ""


@dataclass
class _Acc:
    """What a fiche's walk collects besides its sections."""

    cerfa: list = field(default_factory=list)
    services: list = field(default_factory=list)
    bodies: list = field(default_factory=list)
    partial: bool = False


def _service(e: ET.Element, acc: _Acc) -> dict | None:
    url = _https(e.get("URL"))
    title = _title(e)
    if not url or not title:
        return None
    src = e.find("Source")
    item = {"title": title, "url": url, "kind": clean(e.get("type"), 40), "source": clean(_text(src), 120)}
    num = clean(e.get("numerocerfa"), 40)
    if item["kind"] == "Formulaire":
        item["num"] = num
        if not any(c["url"] == url for c in acc.cerfa):
            acc.cerfa.append(item)
    elif not any(s["url"] == url for s in acc.services):
        acc.services.append(item)
    return item


def _body(e: ET.Element, acc: _Acc) -> dict | None:
    title = _title(e)
    if not title:
        return None
    web = e.find("RessourceWeb")
    item = {"title": title, "url": _https(web.get("URL") if web is not None else ""),
            "detail": clean(_text(e.find("Complement")), 160)}  # fmt: skip
    if not any(b["title"] == title for b in acc.bodies):
        acc.bodies.append(item)
    return item


_NOTES = {"ANoter": "À noter", "ASavoir": "À savoir", "Attention": "Attention", "Rappel": "Rappel"}


def _vars(e: ET.Element) -> frozenset:
    """The questionnaire answers an element is shown for (its own ``Condition``): {"estVrai:T10580", …}."""
    cond = e.find("Condition")
    if cond is None:
        return frozenset()
    return frozenset(f"{x.tag}:{x.get('var')}" for x in cond.iter() if x.get("var"))


def _shown(frag: ET.Element, conds: frozenset) -> bool:
    """A conditioned fragment is kept when it only repeats the answers of the block it sits in (the situation « né
    à l'étranger », the sub-section « demande par courrier »): it then belongs to that block. Any other answer is a
    question of the site's own questionnaire: left to the full fiche, never mixed in."""
    v = _vars(frag)
    return bool(v) and v <= conds


def _lines(e: ET.Element, acc: _Acc, out: list, cases: list | None = None, depth: int = 0,
           conds: frozenset = frozenset()) -> None:  # fmt: skip
    """The readable lines of a block: [{"t": "p"|"li"|"h"|"note"|"svc"|"body", "x": text, …}]."""
    conds = conds | _vars(e)
    for c in e:
        tag = c.tag
        if tag in ("Titre", "Condition"):
            continue
        if tag == "FragmentConditionne":
            if _shown(c, conds):
                _lines(c, acc, out, cases, depth, conds)
            else:
                acc.partial = True  # shown on the page after its own questionnaire's answers: never mixed in here
            continue
        if tag == "Paragraphe":
            x = clean(_text(c))
            if x:
                out.append({"t": "p", "x": x})
        elif tag == "Liste":
            numbered = c.get("type") == "numero"
            for i, it in enumerate(c.findall("Item"), 1):
                x = clean(_text(it))
                if x:
                    out.append({"t": "li", "x": x, **({"n": i} if numbered else {})})
        elif tag in ("SousChapitre", "TitreFlottant"):
            h = _title(c) if tag == "SousChapitre" else clean(_text(c), 160)
            if h:
                out.append({"t": "h", "x": h})
            if tag == "SousChapitre":
                _lines(c, acc, out, cases, depth + 1, conds)
        elif tag == "BlocCas" and cases is not None and depth == 0:
            for cas in c.findall("Cas"):
                sub: list = []
                _lines(cas, acc, sub, None, depth + 1, conds)
                t = _title(cas)
                if t and sub:
                    cases.append({"title": t, "lines": sub})
        elif tag == "BlocCas":  # a case inside a case: flattened under its title
            for cas in c.findall("Cas"):
                t = _title(cas)
                if t:
                    out.append({"t": "h", "x": t})
                _lines(cas, acc, out, None, depth + 1, conds)
        elif tag in _NOTES:
            x = clean(" ".join(_text(p) for p in c if p.tag != "Titre"))
            if x:
                out.append({"t": "note", "x": x, "k": tag})
        elif tag == "ServiceEnLigne":
            s = _service(c, acc)
            if s:
                out.append({"t": "svc", "x": s["title"], "u": s["url"], **({"n": s["num"]} if s.get("num") else {})})
        elif tag == "OuSAdresser":
            b = _body(c, acc)
            if b:
                out.append({"t": "body", "x": b["title"], **({"u": b["url"]} if b["url"] else {})})
        elif tag == "Tableau":
            rows = []
            for r in c.iter("Rangée"):
                cells = [clean(_text(x), 80) for x in r.findall("Cellule")]
                if any(cells):
                    rows.append(" · ".join(x for x in cells if x))
            for r in rows[:8]:
                out.append({"t": "li", "x": clean(r)})
        elif tag in ("Exemple", "Expression", "Valeur"):
            continue  # worked examples stay on the page: the card keeps the rules
        elif tag in ("Texte", "Cas", "Introduction", "Chapitre"):
            _lines(c, acc, out, cases, depth, conds)


def _sections(texte: ET.Element | None, acc: _Acc, fallback_title: str, conds: frozenset = frozenset()) -> list[dict]:
    """The numbered sections (« étapes ») of a text: one per ``Chapitre``; loose paragraphs form one section, titled
    ``fallback_title`` ('' : the card then says « Présentation », never the tab's or the fiche's title again)."""
    if texte is None:
        return []
    steps: list[dict] = []
    loose: list = []
    loose_cases: list = []
    for c in texte:
        if c.tag == "Chapitre":
            lines: list = []
            cases: list = []
            _lines(c, acc, lines, cases, 0, conds)
            title = _title(c)
            if title or lines or cases:
                steps.append({"title": title, "lines": lines, "cases": cases})
        elif c.tag == "FragmentConditionne" and not _shown(c, conds):
            acc.partial = True
        else:
            wrap = ET.Element("Texte")
            wrap.append(c)
            _lines(wrap, acc, loose, loose_cases, 0, conds)
    if loose or loose_cases:
        steps.insert(0, {"title": fallback_title, "lines": loose, "cases": loose_cases})
    return [_trim_step(s) for s in steps if s["lines"] or s["cases"]][:MAX_STEPS]


def _join(main: list[dict], own: list[dict]) -> list[dict]:
    """The fiche's common sections then the situation's; two untitled runs of paragraphs side by side (the fiche's
    and the situation's own) are one section, never two « Présentation » in a row."""
    if main and own and not main[-1]["title"] and not own[0]["title"]:
        head = {**main[-1], "lines": main[-1]["lines"] + own[0]["lines"], "cases": main[-1]["cases"] + own[0]["cases"]}
        return [*main[:-1], head, *own[1:]]
    return [*main, *own]


def cut(lines: list[dict], n: int) -> list[dict]:
    """The first ``n`` lines, never ending on a sub-heading whose text was cut away (« Demande par courrier »)."""
    out = list(lines[:n])
    while out and out[-1].get("t") == "h" and len(lines) > len(out):
        out.pop()
    return out


def _trim_step(s: dict) -> dict:
    cases = [{"title": c["title"], "lines": cut(c["lines"], MAX_CASE_LINES), "more": len(c["lines"]) > MAX_CASE_LINES}
             for c in s["cases"][:MAX_CASES]]  # fmt: skip
    return {"title": s["title"], "lines": cut(s["lines"], MAX_LINES), "more": len(s["lines"]) > MAX_LINES,
            "cases": cases}  # fmt: skip


def _safe_xml(data: bytes) -> bytes:
    if len(data) > MAX_XML_BYTES:
        raise ValueError("fiche too large")
    head = data[:4096]
    if b"<!DOCTYPE" in head or b"<!ENTITY" in data:  # the DILA's files declare none: refuse any entity expansion
        raise ValueError("DTD or entity in a fiche")
    return data


def parse_fiche(data: bytes, audience_hint: str = "") -> dict | None:
    """One fiche, as the index keeps it; None for what is not a fiche with text (a theme, a guided search)."""
    root = ET.fromstring(_safe_xml(data))
    if root.tag != "Publication":
        return None
    fid = str(root.get("ID") or "")
    if not re.fullmatch(r"F\d{1,7}", fid) or (root.get("type") or "") in SKIP_TYPES:
        return None
    title = clean(_dc(root, "title"), 200)
    url = _sp_url(root.get("spUrl"))
    if not title or not url:
        return None
    acc = _Acc()
    intro_e = root.find("Introduction")
    intro = clean(" ".join(_text(p) for p in intro_e.iter("Paragraphe")) if intro_e is not None else "", 500)
    situations: list[dict] = []
    ls = root.find("ListeSituations")
    if ls is not None:
        for s in ls.findall("Situation")[:MAX_SITUATIONS]:
            st = _title(s)
            steps = _sections(s.find("Texte"), acc, "", _vars(s))  # loose paragraphs: no heading (never the tab's)
            if st and steps:
                situations.append({"title": st, "steps": steps})
    main = _sections(root.find("Texte"), acc, "")
    if main and situations:
        situations = [{"title": s["title"], "steps": _join(main, s["steps"])} for s in situations]
    elif main:
        situations = [{"title": "", "steps": main}]
    if not situations:
        return None
    for e in root.findall("ServiceEnLigne"):
        _service(e, acc)
    for e in root.findall("OuSAdresser"):
        _body(e, acc)
    helpers = []
    for e in root.findall("QuiPeutMAider"):
        t = _title(e)
        if t and not any(h["title"] == t for h in helpers):
            helpers.append({"title": t, "detail": clean(_text(e.find("Complement")), 160)})
    related = []
    for e in root.findall("QuestionReponse"):
        t = clean(_text(e), 160)
        if t and re.fullmatch(r"F\d{1,7}", e.get("ID") or "") and not any(r["title"] == t for r in related):
            related.append({"id": e.get("ID"), "title": t})
    dossier = root.find("DossierPere")
    aud = clean(_text(root.find("Audience")), 40) or audience_hint
    return {
        "id": fid, "title": title, "intro": intro or clean(_dc(root, "description"), 500),
        "kind": clean(_text(root.find("SurTitre")), 40) or clean(_dc(root, "type"), 40),
        "audience": aud, "theme": clean(_dc(root, "subject"), 80),
        "folder": _title(dossier), "url": url, "updated": _date(root),
        "situations": situations, "cerfa": acc.cerfa[:MAX_LINKS], "services": acc.services[:MAX_LINKS],
        "bodies": acc.bodies[:4], "helpers": helpers[:3], "related": related[:4], "partial": acc.partial,
    }  # fmt: skip


def parse_zip(blob: bytes | str | Path, audience_hint: str = "") -> list[dict]:
    """Every fiche of one DILA zip (bytes or a path). A file that does not parse is skipped, never guessed."""
    zf = zipfile.ZipFile(io.BytesIO(blob) if isinstance(blob, bytes) else blob)
    out = []
    total = 0
    for info in zf.infolist():
        name = info.filename.rsplit("/", 1)[-1]
        if not re.fullmatch(r"F\d{1,7}\.xml", name) or info.file_size > MAX_XML_BYTES:
            continue
        total += info.file_size
        if total > 400_000_000:  # a zip bomb: the real archive is about 130 MB unpacked
            raise ValueError("archive too large once unpacked")
        try:
            f = parse_fiche(zf.read(info), audience_hint)
        except (ET.ParseError, ValueError):
            continue
        if f:
            out.append(f)
    return out


# ---------------------------------------------------------------- the index file
# One zip: ``meta.json`` (the build's date, its sources and licence, and per fiche only what the search and the
# model's choice read: title, summary, audience, situations) and ``F1234.json`` per fiche (the card's content),
# read on demand. The whole Particuliers + Entreprendre set is a few thousand fiches: the server keeps the search
# part in memory (a few MB), never every fiche.


def _brief(f: dict) -> dict:
    return {"title": f["title"], "intro": f.get("intro", "")[:240], "audience": f.get("audience", ""),
            "folder": f.get("folder", ""), "theme": f.get("theme", ""), "kind": f.get("kind", ""),
            "situations": [s["title"] for s in f.get("situations") or [] if s.get("title")],
            "steps": [st.get("title", "") for st in (f.get("situations") or [{}])[0].get("steps") or []][:MAX_STEPS],
            "cerfa": [c.get("num", "") for c in f.get("cerfa") or [] if c.get("num")]}  # fmt: skip


def build(fiches: list[dict], sources: list[dict], built: str) -> dict:
    by: dict[str, dict] = {}
    for f in fiches:
        by.setdefault(f["id"], f)  # a fiche in both audiences: the first one (Particuliers) wins
    return {"format": FORMAT, "built": built, "sources": sources, "license": LICENSE, "count": len(by),
            "fiches": by}  # fmt: skip


def write(path: str | Path, index: dict) -> Path:
    """The zip above, written atomically (a reader never sees half a file)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=p.parent)  # two imports never share it
    tmp = Path(name)
    meta = {k: v for k, v in index.items() if k != "fiches"}
    meta["docs"] = {fid: _brief(f) for fid, f in index["fiches"].items()}

    def dump(o) -> str:
        return json.dumps(o, ensure_ascii=False, separators=(",", ":"))

    try:
        with os.fdopen(fd, "wb") as fh:
            with zipfile.ZipFile(fh, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
                zf.writestr("meta.json", dump(meta))
                for fid, f in index["fiches"].items():
                    zf.writestr(f"{fid}.json", dump(f))
            fh.flush()
            os.fsync(fh.fileno())  # on disk before it replaces the good index
        os.chmod(tmp, 0o644)
        os.replace(tmp, p)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return p


def default_path() -> Path | None:
    """Where the index is read: ``BIRD_DEMARCHES_INDEX``, else ``$BIRD_HOME/demarches/index.zip`` (Bird local, the
    secure mode), else the one packaged with the server (``birds/data/demarches/index.zip``, built at deploy)."""
    env = os.environ.get("BIRD_DEMARCHES_INDEX", "").strip()
    if env:
        return Path(env)
    home = Path(os.environ.get("BIRD_HOME") or Path.home() / ".bird") / "demarches" / "index.zip"
    if home.is_file():
        return home
    packaged = Path(__file__).resolve().parent.parent / "data" / "demarches" / "index.zip"
    return packaged if packaged.is_file() else None


# ---------------------------------------------------------------- search (BM25 over titles, summaries, situations)

STOP = set("""le la les l un une des du de d au aux et ou en dans sur pour par avec sans ce cet cette ces qui que quoi
quel quelle quels quelles est sont a ont ai as avez avons été être fait faire plus moins très comment pourquoi quand
où ou je j tu il elle on nous vous ils elles me m te t se s mon ma mes ton ta tes son sa ses notre nos votre vos leur
leurs y ne pas peut peux puis dois doit faut quoi si bien the a an of to in on for by with and or is are how what why
when where which who do does can i my demande demander obtenir droit droits demarche demarches procedure""".split())  # fmt: skip


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(text or "").lower()) if unicodedata.category(c) != "Mn")


def tokens(text: str) -> list[str]:
    """Content words as 6-letter prefixes (« paternité » and « paternel » stay apart, « démissionner » meets
    « démission »), stop words out."""
    out = []
    for w in re.findall(r"[a-z0-9]+", fold(text).replace("'", " ")):
        if w in STOP or (len(w) < 3 and not w.isdigit()):
            continue
        out.append(w[:6])
    return out


def _doc_text(d: dict) -> str:
    """What BM25 reads of a fiche (its ``docs`` entry): the title three times, the summary, its folder and theme, the
    situations' and sections' titles."""
    parts = [d["title"]] * 3 + [d.get("intro", ""), d.get("folder", ""), d.get("theme", "")]
    parts += list(d.get("situations") or []) + list(d.get("steps") or [])
    return " ".join(parts)


@dataclass
class Index:
    meta: dict
    path: str = ""
    _postings: dict = field(default_factory=dict, repr=False)
    _lens: dict = field(default_factory=dict, repr=False)
    _avg: float = 1.0
    _cache: dict = field(default_factory=dict, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)  # the server's threads share the cache

    def __post_init__(self):
        for fid, d in self.docs.items():
            toks = tokens(_doc_text(d))
            self._lens[fid] = len(toks) or 1
            for t, n in Counter(toks).items():
                self._postings.setdefault(t, {})[fid] = n
        self._avg = (sum(self._lens.values()) / len(self._lens)) if self._lens else 1.0

    @property
    def docs(self) -> dict:
        return self.meta.get("docs") or {}

    @property
    def built(self) -> str:
        return str(self.meta.get("built") or "")

    def brief(self, fid: str) -> dict | None:
        return self.docs.get(str(fid or "").strip().upper())

    def get(self, fid: str) -> dict | None:
        """A fiche's full content, read from the zip on demand (the last few kept in memory)."""
        fid = str(fid or "").strip().upper()
        if fid not in self.docs:
            return None
        with self._lock:
            got = self._cache.get(fid)
        if got is not None:
            return got
        try:
            with zipfile.ZipFile(self.path) as zf:
                got = json.loads(zf.read(f"{fid}.json").decode("utf-8"))
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            return None
        with self._lock:
            while len(self._cache) >= 32:
                self._cache.pop(next(iter(self._cache)))
            self._cache[fid] = got
        return got

    def df(self, token: str) -> int:
        """How many fiches hold this (folded, 6-letter) content word."""
        return len(self._postings.get(token) or ())

    def search(self, query: str, k: int = 6, k1: float = 1.2, b: float = 0.75) -> list[tuple[str, float]]:
        n = len(self.docs)
        scores: dict[str, float] = {}
        for t in dict.fromkeys(tokens(query)):
            post = self._postings.get(t)
            if not post:
                continue
            idf = math.log(1 + (n - len(post) + 0.5) / (len(post) + 0.5))
            for fid, f in post.items():
                scores[fid] = scores.get(fid, 0.0) + idf * f * (k1 + 1) / (
                    f + k1 * (1 - b + b * self._lens[fid] / self._avg))
        return sorted(scores.items(), key=lambda x: (-x[1], x[0]))[:k]


_LOADED: dict[str, tuple[float, Index]] = {}


def load(path: str | Path | None = None) -> Index | None:
    """The index at ``path`` (default ``default_path()``), cached until the file changes; None when there is none
    (the module is then not offered: production requires the import) or when it cannot be read."""
    p = Path(path) if path else default_path()
    if p is None or not p.is_file():
        return None
    key = str(p)
    mtime = p.stat().st_mtime
    got = _LOADED.get(key)
    if got and got[0] == mtime:
        return got[1]
    try:
        with zipfile.ZipFile(p) as zf:
            meta = json.loads(zf.read("meta.json").decode("utf-8"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None
    if not isinstance(meta, dict) or meta.get("format") != FORMAT or not isinstance(meta.get("docs"), dict):
        return None
    idx = Index(meta, key)
    _LOADED[key] = (mtime, idx)
    return idx


def ready() -> bool:
    return load() is not None


# ---------------------------------------------------------------- deadlines written in the text

_UNIT = r"(jours?\s+(?:ouvr[ée]s|ouvrables|calendaires|francs)|jours?|semaines?|mois|ans?|ann[ée]es?|heures?)"
DEADLINE = re.compile(
    r"\b(?:dans\s+(?:les|un\s+d[ée]lai\s+de)|sous|d'un\s+d[ée]lai\s+de|d[ée]lai\s+(?:de|d'au\s+moins|maximum\s+de)|"
    r"au\s+plus\s+tard|dans)\s+(?:les\s+)?(\d{1,3})\s+" + _UNIT + r"\b[^.;:]{0,90}",
    re.I,
)


def _unit(u: str) -> str:
    u = fold(u)
    if "ouvre" in u:
        return "workdays"
    if "ouvrable" in u:
        return "workable"
    if u.startswith("jour"):
        return "days"
    if u.startswith("semaine"):
        return "weeks"
    if u.startswith("mois"):
        return "months"
    if u.startswith("heure"):
        return "hours"
    return "years"


def _whole(text: str, cut: bool) -> str:
    """The delay's words, ending on a whole word: « … d'hospitalisation de l'enfant… », never « l'enfant o »; an
    opening bracket left open is closed off with the ellipsis."""
    t = clean(text, 140).rstrip(" ,")
    if cut and not t.endswith("…"):
        t = t.rsplit(" ", 1)[0].rstrip(" ,;:(") + "…"
    if t.count("(") > t.count(")") and not t.endswith("…"):
        t += "…"
    return t


# a delay that is not one to meet from now: it runs before an event (« 3 jours avant le 1er tour »), looks back
# (« dans les 12 mois précédant votre inscription ») or is a new period the fiche opens (« Un nouveau délai de 3 ans »)
_BACK = re.compile(r"^[\s,]*(?:\([^)]{0,60}\)\s*)?(?:qui\s+)?(?:avant|pr[ée]c[ée]d\w*|ant[ée]rieur\w*)\b", re.I)
_NEW = re.compile(r"\bnouveaux?\s+$|\bnouvelle\s+p[ée]riode\s+(?:de\s+)?$", re.I)
# the only delays a date is computed for: the fiche says they run from an act of the person or the answer they get
# (« 14 jours calendaires à partir de la date de la signature », « 2 mois à partir de la réception de la décision »)
_FROM_NOW = re.compile(r"^\s*(?:calendaires\s+)?(?:[àa]\s+(?:partir|compter)\s+de\s+(?:la\s+date\s+de\s+)?(?:la\s+|l'|votre\s+)?"
                       r"(?:r[ée]ception|signature|demande|d[ée]p[ôo]t|envoi|notification))\b", re.I)


def deadlines(steps: list[dict], limit: int = 3) -> list[dict]:
    """The delays the fiche writes (« dans les 15 jours qui suivent la naissance »), in its words: [{text, n, unit,
    step, from_now}]. Never a computed obligation: a sentence of the fiche, with its number and unit read from it.
    A delay that runs before an event, looks back or is a new period is left out; ``from_now`` is True only when
    the fiche says the delay runs from the person's own act or the answer they receive (the card may then date it,
    « si le délai court à partir d'aujourd'hui »); every other delay is quoted alone."""
    out: list[dict] = []
    for i, st in enumerate(steps):
        lines = list(st.get("lines") or []) + [ln for c in st.get("cases") or [] for ln in c.get("lines") or []]
        for ln in lines:
            x = ln.get("x", "")
            for m in DEADLINE.finditer(x):
                n = int(m.group(1))
                if not 1 <= n <= 400:
                    continue
                tail = x[m.end(2):]
                if _BACK.match(tail) or _NEW.search(x[max(0, m.start() - 20):m.start()]):
                    continue
                text = _whole(m.group(0), m.end() < len(x) and x[m.end()] not in ".;:")  # the 90 characters ran out
                if len(text) < 30:  # « dans les 3 mois » alone says nothing: the start of its sentence too
                    lead = re.split(r"[.;:!?]\s", x[:m.start()])[-1].strip()
                    if lead and len(lead) <= 70:
                        text = _whole(f"{lead} {text}", False)
                if any(d["text"] == text for d in out):
                    continue
                out.append({"text": text, "n": n, "unit": _unit(m.group(2)), "step": i + 1,
                            "from_now": bool(_FROM_NOW.match(tail))})  # fmt: skip
                if len(out) >= limit:
                    return out
    return out


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    m += 1
    last = [31, 29 if (y % 4 == 0 and (y % 100 or y % 400 == 0)) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return date(y, m, min(d.day, last))
