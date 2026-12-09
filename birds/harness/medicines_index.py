"""The French public medicines database (« Base de données publique des médicaments », BDPM: ANSM, HAS, UNCAM) read
from its own downloadable files into a compact local index. No network here: the index is built server side by
``scripts/medicines_import.py`` and only read at question time, so a medicine's name never leaves Bird (a health
question is nobody else's business), and the module also works in Bird local and, once imported, in the secure mode.

The source (verified on 2026-12-09, base-donnees-publique.medicaments.gouv.fr/telechargement): tab-separated text
files without header, one per subject, joined by the CIS code (« Code Identifiant de Spécialité »); there is **no
JSON API** (``/api`` answers 404). The files do not share one encoding (``CIS_CIP_bdpm.txt`` and the important
information are UTF-8, the others Windows-1252): each is decoded on its own.

- ``CIS_bdpm.txt``: the specialities (name, form, routes, marketing authorisation, marketed or not, holder…);
- ``CIS_CIP_bdpm.txt``: the packs (CIP codes, marketing declaration, reimbursement rate, price, dispensing fee);
- ``CIS_COMPO_bdpm.txt``: the active substances and their dose; ``CIS_CPD_bdpm.txt``: prescription conditions;
- ``CIS_GENER_bdpm.txt``: the generic groups; ``CIS_HAS_SMR_bdpm.txt`` / ``CIS_HAS_ASMR_bdpm.txt``: the HAS
  opinions (with ``HAS_LiensPageCT_bdpm.txt`` for the link to each full opinion);
- ``CIS_InfoImportantes.txt``: the ANSM's safety information (a link and its dates);
- ``CIS_CIP_Dispo_Spec.txt``: supply tensions and shortages; ``CIS_MITM.txt``: major therapeutic interest (ATC code).

Licence: « Licence Ouverte » with the page's own conditions: the data are not altered nor their meaning distorted, the
source (« base de données publique des médicaments ») and **the date of its last update** are shown, and nothing
suggests that the ANSM, the HAS or the UNCAM endorse the reuse. So every text of the card is the source's own
(a long HAS opinion is cut with « … » and linked in full, never rewritten), and the card shows both dates.

Pure functions except ``load`` (reads one file) and ``write``.
"""

from __future__ import annotations

import html
import json
import os
import re
import tempfile
import unicodedata
import zipfile
from datetime import date
from pathlib import Path

FORMAT = 1  # the index file's own version: a reader refuses another
SITE = "https://base-donnees-publique.medicaments.gouv.fr"
DOWNLOAD_PAGE = f"{SITE}/telechargement"
LICENSE = {"label": "Licence Ouverte", "url": f"{SITE}/telechargement"}
SOURCE_LABEL = "Base de données publique des médicaments (ANSM, HAS, UNCAM)"
# name in the index → (path on the site, columns expected, required)
FILES: dict[str, tuple[str, int, bool]] = {
    "cis": ("/download/file/CIS_bdpm.txt", 12, True),
    "cip": ("/download/file/CIS_CIP_bdpm.txt", 13, True),
    "compo": ("/download/file/CIS_COMPO_bdpm.txt", 8, True),
    "cpd": ("/download/file/CIS_CPD_bdpm.txt", 2, False),
    "gener": ("/download/file/CIS_GENER_bdpm.txt", 5, False),
    "smr": ("/download/file/CIS_HAS_SMR_bdpm.txt", 6, False),
    "asmr": ("/download/file/CIS_HAS_ASMR_bdpm.txt", 6, False),
    "ct": ("/download/file/HAS_LiensPageCT_bdpm.txt", 2, False),
    "info": ("/download/CIS_InfoImportantes.txt", 4, False),
    "dispo": ("/download/file/CIS_CIP_Dispo_Spec.txt", 8, False),
    "mitm": ("/download/file/CIS_MITM.txt", 7, False),
}
GENERIC_TYPES = {"0": "princeps", "1": "generic", "2": "generic_dose", "4": "generic_sub"}
LINK_HOSTS = ("ansm.sante.fr", "www.has-sante.fr", "has-sante.fr", "www.ema.europa.eu",
              "base-donnees-publique.medicaments.gouv.fr", "sante.gouv.fr")  # fmt: skip
MAX_OPINION = 700  # one HAS opinion on the card; the full text is one link away
MAX_OPINIONS = 2  # the newest of each kind
MAX_PACKS = 12
MAX_INFO = 6
STALE_DAYS = 45  # the base is updated monthly: an older import is said on the card

_WS = re.compile(r"\s+")
_CIS = re.compile(r"\d{8}")


def decode(blob: bytes) -> str:
    """One file's text: UTF-8 when it is valid UTF-8, else Windows-1252 (the site serves both)."""
    try:
        return blob.decode("utf-8")
    except UnicodeDecodeError:
        return blob.decode("cp1252", errors="replace")


def rows(blob: bytes, width: int) -> list[list[str]]:
    """The file's lines as cells; a line with fewer cells than ``width`` is not this file's (dropped)."""
    out = []
    for line in decode(blob).replace("\r\n", "\n").split("\n"):
        cells = [c.strip() for c in line.split("\t")]
        if len(cells) >= width and cells[0]:
            out.append(cells)
    return out


def clean(text, n: int = 300) -> str:
    """One line of plain text (the source's markup and line breaks are not text), cut with « … » beyond ``n``."""
    t = html.unescape(re.sub(r"<br\s*/?>", " ", str(text or ""), flags=re.I))
    t = _WS.sub(" ", re.sub(r"<[^>]{0,300}>", "", t)).strip()
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def _iso(d: str) -> str:
    """« 09/07/2002 », « 20150401 » or « 2025-02-19 » as an ISO day; '' when it is none of them."""
    d = (d or "").strip()
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", d)
    if m:
        d = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    elif re.fullmatch(r"\d{8}", d):
        d = f"{d[:4]}-{d[4:6]}-{d[6:]}"
    try:
        return date.fromisoformat(d).isoformat()
    except ValueError:
        return ""


def _link(u: str) -> str:
    u = (u or "").strip()
    u = "https://" + u[7:] if u.startswith("http://") else u
    m = re.match(r"https://([\w.-]+)(?:/|$)", u)
    ok = m and m.group(1).lower() in LINK_HOSTS and len(u) <= 400 and not re.search(r"[\s<>\"'`\\]", u)
    return u if ok else ""


def _rate(s: str) -> str:
    """« 65% », « 65 % » → « 65 % »; several rates stay several (« 30 % ; 65 % »)."""
    got = [f"{int(x)} %" for x in re.findall(r"(\d{1,3})\s*%", s or "")]
    return " ; ".join(dict.fromkeys(got))


def _price(s: str) -> str:
    """« 2,18 », « 1 234,56 » or « 1,234,56 » as « 1234,56 » (the source's figure, its separators made plain)."""
    s = (s or "").replace(" ", "").replace(" ", "")
    m = re.fullmatch(r"(\d{1,3}(?:,\d{3})*|\d+),(\d{2})", s)
    return f"{m.group(1).replace(',', '')},{m.group(2)}" if m else ""


def page_url(cis: str) -> str:
    return f"{SITE}/medicament/{cis}/extrait"


def build(files: dict[str, bytes], built: str, updated: str = "") -> dict:
    """The index from the site's files (``FILES`` names → bytes). ``updated``: the base's own « date de mise à jour »
    as the download page states it (ISO), shown on every card as the licence asks."""
    meds: dict[str, dict] = {}
    for r in rows(files.get("cis", b""), FILES["cis"][1]):
        cis = r[0]
        if not _CIS.fullmatch(cis) or not r[1]:
            continue
        meds[cis] = {
            "cis": cis, "name": clean(r[1], 200), "form": clean(r[2], 120),
            "routes": [clean(x, 60) for x in r[3].split(";") if x.strip()][:6],
            "amm": {"status": clean(r[4], 60), "procedure": clean(r[5], 60), "date": _iso(r[7]), "eu": clean(r[9], 40)},
            "marketed": clean(r[6], 40), "flag": clean(r[8], 40),
            "holders": [clean(x, 80) for x in r[10].split(";") if x.strip()][:4], "watch": r[11].strip().lower() == "oui",
            "substances": [], "packs": [], "rx": [], "generic": None, "smr": [], "asmr": [], "info": [], "supply": [],
            "atc": "",
        }  # fmt: skip
    for r in rows(files.get("compo", b""), FILES["compo"][1]):
        m = meds.get(r[0])
        if m is not None and r[3]:
            m["substances"].append({"name": clean(r[3], 120), "dose": clean(r[4], 60), "per": clean(r[5], 60),
                                    "part": "FT" if r[6] == "FT" else "SA", "link": r[7][:4], "of": clean(r[1], 60)})  # fmt: skip
    for r in rows(files.get("cip", b""), FILES["cip"][1]):
        m = meds.get(r[0])
        if m is not None and len(m["packs"]) < MAX_PACKS:
            m["packs"].append({"cip13": r[6] if re.fullmatch(r"\d{13}", r[6]) else "", "label": clean(r[2], 200),
                               "status": clean(r[3], 60), "state": clean(r[4], 90), "date": _iso(r[5]),
                               "agreed": clean(r[7], 10).lower(), "rate": _rate(r[8]), "price": _price(r[10]),
                               "base": _price(r[9]), "fee": _price(r[11]), "note": clean(r[12], 320)})  # fmt: skip
    for r in rows(files.get("cpd", b""), FILES["cpd"][1]):
        m = meds.get(r[0])
        if m is not None and r[1] and len(m["rx"]) < 8:
            m["rx"].append(clean(r[1], 160))
    groups: dict[str, int] = {}
    for r in rows(files.get("gener", b""), FILES["gener"][1]):
        groups[r[0]] = groups.get(r[0], 0) + 1
        m = meds.get(r[2])
        if m is not None and m["generic"] is None:
            m["generic"] = {"id": r[0][:8], "label": clean(r[1], 240), "type": GENERIC_TYPES.get(r[3], "")}
    for m in meds.values():
        if m["generic"]:
            m["generic"]["size"] = groups.get(m["generic"]["id"], 0)
    links = {r[0]: _link(r[1]) for r in rows(files.get("ct", b""), FILES["ct"][1])}
    for kind in ("smr", "asmr"):
        for r in rows(files.get(kind, b""), FILES[kind][1]):
            m = meds.get(r[0])
            if m is not None and _iso(r[3]):
                m[kind].append({"date": _iso(r[3]), "value": clean(r[4], 60), "reason": clean(r[2], 80),
                                "text": clean(r[5], MAX_OPINION), "url": links.get(r[1], "")})  # fmt: skip
    for r in rows(files.get("info", b""), FILES["info"][1]):
        m = meds.get(r[0])
        a = re.search(r"href\s*=\s*['\"]([^'\"]+)['\"][^>]*>(.*?)</a>", r[3], re.S | re.I)
        if m is not None and a and _link(html.unescape(a.group(1))) and _iso(r[1]):
            m["info"].append({"from": _iso(r[1]), "to": _iso(r[2]), "title": clean(a.group(2), 220),
                              "url": _link(html.unescape(a.group(1)))})  # fmt: skip
    for r in rows(files.get("dispo", b""), FILES["dispo"][1]):
        m = meds.get(r[0])
        if m is not None and r[3] and len(m["supply"]) < 4:
            m["supply"].append({"code": r[2][:1], "status": clean(r[3], 60), "since": _iso(r[4]), "updated": _iso(r[5]),
                                "back": _iso(r[6]), "url": _link(r[7]), "cip13": r[1] if re.fullmatch(r"\d{13}", r[1]) else ""})  # fmt: skip
    for r in rows(files.get("mitm", b""), FILES["mitm"][1]):
        m = meds.get(r[0])
        if m is not None and re.fullmatch(r"[A-Z]\d{2}[A-Z]{0,2}\d{0,2}", r[1]):
            m["atc"] = r[1]
    for m in meds.values():
        for kind in ("smr", "asmr"):
            m[kind] = sorted(m[kind], key=lambda x: x["date"], reverse=True)[:MAX_OPINIONS]
        m["info"] = sorted(m["info"], key=lambda x: x["from"], reverse=True)[:MAX_INFO]
    return {"format": FORMAT, "built": built, "updated": updated, "license": LICENSE, "count": len(meds), "meds": meds}


def _brief(m: dict) -> list:
    """What the search reads of a speciality: its name, its active substances, marketed, authorised."""
    subs = list(dict.fromkeys(s["name"] for s in m["substances"] if s["part"] == "SA")) or list(
        dict.fromkeys(s["name"] for s in m["substances"]))  # fmt: skip
    return [m["name"], " + ".join(subs[:6]), int(fold(m["marketed"]) == "commercialisee"),
            int(fold(m["amm"]["status"]) == "autorisation active")]  # fmt: skip


def write(path: str | Path, index: dict) -> Path:
    """One zip, written atomically: ``meta.json`` (what the search reads) and one small JSON per speciality."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=p.parent)
    tmp = Path(name)
    meta = {k: v for k, v in index.items() if k != "meds"}
    meta["docs"] = {cis: _brief(m) for cis, m in index["meds"].items()}
    meta["cip"] = {pk["cip13"]: cis for cis, m in index["meds"].items() for pk in m["packs"] if pk["cip13"]}

    def dump(o) -> str:
        return json.dumps(o, ensure_ascii=False, separators=(",", ":"))

    try:
        with os.fdopen(fd, "wb") as fh:
            with zipfile.ZipFile(fh, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
                zf.writestr("meta.json", dump(meta))
                for cis, m in index["meds"].items():
                    zf.writestr(f"{cis}.json", dump(m))
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, p)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return p


def default_path() -> Path | None:
    """Where the index is read: ``BIRD_MEDICINES_INDEX``, else ``$BIRD_HOME/medicines/index.zip`` (Bird local, the
    secure mode), else the one packaged with the server (``birds/data/medicines/index.zip``, built at deploy)."""
    env = os.environ.get("BIRD_MEDICINES_INDEX", "").strip()
    if env:
        return Path(env)
    home = Path(os.environ.get("BIRD_HOME") or Path.home() / ".bird") / "medicines" / "index.zip"
    if home.is_file():
        return home
    packaged = Path(__file__).resolve().parent.parent / "data" / "medicines" / "index.zip"
    return packaged if packaged.is_file() else None


# the recording the scripted demo and the tests read (real rows of 2026-12-09, a few dozen specialities): never the
# index of a real deployment
DEMO_PATH = Path(__file__).resolve().parent.parent / "web" / "demo_data" / "medicines.zip"

# ---------------------------------------------------------------- search (exact words of a name or of a substance)

# words that say nothing of which medicine: units, articles, the forms' small words
STOP = set("mg g ml l ui u pour cent le la les l un une des du de d au aux et ou en a the of for and medicament "
           "medicaments medicine medication drug fiche notice".split())  # fmt: skip


def fold(text: str) -> str:
    t = unicodedata.normalize("NFD", str(text or "").lower().replace("œ", "oe").replace("æ", "ae"))
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def tokens(text: str) -> list[str]:
    """Folded words and numbers (« 2,4 » and « 2.4 » are one number; « 1 000 » stays two words as the names write
    « 1000 »); the stop words are left out."""
    out = []
    # « L.P. » and « LP » are one word (the names write « SKENAN L.P. 10 mg »)
    for t in re.findall(r"\d+(?:[.,]\d+)?|[a-z]+", re.sub(r"\b([a-z])\.([a-z])\.", r"\1\2", fold(text))):
        t = t.replace(",", ".")
        if t not in STOP:
            out.append(t)
    return out


def natural(name: str) -> list:
    """Sort key: « DOLIPRANE 500 mg » before « DOLIPRANE 1000 mg »."""
    return [(0, float(x.replace(",", ".")), "") if x[0].isdigit() else (1, 0.0, x)
            for x in re.findall(r"\d+(?:[.,]\d+)?|\D+", fold(name))]  # fmt: skip


class Index:
    def __init__(self, meta: dict, path: str):
        self.meta, self.path = meta, path
        self.docs: dict[str, list] = meta["docs"]
        self.cip: dict[str, str] = meta.get("cip") or {}
        self._names = {cis: tokens(d[0]) for cis, d in self.docs.items()}
        self._subs = {cis: set(tokens(d[1])) for cis, d in self.docs.items()}

    @property
    def built(self) -> str:
        return str(self.meta.get("built") or "")

    @property
    def updated(self) -> str:
        return str(self.meta.get("updated") or "")

    def get(self, cis: str) -> dict | None:
        if cis not in self.docs:
            return None
        try:
            with zipfile.ZipFile(self.path) as zf:
                m = json.loads(zf.read(f"{cis}.json").decode("utf-8"))
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            return None
        return m if isinstance(m, dict) and m.get("cis") == cis else None

    def search(self, query: str) -> tuple[list[str], str]:
        """(CIS codes, how they were found): ``code`` (a CIS or CIP typed), ``exact`` (the whole name), ``name``
        (every word of the query is in the name), ``substance`` (some also match by their active substances: every
        word is a word of the name or of the substances). Named ones first; marketed and authorised first, then by name. No fuzzy match: a near name is not
        the medicine."""
        digits = re.sub(r"[\s.]", "", query or "")
        if re.fullmatch(r"\d{8}", digits) and digits in self.docs:
            return [digits], "code"
        if re.fullmatch(r"\d{13}", digits) and digits in self.cip:
            return [self.cip[digits]], "code"
        q = tokens(query)
        if not q or not any(t.isalpha() and len(t) >= 3 for t in q):
            return [], ""
        exact = [cis for cis, n in self._names.items() if n == q]
        if exact:
            return self._ranked(exact), "exact"
        want = set(q)
        by_name = [cis for cis, n in self._names.items() if want <= set(n)]
        seen = set(by_name)
        # « paracétamol »: the specialities named after it, then those that hold it (« DOLIPRANE »)
        by_sub = [cis for cis, n in self._names.items()
                  if cis not in seen and want & self._subs[cis] and want <= (set(n) | self._subs[cis])]  # fmt: skip
        hits = self._ranked(by_name) + self._ranked(by_sub)
        return hits, "substance" if by_sub else "name" if by_name else ""

    def _ranked(self, hits: list[str]) -> list[str]:
        return sorted(hits, key=lambda c: (-self.docs[c][2], -self.docs[c][3], natural(self.docs[c][0]), c))


_LOADED: dict[str, tuple[float, Index]] = {}


def load(path: str | Path | None = None) -> Index | None:
    """The index at ``path`` (default ``default_path()``), cached until the file changes; None when there is none
    (the module is then not offered) or when it cannot be read."""
    p = Path(path) if path else default_path()
    if p is None or not p.is_file():
        return None
    key, mtime = str(p), p.stat().st_mtime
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
