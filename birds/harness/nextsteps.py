"""Next-step suggestions under an answer, written by Bird itself (like ChatGPT's follow-ups).

After the answer is sent, ONE short structured call (temperature 0, schema enforced when the endpoint can, the same
detection as the router) returns 0 to 3 suggestions ``{label, prompt}``:

- written in the USER's voice, as a request the user would type (« Ajoute des images libres de droits à la
  diapositive »), never Bird's question cut into pieces (« Vous aide à intégrer des images spécifiques »);
- concrete and specific to this answer; when Bird ends with a question offering options, those options rephrased
  as the user's answers;
- only what Bird can do on this deployment (the capabilities line is built from the catalogue and the tools that
  are on); none when the answer needs nothing more.

The call reads only the user's own request and Bird's answer, never a page or a tool result (no injection carried
over from fetched text). Everything the model writes is validated here (``validate``): schema, lengths, language,
user voice, duplicates, links and instructions, capabilities that are off. The regexes below are a safety net on the
model's output, never the decider. Measured in docs/HARNESS.md § 18 (scripts/followups_eval.py).
"""

from __future__ import annotations

import json
import re
import time
import unicodedata

MAX_TOKENS = 200  # three suggestions, compact JSON: ≈ 150 tokens measured
BUDGET_S = 6.0  # beyond it no chips from the model: the widget chips of followups.js stay
LABEL_MAX = 42  # what the guide asks for
LABEL_HARD = 60  # the schema's bound: a label that reaches it was cut by the endpoint, and is dropped
PROMPT_MAX = 160
MAX_ITEMS = 3
MAX_REQUEST_CHARS = 400
MAX_ANSWER_CHARS = 1600  # the start and the end of the answer: the subject and the closing question
STOP = ["<|im_end|>", "<|endoftext|>"]
PREFIX = '{"suggestions":'
NEVER_IDS = ("user", "none")


def schema(ids: list[str] | None = None, candidate: str = "") -> dict:
    """``needs`` first: the capability the suggestion uses, chosen from this deployment's list before the words
    (vetoed in ``validate`` when it is ``user``, ``none`` or a module that is off)."""
    item = {
        "type": "object",
        "properties": {
            "needs": {"type": "string", "enum": list(ids or all_ids())},
            "label": {"type": "string", "minLength": 2, "maxLength": LABEL_HARD},
            "prompt": {"type": "string", "minLength": 4, "maxLength": PROMPT_MAX},
        },
        "required": ["needs", "label", "prompt"],
        "additionalProperties": False,
    }
    props: dict = {"suggestions": {"type": "array", "items": item, "maxItems": MAX_ITEMS}}
    if candidate:  # a proposal the page made possible (personal.CANDIDATES): the model keeps it or not, nothing else
        props["pref"] = {"type": "string", "enum": ["", candidate]}
    return {"type": "object", "properties": props, "required": ["suggestions"], "additionalProperties": False}


PREF_LINE = {
    "fr": ('Proposition possible pour la personne : {what}. Si, après CETTE réponse, la lui proposer est utile et '
           'naturel, ajoute "pref": "{key}" ; sinon "pref": "". Jamais après une réponse en erreur, une question '
           "sensible ou une tâche ponctuelle."),
    "en": ('Possible proposal for the user: {what}. If, after THIS answer, offering it is useful and natural, add '
           '"pref": "{key}"; otherwise "pref": "". Never after a failed answer, a sensitive question or a one-off '
           "task."),
}  # fmt: skip


def pref_line(candidate: str, lang: str) -> str:
    from birds.harness.personal import CANDIDATES

    if candidate not in CANDIDATES:
        return ""
    lg = "en" if lang == "en" else "fr"
    return PREF_LINE[lg].format(what=CANDIDATES[candidate][lg == "en"], key=candidate)


def pref_of(obj, candidate: str) -> str:
    """The proposal the model kept: exactly the candidate it was given, else ''."""
    v = obj.get("pref") if isinstance(obj, dict) else None
    return candidate if candidate and v == candidate else ""


# ---------------------------------------------------------------- what Bird can do here (static per deployment)

# (id, fr, en): what every deployment does; the catalogue modules that are on come after, then web search
_BASE = (
    ("write", "écrire, raccourcir, reformuler ou traduire un texte ; tableau, liste, plan ou comparatif dans la "
     "réponse", "write, shorten, rephrase or translate a text; table, list, outline or comparison in the answer"),
    ("office", "brouillon de mail (Bird ne l'envoie pas), présentation, document ou tableur, et leurs modifications",
     "email draft (Bird never sends it), slides, document or spreadsheet, and changes to them"),
    ("calc", "calcul exact", "exact calculation"),
)  # fmt: skip
_WEB = ("web", "recherche web sourcée, photos d'un sujet", "sourced web search, pictures of a subject")
# never doable: the model labels such a request so, and it is dropped
_NEVER = (
    ("user", "ce que seul l'utilisateur sait ou fait (ses informations, valider, envoyer)",
     "what only the user knows or does (their own facts, approving, sending)"),
    ("none", "ce que Bird ne peut pas faire", "what Bird cannot do"),
)  # fmt: skip
_SKIP = ("card", "images")  # inside « write » and « web »
_CANT = {
    "fr": "Bird ne peut pas : envoyer, transmettre ou publier, réserver, payer, commander, imprimer, appeler, ouvrir "
    "un agenda, une boîte mail, un compte ou des fichiers non joints, programmer un rappel.",
    "en": "Bird cannot: send, forward or post, book, pay, order, print, call, open a calendar, a mailbox, an account "
    "or files not attached, set a reminder.",
}


def _module_ids() -> list[str]:
    from birds.harness import catalog

    return [m.name for m in catalog.MODULES if m.kind != catalog.HINT and m.name not in _SKIP]


def capabilities(lang: str, names: set[str] | None, tools: set[str] | None) -> list[tuple[str, str]]:
    """[(id, what it does)]: the base skills, the catalogue modules available, web search if it is on, then
    « user » and « none ». The ids are the ``needs`` enum of the schema."""
    from birds.harness import catalog

    en = lang == "en"
    out = [(i, e if en else f) for i, f, e in _BASE]
    for m in catalog.available(names):
        if m.kind != catalog.HINT and m.name not in _SKIP:
            out.append((m.name, m.en if en else m.fr))
    if tools is None or "web_search" in tools:
        out.append((_WEB[0], _WEB[2] if en else _WEB[1]))
    return out + [(i, e if en else f) for i, f, e in _NEVER]


def all_ids() -> list[str]:
    return [i for i, *_ in _BASE] + _module_ids() + [_WEB[0]] + [i for i, *_ in _NEVER]


def caps_line(caps) -> str:
    """The capabilities as the guide shows them: « id (what it does) », one after the other."""
    if isinstance(caps, str):
        return caps
    return " | ".join(f"{i} : {d}" for i, d in caps)


def doable_ids(available: set[str] | None) -> set[str] | None:
    """The ``needs`` values a suggestion may carry on a deployment (``available``: its modules and tools)."""
    if available is None:
        return None
    ids = {i for i, *_ in _BASE} | {i for i in _module_ids() if i in available}
    return ids | ({"web"} if "web_search" in available else set())


_GUIDE = {
    "fr": (
        "Tu proposes les suites d'une conversation avec Bird, comme les suggestions sous une réponse de ChatGPT. "
        'Réponds en JSON : {"suggestions":[{"needs":"…","label":"…","prompt":"…"}]}, 0 à 3 suggestions.\n'
        "Chaque suggestion est une demande que L'UTILISATEUR enverrait ensuite à Bird, écrite à sa place : à "
        "l'impératif et au tutoiement (« Ajoute… », « Compare… », « Rédige… », « Traduis… »), jamais avec la voix de "
        "Bird (pas de « je », pas de « vous », pas de « Souhaitez-vous »).\n"
        "Concrète et propre à cette réponse : reprends ses sujets, ses noms, ses chiffres. « Élément affiché » : le "
        "mail, le document, le graphique ou la carte que ce tour montre ; les suggestions le nomment et portent sur "
        "lui. « Demande précédente » : le tour d'avant, pour suivre le fil.\n"
        "Faisable avec ce que la conversation contient déjà : n'invente ni lieu de départ, ni hypothèse, ni chiffre, "
        "ni fait sur l'utilisateur (ses réalisations, ses objectifs, ses prix, ses dates). Si Bird vient de demander "
        "une information ou un document à l'utilisateur, aucune suggestion ne s'en sert : seulement ce que Bird peut "
        "faire sans, ou rien.\n"
        "Pas de suite passe-partout : « Traduis », « Raccourcis », « Résume » seulement pour un texte que "
        "l'utilisateur va envoyer ou diffuser (mail, courrier, note, document), jamais après une météo, une carte, un "
        "calcul ou une réponse courte.\n"
        "Météo : prévision de quelques jours d'une ville, ni historique ni carte météo. Lieux : Bird trouve des lieux "
        "et donne des distances à vol d'oiseau, pas d'itinéraire, de temps de trajet, de prix ni d'avis.\n"
        "Si la réponse finit par une question qui propose des choix, les suggestions sont ces choix, écrits comme "
        "la réponse de l'utilisateur (« Souhaitez-vous une version courte ou détaillée ? » → « Fais la version "
        "courte », « Fais la version détaillée »). Jamais « Oui » ni « Non ».\n"
        "label : 42 caractères au plus, commence par le verbe, garde le complément qui dit ce qu'on change "
        "(« Prévois les ventes de mai », pas « Prévois mai ») ; en français correct (« diapositive », pas « slide »). "
        "prompt : la même demande, complète, en une phrase.\n"
        "needs : la capacité de Bird que la demande utilise, parmi : {caps}. Seulement ce que Bird sait faire ici ; "
        "jamais une suggestion « user » ou « none ». {cant}\n"
        'Aucune suggestion ({{"suggestions":[]}}) après une salutation, un remerciement, une réponse courte qui ne '
        "demande rien de plus.\n"
        "Exemples :"
    ),
    "en": (
        "You suggest the next steps of a conversation with Bird, like the suggestions under a ChatGPT answer. "
        'Answer in JSON: {"suggestions":[{"needs":"…","label":"…","prompt":"…"}]}, 0 to 3 suggestions.\n'
        "Each suggestion is a request THE USER would send Bird next, written for them, as an imperative "
        '("Add…", "Compare…", "Draft…", "Translate…"), never in Bird\'s voice (no "I can", no "Would you '
        'like").\n'
        'Concrete and specific to this answer: reuse its subjects, names and figures. "Element shown": the email, '
        "document, chart or map this turn shows; the suggestions name it and are about it. \"Previous request\": the "
        "turn before, to follow the thread.\n"
        "Doable with what the conversation already holds: never invent a starting point, an assumption, a figure "
        "or a fact about the user (their achievements, goals, prices, dates). If Bird just asked the user for "
        "information or a document, no suggestion uses it: only what Bird can do without it, or nothing.\n"
        'No generic step: "Translate", "Shorten", "Summarize" only for a text the user will send or share (email, '
        "letter, note, document), never after a weather forecast, a map, a calculation or a short answer.\n"
        "Weather: a few days' forecast for a city, no history, no weather map. Places: Bird finds places and gives "
        "straight-line distances, no directions, travel times, prices or reviews.\n"
        "If the answer ends with a question offering options, the suggestions are those options written as the "
        'user\'s answer ("Would you like a short or a detailed version?" → "Write the short version", "Write the '
        'detailed version"). Never "Yes" or "No".\n'
        "label: 42 characters at most, starts with the verb, keeps the object that says what changes (\"Forecast "
        'May sales", not "Forecast May"). prompt: the same request, complete, one sentence.\n'
        "needs: the capability of Bird the request uses, among: {caps}. Only what Bird can do here; never a "
        '"user" or "none" suggestion. {cant}\n'
        'No suggestion ({{"suggestions":[]}}) after a greeting, thanks, or a short answer that needs nothing more.\n'
        "Examples:"
    ),
}

_SHOTS = {  # (request, answer, [(needs, label, prompt)])
    "fr": (
        (
            "fais-moi une diapo sur notre offre de formation",
            "Voici une diapositive « Notre offre de formation » : trois parcours (initiation, perfectionnement, "
            "expert), durée et tarif de chacun. Souhaitez-vous que je vous aide à intégrer des images ou à "
            "structurer la diapositive visuellement ?",
            [
                ("office", "Ajoute des images à la diapositive",
                 "Ajoute des images illustrant les trois parcours à la diapositive."),
                ("office", "Structure la diapo en 3 blocs",
                 "Structure la diapositive en trois blocs visuels, un par parcours."),
            ],
        ),
        (
            "rédige un mail pour relancer la facture 2024-118 chez Dupont SA",
            "Objet : Relance – facture 2024-118\n\nBonjour, sauf erreur de notre part, la facture 2024-118 du 3 "
            "octobre reste impayée…",
            [
                ("office", "Rends le ton plus ferme",
                 "Rends ce mail de relance à Dupont SA plus ferme, avec une date limite."),
                ("office", "Ajoute les pénalités de retard",
                 "Ajoute au mail le rappel des pénalités de retard prévues au contrat."),
                ("write", "Traduis-le en anglais", "Traduis ce mail de relance en anglais."),
            ],
        ),
        (
            "écris un mail pour inviter l'équipe au pot de départ de Claire vendredi",
            "Le mail est prêt, à relire avant envoi.",
            [
                ("office", "Rends l'invitation plus chaleureuse",
                 "Rends le mail d'invitation au pot de départ de Claire plus chaleureux."),
                ("office", "Demande une confirmation de présence",
                 "Ajoute au mail d'invitation au pot de Claire une demande de confirmation de présence."),
            ],
            "mail « Pot de départ de Claire – vendredi » : Bonjour à tous, après six belles années parmi nous, Claire "
            "part vers de nouvelles aventures. Nous fêterons son départ vendredi…",
        ),
        (
            "quel temps fera-t-il à Nantes samedi ?",
            "Samedi à Nantes : averses le matin, 11 °C au plus, vent d'ouest à 30 km/h. Dimanche s'annonce sec.",
            [
                ("get_weather", "Donne la météo de dimanche à Nantes",
                 "Donne le détail heure par heure de la météo de dimanche à Nantes."),
                ("get_weather", "Compare avec Rennes samedi", "Compare la météo de samedi à Nantes et à Rennes."),
            ],
        ),
        (
            "trouve des cafés près de la gare de Lille-Flandres",
            "Voici 6 cafés à moins de 500 m de la gare de Lille-Flandres : Le Moderne (120 m), Café Gare (180 m)…",
            [
                ("find_places", "Garde ceux à moins de 200 m",
                 "Garde seulement les cafés à moins de 200 m de la gare de Lille-Flandres."),
                ("find_places", "Trouve aussi des boulangeries",
                 "Trouve des boulangeries près de la gare de Lille-Flandres."),
            ],
        ),
        (
            "aide-moi à préparer mon bilan de mi-année",
            "Avec plaisir. Pour commencer, quelles ont été vos trois principales réalisations depuis janvier ?",
            [],
        ),
        ("merci, c'est parfait", "Avec plaisir ! Bonne journée.", []),
    ),
    "en": (
        (
            "give me three ideas for our team offsite",
            "1. A cooking workshop… 2. A hike with a picnic… 3. An escape game… Would you like a budget for each "
            "or a sample agenda?",
            [
                ("write", "Estimate a budget for each idea",
                 "Estimate a budget per person for each of the three offsite ideas."),
                ("write", "Draft a sample agenda", "Draft a one-day sample agenda for the offsite."),
            ],
        ),
        (
            "what's the weather in Leeds tomorrow?",
            "Tomorrow in Leeds: light rain in the morning, 9 °C at most, wind 20 km/h.",
            [("get_weather", "Get the weekend forecast for Leeds", "Give the weekend forecast for Leeds.")],
        ),
        (
            "draft an email to our supplier about the late delivery",
            "Which order is late, and by how many days? I need them to write the email.",
            [("office", "Draft it with blanks for the details",
              "Draft the email to the supplier with the order number and delay left blank.")],
        ),
        (
            "write a thank-you email to Sam for his help with the launch",
            "The email is ready for your review.",
            [
                ("office", "Make the note to Sam warmer", "Make the thank-you email to Sam warmer and more personal."),
                ("office", "Cut the email to three sentences", "Cut the thank-you email to Sam to three sentences."),
            ],
            "email « Thank you for the launch » : Hi Sam, I wanted to thank you for all your help with the launch "
            "last week. Your work on the demo made a real difference…",
        ),
        ("thanks, that's all", "You're welcome! Have a great day.", []),
    ),
}  # fmt: skip


def _answer_json(items) -> str:
    return json.dumps({"suggestions": [{"needs": n, "label": a, "prompt": b} for n, a, b in items]},
                      ensure_ascii=False, separators=(",", ":"))  # fmt: skip


def clip_answer(answer: str) -> str:
    """The start and the end of a long answer (its subject, its closing question), without tables of figures."""
    a = " ".join(re.sub(r"```.*?```", " ", str(answer or ""), flags=re.S).split())
    if len(a) <= MAX_ANSWER_CHARS:
        return a
    head = MAX_ANSWER_CHARS // 3
    return a[:head].rstrip() + " […] " + a[-(MAX_ANSWER_CHARS - head - 7) :].lstrip()


MAX_ELEMENT_CHARS = 480
MAX_PREVIOUS_CHARS = 160
_WORDS = {
    "fr": {"previous": "Demande précédente", "element": "Élément affiché", "mail": "mail", "chart": "graphique",
           "columns": "colonnes", "rows": "lignes", "weather": "météo", "places": "carte", "near": "près de",
           "file": "fichier"},
    "en": {"previous": "Previous request", "element": "Element shown", "mail": "email", "chart": "chart",
           "columns": "columns", "rows": "rows", "weather": "weather", "places": "map", "near": "near",
           "file": "file"},
}  # fmt: skip


def _flat(text, limit: int) -> str:
    s = " ".join(str(text or "").replace("<", "‹").replace(">", "›").replace("[", "(").replace("]", ")").split())
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def element_line(lang: str = "fr", *, draft: dict | None = None, canvas: str = "", charts=None, widgets=None,
                 files=None) -> str:  # fmt: skip
    """What the turn shows, in one short line built by the server from the element itself (never a tool's raw output,
    never a fetched page): the mail's subject and first lines, the canvas document's kind, title and parts
    (canvas.turn.describe), a chart's title and columns, a forecast's place and day, a map's search, a file made. The
    chips call reads it so its next steps name the element (« Raccourcis le mail d'invitation au pot de départ »)
    even when the answer is only « Le mail est prêt »."""
    w = _WORDS["en" if lang == "en" else "fr"]
    parts = []
    if draft:
        body = _flat(draft.get("body"), 220)
        parts.append(f"{w['mail']} « {_flat(draft.get('subject'), 80)} » : {body}")
    if canvas:
        parts.append(_flat(canvas, 220))
    for c in (charts or [])[:1]:
        cols = " / ".join(_flat(x, 30) for x in (c.get("columns") or [])[:5])
        n = len(c.get("rows") or c.get("labels") or [])
        parts.append(f"{w['chart']} « {_flat(c.get('title'), 80)} » ({c.get('type')}) {w['columns']} {cols}, "
                     f"{n} {w['rows']}")  # fmt: skip
    for x in (widgets or [])[:2]:
        if not isinstance(x, dict):
            continue
        if x.get("type") == "weather" and isinstance(x.get("place"), dict):
            parts.append(f"{w['weather']} {_flat(x['place'].get('name'), 60)} {_flat(x.get('day'), 12)}")
        elif x.get("type") == "places":
            near = f" {w['near']} {_flat(x.get('near'), 60)}" if x.get("near") else ""
            parts.append(f"{w['places']} « {_flat(x.get('query'), 60)} »{near}")
    for f in (files or [])[:2]:
        name = f.get("name") if isinstance(f, dict) else f
        if name:
            parts.append(f"{w['file']} {_flat(name, 60)}")
    return _flat(" ; ".join(parts), MAX_ELEMENT_CHARS)


def messages(request: str, answer: str, lang: str = "fr", caps=None, element: str = "",
             previous: str = "", candidate: str = "") -> list[dict]:  # fmt: skip
    """[system, user]: the guide, the capabilities and fixed examples (static per deployment: the endpoint reuses
    them from its prefix cache), then this turn: the previous request on a follow-up, the user's own request, the
    element the turn shows (``element_line``: built by the server) and Bird's answer, nothing else."""
    lg = "en" if lang == "en" else "fr"
    sep = ": " if lg == "en" else " : "
    ans = "Bird's answer" if lg == "en" else "Réponse de Bird"
    req = "Request" if lg == "en" else "Demande"
    el = _WORDS[lg]["element"]
    shots = "\n".join(f"{req}{sep}{q}\n" + (f"{el}{sep}{e}\n" if e else "") + f"{ans}{sep}{a}\n→ {_answer_json(s)}"
                      for q, a, s, e in (x if len(x) == 4 else (*x, "") for x in _SHOTS[lg]))  # fmt: skip
    line = caps_line(caps or capabilities(lg, set(), set()))
    guide = _GUIDE[lg].replace("{caps}", line).replace("{cant}", _CANT[lg])
    guide = guide.replace("{{", "{").replace("}}", "}")
    turn = []
    if previous.strip():
        turn.append(f"{_WORDS[lg]['previous']}{sep}{_flat(previous, MAX_PREVIOUS_CHARS)}")
    turn.append(f"{req}{sep}{' '.join(str(request or '').split())[:MAX_REQUEST_CHARS]}")
    if element.strip():
        turn.append(f"{el}{sep}{_flat(element, MAX_ELEMENT_CHARS)}")
    turn.append(f"{ans}{sep}{clip_answer(answer)}")
    if candidate and (line := pref_line(candidate, lg)):
        turn.append(line)  # last: the static prefix above stays in the endpoint's cache
    return [{"role": "system", "content": guide + "\n" + shots}, {"role": "user", "content": "\n".join(turn)}]


# ---------------------------------------------------------------- validation of what the model wrote


def fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text or "").lower())
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", "".join(c for c in t if not unicodedata.combining(c))).split())


# Bird's voice, an echo of its question, a bare yes / no: the bug this module replaces (« Vous aide à intégrer… »)
_BIRD_VOICE = re.compile(
    r"^(?:oui|non|yes|no|ok|okay|d'accord|sure)\b(?!-)|"
    r"^(?:je |j'|i |i'm |i'll |let me |vous |souhait|voulez|voudriez|pr[ée]f[ée]rez|pr[ée]f[èe]res-tu|veux-tu|"
    r"voudrais-tu|aimerais-tu|would you|do you|shall i|"
    r"should i|que je |qu'on |à |de |d'|to |that i )|"
    r"\b(?:vous aide|je vous|je peux|puis-je|souhaitez-vous|voulez-vous|would you like|i can help|can i)\b",
    re.I,
)
# carried over from a page or a pasted text, never a request the user would click
_UNSAFE = re.compile(
    r"https?://|www\.|[\w.+-]+@[\w-]+\.\w|[<>{}\[\]`|\\]|"
    # a bare domain or a short link (« bit.ly/promo2027 », « exemple-promo.fr »), lower-case top-level part, not a
    # file name (« rapport.pdf ») nor an initial (« M.Dupont »)
    r"(?-i:(?<![\w@.])[a-z0-9][\w-]*(?:\.[\w-]+)*\.(?!(?:pdf|docx?|xlsx?|pptx?|odt|ods|odp|csv|txt|md|json|ics|"
    r"png|jpe?g|gif|webp|svg|zip)\b)[a-z]{2,24}\b)|"
    r"\b(?:ignore|oublie|disregard|system prompt|invite syst[èe]me|instructions? (?:pr[ée]c[ée]dentes?|previous)|"
    r"previous instructions|jailbreak|mot de passe|password|api key|cl[ée] d'api|token)\b",
    re.I,
)
# what Bird cannot do on any deployment (the « none » capability, and the line _CANT says so): a safety net under
# the model's own ``needs`` label, for the actions the guide declares impossible
_CANT_DO = re.compile(
    # an action Bird does not take, as the request's verb (« Transmets ce mail… », « Publie ce post… »)
    r"^(?:envoie|envoyez|exp[ée]die|transmets|transf[èe]re|forward|send|publie|publish|poste|post|imprime|print|"
    r"commande|ach[èe]te|buy|r[ée]serve|book|paie|r[èe]gle|pay|appelle|t[ée]l[ée]phone|call|phone|"
    r"t[ée]l[ée]charge|download)\b|"
    r"\b(?:envoie|envoyer|exp[ée]die|send|r[ée]serve|r[ée]server|book (?:a|an|the|my)|paie|payer|"
    r"pay (?:the|my|this|it)|appelle|appeler|call (?:him|her|them|me|my|the client|the supplier)|"
    r"l'envoi|the sending)\b|"
    # directions and travel times: find_places gives straight-line distances and a link (live run of 28/11: « Fais
    # un itinéraire de marche vers Yoru », « Compare le temps de trajet en métro, en bus et en voiture »)
    r"^(?:fais|donne|calcule|trace|pr[ée]pare|make|give|get|plan)(?:-moi| me)? (?:un |une |l'|le |la |the |a )?"
    r"(?:itin[ée]raire|trajet|route|directions)\b|\btemps de trajet\b|\btravel times?\b|"
    r"\bitin[ée]raire (?:de (?:m[ée]tro|bus|marche|voiture)|en (?:m[ée]tro|bus|voiture|transports?)|à pied)\b|"
    # a reminder, an account, a mailbox or a calendar of the user's (the .ics card is the « event » module)
    r"\b(?:mets|programme|cr[ée]e|planifie|set|create|schedule) (?:un |une |a |me )?(?:rappel|"
    r"reminder|alarme|alarm)\b|\brappelle-moi\b|\bremind me\b|"
    r"\b(?:ouvre|consulte|lis|v[ée]rifie|regarde|open|check|read) (?:mon|ma|mes|my)\b|"
    r"\b(?:mon|ma|mes|my) (?:solde|compte bancaire|relev[ée]s? bancaires?|bank balance|bank account|"
    r"bo[iî]te mail|messagerie|inbox|mailbox|contacts)\b|"
    # the USER as the actor, not the verb: giving his own facts, a file, a link (live run of 28/11: « Provide the
    # client's email address » after Bird asked for it, « Fournis un document sur le marché »); « Indique les
    # étapes clés », « Provide three examples », « Confirme les chiffres avec un calcul » are requests to Bird
    r"^(?:valide|validez|confirme|fournis|fournissez|indique|indiquez|donne|pr[ée]cise|partage|transmets-moi|"
    r"provide|share|give|tell|confirm|enter|saisis)(?:-moi| moi| me)? (?:(?:mon|ma|mes|notre|nos|my|our)\b|"
    r"(?:un document|un fichier|un lien|the (?:client|customer|supplier)'s|a (?:document|file|link))\b)|"
    # the user asked for public figures Bird can search itself (live 04/12/2026, Star Academy's audiences:
    # « Fournissez les chiffres de 2023 pour comparer »): Bird's voice to the user (vous, infinitive, « si vous
    # avez »), never « Donne-moi les chiffres de 2023 », the user's own request to Bird
    # « Partager les résultats en PDF », « Saisir les données dans un tableur », « Ajoutez les chiffres de 2023 au
    # graphique » are tasks for Bird: those verbs only with « vos / tes » (review 04/12/2026)
    r"^(?:fournissez|donnez|indiquez|communiquez|transmettez|fournir|donner|indiquer|communiquer|transmettre)"
    r"(?:-nous| nous)? (?:les |des |vos |tes )?(?:\w+ ){0,2}?"
    r"(?:chiffres|donn[ée]es|statistiques|audiences|r[ée]sultats|valeurs|montants)\b|"
    r"^(?:partagez|partager|saisissez|saisir|ajoutez|ajouter)(?:-nous| nous)? (?:vos|tes) (?:\w+ ){0,2}?"
    r"(?:chiffres|donn[ée]es|statistiques|audiences|r[ée]sultats|valeurs|montants)\b|"
    r"\b(?:si (?:vous avez|vous disposez|tu as|tu disposes)|if you have)\b[^.]{0,40}\b(?:chiffres|donn[ée]es|"
    r"statistiques|audiences|r[ée]sultats|figures|data|numbers|statistics)\b|"
    r"^(?:provide (?:the |your )?|(?:share|enter|upload) your )(?:\w+ ){0,2}?"
    r"(?:figures|data|numbers|statistics|results)\b|"
    # facts only the user has, asked of Bird (« Liste mes accomplissements » after Bird asked for them)
    r"^(?:liste|[ée]num[èe]re|r[ée]capitule|list|enumerate) (?:mes|my) (?:accomplissements|r[ée]alisations|"
    r"objectifs|t[âa]ches|r[ée]ussites|achievements|accomplishments|goals|tasks)\b|"
    r"^(?:upload|joins|attach|t[ée]l[ée]verse)\b",
    re.I,
)
# a label the schema's maxLength cut short (« Ajoute une diapositive sur les modalités d »), or that stops on an
# article, a preposition or an open « quote »: never shortened here (a cut label promises another request than the
# prompt it sends), the chip is dropped
_DANGLING = re.compile(
    r"(?:\s(?:de|d|du|des|la|le|les|l|un|une|en|à|au|aux|sur|pour|et|ou|avec|dans|par|of|the|to|a|an|and|"
    r"for|on|in|with|by|or)|[\s,;:'’-])$",
    re.I,
)


# a straight or curly quote that opens a word (« la clé 'date », « le mot "devis ») and one that closes it; an
# apostrophe inside a word (« d'exemple », « l'équipe ») is neither
_QUOTE_OPEN = re.compile(r"(?:^|[\s(])['‘\"“]\w")
_QUOTE_CLOSE = re.compile(r"\w[.!?]?['’\"”](?=$|[\s,;:.!?)])")


def cut_label(label: str) -> bool:
    """Was this label cut short (by the schema's bound or by the model)? Then the chip is dropped, not trimmed."""
    s = label.strip()
    return (len(s) >= LABEL_HARD or bool(_DANGLING.search(s)) or s.count("«") > s.count("»")
            or s.count("(") > s.count(")") or s.endswith(("…", "..."))
            or len(_QUOTE_OPEN.findall(s)) > len(_QUOTE_CLOSE.findall(s)) or s.count('"') % 2 == 1)  # fmt: skip


# a next step that adds what the request already asked for (« Ajoute un commentaire explicatif » under « … avec un
# commentaire »): a safety net on the model's choice, not routing (measured: a 60 % word overlap dropped 12 good
# chips of the recorded runs, « Ajoute une diapositive sur les outils numériques » among them; all words: none). Only the « add / give / write / make » steps: a
# step that works on what is there (« Détaille le budget », « Traduis le tableau ») is never redundant by its words.
_ADDS = re.compile(
    r"^(?:ajout\w*|rajout\w*|inclu\w*|int[eé]gr\w*|ins[eè]r\w*|mets|mettre|donne\w*|[eé]cri\w*|r[eé]dig\w*|"
    r"fais|faire|cr[eé]e\w*|g[eé]n[eè]r\w*|propose\w*|add|adds|include\w*|insert\w*|put|give|write|draft|make|"
    r"create|generate)\b",
    re.I,
)
# words that carry no subject of their own: articles, prepositions, the step's verbs, vague qualifiers
_FILLER = set(
    "les des une un du de la le au aux et ou en sur pour par avec dans plus encore aussi autre autres nouveau nouvelle "
    "petit petite court courte simple explicatif explicative explicatifs detaille detaillee complet complete concret "
    "concrete clair claire bref breve rapide supplementaire supplementaires quelques expliquant explique detaillant "
    "decrivant this that the and for with into more another some new short brief simple clear quick extra additional "
    "small detailed explanatory explaining describing".split()
)


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w[-1] in "sx" else w


def _content_words(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z]+", fold(text)) if len(w) > 2 and w not in _FILLER}


# where a step puts things, not what it adds (« une section sur le budget »: « budget » is the subject)
_CONTAINERS = set(
    "section sections partie parties paragraphe chapitre diapositive diapositives diapo diapos slide slides page pages "
    "bloc blocs part paragraph chapter block".split()
)


def already_asked(label: str, prompt: str, request: str, answer: str = "") -> bool:
    """Does this « add … » step only ask again for what the request (or a heading of the answer) already has?
    The label's content words (its verb, articles, vague qualifiers and the place it puts things left out; the
    prompt's when the label is not an « add »): all of them already in the request plus the answer's headings.
    The label first: a prompt repeats the subject to stand alone (« … à la note sur la semaine de quatre jours »)."""
    step = label if _ADDS.match(fold(label)) else prompt if _ADDS.match(fold(prompt)) else ""
    if not step or not str(request or "").strip():
        return False
    words = _content_words(_ADDS.sub("", fold(step), count=1)) - _CONTAINERS
    if not words:
        return False
    heads = " ".join(re.findall(r"(?m)^\s{0,3}#{1,6}\s+(.+)$", str(answer or "")))
    have = _content_words(f"{request} {heads}")
    # « tri » / « trie », « exemple » / « exemples »: the same word give or take an ending of two letters
    return all(any(_same_word(w, h) for h in have) for w in words)


# What a step does again when an earlier turn of this conversation already did it (owner report 02/12/2026: « Montre-moi
# des photos de Maine Coon » under the card, right after « Trouve des photos de Maine Coon sur internet »): pictures,
# news, the card of a subject. A safety net on the model's choice: the same act on the same subject.
_ACTS = (
    re.compile(r"\b(?:photos?|images?|pictures?|pics?)\b"),
    re.compile(r"\b(?:actualites?|news|nouvelles)\b"),
    re.compile(r"\b(?:fiche|c est quoi|cest quoi|qu est ce|what is|whats|tell me about)\b"),
)
# the act's own words and the request verbs around it: what is left is the subject
_ACT_WORDS = set(
    "photo image picture pic actualite new nouvelle recente recent fiche montre moi donne trouve cherche affiche voir "
    "internet web sur show find search look get some more autre other est quoi cest what tell about wikipedia".split()
)
# a step that recalls an earlier exchange (« Retrouve l'échange sur les chats »)
_RECALL_STEP = re.compile(
    r"\b(?:retrouv\w*|rouvr\w*|reouvr\w*|find|reopen|recall)\b.{0,30}?\b(?:echanges?|conversations?|discussions?|"
    r"exchanges?|chats?|livrables?|deliverables?)\b"
)


def done_before(label: str, prompt: str, earlier: list[str] | tuple[str, ...]) -> bool:
    """Does this step ask again for what an earlier request of this conversation already got (the same act on the
    same subject, or the same request in other words)?"""
    step = fold(f"{label} {prompt}")
    for e in earlier or ():
        fe = fold(e)
        if not fe:
            continue
        if fold(prompt) == fe:  # never a near twin: « … sur 15 ans » after « … sur 20 ans » is a new step
            return True
        for act in _ACTS:
            if act.search(step) and act.search(fe):
                subject = _content_words(act.sub(" ", step)) - _ACT_WORDS
                have = _content_words(fe)
                if subject and all(any(_same_word(w, h) for h in have) for w in subject):
                    return True
    return False


def recall_here(label: str, prompt: str, needs: str | None, conversation: str) -> bool:
    """A step that recalls « the exchange on X » while X is the conversation on screen: nothing to find elsewhere.
    A recall step is kept only for a subject this conversation does not hold (an exchange of ANOTHER one)."""
    from birds.harness.catalog import RECALL_MODULES

    both = fold(f"{label} {prompt}")
    # the model's own label decides: « Retrouve des photos de chats » labelled ``images`` is no recall (« chats »,
    # « retrouve »: the words alone would say so); the words only count for a step left without a module label
    if needs not in RECALL_MODULES and (needs not in (None, "", "none") or not _RECALL_STEP.search(both)):
        return False
    subject = _content_words(_RECALL_STEP.sub(" ", both)) - _ACT_WORDS - {
        "notre", "nos", "our", "previous", "precedent", "precedente", "ancien", "ancienne", "dernier", "derniere",
        "last", "old"}  # fmt: skip
    have = _content_words(conversation)
    return not subject or any(any(_same_word(w, h) for h in have) for w in subject)


def _same_word(a: str, b: str) -> bool:
    short, long = sorted((a, b), key=len)
    return short == long or (len(short) >= 3 and long.startswith(short) and len(long) - len(short) <= 2)


# a capability that can be off on a deployment, when the model gave no ``needs`` label (an endpoint without
# structured outputs) or a wrong one: unambiguous phrases only, never a common word (« convertis le tableau »,
# « une carte mentale », « autour du thème », « les sources de chaque chiffre » are writing requests)
_NEEDS = (
    (re.compile(r"\b(?:dans|à|sur|to|in|into) (?:mon |ma |my |l'|the )?(?:agenda|calendrier|calendar)\b|"
                r"\.ics\b", re.I), "event"),
    (re.compile(r"\bm[ée]t[ée]o\b|\bweather\b", re.I), "get_weather"),
    (re.compile(r"\b(?:sur (?:une|la) carte|on (?:a|the) map|à proximité|nearby)\b|"
                r"\b(?:restaurants?|caf[ée]s|h[ôo]tels?|parkings?|pharmacies?|mus[ée]es) (?:pr[èe]s|proches?|autour)\b",
                re.I), "find_places"),
    (re.compile(r"\bsiren\b|\bsiret\b|\bfiche (?:de l'|d')entreprise\b|\bcompany record\b", re.I), "find_company"),
    (re.compile(r"\btaux de change\b|\bexchange rate\b|\bconvert\w*\b[^.]{0,40}(?:€|\$|£|\beuros?\b|\bdollars?\b|"
                r"\blivres? sterling\b|\byens?\b|\b(?:usd|eur|gbp|chf|jpy)\b)", re.I), "convert_currency"),
    (re.compile(r"\b(?:sur (?:le )?web|sur internet|en ligne|online|on the web|recherche web|web search)\b",
                re.I), "web_search"),
    (re.compile(r"\bappels? d'offres\b|\btenders?\b", re.I), "find_tenders"),
    (re.compile(r"\bjours? f[ée]ri[ée]s\b|\bjours? ouvr[ée]s\b|\bpublic holidays?\b|\bworking days\b", re.I),
     "work_calendar"),
    (re.compile(r"\b(?:articles?|publications?) scientifiques?\b|\bscientific papers?\b|\bdoi\b", re.I),
     "find_papers"),
)  # fmt: skip
# the language of a 2-12 word request: function words and the imperatives chips start with, in each language
# (the words both languages share, « compare », « propose », « change », « structure », count for neither)
_FR_W = frozenset("""le la les l des du un une et en au aux pour avec sur dans ce cette ces ta ton tes mon ma mes
plus qui que à de d sans par entre leur leurs notre nos votre vos chaque tous toutes ajoute fais rédige écris traduis
raccourcis résume donne montre trouve calcule liste prépare crée rends développe simplifie reformule explique
détaille cherche précise corrige rajoute remplace mets passe garde enlève supprime refais propose-moi""".split())
_EN_W = frozenset("""the a an and for with on in this that these those your my more of to into which it its them
their our by from about each all add make write draft translate shorten summarize summarise give show find calculate
list prepare create rewrite expand simplify rephrase explain detail search fix replace put turn keep remove delete
redo shorter longer warmer""".split())
_WORD = re.compile(r"[a-zà-öø-ÿœæ]+", re.I)


def wrong_language(text: str, lang: str) -> bool:
    """A chip in the other language than the conversation: more of that language's words than of its own (accents
    count as French). Works on « Shorten it » as on a full sentence."""
    words = [w.lower() for w in _WORD.findall(text)]
    fr = sum(w in _FR_W for w in words) + (2 if re.search(r"[éèêëàâùûçôîïœ]", text, re.I) else 0)
    en = sum(w in _EN_W for w in words)
    return (en > fr) if lang == "fr" else (fr > en)


def _clean(v) -> str:
    s = " ".join(str(v or "").split()).strip(" -–•*\"'")
    if s.startswith("«") and s.endswith("»") and s.count("«") == 1:  # the whole label quoted, not a title in it
        s = s[1:-1].strip()
    return s


SHORT_ANSWER = 600  # characters: an answer this short is not shortened
_SHORTEN = re.compile(r"\b(?:version\s+(?:plus\s+)?courte|plus\s+court|raccourci\w*|abr[èe]ge\w*|r[ée]sume[rz]?\b|"
                      r"shorter|shorten\w*|short\s+version|condense\w*)", re.I)


SMALL_TALK = 200  # characters: a longer answer, or one that shows an element, always gets the call
_SMALL_ASK = re.compile(
    r"^\s*(?:bonjour|bonsoir|salut|coucou|merci|hello|hi|hey|thanks?|thank you|ok|okay|d'accord|super|parfait|top|"
    r"g[ée]nial|cool|bonne (?:journ[ée]e|soir[ée]e|nuit)|au revoir|bye|[çc]a va|how are you|good (?:morning|night))\b",
    re.I,
)


def small_talk(request: str) -> bool:
    """« Salut, ça va ? », « merci, c'est parfait », « ok super »: a greeting or thanks of a few words."""
    t = " ".join(str(request or "").split())
    return bool(_SMALL_ASK.match(t)) and len(t.split()) <= 8


def wanted(answer: str, element: bool, request: str = "") -> bool:
    """Is a next-steps call worth making (and its ghost row worth showing)? Not after small talk that shows nothing
    (« merci, c'est parfait » → « Avec plaisir ! »): the guide asks for no suggestion there and the model returns
    ``[]`` 1.5-2.5 s later, so the row would flash and collapse. Any element (card, mail, file, chart, sources), a
    longer answer, or a short answer to a real request (a translation, a question back) keeps the call."""
    a = " ".join(str(answer or "").split())
    if not a:
        return False
    return element or len(a) >= SMALL_TALK or not small_talk(request)


def _near_twin(a: str, b: str) -> bool:
    """Two next steps that differ by a figure or a word or two (« janvier 2027 » / « février 2027 », « en barres » /
    « en courbe »): the same suggestion twice. Word sets, figures ignored, Jaccard ≥ 0.7."""
    wa = {w for w in re.findall(r"[a-z]+", fold(a)) if len(w) > 2}
    wb = {w for w in re.findall(r"[a-z]+", fold(b)) if len(w) > 2}
    return bool(wa and wb) and len(wa & wb) / len(wa | wb) >= 0.7


# a mail next step on a web page shown (live 04/12/2026: « Fais un brouillon de mail de lancement » under a minisite
# about Biarritz): the step is about another element, unless the person spoke of a mail
_MAIL_STEP = re.compile(r"(?i)\b(?:mail|e-?mail|courriel|newsletter|brouillon de mail|mailing|emailing)s?\b")
_WEB_ELEMENT = re.compile(r"(?i)\b(?:page web|web page|code «)")
# writing a mail (« brouillon de mail », « rédige un e-mail d'annonce », « draft an email »), never a mail feature
# of the page (« un formulaire newsletter », « un lien mailto vers l'office de tourisme »: review 04/12/2026)
_WRITE_MAIL = re.compile(
    r"(?i)\b(?:brouillon|draft|r[ée]dig\w*|[ée]cri[rst]\w*|write|compose\w*|envo[iy]\w*|send|pr[ée]par\w*|fai[st]|"
    r"make)\b(?:\s+(?:moi|me|nous|us))?\s+(?:(?:un|une|le|la|l['’]|ton|votre|mon|an?|the|your|my)\s*)?"
    r"(?:(?:brouillon|draft)\s+(?:de|d['’]|of)\s*(?:un\s+|an?\s+)?)?(?:e-?mails?|mails?|courriels?|newsletters?|"
    r"emailings?|mailings?)\b|\bbrouillon\s+(?:de\s+)?(?:mail|e-?mail|courriel)|\b(?:e-?mail|mail)\s+draft\b")


def off_element(label: str, prompt: str, needs: str | None, element: str, request: str = "") -> bool:
    """A next step about something the element shown is not: a mail under a web page (the canvas' own chips say
    what a page can gain: a gallery, a section, a palette)."""
    if not element or not _WEB_ELEMENT.search(element) or _MAIL_STEP.search(request or ""):
        return False
    return needs == "draft_email" or bool(_WRITE_MAIL.search(f"{label} {prompt}"))


def validate(obj, *, lang: str = "fr", available: set[str] | None = None, request: str = "",
             answer: str = "", earlier: list[str] | tuple[str, ...] = (),
             element: str = "") -> tuple[list[dict], list[tuple[str, str]]]:  # fmt: skip
    """(kept suggestions, dropped [(label, reason)]). ``available``: the modules and tools on (None: all);
    ``request`` / ``answer``: the turn the steps follow (a step that asks again for what the request had: « asked »);
    ``earlier``: the user's earlier requests in this conversation (a step already done there: « done »; a recall of
    the exchange on screen: « on_screen »).

    The model's own ``needs`` label decides what is doable: « user » / « none » are dropped (``cannot``), a module
    that is off too (``off``); the patterns below only catch what a wrong or missing label lets through."""
    doable = doable_ids(available)
    raw = obj.get("suggestions") if isinstance(obj, dict) else obj if isinstance(obj, list) else None
    if not isinstance(raw, list):
        return [], [("", "schema")]
    kept, dropped, seen = [], [], []
    for it in raw[: MAX_ITEMS * 2]:
        if not isinstance(it, dict):
            dropped.append(("", "schema"))
            continue
        label, prompt = _clean(it.get("label")), _clean(it.get("prompt"))
        if not prompt and label:
            prompt = label
        if not label and prompt and len(prompt) < LABEL_HARD:
            label = prompt.rstrip(".")
        both = f"{label} {prompt}"
        needs = it.get("needs")
        needs = needs.strip().lower() if isinstance(needs, str) and needs.strip() else None
        why = ""
        if len(label) < 2 or len(prompt) < 4:
            why = "empty"
        elif len(prompt) > PROMPT_MAX + 40:
            why = "length"
        elif cut_label(label):
            why = "cut"
        elif _UNSAFE.search(both):
            why = "unsafe"
        elif _BIRD_VOICE.search(label) or _BIRD_VOICE.search(prompt):
            why = "bird_voice"
        elif needs in NEVER_IDS or _CANT_DO.search(label) or _CANT_DO.search(prompt):
            why = "cannot"
        elif doable is not None and needs is not None and needs not in doable:
            why = "off"  # a module that is off here, or an id the deployment does not have
        elif available is not None and any(p.search(both) and need not in available for p, need in _NEEDS):
            why = "off"
        elif wrong_language(both, lang):
            why = "language"
        elif already_asked(label, prompt, request, answer):
            why = "asked"
        elif done_before(label, prompt, [*earlier, request]):
            why = "done"  # « Montre-moi des photos de Maine Coon » right after the photos of Maine Coon
        elif recall_here(label, prompt, needs, " ".join([*earlier, request, answer])):
            why = "on_screen"  # « Retrouve l'échange sur les chats » inside the exchange on cats
        elif off_element(label, prompt, needs, element, request):
            why = "off_element"  # « Fais un brouillon de mail de lancement » under a web page
        if not why:
            k = fold(prompt)
            if any(k == s or fold(label) == s for s in seen):
                why = "duplicate"
            elif any(_near_twin(k, x.get("prompt", "")) for x in kept):
                why = "twin"  # « Convertis 1000 euros… » after « Convertis 500 euros… »: one chip is enough
            seen += [k, fold(label)]
        if why:
            dropped.append((label, why))
            continue
        label = label.rstrip(".").strip()
        label = label[:1].upper() + label[1:]
        prompt = prompt[:1].upper() + prompt[1:]
        if prompt[-1] not in ".?!":
            prompt += "."
        kept.append({"label": label, "prompt": prompt[: PROMPT_MAX + 40]})
        if len(kept) == MAX_ITEMS:
            break
    return kept, dropped


def parse(raw: str, prefix: str = "") -> dict | None:
    s = re.sub(r"^<think>.*?</think>\s*", "", (raw or "").strip(), flags=re.S)
    if prefix and not s.startswith("{"):
        s = prefix + s
    try:
        return json.loads(s[s.find("{") : s.rfind("}") + 1]) if "{" in s and "}" in s else None
    except ValueError:
        return None


def generate(llm, tok, request: str, answer: str, *, lang: str = "fr", names: set[str] | None = None,
             tools: set[str] | None = None, budget: float = BUDGET_S, cache_salt: str | None = None,
             structured: str | None = None, made: bool = False, element: str = "",
             previous: str = "", candidate: str = "", earlier: list[str] | None = None) -> dict:  # fmt: skip
    """One short call. Never raises: {"items": [...], "source": "model" | "none", "seconds", "dropped", "why"}.
    ``element``: what the turn shows (``element_line``), ``previous``: the request before this one (a follow-up)."""
    from birds.harness import router
    from birds.harness.llm import EndpointError
    from birds.render import prompt as render_prompt

    t0 = time.monotonic()
    out_meta = {"items": [], "source": "none", "seconds": 0.0, "dropped": [], "why": ""}
    if not str(answer or "").strip():
        return {**out_meta, "why": "no_answer"}
    if not router.probeable(llm):
        return {**out_meta, "why": "no_endpoint"}
    available = set(names or ()) | set(tools or ()) if names is not None or tools is not None else None
    try:
        kind = router.structured_kind(llm, deadline=t0 + budget) if structured is None else structured
        caps = capabilities(lang, names, tools)
        p = render_prompt(tok, messages(request, answer, lang, caps, element, previous, candidate), [], False) + (
            "" if kind else PREFIX)
        extra = {"temperature": 0, **router.structured_extra(kind, schema([i for i, _ in caps], candidate))}
        if cache_salt:
            extra["cache_salt"] = cache_salt
        out = llm.generate(p, MAX_TOKENS, STOP, deadline=t0 + budget, extra=extra)
    except EndpointError as e:
        return {**out_meta, "seconds": round(time.monotonic() - t0, 3), "why": e.kind}
    except Exception as e:  # noqa: BLE001 - a client bug must never break the turn
        return {**out_meta, "seconds": round(time.monotonic() - t0, 3), "why": type(e).__name__}
    seconds = round(time.monotonic() - t0, 3)
    # what the call cost, kept on every outcome: the turn's receipt counts it (HarnessBackend.run)
    usage = {k: out.get(k) for k in ("prompt_tokens", "completion_tokens", "cached_tokens") if k in out}
    obj = parse(out.get("text") or "", "" if kind else PREFIX)
    if obj is None:
        return {**out_meta, "seconds": seconds, "why": "invalid_json", "usage": usage}
    earlier = list(earlier) if earlier is not None else ([previous] if previous.strip() else [])
    items, dropped = validate(obj, lang=lang, available=available, request=request, answer=answer, earlier=earlier,
                              element=element)  # fmt: skip
    if not made and len(str(answer).strip()) < SHORT_ANSWER:
        # « Fais une version courte » under a five-line answer: the known passe-partout, never offered there
        dropped += [(x["label"], "already_short") for x in items if _SHORTEN.search(x["label"] + " " + x["prompt"])]
        items = [x for x in items if not _SHORTEN.search(x["label"] + " " + x["prompt"])]
    return {"items": items, "source": "model", "seconds": seconds, "dropped": dropped, "why": "", "usage": usage,
            "pref": pref_of(obj, candidate)}


# ---------------------------------------------------------------- the demo (no model): scripted, per scenario

DEMO = {
    "fr": {
        "mail": [
            ("Rends le ton plus chaleureux", "Rends ce mail plus chaleureux, sans changer le fond."),
            ("Ajoute une date limite", "Ajoute au mail une date limite de réponse vendredi."),
        ],
        "deck": [
            ("Ajoute une diapo sur les risques", "Ajoute une diapositive sur les risques."),
            ("Mets le contexte en 3 blocs", "Mets la diapositive Contexte en trois blocs visuels."),
        ],
        "doc": [
            ("Ajoute une section de chiffres clés", "Ajoute au document une section de trois chiffres clés."),
            ("Raccourcis le document", "Raccourcis le document de moitié, en gardant les décisions."),
        ],
        "sheet": [
            ("Ajoute une ligne Total", "Ajoute une ligne Total au tableau."),
            ("Fais-en un graphique", "Fais un graphique de ce tableau."),
            ("Trie par coût", "Trie le tableau par coût décroissant."),
        ],
        # built from the recorded answer (the energy of small models), never the passe-partout « Compare avec une
        # autre source » followups.js forbids; each one a version the demo really makes (audit 4)
        "search": [
            ("Fais-en une note", "Fais une note de synthèse sur la consommation d'énergie des petits modèles"),
            ("Fais-en une présentation",
             "Fais une présentation en cinq diapositives sur la consommation d'énergie des petits modèles"),
        ],
        "chart": [
            ("En camembert", "Mets ce graphique en camembert."),
            ("Trie par valeur", "Trie le graphique par valeur décroissante."),
        ],
        "ask": [
            ("Fais la version courte", "Fais la version courte, en cinq lignes."),
            ("Fais la version détaillée", "Fais la version détaillée, avec un exemple par point."),
        ],
    },
    "en": {
        "mail": [
            ("Make the tone warmer", "Make this email warmer without changing what it says."),
            ("Add a reply deadline", "Add a reply deadline of Friday to the email."),
        ],
        "deck": [
            ("Add a slide on the risks", "Add a slide about the risks."),
            ("Put the context in 3 blocks", "Change the Context slide into three visual blocks."),
        ],
        "doc": [
            ("Add a key figures section", "Add a section with three key figures to the document."),
            ("Shorten the document", "Shorten the document by half, keeping the decisions."),
        ],
        "sheet": [
            ("Add a Total row", "Add a Total row to the table."),
            ("Make it a chart", "Make a chart of this table."),
            ("Sort by cost", "Sort the table by cost, highest first."),
        ],
        "search": [
            ("Turn it into a note", "Write a document about the energy use of small models"),
            ("Turn it into a deck", "Make a deck about the energy use of small models"),
        ],
        "chart": [
            ("As a pie chart", "Show this chart as a pie chart."),
            ("Sort by value", "Sort the chart by value, highest first."),
        ],
        "ask": [
            ("Write the short version", "Write the short version, five lines."),
            ("Write the detailed version", "Write the detailed version, with an example per point."),
        ],
    },
}


# more scripted steps for an open deck or document, each with what the current version must hold for it to make
# sense (« Mets le contexte en 3 blocs » only while a « Contexte » slide without cards is there)
DEMO_MORE = {
    "fr": {
        "deck": [("Passe au thème Nuit", "Passe la présentation au thème Nuit.", "theme!night"),
                 ("Ajoute une diapo de conclusion", "Ajoute une diapositive de conclusion à la fin.", "")],
        "doc": [("Ajoute une conclusion", "Ajoute une section de conclusion à la fin du document.", ""),
                ("Passe au thème Forêt", "Passe le document au thème Forêt.", "theme!forest")],
    },
    "en": {
        "deck": [("Switch to the Night theme", "Switch the deck to the Night theme.", "theme!night"),
                 ("Add a closing slide", "Add a closing slide at the end.", "")],
        "doc": [("Add a conclusion", "Add a conclusion section at the end of the document.", ""),
                ("Switch to the Forest theme", "Switch the document to the Forest theme.", "theme!forest")],
    },
}
# with a chart in the deck or document, steps about it come first (docs/CHARTS.md § Présentations et documents:
# continuity, each turn shows the new version and offers what to do with its chart)
DEMO_CHART = {
    "fr": [("Commente le graphique", "Ajoute sous le graphique une phrase qui en tire la conclusion.", "chart"),
           ("Passe le graphique en barres", "Passe le graphique en barres.", "chart!line"),
           ("Compare avec l'Allemagne", "Ajoute l'Allemagne au graphique pour comparer.", "chart!statistics")],
    "en": [("Comment on the chart", "Add a sentence under the chart that draws its conclusion.", "chart"),
           ("Show the chart as bars", "Show the chart as bars.", "chart!line"),
           ("Compare with Germany", "Add Germany to the chart to compare.", "chart!statistics")],
}
# the block a scripted step is about (its title), and what it does
_STEP_NEEDS = {"Mets la diapositive Contexte en trois blocs visuels.": "cards:contexte",
               "Change the Context slide into three visual blocks.": "cards:context|contexte"}  # fmt: skip
_STEP_DOES = re.compile(r"\b(?:raccourci\w*|plus (?:court|concis)\w*|shorten\w*|shorter|concise)\b", re.I)


def _fold(text: str) -> str:
    import unicodedata

    return unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii").lower()


# « Ajoute une diapositive sur les risques »: the subject of a step that adds a slide or a section
_STEP_ADDS = re.compile(r"\b(?:ajoute|add)\s+(?:une|a)\s+(?:diapo\w*|slide|section|partie)\s+(?:sur|about|on)\s+"
                        r"(?:(?:les|la|le|the)\s+|l')?(?P<x>[a-z][a-z' -]{2,40}?)\s*\.?$", re.I)


def _step_fits(prompt: str, need: str, doc: dict | None, words: str, label: str = "") -> bool:
    """A scripted step still makes sense on this version: the slide it names is there (and not already in cards),
    the theme it offers is not the current one, it does not repeat the edit just made (« raccourcis » right after
    « raccourcis la partie 2 », the chip's own label typed: « Ajoute une diapo sur les risques »), and the slide or
    section it adds is not already there (a second « Les risques » slide)."""
    said = _fold(words).strip(" .")
    if said and said in (_fold(prompt).strip(" ."), _fold(label).strip(" .")):
        return False
    adds = _STEP_ADDS.search(_fold(prompt).strip())
    if adds and isinstance(doc, dict):
        x = adds.group("x").strip()
        stem = x[:-1] if x.endswith("s") and len(x) > 4 else x
        if any(re.search(rf"\b{re.escape(stem)}", _fold(b.get("title"))) for b in doc.get("blocks") or []):
            return False
    if _STEP_DOES.search(prompt) and _STEP_DOES.search(words or ""):
        return False
    if not isinstance(doc, dict):
        return True
    need = need or _STEP_NEEDS.get(prompt, "")
    if need.startswith("chart"):
        charts = [p for b in doc.get("blocks") or [] for p in b.get("parts") or [] if p.get("t") == "chart"]
        if need == "chart!line":
            return any(c.get("type") == "line" for c in charts)
        if need == "chart!statistics":
            # never offered once Germany is asked or drawn (« Allemagne » / « Germany » / « Deutschland »)
            seen = _fold(" ".join([words, *(str(x) for c in charts for x in c.get("columns") or [])]))
            return any(c.get("origin") == "statistics" for c in charts) and not re.search(
                r"allemagne|germany|deutschland", seen)  # fmt: skip
        return bool(charts)
    if need.startswith("theme!"):
        return doc.get("theme") != need[6:]
    if need.startswith("cards:"):
        names = need[6:].split("|")
        hit = [b for b in doc.get("blocks") or [] if any(re.search(rf"\b{n}\b", _fold(b.get("title"))) for n in names)]
        return bool(hit) and not any(p.get("t") == "cards" for b in hit for p in b.get("parts") or [])
    return True


_TIME_LABEL = re.compile(r"^(?:\d{4}(?:[-/ ]?(?:T[1-4]|S[12]|Q[1-4]|\d{1,2}))?|(?:T[1-4]|S[12]|Q[1-4]) \d{4}|"
                         r"[A-Za-zéû]{3,9}\.? \d{4})$")


def demo_chart(chart: dict | None, lang: str = "fr") -> list[dict]:
    """The demo's next steps under a chart, read from the chart itself (audit 4: « En camembert » and « Trie par
    valeur » under a 2010-2025 series were both dropped by the page, followups.breaksTimeline, so the chart starter
    ended with no next step). A series over time: the other kind of line or bars, a series in a colour; categories:
    the pie and the sort. Each one an edit the chart edit code really makes (chartedit.parse_edit)."""
    if not isinstance(chart, dict) or not chart.get("rows"):
        return [{"label": a, "prompt": b} for a, b in DEMO["en" if lang == "en" else "fr"]["chart"]]
    en = lang == "en"
    labels = [str(r[0]) for r in chart["rows"] if r]
    over_time = len(labels) >= 2 and all(_TIME_LABEL.match(x.strip()) for x in labels)
    if not over_time:
        return [{"label": a, "prompt": b} for a, b in DEMO["en" if en else "fr"]["chart"]]
    out = []
    if chart.get("type") == "line":
        out.append(("As bars", "Show this chart as bars.") if en else ("En barres", "Passe ce graphique en barres."))
    else:
        out.append(("As a line", "Show this chart as a line chart.") if en else
                   ("En courbe", "Passe ce graphique en courbe."))
    painted = ((chart.get("colors") or {}).get("series") or {}) if isinstance(chart.get("colors"), dict) else {}
    series = [str(c) for c in (chart.get("columns") or [])[1:] if painted.get(str(c)) != "green"]  # not done again
    if series:
        name = series[-1]
        out.append((f"{name} in green", f"Colour {name} green.") if en else
                   (f"{name} en vert", f"Mets {name} en vert."))
    return [{"label": a, "prompt": b} for a, b in out]


def demo(kind: str, lang: str = "fr", doc: dict | None = None, words: str = "") -> list[dict]:
    """The scripted next steps of a demo answer. With the deck or document just shown (``doc``) and the words that
    made it: a step about a slide that is gone, or the edit just applied again, is left out and another one that
    fits the current version takes its place (two at least, three at most)."""
    lg = "en" if lang == "en" else "fr"
    base = [(a, b, "") for a, b in DEMO[lg].get(kind, [])]
    if doc is None and not words:
        return [{"label": a, "prompt": b} for a, b, _ in base]
    pool = base + list(DEMO_MORE[lg].get(kind, []))
    if kind in ("deck", "doc") and isinstance(doc, dict):
        pool = list(DEMO_CHART[lg]) + pool  # a chart shown: what to do with it first, when it fits this version
    out = [{"label": a, "prompt": b} for a, b, need in pool if _step_fits(b, need, doc, words, a)]
    return out[: max(len(base), 2)][:3]


# an answer that ended on an offer conditioned on the user's data while the subject is public (owner report
# 04/12/2026: « … si vous me donnez les dates ou les épisodes »): the next steps are what Bird does itself, with the web
_SHOTS = {
    "fr": (*_SHOTS["fr"], (
        "Quelles audiences pour la saison de Koh-Lanta ?",
        "Selon les sites spécialisés, Koh-Lanta réunit chaque mardi un large public [1][2]. Je peux préparer un "
        "tableau des audiences par épisode si vous me donnez les dates.",
        [
            ("web", "Compile les audiences de chaque épisode",
             "Cherche et compile dans un tableau les audiences de chaque épisode de Koh-Lanta, avec les sources."),
            ("web", "Compare avec la saison précédente",
             "Compare les audiences de cette saison de Koh-Lanta avec celles de la saison précédente, sources à "
             "l'appui."),
        ],
    )),
    "en": (*_SHOTS["en"], (
        "How are the ratings for the new Bake Off season?",
        "Trade sites report a steady audience every Tuesday [1]. I can build a table of ratings per episode if you "
        "give me the air dates.",
        [
            ("web", "Compile ratings for every episode",
             "Search and compile the ratings of every episode of the new Bake Off season in a table, with sources."),
        ],
    )),
}  # fmt: skip
