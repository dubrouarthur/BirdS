"""Fixed set for the history / memory measures (docs/measures/exchanges-history-memory-2026-12-02.md).

No model call: what the model is GIVEN on the next turn, for the four recorded failures of the area.

A. A sourced chart turn (5 results, 6 sources, 3 pages read, make_chart 2019-2025): does « en barres plutôt » still
   retype the 7 rows, and only them?
B. A standing instruction of turn 1 (tutoiement, no emoji, 3 points at most) after 5, 10 and 15 turns of ~550 tokens:
   is it still in what the model sees (system note or kept turns)?
C. 30 turns, each a report with an Insee source: what the summary of dropped turns keeps (newest dropped file, the
   oldest turns, the source URLs, broken chunks).
D. A memo with search results and pages read: one numbering or two.

Run: .venv/bin/python scripts/history_memory_bench.py [--json out.json]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # this checkout's birds, not an installed copy

from birds.harness import history as H  # noqa: E402
from birds.harness.agent import _previous_answer, figures_in  # noqa: E402
from birds.web.backends import prepare_turn  # noqa: E402


def bench() -> dict:
    out: dict = {}
    # A. a sourced chart turn
    results = [{"title": f"Ventes de vélos électriques en France : le marché {i} progresse encore en 2025 selon l'Union "
                         "Sport & Cycle",
                "url": f"https://www.example-news{i}.fr/economie/velo-electrique/ventes-france-2025-marche-progression"
                       f"?utm_source=rss&utm_medium=feed&id={i}"} for i in range(1, 6)]  # fmt: skip
    sources = [{"n": n, "title": f"Observatoire du cycle {n} : chiffres clés du vélo à assistance électrique en France, "
                                 "édition 2025",
                "url": f"https://www.unionsportcycle.com/observatoire/{n}/chiffres-cles-du-velo-a-assistance-electrique"
                       f"-2025?ref=search&page={n}"} for n in range(1, 7)]  # fmt: skip
    steps = [{"tool": "web_search", "arguments": {"query": "ventes vélos électriques France 2019 2025"}}]
    steps += [{"tool": "read_page", "arguments": {"url": s["url"]}} for s in sources[:3]]
    steps += [{"tool": "make_chart", "arguments": {"title": "Ventes de VAE en France"}}]
    chart = {"title": "Ventes de VAE en France (milliers)", "type": "line", "unit": "milliers",
             "columns": ["Année", "Ventes"],
             "rows": [[str(y), v] for y, v in zip(range(2019, 2026), [388, 515, 660, 738, 734, 700, 720], strict=True)]}  # fmt: skip
    memo = H.memo("fr", steps, sources, [], None, results, [chart])
    msg = {"role": "assistant", "content": "Voici l'évolution des ventes [1].", "memo": memo}
    rendered = H._render(msg, "fr", 99999)["content"]
    got = figures_in(_previous_answer([{"role": "user", "content": "x"}, {"role": "assistant", "content": rendered}]))
    rows = got[1] if got else []
    out["A_memo_len"] = len(memo)
    out["A_chart_rows_retyped"] = len(rows)
    out["A_rows_all_years"] = [r[0] for r in rows] == [str(y) for y in range(2019, 2026)]
    out["A_spurious_rows"] = [r for r in rows if not re.fullmatch(r"20\d\d", r[0])]
    out["A_sources_kept"] = len(re.findall(r"unionsportcycle", memo))

    # B. standing constraints at turns 5, 10 and 15
    def conv(n_turns: int) -> list[dict]:
        msgs = [{"role": "user", "content": "Salut !\nTutoie-moi et réponds toujours sans emoji, en trois points maximum."},
                {"role": "assistant", "content": "Ça marche ! " + "Réponse. " * 200}]  # fmt: skip
        for i in range(1, n_turns):
            msgs += [{"role": "user", "content": f"Question {i} : explique-moi un point d'histoire numéro {i}. "
                                                 + "détail " * 40},
                     {"role": "assistant", "content": f"Réponse {i}. " + "Texte de réponse assez long. " * 60}]  # fmt: skip
        return msgs

    for t in (5, 10, 15):
        hist = conv(t)
        system, kept, _, st = prepare_turn([*hist, {"role": "user", "content": "Et ensuite ?"}], "fr", "fr", [], [],
                                           6000, 3168)  # fmt: skip
        visible = "\n".join([system] + [m["content"] for m in kept])
        out[f"B_turn{t}"] = {
            "dropped": st["dropped_turns"],
            "tutoiement": bool(re.search(r"Tutoie|Tutoyer", visible)),
            "no_emoji": bool(re.search(r"sans emoji|Aucun emoji", visible)),
            "three_points": bool(re.search(r"trois points|Au plus 3 points", visible)),
        }

    # C. 30 turns, each a report with a source
    msgs = []
    for i in range(30):
        msgs.append({"role": "user", "content": f"Rédige un rapport détaillé sur le thème {i} avec une introduction, "
                                                "trois parties et une conclusion, en citant l'Insee."})  # fmt: skip
        m = H.memo("fr", [{"tool": "make_document", "arguments": {"title": f"Rapport thème {i}"}}],
                   [{"n": 1, "title": f"Insee thème {i}", "url": f"https://www.insee.fr/fr/statistiques/{1000 + i}"}],
                   [f"rapport-theme-{i}.docx"], None)  # fmt: skip
        msgs.append({"role": "assistant", "content": f"Le rapport sur le thème {i} est prêt. " + "Contenu. " * 150,
                     "memo": m})  # fmt: skip
    _, note, st = H.window(msgs, 6000)
    d = st["dropped_turns"]
    out["C_dropped"] = d
    out["C_note_len"] = len(note)
    out["C_newest_dropped_file_in_note"] = f"rapport-theme-{d - 1}.docx" in note
    out["C_oldest_turn_mentioned"] = "rapport-theme-0.docx" in note
    out["C_source_urls_in_note"] = len(re.findall(r"https://www\.insee\.fr/fr/statistiques/\d+", note))
    out["C_broken_source_chunks"] = len(re.findall(r"sources : \[1(?=\s|$|;|\n)", note))

    # D. numbering of a memo with both lists
    m = H.memo("fr", [], [{"n": 1, "title": "B", "url": "https://b.fr"}, {"n": 2, "title": "D", "url": "https://d.fr"}],
               [], None, [{"title": t, "url": f"https://{t.lower()}.fr"} for t in "ABCD"])  # fmt: skip
    nums = re.findall(r"(?:: |; )(\[?\d+[.\]])", m)
    out["D_memo"] = m
    out["D_two_numberings"] = any(n.endswith(".") for n in nums) and any(n.startswith("[") for n in nums)
    labels = re.findall(r"\[(\d+)\]", m)
    out["D_duplicate_numbers"] = len(labels) - len(set(labels))

    # E. the standing-instruction hints (birds.harness.standing) on a fixed set: explicit directives found, one-off
    # requests and look-alikes left alone (a false positive would pin a constraint for the whole conversation)
    try:
        from birds.harness import standing
    except ImportError:  # before: no standing instructions at all
        standing = None
    found = sum(bool(standing and standing.from_text(t)) for t in STANDING_POS)
    false = sum(bool(standing and standing.from_text(t)) for t in STANDING_NEG)
    out["E_standing_found"] = f"{found}/{len(STANDING_POS)}"
    out["E_standing_false"] = f"{false}/{len(STANDING_NEG)}"

    # F. a new deck or document built on the conversation (history.builds_on), on a fixed set
    fn = getattr(H, "builds_on", None)
    ok = sum(bool(fn) and fn(w, f, answered=a) == want for w, f, a, want in BUILDS_ON)
    out["F_builds_on_right"] = f"{ok}/{len(BUILDS_ON)}"
    return out


STANDING_POS = [
    "Tutoie-moi s'il te plaît", "On se tutoie ?", "Vouvoyez-moi, merci.", "Réponds toujours sans emoji",
    "Pas d'émojis dans tes réponses", "Réponds en trois points maximum", "Au plus 5 puces par réponse",
    "Réponds toujours en 100 mots maximum", "Sois bref.", "Je prépare un cours pour des CM2",
    "C'est pour une classe de 6e, j'enseigne la SVT", "Appelle-moi Léa", "No emoji please",
    "Keep it short", "Call me Sam", "I'm preparing a lesson for beginners",
]  # fmt: skip
STANDING_NEG = [
    "Fais une liste en 5 points sur les volcans", "Un gâteau pour des enfants ?", "Appelle-moi demain",
    "Écris un texte de 300 mots sur Lyon", "Que signifie cet emoji ?", "Tu peux m'expliquer le tutoiement ?",
    "Une présentation pour des investisseurs", "Les points forts du projet", "Résume ce rapport",
    "What does this emoji mean?", "Write 200 words about Paris", "Combien d'élèves en CM2 en France ?",
]  # fmt: skip
BUILDS_ON = [
    ("fais-en une présentation de 6 diapos", ["rapport-annuel.pdf"], True, "file"),
    ("une présentation à partir du rapport", ["rapport-annuel.pdf"], True, "file"),
    ("un document de synthèse sur le rapport-annuel", ["rapport-annuel.pdf"], True, "file"),
    ("make it into a deck", ["report.pdf"], True, "file"),
    ("transforme ce qu'on vient de dire en document", [], True, "conversation"),
    ("fais une présentation de ta réponse précédente", [], True, "conversation"),
    ("turn what we discussed into slides", [], True, "conversation"),
    ("Fais une présentation sur la mobilité douce à Lyon", ["rapport-annuel.pdf"], True, ""),
    ("Fais une présentation sur Napoléon", [], True, ""),
    ("Un document sur la CSRD", [], True, ""),
    ("fais-en une présentation", [], False, ""),
    ("Write a report about electric bikes in France", ["notes.txt"], True, ""),
]  # fmt: skip


if __name__ == "__main__":
    res = bench()
    text = json.dumps(res, ensure_ascii=False, indent=1)
    print(text)
    if "--json" in sys.argv:
        with open(sys.argv[sys.argv.index("--json") + 1], "w", encoding="utf-8") as f:
            f.write(text + "\n")
