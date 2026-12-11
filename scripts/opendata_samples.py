"""Hand-written samples for fuel_prices and find_school, until their providers are recorded live.

  .venv/bin/python scripts/opendata_samples.py            # rewrites the files below

The session that wrote these two tools (2026-12-09) had no network route to data.economie.gouv.fr nor to the
schools' directory of data.education.gouv.fr. Nothing here is a recorded answer: the **shape** is the datasets'
published one (see the tools' docstrings), the **content** is made up and says so:

- stations at « avenue de l'Exemple », schools named « Exemple A », telephone numbers from the range reserved for
  fiction (03 53 01 xx xx), websites on example.org;
- every answer carries ``"bird_sample": true``: the cards then show « Exemple de démonstration : … fictifs » and the
  demo's sentence says it too (birds/web/opendata_demo.py). The real datasets never set that field.

Files written:
- birds/web/demo_data/fuel.json, schools.json: the scripted demo's « recordings » for Roubaix (URL -> answer);
- tests/fixtures/fuel_gazole_sample.json, annuaire_counts_sample.json, annuaire_colleges_sample.json: the same
  answers for the unit tests, labelled ``bird_fixture_note``.

Replace them with real recordings as soon as the hosts are reachable:
  scripts/opendata_live.py --record birds/web/demo_data/fuel.json     (cases « Prix des carburants »)
  scripts/opendata_live.py --record birds/web/demo_data/schools.json  (cases « Annuaire de l'éducation »)
"""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.harness import Config, Context  # noqa: E402
from birds.harness.tools.opendata import fuel as F  # noqa: E402
from birds.harness.tools.opendata import schools as S  # noqa: E402
from birds.web import demo_widgets  # noqa: E402

RECORDED = date(2026, 12, 9)  # the « today » of the samples (birds/web/demo_widgets.py FUEL_RECORDED)
NOTE = "hand-written sample in the dataset's published shape (scripts/opendata_samples.py), not a recorded answer"

# (id, adresse, ville, cp, north km, east km, 24 h pump, {fuel: (price, days before RECORDED)})
STATIONS = [
    (99000001, "1 avenue de l'Exemple", "Roubaix", "59100", 0.6, 0.4, "Oui",
     {"gazole": (1.629, 0), "e10": (1.699, 0), "sp98": (1.789, 0), "e85": (0.829, 1)}),
    (99000002, "2 avenue de l'Exemple", "Roubaix", "59100", -1.1, 0.9, "Non",
     {"gazole": (1.645, 1), "e10": (1.689, 1), "sp95": (1.729, 1), "sp98": (1.799, 1)}),
    (99000003, "3 avenue de l'Exemple", "TOURCOING", "59200", 3.8, 0.2, "Oui",
     {"gazole": (1.652, 0), "e10": (1.712, 0), "sp98": (1.809, 2), "e85": (0.845, 0), "gplc": (0.989, 2)}),
    (99000004, "4 avenue de l'Exemple", "Wattrelos", "59150", 1.9, 3.1, "Non",
     {"gazole": (1.659, 7), "e10": (1.705, 7), "sp98": (1.795, 7)}),
    (99000005, "5 avenue de l'Exemple", "Croix", "59170", -2.2, -1.6, "Oui",
     {"gazole": (1.668, 2), "e10": (1.719, 2), "sp95": (1.749, 2), "sp98": (1.819, 2)}),
    (99000006, "6 avenue de l'Exemple", "Hem", "59510", -3.4, 2.5, "Non",
     {"gazole": (1.689, 1), "e10": (1.735, 1), "sp98": (1.835, 1), "e85": (0.859, 3)}),
    (99000007, "7 avenue de l'Exemple", "Lys-lez-Lannoy", "59390", -1.7, 4.0, "Non",
     {"gazole": (1.599, 55), "e10": (1.659, 55)}),  # stopped declaring: counted, never ranked
]  # fmt: skip

# (uai, name, type, nature, sector, contract, adresse, phone, web, pupils, maternelle, elementaire, onisep)
SCHOOLS = [
    ("DEMO001A", "Collège Exemple A", "Collège", "COLLEGE", "Public", None, "1 rue de l'Exemple", "0353010001",
     "https://www.example.org/college-a", 520, 0, 0, None),
    ("DEMO002B", "Collège Exemple B", "Collège", "COLLEGE", "Public", None, "2 rue de l'Exemple", "0353010002", None, 610, 0, 0, None),
    ("DEMO003C", "Collège Exemple C", "Collège", "COLLEGE", "Public", None, "3 rue de l'Exemple", "0353010003", None, 455, 0, 0, None),
    ("DEMO004D", "Collège Exemple D", "Collège", "COLLEGE", "Privé", "CONTRAT D'ASSOCIATION TOUTES CLASSES", "4 rue de l'Exemple",
     "0353010004", "https://www.example.org/college-d", 380, 0, 0, None),
    ("DEMO005E", "Collège Exemple E", "Collège", "COLLEGE", "Privé", "CONTRAT D'ASSOCIATION TOUTES CLASSES", "5 rue de l'Exemple",
     None, None, None, 0, 0, None),
    ("DEMO006F", "Lycée Exemple F", "Lycée", "LYCEE D ENSEIGNEMENT GENERAL ET TECHNOLOGIQUE", "Public", None,
     "6 rue de l'Exemple", "0353010006", "https://www.example.org/lycee-f", 1240, 0, 0, None),
    ("DEMO007G", "Lycée professionnel Exemple G", "Lycée", "LYCEE PROFESSIONNEL", "Public", None, "7 rue de l'Exemple",
     "0353010007", None, 430, 0, 0, None),
    ("DEMO008H", "Lycée Exemple H", "Lycée", "LYCEE D ENSEIGNEMENT GENERAL ET TECHNOLOGIQUE", "Privé",
     "CONTRAT D'ASSOCIATION TOUTES CLASSES", "8 rue de l'Exemple", "0353010008", None, 690, 0, 0, None),
    ("DEMO009J", "Lycée professionnel Exemple J", "Lycée", "LYCEE PROFESSIONNEL", "Privé",
     "CONTRAT D'ASSOCIATION TOUTES CLASSES", "9 rue de l'Exemple", None, None, None, 0, 0, None),
    *[(f"DEMO01{i}K", f"Ecole maternelle Exemple {c}", "Ecole", "ECOLE MATERNELLE", "Public", None, f"{10 + i} rue de l'Exemple",
       f"03530100{10 + i}", None, 90 + 12 * i, 1, 0, None) for i, c in enumerate("KLMN")],
    *[(f"DEMO02{i}P", f"Ecole élémentaire Exemple {c}", "Ecole", "ECOLE DE NIVEAU ELEMENTAIRE", "Public", None,
       f"{20 + i} rue de l'Exemple", f"03530100{20 + i}", None, 180 + 15 * i, 0, 1, None) for i, c in enumerate("PQRST")],
    *[(f"DEMO03{i}U", f"Ecole primaire privée Exemple {c}", "Ecole", "ECOLE DE NIVEAU ELEMENTAIRE", "Privé",
       "CONTRAT D'ASSOCIATION TOUTES CLASSES", f"{30 + i} rue de l'Exemple", None, None, 150 + 20 * i, 1, 1, None) for i, c in enumerate("UVW")],
    ("DEMO040X", "Centre d'information et d'orientation Exemple X", "Information et orientation",
     "CENTRE D INFORMATION ET D ORIENTATION", "Public", None, "40 rue de l'Exemple", "0353010040", None, None, 0, 0, None),
]  # fmt: skip


def _ctx():
    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang="fr")
    ctx.recorded = demo_widgets.recorded  # Roubaix on geo.api.gouv.fr: the demo's real recording
    return ctx


def fuel_answer(place: dict, key: str, radius: int, note: dict) -> dict:
    rows = []
    for sid, adr, ville, cp, north, east, auto, prices in STATIONS:
        if key not in prices:
            continue
        lat, lon = place["lat"] + north / 111.2, place["lon"] + east / 70.0
        if F.km((place["lat"], place["lon"]), (lat, lon)) > radius:
            continue
        price, days = prices[key]
        rows.append({"id": sid, "adresse": adr, "ville": ville, "cp": cp, "geom": {"lon": round(lon, 5), "lat": round(lat, 5)},
                     "latitude": str(round(lat * 100000)), "longitude": str(round(lon * 100000)), f"{key}_prix": price,
                     f"{key}_maj": f"{RECORDED - timedelta(days=days)}T08:{10 + sid % 40:02d}:00+00:00",
                     "horaires_automate_24_24": auto})  # fmt: skip
    rows.sort(key=lambda r: r[f"{key}_prix"])
    return {**note, "total_count": len(rows), "results": rows}


def school_row(s) -> dict:
    uai, name, typ, nature, sector, contract, adr, phone, web, pupils, mat, elem, onisep = s
    return {"identifiant_de_l_etablissement": uai, "nom_etablissement": name, "type_etablissement": typ,
            "libelle_nature": nature, "statut_public_prive": sector, "type_contrat_prive": contract, "adresse_1": adr,
            "code_postal": "59100", "nom_commune": "Roubaix", "telephone": phone, "web": web, "nombre_d_eleves": pupils,
            "etat": "OUVERT", "fiche_onisep": onisep}  # fmt: skip


def counts_answer(note: dict) -> dict:
    n: dict[tuple, int] = {}
    for s in SCHOOLS:
        n[(s[2], s[4])] = n.get((s[2], s[4]), 0) + 1
    return {**note, "total_count": len(n),
            "results": [{"type_etablissement": t, "statut_public_prive": sec, "n": c} for (t, sec), c in sorted(n.items())]}  # fmt: skip


def list_answer(kind: str, sector: str, note: dict) -> dict:
    bucket, flag = S.KINDS[kind] if kind else ("", "")
    rows = [s for s in SCHOOLS
            if (not kind or S._bucket(s[2]) == bucket) and (not flag or s[10 if flag == "ecole_maternelle" else 11])
            and (not sector or S._sector(s[4]) == sector)]  # fmt: skip
    rows.sort(key=lambda s: s[1])
    return {**note, "total_count": len(rows), "results": [school_row(s) for s in rows[: S.LIMIT]]}


def main() -> None:
    ctx = _ctx()
    sample = {"bird_sample": True, "bird_note": NOTE}
    fixture = {"bird_fixture_note": NOTE}
    town = F.locate(ctx, "Roubaix")
    fuel = {F.query_url(town, key, F.RADIUS_KM): fuel_answer(town, key, F.RADIUS_KM, sample) for key in F.FUELS}
    place = S.locate(ctx, "Roubaix")
    counts = S.tally(counts_answer(sample))
    schools = {S.counts_url(place): counts_answer(sample)}
    for kind in ("", *S.KINDS):
        for sector in ("", "public", "prive"):
            u = S.list_url(place, counts, kind, sector)
            if u:
                schools[u] = list_answer(kind, sector, sample)
    out = {
        ROOT / "birds/web/demo_data/fuel.json": fuel,
        ROOT / "birds/web/demo_data/schools.json": schools,
        ROOT / "tests/fixtures/fuel_gazole_sample.json": fuel_answer(town, "gazole", F.RADIUS_KM, fixture),
        ROOT / "tests/fixtures/annuaire_counts_sample.json": counts_answer(fixture),
        ROOT / "tests/fixtures/annuaire_colleges_sample.json": list_answer("college", "", fixture),
    }
    for path, data in out.items():
        path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=0) + "\n", encoding="utf-8")
        print(f"{path.relative_to(ROOT)}: {len(data)} keys")


if __name__ == "__main__":
    main()
