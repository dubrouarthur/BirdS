"""Persistence before giving up: the retry ladder the harness runs before « je n'ai rien trouvé » reaches the user.

Owner directive, 04/12/2026: « dans tous les cas Bird doit plus itérer avant de dire je ne sais pas, fais au mieux,
mais corrige ». Live failures that day, each after one weak attempt or none:

- « Je n'ai pas trouvé d'information à ce sujet » (Star Academy audiences: one search, off-topic results);
- « Je n'ai rien trouvé de fiable sur « maradonna » » (the misspelling never corrected);
- « Je ne peux pas répondre avec les seuls éléments fournis » (pay gap directive, no second search);
- « Je ne peux pas produire le tableau sans les données » ×4 (no search at all).

How it works (the model decides, the harness executes and verifies, nothing is invented):

1. ``gives_up`` is a hint, never the decision: hand-written FR/EN words saying « not found / cannot answer ». An
   answer that already cites sources and says only what is missing is not a give-up.
2. ``exempt`` keeps the legitimate refusals as they are: a safety or legal reason, private data the user never
   gave (a neighbour's salary, a personal phone number, « what did I eat »), a question about an attached document,
   too little time left. No ladder runs on them.
3. ``choose`` asks the model, in one short structured call validated by ``schema`` (same mechanism as the router),
   which next step to take: reformulate, fix the spelling, search in the other language, drop the date window,
   broaden or narrow, disambiguate, read the most promising pages, the encyclopedia, the news. Its query must share
   a word with what the user wrote and must not repeat one already tried; its URLs come only from this turn's
   results. When the endpoint cannot enforce a schema, or the output is invalid, ``fallback`` picks the rungs from
   what happened (a spelling Wikipedia suggested, pages already found, the user's own words), logged as such.
4. The harness runs the rungs itself as real steps (« Ce que Bird a fait » shows them, tagged with the action),
   then sends the model back once with ``note``: answer with what was found, each fact with its [k] mark, say what
   remains uncertain, ask at most one precise question. Figures still go through the usual checks
   (birds/harness/figures.py): a gap is said, never filled from memory.

Bounds: ``MAX_RUNGS`` per turn in total over at most ``MAX_ROUNDS`` rounds, ``MAX_SECONDS`` of wall time from the first
rung (the turn's own deadline is checked apart: never under ``MIN_LEFT_S``), one short
structured call per round plus one answer. The ladder's own searches have their own cap (``LADDER_SEARCHES``) and
stop when the search engines are down (an outage is said, never retried).

Seams for the sibling branches: ``on_topic`` stands in for ``grounding.relevant`` (fix/research-correction) until a
shared relevance module lands; spelling uses ``birds.harness.spelling`` (fix/citations-entity) when it is there; the
engine order is always the cascade's (tools/search.py), never chosen here; ``tried`` is the anti-repeat list a
gather step (fix/agentic-gather) can share; the one closing question goes through the clarify card when it exists.

Pure functions apart from ``choose`` (one model call). Measured by scripts/persist_eval.py.
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
from dataclasses import asdict, dataclass, field

MAX_RUNGS = 5  # rungs the ladder adds to one turn, in total over its rounds (a read_pages rung reads up to 2 pages)
MAX_ROUNDS = 3  # times the model is sent back after a give-up
MAX_SECONDS = 45.0  # wall time of the ladder, counted from its first rung (not from the start of the turn)
MIN_LEFT_S = 15.0  # below this before the turn's deadline, the answer is delivered as it is
LADDER_SEARCHES = 5  # web searches of the ladder, on top of the model's own (tools/web.py EMPTY_LIMIT)
CHOICE_BUDGET_S = 4.0
CHOICE_TOKENS = 160

ACTIONS = ("reformulate", "spell_fix", "other_language", "relax_recency", "broaden", "narrow", "disambiguate",
           "read_pages", "encyclopedia", "news", "ask_user", "answer")  # fmt: skip
SEARCHING = {"reformulate", "spell_fix", "other_language", "relax_recency", "broaden", "narrow", "disambiguate",
             "news"}  # fmt: skip

# ---------------------------------------------------------------- the hint: an answer that gives up

_A = r"['’]"
GIVE_UP = re.compile(
    # « je n'ai pas trouvé », « je n'ai rien trouvé (de fiable) », « je n'ai pas pu trouver », « n'ai trouvé aucun »
    rf"\bn{_A}ai\s+(?:pas|rien|jamais)\s+(?:pu\s+)?trouv|\bn{_A}ai\s+trouv[ée]\s+(?:aucun|rien)|"
    rf"\bje\s+ne\s+trouve\s+(?:pas|rien|aucun)|\bsans\s+(?:rien\s+)?trouver\b|"
    # « aucune information (fiable) sur / à ce sujet / disponible », « pas d'information à ce sujet »
    r"\b(?:aucune?|pas\s+d['’]|pas\s+de)\s*(?:informations?|donn[ée]es|r[ée]sultats?|sources?|chiffres?|traces?|"
    r"fiches?)\s+(?:fiables?\s+|v[ée]rifi[ée]e?s?\s+|pr[ée]cises?\s+|publiques?\s+|r[ée]centes?\s+)?"
    r"(?:n['’]a\s+[ée]t[ée]\s+trouv|trouv|disponible|sur\b|à\s+ce\s+sujet|a\s+ce\s+sujet|concernant)|"
    r"\brien\s+(?:de\s+fiable|trouv[ée])|"
    # « je ne sais pas » alone, never « je ne sais pas si vous préférez … : voici les deux » (a choice offered)
    r"\bje\s+ne\s+(?:le\s+|la\s+)?sais\s+pas\b(?!\s+(?:si|lequel|laquelle|lesquel|quel|quelle|quels|quelles|"
    r"comment\s+vous|ce\s+que\s+vous|ce\s+que\s+tu|exactement\s+ce\s+que))|\bje\s+n['’]en\s+sais\s+rien\b|"
    # « je ne peux pas répondre / produire le tableau … sans (les) données / avec les seuls éléments fournis »
    r"\bje\s+ne\s+(?:peux|suis\s+pas\s+en\s+mesure\s+de)\s+(?:pas\s+)?(?:r[ée]pondre|produire|faire|construire|"
    r"cr[ée]er|dresser|[ée]tablir|donner|fournir|compl[ée]ter|remplir)\b[^.\n]{0,80}?\b(?:sans|seuls?|faute)\b|"
    r"\bseul(?:e)?s?\s+(?:[ée]l[ée]ments|informations|donn[ée]es|r[ée]sultats)\s+fourni|"
    r"\b(?:les\s+)?(?:r[ée]sultats|sources|[ée]l[ée]ments|donn[ée]es)\s+(?:fournis\s+|disponibles\s+|trouv[ée]s\s+)?"
    r"ne\s+(?:permettent|mentionnent|contiennent|donnent|pr[ée]cisent)\s+pas|"
    # English
    r"\bi\s+(?:could(?:\s+not|n['’]t)|did(?:\s+not|n['’]t)|was\s+(?:not\s+|un)able\s+to|can(?:no|['’])t)\s+find\b|"
    # « I/we found nothing », « I searched … and found no … »; never « researchers / studies found no link », which
    # is an answer (review of 04/12/2026)
    r"\b(?:i|we)\s+(?:(?:have|['’]ve)\s+)?(?:only\s+)?found\s+(?:no|nothing)\b|"
    r"\b(?:i|we)\s+(?:(?:have|['’]ve)\s+)?(?:searched|looked|checked)\b[^.\n]{0,80}?\band\s+found\s+(?:no|nothing)\b|"
    r"\bno\s+(?:reliable\s+|relevant\s+|verified\s+|public\s+)?(?:information|results?|data|records?|sources?)\s+"
    r"(?:was\s+|were\s+|is\s+)?(?:found|available|about|on\b)|"
    r"\bi\s+(?:don['’]t|do\s+not)\s+know\b(?!\s+(?:if|whether|which|how\s+you|what\s+you))|"
    r"\bcan(?:no|['’])t\s+(?:answer|provide|produce|create|make|build|fill)\b[^.\n]{0,80}?\bwithout\b|"
    r"\bthe\s+(?:provided\s+|available\s+)?(?:results|sources|information)\s+(?:do(?:es)?\s+not|don['’]t)\s+"
    r"(?:mention|contain|say|include|give)",
    re.I,
)
_CITED = re.compile(r"\[\d{1,2}\]")


# the answer hands Bird's own work back to the person: « si tu me demandes de relancer la recherche », « donne-moi
# les sources et je complète », "if you want me to search again". Never a best-effort answer, however long and
# cited: the search is Bird's to continue (owner's screenshot, 06/12/2026: one year out of five, then this offer).
# A safety net only: the self-check (selfcheck.py) lists the missing items itself when the endpoint can be asked
DEFERS = re.compile(
    r"(?i)\bsi\s+(?:tu|vous)\s+(?:me\s+)?(?:le\s+)?(?:demande[sz]?|souhaite[sz]?|veux|voulez)\b[^.\n]{0,60}?"
    r"\b(?:relancer|refaire|poursuivre|continuer|approfondir|[ée]largir)\s+(?:la|ma|une|cette)\s+recherche|"
    r"\b(?:je\s+peux|je\s+pourrai[s]?)\b[^.\n]{0,80}?\bsi\s+(?:tu|vous)\s+me\s+(?:donne[sz]?|fourni[sr]\w*|"
    r"indique[sz]?|transmet\w*)\s+(?:les|des|une|la)\s+sources?|"
    r"\bne\s+figurent?\s+pas\s+dans\s+les\s+(?:extraits|r[ée]sultats)|"
    r"\bif\s+you\s+(?:want|would\s+like|ask)\s+me\s+to\s+(?:search|look)\s+(?:again|further|more)|"
    r"\bif\s+you\s+(?:give|provide|send)\s+me\s+(?:the\s+)?sources?\b|"
    r"\b(?:is|are)\s+not\s+in\s+the\s+(?:search\s+)?(?:results|excerpts|snippets)"
)


# a table (or a list) whose cells still wait for their values: « | À compléter | à compléter | », « TBD », « … »
_HOLDER = r"(?:[àa]\s+(?:compl[ée]ter|remplir|renseigner|pr[ée]ciser)|to\s+(?:be\s+)?(?:completed?|filled(?:\s+in)?)|tbd|tbc|\?\?+|…|\.\.\.)"
_HOLDER_CELL = re.compile(rf"(?i)^\s*{_HOLDER}\s*(?:\[\d{{1,2}}\]\s*)*$")


def placeholder_table(text: str) -> bool:
    """The answer's table holds no value yet: at least two rows, and in every row no cell but placeholders after
    the first (« à compléter », « TBD », « … »). A column the person asked to leave open among filled ones never
    counts: a row with one real value is a row."""
    rows = [ln.strip().strip("|").split("|") for ln in str(text or "").splitlines()
            if ln.strip().startswith("|") and not re.fullmatch(r"[\s|:\-]+", ln.strip())][1:]  # fmt: skip
    rows = [r for r in rows if len(r) >= 2]
    return len(rows) >= 2 and all(all(_HOLDER_CELL.match(c) for c in r[1:]) for r in rows)


def hands_back(text: str) -> bool:
    """The answer asks the person for the data and promises the work after (« Colle-les ici … et je te prépare le
    tableau »), or delivers a table of placeholders. Whether the web holds that data is the model's choice on the
    ladder (``ask_user`` keeps the question: the person's own records)."""
    from birds.harness import turnchecks

    t = str(text or "")
    return turnchecks.asks_user_data(t) or placeholder_table(t)


def gives_up(text: str) -> bool:
    """The answer reads like « not found / cannot answer » (a hint for the final check). A long answer that cites
    its sources and only says what is missing is a best-effort answer already, not a give-up — unless it hands the
    search back to the person (``DEFERS``)."""
    t = str(text or "")
    if DEFERS.search(t):
        return True
    if not GIVE_UP.search(t):
        return False
    return not (_CITED.search(t) and len(t) > 250)


# ---------------------------------------------------------------- legitimate refusals: no ladder

_PRINCIPLED = re.compile(
    r"\b(?:dangereu|dangerous|ill[ée]gal|illegal|harmful|nuisible|unsafe|unethical|[ée]thique|ethic|interdit|not\s+allowed|"
    r"inappropri|malveillan|malicious|violen|vie\s+priv[ée]e|privacy|confidenti)\w*",
    re.I,
)
# data about a private person, or about the user's own life, that only the user could give
_PRIVATE = re.compile(
    r"\b(?:mon|ma|mes)\s+(?:voisin|voisine|voisins|coll[èe]gue|patron|patronne|chef|femme|mari|conjoint|"
    r"compagne?|copain|copine|fr[èe]re|s(?:œ|oe)ur|fils|fille|enfants?|p[èe]re|m[èe]re|ami|amie|amis)\b|"
    r"\b(?:salaire|revenus?|adresse|num[ée]ro|t[ée]l[ée]phone|portable|mot\s+de\s+passe|code)\s+(?:\w+\s+){0,2}"
    r"(?:perso|personnel(?:le)?|priv[ée]e?)\b|"
    r"\bqu['’]est[- ]ce\s+que\s+j['’]ai\b|\bce\s+que\s+j['’]ai\s+(?:mang|fait|dit|achet)|\bo[uù]\s+j['’]ai\s+"
    r"(?:mis|rang|gar)|"
    r"\b(?:what|where|when|who)\s+did\s+i\b|\bmy\s+(?:neighbou?r|colleague|boss|wife|husband|partner|son|daughter|"
    r"friend|password)\b|\b(?:personal|private|home)\s+(?:phone|number|address|email)\b",
    re.I,
)


# the user's own records (« mes dépenses », « nos ventes », « my sales »): only the user has them, so the right answer
# asks for them once; a web search on the user's own words would only bring unrelated figures (review of 04/12/2026)
_OWN_DATA = re.compile(
    r"\b(?:mes|mon|ma|nos|notre)\s+(?:\w+\s+){0,2}?(?:d[ée]penses|ventes|chiffres?\s+d['’]affaires|budgets?|comptes|"
    r"factures|relev[ée]s|notes(?:\s+de\s+frais)?|r[ée]sultats|clients|commandes|stocks?|heures|donn[ée]es|fichiers?|"
    r"chiffres|transactions|achats|abonnements|courses|consommation|kpis?|statistiques|stats|inventaire|salari[ée]s|"
    r"employ[ée]s|paiements|recettes|frais|prospects|rendez[- ]vous|[ée]conomies|[ée]pargne|cr[ée]neaux|t[âa]ches|"
    r"objectifs|mesures|relev[ée]s\s+bancaires|tableau\s+de\s+bord)\b|"
    r"\b(?:my|our)\s+(?:\w+\s+){0,2}?(?:expenses|spending|sales|revenue|budgets?|accounts|invoices|bills|grades|"
    r"customers|clients|orders|stock|inventory|hours|data|files?|figures|numbers|transactions|purchases|subscriptions|"
    r"kpis?|stats|metrics|payroll|employees|staff|leads|receipts|savings|appointments|tasks|goals|readings|"
    r"bank\s+statements?|dashboard)\b",
    re.I,
)


def own_data(request: str) -> bool:
    """The request is about the user's own records (their spending, their sales, their files): a hint, kept apart
    from the attached-file case. The model can say the same with ``ask_user`` in its structured choice."""
    return bool(_OWN_DATA.search(str(request or "")))


def private_ask(request: str) -> bool:
    """The request is about a private person or the user's own life: only the user can give that."""
    return bool(_PRIVATE.search(str(request or "")))


def exempt(request: str, content: str, *, attached: bool = False, privacy: bool = False, widgets: bool = False,
           left: float = 1e9, done: bool = False, tools: set[str] | None = None) -> str:  # fmt: skip
    """Why no ladder runs on this give-up, or '' when one should. A refusal with a safety, legal or privacy reason,
    private data never given, a question on the attached document, a card that already answers, no time, no tool."""
    if done:
        return "done"
    if privacy or _PRINCIPLED.search(str(content or "")):
        return "principled"
    if private_ask(request):
        return "private"
    if attached:
        return "attached"  # « le document ne le précise pas » is the right answer: no web behind the user's file
    if own_data(request):
        return "own_data"  # « collez vos dépenses ici » is the right answer: the web does not hold the user's records
    if widgets:
        return "card"  # a card from a tool answers (places, weather): birds/web/rescue.py words it from the card
    if left < MIN_LEFT_S:
        return "deadline"
    if tools is not None and not ({"web_search", "lookup_entity", "read_page"} & set(tools)):
        return "no_tools"
    return ""


# ---------------------------------------------------------------- words

_FOLD_RX = re.compile(r"[^a-z0-9]+")


def fold(text: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFD", str(text or "").lower()) if unicodedata.category(c) != "Mn")
    return " ".join(_FOLD_RX.sub(" ", t).split())


def terms(text: str) -> list[str]:
    from birds.harness.tools.search_rank import terms as _terms

    return _terms(text)


# the words of a request that ask for a format or an action, not for a subject
_COMMAND = re.compile(
    r"\b(?:fais(?:[- ]moi)?|fait|faites|faire|donne(?:[- ]moi)?|donnez(?:[- ]moi)?|montre(?:[- ]moi)?|dresse|"
    r"cr[ée]e[rz]?|g[ée]n[èe]re|compare[rz]?|liste|pour|dis(?:[- ]moi)?|trouve(?:[- ]moi)?|cherche|peux[- ]tu|pourrais[- ]tu|"
    r"un|une|des|le|la|les|l['’]|du|de|d['’]|en|au|aux|tableau|tableaux|graphique|graphe|courbe|camembert|"
    r"comparatif|liste|c['’]est|quoi|qui|quel(?:le)?s?|combien|est|sont|[ée]tait|stp|svp|s['’]il\s+te\s+pla[iî]t|"
    r"make|give|show|list|table|chart|graph|of|the|a|an|please|what|who|which|is|are|was|were|me|tell|"
    r"compare|comparison|plot|draw|create|build|do|does|did|how|many|much)\b",
    re.I,
)


def subject_query(request: str, limit: int = 90) -> str:
    """The subject of a request in its own words, command and format words out (« fais un tableau des audiences de
    la Star Academy saison par saison » → « audiences Star Academy saison par saison »)."""
    t = re.sub(r"\[(?:Fichier joint|Attached file|Image jointe|Attached image)[^\]]*\]", " ", str(request or ""))
    t = _COMMAND.sub(" ", t.split("\n\n")[0])
    t = re.sub(r"[«»\"“”?!:;,.()]", " ", t)
    return " ".join(t.split())[:limit].strip()


def on_topic(results: list[dict], request: str) -> bool:
    """At least one result shares two content words with the request (one when the request has only one or two).
    The seam for grounding.relevant (fix/research-correction): its stricter test replaces this one once shared."""
    want = set(terms(subject_query(request) or request))
    if not want:
        return bool(results)
    need = 1 if len(want) <= 2 else 2
    for r in results or []:
        got = set(terms(f"{r.get('title') or ''} {r.get('snippet') or ''}"))
        if len(want & got) >= need:
            return True
    return False


# ---------------------------------------------------------------- the ladder state


@dataclass
class Rung:
    action: str
    query: str = ""
    alt_query: str = ""
    urls: list[str] = field(default_factory=list)
    name: str = ""
    why: str = ""
    source: str = "model"  # model | fallback


@dataclass
class Ladder:
    # the ladder's own clock starts at its first rung (``start``), never at the turn's start: a first search and
    # answer of 20 s or more is ordinary for a local model and must not use up the retries before any has run
    # (review of 04/12/2026). The turn's own limit is the deadline check (``MIN_LEFT_S`` in ``exempt``).
    t0: float | None = None
    rounds: int = 0
    rungs: list[dict] = field(default_factory=list)
    tried: list[str] = field(default_factory=list)  # folded queries and URLs already asked this turn (anti-repeat)
    choice: dict = field(default_factory=dict)  # how the last rungs were chosen (model, fallback and why)
    searches: int = 0

    def start(self) -> None:
        if self.t0 is None:
            self.t0 = time.monotonic()

    def elapsed(self) -> float:
        return 0.0 if self.t0 is None else time.monotonic() - self.t0

    def left(self) -> float:
        return MAX_SECONDS - self.elapsed()

    def stop_reason(self) -> str:
        """Why the ladder cannot run another round ('' when it can): rounds or rungs used up, its own time spent."""
        if self.rounds >= MAX_ROUNDS:
            return "rounds"
        if self.room() <= 0:
            return "rungs"
        if self.left() <= 0:
            return "time"
        return ""

    def room(self) -> int:
        return MAX_RUNGS - len(self.rungs)

    def seen(self, text: str, kind: str = "q") -> bool:
        return key(text, kind) in self.tried

    def mark(self, text: str, kind: str = "q") -> None:
        k = key(text, kind)
        if k[2:] and k not in self.tried:
            self.tried.append(k)

    def as_dict(self) -> dict:
        return {"rounds": self.rounds, "rungs": list(self.rungs), "choice": dict(self.choice),
                "seconds": round(self.elapsed(), 2)}  # fmt: skip


def key(text: str, kind: str = "q") -> str:
    """What makes two attempts the same: a query's content words in any order (« Kylian Mbape transfer fee to
    Real » is « Kylian Mbape transfer fee Real »), a name folded, a URL as it is."""
    if kind == "u":
        return "u:" + str(text or "").strip()
    if kind == "n":
        return "n:" + fold(text)
    words = sorted(set(terms(text))) or fold(text).split()
    return "q:" + " ".join(words)


_KIND = {"query": "q", "alt_query": "q", "url": "u", "name": "n"}


def tried_from(steps) -> list[tuple[str, str]]:
    """What this turn already asked: every web query (and its alternative), every page read, every name looked up."""
    out: list[tuple[str, str]] = []
    for s in steps or []:
        a = getattr(s, "arguments", None) or {}
        for k, kind in _KIND.items():
            v = str(a.get(k) or "").strip()
            if v and (v, kind) not in out:
                out.append((v, kind))
    return out


# ---------------------------------------------------------------- the model's choice


def schema(allowed: set[str]) -> dict:
    actions = [a for a in ACTIONS if _usable(a, allowed)]
    return {
        "type": "object",
        "properties": {
            "steps": {
                "type": "array", "minItems": 1, "maxItems": 2,
                "items": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": actions},
                        "query": {"type": "string", "maxLength": 120},
                        "alt_query": {"type": "string", "maxLength": 120},
                        "urls": {"type": "array", "items": {"type": "string", "maxLength": 300}, "maxItems": 2},
                        "name": {"type": "string", "maxLength": 80},
                        "why": {"type": "string", "maxLength": 120},
                    },
                    "required": ["action"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["steps"],
        "additionalProperties": False,
    }  # fmt: skip


def _usable(action: str, allowed: set[str]) -> bool:
    if action in ("spell_fix", "disambiguate"):  # a corrected name: on the web, or as an encyclopedia card
        return bool({"web_search", "lookup_entity"} & set(allowed))
    if action in SEARCHING:
        return "web_search" in allowed
    if action == "read_pages":
        return "read_page" in allowed
    if action == "encyclopedia":
        return "lookup_entity" in allowed
    return True


PROMPT = {
    "fr": (
        "Tu es le planificateur de recherche de Bird. La réponse ci-dessous abandonne trop tôt. Choisis 1 ou 2 "
        "prochaines étapes pour trouver l'information, sans répéter ce qui a déjà été essayé.\n"
        "Actions : reformulate (autres mots), spell_fix (orthographe corrigée d'un nom), other_language (même "
        "recherche en anglais ou en français), relax_recency (sans filtre de date), broaden (moins de mots), narrow "
        "(plus précis : numéro de loi, année, nom complet), disambiguate (préciser le sens), read_pages (lire 1-2 "
        "pages déjà trouvées, URL exactes), encyclopedia (fiche d'une personne, d'un lieu, d'une organisation : "
        "name), news (actualité récente), ask_user (une seule question précise si la demande est ambiguë, ou si "
        "elle porte sur les données de la personne elle-même : ses dépenses, ses ventes, ses fichiers, que le web "
        "n'a pas), answer "
        '(assez d\'éléments).\nRéponds en JSON : {"steps": [{"action": …, "query": …, "alt_query": …, '
        '"urls": […], "name": …, "why": …}]}'
    ),
    "en": (
        "You are Bird's search planner. The answer below gives up too early. Choose 1 or 2 next steps to find the "
        "information, never repeating what was already tried.\nActions: reformulate (other words), spell_fix "
        "(corrected spelling of a name), other_language (the same search in English or French), relax_recency (no "
        "date filter), broaden (fewer words), narrow (more specific: law number, year, full name), disambiguate "
        "(say which meaning), read_pages (read 1-2 pages already found, exact URLs), encyclopedia (card of a "
        "person, place or organisation: name), news (recent news), ask_user (one precise question if the request "
        "is ambiguous, or if it is about the user's own data: their spending, sales, files, which the web does not "
        'hold), answer (enough was found).\nAnswer in JSON: {"steps": [{"action": …, "query": …, '
        '"alt_query": …, "urls": […], "name": …, "why": …}]}'
    ),
}
PREFIX = '{"steps":'
STOP = ["<|im_end|>", "<|endoftext|>", "\n\n"]


def _ends(answer: str, head: int = 220, tail: int = 260) -> str:
    """The answer's beginning and its end: what is missing is usually said last (« les quatre années précédentes ne
    figurent pas… »), beyond the first 300 characters the planner used to see."""
    a = " ".join(str(answer or "").split())
    return a if len(a) <= head + tail else a[:head] + " […] " + a[-tail:]


def _prompt_messages(request: str, answer: str, tried: list[str], found: list[str], lang: str) -> list[dict]:
    en = lang == "en"
    lines = [f"{'Request' if en else 'Demande'} : {str(request or '')[:400]}",
             f"{'Answer that gives up' if en else 'Réponse qui abandonne'} : {_ends(answer)}",
             f"{'Already tried' if en else 'Déjà essayé'} : {'; '.join(tried[:8]) or '—'}",
             f"{'Pages found' if en else 'Pages trouvées'} : {'; '.join(found[:6]) or '—'}"]  # fmt: skip
    return [{"role": "system", "content": PROMPT["en" if en else "fr"]}, {"role": "user", "content": "\n".join(lines)}]


def choose(llm, tok, request: str, answer: str, ladder: Ladder, *, steps=(), found: list[str] | None = None,
           allowed: set[str], lang: str = "fr", said: str = "", deadline: float | None = None,
           structured: str | None = None, fallback_ok: bool = True) -> list[Rung]:  # fmt: skip
    """The next rungs: the model's structured choice, validated; the fallback when the endpoint cannot enforce a
    schema or the choice is unusable. Never raises."""
    found = [u for u in (found or []) if u]
    room = min(2, ladder.room())
    if room <= 0:
        return []
    why = ""
    try:
        from birds.harness import router

        if router.probeable(llm):
            t0 = time.monotonic()
            budget = min(CHOICE_BUDGET_S, max(0.5, (deadline or t0 + 60) - t0 - MIN_LEFT_S + 4))
            kind = router.structured_kind(llm, deadline=t0 + budget) if structured is None else structured
            from birds.render import prompt as render_prompt

            p = render_prompt(tok, _prompt_messages(request, answer, ladder.tried, found, lang), [], False) + (
                "" if kind else PREFIX
            )
            extra = {"temperature": 0, **router.structured_extra(kind, schema(allowed))}
            out = llm.generate(p, CHOICE_TOKENS, STOP, deadline=t0 + budget, extra=extra)
            raw = (out.get("text") or "").strip()
            if not kind and not raw.startswith("{"):
                raw = PREFIX + raw
            obj = json.loads(raw[raw.find("{") : raw.rfind("}") + 1]) if "{" in raw else None
            ladder.choice = {
                "source": "model",
                "kind": kind or "prompt",
                "seconds": round(time.monotonic() - t0, 2),
                "usage": {k: out.get(k) for k in ("prompt_tokens", "completion_tokens") if k in out},
            }
            got = validate(obj, request, ladder, found=found, allowed=allowed, said=said)[:room]
            if got:
                return got
            why = "invalid" if obj is not None else "invalid_json"
        else:
            why = "no_endpoint"
    except Exception as e:  # noqa: BLE001 - an endpoint failure or a client bug never breaks the turn
        why = type(e).__name__
    if not fallback_ok:
        # work handed back on a subject nothing says is public: only the model's own choice sends a search
        ladder.choice = {**ladder.choice, "source": "none", "why": why}
        return []
    rungs = fallback(request, steps, found, ladder, allowed, lang, answer)[:room]
    ladder.choice = {**ladder.choice, "source": "fallback", "why": why}
    return rungs


def _shares_word(query: str, *texts: str) -> bool:
    want = set(terms(query))
    have: set[str] = set()
    for t in texts:
        have |= set(terms(t))
    return bool(want & have)


def _safe(query: str) -> bool:
    from birds.harness import guard

    return not guard.scan_injection(query)


def validate(obj, request: str, ladder: Ladder, *, found: list[str], allowed: set[str], said: str = "") -> list[Rung]:
    """The model's rungs that can run: a known action this deployment allows, a query that shares a word with what
    the user wrote (or a name the turn found), not already tried, with no instruction in it; URLs from this turn's
    results only."""
    if not isinstance(obj, dict) or not isinstance(obj.get("steps"), list):
        return []
    out: list[Rung] = []
    for x in obj["steps"][:2]:
        if not isinstance(x, dict) or x.get("action") not in ACTIONS or not _usable(x["action"], allowed):
            continue
        a = str(x["action"])
        q = " ".join(str(x.get("query") or "").split())[:120]
        alt = " ".join(str(x.get("alt_query") or "").split())[:120]
        name = " ".join(str(x.get("name") or "").split())[:80]
        why = " ".join(str(x.get("why") or "").split())[:120]
        if a in ("ask_user", "answer"):
            out.append(Rung(a, why=why))
            continue
        if a == "read_pages":
            urls = [u for u in (x.get("urls") or []) if isinstance(u, str) and u in found and not ladder.seen(u, "u")]
            if urls:
                out.append(Rung(a, urls=urls[:2], why=why))
            continue
        if a == "encyclopedia" or (a in ("spell_fix", "disambiguate") and name and not q):
            # a corrected name must stay close to a word of the request (« Maradona » for « maradonna »)
            if (
                name
                and _safe(name)
                and not ladder.seen(name, "n")
                and (_shares_word(name, request, said) or _near_words(name, request))
            ):
                out.append(Rung(a, name=name, why=why))
            continue
        if not q or not _safe(q) or ladder.seen(q):
            continue
        if not (_shares_word(q, request, said) or _near_words(q, request) or
                (a == "other_language" and _cognate(q, request, said))):  # fmt: skip
            continue
        if alt and (not _safe(alt) or ladder.seen(alt)):
            alt = ""
        out.append(Rung(a, query=q, alt_query=alt, why=why))
    return out


def _cognate(query: str, *texts: str) -> bool:
    """A query in the other language still carries something of the request: a name, a number, or a word with the
    same root (« transparence » / « transparency », « Star Academy »). Never a free query that only passed the
    injection scan."""
    mine = [w for w in fold(query).split() if len(w) >= 3 or w.isdigit()]
    asked = {w for t in texts for w in fold(t).split() if len(w) >= 3 or w.isdigit()}
    for w in mine:
        for a in asked:
            if w == a or (len(w) >= 5 and len(a) >= 5 and w[:5] == a[:5]):
                return True
    return False


def _near_words(text: str, request: str) -> bool:
    """A corrected spelling: one of its words is one or two letters from a word of the request (« Maradona » /
    « maradonna »)."""
    from difflib import SequenceMatcher

    asked = [w for w in fold(request).split() if len(w) >= 4]
    for w in fold(text).split():
        if len(w) < 4:
            continue
        for a in asked:
            if a != w and SequenceMatcher(None, a, w).ratio() >= 0.8:
                return True
    return False


# ---------------------------------------------------------------- the safety net: rungs from what happened


def _suggestion(steps) -> str:
    """A spelling the turn already found: Wikipedia's suggestion on an empty lookup, or the spelling branch's
    correction (Context.spelling)."""
    for s in reversed(list(steps or [])):
        info = getattr(s, "info", None) or {}
        if getattr(s, "tool", "") == "lookup_entity" and info.get("found") == 0:
            sug = info.get("suggest") or {}
            if sug.get("title") and not sug.get("first_party"):
                return str(sug["title"])
    return ""


def _variants(name: str) -> list[str]:
    try:
        from birds.harness import spelling  # fix/citations-entity: the shared spelling helpers
    except ImportError:
        return []
    try:
        return list(spelling.variants(name))[:2]
    except Exception:  # noqa: BLE001
        return []


def _swap(query: str, asked: str, title: str) -> str:
    try:
        from birds.harness import spelling

        got = spelling.swap(query, asked, title)
        if got:
            return got
    except Exception:  # noqa: BLE001 - absent on this branch, or no match
        pass
    rx = re.compile(re.escape(asked), re.I)
    return rx.sub(title, query) if rx.search(query) else f"{title} {query}".strip()


def _ranked(found: list[str], steps, request: str) -> list[str]:
    """This turn's result pages, the one whose title and snippet share most words with the request first."""
    want = set(terms(subject_query(request) or request))
    seen: dict[str, int] = {}
    for s in steps or []:
        for r in (getattr(s, "info", None) or {}).get("seen") or []:
            u = str(r.get("url") or "")
            if u in found and u not in seen:
                seen[u] = len(want & set(terms(f"{r.get('title') or ''} {r.get('snippet') or ''}")))
    return sorted(seen, key=lambda u: -seen[u]) if seen else list(found)


# « Les prix et les caractéristiques de chaque abonnement ne figurent pas dans les résultats » : what the answer
# itself says is missing, in the answer's own words
_MISSING = re.compile(
    r"(?i)(?:^|[.\n:;]\s*)([^.\n|:;]{4,140}?)\s+(?:ne\s+(?:figurent?|sont|est|apparaissent?)\s+pas\s+"
    r"(?:dans|pr[ée]cis|indiqu|mentionn|disponible|donn|fourni)|(?:is|are)\s+not\s+(?:in\s+the|given|listed|"
    r"mentioned|available|provided|stated))"
)
_FILLER = {"chaque", "chacun", "chacune", "leurs", "autres", "cette", "these", "those", "each", "every", "their",
           "other", "exact", "exacts", "exactes", "precis", "precises", "detailles", "details"}  # fmt: skip


def missing_words(answer: str, subject: str, limit: int = 3) -> list[str]:
    """The words of what a give-up says is missing, those of the subject left out (« prix », « caractéristiques »)."""
    m = _MISSING.search(str(answer or ""))
    if not m:
        return []
    have, said, out = set(terms(subject)), fold(subject).split(), []
    for w in re.findall(r"[^\W\d_]{4,}", m.group(1)):
        stem = terms(w)
        if any(x.startswith(fold(w)) or fold(w).startswith(x) for x in said if len(x) > 3):
            continue  # « plan » when the subject says « plans »
        if stem and stem[0] not in have and fold(w) not in _FILLER and w.lower() not in [o.lower() for o in out]:
            out.append(w.lower())
    return out[:limit]


def fallback(request: str, steps, found: list[str], ladder: Ladder, allowed: set[str], lang: str,
             answer: str = "") -> list[Rung]:  # fmt: skip
    """Rungs chosen without the model (logged as ``persist_fallback``): the spelling the turn found, the
    encyclopedia for a name never looked up, the user's own words without date filter, then broader, then the most
    promising pages already found."""
    out: list[Rung] = []
    web = "web_search" in allowed
    subject = subject_query(request) or " ".join(str(request or "").split())[:90]
    steps = list(steps or [])
    looked = [s for s in steps if getattr(s, "tool", "") == "lookup_entity"]
    searched = [s for s in steps if getattr(s, "tool", "") == "web_search"]
    sug = _suggestion(steps)
    if sug and not ladder.seen(sug, "n"):
        asked = str((getattr(looked[-1], "info", None) or {}).get("asked") or
                    (getattr(looked[-1], "arguments", None) or {}).get("name") or "") if looked else ""  # fmt: skip
        fixed = []
        if "lookup_entity" in allowed:
            fixed.append(Rung("spell_fix", name=sug, why="suggestion", source="fallback"))
        if web:
            q = _swap(subject, asked, sug) if asked else sug
            if not ladder.seen(q):
                # a detail beyond the card (« transfer fee », « date de publication »): the web first
                fixed.insert(0 if not _entity_ask(request) else len(fixed),
                             Rung("spell_fix", query=q, why="suggestion", source="fallback"))  # fmt: skip
        out += fixed
    who = _entity_ask(request)
    name = _entity_name(request) if who else _proper_name(request)
    card: list[Rung] = []
    if name and "lookup_entity" in allowed and not any(fold(name) == fold(
            str((getattr(s, "arguments", None) or {}).get("name") or "")) for s in looked):  # fmt: skip
        if not ladder.seen(name, "n"):
            card.append(Rung("encyclopedia", name=name, why="no_card", source="fallback"))
        for v in _variants(name)[:1]:
            if not ladder.seen(v, "n"):
                card.append(Rung("spell_fix", name=v, why="variant", source="fallback"))
    words: list[Rung] = []
    lacking = missing_words(answer, subject) if web and subject else []
    if lacking:
        # the answer named what it lacks: the subject is searched again with those words, before anything broader
        q = f"{subject} {' '.join(lacking)}"[:120]
        if not ladder.seen(q):
            words.append(Rung("narrow", query=q, why="missing_words", source="fallback"))
    if web and subject and not ladder.seen(subject):
        words.append(Rung("reformulate", query=subject, why="user_words", source="fallback"))
    # « qui était maradonna »: the card first; « audiences de la Star Academy »: the user's own words first
    out += card + words if who else words + card
    if web:
        broad = " ".join(subject.split()[:4])
        if broad and not ladder.seen(broad) and persist_key(broad) != persist_key(subject):
            out.append(Rung("broaden", query=broad, why="fewer_words", source="fallback"))
    pages = [u for u in _ranked(found, steps, request) if not ladder.seen(u, "u")][:2]
    if pages and "read_page" in allowed:
        # results were there and the answer still gave up: the snippets were thin, the two best pages are read
        out.insert(0 if searched and not sug else len(out), Rung("read_pages", urls=pages, why="snippets",
                                                                  source="fallback"))  # fmt: skip
    # one action of each kind first, so two rungs never do the same thing twice
    uniq: list[Rung] = []
    for r in out:
        same = (r.action, fold(r.query), fold(r.name), " ".join(r.urls))
        if same not in [(u.action, fold(u.query), fold(u.name), " ".join(u.urls)) for u in uniq]:
            uniq.append(r)
    return uniq


_ENTITY_ASK = re.compile(
    r"^\W*(?:qui\s+(?:est|était|etait|sont|étaient)|c['’]est\s+qui|who\s+(?:is|was|are|were)|"
    r"(?:âge|age|hauteur|taille|population|date\s+de\s+naissance|naissance|fondateur|capitale|superficie)\s+(?:de|d['’]|du|des|of)|"
    r"how\s+(?:old|tall|high)\s+is|what\s+is)\b",
    re.I,
)


def _entity_ask(request: str) -> bool:
    return bool(_ENTITY_ASK.search(str(request or "").strip()))


def _entity_name(request: str) -> str:
    t = re.sub(r"\s+c['’]est\s+quoi\b.*$", "", str(request or "").strip(), flags=re.I)
    t = re.sub(r"^\W*(?:qui\s+(?:est|était|etait|sont|étaient)|c['’]est\s+qui|who\s+(?:is|was|are|were)|"
               r"(?:âge|age|hauteur|taille|population|date\s+de\s+naissance|naissance|fondateur|capitale|superficie)"
               r"\s+(?:de\s+la|de\s+l['’]|de|d['’]|du|des|of(?:\s+the)?)|how\s+(?:old|tall|high)\s+is|what\s+is)\s*",
               "", t, flags=re.I)  # fmt: skip
    t = re.split(r"[,;:(]", t)[0]
    t = re.sub(r"[?!.]+$", "", t).strip(' «»"')
    return " ".join(t.split()[:5])[:80]


def persist_key(text: str) -> str:
    return key(text, "q")


_CAP = re.compile(r"\b[A-ZÀ-ÖØ-Þ][\w’'-]+(?:\s+(?:de\s+|d['’]|von\s+|van\s+|le\s+|la\s+)?[A-ZÀ-ÖØ-Þ][\w’'-]+)*")
_NOT_NAMES = {"je", "le", "la", "les", "un", "une", "qui", "que", "quel", "quelle", "fais", "donne", "the", "a", "who",
              "what", "how", "table", "tableau", "liste", "compare", "non", "oui", "c", "ca", "ça"}  # fmt: skip


def _proper_name(request: str) -> str:
    """A capitalised name in the request (« Nikola Tesler », « Kylian Mbape », « Shakespear »): two capitalised
    words anywhere, or one that does not open the sentence. '' when there is none (a lowercase request)."""
    t = str(request or "").split("\n\n")[0]
    for m in _CAP.finditer(t):
        words = m.group(0).split()
        if words and fold(words[0]) in _NOT_NAMES:
            words = words[1:]
        if not words:
            continue
        if len(words) >= 2 or m.start() > 0:
            return " ".join(words[:4])[:80]
    return ""


# ---------------------------------------------------------------- the calls the harness runs


def calls(rungs: list[Rung], allowed: set[str]) -> list[tuple[dict, dict]]:
    """Each rung as a tool call and the tag its step carries (``info``: auto, ladder action, why)."""
    out: list[tuple[dict, dict]] = []
    for r in rungs:
        tag = {"auto": True, "ladder": r.action, "why": r.why[:120], "source": r.source}
        if r.action == "read_pages" and "read_page" in allowed:
            for u in r.urls[:2]:
                out.append(({"name": "read_page", "arguments": {"url": u}}, dict(tag)))
        elif r.name and "lookup_entity" in allowed and r.action in ("encyclopedia", "spell_fix", "disambiguate"):
            out.append(({"name": "lookup_entity", "arguments": {"name": r.name}}, dict(tag, detail=r.name)))
        elif r.query and "web_search" in allowed:
            args: dict = {"query": r.query}
            if r.alt_query:
                args["alt_query"] = r.alt_query
            if r.action == "news":
                args["recency"] = "month"
            out.append(({"name": "web_search", "arguments": args}, dict(tag, detail=r.query)))
    return out


def record(ladder: Ladder, rungs: list[Rung]) -> None:
    for r in rungs:
        ladder.rungs.append({k: v for k, v in asdict(r).items() if v not in ("", [], None)})
        for x, kind in [(r.query, "q"), (r.alt_query, "q"), (r.name, "n"), *((u, "u") for u in r.urls)]:
            if x:
                ladder.mark(x, kind)


# ---------------------------------------------------------------- what the model is told after the ladder

_LABEL = {
    "fr": {"reformulate": "Nouvelle recherche", "spell_fix": "Orthographe corrigée", "other_language":
           "Recherche dans l'autre langue", "relax_recency": "Recherche sans filtre de date", "broaden":
           "Recherche élargie", "narrow": "Recherche plus précise", "disambiguate": "Sens précisé", "read_pages":
           "Lecture de la page", "encyclopedia": "Fiche encyclopédique", "news": "Recherche dans l'actualité"},
    "en": {"reformulate": "New search", "spell_fix": "Spelling corrected", "other_language":
           "Search in the other language", "relax_recency": "Search without date filter", "broaden":
           "Broader search", "narrow": "More specific search", "disambiguate": "Meaning narrowed", "read_pages":
           "Page read", "encyclopedia": "Encyclopedia card", "news": "News search"},
}  # fmt: skip


def label(action: str, lang: str) -> str:
    return _LABEL["en" if lang == "en" else "fr"].get(action, action)


def summary(ladder: Ladder, lang: str) -> str:
    """« 2 recherches, 1 page lue, 1 fiche » — what the ladder did, for the note and the answer."""
    n_web = sum(1 for r in ladder.rungs if r.get("query"))
    n_page = sum(len(r.get("urls") or []) for r in ladder.rungs)
    n_card = sum(1 for r in ladder.rungs if r.get("name"))
    en = lang == "en"
    parts = []
    if n_web:
        parts.append(
            f"{n_web} {'search' if en else 'recherche'}{'es' if en and n_web > 1 else ('s' if n_web > 1 else '')}"
        )
    if n_page:
        parts.append(
            f"{n_page} {'page' if en else 'page'}{'s' if n_page > 1 else ''} {'read' if en else 'lue' + ('s' if n_page > 1 else '')}"
        )
    if n_card:
        parts.append(f"{n_card} {'encyclopedia card' if en else 'fiche encyclopédique'}{'s' if n_card > 1 else ''}")
    return ", ".join(parts)


NOTE = (
    "\n\n[Bird note — persistence] Before answering « not found », Bird tried again: {done}. Now write your best "
    "answer in the user's language, from the results of this turn only:\n"
    "1. what the results do say, each fact followed by the number of its result in brackets, [1] or [2] (a table or chart only from these figures);\n"
    "2. what remains uncertain or was not found, in one sentence, naming what was searched;\n"
    "3. at most ONE precise question or ONE concrete next step.\n"
    "Never answer only « je ne sais pas » / « je n'ai rien trouvé », never say you cannot without the data when "
    "results above hold that data (the user's own records — their spending, sales, files — are never on the web: "
    "ask for them), and never give a figure, date or name that is not in a result of this turn. If truly "
    "nothing relevant was found, say which sources were searched and what that suggests (another spelling, an "
    "event that has not happened yet, a business too small to be listed), then the one next step."
)


def note(ladder: Ladder, lang: str) -> str:
    return NOTE.format(done=summary(ladder, "en") or "another search")
