"""« l'entreprise total » (live, 07/12/2026): the register's first hit was a small namesake, and the whole turn was
built on its SIREN. The large company a one-word name most likely means is shown first; the namesake stays offered."""

from types import SimpleNamespace

import pytest

from birds.harness.tools import company


def _r(name, siren, cat, commune="PARIS"):
    return {"nom_complet": name, "siren": siren, "categorie_entreprise": cat,
            "siege": {"libelle_commune": commune}, "statut_diffusion": "O"}  # fmt: skip


TOTAL = [_r("TOTAL", "904765369", "PME", "BOULOGNE-BILLANCOURT"), _r("TOTAL NETTOYAGE", "111111118", "PME"),
         _r("TOTALENERGIES SE", "542051180", "GE", "COURBEVOIE")]  # fmt: skip


def _ctx():
    return SimpleNamespace(lang="fr", sources=[], step_info=None,
                           config=SimpleNamespace(company_url="https://example.invalid/search"))  # fmt: skip


@pytest.fixture
def register(monkeypatch):
    box = {"results": TOTAL}
    monkeypatch.setattr(company.geo, "get_json", lambda ctx, url, count=False: {"results": box["results"]})
    return box


def test_the_well_known_company_is_shown_and_the_namesake_stays_offered(register):
    ctx = _ctx()
    text = company.find_company({"name": "total"}, ctx)
    w = ctx.step_info["widget"]
    assert w["name"] == "TOTALENERGIES SE" and w["siren"] == "542051180"
    assert [c["siren"] for c in w["candidates"]] == ["542051180", "904765369"]
    assert "la plus connue est affichée" in text and "904 765 369" in text and "demande à l'utilisateur" not in text


def test_a_first_hit_that_is_large_or_a_longer_name_changes_nothing(register):
    assert company._well_known("total", [TOTAL[2], TOTAL[0]]) is None  # already the large one
    assert company._well_known("total nettoyage", TOTAL) is None  # several words: the person named it
    assert company._well_known("tot", TOTAL) is None  # too short to mean anyone
    brower = [_r("MARTIN", "222222226", "PME"), _r("MARTIN BROWER FRANCE", "333333334", "GE")]
    assert company._well_known("martin", brower) is None  # another company's first word, not its name
    register["results"] = brower
    ctx = _ctx()
    company.find_company({"name": "martin"}, ctx)
    assert ctx.step_info["widget"]["name"] == "MARTIN"


def test_a_siren_is_never_swapped(register):
    ctx = _ctx()
    company.find_company({"name": "904 765 369"}, ctx)
    assert ctx.step_info["widget"]["siren"] == "904765369"
