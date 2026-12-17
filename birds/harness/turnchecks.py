"""The harness's own checks of a turn, kept from replacing a good answer with a worse one (harness pass 02/12/2026).

Each function here is a HINT read in the words, never the decision: it says whether a reminder the harness was about
to send makes sense, or which short tool result to give instead of running a tool for nothing. Live findings:

- « j'ai besoin d'aide » → « Dites-moi ce qu'il faut faire et je m'en occupe. » was sent back as an unkept promise,
  and became « Je ne fais que ce dont vous me demandez » (``promise``);
- « Can you make charts? » → « Yes… send me the values » was sent back to make a chart with no figures
  (``capability_question``, ``chart_data``);
- a haïku, a recipe, a bio: web_search called while the router said no web was needed (``self_contained``,
  ``WEB_NOT_NEEDED``), the answer then opened with « Je ne peux pas vérifier le web » (``drop_web_disclaimers``);
- « Tu peux lire un PDF si je te l'envoie ? » → read_file("/workspace/plan.md") and « je n'ai pas accès à vos
  fichiers » (``NO_FILE``);
- « Le brouillon est mis à jour » with no draft made (``draft_claim``).
"""

from __future__ import annotations

import re

_NUMBER = re.compile(r"(?<![\w])\d+(?:[.,]\d+)?")
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")

# ---------------------------------------------------------------- an announced task (« je m'en occupe »)

# the sentence asks the user for something first: the work depends on them (« Dites-moi … et je m'en occupe »)
_ASKS_USER = re.compile(
    r"\b(?:dites[- ]moi|dis[- ]moi|donnez[- ]moi|donne[- ]moi|envoyez(?:[- ]moi)?|envoie[- ]moi|pr[ée]cisez|pr[ée]cise|"
    r"indiquez(?:[- ]moi)?|indique[- ]moi|partagez|collez|copiez|joignez|expliquez[- ]moi|décrivez|décris|"
    r"tell\s+me|send\s+(?:me|it|them)|let\s+me\s+know|give\s+me|share|paste|attach|describe)\b",
    re.I,
)
# a promise with no verb of its own: it needs an object in the request to mean anything
_GENERIC_PROMISE = re.compile(r"\b(?:m'en occupe|m'y (?:mets|remets)|i(?:'ll| will) (?:take care|handle))\b", re.I)
_FILE_WORD = re.compile(
    r"\b(?:fichier|file|pi[èe]ce jointe|attachment|document|image|photo|pdf|docx|xlsx|pptx|tableau|table|liste|list|"
    r"texte|text|mail|e-?mail|code)\b|[«\"“].{12,}",
    re.I | re.S,
)


def promise_sentences(content: str, rx: re.Pattern) -> list[str]:
    return [s for s in _SENTENCE.split(content or "") if rx.search(s)]


def promise(content: str, request: str, rx: re.Pattern, *, attached: bool = False, worked: bool = False) -> bool:
    """The answer announces work the model could do now (``rx``, agent._PROMISE), and that work does not wait on the
    user: a sentence that asks the user for something first (« dites-moi … et je m'en occupe ») is an offer, and a
    promise with no verb of its own is one only when the request has something to act on (an attachment, figures, a
    file or a quoted text, a tool already run this turn)."""
    said = [s for s in promise_sentences(content, rx) if not _ASKS_USER.search(s)]
    if not said:
        return False
    if all(_GENERIC_PROMISE.search(s) and not re.search(r"\b(?:je vais|let me|i'll|i will)\b", s, re.I) for s in said):
        req = request or ""
        has_object = attached or worked or len(_NUMBER.findall(req)) >= 2 or bool(_FILE_WORD.search(req))
        return has_object and len(req.split()) > 4
    return True


# ---------------------------------------------------------------- a question about what Bird can do

_CAN_Q = re.compile(
    r"^\s*(?:et\s+|and\s+|bonjour[ ,!]*|salut[ ,!]*|hi[ ,!]*|hello[ ,!]*)?(?:est[- ]ce\s+que\s+|est-ce\s+qu['’]\s*)?"
    r"(?:peux[- ]tu|pouvez[- ]vous|sais[- ]tu|savez[- ]vous|tu\s+(?:peux|sais|es\s+capable|arrives?)|"
    r"vous\s+(?:pouvez|savez|[êe]tes\s+capable)|es[- ]tu\s+capable|[êe]tes[- ]vous\s+capable|c['’]est\s+possible\s+de|"
    r"can\s+you|could\s+you|do\s+you|are\s+you\s+able|is\s+it\s+possible|can\s+bird|does\s+bird|bird\s+(?:peut|sait))\b",
    re.I,
)


_IF = re.compile(r"\b(?:si|if|when|quand|lorsque)\b[^?,;]*", re.I)
_REFERS = re.compile(r"\b(?:le|la|les|l['’]|ça|ca|ces|cette|cet|ce|mes|nos|vos|tes|this|that|these|those|it|them|my|"
                     r"our|your)\b|\b(?:ci-dessus|above|below|ci-dessous)\b", re.I)


def capability_question(request: str) -> bool:
    """« Tu sais faire des graphiques ? », « Can you make charts? », « Tu peux lire un PDF si je te l'envoie ? »: a
    question about an ability, with no data to act on. The model's « oui, envoyez-moi… » is the right answer."""
    t = (request or "").strip()
    if not (t.endswith("?") and _CAN_Q.search(t) and len(_NUMBER.findall(t)) < 2 and len(t) <= 160):
        return False
    # « tu peux le mettre en courbe ? », « can you graph this? »: a polite request about data already there
    core = re.sub(r"\best[- ]ce\s+qu", " ", _IF.sub(" ", t), flags=re.I)
    return not _REFERS.search(core)


def chart_data(request: str, tool_results: list[str], previous: str = "") -> bool:
    """Figures a chart could be drawn from: in the request (two numbers or more), in a result of this turn, or in the
    previous answer (a follow-up « mets ça en graphique »)."""
    if len(_NUMBER.findall(request or "")) >= 2:
        return True
    if any(len(_NUMBER.findall(r or "")) >= 2 and not str(r).startswith("Error") for r in tool_results):
        return True
    # the chart shown in the previous answer (its memo line) is data too, even when its rows are partial
    return len(_NUMBER.findall(previous or "")) >= 2 or bool(re.search(r"(?:graphique affiché|chart shown) : ", previous or ""))


# ---------------------------------------------------------------- a web search the turn does not need

# a date, a time of year or a freshness word: the router's « no web » is then not trusted to stop a search
_FRESH = re.compile(
    r"\b(?:19|20)\d\d\b|\b(?:aujourd|hier|demain|ce\s+(?:matin|soir|mois|week-end)|cette\s+(?:semaine|ann[ée]e)|"
    r"actuel\w*|en\s+ce\s+moment|maintenant|r[ée]cent\w*|derni\w*|nouveau\w*|nouvelle\w*|prix|tarif\w*|cours|taux|"
    r"m[ée]t[ée]o|score|r[ée]sultats?|news|actualit\w*|today|yesterday|tomorrow|now|current\w*|latest|recent\w*|"
    r"price\w*|rates?|weather|who\s+is|qui\s+est|qui\s+a|combien\s+(?:co[ûu]te|vaut)|o[ùu]\s+(?:se\s+trouve|est))\b|"
    r"https?://|www\.|"
    # a search asked in words (« cherche une recette de crêpes », « sur internet », « avec sources »): never stopped
    r"\b(?:cherche\w*|recherche\w*|search\w*|google\w*|look\s+up|browse|v[ée]rifie\w*|verify|check|sources?|"
    r"internet|en\s+ligne|online|web)\b",
    re.I,
)
_STARTS = re.compile(r"(?:^|[.!?:;\n«\"“(]\s*)$")
_CAP = re.compile(r"\b[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’-]{1,}")
# capitalised words that are not names (a sentence start is skipped already)
_NOT_NAMES = frozenset(
    "Je J Tu Il Elle On Nous Vous Ils Elles I You We They Me Moi Un Une Le La Les Des Du De Peux Pouvez Fais Faites "
    "Écris Ecris Donne Donnez Propose Proposez Write Make Give Can Could Please Merci Thanks Bonjour Hello Salut "
    "Lundi Mardi Mercredi Jeudi Vendredi Samedi Dimanche Monday Tuesday Wednesday Thursday Friday Saturday Sunday "
    "Monsieur Madame Mme Mr Mrs Ms Dear Cher Chère Bonjour Bonsoir Cordialement Regards Voici Here Oui Non Yes No "
    "Nom Prénom Name".split()
)


def _names(text: str) -> list[str]:
    out = []
    for m in _CAP.finditer(text or ""):
        if _STARTS.search(text[: m.start()]) or m.group(0) in _NOT_NAMES:
            continue
        out.append(m.group(0))
    return out


def self_contained(request: str, attached: bool = False) -> bool:
    """The user's message holds everything the answer needs: no attachment to search about, no named entity (a
    capitalised word inside a sentence), no date, freshness or price word, no link. A haïku, a recipe, a bio, a
    summary of a pasted text, a comparison of plans the user gave."""
    t = request or ""
    if attached or not t.strip() or _FRESH.search(t):
        return False
    quoted = re.sub(r"«[^»]*»|“[^”]*”|\"[^\"]*\"", " ", t)  # a pasted text's own names are not looked up
    return not _names(quoted)


# A PDF's translation is a PDF copy made by the harness (birds/web/translate_turn.py). On a turn that asks for it and
# names no other format, a deck or a Word file rebuilt from the PDF is not the answer (production, 17/12/2026: after
# a refused copy, « fais-le quand même » came back as a five-slide PowerPoint rebuilt from the PDF).
PDF_COPY_ONLY = (
    "Error: not for this request. The person asked for a translation of their PDF: a translated PDF is delivered "
    "as a PDF copy that keeps its pages, never rebuilt as a presentation or a Word file. Do not call this tool "
    "again. Give the translation as text in your answer, without excuses, and add one sentence: asking "
    "« traduis ce PDF en anglais » (with the language they want) makes the translated PDF copy itself; an "
    "editable PowerPoint or Word version is made only if they ask for that format."
)
PDF_REBUILDERS = frozenset({"make_deck", "make_slides", "make_word", "make_document"})

WEB_NOT_NEEDED = (
    "Error: no web search for this request: it needs none."
)

# a lead sentence that disclaims the web when no search was needed
_WEB_DISCLAIM = re.compile(
    r"\b(?:je\s+ne\s+peux\s+pas\s+(?:v[ée]rifier|consulter|chercher|acc[ée]der)[^.!?\n]{0,30}\b(?:web|internet|en\s+ligne)|"
    r"(?:la\s+)?recherche\s+(?:web|en\s+ligne|internet)\s+n['’]a\s+rien\s+donn[ée]|"
    r"je\s+n['’]ai\s+(?:pas|rien)\s+(?:consult[ée]|trouv[ée]|v[ée]rifi[ée])[^.!?\n]{0,40}\b(?:web|internet|en\s+ligne)|"
    r"sans\s+(?:recherche|consulter\s+le\s+web)|"
    r"i\s+(?:can(?:no|['’])t|cannot|could\s+not|couldn['’]t|did\s+not|didn['’]t)\s+(?:check|search|browse|verify|"
    r"look)[^.!?\n]{0,30}\b(?:web|internet|online)|without\s+(?:a\s+)?(?:web\s+)?search(?:ing)?|"
    r"the\s+(?:web\s+)?search\s+(?:found|returned)\s+nothing)",
    re.I,
)


_LEAD = re.compile(r"\s*(?P<s>[^\n]*?(?:[.!?:](?=\s|$)|\n|$))")


def drop_web_disclaimers(content: str) -> str:
    """The first sentences that disclaim the web (« Un haïku simple, sans recherche : »), when none was needed. The
    rest of the answer is kept; an answer that would be left almost empty is returned as it was."""
    text = rest = content or ""
    for _ in range(2):
        m = _LEAD.match(rest)
        lead = m.group("s") if m else ""
        if not lead.strip() or len(lead) > 220 or not _WEB_DISCLAIM.search(lead):
            break
        rest = rest[m.end():]
    if rest is text:
        return content
    rest = rest.lstrip(" \n:—-")
    if len(rest.strip()) < 20:
        return content
    return rest[:1].upper() + rest[1:]


# ---------------------------------------------------------------- a trap nobody set, a legend nobody told
# Owner report 02/12/2026: « cest quoi un maine coon » → « Attention au piège : le Maine Coon n'est pas un animal
# sauvage. Il est une race de chat domestique, comme le chat de gouttière ou le chat de bureau. », then, under the
# photos, « contrairement à ce que raconte une légende ». The persona's « false premise » records (correct a wrong
# premise politely, scripts/gen_persona.py) came back as a reflex on plain questions that state no premise: a premise
# invented to be corrected, with invented filler. The model's text is the decider everywhere else; this only removes
# the known reflex, and only when the user's own words hold no claim to correct.
_TRAP_LEAD = re.compile(
    r"^\s*(?:[*_]{1,2})?(?:attention(?:,|\s+au|\s+à\s+ce)?\s+pi[èe]ge|petit\s+pi[èe]ge|pi[èe]ge\s+(?:classique|courant|"
    r"fr[ée]quent)|pi[èe]ge\s*:|(?:beware\s+of\s+the\s+|common\s+)?trap\s*:|watch\s+out\s+for\s+the\s+trap)",
    re.I,
)
_MYTH = re.compile(
    r"\b(?:contrairement\s+(?:à|a)\s+(?:une?\s+(?:id[ée]e\s+re[çc]ue|l[ée]gende|mythe|croyance)|la\s+l[ée]gende|"
    r"ce\s+que\s+(?:raconte|racontent|dit|disent|pr[ée]tend|pr[ée]tendent|l'on\s+\w+|on\s+\w+|beaucoup\s+\w+|"
    r"certains\s+\w+)(?:\s+(?:une|la|les)\s+(?:l[ée]gendes?|mythes?|rumeurs?))?)|"
    r"(?:une|la)\s+l[ée]gende\s+(?:tenace|urbaine|raconte|veut)|id[ée]e\s+re[çc]ue\s+(?:tenace|fr[ée]quente|courante)|"
    r"contrary\s+to\s+(?:popular\s+belief|(?:a|the)\s+(?:legend|myth|common\s+belief)|what\s+(?:a\s+legend|legend|"
    r"many|some|people)\s+\w+)|(?:a\s+)?common\s+misconception)",
    re.I,
)
# the user asks about a belief, a legend or a trap themselves: the answer may discuss it
_ASKS_CLAIM = re.compile(
    r"\b(?:vrai|faux|mythes?|l[ée]gendes?|id[ée]es?\s+re[çc]ues?|croyances?|pi[èe]ges?|rumeurs?|il\s+para[iî]t|"
    r"on\s+(?:dit|raconte)|est-ce\s+que|n'est-ce\s+pas|true|false|myths?|legends?|misconceptions?|traps?|"
    r"is\s+it\s+(?:true|right)|i\s+(?:heard|read)|people\s+say)\b",
    re.I,
)
_TRAP_LINE = re.compile(_TRAP_LEAD.pattern, re.I | re.M)
_LOOKUP_ASK = re.compile(
    r"^\s*(?:(?:trouve|cherche|montre|affiche|donne)(?:-moi|\s+moi)?|parle(?:-moi|\s+moi)\s+d\w*|pr[ée]sente(?:-moi|\s+moi)|"
    r"find|search|show\s+me|tell\s+me\s+about|look\s+up)\b|\b(?:photos?|images?|pictures?)\b",
    re.I,
)


def plain_lookup(request: str) -> bool:
    """« c'est quoi un maine coon », « trouve des photos de Maine Coon », "tell me about the okapi": a question or a
    lookup that states no claim of its own (nothing for the answer to correct)."""
    from birds.harness.opendata_intents import asked_thing

    r = " ".join(str(request or "").split())
    if not r or len(r) > 160 or _ASKS_CLAIM.search(r):
        return False
    return bool(asked_thing(r) or _LOOKUP_ASK.search(r))
_SENT = re.compile(r"[^.!?\n]+(?:[.!?]+|$)")


def drop_invented_caveats(content: str, request: str) -> str:
    """The answer without a « trap » paragraph or a « contrary to a legend » sentence the user's words never called
    for. A request that states or asks about a belief keeps the answer as it is; an answer that would be left almost
    empty too."""
    text = content or ""
    if not text.strip() or not plain_lookup(request) or not (_TRAP_LINE.search(text) or _MYTH.search(text)):
        return content
    out = []
    for para in re.split(r"(\n\s*\n)", text):
        if not para.strip() or para.startswith("\n"):
            out.append(para)
            continue
        lines = para.split("\n")
        if _TRAP_LEAD.match(lines[0]) and not lines[0].lstrip().startswith(("|", "#", "```")):
            continue  # « Attention au piège : … »: the whole paragraph is the invented correction
        kept = []
        for line in lines:
            if _MYTH.search(line) and not line.lstrip().startswith(("|", "```")):
                sents = [s for s in _SENT.findall(line) if not _MYTH.search(s)]
                line = "".join(sents).strip()
                if not line or re.fullmatch(r"[\W_]*(?:à\s+noter|note|nb)\s*:?[\W_]*", line, re.I):
                    continue
            kept.append(line)
        if any(x.strip() for x in kept):
            out.append("\n".join(kept))
    cleaned = re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()
    return cleaned if len(cleaned) >= 20 else content


# ---------------------------------------------------------------- read_file with nothing to read

NO_FILE = {
    "fr": "Aucun fichier n'est joint à ce message, et il n'y a rien à lire ici. Si l'utilisateur demande si tu peux "
    "lire un fichier, réponds oui : il le joint avec le trombone (PDF, DOCX, XLSX, PPTX, images) et tu le lis. "
    "N'invente aucun chemin de fichier.",
    "en": "No file is attached to this message, so there is nothing to read here. If the user asks whether you can "
    "read a file, say yes: they attach it with the paperclip (PDF, DOCX, XLSX, PPTX, images), and you read it. Never "
    "make up a file path.",
}

# ---------------------------------------------------------------- an email draft claimed, none made

_DRAFT_CLAIM = re.compile(
    r"\b(?:brouillon|mail|e-?mail|courriel|message|draft|email)\b[^.!?\n]{0,40}\b(?:mis\s+à\s+jour|modifi[ée]|"
    r"r[ée][ée]crit|est\s+(?:plus\s+)?(?:ferme|court|poli|formel)|updated|rewritten|revised|changed)\b|"
    r"\b(?:j['’]ai|i(?:['’]ve|\s+have))\s+(?:mis\s+à\s+jour|modifi[ée]|r[ée][ée]crit|updated|revised|rewritten)\s+"
    r"(?:le|votre|ton|the|your)\s+(?:brouillon|mail|e-?mail|message|draft|email)\b",
    re.I,
)


def draft_claim(content: str) -> bool:
    """« Le brouillon est mis à jour : le ton est ferme », « I've updated the draft »: a draft said changed. « Le mail
    est prêt » is not counted (it also describes a draft made in an earlier turn)."""
    return bool(_DRAFT_CLAIM.search(content or ""))


DRAFT_NUDGE = (
    "Your answer says the email draft is ready or updated, but no draft was made in this turn. Call draft_email now "
    "with the whole new text (subject and body); leave \"to\" empty ([]) when the address is not known: the card "
    "asks the user for it."
)
DRAFT_EDIT_NUDGE = (
    "An email draft is shown and no new version was made in this turn. If the message asks to change it (add a "
    "sentence, a joke, a time slot, a signature, another tone, a translation…), call draft_email now with the whole "
    "new text (subject and body: the previous draft with the change applied, the same \"to\"); otherwise answer the "
    "message itself, without repeating the draft's status."
)
# « Le brouillon est prêt à relire », "The draft is ready to review": the draft's status, true of an earlier draft too
_DRAFT_STATUS = re.compile(
    r"\b(?:brouillon|mail|e-?mail|courriel|draft|email)\b[^.!?\n]{0,30}\b(?:est\s+)?(?:pr[êe]t|ready|sauvegard[ée]|"
    r"saved|affich[ée]|shown|disponible|available)\b",
    re.I,
)


def draft_status(content: str) -> bool:
    """The answer is a short draft status (« Le brouillon est prêt à relire ; ajoute l'adresse… »): two sentences at
    most, one of them saying the draft is ready, saved or shown."""
    text = " ".join((content or "").split())
    return bool(text) and len(text) <= 260 and bool(_DRAFT_STATUS.search(text))


def draft_describe(draft: dict, lang: str = "fr") -> str:
    """The draft shown, for the router's « open element » line (router.messages caps it at 240 characters):
    « brouillon de mail « Report de notre réunion » (version 2) : Bonjour, Je te propose… »."""
    v = int(draft.get("version") or 1)
    subject = " ".join(re.sub(r"[«»\"]", " ", str(draft.get("subject") or "")).split())[:80]
    body = " ".join(str(draft.get("body") or "").split())[:140]
    if lang == "en":
        return f'email draft "{subject}"' + (f" (version {v})" if v > 1 else "") + (f": {body}" if body else "")
    return f"brouillon de mail « {subject} »" + (f" (version {v})" if v > 1 else "") + (f" : {body}" if body else "")


# The parsers' guess that a message changes the draft shown: only the router's hint and its fallback when it is off
# (the model decides). Narrow on purpose (review 04/12/2026: « envoie-lui », « Add 3 and 4 », « Parle-moi de lui »,
# « Traduis cette phrase en anglais : bonjour », « Change de sujet » were all read as edits): words said to the
# recipient through an imperative (« dis-lui », « fais-lui une blague », "tell him"), an edit verb on a part of a
# mail (« ajoute une blague », « signe Marc », « tutoie-le », "translate it"), or the mail named with a change.
_SEND_VERB = r"(?:envoi\w*|envoy\w*|renvoi\w*|transf[èe]r\w*|transmet\w*|exp[ée]di\w*|fais[- ]le[- ]suivre|forward)"
_TO_RECIPIENT = re.compile(
    r"\b(?!(?:le|la|les|l|de|que|qu|à|a|pour|avec|sans|chez|sur|et|ou)\b)(?P<verb>[a-zàâçéèêëîïôûù]{2,})[- ]+(?:lui|leur)\b"
    r"(?![- ]+(?:répondre|repondre|dire|écrire|ecrire)\s*\?)|"
    r"(?:^|[,;:]\s*|\b(?:also|and|please|then)\s+)(?:tell|ask|remind|wish|thank|let)\s+(?:him|her|them)\b(?!\s+about\b)",
    re.I,
)
# the imperatives that take « lui » for the recipient of the mail (« dis-lui », « fais-lui », « souhaite-lui »)
_TO_RECIPIENT_VERBS = re.compile(
    r"^(?:dis|fais|ajoute|rajoute|rappelle|pr[ée]cise|demande|propose|souhaite|[ée]cris|explique|annonce|raconte|"
    r"mets|glisse|indique|signale|remercie|offre|r[ée]ponds|donne|laisse|parle|pose|sugg[èe]re|confirme|apprends|"
    r"fixe)$",
    re.I,
)
_EDIT_VERB = (
    r"(?:ajout\w*|rajout\w*|mets|mettre|met|change\w*|modifi\w*|remplace\w*|supprim\w*|enl[èe]v\w*|retir\w*|"
    r"corrig\w*|raccourci\w*|allong\w*|tradui\w*|sign\w*|reformul\w*|r[ée][ée]cri\w*|pr[ée]cise\w*|ins[èe]r\w*|"
    r"glisse\w*|termine\w*|commence\w*|add|put|change|replace|remove|delete|drop|shorten|lengthen|translate|sign|"
    r"rewrite|reword|mention|include|insert|end|start|make)"
)
# the parts of a mail an edit verb can act on, or the mail itself
_DRAFT_PART = (
    r"(?:mail|e-?mail|courriel|brouillon|message|texte|lettre|draft|note|"
    r"blague|plaisanterie|phrase|paragraphe|ligne|signature|formule|salutations?|politesse|p\.?\s?s\.?|"
    r"post-?scriptum|intro\w*|conclusion|objet|cr[ée]neau|horaire|ton|remerciements?|excuses?|bisous?|smiley|"
    r"emoji|[ée]moji|mot\s+(?:gentil|doux|pour)|"
    r"joke|sentence|paragraph|line|greeting|closing|sign-?off|subject(?:\s+line)?|time\s+slot|slot|tone|"
    r"thanks|apology|p\.?s\.?)"
)
_DRAFT_EDIT = re.compile(
    rf"\b{_EDIT_VERB}\b(?:[- ]+(?:le|la|les|lui|leur|y|en))?[^.?!:;\n]{{0,25}}?\b{_DRAFT_PART}\b|"
    # the draft as a pronoun: « tutoie-le », « traduis-le », « signe-le », "translate it", "make it shorter"
    r"\b(?:tutoi\w*|vouvoi\w*)\b|"
    rf"\b{_EDIT_VERB}[- ]+(?:le|la)\b|"
    r"\b(?:translate|shorten|sign|rewrite|reword|make|end|start)\s+it\b|"
    # « signe Marc », "sign it Marc": a short message, a name after the verb (never « sign up »)
    r"^\s*(?:signe|signez|sign)\s+(?:(?:avec|par|with|as)\s+)?(?!up\b)[\w'-]+(?:\s+[\w'-]+)?\s*[.!]?\s*$|"
    r"\bplus\s+(?:court|long|formel|poli|chaleureux|direct|ferme|simple|sympa|dr[ôo]le|concis|pro\w*)\b|"
    r"\b(?:shorter|longer|more\s+formal|warmer|friendlier|funnier|politer|more\s+polite|more\s+concise)\b|"
    r"^\s*(?:en|in)\s+(?:anglais|fran[çc]ais|english|french|espagnol|spanish|allemand|german|italien|italian)\s*[.!]?\s*$",
    re.I,
)
# for the user, not the mail: « raconte-moi », « parle-moi de lui », "tell me about them", « change de sujet »,
# a text given inline to work on (« Traduis cette phrase en anglais : bonjour »)
_OWN_ASK = re.compile(
    r"\b(?:raconte|dis|fais|donne|parle|explique|montre|apprends|tell|give|show|explain)[- ]?(?:moi|-moi|me|nous|us)\b|"
    r"\bchange(?:ons|r)?\s+de\s+sujet\b|\b(?:change|switch)\s+(?:the\s+)?(?:subject|topic)\b|"
    r"\bautre\s+(?:sujet|chose)\b|\bsomething\s+else\b",
    re.I,
)
# another mail asked (« écris un nouveau mail », "start a new email"): never the draft shown
NEW_MAIL = re.compile(r"\b(?:nouveau|nouvel|autre|new|another|second|deuxi[èe]me)\s+(?:mail|e-?mail|courriel|message|"
                      r"brouillon|draft|lettre|letter)\b", re.I)
_INLINE_TEXT = re.compile(r":\s*\S|«[^»]{2,}»|“[^”]{2,}”|\"[^\"]{2,}\"")
_ELSEWHERE = re.compile(r"\b(?:agenda|calendrier|calendar|rappels?|reminders?|liste|list|tableau|table|graphique|chart|"
                        r"document|diapos?|slides?|deck|site|carte|map|panier|cart)\b", re.I)
_MAIL_WORD = re.compile(r"\b(?:mail|e-?mail|courriel|brouillon|draft|le\s+message|this\s+message|the\s+message)\b", re.I)


def _to_recipient(t: str) -> bool:
    for m in _TO_RECIPIENT.finditer(t):
        verb = m.group("verb")
        if verb is None:
            return True  # "tell him …"
        if re.fullmatch(_SEND_VERB, verb, re.I):
            continue  # « envoie-lui », « transmets-lui »: nothing can be sent, and no change to the draft
        if _TO_RECIPIENT_VERBS.match(verb):
            return True
    return False


def draft_edit_hint(text: str) -> str:
    """« edit » or « none »: the parsers' guess for the router's « open element » answer when a draft is shown.
    « raconte-moi une blague » is for the user (« none »); « fais-lui une blague » is for the mail (« edit »);
    « envoie-lui » sends nothing and changes nothing (« none »)."""
    t = " ".join((text or "").split())
    if not t:
        return "none"
    if NEW_MAIL.search(t):
        return "none"
    mail = bool(_MAIL_WORD.search(t))
    if _OWN_ASK.search(t) and not (mail and _DRAFT_EDIT.search(t)):
        return "none"
    if (_INLINE_TEXT.search(t) or _ELSEWHERE.search(t)) and not mail:
        return "none"  # a text given to work on, or another place (« ajoute un créneau à mon agenda »)
    if re.search(rf"^\s*{_SEND_VERB}\b", t, re.I) and not _DRAFT_EDIT.search(t):
        return "none"
    if _to_recipient(t) or _DRAFT_EDIT.search(t):
        return "edit"
    return "none"


def same_answer(a: str, b: str) -> bool:
    """Two answers with the same words (case, spacing and punctuation aside): an answer given again as it was."""
    def norm(s: str) -> str:
        return " ".join(re.sub(r"[^\w]+", " ", (s or "").lower()).split())

    return bool(norm(a)) and norm(a) == norm(b)


DRAFT_ASK_NUDGE = (
    "Do not ask for details first: call draft_email now with a complete draft (subject and body) written from what "
    "the user said, with \"to\": [] (the card asks the user for the recipient). They can change it afterwards."
)
# the answer only asks for details (address, subject, content) instead of drafting
_ASKS_DETAILS = re.compile(
    r"\b(?:adresse|destinataire|objet|sujet|contenu|address|recipient|subject|details|content|body)\b", re.I
)


def asks_details(content: str) -> bool:
    """A short answer that only asks for an address, a subject or a body (« Quelle est l'adresse de votre manager,
    l'objet et le contenu ? »)."""
    c = (content or "").strip()
    return bool(c) and len(c) < 600 and "?" in c and bool(_ASKS_DETAILS.search(c))


# « reformule plus poliment : « envoie-moi le rapport ce soir » »: a sentence reworded inline, never a draft card
_REWORD = re.compile(
    r"\b(?:reformul\w*|rephras\w*|reword\w*|paraphras\w*|"
    r"rends?[- ](?:la|le|les|-la|-le)?\s*plus|"
    r"(?:dis|dites|écris|ecris)[- ](?:le|la|ça|ca)\s+(?:plus|autrement)|make\s+(?:it|this)\s+(?:more|less)|"
    r"plus\s+poliment|more\s+polite(?:ly)?)\b",
    re.I,
)
_QUOTE = re.compile(r"«[^»]{6,}»|“[^”]{6,}”|\"[^\"]{6,}\"|:\s*\S.{10,}", re.S)


def reword_inline(request: str) -> bool:
    """A sentence given in the message to reword (« Reformule plus poliment : « … » »): answered inline."""
    t = request or ""
    return bool(_REWORD.search(t) and _QUOTE.search(t))


# ---------------------------------------------------------------- small talk: no router call

_SMALL_TALK = re.compile(
    r"^\s*(?:(?:bonjour|bonsoir|salut|coucou|hello|hi|hey|yo|merci(?:\s+beaucoup|\s+bien)?|thanks?(?:\s+you)?|"
    r"thx|ok(?:ay)?|d['’]accord|super|parfait|g[ée]nial|top|cool|nickel|bravo|great|perfect|nice|awesome|"
    r"bonne\s+(?:journ[ée]e|soir[ée]e|nuit)|good\s+(?:morning|evening|night)|au\s+revoir|bye|[àa]\s+plus|"
    r"(?:comment\s+)?[çc]a\s+va|tu\s+vas\s+bien|how\s+are\s+you|quoi\s+de\s+neuf)"
    r"(?:\s+(?:bird|à\s+toi|a\s+toi|toi|you|!|\?))*[\s,!.?😀🙂😊👍🙏]*){1,3}$",
    re.I,
)


def small_talk(request: str, history: list[dict] | None = None) -> bool:
    """« Bonjour, ça va ? », « merci ! », « ok »: a conversational turn with nothing to route. The router is skipped
    (its call costs about 0.9 s before the first token); the parsers stay on, as when the router is off."""
    t = (request or "").strip()
    if not t or len(t) > 60 or _NUMBER.search(t) or not _SMALL_TALK.match(t):
        return False
    # « ok », « d'accord », « parfait » right after Bird asked or offered something (« Je le mets en graphique ? »)
    # is a yes to that offer: the router plans it. A greeting or a thanks stays small talk.
    if not _GREET_THANKS.search(t):
        last = next((str(m.get("content") or "") for m in reversed(history or []) if m.get("role") == "assistant"), "")
        if "?" in last[-400:]:
            return False
    return True


_GREET_THANKS = re.compile(
    r"\b(?:bonjour|bonsoir|salut|coucou|hello|hi|hey|yo|merci|thanks?|thx|bonne\s+(?:journ[ée]e|soir[ée]e|nuit)|"
    r"good\s+(?:morning|evening|night)|au\s+revoir|bye|[çc]a\s+va|vas\s+bien|how\s+are\s+you|quoi\s+de\s+neuf)\b|"
    r"[àa]\s+plus\b",
    re.I,
)


# ---------------------------------------------------------------- a translation is never a mail draft

_TRANSLATE_ASK = re.compile(r"\b(?:tradui[st]\w*|traduction|translat\w*)\b", re.I)
_ELSEWHERE = re.compile(r"\b(?:agenda|calendrier|calendar|rappels?|reminders?|liste|list|tableau|table|graphique|chart|"
                        r"document|diapos?|slides?|deck|site|carte|map|panier|cart)\b", re.I)
_MAIL_WORD = re.compile(r"\b(?:brouillon|mail|e-?mails?|courriels?|draft|lettre|letter|message)\b", re.I)

def no_draft_translation(target: str) -> str:
    """The short result a draft_email call gets on a plain translation (``target``: 'en', 'fr' or '')."""
    into = {"en": "into English", "fr": "into French"}.get(target, "into the language asked")
    return (f"No email draft for this request: it asks for a translation, not an email. Your answer is the "
            f"translation itself, {into}: never the original text again.")


def translate_only(request: str, history: list[dict] | None = None) -> bool:
    """« Traduis en anglais : « Je serai en retard » »: a translation with no mail in the request nor in the last
    exchange. « Traduis ce mail en anglais », or « traduis-le » right after a draft, stay drafts."""
    t = request or ""
    if not _TRANSLATE_ASK.search(t) or _MAIL_WORD.search(t):
        return False
    recent = " ".join(str(m.get("content") or "") + " " + str(m.get("memo") or "") for m in (history or [])[-2:])
    return not _MAIL_WORD.search(recent)


# ---------------------------------------------------------------- a follow-up on the conversation's subject
# Owner report 04/12/2026 (« on a un gros souci »): after a sourced answer on the Star Academy 2026 audiences, « fais
# pour tous les episodes » was judged on its own words (no name, no date: « self-contained »), the web was refused,
# and Bird answered four times the same « Ce que je vous demande : dates, épisodes, scores » block, each time asking
# the user for public data it could search. These are HINTS: the router's ``needs_web`` and the model stay the
# deciders; they only lift a false « no web » block, and say when an answer repeats itself or asks for searchable data.

_BACK = re.compile(
    r"\b(?:tou(?:s|tes)\s+les\b|chaque\b|chacun\w*|le\s+reste\b|les\s+autres\b|(?:les|des)\s+suivant\w*|pareil\b|"
    r"idem\b|de\s+m[êe]me\b|la\s+m[êe]me\s+chose|fai[st]?[- ](?:le|la|les|en|pareil)\b|refai[st]\w*|continue\w*|"
    r"poursui[st]\w*|compl[èe]te\w*|toute\s+la\s+(?:saison|s[ée]rie|liste|p[ée]riode|ann[ée]e)|"
    r"tout\s+le\s+(?:reste|tableau|mois|championnat)|et\s+pour\b|pour\s+(?:tous|toutes|chaque)\b|vas[- ]y\b|"
    r"go\s+ahead|every\b|each\b|all\s+(?:the|of\s+the|episodes|weeks|months|matchdays|days)\b|the\s+rest\b|"
    r"the\s+others\b|same\s+for\b|do\s+(?:it|that|the\s+same)\b|keep\s+going|complete\s+(?:it|the)\b|and\s+for\b|"
    r"for\s+(?:all|every|each)\b|par\s+(?:[ée]pisode|semaine|mois|jour|journ[ée]e|ann[ée]e|prime|match|course|"
    r"[ée]tape)\b|(?P<unit>mois|semaine|jour|ann[ée]e|month|week|day|year)\s+(?:par|by|after)\s+(?P=unit)\b|"
    r"^\W*(?:(?:fais|fait|dresse|pr[ée]pare|donne)[- ]?(?:moi\s+)?)?(?:un|le|ton)\s+tableau\b)",
    re.I,
)
# a SET of rows asked (« tous les épisodes », « chaque semaine », « toute la saison », « par mois », « pareil pour
# 2024 »): what makes a follow-up a table to compile, not a rewording (« fais-le en anglais »)
_SET = re.compile(
    r"\b(?:tou(?:s|tes)\s+les\b|chaque\b|pour\s+(?:tous|toutes)\b|le\s+reste\b|les\s+autres\b|(?:les|des)\s+suivant\w*|"
    r"toute\s+la\s+(?:saison|s[ée]rie|liste|p[ée]riode|ann[ée]e)|tout\s+le\s+(?:championnat|mois|reste)|"
    r"par\s+(?:[ée]pisode|semaine|mois|jour|journ[ée]e|ann[ée]e|prime|match|course|[ée]tape)|"
    r"(?:pareil|idem|same)\s+(?:pour|for)\s+\S+|tableau|r[ée]cap\w*|every\b|each\b|all\s+(?:the|of\s+the)\b|"
    r"the\s+rest\b|the\s+others\b|for\s+(?:all|every|each)\b|per\s+(?:episode|week|month|day|year|matchday)|"
    r"(?P<unit>mois|semaine|jour|ann[ée]e|month|week|day|year)\s+(?:par|by|after)\s+(?P=unit)\b)",
    re.I,
)
_TOOL_MEMO = re.compile(r"\b(?:web_search|read_page|lookup_entity|get_statistics)\b|(?:Mémo de ce tour|Memo of this "
                        r"turn) — [^\]]*\b(?:sources|résultats de recherche|search results) : ")  # fmt: skip


def _last_assistants(history: list[dict] | None, n: int = 3) -> list[str]:
    out = []
    for m in reversed(history or []):
        if m.get("role") == "assistant":
            out.append(str(m.get("content") or "") + "\n" + str(m.get("memo") or ""))
            if len(out) >= n:
                break
    return out


def searched_before(history: list[dict] | None) -> bool:
    """One of the last three answers searched the web or read pages (its server memo says so: « web_search « … » »,
    « sources : [1] … »). The model's own prose is never read for this."""
    return any(_TOOL_MEMO.search(t) for t in _last_assistants(history))


def leans_on_history(request: str, history: list[dict] | None) -> bool:
    """« fais pour tous les episodes », « et pour chaque semaine ? », « pareil pour 2024 », « continue »: a short
    message that points back at the conversation (a quantifier or an anaphora), right after an answer."""
    t = " ".join(str(request or "").split())
    if not t or not any(m.get("role") == "assistant" for m in history or []):
        return False
    return len(t.split()) <= 16 and bool(_BACK.search(t))


# a rewording, a transformation or a check of what is already on screen (« traduis tout le tableau en anglais »,
# « résume chaque source », « vérifie chaque chiffre », « refais le tableau en plus court »): no new rows to gather
_RESHAPE = re.compile(
    r"\b(?:tradui[st]\w*|tradu(?:ire|ction)|translat\w*|r[ée]sum\w*|summar\w*|expli\w*|explain\w*|v[ée]rifi\w*|"
    r"verif\w*|check\w*|reformul\w*|r[ée][ée]cri[st]\w*|rephras\w*|rewrit\w*|raccourci\w*|shorten\w*|"
    r"corrig\w*|correct\w*|fix\b|mets?\b|mettez\b|souligne\w*|surligne\w*|colore\w*|trie\w*|tri\b|sort\b|"
    r"supprim\w*|enl[èe]v\w*|retir\w*|remov\w*|delete\b|ajoute\s+une\s+colonne|exporte?\w*|t[ée]l[ée]charg\w*|"
    r"download\w*|copie\w*|imprim\w*|print\b|"
    r"en\s+(?:anglais|fran[çc]ais|espagnol|allemand|italien|gras|italique|majuscules?|plus\s+(?:court|long|simple)|"
    r"bref|couleur|pdf|csv|excel)|in\s+(?:english|french|spanish|german|bold|italics?|short|pdf|csv|excel)|"
    r"plus\s+court|shorter|plus\s+simple|simpler)\b",
    re.I,
)
# a question of its own on the subject (« et les autres candidats, ils viennent d'où ? »): an answer, not a table
# (« qui a gagné chaque étape ? », « how many viewers for each episode? » are still a set of rows)
_WH = re.compile(r"\b(?:d['’]o[uù]|pourquoi|comment|o[uù]\s+(?:est|sont|vivent|habitent|se\s+trouve\w*)|"
                 r"c['’]est\s+quoi|qu['’]est[- ]ce|where|why|how\s+(?:come|does|do|did|is|are|was|were))\b",
                 re.I)  # fmt: skip


def own_matter(request: str) -> bool:
    """« fais un tableau de mes ventes par mois », « nos dépenses par mois », « my sales »: the user's own data."""
    return bool(_OWN.search(request or ""))


def follows_search(request: str, history: list[dict] | None) -> bool:
    """A follow-up that leans on a turn that searched (``leans_on_history``, ``searched_before``) and could need the
    web again: never the user's own matter nor a rewording of what is on screen. Lifts the « no web » block only."""
    return (leans_on_history(request, history) and searched_before(history) and not own_matter(request)
            and not _RESHAPE.search(request or ""))  # fmt: skip


def compile_ask(request: str, history: list[dict] | None) -> bool:
    """The follow-up asks for a set of rows on the subject the conversation searched (« tous les épisodes » after a
    sourced answer on a TV show's audiences): a table to compile from public sources. Never after the user's own data
    (a pasted table, a drafted mail, a card): those turns searched nothing; never on the user's own matter (« mes
    ventes par mois »), a rewording (« traduis tout le tableau ») or a question of its own (« ils viennent d'où ? »)."""
    return (follows_search(request, history) and bool(_SET.search(request or ""))
            and not _WH.search(request or ""))  # fmt: skip


_MEMO_TAIL = re.compile(r"\[(?:Mémo de ce tour|Memo of this turn) — .*$", re.S)
_QUERY = re.compile(r"web_search « ([^»]{3,80}) »")


def conversation_subject(history: list[dict] | None, lang: str = "fr") -> str:
    """The subject the conversation searched, built by the SERVER: the last user request that carried a real subject
    (a name, a quoted word or a year), else the last web query of the memo. Never the model's prose (its offers
    included: « Je peux préparer un tableau … » pasted back carries no subject). '' when none."""
    for m in reversed(history or []):
        if m.get("role") != "user":
            continue
        t = " ".join(re.sub(r"\[(?:Fichier joint|Attached file)[^\]]*\]", " ", str(m.get("content") or "")).split())
        if not t or len(t) > 400 or re.match(r"(?i)je\s+peux\b|i\s+can\b", t):
            continue
        if _names(t) or re.search(r"«[^»]{3,}»|\b(?:19|20)\d\d\b", t):
            return t[:160]
    for text in _last_assistants(history):
        q = _QUERY.findall(text)
        if q:
            return q[-1][:120]
    return ""


def web_memo(history: list[dict] | None, lang: str = "fr") -> str:
    """The last searches and source sites of the conversation, from the server's memo: « recherches : « … » ; sources :
    puremedias.com, … ». '' when the conversation searched nothing."""
    from birds.harness.history import memo_sources

    queries, sites = [], []
    for text in _last_assistants(history):
        for q in _QUERY.findall(text):
            if q not in queries:
                queries.append(q)
        for s in memo_sources(text):
            host = re.sub(r"^www\.", "", re.sub(r"^https?://([^/]+).*$", r"\1", s["url"]))
            if host not in sites:
                sites.append(host)
    en = lang == "en"
    parts = []
    if queries:
        parts.append(("searches: " if en else "recherches : ") + " ; ".join(f"« {q} »" for q in queries[:2]))
    if sites:
        parts.append(("sources: " if en else "sources : ") + ", ".join(sites[:3]))
    return " ; ".join(parts)


# ---------------------------------------------------------------- an answer that asks for public data

_ASKS_DATA = re.compile(
    r"\bsi\s+vous\s+me\s+(?:les\s+)?(?:donnez|fournissez|communiquez|transmettez|envoyez|indiquez|pr[ée]cisez|"
    r"collez)\b|\bsi\s+tu\s+me\s+(?:les\s+)?(?:donnes|fournis|envoies|indiques|colles)\b|"
    r"\bce\s+que\s+je\s+vous\s+demande\b|\bce\s+qu['’]il\s+me\s+faut\s*:|"
    r"\b(?:donnez|envoyez|fournissez|communiquez|indiquez|collez)[- ]moi\s+(?:les|la|le|vos|des)\s+(?:dates?|chiffres|"
    r"donn[ée]es|scores?|liste|valeurs?|r[ée]sultats|audiences?|num[ée]ros?|[ée]pisodes?)\b|"
    r"\bje\s+ne\s+(?:peux|pourrai)\s+pas\s+(?:\S+\s+){0,5}sans\s+(?:les\s+|vos\s+|ces\s+)?(?:donn[ée]es|chiffres|"
    r"dates|informations|valeurs|scores)\b|"
    # « Colle-les ici ou indique-moi les critères et je te prépare le tableau » : the work handed back, then promised
    r"\b(?:colle[sz]?|indique[sz]?|donne[sz]?|envoie|envoyez|fourni[st]\w*|pr[ée]cise[sz]?|partage[sz]?|transmet\w*|"
    r"dis|dites)\b(?:[^.!?\n]|\.(?=[),])){0,160}?\bet\s+je\s+(?:(?:te|vous|le|la|les)\s+)*"
    r"(?!(?:te|vous|le|la|les)\b)(?!conseille|recommande|sugg[èe]re|pense|crois|sais|suis|comprends)[a-zà-ÿ]{3,}|"
    r"\b(?:paste|send|give|share|tell|provide)\b(?:[^.!?\n]|\.(?=[),])){0,160}?\band\s+i(?:['’]ll|\s+will|\s+can)\s+"
    r"(?!recommend|suggest|advise|think)[a-z]{3,}|"
    r"\bif\s+you\s+(?:give|send|provide|share|paste)\s+me\b|\b(?:send|give|provide)\s+me\s+(?:the|your)\s+"
    r"(?:dates|figures|data|numbers|list|values|scores)\b|\bi\s+(?:can(?:no|['’])t|cannot)\s+(?:\S+\s+){0,5}without\s+"
    r"(?:the\s+|your\s+)?(?:data|figures|dates|numbers)\b",
    re.I,
)
# the user's own matter (« mes ventes », « notre budget », « my sales »): asking for it is right
_OWN = re.compile(r"\b(?:mes|mon|ma|nos|notre|my|our)\s+\w+", re.I)


def asks_user_data(content: str) -> bool:
    """« Je ne peux pas produire le tableau sans les données. Ce que je vous demande : … », « si vous me donnez les
    dates »: the answer asks the user for data instead of looking it up. « Quelle période voulez-vous couvrir ? »
    alone is a clarifying question, never this."""
    return bool(_ASKS_DATA.search(content or ""))


def asks_public_data(content: str, request: str, history: list[dict] | None, needs_web: bool = False) -> bool:
    """The answer asks the user for data the web holds: it asks for data (``asks_user_data``), the subject is public
    (the router said the web is needed, or the conversation searched it) and the request is not about the user's own
    matter (« fais un tableau de mes ventes » must still ask, or ask for the file)."""
    if not asks_user_data(content) or _OWN.search(request or ""):
        return False
    if any(_OWN.search(str(m.get("content") or "")) for m in (history or [])[-2:] if m.get("role") == "user"):
        return False
    return bool(needs_web or searched_before(history))


_OFFER_SENT = re.compile(r"[^.!?\n]*(?:\bsi\s+vous\s+me\s+(?:les\s+)?(?:donnez|fournissez|communiquez|transmettez|"
                         r"envoyez|indiquez)\b|\bif\s+you\s+(?:give|send|provide|share)\s+me\b)[^.!?\n]*[.!?]?",
                         re.I)  # fmt: skip


def drop_data_offer(content: str) -> str:
    """The answer without its closing offers conditioned on the user's data (« Je peux préparer un tableau … si vous
    me donnez les dates. »), when Bird could look the data up itself: such an offer is one Bird cannot keep as
    worded. Only the last paragraph is touched; an answer left almost empty is returned as it was."""
    text = (content or "").rstrip()
    head, sep, last = text.rpartition("\n\n")
    tail = last if sep else text
    new_tail = _OFFER_SENT.sub("", tail).strip()
    if new_tail == tail.strip():
        return content
    out = (head + ("\n\n" + new_tail if new_tail else "")) if sep else new_tail
    return out if len(out.strip()) >= 20 else content


# ---------------------------------------------------------------- the same answer twice


def _answer_text(text: str) -> str:
    from birds.harness import crew_checks as cc

    return cc.fold(_MEMO_TAIL.sub("", str(text or "")))


def correction_replayed(content: str, previous: str, request: str) -> bool:
    """A rejected answer repeated, except for a replacement the person supplied (« non, à 15 h »).

    The similarity check ignores short words and numbers. Compare the changed span with the request before
    discarding a near-identical answer. A citation renumbering, an addition alone or a bare « non » never counts.
    """
    from birds.harness import correction

    if not correction.similar(content, previous):
        return False
    if correction.bare(request):
        return True

    def words(text: str) -> list[str]:
        # « 15h » and « 15 h » both supply 15. « 115 » does not.
        return re.findall(r"\d+|[^\W\d_]+", re.sub(r"\[\d{1,3}\]", "", text).casefold())

    old, new = words(previous), words(content)
    start = 0
    while start < min(len(old), len(new)) and old[start] == new[start]:
        start += 1
    while min(len(old), len(new)) > start and old[-1] == new[-1]:
        old.pop()
        new.pop()
    if start == min(len(old), len(new)):
        return True
    replacement = " ".join(new[start:])
    return f" {replacement} " not in f" {' '.join(words(request))} "


REVISE_NUDGE = {
    "fr": "Tu as répété ta réponse. Applique la dernière correction en gardant les autres consignes et le format "
          "demandé. Si un détail indispensable manque, pose une seule question précise.",
    "en": "You repeated your answer. Apply the latest correction, preserving the other instructions and the "
          "requested format. If a necessary detail is missing, ask one focused question.",
}
REVISE_QUESTION = {
    "fr": "Je n’ai pas réussi à appliquer la correction. Quel passage dois-je modifier exactement ?",
    "en": "I couldn’t apply the correction. Which part should I change?",
}


def repeat_of(content: str, previous: str) -> bool:
    """The answer is (almost) the previous assistant answer again: 6-word shingles (crew_checks.near_duplicate,
    Jaccard ≥ 0.8), or a short answer ≥ 90 % the same. Live 04/12/2026: the same « Ce que je vous demande » block
    sent four times in a row."""
    from difflib import SequenceMatcher

    from birds.harness import crew_checks as cc

    a, b = _answer_text(content), _answer_text(previous)
    if len(a) < 60 or len(b) < 60:
        return False
    if a == b or cc.near_duplicate(a, b, 0.8):
        return True
    return len(a.split()) < 60 and SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.9


# the user asked for the same answer again (« tu peux me la répéter ? », « redis-moi », « say it again »): repeating
# is the right answer, never guarded
_REPEAT_ASK = re.compile(
    r"\b(?:r[ée]p[èée]t\w*|redi[st]\b|redis[- ]moi|redire|encore\s+une\s+fois|une\s+nouvelle\s+fois|de\s+nouveau|"
    r"[àa]\s+nouveau|recopi\w*|renvoi\w*|remets?\b|r[ée]affiche\w*|rappelle[- ]moi|repeat\w*|again\b|once\s+more|"
    r"resend|re-?send|one\s+more\s+time)\b",
    re.I,
)


def stuck_repeat(content: str, previous: str, request: str = "") -> bool:
    """The answer repeats the previous one (``repeat_of``) AND that answer asks the user for data (« Ce que je vous
    demande : dates, épisodes, scores », ``asks_user_data``): the loop of the report, never a recipe, a greeting or a
    definition the user asked again, nor an answer the user asked to have repeated (« tu peux me la répéter ? »)."""
    if _REPEAT_ASK.search(request or ""):
        return False
    return asks_user_data(content) and repeat_of(content, previous)


REPEAT_NUDGE = (
    "The user asked again, and your answer repeats your previous answer almost word for word. Never send the same "
    "answer twice. {act}Only if the request is truly ambiguous, ask ONE short precise question instead (one line)."
)
REPEAT_ACT = (
    "Act now with your tools: search the conversation's subject ({subject}) with web_search (one query per date, "
    "week or item when a list is asked), read the best pages with read_page, and build what was asked from the "
    "results, each figure with its source [n], « non trouvé » for what you could not find. "
)
PUBLIC_DATA_NUDGE = (
    "Your answer asks the user for data that is public and can be searched ({subject}). Do not ask for it: search it "
    "now with web_search (one query per date, week or item when needed), read the best pages with read_page, then "
    "build the answer from the results: for a table, one row per item with its source [n], « non trouvé » for a "
    "missing cell, and say how many items you found. Never write an example row with made-up values."
)
NO_REPEAT = {
    "fr": "Je ne vais pas vous renvoyer la même réponse. Pour avancer, dites-moi en une ligne ce que je dois chercher"
    "{about} : la période, ou les éléments à couvrir ?",
    "en": "I won't send you the same answer again. To move forward, tell me in one line what I should look up"
    "{about}: the period, or the items to cover?",
}
# the same, when Bird cannot search this turn (web off, secure mode): it never promises a search
NO_REPEAT_OFFLINE = {
    "fr": "Je ne vais pas vous renvoyer la même réponse. Pour avancer, dites-moi en une ligne ce qu'il vous faut"
    "{about} : la période, ou les éléments à couvrir ?",
    "en": "I won't send you the same answer again. To move forward, tell me in one line what you need"
    "{about}: the period, or the items to cover?",
}


# ---------------------------------------------------------------- « I cannot see the image » when its text is there

_BLIND = re.compile(
    r"\bje\s+ne\s+(?:peux|parviens|suis)\s+pas\s+(?:en\s+mesure\s+de\s+|à\s+)?(?:voir|lire|ouvrir|acc[ée]der|"
    r"consulter|analyser|visualiser)\b[^.\n]{0,60}?\b(?:image|photo|capture|fichier|pi[èe]ce\s+jointe|document)|"
    r"\b(?:chemin|nom)\s+du\s+fichier\b|"
    r"\bi\s+(?:can(?:no|['’])t|cannot|am\s+(?:not\s+able|unable)\s+to)\s+(?:see|view|read|open|access|analy[sz]e)\b"
    r"[^.\n]{0,60}?\b(?:image|picture|photo|screenshot|file|attachment|document)|\bfile\s+path\b",
    re.I,
)
_IMAGE_BLOCK = re.compile(r"\[(?:Image jointe|Attached image) : [^\]\n]+\]")
IMAGE_SEEN_NUDGE = (
    "The image was already read for you: its text is in the user's message above, right after the line "
    "« [Image jointe : …] » / “[Attached image: …]”. Do the request now from that text, yourself: never ask for the "
    "file, its path or a paste. If a part is illegible, do everything that is legible and say which part is not."
)


def blind_to_image(content: str, user: str) -> bool:
    """The user's message carries what was read in its image, and the answer says it cannot see the image or asks
    for the file (« Je ne peux pas voir le contenu de l'image … j'ai besoin du chemin du fichier »)."""
    if not _IMAGE_BLOCK.search(user or ""):
        return False
    return bool(_BLIND.search(content or "")) or asks_user_data(content)


# ---------------------------------------------------------------- a result asked, the code handed over instead

# « génère en Python un QR code vers bird.fr » answered with the program to copy while Bird has a computer to run it
# on (live 09/12/2026). HINTS only: the reminder goes once and the model decides (it may answer the same again).
_PY_BLOCK = re.compile(r"```(?:python|py)\s*\n(.+?)```", re.S | re.I)
_RUN_WORDS = re.compile(
    r"\b(?:en|avec|with|in|using|via)\s+python\b|\b(?:ex[ée]cute[rsz]?|lance[rsz]?|fais\s+tourner|run|execute)\b"
    r"|\b(?:seaborn|matplotlib|pandas|numpy)\b",
    re.I,
)
# the person wants to READ code: « écris un script », « montre-moi le code », « comment faire en Python »
_CODE_WANTED = re.compile(
    r"\b(?:scripts?|fonctions?|functions?|programmes?|programs?|class(?:es?)?|snippets?|algorithmes?|algorithms?)\b"
    r"|(?<!qr )\bcode\b(?! qr)|\b(?:[ée]cris|[ée]crire|write|montre|show|explique|explain|corrige|fix|debug|d[ée]bogue)\b"
    r"|\b(?:comment|how)\b|\bexemples?\b|\bexamples?\b",
    re.I,
)
RUN_IT_NUDGE = (
    "The user asked for the result, not for code to copy, and you have a computer: call run_python with this code "
    "now (files it writes are given to the user; a figure it draws is shown). Then answer from what it printed, in "
    "one or two sentences, without pasting the code again. If it fails, fix the code and run it again."
)


# work no make_* tool does, asked with a file to write (« simule 10 000 tirages et fais-en un rapport »): the
# computer stays, the model decides
_COMPUTE = re.compile(r"\b(?:simul\w*|monte[- ]carlo|r[ée]gressions?|al[ée]atoires?|random\w*|tirages?|lancers?)\b", re.I)
_MAKES = frozenset({"slides", "sheet", "document", "mail"})  # the task plan's deliverables: make_*, draft_email


def native_first(prefill: str, card: bool, office: bool, chart: bool, user: str, planned=()) -> bool:
    """Bird's computer (run_python, the console, file jobs) stays out of a turn another tool answers: a prefilled module other
    than a file job, a card computed from the person's words, a chart Bird draws itself, an office file. The
    person's own words asking for Python (« en Python », « avec seaborn », « exécute ») keep it.
    ``planned``: the kinds of the turn's task plan (birds/harness/plan.py), read as two more hints when no file job
    was recognised: a deliverable a make_* tool or draft_email writes (« fais une présentation », « rédige un
    mail »), and a task on the CONTENT of an attached file, which read_file serves (« résume ce PDF », « que dit
    la page 2 », « traduis ce document »). Anything else on a file (« extrais les images de ce PDF ») keeps the
    computer: no tool of Bird's does it."""
    if _RUN_WORDS.search(user or "") or console_wanted(user):
        return False
    if (prefill and prefill != "file_job") or card or office or chart:
        return True
    kinds = set(planned or ())
    if prefill == "file_job" or not kinds:
        return False
    if kinds & _MAKES and not _COMPUTE.search(user or ""):
        return True
    from birds.harness import intents

    return "read" in kinds and ("summary" in kinds or bool(intents._FJ_CONTENT.search(user or "")))


# the person's own words call for the console of Bird's remote computer (run_command): the place itself, a command
# quoted or named with a verb to run it, an archive to open, the working folder to look at. A HINT that offers the
# tool; the model decides whether a command is the way
_CONSOLE_PLACE = re.compile(  # never the bare words: a games console, an airport terminal, Shell the company
    r"\b(?:dans|sur|avec|via|depuis|ouvre[rsz]?|utilise[rsz]?|in|on|with|from|open|use|using)\s+"
    r"(?:(?:la|le|ta|ton|votre|une?|the|your|a)\s+)?(?:console|terminal|shell)\b(?!\s*\d)"
    r"|\b(?:ta|votre|your)\s+(?:console|terminal|shell)\b|\bconsole\s+de\s+bird\b|\bbird'?s\s+console\b"
    r"|\b(?:bash|ligne\s+de\s+commande|command\s+line|invite\s+de\s+commande)\b",
    re.I,
)
_CONSOLE_CMDS = (r"ls|unzip|zip|tar|grep|rg|wc|head|tail|sort|uniq|sed|awk|jq|sqlite3|pandoc|pdftotext|pdfinfo|qpdf|"
                 r"gs|magick|convert|ffmpeg|ffprobe|tesseract|libreoffice|soffice|file|du|find|cat|diff|md5sum|sha256sum|"
                 r"npm|npx|node|tsc|pip3?|pytest|gcc")  # fmt: skip
_CONSOLE_RUN = re.compile(
    rf"\b(?:ex[ée]cute[rsz]?|lance[rsz]?|tape[rsz]?|compile[rsz]?|fais\s+tourner|run|execute|type)\b[^.?!\n]{{0,40}}"
    rf"(?:\bcommandes?\b|\bcommands?\b|`[^`\n]+`|\b(?:{_CONSOLE_CMDS})\b)"
    rf"|`(?:{_CONSOLE_CMDS})(?:\s[^`\n]*)?`",
    re.I,
)
_CONSOLE_WORK = re.compile(
    r"\b(?:d[ée]zippe[rsz]?|d[ée]compresse[rsz]?|d[ée]sarchive[rsz]?|unzip|untar|extract\s+(?:the\s+|this\s+)?(?:archive|zip|tar))\b"
    r"|\b(?:liste[rsz]?|montre[rsz]?|list|show)\b[^.?!\n]{0,30}\b(?:fichiers|files)\b[^.?!\n]{0,30}"
    r"\b(?:dossier\s+de\s+travail|r[ée]pertoire\s+de\s+travail|archive|zip|working\s+(?:folder|directory)|ordinateur|computer)\b"
    r"|\b(?:contenu|contents?|qu'y a-t-il|what(?:'s| is))\b[^.?!\n]{0,30}\b(?:archive|zip|tar(?:\.gz)?|dossier de travail|working folder)\b",
    re.I,
)
# v5 (10/12/2026): real work on the computer: a small project built and tested, a local server tried, a package
# installed. Each needs an action verb with it (« j'ai raté mes tests unitaires » is not a request), and never a
# plain « crée un site » (the code canvas's) or « écris un programme Python » (code to read or run_python)
_TECH = r"(?:typescript|javascript|node(?:\.js)?|python|express|flask|fastapi|html|c\+\+|c|rust|go)"
_THING = r"(?:projet|project|module|appli(?:cation)?|app|programme|program|site|serveur|server|biblioth[eè]que|library|package)"
_CONSOLE_BUILD = re.compile(
    r"\b(?:serveur\s+(?:web\s+|http\s+)?local|local\s+(?:web\s+|http\s+)?server|localhost|127\.0\.0\.1)\b"
    r"|\b(?:tests?\s+unitaires|unit\s+tests?|pytest|jest|npm\s+(?:test|run|install|i)|pip3?\s+install)\b"
    rf"|\b{_THING}\s+(?:\w+\s+){{0,2}}?{_TECH}\b[^.?!\n]{{0,60}}?\b(?:compile|build|teste|test|lance|run|ex[ée]cute|v[ée]rifie|check)"
    rf"|\b{_TECH}\s+{_THING}\b[^.?!\n]{{0,60}}?\b(?:compile|build|teste|test|lance|run|ex[ée]cute|v[ée]rifie|check)",
    re.I,
)
_BUILD_DO = re.compile(
    r"\b(?:cr[ée]e[rsz]?|[ée]cris|monte[rsz]?|lance[rsz]?|ex[ée]cute[rsz]?|d[ée]marre[rsz]?|compile[rsz]?|teste[rsz]?|"
    r"v[ée]rifie[rsz]?|fais|installe[rsz]?|build|run|start|create|make|write|test|check|serve|install|set\s+up)\b",
    re.I,
)
# the person wants to READ about a command (« comment utiliser grep », « c'est quoi un shell »), not to have one run
_CONSOLE_ASK = re.compile(
    r"\b(?:comment|how|pourquoi|why|c'est\s+quoi|qu'est-ce\s+qu|what\s+is\s+(?:an?\b|the\s+difference)|what's\s+the\s+difference|diff[ée]rence|"
    r"explique[rsz]?|explain|[ée]cris|[ée]crire|write|donne[- ]moi|give\s+me|tuto(?:riel)?|tutorial|cours|exemples?|examples?)\b",
    re.I,
)
_CONSOLE_DO = re.compile(r"\b(?:ex[ée]cute[rsz]?|lance[rsz]?|fais\s+tourner|run|execute)\b|\b(?:ta|votre|your|sa|its)\s+"
                         r"(?:console|terminal|shell)\b|\bconsole\s+de\s+bird\b|\bbird'?s\s+console\b", re.I)  # fmt: skip


_BROUGHT = re.compile(r"\[(?:Fichier joint|Attached file)\s*:\s*([^\]\n]+)\]")


def console_file(message: str) -> bool:
    """The message brings a file only Bird's remote computer can open (an archive, a database, an old Office file:
    runner.COMPUTER_FILES): the console is offered with it."""
    from birds.harness.runner import computer_only

    return any(computer_only(n.strip()) for n in _BROUGHT.findall(message or ""))


_CONSOLE_REF = re.compile(
    r"\b(?:archives?|zip|bases?|fichiers?|dossiers?|tables?|dedans|contenu|contient|contiennent|"
    r"files?|folders?|databases?|inside|contents?|contains?)\b", re.I)  # fmt: skip


def console_followup(user: str) -> bool:
    """Later in a conversation that holds a file only the remote computer opens: the words point at it (« et les
    tables de la base ? », « ouvre le fichier notes.txt dedans »). A HINT: it offers the console, the model decides."""
    return bool(_CONSOLE_REF.search(user or ""))


def console_wanted(user: str) -> bool:
    """The person's words call for the console of Bird's remote computer: they name it, ask to run a command, or ask
    for work that is a command's (open an archive, look at the working folder). Never a question ABOUT a command
    (« comment utiliser grep ? »), unless they also ask to run it."""
    u = user or ""
    build = bool(_CONSOLE_BUILD.search(u) and _BUILD_DO.search(u))
    if not (_CONSOLE_PLACE.search(u) or _CONSOLE_RUN.search(u) or _CONSOLE_WORK.search(u) or build):
        return False
    return bool(_CONSOLE_DO.search(u)) or not _CONSOLE_ASK.search(u)


def code_not_run(content: str, user: str) -> bool:
    """The user's words ask for something done with Python (a file, a figure, a computation), not for code to read,
    and the answer is a Python program handed over."""
    u = user or ""
    return bool(_RUN_WORDS.search(u) and not _CODE_WANTED.search(u) and _PY_BLOCK.search(content or ""))


# ---------------------------------------------------------------- a program to check: run it, fix it, run it again

# « mon script plante, corrige-le : ```…``` », « what does this print? » with the program pasted: Bird has a computer,
# so the fix can be CHECKED (run the program as given, read the real error, fix, run again) instead of guessed.
# A HINT: one note in the turn while run_python is offered; the model decides. Never for a program in another
# language (the canvas and the preview frame are there for a web page), nor for a question with no program in it.
_ANY_FENCE = re.compile(r"```[ \t]*([\w+#.-]*)[^\n]*\n(.*?)(?:```|$)", re.S)
_OTHER_LANGS = re.compile(r"^(?:js|javascript|ts|typescript|jsx|tsx|html?|css|scss|sql|bash|sh|shell|zsh|"
                          r"powershell|ps1|c|cpp|c\+\+|cs|csharp|java|kotlin|go|rust|rs|php|ruby|rb|swift|r|"
                          r"matlab|json|ya?ml|xml|toml|vba|vb|dart|scala|lua|perl|mermaid|markdown|md|txt|text)$",
                          re.I)  # fmt: skip
_PY_LINES = re.compile(
    r"(?m)^\s*(?:def\s+\w+\s*\(|class\s+\w+[(:]|import\s+\w|from\s+[\w.]+\s+import\s|print\s*\(|for\s+\w+(?:\s*,\s*\w+)*"
    r"\s+in\s+.+:\s*$|while\s+.+:\s*$|if\s+.+:\s*$|return\b|with\s+open\(|\w+(?:\[[^\]]*\])?\s*[+\-*/]?=\s*\S)"
)
_JS_TELLS = re.compile(r"\b(?:const|let|var|function)\s+\w|=>|console\.log|document\.|;\s*$|<\w+[^>]*>", re.M)
_CHECK_WORDS = re.compile(
    r"\b(?:corrige[rsz]?|r[ée]pare[rsz]?|d[ée]bogue[rsz]?|d[ée]bugg?e[rsz]?|debug|fix|plante|crash\w*|bug\w*|"
    r"(?:ne\s+)?(?:marche|fonctionne|tourne)\s+pas|n['’]?\s*(?:marche|fonctionne)\s+pas|erreurs?|errors?|exceptions?|"
    r"traceback|keyerror|typeerror|valueerror|nameerror|indexerror|attributeerror|syntaxerror|"
    r"teste[rsz]?|test(?:e|s)?\b|v[ée]rifie[rsz]?|check|ex[ée]cute[rsz]?|lance[rsz]?|run|"
    r"(?:que|qu['’]est-ce\s+qu['’]il|what)\s+(?:renvoie|affiche|retourne|donne|does\s+(?:it|this)\s+(?:print|return|output)|"
    r"(?:will|would)\s+(?:it|this)\s+(?:print|return|output))|r[ée]sultat|output|"
    r"pourquoi\s+(?:[çc]a|mon|ma|le|la|ce)\b|why\s+(?:does|doesn['’]t|is|isn['’]t|do)\b|doesn['’]t\s+work|not\s+working|"
    r"wrong|faux|incorrect)",
    re.I,
)


def python_snippet(user: str) -> str:
    """The Python program pasted in the message (a fenced block marked python or unmarked that reads as Python, or
    several unfenced lines of Python), or ""."""
    u = user or ""
    for m in _ANY_FENCE.finditer(u):
        tag, body = m.group(1).strip(), m.group(2)
        if tag.lower() in ("python", "py", "python3", "ipython", "pycon"):
            return body
        if not tag and len(_PY_LINES.findall(body)) >= 1 and not _JS_TELLS.search(body):
            return body
        if tag and _OTHER_LANGS.match(tag):
            continue
    if "```" in u:
        return ""
    lines = [ln for ln in u.split("\n") if _PY_LINES.match(ln)]
    return "\n".join(lines) if len(lines) >= 2 and not _JS_TELLS.search(u) else ""


def verify_wanted(user: str) -> bool:
    """The message pastes a Python program and asks to fix, debug, test it or to know what it does: the fix can be
    checked on Bird's computer. Only a hint (a note in the turn); the model decides whether to run it."""
    u = user or ""
    code = python_snippet(u)
    if not code.strip():
        return False
    words = u.replace(code, " ")  # the words around the program, never a word inside it (« print », « error »)
    return bool(_CHECK_WORDS.search(words))


VERIFY_NOTE = {
    "fr": "\n\n(Note de Bird : tu as un ordinateur. Lance d'abord ce programme tel quel avec run_python pour voir la "
    "vraie erreur ou le vrai résultat, corrige-le, relance-le pour vérifier que la correction marche, puis réponds avec "
    "le programme corrigé et ce qui a changé. S'il lit un fichier absent ou le réseau, remplace-les par de petites "
    "données d'exemple et dis-le.)",
    "en": "\n\n(Bird's note: you have a computer. First run this program as given with run_python to see the real "
    "error or result, fix it, run it again to check the fix works, then answer with the corrected program and what "
    "changed. If it reads a missing file or the network, use small sample data instead and say so.)",
}  # fmt: skip


# ---------------------------------------------------------------- a question, or an answer that ends on one

_BLOCK = re.compile(r"(?m)^\s*(?:[-*•]|\d+[.)])\s|^\s*\||^#{1,6}\s|```")


def bare_question(content: str) -> bool:
    """The draft IS a question to the person (« Sur quelle période ? »): short, no list, table, heading or code, at
    most two sentences. « 1. … 2. … 3. … Voulez-vous que je continue ? » is an answer that ends on a question."""
    t = (content or "").strip()
    if not t.endswith("?"):
        return False
    return len(t) <= 220 and not _BLOCK.search(t) and len(re.findall(r"[.!?…](?:\s|$)", t)) <= 2
