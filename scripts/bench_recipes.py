"""Recipes family of the trigger bench (scripts/trigger_bench.py) and of the router dataset (router_data.py): the
evaluation cases of ``find_recipe``, worded apart from the training templates (scripts/build_tools_mix.py « recipes »).

- ``RECIPE_YES``: (ask, {"query": words the dish must keep, "servings": n when said}): a recipe to cook, FR and EN,
  « recette de … », « … recipe », « comment faire / préparer … », with or without a number of people, and the card's
  own next asks (« Recette de … pour 8 personnes », « Liste de courses pour la recette de … »);
- ``RECIPE_NO``: the look-alikes: the other senses of « recette » (tax receipts, the State's revenue, takings, a
  film's box office, « taux de recette », software acceptance: « cahier de recette »), figures of speech (« la
  recette du succès », "a recipe for disaster"), writing about a recipe (a mail, an article, a poem, code), the story
  or the nutrition of a dish, the person's own recipe (pasted, attached, to improve), a « how to » that is no dish,
  a restaurant to find (the map's);
- ``RECIPE_ROUTER_YES``: clear asks the parser does not read (router-only): a dish outside its hint list, or no
  « recette » word.

The dish is compared on its content words: the model may shorten it (« blanquette »), never change it.
"""

from __future__ import annotations

RECIPE_YES = [
    ("recette de la blanquette de veau", {"query": ["blanquette", "veau"]}),
    ("comment faire des crêpes", {"query": ["crepe"]}),
    ("a recipe for banana bread", {"query": ["banana", "bread"]}),
    ("comment faire des crêpes ?", {"query": ["crepe"]}),
    ("recette gâteau au chocolat", {"query": ["gateau", "chocolat"]}),
    ("donne-moi une recette facile de quiche lorraine", {"query": ["quiche", "lorraine"]}),
    ("tu as une recette de tiramisu ?", {"query": ["tiramisu"]}),
    ("je cherche une bonne recette de bœuf bourguignon", {"query": ["bourguignon"]}),
    ("recette de crêpes pour 6 personnes", {"query": ["crepe"], "servings": 6}),
    ("recette du pot-au-feu pour 8", {"query": ["pot", "feu"], "servings": 8}),
    ("comment préparer un risotto aux champignons ?", {"query": ["risotto", "champignon"]}),
    ("comment faire une pâte à pizza maison ?", {"query": ["pate", "pizza"]}),
    ("comment on fait une béchamel", {"query": ["bechamel"]}),
    ("comment réussir des macarons", {"query": ["macaron"]}),
    ("comment cuisiner des lentilles", {"query": ["lentille"]}),
    ("une recette pour faire des cookies", {"query": ["cookie"]}),
    ("recette : ratatouille", {"query": ["ratatouille"]}),
    ("la recette des gaufres de ma région, les gaufres liégeoises", {"query": ["gaufre"]}),
    ("recette de couscous végétarien", {"query": ["couscous", "vegetarien"]}),
    ("recette de la tarte tatin pour dix personnes", {"query": ["tarte", "tatin"], "servings": 10}),
    ("je voudrais faire une mousse au chocolat", {"query": ["mousse", "chocolat"]}),
    ("banana bread recipe", {"query": ["banana", "bread"]}),
    ("how to make pancakes", {"query": ["pancake"]}),
    ("how do I cook ratatouille?", {"query": ["ratatouille"]}),
    ("easy recipe for hummus", {"query": ["hummus"]}),
    ("recipe for chocolate chip cookies for 12 people", {"query": ["chocolate", "cookie"], "servings": 12}),
    ("give me a recipe for chicken curry", {"query": ["chicken", "curry"]}),
    ("how can I make a cheesecake?", {"query": ["cheesecake"]}),
    ("I want to make lasagna", {"query": ["lasagna"]}),
    # the card's own next asks (birds/harness/tools/opendata/recipe.py asks): each shows the card again
    ("Recette de Crêpes pour 8 personnes", {"query": ["crepe"], "servings": 8}),
    ("Recette de Blanquette de veau à l'ancienne en version végétarienne", {"query": ["blanquette", "vegetarienne"]}),
    ("Liste de courses pour la recette de Crêpes", {"query": ["crepe"]}),
    ("Shopping list for the recipe for Banana bread", {"query": ["banana", "bread"]}),
    ("Recipe for Pancakes for 8 people", {"query": ["pancake"], "servings": 8}),
]  # fmt: skip

RECIPE_NO = [
    # takings, revenue, accounting
    "recette fiscale",
    "les recettes de l'État",
    "les recettes de l'État en 2025",
    "taux de recette",
    "évolution des recettes fiscales depuis 2015",
    "recettes et dépenses de la commune",
    "tableau des dépenses et recettes de l'association",
    "quelles sont les recettes de TVA en France ?",
    "la recette du film Avatar au box-office",
    "ce film a fait recette",
    "recettes publicitaires de Google en 2024",
    "recette de la billetterie du concert",
    "comment comptabiliser une recette exceptionnelle ?",
    "calcule la recette journalière moyenne : 1 200 €, 950 €, 1 430 €",
    "recettes nettes du magasin ce mois-ci",
    "tax revenue of France in 2024",
    # software acceptance testing
    "cahier de recette du projet",
    "rédige un cahier de recette pour l'application mobile",
    "phase de recette utilisateur : quelles étapes ?",
    "c'est quoi la recette fonctionnelle ?",
    "le site est en recette depuis lundi",
    # figures of speech
    "recette du succès",
    "quelle est la recette du bonheur ?",
    "la recette miracle pour maigrir n'existe pas",
    "la recette du succès de Decathlon",
    "a recipe for disaster",
    "what is the recipe for success in sales?",
    # writing, code, a file
    "rédige un mail avec la recette des crêpes pour ma collègue",
    "écris un poème sur la blanquette de veau",
    "fais une présentation sur l'histoire de la pizza",
    "traduis cette recette en anglais : 250 g de farine, 4 œufs",
    "crée une base de données SQL pour un site de recettes",
    "write a blog post about my banana bread recipe",
    "python script to scrape a recipe page",
    # the story of a dish, its nutrition, an opinion, a place
    "histoire de la recette de la carbonara",
    "d'où vient la recette de la tarte tatin ?",
    "calories dans une crêpe au sucre",
    "pourquoi ma mayonnaise ne prend pas ?",
    "meilleurs restaurants de couscous à Paris",
    "où manger une bonne pizza à Lyon ?",
    "is hummus healthy?",
    # the person's own recipe
    "améliore ma recette de cookies",
    "voici ma recette de gâteau, qu'en penses-tu ?",
    "adapte cette recette pour 12 personnes : 200 g de sucre, 3 œufs, 150 g de beurre",
    "résume la recette du fichier joint",
    # a how-to that is no dish
    "comment faire un budget",
    "comment faire une présentation",
    "comment préparer un entretien d'embauche",
    "comment réussir un oral",
    "comment faire un poisson d'avril",
    "how to make money online",
    "how to make a website",
    "comment faire",
    # other modules' asks
    "météo à Lyon demain",
    "restaurants près de la gare de Lille",
    "jours fériés de mai 2027",
]

# clear asks the parser leaves to the model (router-only): a dish outside its hint list, no « recette » word
RECIPE_ROUTER_YES = [
    ("comment faire un kig ha farz ?", {"query": ["kig", "farz"]}),
    ("je reçois six amis samedi, je voudrais leur cuisiner un bon waterzooi", {"query": ["waterzooi"]}),
    ("tu saurais me dire comment se prépare le aligot ?", {"query": ["aligot"]}),
    ("what goes into a proper shakshuka and how do I cook it?", {"query": ["shakshuka"]}),
]  # fmt: skip

# asks of this family that sit in another family's "no" list: since the recipe card, the recipe is the answer
OTHER_FAMILIES_YES: set[str] = {"recette de thé vert glacé"}  # the energy family's « vert » look-alike


def args_match(got: dict, want) -> bool:
    """Every expected word in the dish (folded, plural aside), and the same number of people when one is said."""
    from birds.harness.recipes import words

    have = words(str(got.get("query", "")))
    need = want.get("query", []) if isinstance(want, dict) else list(want)
    need = need if isinstance(need, list) else sorted(words(str(need)))
    if not all(words(str(n)) <= have or any(w.startswith(str(n)) for w in have) for n in need):
        return False
    n = want.get("servings") if isinstance(want, dict) else None
    return (got.get("servings") == n) if n else not got.get("servings")


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def _found(q: str):
    """What the harness starts for these words (the agent's parsers, then the open-data merge, as Agent.run)."""
    from birds.harness import intents, opendata_intents

    lang = _lang(q)
    return opendata_intents.merge(intents.detect(q, False, lang), q, False, lang)


def started(item) -> bool:
    """The parser starts the expected find_recipe call, and no other card before it."""
    q, want = item
    pre = [i for i in _found(q) if i.args]
    return bool(pre and pre[0].tool == "find_recipe" and args_match(pre[0].args, want))


def touched(q: str) -> bool:
    """Any find_recipe call started (a "no" must start none)."""
    return any(i.tool == "find_recipe" and i.args for i in _found(q))


def not_vetoed(item) -> bool:
    """The router's own find_recipe call for a real ask passes the veto and is grounded in the user's words."""
    from birds.harness import opendata_route, router

    q, want = item
    from birds.harness.recipe_intents import query_of

    read = started(item)  # the parser's own dish, else the dish the label names (what the model would write)
    args = {"query": query_of(q) if read else " ".join(want["query"])}
    if isinstance(want, dict) and want.get("servings"):
        args["servings"] = want["servings"]
    call = router.Call("find_recipe", args)
    return not router.veto_reason(call, q, lang=_lang(q)) and not opendata_route.ground(call, q, "")


def vetoed(q: str) -> bool:
    """The router's veto drops a find_recipe decision for these words (a "no" must be vetoed or ungrounded)."""
    from birds.harness import router

    call = router.Call("find_recipe", {"query": q[:80]})
    return bool(router.veto_reason(call, q, lang=_lang(q)))
