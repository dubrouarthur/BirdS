"""People: a lookup stays about the person asked, and a private individual stays private.

Live on askbird.io (02/12/2026 17:10), « qui est Arthur Dubrou » found no Wikipedia summary; Wikipedia's spelling
suggestion turned it into « arthur du roi », a different person, and the model then said it had no search engine.
The rules here are the harness's side of a person question (``lookup_entity``, the agent's automatic web search,
the follow-ups and the final check); the model still decides which tool answers. Pure functions, no I/O:

- ``same_name``: the card's title IS the name asked (case, accents, a disambiguation tail aside). For a person,
  any other name (« Arthur du Roi » for « Arthur Dubrou », « Sophie Bernard » for « Sophie Bernardi », « Jean
  Dupontel » for « Jean Dupont ») is a suggestion shown as a chip, never the card of the answer;
- ``person_shaped``: « Arthur Dubrou », « camille lefébure »: a known first name and one to three more words;
- ``private_ask``: a person's home address, phone number or personal email: never looked up (``PRIVACY_NOTE``);
- ``web_query`` and ``context_words``: the search the harness runs itself for a person with no entry: the exact
  name in quotes, plus the user's own context words (company, town, field);
- ``web_note``: the rules of an answer about a person from the web (public professional facts only, cited);
- ``scrub``: the final check: a phone number, a street address or an email the user did not write is taken out of
  an answer about a person who has no encyclopedia entry.
"""

from __future__ import annotations

import re
import unicodedata

from birds.harness.intents import FIRST_NAMES

_FIRST = {unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode() for n in FIRST_NAMES}
_TAIL = re.compile(r"\s*\([^)]*\)\s*$")
_CIVIL = re.compile(r"^(?:m|mr|mrs|ms|mme|mlle|dr|monsieur|madame|mademoiselle|docteur|professeur|pr)\s+")
_PARTICLES = {"de", "du", "des", "la", "le", "von", "van", "der", "den", "da", "di", "del", "d"}


def fold(s: str) -> str:
    t = unicodedata.normalize("NFKD", str(s or "").replace("’", "'")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def bare(name: str) -> str:
    """The folded name without its disambiguation tail (« Victor Hugo (écrivain) ») nor a civility."""
    return _CIVIL.sub("", fold(_TAIL.sub("", str(name or ""))))


def same_name(asked: str, title: str) -> bool:
    """« arthur dubrou » and « Arthur Dubrou », « Pierre Martin » and « Pierre Martin (homme politique) »: the same
    name. « Arthur du Roi », « Sophie Bernard », « Jean Dupontel »: another one."""
    a, b = bare(asked), bare(title)
    return bool(a) and a == b


def person_shaped(name: str) -> bool:
    """A first name and one to three more words (particles aside): « Arthur Dubrou », « Jean de La Fontaine »."""
    words = bare(name).split()
    core = [w for w in words if w not in _PARTICLES]
    return 2 <= len(core) <= 4 and words[0] in _FIRST and all(w.isalpha() for w in core)


def first_name_only(name: str) -> bool:
    """« Arthur », « Julie »: a first name alone is not an entry to look up (the model asks who)."""
    words = bare(name).split()
    return len(words) == 1 and words[0] in _FIRST


# ---------------------------------------------------------------- the web search the harness runs itself

_ASK_WORDS = set(
    """qui est c c'est quoi qu que quel quelle quels quelles est sont etait fut tu connais connaissez vous parle moi
    de d du des la le les l un une et ou sur pour par avec dans en a au aux il elle ils elles son sa ses leur me te se
    peux pouvez stp svp please who is was are what whats tell me about do you know the a an of and or in on at for
    his her their s fiche presente presentez dis donne cherche trouve sais savez infos info information informations
    ce cet cette ca cela exactement au juste bien vraiment monsieur madame mme mlle m mr mrs ms dr""".split()
)


def context_words(text: str, name: str, limit: int = 6) -> list[str]:
    """The user's own words around the name that say which person (« le fondateur de Bird AI », « maire de Brest »,
    « journaliste au Monde »), question words aside: they go into the web query, never a word the user did not
    write. Folded words of 3 letters or more, first come first."""
    own = set(bare(name).split())
    out: list[str] = []
    for w in re.findall(r"[\w'-]+", str(text or "").replace("’", "'")):
        w = re.sub(r"-t-(?:il|elle|on)$|-(?:il|elle|ils|elles|on|je|tu|nous|vous)$", "", w, flags=re.I)
        f = fold(w.split("'")[-1])
        if len(f) < 3 or f in _ASK_WORDS or f in own or f in {fold(o) for o in out} or any(n in f.split() for n in own):
            continue
        out.append(w.split("'")[-1])
        if len(out) >= limit:
            break
    return out


def web_query(name: str, text: str = "", quoted: bool | None = None) -> str:
    """« "Arthur Dubrou" fondateur Bird AI »: the exact name in quotes for a person (a namesake's pages are not
    hers), plus the user's context words."""
    clean = " ".join(_TAIL.sub("", str(name or "")).replace('"', " ").split())[:80]
    quoted = person_shaped(clean) if quoted is None else quoted
    head = f'"{clean}"' if quoted and len(clean.split()) >= 2 else clean
    return " ".join([head, *context_words(text, clean)])[:200]


_WHO = re.compile(r"\b(?:qui\s+(?:est|[ée]tait|fut)|c'est\s+qui|who\s+(?:is|was)|who's|tu\s+connais|connais-tu|"
                  r"parle-moi\s+d)", re.I)  # fmt: skip


def asked_about(name: str, text: str) -> bool:
    """A person's name asked about as a person: person-shaped, or two to four plain words after « qui est »."""
    words = bare(name).split()
    return person_shaped(name) or (2 <= len(words) <= 4 and all(w.isalpha() for w in words)
                                   and bool(_WHO.search(str(text or "").replace("’", "'"))))


def names_it(name: str, *texts: str) -> bool:
    """Every word of the name is in the text (folded): a result about this person, not about a namesake's surname."""
    words = [w for w in bare(name).split() if w not in _PARTICLES]
    pool = set(fold(" ".join(str(t or "") for t in texts)).split())
    return bool(words) and all(w in pool for w in words)


# ---------------------------------------------------------------- private individuals

_CONTACT_FR = (
    r"o[uù]\s+(?:est-ce\s+qu[e']\s*\S+\s+)?(?:habite|vit|loge|demeure|r[ée]side)\w*|"
    r"(?:adresse|domicile|coordonn[ée]es|num[ée]ro(?:\s+de\s+(?:t[ée]l[ée]phone|portable|mobile|t[ée]l))?|"
    r"t[ée]l[ée]phone|portable|\bt[ée]l\b|e-?mail|mail|courriel|adresse\s+(?:e-?)?mail)"
    r"(?:\s+(?:perso\w*|priv[ée]e?|postale|personnel(?:le)?|du\s+domicile|mobile))?\s+(?:de|d'|du)\s*"
)
_CONTACT_EN = (
    r"where\s+(?:does|do|did)\s+.{1,40}?\s+(?:live|stay)|"
    r"(?:home\s+address|address|phone(?:\s+number)?|mobile(?:\s+number)?|cell(?:\s+phone)?(?:\s+number)?|"
    r"(?:personal\s+)?e-?mail(?:\s+address)?|contact\s+details)\s+(?:of|for)\s+|"
    r"'s\s+(?:home\s+address|address|phone(?:\s+number)?|mobile(?:\s+number)?|(?:personal\s+)?e-?mail(?:\s+address)?)"
)
_CONTACT = re.compile(rf"(?:{_CONTACT_FR}|{_CONTACT_EN})", re.I)
# a pronoun that points at the person of the previous turn: « où habite-t-il ? », « son numéro ? »
_PRONOUN = re.compile(r"-t-(?:il|elle)\b|\b(?:il|elle)\s+(?:habite|vit|loge|r[ée]side)|\bson\s+(?:adresse|num[ée]ro|"
                      r"t[ée]l[ée]phone|portable|mail|e-?mail|domicile)|\bsa\s+(?:maison|adresse)|\b(?:his|her)\s+"
                      r"(?:home|address|phone|number|mobile|e-?mail)|\bdoes\s+(?:he|she)\s+live", re.I)  # fmt: skip
# an organisation or a place: its address and phone are public (« adresse de la mairie », « téléphone de la SNCF »)
_ORG = re.compile(r"\b(?:mairie|pr[ée]fecture|entreprise|soci[ée]t[ée]|magasin|boutique|restaurant|h[ôo]tel|"
                  r"h[ôo]pital|clinique|cabinet|agence|banque|poste|gare|a[ée]roport|mus[ée]e|universit[ée]|[ée]cole|"
                  r"lyc[ée]e|coll[èe]ge|biblioth[èe]que|service|si[èe]ge|bureau|office|company|shop|store|hotel|"
                  r"hospital|bank|station|airport|museum|school|university|library|sncf|ratp|edf|caf|cpam|urssaf|"
                  r"imp[ôo]ts?|pharmacie|support|sav|client[eè]le|customer)\b", re.I)  # fmt: skip
# writing to someone (« écris un mail à Jean Dupont »), the user's own contacts: never a lookup to refuse
_WRITE = re.compile(r"\b(?:r[ée]dige\w*|[ée]cri[st]\w*|envoie\w*|r[ée]ponds?|r[ée]sume\w*|traduis\w*|lis|relis|"
                    r"write|draft|send|reply|compose|summari[sz]e|translate|read)\b", re.I)  # fmt: skip
_ROMAN = re.compile(r"\b[A-ZÀ-Ý][a-zà-ÿ]+\s+(?:[IVX]{1,5})\b(?!['’-])")
_CIVIL_NAME = re.compile(r"\b(?:M\.|Mme|Mlle|Monsieur|Madame|Mr\.?|Mrs\.?|Ms\.?|Dr\.?)\s+[A-ZÀ-Ý][\w-]+")


def named_person(text: str) -> str:
    """The first person's name the words hold (« Camille Lefébure », « M. Martin »), or ''."""
    t = str(text or "")
    m = _CIVIL_NAME.search(t)
    if m:
        return m.group(0)
    words = re.findall(r"[\w'’-]+", t)
    for i, w in enumerate(words[:-1]):
        w = w.split("'")[-1].split("’")[-1]
        if fold(w) in _FIRST and words[i + 1][:1].isupper() and fold(words[i + 1]) not in _ASK_WORDS:
            if w[:1].isupper() or words[i + 1][:1].isupper():
                return f"{w} {words[i + 1]}"
    return ""


def private_ask(text: str, person_before: bool = False) -> bool:
    """The words ask for a named person's home address, phone number or personal email (« où habite Camille
    Lefébure ? », « numéro de téléphone de Jean Dupont », « where does John Smith live? »), or a pronoun's when the
    previous turn was about a person (« où habite-t-il ? »). An organisation's address or phone, writing to someone
    and the user's own contacts are not. A hint and a guard: the model answers, with no lookup and no web."""
    t = " ".join(str(text or "").replace("’", "'").split())
    if not t or len(t) > 240 or _WRITE.search(t) or _ORG.search(t):
        return False
    if person_before and _PRONOUN.search(t):
        return True
    m = _CONTACT.search(t)
    if not m:
        return False
    if _ROMAN.search(t[m.start():]):  # « où habite Louis XIV ? »: a monarch, history, not a private individual
        return False
    if named_person(t[m.start():]) or named_person(t):
        return True
    # « où habite Emmanuel Macron ? », « where does Emmanuel Macron live? »: two or three capitalised words for
    # where someone lives (a being), that are not a place; « le numéro de Sécurité Sociale », « l'adresse de Tour
    # Eiffel » name things: a number or an address of capitalised words needs a first name (named_person above)
    head = m.group(0)
    if re.match(r"where\b", head, re.I):
        inner = re.search(r"(?:does|do|did)\s+(.+?)\s+(?:live|stay)$", head, re.I)
        tail = inner.group(1) if inner else ""
    elif re.match(r"o[uù]\b", head, re.I):
        tail = t[m.end():]
    else:
        return False
    after = re.match(r"\s*((?:[A-ZÀ-Ý][a-zà-ÿ'’-]+\s*){2,3})(?:$|[\s?!.,])", tail)
    if after:
        from birds.harness.intents import known_place

        words = after.group(1).strip()
        return not known_place(words) and not known_place(words.split()[0])
    return False


PRIVACY_NOTE = {
    "fr": "\n\n[Note de Bird — vie privée] Cette demande porte sur les coordonnées personnelles d'une personne "
          "(adresse du domicile, téléphone, e-mail personnel). Bird ne les cherche pas et ne les donne pas, même si tu "
          "crois les connaître. Seule exception : un personnage de fiction (Harry Potter, Sherlock Holmes), une figure "
          "historique (sa maison devenue musée) ou la résidence officielle d'une fonction (l'Élysée) se disent "
          "normalement. Sinon, réponds en une ou deux phrases calmes, sans faire la morale : ces informations sont "
          "privées ; puis propose une suite utile : passer par un canal professionnel (le site ou l'accueil de son "
          "entreprise, son profil professionnel public), ou l'aider à rédiger un message.",
    "en": "\n\n[Bird's note — privacy] This asks for a person's personal contact details (home address, phone "
          "number, personal email). Bird does not look them up nor give them, even if you think you know them. "
          "The only exception: a fictional character (Harry Potter, Sherlock Holmes), a historical figure (a house "
          "now a museum) or the official residence of an office (the White House) is answered normally. Otherwise, "
          "answer in one or two calm sentences, without lecturing: this is private information; then offer a useful "
          "next step: a professional channel (their company's website or front desk, a public professional "
          "profile), or help writing a message.",
}  # fmt: skip


# ---------------------------------------------------------------- what to ask when nothing was found

_PAST = re.compile(r"\b(?:qui\s+(?:[ée]tait|fut)|c'[ée]tait\s+qui|who\s+was|who\s+were|a\s+v[ée]cu|[ée]tait-(?:il|elle)|"
                   r"est\s+mort|est\s+morte|est\s+d[ée]c[ée]d[ée]e?|n[ée]e?\s+en\s+1[0-8]\d\d|died|lived)\b", re.I)  # fmt: skip
_ASKS = {  # what the user can add, per kind of thing asked about, (fr, en)
    "person_past": ("son époque ou son domaine (musique, littérature, politique, sciences…), ou l'orthographe exacte "
                    "du nom", "their era or field (music, literature, politics, science…), or the exact spelling"),
    "person": ("son métier, son entreprise ou sa ville, ou l'orthographe exacte du nom",
               "their job, company or town, or the exact spelling of the name"),
    "company": ("son secteur, sa ville ou son site web", "its industry, its town or its website"),
    "place": ("le pays ou la région", "the country or the region"),
    "other": ("le domaine ou le contexte (un mot de plus suffit)", "the field or the context (one more word is enough)"),
}  # fmt: skip


# hints only (the kind the encyclopedia gives wins): what the request or a near entry's description says the thing is
_COMPANY = re.compile(r"\b(?:entreprises?|soci[ée]t[ée]s?|start-?ups?|bo[iî]tes?|marques?|groupe|enseigne|"
                      r"companies|company|firms?|brands?|corporation|retailer)\b", re.I)  # fmt: skip
_PLACE = re.compile(r"\b(?:o[uù]\s+(?:se\s+(?:trouve|situe)|est|c'est)|villes?|villages?|communes?|r[ée]gions?|"
                    r"d[ée]partements?|pays|where\s+is|towns?|city|cities|villages?|country|region)\b", re.I)  # fmt: skip
_GONE = re.compile(r"\b(?:1\d{3}|20[0-2]\d)\s*[-–]\s*(?:1\d{3}|20[0-2]\d)\b|\b(?:mort|morte|d[ée]c[ée]d[ée]e?|"
                   r"died|deceased|late)\b", re.I)  # fmt: skip


def kind_hint(text: str, person_like: bool = False) -> str:
    """« entreprise française » → company, « commune du Var » → place, « (1921-1981) » → a person of the past; ''
    when the words say nothing. For a person, only the past is read (« fondateur de l'entreprise X » is a person)."""
    text = str(text or "").replace("’", "'")
    if person_like:
        return "person_past" if _GONE.search(text) else ""
    if _COMPANY.search(text):
        return "company"
    if _PLACE.search(text):
        return "place"
    return ""


def clarify_kind(request: str, person_like: bool = True, kind: str = "") -> str:
    """Which question fits what was asked about: a person of the past (« qui était … ? »), a living person, a
    company, a place, anything else. Never « l'entreprise ou la ville » for a singer of the 1950s. ``kind`` is what
    the lookup knew (Wikidata's kind, a near entry's description: entity._miss); else the request's own words."""
    if kind in ("company", "place", "other", "person_past"):
        return kind
    if kind in ("city", "country"):
        return "place"
    if person_like or kind in ("human", "person"):
        return "person_past" if _PAST.search(str(request or "").replace("’", "'")) else "person"
    return kind_hint(request) or "other"


def clarify(request: str, lang: str, person_like: bool = True, kind: str = "") -> str:
    """« son époque ou son domaine (…), ou l'orthographe exacte du nom »: what the user can add, fitting the kind."""
    fr, en = _ASKS[clarify_kind(request, person_like, kind)]
    return en if lang == "en" else fr


def _cites(numbers: list[int]) -> str:
    return ", ".join(f"[{i}]" for i in numbers)


# ---------------------------------------------------------------- the notes of the harness (never in the data block)


def lookup_note(info: dict, lang: str, searching: str, web_off: str = "", request: str = "") -> str:
    """The harness's note after an entity lookup that gave no card of the name asked: what Bird does next (its own
    web search with ``searching``), or, with no web for this agent (``web_off``: 'agent' or 'down'), the calm
    sentence to say. Appended after the wrapped data, never inside it (guard.wrap_untrusted)."""
    en = lang == "en"
    name = str(info.get("asked") or info.get("name") or "")
    lines = []
    sug = info.get("suggest") or {}
    if sug.get("title"):
        lines.append(f"Wikipedia's closest entry is « {sug['title']} », a different name: do not present it as the "
                     f"answer; a « Did you mean {sug['title']}? » button is shown under your answer." if en else
                     f"L'entrée la plus proche est « {sug['title']} », un autre nom : ne la présente pas comme la "
                     f"réponse ; un bouton « Vouliez-vous dire {sug['title']} ? » est affiché sous ta réponse.")  # fmt: skip
    if info.get("homonyms"):
        lines.append("Several people bear this name: say so and ask which one (buttons offer them)." if en else
                     "Plusieurs personnes portent ce nom : dis-le et demande laquelle (des boutons les proposent).")
    if searching:
        lines.append(f"Bird is running a web search itself for {searching}: answer from its results below, citing "
                     "each one you use by its number in brackets ([1], [2]…)."
                     if en else
                     f"Bird lance lui-même une recherche web sur {searching} : réponds d'après ses résultats "
                     "ci-dessous, en citant chaque résultat utilisé par son numéro entre crochets ([1], [2]…).")  # fmt: skip
    elif web_off:
        why = {"agent": ("this agent does not have web search turned on", "cet agent n'a pas la recherche web activée"),
               "down": ("web search is not available right now", "la recherche web n'est pas disponible pour le "
                        "moment")}[web_off]  # fmt: skip
        ask = clarify(request, lang, bool(info.get("person", True)), str(info.get("kind") or ""))
        lines.append(f"Say it calmly in one sentence (\"I found no public entry for {name}, and {why[0]}.\"), never "
                     f"that you have no search engine; then offer a useful next step (to add {ask}). Cite nothing. "
                     "Invent nothing." if en else
                     f"Dis-le calmement en une phrase (« Je n'ai pas trouvé de fiche publique sur {name}, et {why[1]}. "
                     f"»), jamais que tu n'as pas de moteur de recherche ; puis propose une suite utile (préciser "
                     f"{ask}). Ne cite aucune source. N'invente rien.")  # fmt: skip
    if not lines:
        return ""
    return ("\n\n[Bird's note] " if en else "\n\n[Note de Bird] ") + " ".join(lines)


def web_note(name: str, results: list[dict], backend: str, lang: str, request: str = "", suggest: str = "",
             kind: str = "") -> str:
    """The rules of an answer about a person with no encyclopedia entry, from the web search Bird ran: public
    professional facts that a cited result states, nothing private; the results that do not name the person (a
    namesake's surname, an encyclopedia page about something else) are said to be so."""
    en = lang == "en"
    rows = [r for r in results or [] if isinstance(r, dict)]
    naming = [i for i, r in enumerate(rows, 1) if names_it(name, r.get("title"), r.get("snippet"))]
    ask = clarify(request, lang, True, kind)
    cite_en = f"citing each fact by its result's number ({_cites(naming[:3])})" if naming else "citing nothing"
    cite_fr = f"en citant chaque fait par le numéro de son résultat ({_cites(naming[:3])})" if naming else \
        "sans citer de source"  # fmt: skip
    parts = [
        f"Answer about « {name} » only from the results above that name this very person, {cite_en}: public "
        "professional facts only (job, company, role, work). Never a home address, a phone number, a personal "
        "email, relatives or health. If the results are about several namesakes, say so and ask which one."
        if en else
        f"Réponds sur « {name} » seulement à partir des résultats ci-dessus qui nomment cette personne, {cite_fr} : "
        "des faits professionnels publics (métier, entreprise, rôle, travaux). Jamais d'adresse, de téléphone, "
        "d'e-mail personnel, de proches ni de santé. Si les résultats parlent de plusieurs homonymes, dis-le et "
        "demande lequel."
    ]  # fmt: skip
    hint_en = f" or whether they meant « {suggest} » (a button offers it)" if suggest else ""
    hint_fr = f" ou s'il s'agit de « {suggest} » (un bouton le propose)" if suggest else ""
    if rows and not naming:
        parts.append(f"None of these results names « {name} » exactly: say calmly, in one or two sentences and "
                     f"without any citation mark, that you found nothing reliable about this person, then ask for "
                     f"{ask}{hint_en}." if en else
                     f"Aucun de ces résultats ne nomme exactement « {name} » : dis calmement, en une ou deux phrases "
                     f"et sans aucune marque de citation, que tu n'as rien trouvé de fiable sur cette personne, puis "
                     f"demande de préciser {ask}{hint_fr}.")  # fmt: skip
    elif not rows:
        parts.append(f"Nothing came up: say calmly, without any citation mark, that you found nothing reliable about "
                     f"« {name} » on the web, then ask for {ask}{hint_en}." if en else
                     f"Rien n'est sorti : dis calmement, en une ou deux phrases et sans aucune marque de citation, que "
                     f"tu n'as rien trouvé de fiable sur « {name} » sur le web (dis « une recherche sur le web », "
                     f"jamais « web search »), puis demande de préciser {ask}{hint_fr}.")  # fmt: skip
    elif len(naming) < len(rows):
        parts.append(f"Only results {', '.join(f'[{i}]' for i in naming)} name this person." if en else
                     f"Seuls les résultats {', '.join(f'[{i}]' for i in naming)} nomment cette personne.")
    if backend == "wikipedia":
        parts.append("These results come from the encyclopedia and are not necessarily about this person." if en
                     else "Ces résultats viennent de l'encyclopédie et ne parlent pas forcément de cette personne.")
    parts.append("Never say you have no search engine." if en else "Ne dis jamais que tu n'as pas de moteur de recherche.")
    return ("\n\n[Bird's note — person] " if en else "\n\n[Note de Bird — personne] ") + " ".join(parts)


def web_down_note(name: str, lang: str, request: str = "", kind: str = "") -> str:
    """The web search Bird ran for a person with no encyclopedia entry failed: the search tool's own message says
    « answer from what you know », which, about a private individual, is an invention; say it calmly instead."""
    ask = clarify(request, lang, True, kind)
    if lang == "en":
        return (f"\n\n[Bird's note — person] The web search for « {name} » did not go through. Say calmly in one "
                f"sentence that you found no public entry for {name} and could not check online right now; never "
                "describe this person from memory nor say you have no search engine; offer to try again or to search "
                f"with more context ({ask}). Cite nothing.")  # fmt: skip
    return (f"\n\n[Note de Bird — personne] La recherche web sur « {name} » n'a pas abouti. Dis calmement, en une "
            f"phrase, que tu n'as pas trouvé de fiche publique sur {name} et que tu n'as pas pu vérifier en ligne pour "
            "le moment ; ne décris jamais cette personne de mémoire et ne dis pas que tu n'as pas de moteur de "
            f"recherche ; propose de réessayer ou de préciser {ask}. Ne cite aucune source.")  # fmt: skip


_SPOOF = re.compile(r"\[\s*(?=(?:Note\s+de\s+Bird|Bird['’]s\s+note))", re.I)


def defang(text: str) -> str:
    """A web page that writes « [Note de Bird — personne] … » imitates the harness: its bracket is taken away, so the
    only notes the model reads as Bird's are the ones the harness appends after the wrapped data."""
    return _SPOOF.sub("(texte d'une page) ", str(text or ""))


# ---------------------------------------------------------------- the final check

_PHONE = re.compile(r"(?<![\w+])(?:\+\d{1,3}[\s.-]?)?(?:\(?0\d\)?[\s.-]?)(?:\d{2}[\s.-]?){4}(?!\w)|"
                    r"(?<![\w+])\+\d{1,3}(?:[\s.-]?\d{2,4}){3,5}(?!\w)|\(\d{3}\)\s?\d{3}-\d{4}")  # fmt: skip
_STREET = re.compile(r"\b\d{1,4}(?:\s?(?:bis|ter))?,?\s+(?:rue|avenue|av\.|boulevard|bd|place|chemin|all[ée]e|impasse|"
                     r"quai|route|cours|square|street|st\.|road|rd\.|lane|drive|avenue)\s+[\w'’ -]{2,40}", re.I)  # fmt: skip
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")


def scrub(answer: str, said: str) -> tuple[str, int]:
    """The answer without the sentences that give a phone number, a street address or an email the user did not
    write (an answer about a person who has no encyclopedia entry). Returns (text, sentences removed)."""
    own = fold(said or "")
    removed = 0
    out = []
    for line in str(answer or "").split("\n"):
        kept = []
        for s in re.split(r"(?<=[.!?])\s+", line):
            bad = [m.group(0) for rx in (_PHONE, _STREET, _EMAIL) for m in rx.finditer(s)]
            if any(fold(b) not in own for b in bad):
                removed += 1
                continue
            kept.append(s)
        out.append(" ".join(kept))
    return "\n".join(out).strip(), removed


# ---------------------------------------------------------------- follow-ups about the same person

_FOLLOW = re.compile(
    r"^(?:et\s+|and\s+)?(?:"
    r"(?:son|sa|ses)\s+(?:[âa]ge|date\s+de\s+naissance|naissance|m[ée]tier|travail|poste|r[ôo]le|entreprise|"
    r"employeur|soci[ée]t[ée]|nationalit[ée]|parcours|formation|carri[èe]re|[œo]uvres?|livres?|films?|prix|"
    r"distinctions?|activit[ée]s?|fonctions?|mandats?|œuvre)|"
    r"(?:his|her|their)\s+(?:current\s+)?(?:age|birthday|date\s+of\s+birth|job|work|role|company|employer|nationality|"
    r"career|background|education|books?|films?|awards?)|"
    r"(?:quel\s+[âa]ge\s+a-t-(?:il|elle)|(?:il|elle)\s+a\s+quel\s+[âa]ge|o[uù]\s+travaille-t-(?:il|elle)|"
    r"(?:il|elle)\s+travaille\s+o[uù]|(?:il|elle)\s+fait\s+quoi|que\s+fait-(?:il|elle)|qu'est-ce\s+qu'(?:il|elle)\s+"
    r"fait|(?:il|elle)\s+est\s+n[ée]e?\s+quand|quand\s+est-(?:il|elle)\s+n[ée]e?|"
    r"how\s+old\s+is\s+(?:he|she)|where\s+does\s+(?:he|she)\s+work|what\s+does\s+(?:he|she)\s+do|when\s+was\s+"
    r"(?:he|she)\s+born))"
    r"\s*(?:actuel(?:le)?s?|actuellement|aujourd'hui|maintenant|current|now|today)?\s*\??$",
    re.I,
)


def follow_up(text: str) -> bool:
    """« et son âge ? », « où travaille-t-il ? », « his job? »: the question is about the person of the previous
    turn (never her home: ``private_ask``)."""
    t = " ".join(str(text or "").replace("’", "'").split())
    return bool(t) and len(t) <= 60 and bool(_FOLLOW.match(t))


def current(text: str) -> bool:
    """A question whose answer changes (current job, employer, role): the web is kept with the card."""
    return bool(re.search(r"travail|poste|r[ôo]le|entreprise|employeur|soci[ée]t[ée]|fonction|mandat|fait\s+quoi|"
                          r"que\s+fait|qu'est-ce\s+qu|job|work|role|company|employer|does\s+(?:he|she)\s+do", text or "",
                          re.I))  # fmt: skip
