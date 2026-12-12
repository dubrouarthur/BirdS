"""Regenerates score_cases.json from birds/web/studio/cadrage.py (run after a change of ``score``; the JS mirror
cases-data.js must then give the same: tests/js/studio-cadrage.test.mjs).

    .venv/bin/python tests/data/studio_cases/make_score_cases.py
"""

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from birds.web.studio import cadrage as C  # noqa: E402
from birds.web.studio import cadrage_draft as D  # noqa: E402


def main() -> None:
    cases = []

    def add(name, raw):
        c = C.clean(raw, now=1_765_000_000)
        cases.append({"name": name, "cadrage": c, "score": C.score(c)})

    add("empty", {})
    for ex in D.examples()["examples"]:
        for lang in ("fr", "en"):
            add(f"{ex['key']}-{lang}", ex[lang]["cadrage"])
    t = copy.deepcopy(D.examples()["examples"][0]["fr"]["cadrage"])
    t["risques"]["ai_act"]["confirme_par_vous"] = True
    t["donnees"] = [d for d in t["donnees"] if d["disponible"] == "oui"]
    t["contraintes"]["delai"] = "2 semaines"
    add("tender-confirmed-ready", t)
    s = copy.deepcopy(t)
    s["donnees"].append({"nom": "Dossiers médicaux", "type": "document", "sensibilite": "sensible", "disponible": "oui"})
    add("sensitive-online", s)
    f = copy.deepcopy(t)
    f["risques"]["ai_act"] = {"niveau": "interdit", "categorie": "emotions_travail_ecole", "confirme_par_vous": True}
    add("prohibited", f)
    h = copy.deepcopy(t)
    h["risques"]["ai_act"] = {"niveau": "haut", "categorie": "emploi", "motif": "Tri de CV", "confirme_par_vous": True}
    h["risques"]["rgpd"] = {"donnees_personnelles": True, "base_legale": None, "minimisation": ""}
    h["donnees"].append({"nom": "CV", "type": "document", "sensibilite": "personnelle", "disponible": "a_obtenir"})
    add("high-risk-gdpr-open", h)
    k = copy.deepcopy(t)
    k["valeur"]["kpis"] = [{"nom": "Délai", "unite": "j", "actuel": 3, "cible": None, "mesure": ""},
                           {"nom": "Taux", "unite": "%", "actuel": 10, "cible": 5, "mesure": "relevé"},
                           {"nom": "Coût", "cible": 3, "mesure": "x"}]  # fmt: skip
    add("kpi-partial-round-half", k)
    out = {"_comment": "Readiness fixtures shared by tests/test_studio_cadrage.py and tests/js/studio-cadrage.test.mjs: "
           "the validated cadrage and the score computed by birds/web/studio/cadrage.py (cases-data.js gives the same). "
           "Regenerate with make_score_cases.py.", "cases": cases}  # fmt: skip
    (Path(__file__).parent / "score_cases.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
