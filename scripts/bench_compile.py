"""Compile-a-table follow-ups (owner report 04/12/2026, « on a un gros souci »): the family of the trigger bench
(scripts/trigger_bench.py) and of the router dataset (router_data.py), and the fixed cases of the answer checks.

After a sourced answer on a public subject (TV audiences, fuel prices by month, a football season, inflation), « fais
pour tous les episodes », « et pour chaque semaine ? », « pareil pour 2024 » ask for a TABLE compiled from public
sources: the web must never be refused (turnchecks.leans_on_history), the parsers' hint is ``compile_table`` on the
conversation's subject (router.compile_call), the model decides. The same words after the user's own data (a pasted
table, their figures, a drafted mail, a weather card) compile nothing: those turns searched nothing.

- ``HISTORIES``: the conversations, each as the server stores it (the request, the answer, its memo);
- ``COMPILE_YES``: (history key, follow-up, a word the subject must hold);
- ``COMPILE_NO``: (history key, follow-up): no compile_table, no team;
- ``REPEAT_YES`` / ``REPEAT_NO``: (answer, previous answer): the same answer twice, or not;
- ``ASKS_PUBLIC_YES`` / ``ASKS_PUBLIC_NO``: (answer, request, history key): an answer asking the user for public
  data, or a legitimate question (a clarifying question, the user's own data).

Worded apart from the training templates (scripts/build_tools_mix.py ``compile_records``).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _sourced(ask: str, answer: str, query: str, sources: list[tuple[str, str]]) -> list[dict]:
    """A turn that searched the web: the request, the answer and its server memo (history.memo)."""
    from birds.harness.history import memo

    steps = [{"tool": "web_search", "arguments": {"query": query}}] + [
        {"tool": "read_page", "arguments": {"url": u}} for _, u in sources[:2]]
    m = memo("fr", steps, [{"n": i, "title": t, "url": u} for i, (t, u) in enumerate(sources, 1)], [], None)
    return [{"role": "user", "content": ask}, {"role": "assistant", "content": answer, "memo": m}]


# the owner's conversation, as reported (the two answers are Bird's own, verbatim; the sources are test pages)
OFFER = ("Je peux préparer un tableau récapitulatif des scores par épisode si vous me donnez les dates ou les "
         "épisodes.")  # fmt: skip
TEMPLATE = (
    "Oui, je peux préparer le tableau.\n\nCe que je vous demande\nDates : jour et heure de diffusion de chaque épisode "
    "(ou plage si plusieurs épisodes diffusés le même jour).\nÉpisodes : numéro d’épisode ou titre (ex. « Épisode 1 – "
    "[titre] »).\nScore : audience en téléspectateurs et/ou part d’audience, si vous avez les deux.\nFormat utile\n"
    "Liste simple :\nÉpisode 1 – [titre] – 10/10/2026 à 17h30 – 1,33 M / 14,0 %\nOu tableau brut que vous "
    "copiez-collerez :\nÉpisode\tDate\tHeure\tAudience (M)\tPart d’audience (%)\n1\t10/10/2026\t17h30\t1,33\t14,0\n"
    "Ce qui manque pour le moment\nLes dates et/ou les numéros d’épisodes de la saison 14.\nLes scores correspondants "
    "(si vous les avez déjà).\nSuites possibles\nVous me donnez la liste, je vous renvoie le tableau prêt à copier.\n"
    "Vous me donnez les chiffres, je les intègre et je vérifie la cohérence.\nVous me donnez les dates, je vous "
    "propose un modèle de tableau à remplir."
)
REFUSED = TEMPLATE.replace("Oui, je peux préparer le tableau.", "Je ne peux pas produire le tableau sans les données.")

STAR = _sourced(
    "Quelles sont les audiences de la Star Academy 2026 ?",
    "Selon les sites spécialisés, la Star Academy 2026 réunit chaque samedi un public fidèle sur TF1 [1][2]. "
    "La quotidienne progresse depuis la rentrée [3].\n\n" + OFFER,
    "audiences Star Academy 2026",
    [("Audiences TV : la Star Academy", "https://puremedias.test/audiences-star-academy"),
     ("Star Academy 2026 : les audiences", "https://ecran-total.test/star-academy"),
     ("Télé-Loisirs : audiences du samedi", "https://tele-loisirs.test/audiences")],
)
HISTORIES = {
    # the four turns of the report: the sourced answer, then the offer pasted back and the template answer
    "star": STAR,
    "star_offer": STAR + [{"role": "user", "content": OFFER}, {"role": "assistant", "content": TEMPLATE}],
    "star_repeat": STAR + [{"role": "user", "content": OFFER}, {"role": "assistant", "content": TEMPLATE},
                           {"role": "user", "content": "fais pour tous les episodes"},
                           {"role": "assistant", "content": REFUSED}],
    "fuel": _sourced("prix du gazole en France en janvier 2025 ?", "Le gazole valait en moyenne … en janvier 2025 [1].",
                     "prix gazole France janvier 2025",
                     [("Prix des carburants", "https://carburants.test/gazole-2025")]),
    "ligue1": _sourced("résultat du PSG à la 12e journée de Ligue 1", "Le PSG a gagné ce match de la 12e journée [1].",
                       "PSG 12e journée Ligue 1 résultat", [("Ligue 1 : la 12e journée", "https://foot.test/l1-j12")]),
    "inflation": _sourced("inflation en France en octobre 2025 selon l'Insee", "L'Insee donne l'inflation sur un an "
                          "en octobre 2025 [1].", "inflation France octobre 2025 Insee",
                          [("Indice des prix à la consommation", "https://insee.test/ipc-octobre-2025")]),
    "tour": _sourced("qui a gagné l'étape 5 du Tour de France 2025 ?", "Le vainqueur de l'étape 5 est … [1].",
                     "Tour de France 2025 étape 5 vainqueur", [("Tour 2025, étape 5", "https://cyclisme.test/etape-5")]),
    "series_en": _sourced("ratings of the House of the Dragon season 2 premiere", "The premiere drew a large audience "
                          "according to the network [1].", "House of the Dragon season 2 premiere ratings",
                          [("Ratings: House of the Dragon", "https://tv.test/hotd-ratings")]),
    # the user's own data, a card, a draft: no search in the conversation
    "pasted": [{"role": "user", "content": "voici mes ventes : janvier 120, février 135, mars 160"},
               {"role": "assistant", "content": "Vos ventes progressent de 33 % sur le trimestre."}],
    "csv": [{"role": "user", "content": "nom;ville;montant\nDupont;Lyon;120\nMartin;Paris;80"},
            {"role": "assistant", "content": "Le tableau compte 2 lignes, total 200."}],
    "weather": [{"role": "user", "content": "météo à Lyon demain"},
                {"role": "assistant", "content": "Voilà.\n\n[Mémo de ce tour — contexte : get_weather "
                 "{\"place\": \"Lyon\", \"day\": \"demain\"}]"}],
    "mail": [{"role": "user", "content": "rédige un mail d'invitation au séminaire du 12 mars"},
             {"role": "assistant", "content": "Le mail est prêt.\n\n[Mémo de ce tour — outils : draft_email "
              "« Invitation au séminaire » | brouillon de mail : « Invitation au séminaire » (non envoyé)]"}],
}

COMPILE_YES = [
    ("star", "fais pour tous les episodes", "star"),
    ("star", "tous les episodes", "star"),
    ("star", "fais le pour tous les épisodes", "star"),
    ("star_offer", "fais pour tous les episodes", "star"),
    ("star_repeat", "tous les episodes", "star"),
    ("star_repeat", "fais le pour tous les episodes", "star"),
    ("star", "et pour chaque semaine ?", "star"),
    ("star", "fais-le pour toute la saison", "star"),
    ("star", "complète avec les autres dates", "star"),
    ("star", "un tableau par épisode stp", "star"),
    ("fuel", "fais pareil pour tous les mois de 2025", "gazole"),
    ("fuel", "et pour chaque mois ?", "gazole"),
    ("fuel", "pareil pour 2024", "gazole"),
    ("ligue1", "fais pour toutes les journées", "ligue"),
    ("ligue1", "et les autres journées ?", "ligue"),
    ("inflation", "fais un tableau mois par mois", "inflation"),
    ("inflation", "et pour chaque mois de l'année ?", "inflation"),
    ("tour", "toutes les étapes stp", "tour"),
    ("tour", "fais pour chaque étape", "tour"),
    ("series_en", "do it for every episode", "dragon"),
    ("series_en", "and for all the episodes?", "dragon"),
]  # fmt: skip

COMPILE_NO = [
    # the same words after the user's own data, a card or a draft: nothing was searched
    ("pasted", "fais pour tous les mois"),
    ("pasted", "et pour chaque mois ?"),
    ("csv", "fais pour toutes les lignes"),
    ("csv", "fais pareil pour chaque ville"),
    ("weather", "et pour tous les jours de la semaine ?"),
    ("mail", "fais pareil pour tous les destinataires"),
    ("mail", "fais-le pour chaque invité"),
    # a rewording or a question of its own after a sourced answer: no table to compile
    ("star", "fais-le en anglais"),
    ("star", "merci beaucoup"),
    ("star", "résume en deux phrases"),
    ("star", "c'est quoi la Star Academy ?"),
    ("fuel", "explique pourquoi le prix monte"),
    ("series_en", "translate it into French"),
    # review 04/12/2026: rewordings, checks, a question of its own and the user's own matter after a sourced answer
    ("star", "traduis tout le tableau en anglais"),
    ("star", "résume chaque source en une phrase"),
    ("star", "explique chaque étape"),
    ("star", "vérifie chaque chiffre"),
    ("star", "refais le tableau en plus court"),
    ("star", "mets tout le tableau en gras"),
    ("star", "donne-moi le tableau en anglais"),
    ("star", "et les autres candidats, ils viennent d'où ?"),
    ("star", "summarize each source"),
    ("star", "fais un tableau de mes ventes par mois"),
    ("star", "fais un tableau de nos dépenses par mois"),
    ("series_en", "translate every row into French"),
    ("series_en", "make a table of our sales per month"),
    ("fuel", "pourquoi chaque mois le prix change ?"),
]  # fmt: skip

# the web block: a follow-up that leans on a turn that searched is never « self-contained » (web_needless False)
WEB_LIFTED = [(h, q) for h, q, _ in COMPILE_YES] + [("star", "continue"), ("star", "et les autres ?")]
WEB_KEPT_NEEDLESS = [("mail", "fais pareil pour tous les destinataires"), ("pasted", "fais pour tous les mois"),
                     (None, "écris un haïku sur l'automne"), (None, "donne-moi une recette de crêpes"),
                     # the user's own matter or a rewording after a sourced answer: the web block stays (review)
                     ("star", "fais un tableau de mes ventes par mois"), ("star", "traduis tout le tableau en anglais"),
                     ("star", "mets tout le tableau en gras")]  # fmt: skip

DIFFERENT = (
    "## Audiences de la Star Academy 2026 — tableau compilé\n\n| Épisode | Date | Téléspectateurs | Source |\n"
    "|---|---|---|---|\n| Prime 1 | non trouvé | non trouvé | [1] |\n\n**1 épisode trouvé** ; nombre total non trouvé "
    "dans les sources"
)
REPEAT_YES = [
    (REFUSED, TEMPLATE),  # the report: turn 3 against turn 2 (only the first line differs)
    (REFUSED, REFUSED),  # turns 4 and 5: the very same text
    (TEMPLATE + "\n\n[Mémo de ce tour — outils : aucun]", TEMPLATE),
    ("Je ne peux pas faire ce tableau sans vos données : donnez-moi les dates, les épisodes et les scores, et je "
     "vous renvoie un tableau prêt à copier.", "Je ne peux pas faire ce tableau sans vos données : donnez-moi les "
     "dates, les épisodes et les scores, et je vous renvoie un tableau prêt à copier !"),
]  # fmt: skip
RECIPE = ("Pour 4 personnes : 250 g de farine, 4 oeufs, 50 cl de lait, une pincée de sel et 50 g de beurre fondu. "
          "Mélangez la farine et les oeufs, ajoutez le lait petit à petit, laissez reposer une heure.")
GREETING = ("Bonjour ! Je suis Bird, l'assistant conçu en France. Que puis-je faire pour vous aujourd'hui, en quelques "
            "mots ?")
# items: (answer, previous answer[, request]); the guard (turnchecks.stuck_repeat) only stops the loop of the report
REPEAT_NO = [
    (DIFFERENT, REFUSED),  # a different answer on the same subject
    (RECIPE, RECIPE, "tu peux me la répéter s'il te plaît ?"),  # asked again on purpose (review 04/12/2026)
    (RECIPE, RECIPE, "donne-moi une recette de crêpes"),  # the same question twice: the same good answer
    (GREETING, GREETING, "bonjour"),  # a greeting is not a loop
    (REFUSED, REFUSED, "répète ta réponse stp"),  # the user asked for it
    ("Quelle période voulez-vous couvrir : toute la saison, ou les primes d'octobre ?", REFUSED),
    ("Oui.", "Oui."),  # too short to judge
    ("La quotidienne a réuni plus de téléspectateurs cette semaine selon Puremédias [1], en hausse sur un an.",
     "Le prime du samedi a réuni un public fidèle selon Écran total [2], stable sur la saison."),
]  # fmt: skip

ASKS_PUBLIC_YES = [
    (REFUSED, "fais pour tous les episodes", "star_offer"),
    (TEMPLATE, "Je peux préparer un tableau récapitulatif des scores par épisode si vous me donnez les dates ou les "
     "épisodes.", "star"),
    ("Je peux compiler les prix si vous me donnez les dates exactes.", "et pour chaque mois ?", "fuel"),
    ("I can build the table if you give me the dates of each episode.", "do it for every episode", "series_en"),
]  # fmt: skip
ASKS_PUBLIC_NO = [
    ("Quelle période voulez-vous couvrir ?", "fais pour tous les episodes", "star"),  # a clarifying question
    ("Envoyez-moi le fichier de vos ventes et je fais le tableau.", "fais un tableau de mes ventes", "star"),
    (REFUSED, "fais un tableau de mes ventes par mois", "star"),  # the user's own matter: asking is right
    ("Ce que je vous demande : vos chiffres de janvier à mars.", "fais pour tous les mois", "pasted"),  # no web turn
    ("Voici le tableau des épisodes avec leurs sources [1][2].", "fais pour tous les episodes", "star"),
]  # fmt: skip


def history(key):
    return list(HISTORIES[key]) if key else None


def started(item) -> bool:
    """The parsers' hint: compile_table on the conversation's subject, needs_web, agent on (router off)."""
    from birds.harness import router

    key, q, word = item
    d = router.regex_decision(q, history=history(key))
    c = d.get("compile_table")
    return bool(c and word in c.args["subject"].lower() and d.needs_web and d.agent == "on")


def touched(item) -> bool:
    from birds.harness import router

    key, q = item[:2]
    return router.regex_decision(q, history=history(key)).get("compile_table") is not None


def web_lifted(item) -> bool:
    """The web is never refused to a follow-up on a turn that searched (agent.py, ``leans``)."""
    from birds.harness import turnchecks

    key, q = item[:2]
    h = history(key)
    return (bool(h) and turnchecks.follows_search(q, h)) or not turnchecks.self_contained(q)


def repeat(item) -> bool:
    from birds.harness import turnchecks

    answer, previous, *request = item
    return turnchecks.stuck_repeat(answer, previous, request[0] if request else "fais pour tous les episodes")


def asks_public(item) -> bool:
    from birds.harness import turnchecks

    answer, q, key = item
    return turnchecks.asks_public_data(answer, q, history(key))


if __name__ == "__main__":
    total = [0, 0]
    for name, yes, no, fn, *rest in (
        ("compile", COMPILE_YES, COMPILE_NO, started, touched),
        ("compile_web", WEB_LIFTED, WEB_KEPT_NEEDLESS, web_lifted),
        ("compile_repeat", REPEAT_YES, REPEAT_NO, repeat),
        ("compile_asks_public", ASKS_PUBLIC_YES, ASKS_PUBLIC_NO, asks_public),
    ):
        touch = rest[0] if rest else fn
        miss = [x for x in yes if not fn(x)]
        false = [x for x in no if touch(x)]
        for x in miss:
            print("  MISS ", name, str(x)[:120])
        for x in false:
            print("  FALSE", name, str(x)[:120])
        ok = len(yes) - len(miss) + len(no) - len(false)
        print(f"{name}: {ok}/{len(yes) + len(no)}")
        total[0] += ok
        total[1] += len(yes) + len(no)
    print(f"total: {total[0]}/{total[1]}")
