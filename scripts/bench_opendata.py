"""Open-data families of the trigger bench (scripts/trigger_bench.py) and of the router dataset (router_data.py).

- ``OPENDATA_YES``: (ask, tool, arguments the call must carry): holidays and working days, entity cards, official
  statistics, public tenders, scholarly works, communes and addresses, FR and EN;
- ``OPENDATA_NO``: near misses: the same words in a piece of writing, a how-to, a definition, the user's own data;
- ``OPENDATA_ROUTER_YES``: clear asks the parsers do not see (a router-only family, like ``pasted``): the model
  is measured on them, the regex path is not (it says nothing, which is safe).

Arguments are compared accent- and case-folded; an argument not listed is not checked.
"""

from __future__ import annotations

from datetime import date

TODAY = date(2026, 11, 23)  # the bench's fixed day (trigger_bench.NOW)

OPENDATA_YES = [
    # holidays and working days (calendrier.api.gouv.fr, Nager.Date)
    ("quels sont les jours fériés en 2027 ?", "work_calendar", {"period": "2027", "zone": "metropole"}),
    ("jours fériés de mai 2027", "work_calendar", {"period": "2027-05"}),
    ("liste des jours fériés 2026", "work_calendar", {"period": "2026"}),
    ("combien de jours ouvrés en mai 2027 ?", "work_calendar", {"period": "2027-05"}),
    ("combien de jours ouvrés entre le 1er et le 31 mars 2027", "work_calendar", {"period": "2027-03"}),
    ("le 14 juillet 2027 tombe quel jour ?", "work_calendar", {"period": "2027-07-14"}),
    ("le 11 novembre est-il férié ?", "work_calendar", {}),
    ("J+30 ouvrés à partir du 3 décembre", "work_calendar", {"add_days": 30}),
    ("date limite à 15 jours ouvrés du 20 décembre", "work_calendar", {"add_days": 15}),
    ("jours fériés en Alsace-Moselle 2026", "work_calendar", {"zone": "alsace-moselle"}),
    ("jours fériés en Guadeloupe en 2027", "work_calendar", {"zone": "guadeloupe"}),
    ("quels sont les jours fériés en Belgique cette année ?", "work_calendar", {"zone": "BE"}),
    ("jours fériés en Espagne 2027", "work_calendar", {"zone": "ES", "period": "2027"}),
    ("public holidays in Germany in 2027", "work_calendar", {"zone": "DE", "period": "2027"}),
    ("bank holidays in the UK in 2027", "work_calendar", {"zone": "GB", "period": "2027"}),
    ("is May 1st 2027 a public holiday?", "work_calendar", {"period": "2027-05-01"}),
    # the working days between two dates (« until »): both ends counted
    ("combien de jours ouvrés entre le 3 mars et le 17 avril 2027 ?", "work_calendar",
     {"period": "2027-03-03", "until": "2027-04-17"}),
    ("nombre de jours ouvrés du 1er au 20 mai 2027", "work_calendar", {"period": "2027-05-01", "until": "2027-05-20"}),
    ("combien de jours ouvrables entre le 02/01/2027 et le 15/02/2027", "work_calendar",
     {"period": "2027-01-02", "until": "2027-02-15"}),
    ("calcule le nombre de jours ouvrés entre le 14 juin 2027 et le 30 septembre 2027", "work_calendar",
     {"period": "2027-06-14", "until": "2027-09-30"}),
    ("combien de jours ouvrés entre le 20 décembre et le 5 janvier ?", "work_calendar", {"period": "2026-12-20"}),
    ("il reste combien de jours ouvrés avant le 24 décembre ?", "work_calendar", {"until": "2026-12-23"}),
    ("combien de jours ouvrés d'ici le 31 janvier 2027 ?", "work_calendar", {"until": "2027-01-31"}),
    ("combien de jours ouvrés entre le 1er mai 2027 et le 8 mai 2027 en Alsace-Moselle", "work_calendar",
     {"zone": "alsace-moselle", "until": "2027-05-08"}),
    ("how many working days between March 3 and April 17, 2027?", "work_calendar",
     {"period": "2027-03-03", "until": "2027-04-17"}),
    ("how many business days from 2027-01-04 to 2027-01-29?", "work_calendar",
     {"period": "2027-01-04", "until": "2027-01-29"}),
    ("how many working days in June 2027?", "work_calendar", {"period": "2027-06"}),
    # school holidays (data.education.gouv.fr, fr-en-calendrier-scolaire): work_calendar with « school »
    ("vacances de février zone B", "work_calendar", {"period": "2027-02", "school": "B"}),
    ("quand sont les vacances de Pâques zone A ?", "work_calendar", {"period": "2027-04", "school": "A"}),
    ("vacances scolaires 2026-2027", "work_calendar", {"period": "2026-2027", "school": "A, B, C"}),
    ("calendrier scolaire 2027-2028 zone C", "work_calendar", {"period": "2027-2028", "school": "C"}),
    ("prochaines vacances scolaires à Rennes", "work_calendar", {"period": "prochaines", "school": "Rennes"}),
    ("vacances de la Toussaint 2027 académie de Lyon", "work_calendar", {"period": "2027-10", "school": "Lyon"}),
    ("vacances d'hiver 2027 zones A, B et C", "work_calendar", {"period": "2027-02", "school": "A, B, C"}),
    ("le 22 février 2027, c'est les vacances en zone C ?", "work_calendar", {"period": "2027-02-22", "school": "C"}),
    ("vacances scolaires en Corse", "work_calendar", {"school": "Corse"}),
    ("vacances scolaires de la Réunion 2026-2027", "work_calendar", {"period": "2026-2027", "school": "Réunion"}),
    ("date de la rentrée scolaire 2027", "work_calendar", {"period": "2027-07"}),
    ("mes enfants sont en zone B, quand sont les vacances de Noël ?", "work_calendar",
     {"period": "2026-12", "school": "B"}),
    ("je veux poser des congés pendant les vacances de printemps zone C", "work_calendar",
     {"period": "2027-04", "school": "C"}),
    ("when are the school holidays in zone A?", "work_calendar", {"school": "A"}),
    ("French school holidays 2026-2027", "work_calendar", {"period": "2026-2027"}),
    # entity cards (Wikipedia, Wikidata)
    ("c'est quoi Airbus ?", "lookup_entity", {"name": "Airbus"}),
    ("c'est quoi l'OCDE ?", "lookup_entity", {"name": "OCDE"}),
    ("qu'est-ce que la Banque de France ?", "lookup_entity", {"name": "Banque de France"}),
    # a figure of history, asked in the past tense (the home screen's research example, 02/12/2026)
    ("Qui était Marie Curie ?", "lookup_entity", {"name": "Marie Curie"}),
    ("qui était Victor Hugo ?", "lookup_entity", {"name": "Victor Hugo"}),
    ("qui fut Jeanne d'Arc ?", "lookup_entity", {"name": "Jeanne d'Arc"}),
    ("Qui était Léonard de Vinci ?", "lookup_entity", {"name": "Léonard de Vinci"}),
    ("Who was Marie Curie?", "lookup_entity", {"name": "Marie Curie"}),
    ("who was Napoleon?", "lookup_entity", {"name": "Napoleon"}),
    ("Qui était Charles de Gaulle ?", "lookup_entity", {"name": "Charles de Gaulle"}),
    ("Who was Ludwig van Beethoven?", "lookup_entity", {"name": "Ludwig van Beethoven"}),
    ("qui était Louis XIV ?", "lookup_entity", {"name": "Louis XIV"}),
    # official statistics (Eurostat, World Bank, INSEE)
    ("évolution du chômage en France depuis 2015", "get_statistics", {"indicator": "unemployment", "since": "2015"}),
    ("le chômage en France et en Allemagne depuis 2010", "get_statistics",
     {"indicator": "unemployment", "places": "France, Allemagne"}),
    ("inflation en zone euro depuis 2020", "get_statistics", {"indicator": "inflation"}),
    ("inflation en France ces 5 dernières années", "get_statistics", {"indicator": "inflation", "places": "France"}),
    ("PIB de la France et du Japon depuis 2000", "get_statistics", {"indicator": "gdp", "places": "France, Japon"}),
    ("la croissance du PIB en France depuis 2015", "get_statistics", {"indicator": "gdp_growth"}),
    ("taux de chômage en Italie depuis 2012", "get_statistics", {"indicator": "unemployment", "places": "Italie"}),
    ("courbe du taux de chômage en Espagne", "get_statistics", {"indicator": "unemployment", "places": "Espagne"}),
    ("exportations de la France depuis 2010", "get_statistics", {"indicator": "exports"}),
    ("population de Roubaix depuis 1968", "get_statistics", {"indicator": "population", "places": "Roubaix"}),
    ("évolution de la population de Nantes", "get_statistics", {"indicator": "population", "places": "Nantes"}),
    ("GDP of Germany since 2000", "get_statistics", {"indicator": "gdp", "places": "Allemagne"}),
    ("unemployment in Spain and Portugal since 2010", "get_statistics", {"indicator": "unemployment"}),
    # public tenders (BOAMP)
    ("appels d'offres nettoyage de locaux dans le Nord", "find_tenders", {"query": "nettoyage de locaux", "where": "59"}),
    ("marchés publics informatique en Bretagne", "find_tenders", {"query": "informatique", "where": "Bretagne"}),
    ("trouve des appels d'offres pour de la maintenance d'ascenseurs", "find_tenders",
     {"query": "maintenance d'ascenseurs"}),
    ("appels d'offres BOAMP travaux de voirie Gironde", "find_tenders", {"query": "travaux de voirie", "where": "33"}),
    ("marchés publics de restauration collective dans le Rhône", "find_tenders",
     {"query": "restauration collective", "where": "69"}),
    ("cherche un appel d'offres pour une mission de conseil RH", "find_tenders", {"query": "mission de conseil RH"}),
    ("trouve-nous des appels d'offres pour de la maintenance d'ascenseurs", "find_tenders",
     {"query": "maintenance d'ascenseurs"}),
    ("public tenders for cleaning services in France", "find_tenders", {"query": "cleaning services"}),
    # scholarly works (OpenAlex, Crossref)
    ("articles scientifiques sur les batteries sodium-ion", "find_papers", {"query": "batteries sodium-ion"}),
    ("publications récentes sur le microbiote intestinal", "find_papers",
     {"query": "microbiote intestinal", "order": "recent"}),
    ("articles les plus cités sur le deep learning", "find_papers", {"query": "deep learning", "order": "cited"}),
    ("publications sur l'apprentissage fédéré", "find_papers", {"query": "apprentissage fédéré"}),
    ("vérifie ce DOI 10.1038/nature14539", "find_papers", {"query": "10.1038/nature14539"}),
    ("DOI 10.1126/science.aaa8415", "find_papers", {"query": "10.1126/science.aaa8415"}),
    ("find papers on CRISPR gene editing", "find_papers", {"query": "CRISPR gene editing"}),
    # communes and addresses (geo.api.gouv.fr, Base Adresse Nationale)
    ("code postal de Roubaix", "find_commune", {"name": "Roubaix"}),
    ("codes postaux de Marseille", "find_commune", {"name": "Marseille"}),
    ("quel est le code INSEE de Bordeaux ?", "find_commune", {"name": "Bordeaux"}),
    ("code INSEE de Saint-Denis", "find_commune", {"name": "Saint-Denis"}),
    ("quelles communes s'appellent Saint-Martin ?", "find_commune", {"name": "Saint-Martin"}),
    ("population de Lille", "find_commune", {"name": "Lille"}),
    ("normalise cette adresse : 20 av de segur paris", "find_commune", {"name": "20 av de segur paris"}),
    ("vérifie l'adresse 8 bd du port 95000 cergy", "find_commune", {"name": "8 bd du port 95000 cergy"}),
    ("postcode of Roubaix", "find_commune", {"name": "Roubaix"}),
]  # fmt: skip

OPENDATA_NO = [
    # « qui était … » about a moment, a role, a first name alone, or inside a piece of writing: no entity card
    "qui était à la réunion hier ?",
    "qui était Paul ?",
    "qui était le client de ce matin ?",
    "qui était là quand c'est arrivé ?",
    "qui était le président en 1990 ?",
    "rédige un exposé : qui était Marie Curie ?",
    "who was at the meeting?",
    "who was the first man on the moon?",
    # a first name and a moment of the user's life, a role, a place in a year (review 02/12/2026): never Wikipedia
    "Who was Sarah talking to?",
    "Qui était Thomas sur la photo ?",
    "Qui était Julie au téléphone ?",
    "Qui était Pierre, mon grand-père ?",
    "Qui était Lyon en 1990 ?",
    "Who was Apple's first CEO?",
    "Who was Elon Musk's first wife?",
    "qui était Camille à la soirée de vendredi ?",
    "who was Tom with yesterday?",
    "Qui était Marc dans l'équipe avant toi ?",
    # a span of dates without « jours ouvrés », a statement, the user's own leave or project: no calendar card
    "combien de jours entre le 3 mars et le 17 avril 2027 ?",
    "on livre entre le 3 et le 17 mars, en jours ouvrés",
    "combien de jours ouvrés de congés me reste-t-il entre le 3 mars et le 17 avril ?",
    "combien de jours ouvrés entre le début et la fin de mon contrat ?",
    "écris une fonction Python qui compte les jours ouvrés entre deux dates",
    "how many working days are left on my project before March 3?",
    "le séminaire a lieu du 3 au 5 mars 2027, prépare le programme",
    "rédige un mail pour prévenir l'équipe que le bureau est fermé le jour férié",
    "comment calculer les jours ouvrés dans Excel ?",
    "écris une formule Excel pour compter les jours ouvrés",
    "le pont de l'Ascension, on le pose ou pas ?",
    "fais une note sur la politique de congés et les jours fériés",
    "explique la différence entre jours ouvrés et jours ouvrables",
    "fais un tableau des jours de congés de l'équipe",
    "planifie une réunion le lundi de Pâques",
    "c'est quoi un KPI ?",
    "c'est quoi le chômage partiel ?",
    "c'est quoi un code NAF ?",
    "c'est quoi notre politique de télétravail ?",
    "qui est le meilleur candidat pour le poste ?",
    "qu'est-ce qu'un appel d'offres ?",
    "comment répondre à un appel d'offres ?",
    "rédige le mémoire technique pour l'appel d'offres de nettoyage",
    "aide-moi à rédiger notre réponse au marché public de la mairie",
    "nos chiffres de ventes depuis 2015",
    "graphique de nos ventes : janvier 120, février 135, mars 160",
    "comment calculer le taux d'inflation ?",
    "explique-moi le PIB",
    "rédige un article de blog sur l'inflation",
    "le taux de chômage des jeunes, tu peux m'en parler dans un paragraphe pour mon rapport ?",
    "écris un article sur le télétravail pour notre newsletter",
    "fais une présentation sur les publications de l'équipe",
    "résume cet article scientifique",
    "traduis le résumé de cette publication",
    "mets à jour l'adresse de facturation du client",
    "corrige l'adresse dans la signature de mon mail",
    "Corrige l'adresse 10 rue de Rivoli Paris dans le courrier",
    "la population cible de notre campagne marketing",
    "quelle est la population de notre fichier clients ?",
    "how do I count working days in Google Sheets?",
    "write an email telling the team about the bank holiday",
    "what is a call for tenders?",
    "what is inflation?",
    "draft a cover letter for a research position",
    "summarize this paper for me",
    "what's our churn rate since 2020?",
    # the user's own figures: never an official France series in their place (no country named either)
    "inflation de mes loyers depuis 2020",
    "le chômage dans mon équipe depuis 2015",
    "exportations de notre PME depuis 2010",
    "Inflation des salaires dans l'équipe depuis 2020",
    "the unemployment rate in my team since 2015",
    "le chômage depuis 2015",
    # a bare J+N counts calendar days: never a working-day card
    "Calcule J+30 sur la facture du 3 décembre",
    "échéance à J+45 à partir du 10 janvier",
    # the user's leave, contract or project: a holiday calendar does not answer it
    "combien de jours ouvrés de congés me reste-t-il ?",
    "how many working days of leave do I have left?",
    "combien de jours ouvrés dans mon contrat ?",
    "Combien de jours ouvrés reste-t-il avant la fin du projet ?",
    # a task on the user's text (translate, summarise, proofread, lay out): the data words are content
    "Translate into French: public holidays in Germany in 2027",
    "Traduis en anglais : jours fériés en Espagne 2027",
    "Translate this: unemployment in Spain since 2010",
    "Summarize: inflation in the euro area since 2020",
    "Corrige l'orthographe : l'inflation en France depuis 2020 a ete forte",
    "Mets en forme : PIB de la France et du Japon depuis 2000",
    "Proofread: GDP of Germany since 2000",
    # school holidays as content, a trip, an activity or the user's own leave: never the school calendar card
    "rédige un mail aux parents pour annoncer les vacances de la Toussaint",
    "fais un tableau des vacances scolaires de l'équipe",
    "où partir pendant les vacances scolaires de février ?",
    "idées d'activités pour les enfants pendant les vacances de la Toussaint zone A",
    "je pars en vacances de Noël à la montagne",
    "c'est quoi les zones de vacances scolaires ?",
    "explique comment est fixé le calendrier scolaire",
    "combien de jours de vacances me reste-t-il ?",
    "Traduis en anglais : les vacances de février zone B commencent le 20 février",
    "write a note to parents about the school holidays",
    "ideas for a trip during the February school holidays",
    # the user's own bids: their history, not a BOAMP search
    "appels d'offres que nous avons perdus en 2025",
    "les appels d'offres qu'on a gagnés cette année",
    "our lost tenders in 2025",
]

# clear asks the parsers miss: router-only (router_data family "opendata_router"), never on the regex bench
OPENDATA_ROUTER_YES = [
    ("quand tombe l'Ascension en 2027 ?", "work_calendar", {"period": "2027"}),
    ("à quelle date reprennent les cours après les vacances d'hiver à Bordeaux ?", "work_calendar",
     {"period": "2027-02", "school": "Bordeaux"}),
    ("les enfants à Marseille ont-ils classe le 1er mars 2027 ?", "work_calendar",
     {"period": "2027-03-01", "school": "Aix-Marseille"}),
    ("fiche Wikipédia du Portugal", "lookup_entity", {"name": "Portugal"}),
    ("présente-moi l'Unesco en quelques lignes avec sa fiche", "lookup_entity", {"name": "Unesco"}),
    ("tell me about the Eiffel Tower", "lookup_entity", {"name": "Eiffel Tower"}),
    ("prix de l'électricité pour les entreprises en France depuis 2018", "get_statistics",
     {"indicator": "electricity", "places": "France", "since": "2018"}),
    ("créations d'entreprises en France ces deux dernières années", "get_statistics", {"indicator": "creations"}),
    ("y a-t-il des marchés publics de formation bureautique en ce moment ?", "find_tenders",
     {"query": "formation bureautique"}),
    ("quelles recherches récentes sur la pompe à chaleur ?", "find_papers", {"query": "pompe à chaleur"}),
    ("dans quel département est Vierzon ?", "find_commune", {"name": "Vierzon"}),
]  # fmt: skip


def _fold(v) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKD", str(v)).encode("ascii", "ignore").decode().lower()
    return " ".join(s.replace("'", " ").split())


def args_match(got: dict, want: dict) -> bool:
    if "school" in want:  # the same zones, whatever their spelling (« Réunion », « La Réunion »; « B », « zone B »)
        from birds.harness.tools.opendata.school import zones_of

        if "school" not in got or set(zones_of(str(got["school"]))[0]) != set(zones_of(want["school"])[0]):
            return False
        want = {k: v for k, v in want.items() if k != "school"}
    return all(k in got and _fold(got[k]) == _fold(v) for k, v in want.items())


def started(item) -> bool:
    """The open-data parser starts the expected call (tool and the listed arguments)."""
    from birds.harness import opendata_intents

    q, tool, want = item
    found = opendata_intents.detect(q, False, "en" if _en(q) else "fr", today=TODAY)
    return bool(found and found[0].args and found[0].tool == tool and args_match(found[0].args, want))


def touched(q: str) -> bool:
    """Any open-data call started (a "no" must start none)."""
    from birds.harness import opendata_intents

    # get_quote is the market family's (bench_finance.py), route_travel the road routes' (bench_route.py),
    # find_demarche the Service-Public fiches' (bench_demarches.py, with its own cross family)
    return any(i.args and i.tool not in ("get_quote", "route_travel", "find_demarche")
               for i in opendata_intents.detect(q, False, "en" if _en(q) else "fr", today=TODAY))  # fmt: skip


def _en(q: str) -> bool:
    from birds.harness.agent import detect_lang

    return detect_lang(q) == "en"


# the router's veto of the papers family (opendata_route.veto_reason): the model picked find_papers, the request
# names a scholarly word (yes) or only a web search, a news article, a « publié » (no). Live 04/12/2026: « Relance la
# recherche … Star Academy et ses audiences cette année » showed a 6-paper OpenAlex card.
PAPERS_VETO_YES = [
    "articles scientifiques sur les batteries sodium-ion",
    "publications récentes sur le microbiote intestinal",
    "quelles recherches récentes sur la pompe à chaleur ?",
    "des études sur le jeûne intermittent",
    "research on sleep deprivation and memory",
    "find papers on CRISPR gene editing",
    "les travaux de recherche sur le graphène",
    "thèses sur la permaculture",
    "littérature scientifique sur le télétravail",
    "vérifie ce DOI 10.1038/nature14539",
    # the field's own phrasings (review 04/12/2026: vetoed by the first rewrite)
    "Quoi de neuf dans la recherche sur Alzheimer ?",
    "État de la recherche sur la fusion nucléaire",
    "Les derniers articles de Yann LeCun",
    "Qu'est-ce qui a été publié sur le covid long ?",
    "What does the research say about intermittent fasting?",
    "les articles publiés par Hinton en 2024",
    "où en est la recherche sur le cancer du pancréas ?",
]
PAPERS_VETO_NO = [
    "Relance la recherche sur la Star Academy et ses audiences cette année",
    "Relance la recherche, je veux Star Academy et ses audiences cette année",
    "fais une recherche sur la Star Academy",
    "fais des recherches sur les audiences de TF1",
    "quelles sont les audiences publiées par Médiamétrie hier ?",
    "lis cet article du Monde sur la réforme des retraites",
    "trouve des articles sur le match d'hier",
    "how it works, the new iPhone",
    "search the web for Star Academy ratings",
    "nouvelle recherche : prix du gazole",
    "refais la recherche sur le gazole",
    "lance une nouvelle recherche sur les audiences",
    "explique la photosynthèse",
    "c'est quoi une hypothèse",
    "prix d'une prothèse dentaire",
]


def papers_allowed(q: str) -> bool:
    """The router's find_papers call survives the veto."""
    from birds.harness import opendata_route
    from birds.harness.router import Call

    return not opendata_route.veto_reason(Call("find_papers", {"query": "x"}), q)
