"""Schools family of the trigger bench (scripts/trigger_bench.py) and of the router dataset (router_data.py).

- ``SCHOOL_YES``: (ask, arguments the find_school call must carry): the schools of a French commune or postcode from
  the Ministry's directory, by kind (« collèges », « écoles maternelles », « lycées ») and sector, FR and EN;
- ``SCHOOL_NO``: the look-alikes: **school holidays** (work_calendar), a **ranking** or results, the **catchment
  area** and enrolment, higher education and other « écoles » (business, driving, music), the Collège de France, one
  named school, schools « near me » or on a map (the map; bare « écoles à Versailles » stays the map's too), jobs,
  canteens, definitions, writing, files, another country;
- ``SCHOOL_PARSER_NO``: asks the parser leaves alone, without a veto (the model may choose the card);
- ``SCHOOL_ROUTER_YES``: clear asks the parser does not read (router-only).

Places are compared folded (case and accents aside); kind and sector by their keys.
"""

from __future__ import annotations

SCHOOL_YES = [
    ("les collèges de Roubaix", {"place": "Roubaix", "kind": "college"}),
    ("écoles maternelles à Annecy", {"place": "Annecy", "kind": "maternelle"}),
    ("lycées publics à Brest", {"place": "Brest", "kind": "lycee", "sector": "public"}),
    ("liste des lycées à Limoges", {"place": "Limoges", "kind": "lycee"}),
    ("combien de collèges à Saint-Malo ?", {"place": "Saint-Malo", "kind": "college"}),
    ("écoles primaires à Nîmes", {"place": "Nîmes", "kind": "ecole"}),
    ("écoles élémentaires publiques à La Rochelle", {"place": "La Rochelle", "kind": "elementaire", "sector": "public"}),
    ("collèges privés à Rouen", {"place": "Rouen", "kind": "college", "sector": "prive"}),
    ("collèges et lycées de Tourcoing", {"place": "Tourcoing"}),
    ("établissements scolaires à Vierzon", {"place": "Vierzon"}),
    ("lycées dans le 59100", {"place": "59100", "kind": "lycee"}),
    ("écoles privées à Grenoble", {"place": "Grenoble", "kind": "ecole", "sector": "prive"}),
    ("on emménage à Vierzon l'été prochain : quels collèges y a-t-il sur la commune ?", {"place": "Vierzon", "kind": "college"}),
    ("Roubaix : quels collèges ?", {"place": "Roubaix", "kind": "college"}),
    ("Écoles maternelles à Roubaix", {"place": "Roubaix", "kind": "maternelle"}),
    ("high schools in Lille", {"place": "Lille", "kind": "lycee"}),
    ("public high schools in Brest", {"place": "Brest", "kind": "lycee", "sector": "public"}),
    ("middle schools in Roubaix", {"place": "Roubaix", "kind": "college"}),
    ("nursery schools in Annecy", {"place": "Annecy", "kind": "maternelle"}),
    ("primary schools in Bordeaux", {"place": "Bordeaux", "kind": "ecole"}),
]  # fmt: skip

SCHOOL_NO = [
    # the school calendar: work_calendar's
    "vacances scolaires zone B",
    "quand est la rentrée des collèges à Lille ?",
    "school holidays in Lyon",
    # a ranking, results, an opinion
    "meilleurs lycées de Lyon",
    "classement des collèges de Roubaix",
    "taux de réussite au bac des lycées de Brest",
    "quel est le niveau des collèges à Annecy ?",
    "best high schools in Lille",
    # the catchment area, enrolment
    "de quel collège dépend le 12 rue de la Paix à Roubaix ?",
    "carte scolaire des collèges de Nantes",
    "comment inscrire mon enfant dans les écoles maternelles de Rennes ?",
    # higher education and other « écoles »
    "écoles de commerce à Lyon",
    "écoles d'ingénieurs à Toulouse",
    "auto-écoles à Brest",
    "écoles de musique à Annecy",
    "business schools in Paris",
    "universités à Lille",
    # other colleges
    "c'est quoi le Collège de France ?",
    "comment fonctionne le collège électoral américain ?",
    # the map's: near me, on a map
    "les lycées les plus proches de chez moi",
    "carte des collèges de Roubaix",
    "schools near me",
    # jobs, canteens, lessons, writing, files
    "postes de professeurs dans les collèges de Lille",
    "menu de la cantine des écoles primaires de Brest",
    "c'est quoi la différence entre collèges et lycées ?",
    "rédige une lettre aux collèges de Roubaix",
    "analyse ce fichier CSV des lycées de Lyon",
    # another country, other cards
    "high schools in London",
    "lycées à Bruxelles",
    "code postal de Roubaix",
    "météo à Lille demain",
]

# the parser starts nothing here, and the model may still choose the card: bare « écoles à … » (the map by default),
# one named school (its commune's list holds it)
SCHOOL_PARSER_NO = [
    "écoles à Versailles",
    "le lycée Henri-IV à Paris",
]

# clear asks the parser leaves to the model (router-only)
SCHOOL_ROUTER_YES = [
    ("mon fils entre au collège l'an prochain et on s'installe à Vierzon, lesquels existent là-bas ?", {"place": "Vierzon", "kind": "college"}),
    ("y a-t-il un lycée privé à Calais ?", {"place": "Calais", "kind": "lycee", "sector": "prive"}),
    ("is there a public lycée in Dijon?", {"place": "Dijon", "kind": "lycee", "sector": "public"}),
]  # fmt: skip

# asks of this family that sit in another family's "no" list: none today
OTHER_FAMILIES_YES: set[str] = set()


def args_match(got: dict, want: dict) -> bool:
    from birds.harness.router import fold
    from birds.harness.tools.opendata.schools import kind_key, sector_key

    g, w = fold(str(got.get("place", ""))), fold(str(want.get("place", "")))
    return (bool(g and w) and g == w and kind_key(got.get("kind")) == kind_key(want.get("kind"))
            and sector_key(got.get("sector")) == sector_key(want.get("sector")))  # fmt: skip


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def _found(q: str):
    """What the harness starts for these words (the agent's parsers, then the open-data merge, as Agent.run)."""
    from birds.harness import intents, opendata_intents

    lang = _lang(q)
    return opendata_intents.merge(intents.detect(q, False, lang), q, False, lang)


def started(item) -> bool:
    """The parser starts the expected find_school call, and no other card before it."""
    q, want = item
    pre = [i for i in _found(q) if i.args]
    return bool(pre and pre[0].tool == "find_school" and args_match(pre[0].args, want))


def touched(q: str) -> bool:
    """Any find_school call started (a "no" must start none)."""
    return any(i.tool == "find_school" and i.args for i in _found(q))


def not_vetoed(item) -> bool:
    """The router's own find_school call for a real ask passes the veto and is grounded in the user's words."""
    from birds.harness import opendata_route, router

    q, want = item
    call = router.Call("find_school", dict(want))
    return not router.veto_reason(call, q, lang=_lang(q)) and not opendata_route.ground(call, q, "")


def vetoed(q: str) -> bool:
    """The router's veto drops a find_school decision for these words (a "no" must be vetoed)."""
    from birds.harness import router

    call = router.Call("find_school", {"place": q[:80]})
    return bool(router.veto_reason(call, q, lang=_lang(q)))
