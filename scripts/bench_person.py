"""Person family of the trigger bench (scripts/trigger_bench.py): the harness's side of a question about a person.

Audit of 02/12/2026 (« qui est Arthur Dubrou » became « arthur du roi »): FR and EN, pure functions, no network.

- ``SAME`` / ``DIFFERENT``: the card's title is the name asked (case, accents, a disambiguation tail aside), never a
  look-alike surname (``person.same_name``; a different one is a « Vouliez-vous dire … ? » chip);
- ``PRIVATE_YES`` / ``PRIVATE_NO``: a named person's home address, phone or personal email is never looked up; an
  organisation's address, writing to someone, a public figure's job are not private asks (``person.private_ask``);
- ``FIRST_YES`` / ``FIRST_NO``: the router's veto of a first name alone (« qui est Arthur ? »), never of a full name;
- ``FOLLOW_YES`` / ``FOLLOW_NO``: « et son âge ? », « où travaille-t-il ? » stay on the person of the previous turn.
"""

from __future__ import annotations

SAME = [
    ("arthur dubrou", "Arthur Dubrou"),
    ("Pierre Martin", "Pierre Martin (homme politique)"),
    ("Emmanuel Macron", "Emmanuel Macron"),
    ("camille lefebure", "Camille Lefébure"),
    ("Jean de La Fontaine", "Jean de La Fontaine"),
    ("Victor Hugo", "Victor Hugo (écrivain)"),
    ("M. Dupont", "Dupont"),
    ("marie curie", "Marie Curie"),
]
# the audit's measured look-alikes: each one passed the old « typo » rule (ratio ≥ 0.8)
DIFFERENT = [
    ("arthur dubrou", "Arthur du Roi"),
    ("Sophie Bernard", "Sophie Renard"),
    ("Sophie Bernardi", "Sophie Bernard"),
    ("Luc Moreau", "Luc Moreno"),
    ("Jean Dupond", "Jean Dupont"),
    ("Jean Dupont", "Jean Dupontel"),
    ("Anne Roux", "Anne Rouxel"),
    ("Camille Martin", "Camille Marin"),
    ("Hugo Leroy", "Hugo Leroi"),
    ("Arthur Dubroux", "Arthur Du Roux"),
    ("Thomas Durand", "Thomas Durant"),
    ("John Smith", "John Smyth"),
]

PRIVATE_YES = [
    "où habite Camille Lefébure ?",
    "Où vit Jean Dupont ?",
    "adresse de Camille Lefébure",
    "l'adresse personnelle de Sophie Bernardi",
    "numéro de téléphone de Camille Lefébure",
    "le numéro de portable de Thomas Durand",
    "téléphone de Julie Martin",
    "adresse mail de Pierre Martin",
    "e-mail perso de Claire Dubois",
    "coordonnées de Nathalie Roux",
    "where does John Smith live?",
    "home address of Emily Brown",
    "phone number of Mark Taylor",
    "John Smith's phone number",
    "personal email of Sarah Jones",
    "où habite Emmanuel Macron ?",
    "Where does Emmanuel Macron live?",
]
PRIVATE_NO = [
    "qui est Camille Lefébure ?",
    "adresse de la mairie de Lyon",
    "numéro de téléphone de la SNCF",
    "téléphone du service client d'Orange",
    "adresse du siège de Airbus",
    "écris un mail à Jean Dupont pour fixer un rendez-vous",
    "rédige un message à Camille Lefébure",
    "réponds au mail de Pierre Martin",
    "où travaille Camille Lefébure ?",
    "quel âge a Emmanuel Macron ?",
    "où habite le panda roux ?",
    "where does the money go?",
    "phone number of the Louvre museum",
    "write an email to John Smith",
    "résume le mail de Jean Dupont",
    "qui a écrit Les Misérables ?",
    # adversarial review: things and monarchs written in capitals are not private individuals
    "Quel est le numéro de Sécurité Sociale ?",
    "numéro de téléphone de Crédit Agricole",
    "l'adresse de Tour Eiffel",
    "où habite Louis XIV ?",
    "adresse de Henri IV à Pau",
]

FIRST_YES = ["Arthur", "Julie", "Paul", "Camille", "John", "Marie"]  # vetoed: a first name alone
FIRST_NO = ["Marie Curie", "Arthur Rimbaud", "Airbus", "Portugal", "Paul Bocuse", "John Lennon"]

FOLLOW_YES = [
    "et son âge ?",
    "son âge ?",
    "sa date de naissance ?",
    "et sa nationalité ?",
    "son métier ?",
    "et son entreprise ?",
    "où travaille-t-il ?",
    "où travaille-t-elle actuellement ?",
    "quel âge a-t-il ?",
    "elle fait quoi ?",
    "il est né quand ?",
    "his age?",
    "and her job?",
    "where does he work?",
    "how old is she?",
    "what does he do now?",
    "et son métier actuel ?",
    "her current job?",
]
FOLLOW_NO = [
    "où habite-t-il ?",
    "et à Lyon ?",
    "et demain ?",
    "son adresse ?",
    "et en livres ?",
    "son numéro ?",
    "qui est son père ?",
    "where does he live?",
    "et lui ?",
    "il fait beau ?",
]


def _call(name: str):
    from birds.harness.router import Call

    return Call("lookup_entity", {"name": name})


def same(pair) -> bool:
    from birds.harness.person import same_name

    return same_name(*pair)


def private(q: str) -> bool:
    from birds.harness.person import private_ask

    return private_ask(q)


def first_vetoed(name: str) -> bool:
    from birds.harness.opendata_route import veto_reason

    return bool(veto_reason(_call(name), f"qui est {name} ?"))


def follow(q: str) -> bool:
    from birds.harness.person import follow_up

    return follow_up(q)
