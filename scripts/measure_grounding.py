"""Before / after measure of the grounding and citation checks (docs/measures/exchanges-grounding-citations-*.md).

Run on this checkout:            .venv/bin/python scripts/measure_grounding.py
Run on another tree (« before »): PYTHONPATH=<tree> .venv/bin/python scripts/measure_grounding.py --tree <tree>

No model, no network: the fixed sets of scripts/bench_exchange_grounding.py, the R27 citation cases below and the recorded
live answers of docs/measures/local-practical-2026-11-28.json. Works on a tree that predates the fixes (older
signatures are detected), so the same file measures both sides.
"""

from __future__ import annotations

import argparse
import inspect
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("--tree", default=str(HERE.parent))
tree = Path(ap.parse_args().tree).resolve()
sys.path.insert(0, str(HERE))
import bench_exchange_grounding as B  # noqa: E402  (it puts this checkout first on the path: the tree measured goes first)

sys.path.insert(0, str(tree))

from birds.harness import guard  # noqa: E402

assert Path(guard.__file__).resolve().is_relative_to(tree), guard.__file__
from birds.harness import plan as taskplan  # noqa: E402
from birds.harness.agent import unmade_claims  # noqa: E402
from birds.web import backends  # noqa: E402
from birds.web import citations as C  # noqa: E402


def pct(ok: int, n: int) -> str:
    return f"{ok}/{n} ({100 * ok / max(n, 1):.0f} %)"


# ---------------------------------------------------------------- 1. canvas claims
claims = backends.claims_unmade_change
new_api = "words" in inspect.signature(claims).parameters


def canvas(case) -> bool:
    answer, words, open_ = case
    run = SimpleNamespace(canvas=None, steps=[])
    return claims(answer, open_, run, words=words) if new_api else claims(answer, open_, run)


eaten = sum(canvas(c) for c in B.CANVAS_CLAIM_NO)
caught = sum(canvas(c) for c in B.CANVAS_CLAIM_YES)
print(f"canvas_claim: ordinary answers replaced {pct(eaten, len(B.CANVAS_CLAIM_NO))}; "
      f"false claims caught {pct(caught, len(B.CANVAS_CLAIM_YES))}")  # fmt: skip

# ---------------------------------------------------------------- 2. file claims
try:
    from birds.harness.agent import file_turn
except ImportError:  # before: no gate, every answer is checked
    def file_turn(request, attached, steps=()):
        return True
two = "lang" in inspect.signature(unmade_claims).parameters


def rewritten(answer, request, lang="fr"):
    if not file_turn(request, False):
        return False
    return (unmade_claims(answer, [], lang) if two else unmade_claims(answer, [])) != answer


eaten = sum(rewritten(a, r) for a, r in B.FILE_CLAIM_NO)
caught = sum(rewritten(a, r) for a, r in B.FILE_CLAIM_YES)
en_case = "I've updated style.css."
en_out = unmade_claims(en_case, [], "en") if two else unmade_claims(en_case, [])
print(f"file_claim: how-to answers rewritten {pct(eaten, len(B.FILE_CLAIM_NO))}; own claims caught "
      f"{pct(caught, len(B.FILE_CLAIM_YES))}; English replacement in English: {en_out.startswith('I did not')}")
passive_en = "In Django, settings.py is updated whenever you add an app to INSTALLED_APPS."
out = unmade_claims(passive_en, [], "en") if two else unmade_claims(passive_en, [])
print(f"  « {passive_en[:40]}… » -> {out[:60]!r}")

# ---------------------------------------------------------------- 6. a question about now: search item in the plan


def searched(q: str) -> bool:
    items = taskplan.extract(q, "en" if q.isascii() else "fr", q)
    if any(i.kind == "search" for i in items):
        return True
    return bool(getattr(taskplan, "asks_now", lambda _q: False)(q))


print(f"now (router off): searched {pct(sum(map(searched, B.NOW_YES)), len(B.NOW_YES))}; "
      f"false {pct(sum(map(searched, B.NOW_NO)), len(B.NOW_NO))}")  # fmt: skip
print(f"now (router on, needs_web=true): search item added "
      f"{'yes' if hasattr(taskplan, 'with_search') else 'no (needs_web unused)'}")

# ---------------------------------------------------------------- 3-5, 8. citations (R27 cases, the real tool messages)
PAGE_1 = ("URL: https://www.nasa.gov/artemis-ii\nTitle: Artemis II\n\nArtemis II est la première mission habitée du "
          "programme Artemis. Lancée le 1er avril 2026, elle a emmené quatre astronautes autour de la Lune pendant "
          "neuf jours à bord du vaisseau Orion, avant un amerrissage dans le Pacifique.")  # fmt: skip
PAGE_2 = ("URL: https://www.esa.int/orion\nTitle: Orion ESM\n\nLe module de service européen d'Orion fournit "
          "l'électricité, l'eau et la propulsion. Il pèse 13,5 tonnes et a été construit par Airbus à Brême.")
S2 = [{"n": 1, "url": "https://www.nasa.gov/artemis-ii", "title": "Artemis II"},
      {"n": 2, "url": "https://www.esa.int/orion", "title": "Orion ESM"}]  # fmt: skip
RES = [{"title": "Artemis", "url": "https://fr.wikipedia.org/wiki/Artemis", "snippet": "Programme."},
       {"title": "Artemis II", "url": "https://www.nasa.gov/artemis-ii", "snippet": "Mission habitée."},
       {"title": "Actu", "url": "https://actu.test/a", "snippet": "Une fusée."},
       {"title": "Orion ESM", "url": "https://www.esa.int/orion", "snippet": "Module de service."}]  # fmt: skip
SNIP = [{"title": "Ballon d'or 2026", "url": "https://sport.test/ballon-or",
         "snippet": "Le Ballon d'or 2026 a été remis à Lamine Yamal lundi soir au Théâtre du Châtelet."}]  # fmt: skip
A1 = "Artemis II a emmené quatre astronautes autour de la Lune pendant neuf jours à bord du vaisseau Orion."
A2 = "Le module de service européen pèse 13,5 tonnes et a été construit par Airbus à Brême."
# (answer, sources, pages read, search results, {sentence fragment: the source number it must carry})
CASES = [
    (f"{A1} {A2}", S2, [PAGE_1, PAGE_2], RES, {"Orion": 1, "Brême": 2}),  # unmarked, both pages read
    (f"{A1[:-1]} [2]. {A2[:-1]} [4].", S2, [PAGE_1, PAGE_2], RES, {"Orion": 1, "Brême": 2}),  # search positions
    (f"{A1[:-1]} [2]. {A2}", S2, [PAGE_1, PAGE_2], [], {"Orion": 1, "Brême": 2}),  # a wrong mark + an unmarked one
    (f"{A2[:-1]} [1].", S2, [PAGE_1, PAGE_2], [], {"Brême": 2}),  # wrong page
    ("Lamine Yamal a remporté le Ballon d'or 2026 au Théâtre du Châtelet [1].", [], [], SNIP, {"Châtelet": 1}),
    ("Le Ballon d'or 2026 a été remis à Lamine Yamal au Théâtre du Châtelet.", [], [], SNIP, {"Châtelet": 1}),
    (f"{A1[:-1]} [7].", S2, [PAGE_1, PAGE_2], [], {"Orion": 1}),  # a number that points nowhere
]


def run_case(answer, sources, pages, results):
    msgs = [{"role": "tool", "content": guard.wrap_untrusted(guard.defang(guard.redact(p)), "fr")} for p in pages]
    texts = C.source_texts(msgs, [], sources)
    if hasattr(C, "reconcile"):
        out, srcs, _ = C.reconcile(answer, sources, texts, results)
    else:
        out, _ = C.attribute(answer, sources, texts)
        srcs = sources
    return out, srcs


ok = 0
for answer, sources, pages, results, want in CASES:
    out, srcs = run_case(answer, sources, pages, results)
    known = {int(s["n"]) for s in srcs}
    marks = [int(x) for x in re.findall(r"\[(\d{1,2})\]", out)]
    good = all(re.search(re.escape(frag) + rf"[^.]*\[{n}\]", out) for frag, n in want.items())
    good = good and all(m in known for m in marks)
    ok += good
print(f"citations: answers whose every mark points to the page that holds it {pct(ok, len(CASES))}")

# ---------------------------------------------------------------- 7. the recorded live answers
rec = json.loads((HERE.parent / "docs/measures/local-practical-2026-11-28.json").read_text(encoding="utf-8"))
answers = [x.get("answer", "") for k in ("before12", "after12", "verify12") for x in rec[k]]
osm = [{"n": 1, "url": "https://www.openstreetmap.org/", "title": "OpenStreetMap"}]
strip = getattr(C, "strip_footer", lambda a, s: (a, 0))
shown = [strip(a, osm)[0] for a in answers]
footer = re.compile(r"(?im)^\s*\[\d+\]\s+\S|(?:^|\s)sources?\s*:\s*\[\d+\]")
tool = re.compile(r"l['’]outil|find_places")
print(f"recorded live answers ({len(answers)}): with a model-written reference line "
      f"{sum(bool(footer.search(a)) for a in shown)}; naming a tool {sum(bool(tool.search(a)) for a in shown)}")
