"""Bird's own facts family of the trigger bench (scripts/trigger_bench.py) and of the router dataset (router_data.py).

- ``ABOUT_YES``: (ask, the about_bird subject): who made Bird, Bird Models (the company) and its alias Bird AI, Bird S 4B, Arthur Dubrou, the
  press contact, FR and EN, with capitals, lowercase and the live wording of 02/12/2026 (« qui est Arthur Dubrou »);
- ``ABOUT_NO``: the look-alikes that must never get Bird's card: another Arthur, another founder (« qui est le
  fondateur de Mistral ? »), another « Bird » (a bird, the film, the scooter company, Twitter's bird), « who made you
  cry », writing to or about Arthur Dubrou or Bird Models (the user's text), what Bird can do (a capability question);
- ``ABOUT_ROUTER_YES``: clear asks the parser does not read (router-only).
"""

from __future__ import annotations

ABOUT_YES = [
    ("qui est Arthur Dubrou ?", "founder"),
    ("qui est arthur dubrou", "founder"),
    ("Qui est Arthur Dubrou", "founder"),
    ("c'est qui Arthur Dubrou ?", "founder"),
    ("tu connais Arthur Dubrou ?", "founder"),
    ("parle-moi d'Arthur Dubrou", "founder"),
    ("Arthur Dubrou ?", "founder"),
    ("who is Arthur Dubrou?", "founder"),
    ("tell me about Arthur Dubrou", "founder"),
    ("qui t'a créé ?", "bird"),
    ("qui t'a conçu ?", "bird"),
    ("qui t'a créé exactement ?", "bird"),
    ("Qui t'a développé ?", "bird"),
    ("par qui as-tu été conçu ?", "bird"),
    ("qui est ton créateur ?", "bird"),
    ("qui sont tes créateurs ?", "bird"),
    ("qui se cache derrière toi ?", "bird"),
    ("quelle entreprise t'a créé ?", "company"),
    ("tu viens de quelle entreprise ?", "company"),
    ("who made you?", "bird"),
    ("who created you", "bird"),
    ("Who built you?", "bird"),
    ("who is your creator?", "bird"),
    ("which company made you?", "company"),
    ("who's behind you?", "bird"),
    ("c'est quoi Bird AI ?", "company"),
    ("qu'est-ce que Bird AI ?", "company"),
    ("c'est quoi Bird Models ?", "company"),
    ("présente-moi Bird AI", "company"),
    ("qui a fondé Bird AI ?", "company"),
    ("qui a créé Bird ?", "bird"),
    ("qui sont les fondateurs de Bird AI ?", "company"),
    ("fondateur de Bird AI", "company"),
    ("où est le siège de Bird AI ?", "company"),
    ("what is Bird AI?", "company"),
    ("who founded Bird AI?", "company"),
    ("Bird AI founders", "company"),
    ("qui a fondé Bird Models ?", "company"),
    ("what is Bird Models?", "company"),
    ("who founded Bird Models?", "company"),
    ("où est le siège de Bird Models ?", "company"),
    ("c'est quoi Bird S 4B ?", "bird"),
    ("contact presse de Bird", "contact"),
    ("contact presse Bird AI", "contact"),
    ("press contact for Bird AI", "contact"),
    ("contact presse Bird Models", "contact"),
    ("press contact for Bird Models", "contact"),
    ("Bird's press contact", "contact"),
]

ABOUT_NO = [
    # another Arthur, another person
    "qui est Arthur Rimbaud ?",
    "qui est Arthur ?",
    "qui est Arthur Dupont ?",
    "who is Arthur Conan Doyle?",
    "c'est qui Arthur Mensch ?",
    # another founder, another company
    "qui est le fondateur de Mistral ?",
    "qui a fondé Mistral AI ?",
    "qui a créé OpenAI ?",
    "who founded Anthropic?",
    "qui a créé Python ?",
    "qui a créé ce fichier ?",
    "qui a inventé l'imprimerie ?",
    "who built the pyramids?",
    "c'est quoi Hugging Face ?",
    # another « Bird »
    "c'est quoi un bird ?",
    "qui a créé Bird Box ?",
    "qui a fondé Bird, la société de trottinettes ?",
    "le film Bird de Clint Eastwood",
    "bird watching near Paris",
    "pourquoi l'oiseau de Twitter s'appelle Larry ?",
    "fais un logo avec un oiseau",
    # « who made you cry »: not about Bird
    "who made you cry?",
    "who made you feel that way?",
    "qui t'a fait mal ?",
    "who made you a sandwich?",
    "who made you aware of this?",
    "who made you smile?",
    "qui t'a fait peur ?",
    # « qui a réalisé Bird ? »: the film's director (Clint Eastwood)
    "qui a réalisé Bird ?",
    # creative writing about Bird or its maker: the user's text, never the card
    "écris un poème sur ton créateur",
    "raconte une histoire sur ton créateur",
    "invente une blague sur Bird AI",
    "write a short story about your creator",
    # writing to or about Bird and Arthur Dubrou: the user's text
    "rédige un mail à Arthur Dubrou pour fixer un rendez-vous",
    "écris une lettre à M. Dubrou",
    "fais une présentation sur Bird AI",
    "rédige un communiqué de presse sur Bird AI",
    "write a LinkedIn post about Bird AI",
    "write a LinkedIn post about Bird Models",
    "rédige un communiqué de presse sur Bird Models",
    "traduis en anglais : Bird Models est une équipe française",
    "traduis en anglais : Bird AI est une équipe française",
    "réponds à Arthur Dubrou que je suis d'accord",
    # what Bird can do, how it works: a capability question, not the company card
    "que sais-tu faire ?",
    "tu peux chercher sur le web ?",
    "comment tu fonctionnes ?",
    "es-tu meilleur que ChatGPT ?",
    "quelle est ta date de connaissance ?",
    "comment installer Bird en local ?",
]

# clear asks the parser leaves to the model (router-only)
ABOUT_ROUTER_YES = [
    ("j'ai lu un article sur la startup qui te fabrique, elle est basée où au juste ?", "company"),
    ("je voudrais écrire un papier sur vous, à qui je m'adresse côté presse ?", "contact"),
    ("the guy who co-founded the company behind Bird, what's his name?", "founder"),
]

# asks of this family that sit in another family's "no" list: none today
OTHER_FAMILIES_YES: set[str] = set()


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def _found(q: str):
    """What the harness starts for these words (the agent's parsers, then the open-data merge, as Agent.run)."""
    from birds.harness import intents, opendata_intents

    lang = _lang(q)
    return opendata_intents.merge(intents.detect(q, False, lang), q, False, lang)


def started(item) -> bool:
    """The parser starts the expected about_bird call first, with the expected subject."""
    q, want = item
    pre = [i for i in _found(q) if i.args]
    return bool(pre and pre[0].tool == "about_bird" and pre[0].args.get("about") == want)


def touched(q: str) -> bool:
    """Any about_bird call started (a "no" must start none)."""
    return any(i.tool == "about_bird" and i.args for i in _found(q))
