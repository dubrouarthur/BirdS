"""Misspelt names and citation tokens: the fixed set of the owner report of 04/12/2026, offline.

« Qui était george brassen ? » answered « Je n'ai rien trouvé de fiable sur « george brassen » [n]. … Précisez
l'entreprise, le domaine ou la ville concernée ». Three families, each case scored pass / fail:

- ``lookup``: ``lookup_entity`` on recorded-shape Wikipedia / Wikidata answers (tests/fixtures/entity/spelling.json):
  a near typo of a famous name gets the card, said corrected (« george brassen », « victor ugo », « einstien »,
  « marseil », « emanuel macron », « airbuss »); a look-alike that is not famous, a longer surname, a different word
  or context words that do not fit stay a « Vouliez-vous dire … ? » question (« Sophie Bernardi », « Luc Moreau »,
  « Anne Roux », « Thomas Durand », « george brassen, plombier à Lyon »); exact names and Wikipedia's own redirects
  are not « corrected »;
- ``tokens``: final answers holding a citation template's token (« [n] », « [ ] », « [source] »): none may reach the
  user; task lists, links, code and real marks are kept;
- ``clarify``: the question asked when nothing is found fits what was asked about (a singer of the past is never
  asked for « l'entreprise ou la ville »).

Run: ``.venv/bin/python scripts/spelling_eval.py`` (``--json`` for the counts only). Measured before / after in
docs/measures/spelling-citations-2026-12-04.md.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.harness import Config, Context  # noqa: E402
from birds.harness.guard import ToolError  # noqa: E402
from birds.harness.tools.opendata import OPENDATA_TOOLS  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "entity" / "spelling.json"


def world(lang: str) -> dict:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return {**data[lang], "ent": data["ent"]}


def recorded(w: dict):
    """The Wikipedia / Wikidata of the fixture, answering the URLs entity.py asks."""

    def rec(u: str):
        p = urlparse(u)
        q = {k: v[0] for k, v in parse_qs(p.query).items()}
        if "/page/summary/" in p.path:
            t = unquote(p.path.rsplit("/", 1)[-1]).replace("_", " ")
            r = w.get("summary", {}).get(t.lower())
            if r is None:
                raise ToolError("HTTP 404")
            return r
        if p.netloc.endswith("wikipedia.org") and q.get("list") == "search":
            return w.get("wpsearch", {}).get(q["srsearch"].lower(), {"query": {"search": []}})
        if p.netloc.endswith("wikipedia.org") and q.get("titles"):
            asked = q["titles"].split("|")
            if q.get("prop"):  # the Action API's twin of the summary: same answers as the REST one
                return {"query": {"pages": [{"missing": True}]}}
            known = w.get("titles", {})
            pages = [{"title": known[t]} if t in known else {"title": t, "missing": True} for t in asked]
            return {"query": {"pages": pages}}
        if q.get("action") == "wbsearchentities":
            return {"search": w.get("wd", {}).get(q["search"].lower(), [])}
        if q.get("action") == "wbgetentities":
            return {"entities": {i: w["ent"].get(i, {}) for i in q["ids"].split("|")}}
        return {}

    return rec


def look(case: dict) -> dict:
    ctx = Context(config=Config(workspace=ROOT, audit_file=None), http=None, lang=case["lang"],
                  request=case["request"])  # fmt: skip
    ctx.recorded = recorded(world(case["lang"]))
    ctx.search = object()
    text = OPENDATA_TOOLS["lookup_entity"]({"name": case["name"]}, ctx)
    info = ctx.step_info or {}
    w = info.get("widget") or {}
    return {"text": text, "found": info.get("found"), "title": w.get("title") or (info.get("suggest") or {}).get(
        "title", ""), "corrected": bool(w.get("corrected")), "suggest": bool(info.get("suggest"))}  # fmt: skip


def lookup_ok(case: dict) -> tuple[bool, str]:
    try:
        got = look(case)
    except Exception as e:  # noqa: BLE001 - a crash is a failed case
        return False, f"error {type(e).__name__}: {e}"
    if case["expect"] == "card":
        ok = got["found"] == 1 and got["title"] == case["title"] and got["corrected"] == case["corrected"]
        if ok and case["corrected"]:
            said = "orthographe corrigée" if case["lang"] == "fr" else "spelling corrected"
            ok = said in got["text"]
    else:
        ok = got["found"] == 0 and got["suggest"] and got["title"] == case["title"]
    return ok, f"found={got['found']} title={got['title']!r} corrected={got['corrected']}"


# ---------------------------------------------------------------- tokens

TOKENS = [  # (answer, what the user must see)
    ("Je n'ai rien trouvé de fiable sur « george brassen » [n]. Les résultats renvoient à d'autres personnes [n].",
     "Je n'ai rien trouvé de fiable sur « george brassen ». Les résultats renvoient à d'autres personnes."),
    ("Georges Brassens est un chanteur français [n].", "Georges Brassens est un chanteur français."),
    ("Il est né à Sète [ ].", "Il est né à Sète."),
    ("Selon la source [source], il a écrit 200 chansons.", "Selon la source, il a écrit 200 chansons."),
    ("Victor Hugo est né en 1802[k].", "Victor Hugo est né en 1802."),
    ("Un fait [?] et un autre [x].", "Un fait et un autre."),
    ("Voir la note [réf.].", "Voir la note."),
    ("Marseille compte 870 000 habitants [^n].", "Marseille compte 870 000 habitants."),
    # kept: a task list, a link, code, a real mark
    ("- [ ] relire\n- [x] envoyer", "- [ ] relire\n- [x] envoyer"),
    ("1. [ ] premier point", "1. [ ] premier point"),
    ("Voir [x](https://exemple.fr).", "Voir [x](https://exemple.fr)."),
    ("Le code `a[n] = 0` initialise.", "Le code `a[n] = 0` initialise."),
    ("```\nx[n] = y[n-1]\n```", "```\nx[n] = y[n-1]\n```"),
    ("Paris compte 2,1 millions d'habitants [1].", "Paris compte 2,1 millions d'habitants [1]."),
    ('{"summary": "Un texte.", "key_points": []}', '{"summary": "Un texte.", "key_points": []}'),
    ("La liste est vide : [].", "La liste est vide : []."),
]


def tokens_ok(answer: str, want: str) -> bool:
    try:
        from birds.web.citations import strip_placeholders
    except ImportError:  # before the fix: nothing took them out
        return answer == want
    return strip_placeholders(answer)[0] == want


# ---------------------------------------------------------------- clarify

CLARIFY = [  # (request, words that must be there, words that must not)
    ("Qui était george brassen ?", ["époque", "domaine"], ["entreprise", "ville"]),
    ("qui était Lucien Barbezat ?", ["époque"], ["entreprise"]),
    ("qui est Camille Lefébure ?", ["métier"], ["époque"]),
    ("who was george brassen?", ["era"], ["company", "town"]),
]


def clarify_ok(request: str, must: list[str], never: list[str]) -> bool:
    from birds.harness import person

    lang = "en" if request.startswith("who") else "fr"
    results = [{"title": "Brassens (homonymie)", "url": "https://x.test/1", "snippet": "autre"}]
    try:
        note = person.web_note("george brassen", results, "searxng", lang, request)
    except TypeError:  # before the fix: the note took no request
        note = person.web_note("george brassen", results, "searxng", lang)
    # the question itself: what follows « préciser » / « ask for » (the note's rules name a job and a company too)
    low = note.lower().replace("ask for", "préciser").split("préciser")[-1]
    return all(m in low for m in must) and not any(n in low for n in never) and "[n]" not in note


def main() -> int:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    out = {}
    fails = []
    yes = [c for c in data["cases"] if c["expect"] == "card" and c.get("corrected")]
    no = [c for c in data["cases"] if not (c["expect"] == "card" and c.get("corrected"))]
    for name, group in (("lookup_corrected", yes), ("lookup_kept", no)):
        n = 0
        for c in group:
            ok, why = lookup_ok(c)
            n += ok
            if not ok:
                fails.append(f"[{name}] {c['id']}: {why}")
        out[name] = [n, len(group)]
    t = sum(tokens_ok(a, w) for a, w in TOKENS)
    fails += [f"[tokens] {a!r}" for a, w in TOKENS if not tokens_ok(a, w)]
    out["tokens"] = [t, len(TOKENS)]
    c = sum(clarify_ok(*x) for x in CLARIFY)
    fails += [f"[clarify] {x[0]!r}" for x in CLARIFY if not clarify_ok(*x)]
    out["clarify"] = [c, len(CLARIFY)]
    total = [sum(v[0] for v in out.values()), sum(v[1] for v in out.values())]
    out["total"] = total
    if "--json" in sys.argv:
        print(json.dumps(out))
    else:
        for line in fails:
            print("  FAIL " + line)
        for k, (a, b) in out.items():
            print(f"{k}: {a}/{b}")
    return 0 if total[0] == total[1] else 1


if __name__ == "__main__":
    raise SystemExit(main())
