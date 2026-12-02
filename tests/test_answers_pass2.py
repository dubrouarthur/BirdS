"""Answers and resilience of web search, pass 2 (02/12/2026, docs/measures/web-search-pass2-2026-12-02.md):
citations the harness stands behind, the memo's numbering, source cards' dates, calm failures in the steps."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from birds.harness import guard
from birds.harness.agent import Step, _calm_failure
from birds.harness.guard import ToolError
from birds.harness.history import memo, memo_sources
from birds.harness.tools import web
from birds.web import citations as C
from birds.web.widgets import build_widgets, enrich_sources

P1 = ("URL: https://insee.test/ipc\nTitle: Indice des prix novembre 2026\nDate: 2026-11-28\n\nEn novembre 2026, les prix "
      "à la consommation augmentent de 1,4 % sur un an selon l'estimation provisoire de l'Insee, après 1,2 % en octobre.")
P2 = ("URL: https://eurostat.test/hicp\nTitle: Euro area annual inflation\nDate: 2026-12-01\n\nL'inflation annuelle "
      "harmonisée de la France est estimée à 1,7 % en novembre 2026 par Eurostat, selon l'estimation rapide publiée.")
SRC = [{"n": 1, "url": "https://insee.test/ipc", "title": "Insee"}, {"n": 2, "url": "https://eurostat.test/hicp",
                                                                      "title": "Eurostat"}]  # fmt: skip


def _texts(*pages):
    return C.source_texts([{"role": "tool", "content": guard.wrap_untrusted(p, "fr")} for p in pages], [], SRC)


@pytest.mark.parametrize("answer", [
    "En novembre 2026, l'inflation est de 1,4 % sur un an selon l'Insee [1], mais de 1,7 % selon Eurostat [2].",
    "Les sources divergent : l'Insee annonce 1,4 % sur un an en novembre 2026 et Eurostat 1,7 % [1][2].",
    "In November 2026 inflation was 1.4% according to Insee [1] and 1.7% according to Eurostat [2].",
])  # fmt: skip
def test_two_sources_that_disagree_keep_their_marks(answer):
    out, _, st = C.reconcile(answer, SRC, _texts(P1, P2), [])
    assert out == answer and st["dropped"] == 0


def test_a_clause_its_page_does_not_hold_still_loses_its_mark():
    a = "L'inflation est de 1,4 % selon l'Insee [1], mais de 3,9 % selon Eurostat [2]."
    out, _, st = C.reconcile(a, SRC, _texts(P1, P2), [])
    assert "[1]" in out and "[2]" not in out and st["dropped"] == 1


@pytest.mark.parametrize("mark", ["[1, 2]", "[1-2]", "[^1]", "[1,2]"])
def test_grouped_and_footnote_marks_are_split_and_checked(mark):
    a = f"Les prix à la consommation augmentent de 1,4 % sur un an selon l'estimation provisoire de l'Insee {mark}."
    out, _, _ = C.reconcile(a, SRC, _texts(P1, P2), [])
    assert mark not in out and out.count("[1]") == 1 and "[1] [1]" not in out


def test_grouped_marks_are_never_touched_in_code():
    assert C.split_groups("Le tableau `notes[1, 2]` reste.\n```\nx = a[1-2]\n```") == (
        "Le tableau `notes[1, 2]` reste.\n```\nx = a[1-2]\n```")


def test_a_year_the_page_does_not_hold_fails_the_mark():
    old = P1.replace("2026", "2024")
    texts = C.source_texts([{"role": "tool", "content": old}], [], SRC[:1])
    a = "En novembre 2026, l'inflation est de 1,4 % sur un an selon l'estimation provisoire de l'Insee [1]."
    out, _, st = C.reconcile(a, SRC[:1], texts, [])
    assert "[1]" not in out and st["dropped"] == 1
    ok = a.replace("2026", "2024")
    assert C.reconcile(ok, SRC[:1], texts, [])[0] == ok


@pytest.mark.parametrize("footer", [
    "Sources used:\n[1] Insee\n[2] Eurostat",
    "Sources consulted:\n- [1] Insee",
    "**Sources consultées :**\n- [1] Insee",
    "Bibliographie :\n[1] Insee",
    "Further reading:\n[1] Insee",
    "(Source : [2])",
])  # fmt: skip
def test_reference_lists_in_both_languages_are_removed(footer):
    text, removed = C.strip_footer("Inflation was 1.4% in November 2026 [1].\n\n" + footer, SRC)
    assert removed and not any(w in text.lower() for w in ("used", "consult", "biblio", "further", "(source"))
    assert text.startswith("Inflation was 1.4% in November 2026 [1]")


def test_a_snippet_of_an_earlier_search_and_a_result_past_the_fifth_are_credited():
    s1 = SimpleNamespace(tool="web_search", error=None, info={"seen": [
        {"title": "Ballon d'or 2026 : le palmarès", "url": "https://sport.test/ballon-or",
         "snippet": "Le Ballon d'or 2026 a été remis à Lamine Yamal lundi soir au Théâtre du Châtelet.", "date": "2026-10-27"}]})  # fmt: skip
    s2 = SimpleNamespace(tool="web_search", error=None, info={"seen": [
        {"title": f"R{i}", "url": f"https://site{i}.test/p", "snippet": f"Autre chose {i}."} for i in range(1, 7)] + [
        {"title": "Prix du Goncourt 2026", "url": "https://livres.test/goncourt",
         "snippet": "Le prix Goncourt 2026 a été attribué à Camille Durand pour son roman La Marée, chez Drouant."}]})  # fmt: skip
    a = ("Lamine Yamal a remporté le Ballon d'or 2026 au Théâtre du Châtelet [1]. Le prix Goncourt 2026 a été "
         "attribué à Camille Durand pour La Marée chez Drouant [7].")  # fmt: skip
    out, srcs, st = C.reconcile(a, [], {}, C.search_results([s1, s2]), C.earlier_results([s1, s2]))
    assert st["dropped"] == 0 and {s["url"] for s in srcs} == {"https://sport.test/ballon-or", "https://livres.test/goncourt"}


def test_web_search_keeps_every_result_the_model_saw_for_the_check():
    res = [{"title": f"R{i}", "url": f"https://site{i}.test/p", "snippet": f"Snippet {i}."} for i in range(1, 9)]
    ctx = SimpleNamespace(search=web.StaticBackend(res), lang="fr", request="", found=[], images=[], empty_searches=0,
                          query_of={}, tz=None)  # fmt: skip
    web.web_search({"query": "goncourt", "max_results": 8}, ctx)
    assert len(ctx.step_info["results"]) == 5 and len(ctx.step_info["seen"]) == 8


def test_the_memo_numbers_a_snippet_source_as_the_panel_does():
    results = [
        {"title": "Inflation France novembre 2026 - Insee", "url": "https://insee.test/a",
         "snippet": "Selon l'Insee, les prix augmentent de 1,4 % sur un an en novembre 2026.", "date": "2026-11-28"},
        {"title": "Banque de France - projections", "url": "https://bdf.test/c",
         "snippet": "La Banque de France prévoit une inflation de 1,6 % en moyenne en 2027.", "date": "2026-09-15"},
    ]  # fmt: skip
    out, srcs, _ = C.reconcile("La Banque de France prévoit une inflation de 1,6 % en moyenne en 2027 [2].", [], {},
                               results)  # fmt: skip
    m = memo("fr", [{"tool": "web_search", "arguments": {"query": "inflation"}}], srcs, [], None, results)
    assert "[1]" in out and [(s["n"], s["url"]) for s in memo_sources(m)] == [(1, "https://bdf.test/c")]
    assert "[2] Inflation France novembre 2026" in m  # the result not cited follows the panel's numbers


def test_the_source_card_takes_the_date_read_on_the_page_even_after_a_redirect():
    search = SimpleNamespace(tool="web_search", error=None, info={"results": [
        {"title": "A", "url": "https://lemde.fr/a", "snippet": "s"}]})
    read = SimpleNamespace(tool="read_page", error=None, info={"page": {
        "url": "https://www.lemonde.fr/a.html", "asked": "https://lemde.fr/a", "date": "2026-11-30"}})
    wiki = SimpleNamespace(tool="read_page", error=None, info={"page": {
        "url": "https://fr.wikipedia.org/wiki/X", "asked": "https://fr.wikipedia.org/wiki/X", "date": "2026-11-20"}})
    out = enrich_sources([{"n": 1, "url": "https://www.lemonde.fr/a.html"}, {"n": 2, "url": "https://fr.wikipedia.org/wiki/X"}],
                         [search, read, wiki], b"x", icons=False)  # fmt: skip
    assert out[0]["date"] == "2026-11-30" and out[0]["snippet"] == "s" and out[1]["date"] == "2026-11-20"


# ---------------------------------------------------------------- calm failures


def _failed_read(error: ToolError) -> Step:
    s = Step(generation=0, tool="read_page", arguments={"url": "https://www.leparisien.fr/x"})
    s.error = str(error)
    s.model_text = _calm_failure("read_page", "error", error, "fr", s)
    return s


def test_a_page_wall_is_a_calm_line_never_a_retry_card():
    s = _failed_read(web.PageError("needs_browser", "this page is unreadable without a browser (it needs JavaScript "
                                                    "or a cookie consent): choose another result."))  # fmt: skip
    assert s.model_text == "" and s.info["code"] == "page_needs_browser" and s.info["retry"] is False
    good = Step(generation=0, tool="read_page", arguments={"url": "https://www.service-public.fr/y"}, chars=3000)
    assert build_widgets([s, good], "chèque énergie 2026 ?", "fr", datetime(2026, 12, 2), b"x") == []
    from birds.web.backends import HarnessBackend

    ev = HarnessBackend._step_event(0, s, "fr")
    text = str(getattr(ev, "data", ev))
    assert "Page illisible sans navigateur" in text and "choose another result" not in text


@pytest.mark.parametrize("code, words", [("scanned_pdf", "PDF scanné"), ("no_text", "Page sans texte lisible"),
                                         ("pdf_slow", "PDF trop long"), ("adult", "Site pour adultes")])  # fmt: skip
def test_every_page_refusal_has_a_french_line(code, words):
    s = _failed_read(web.PageError(code, "an English instruction for the model"))
    from birds.web.backends import HarnessBackend

    text = str(HarnessBackend._step_event(0, s, "fr"))
    assert words in text and "English instruction" not in text


def test_a_page_that_failed_during_a_research_that_went_on_gives_no_card():
    s = _failed_read(ToolError("HTTP 503"))
    assert s.info["code"] == "tool_down" and "Ouvre plutôt un autre résultat" in s.model_text
    search = Step(generation=0, tool="web_search", arguments={"query": "q"}, info={"results": [{"url": "https://a.fr"}]})
    assert build_widgets([search, s], "q ?", "fr", datetime(2026, 12, 2), b"x") == []
    alone = build_widgets([s], "q ?", "fr", datetime(2026, 12, 2), b"x")
    assert alone and alone[0]["tool"] == "read_page"


def test_an_empty_search_is_neither_a_success_nor_the_model_directive():
    from birds.web.backends import HarnessBackend

    step = Step(generation=0, tool="web_search", arguments={"query": "q"}, info={"code": "empty"},
                result="No results. Try once more with fewer, simpler keywords, or answer without the search.", chars=85)  # fmt: skip
    data = str(HarnessBackend._step_event(0, step, "fr"))
    assert "Aucun résultat pour cette recherche" in data and "Try once more" not in data and "'status': 'empty'" in data


def test_every_engine_down_gives_a_retry_card_with_the_wait():
    step = Step(generation=0, tool="web_search", arguments={"query": "q"}, error="Search unavailable",
                info={"code": "circuit_open", "retry_in": 95})  # fmt: skip
    cards = build_widgets([step], "horaires piscine Lyon", "fr", datetime(2026, 12, 2), b"x")
    assert cards and cards[0]["tool"] == "web_search" and cards[0]["retry"] is True
    assert "~2 min" in cards[0]["summary"] and cards[0]["ask"] == "horaires piscine Lyon"
    en = build_widgets([step], "pool hours", "en", datetime(2026, 12, 2), b"x")[0]
    assert "about 2 min" in en["summary"]
    nothing = Step(generation=0, tool="web_search", arguments={"query": "q"}, error="x", info={"code": "search_exhausted"})
    assert build_widgets([nothing], "q", "fr", datetime(2026, 12, 2), b"x") == []


def test_the_turn_memo_is_built_after_the_citation_check():
    """backends: the memo carries the panel's numbers (snippet sources included), so it is built after reconcile."""
    from pathlib import Path

    from birds.web import backends

    src = Path(backends.__file__).read_text()
    i = src.index("content, sources, _cites = citations.reconcile(")
    assert src.index("turn_memo = memo(", i) > i and src.index("turn_memo = memo(") > i


def test_the_benchs_families_of_pass_2_hold():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import bench_exchange_grounding as B

    assert all(B.recency_ok(c) for c in B.RECENCY_YES) and not any(B.recency_touched(c) for c in B.RECENCY_NO)
    assert all(B.cites_kept(a) for a in B.CITES_YES) and not any(B.cites_kept(a) for a in B.CITES_NO)


# ---------------------------------------------------------------- review of pass 2


def test_an_amount_that_looks_like_a_year_is_backed_by_its_figure():
    from birds.harness import crew_checks as cc

    page = "Le plafond de l'aide est fixé à 2 000 € par logement pour les ménages modestes selon le barème."
    s = "Le plafond de l'aide est de 2000 € par logement pour les ménages modestes [1]."
    assert C._holds(s, page, cc.allowed_figures(page))
    old = "En novembre 2024, l'inflation sur un an est de 1,3 % selon l'Insee, après 1,2 % en octobre."
    assert not C._holds("En novembre 2026, l'inflation est de 1,3 % selon l'Insee [1].", old, cc.allowed_figures(old))


def test_further_reading_with_a_sentence_after_it_stays_in_the_answer():
    body = "L'aide couvre 50 % des travaux [1].\n\nPour en savoir plus : appelez France Rénov' au 0 808 800 700"
    assert C.strip_footer(body, SRC) == (body, 0)
    assert C.strip_footer("L'aide couvre 50 % des travaux [1].\n\nPour en savoir plus : [2]", SRC) == (
        "L'aide couvre 50 % des travaux [1] [2].", 1)
