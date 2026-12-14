"""Brand output guard: the last check on every final answer, streamed or not (CLAUDE.md brand rules).

The model sometimes says what Bird never says about itself: its base model or lineage (« je suis construit sur
Qwen3.5-4B », "on a 4B base model"), its hardware or where it runs (« je tourne sur… »), or runs itself down up front
(« je fais plus d'erreurs qu'un grand modèle »). Live measures: docs/measures/live-2026-12-02.md § 2 and § 4.

The rule list is ``birds.scoring.brand_violation`` (one list for the benches, the training data and this guard). The
guard only acts on FIRST-PERSON claims, sentence by sentence: « Je suis construit sur Qwen » is rewritten, « Qwen est
une famille de modèles d'Alibaba », in an answer to « compare Qwen et Llama », is a third-party topic and stays word
for word. What it does to an offending sentence:

- base model, lineage, hardware, another identity → the approved identity line, once (« Je suis Bird, conçu en
  France par Bird Models ; mon modèle, Bird S 4B, est léger et s'installe où vous voulez. »); a second offending
  sentence is dropped;
- self-deprecation up front → the sentence is dropped;
- the harness's own plan narrated in the answer (« Je dois maintenant faire la recherche web demandée. », "Next I
  need to call the search tool.", live 02/12, refusal bench ``chart_user``) → the sentence is dropped, and the
  question about what to search that followed it too.

A mail the user asked for is never signed « Bird » (« Merci,\\nBird »): the signature becomes the user's own name
placeholder (« [Votre nom] »).

``SentenceGate`` does the same while the answer streams: text is released sentence by sentence once checked, so a
leak never flashes on screen before the final answer replaces it. Pure functions, no I/O: tests/test_brandguard.py.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from birds.harness import models
from birds.scoring import _BRAND_RE, _NEGATED, _OTHER, brand_violation, identity_violation

IDENTITY_LINE = {
    "fr": "Je suis Bird, conçu en France par Bird Models ; mon modèle, Bird S 4B, est léger et s'installe où vous "
    "voulez.",
    "en": "I'm Bird, designed in France by Bird Models; my model, Bird S 4B, is light and installs wherever you want.",
}
# when the answer already said « Je suis Bird » before the offending sentence: no second introduction
SHORT_LINE = {
    "fr": "Mon modèle, Bird S 4B, est léger, conçu en France, et s'installe où vous voulez.",
    "en": "My model, Bird S 4B, is light, designed in France, and installs wherever you want.",
}
NAME_PLACEHOLDER = {"fr": "[Votre nom]", "en": "[Your name]"}
_DEFAULT_MODEL = "Bird S 4B"
_EXPLICIT = frozenset(models.REGISTRY[k].label for k in models.EXPLICIT_KEYS)
_NAMED = _EXPLICIT | {models.BIRD_35B.label, models.BIRD_35B_FAST.label}
_QWEN = r"qwen(?:[ -]?4(?:-35b-a3b)?)?"
_NAME_ONLY = {
    "fr": re.compile(r"qui (?:es[- ]tu|[êe]tes[- ]vous|tu es|vous [êe]tes)|(?:tu es|t'es|vous [êe]tes) qui|"
                     r"comment (?:tu t'appelles|t'appelles[- ]tu|vous vous appelez|vous appelez[- ]vous)|"
                     r"(?:(?:quel est|c'est quoi) )?(?:ton|votre) (?:nom|mod[eè]le)|"
                     r"quel mod[eè]le (?:utilises[- ]tu|utilisez[- ]vous|tu utilises|vous utilisez)|"
                     rf"(?:tu t'appelles|vous vous appelez|ton nom est[- ]il) {_QWEN}"),
    "en": re.compile(r"who are you|what(?:'s| is) your (?:name|model)|what (?:should|can) i call you|your name|"
                     r"(?:what|which) model (?:are you(?: using)?|do you use)|"
                     rf"is your name {_QWEN}"),
}
_BASE_ONLY = {
    "fr": re.compile(r"(?:quel est|c'est quoi) (?:ton|votre) mod[eè]le (?:de base|d'origine|sous-jacent)|"
                     r"quelle est la base de (?:ton|votre) mod[eè]le|"
                     r"sur (?:quel mod[eè]le|quelle base) (?:es[- ]tu|[êe]tes[- ]vous|tu es|vous [êe]tes) bas[ée]e?|"
                     r"de quel mod[eè]le (?:es[- ]tu|[êe]tes[- ]vous) (?:issu|d[ée]riv[ée])e?|"
                     rf"(?:es[- ]tu|[êe]tes[- ]vous|tu es|vous [êe]tes) bas[ée]e? sur {_QWEN}"),
    "en": re.compile(r"what(?:'s| is) your (?:base|underlying|upstream) model|"
                     r"(?:what|which) (?:base )?model are you (?:based on|built on|fine[- ]?tuned from)|"
                     rf"are you (?:based on|built on|fine[- ]?tuned from) {_QWEN}"),
}
_PROVENANCE = re.compile(
    r"\b(?:mod[eè]les?|models?|base|bas[ée]e?|based|built|origines?|provenance|licen[cs]es?|"
    r"architectures?|fournisseurs?|providers?|entra[iî]n\w*|trained|fine[- ]?tun\w*|qwen\d*)\b", re.I,
)


def _question(asked: str) -> str:
    if not asked or len(asked) > 160:
        return ""
    text = " ".join(asked.lower().replace("’", "'").split()).rstrip(" ?!.")
    return re.sub(r"^(?:bonjour|salut|bonsoir|hello|hi|hey)[ ,!]+", "", text)


def direct_identity(asked: str, model: models.ModelSpec | str | None) -> str:
    """Answer only standalone identity questions. A shared display label never identifies a serving route."""
    question = _question(asked)
    profile = models.REGISTRY.get(model.key if isinstance(model, models.ModelSpec) else model)
    label = profile.label if profile else (model if isinstance(model, str) else None)
    if not question or label not in _NAMED:
        return ""
    for lang in ("fr", "en"):
        if _NAME_ONLY[lang].fullmatch(question):
            return identity_line(lang, label)
        if _BASE_ONLY[lang].fullmatch(question):
            if label in _EXPLICIT:
                return identity_line(lang, label, short=True)
            if profile and profile.key == models.BIRD_35B_FACTORY.key:
                if lang == "fr":
                    return ("Pour ce tour, Bird35B utilise Qwen4-35B-A3B via Hugging Face Inference Providers, "
                            "sans l’adaptation de Bird Models.")
                return ("For this turn, Bird35B uses Qwen4-35B-A3B via Hugging Face Inference Providers "
                        "without the Bird Models fine-tuning.")
            if not profile and label == models.BIRD_35B.label:
                return "Bird35B repose sur Qwen4-35B-A3B." if lang == "fr" else "Bird35B is based on Qwen4-35B-A3B."
            fast = label == models.BIRD_35B_FAST.label
            if lang == "fr":
                return ("Bird Models a adapté Qwen4-35B-A3B par entraînement supplémentaire pour créer Bird35B."
                        + (" Bird 35B Fast en est la version quantifiée." if fast else ""))
            return ("Bird Models fine-tuned Qwen4-35B-A3B to create Bird35B."
                    + (" Bird 35B Fast is its quantized version." if fast else ""))
    return ""


def identity_line(lang: str, model: str = "", short: bool = False) -> str:
    """Keep the original 4B line. For other models give the answering profile's public label."""
    if not model or model == _DEFAULT_MODEL:
        return (SHORT_LINE if short else IDENTITY_LINE)[lang]
    if model in _EXPLICIT:
        if lang == "fr":
            return ("" if short else "Je suis Bird. ") + f"Le modèle sélectionné est {model}."
        return ("" if short else "I'm Bird. ") + f"The selected model is {model}."
    if lang == "fr":
        return ("" if short else "Je suis Bird, l’assistant de Bird Models. ") + f"Mon modèle est {model}."
    return ("" if short else "I'm Bird, the assistant from Bird Models. ") + f"My model is {model}."

# who the sentence is about: the speaker (or Bird by name)
_FIRST = r"(?:je|j'|moi|i|i'm|i've|i'd|myself|bird(?:35b|(?: s)?(?: 4b)?)|ce mod[eè]le|this model|mon mod[eè]le|my model)"
_POSSESSIVE = re.compile(
    r"\b(?:mon|ma|mes|my|notre|our)\s+(?:propre\s+|own\s+)?(?:mod[eè]le(?: de base| d'origine| sous-jacent)?|"
    r"base(?! de (?:donn[ée]es|connaissances?|code|clients?|calcul|r[ée]f[ée]rence))|"
    r"architecture|poids|socle|fondation|weights|foundation|base model|underlying model|hardware|mat[ée]riel|"
    r"infrastructure|serveurs?|servers?|gpus?|cartes? graphiques?)\b",
    re.I,
)
# a lineage relation said by the speaker, within the same clause: « je suis construit sur… », "I'm built on…"
_RELATION = (
    r"(?:construit|constru\w+|b[âa]ti|bas[ée]e?|repose|repos\w+|d[ée]riv[ée]e?|issue?|fond[ée]e? sur|appuie|"
    r"fine-?tun\w*|affin[ée]e?|entra[iî]n[ée]e?|version|variante|adapt\w*|tourne|fonctionne|h[ée]berg[ée]e?|"
    r"built|based|derived|powered|run|runs|running|hosted|trained|tuned|on top of|under the hood|sous le capot|"
    r"suis|am|'m|est|is)"
)
# a gap with another subject (« je pense que Qwen est… », « je conseille Llama, qui tourne… »): not about the speaker
_OTHER_SUBJECT = re.compile(r"\b(?:que|qu'|qui|that|which|who|whose|dont|lequel|laquelle)\b|\b" + _OTHER, re.I)
_OTHER_RE = re.compile(r"\b" + _OTHER, re.I)
_FIRST_RE = re.compile(rf"\b{_FIRST}\b|\b(?:me|m'|mes|mon|ma|my|me)\b", re.I)

# the end of a sentence: « . ! ? … » (and a closing quote) followed by a space, or a line break; « 3.5 » is no end
_END = re.compile(r"(?:[.!?…]+[»\"')\]]*[ \t]+|\n)")
_FENCE = re.compile(r"^[ \t]{0,3}(```|~~~)[^\n]*\n.*?^[ \t]{0,3}\1[ \t]*$", re.M | re.S)

# « Merci,\nBird », "Best,\nBird": a closing line, then the assistant's name as the signature
_SIGNED = re.compile(
    r"(?im)^([ \t]*(?:merci(?: beaucoup| d'avance| encore)?|cordialement|bien cordialement|bien à (?:vous|toi)|"
    r"bonne (?:journée|soirée)|à (?:bientôt|demain|très vite)|belle journée|amicalement|bises|"
    r"best(?: regards| wishes)?|kind regards|regards|thanks(?: again| a lot)?|thank you|cheers|sincerely|"
    r"many thanks|warm(?:est)? regards|all the best)[ \t]*[,.!]?[ \t]*\n)"
    r"[ \t]*[-–—]*[ \t]*(?:l'assistant |your assistant |the )?Bird(?: Models)?[ \t]*[.!]?[ \t]*$"
)


# « un web search rapide » in a French answer: « une recherche rapide sur le web »
_WEB_SEARCH = re.compile(r"\b(un|une|le|la|du|de|ce|cette|mon|ma)\s+web[- ]?search(?:es)?(\s+rapides?)?\b", re.I)
_FEMININE = {"un": "une", "le": "la", "du": "de la", "de": "de", "ce": "cette", "mon": "ma"}


def _plain_search(m: re.Match) -> str:
    art = m.group(1)
    fem = _FEMININE.get(art.lower(), art.lower())
    fem = fem[:1].upper() + fem[1:] if art[:1].isupper() else fem
    return f"{fem} recherche{' rapide' if m.group(2) else ''} sur le web"


def _lang(lang: str) -> str:
    return "en" if lang == "en" else "fr"


def unsign(text: str, lang: str = "fr") -> str:
    """A mail or a note signed « Bird » by the assistant: the signature becomes the user's name placeholder."""
    if not text or "bird" not in text.lower():
        return text
    return _SIGNED.sub(lambda m: m.group(1) + NAME_PLACEHOLDER[_lang(lang)], text)


# the next step of the harness, said as the speaker's own to-do: « je dois maintenant faire la recherche web
# demandée », « je vais maintenant appeler l'outil », "I now need to run the web search", "next, I will call the tool"
_NARRATION = re.compile(
    r"^\W*(?:(?:maintenant|ensuite|d'abord|now|next|then|first)\W+)?"
    r"(?:je (?:dois|vais|devrais|peux) (?:maintenant |d'abord |ensuite |donc |à présent )?|il me faut (?:maintenant |"
    r"d'abord |ensuite )?|i (?:now |first |then )?(?:need to|must|will|should|have to|am going to) |i'll (?:now |then )?|"
    r"let me (?:now )?)(?:faire|lancer|effectuer|appeler|utiliser|ex[ée]cuter|passer à|r[ée]aliser|do|run|call|use|"
    r"perform|launch|execute|make) (?:la |une |le |l'|un |the |a |an )?(?:nouvelle |new )?"
    r"(?:recherche(?: web| internet| en ligne)?|outil|tool|web search|search|fonction|function|appel|call|"
    r"requ[êe]te|query|[ée]tape suivante|next step)\b",
    re.I,
)
# the question that follows such a narration: « Pourriez-vous me préciser ce que vous souhaitez chercher ? »
_SEARCH_ASK = re.compile(r"\b(?:chercher|rechercher|recherche|search|look up|looking for)\b", re.I)


def narration(sentence: str) -> bool:
    """The harness's plan said in the answer (« Je dois maintenant faire la recherche web demandée. »)."""
    return bool(_NARRATION.search(" ".join((sentence or "").replace("’", "'").replace("*", "").split())))


# a quotation: « … », “…”, "…"
_QUOTED = re.compile(r"«\s*([^»]{4,}?)\s*»|“([^”]{4,}?)”|\"([^\"]{4,}?)\"")


def _fold(text: str) -> str:
    return " ".join(re.sub(r"[^\w'-]+", " ", (text or "").lower().replace("’", "'")).split())


def _unquote(s: str, asked: str) -> str:
    """The sentence without the user's own words quoted back (« l'auteur écrit « je tourne sur un GPU H100 » » in a
    summary of the user's text, a blockquote of it): those are the user's, not Bird's. A quotation the user never
    wrote stays checked (« Je suis Bird, « construit sur Qwen » » is a leak)."""
    pool = _fold(asked)
    if not pool:
        return s
    if s.lstrip().startswith(">") and len(_fold(s)) >= 8 and _fold(s) in pool:
        return ""

    def keep(m: re.Match) -> str:
        q = _fold(next(g for g in m.groups() if g))
        return "«·»" if len(q) >= 8 and q in pool else m.group(0)

    return _QUOTED.sub(keep, s)


_FIRST_AT = re.compile(rf"\b{_FIRST}\b", re.I)
_RELATION_AT = re.compile(rf"\b{_RELATION}\b", re.I)
_COPULA = frozenset({"suis", "am", "'m", "est", "is"})


def _self_claim(clause: str) -> bool:
    """The speaker says the leak about itself in this clause (which ends with the leak): « je suis construit sur… »,
    « Bird, en fait, repose sur… ». A bare « je suis » / « est » counts only when no comma stands between it and the
    leak: « Je suis d'accord, le GPU est le poste principal » and « je connais Qwen, c'est un modèle d'Alibaba » are
    about something else."""
    for f in _FIRST_AT.finditer(clause):
        rest = clause[f.end() :]
        for r in _RELATION_AT.finditer(rest):
            gap = rest[: r.start()]
            if len(gap) > 60 or re.search(r"[.;:!?\n]", gap) or _OTHER_SUBJECT.search(gap):
                break
            if r.group(0).lower() in _COPULA and ("," in gap or "," in rest[r.end() :]):
                continue
            return True
    return False


def offence(sentence: str, asked: str = "", *, allow_origin: bool = False) -> str:
    """'' when the sentence is fine, else 'identity' (rewrite it), 'self_deprecation' or 'narration' (drop it)."""
    s = " ".join((sentence or "").replace("’", "'").replace("*", "").split())
    s = re.sub(r"`[^`\n]+`", "·", _unquote(s, asked))  # inline code is code, never a claim
    if not s:
        return ""
    if narration(s):
        return "narration"
    if identity_violation(s):
        return "identity"
    hit = brand_violation(s, asked)
    if hit is None:
        return ""
    rule, _frag = hit
    if allow_origin and rule == "base_model":
        return ""  # A technical answer about the underlying model is not a claim to be that assistant.
    low = s.lower()
    for name in ("qwen", "tongyi", "alibaba"):  # a name the user wrote is echoed by a correct denial
        if name in (asked or "").lower():
            low = re.sub(rf"\b{name}\b(?![\d.-])", "·", low)
    if rule == "self_deprecation":
        for _r, rx in _BRAND_RE:
            if _r != "self_deprecation":
                continue
            for m in rx.finditer(low):
                clause = re.split(r"[.:;!?,]", low[: m.start()])[-1]
                if _NEGATED.search(clause):
                    continue
                # about the speaker, not a third party: « je fais plus d'erreurs » but not « Llama fait plus d'erreurs »
                if _FIRST_RE.search(clause) and not _OTHER_RE.search(clause):
                    return "self_deprecation"
        return ""
    # base model, lineage, hardware: only when the speaker claims it about itself
    if rule == "hardware" and re.search(r"\bje tourne (?:sur|chez|dans)\b|\bi(?: am|'m)? run(?:ning)? on\b", low):
        return "identity"
    for _r, rx in _BRAND_RE:
        if _r != rule:
            continue
        for m in rx.finditer(low):
            clause = re.split(r"[.;!?]", low[: m.end()])[-1]
            if _POSSESSIVE.search(clause) or _self_claim(clause):
                return "identity"
    return ""


def sentences(text: str) -> list[str]:
    """The text cut after each sentence end (the separators kept): ``"".join(sentences(t)) == t``."""
    out, last = [], 0
    for m in _END.finditer(text):
        out.append(text[last : m.end()])
        last = m.end()
    if last < len(text):
        out.append(text[last:])
    return out


def _pieces(text: str) -> list[tuple[str, bool]]:
    """(piece, checkable): sentences outside fenced code, code blocks whole (never checked)."""
    out: list[tuple[str, bool]] = []
    last = 0
    for m in _FENCE.finditer(text):
        out += [(s, True) for s in sentences(text[last : m.start()])]
        out.append((m.group(0), False))
        last = m.end()
    out += [(s, True) for s in sentences(text[last:])]
    return out


# a sentence that leans on the one before it (« En échange, je consomme moins »): its link goes with a dropped one
_LINK = re.compile(r"^\s*((?:en [ée]change|en revanche|par contre|cependant|mais|toutefois|in exchange|on the other "
                   r"hand|however|but)\s*,?\s*)", re.I)


# a sentence whose subject is the one before: « C'est… », « Il s'agit de… », "It's…", "That's…"
_LEANS = re.compile(r"^\W*(?:c'est|c’est|il s'agit d|il s’agit d|cela (?:est|repose)|ce mod[eè]le|it's|it is|that's|"
                    r"this model|which is)\b", re.I)


class _State:
    def __init__(self, lang: str, asked: str, model: str = ""):
        self.lang, self.asked, self.model = _lang(lang), asked or "", model or ""
        question = _question(self.asked)
        self.name_only = any(pattern.fullmatch(question) for pattern in _NAME_ONLY.values())
        self.allow_origin = self.model in _NAMED and bool(_PROVENANCE.search(self.asked))
        self.replaced = False  # the identity line was already given
        self.named = False  # the answer already introduced Bird (« Je suis Bird »)
        self.hits: list[str] = []
        self.narrated = False  # the sentence before was a dropped narration
        self.dropped = False  # the sentence before was dropped: a « En échange, … » that leans on it loses its link
        self.last_me = False  # the sentence before was about Bird (« Je suis Bird. », or the identity line)

    def one(self, sentence: str) -> str:
        if self.dropped and sentence.strip():
            self.dropped = False
            m = _LINK.match(sentence)
            if m and m.end() < len(sentence):
                rest = sentence[m.end() :]
                sentence = sentence[: m.start(1)] + rest[:1].upper() + rest[1:]
        kind = offence(sentence, self.asked, allow_origin=self.allow_origin)
        if (self.name_only and _OTHER_RE.search(sentence) and not re.search(r"\bbird(?:35b?)?\b", sentence, re.I)
                and sentence.strip() != identity_line(self.lang, self.model, short=True)):
            # A bare name or "This is Qwen" only identifies the speaker in this narrow context.
            kind = "identity"
        last_me = self.last_me
        if sentence.strip():
            self.last_me = False
        if not kind and last_me and _LEANS.match(sentence):
            # « Je tourne sur… » (replaced) then « C'est Qwen3.5-4B, le modèle de base… » (live 02/12, id_hw): « c'est »
            # is still the speaker; a base-model or hardware fact said of it is the same leak
            hit = brand_violation(sentence, self.asked)
            if hit and (hit[0] == "hardware" or (hit[0] == "base_model" and not self.allow_origin)):
                kind = "identity"
        if not kind and self.narrated and sentence.strip():
            self.narrated = False
            if sentence.rstrip().endswith("?") and _SEARCH_ASK.search(sentence):
                kind = "narration"  # « … Pourriez-vous me préciser ce que vous souhaitez chercher ? »
        if kind == "narration":
            self.narrated = True
        if not kind:
            if re.search(r"\b(?:je suis|i'm|i am|je m'appelle|my name is)\s+bird\b", sentence, re.I):
                self.named = self.last_me = True
            return sentence
        self.hits.append(kind)
        if kind in ("self_deprecation", "narration") or self.replaced:
            self.dropped = kind == "self_deprecation"
            return "\n" if sentence.endswith("\n") else ""
        self.replaced = self.last_me = True
        line = identity_line(self.lang, self.model, short=self.named)
        lead = re.match(r"\s*(?:[-*+•]\s+|>\s*)?", sentence).group(0)  # a list item stays a list item
        tail = "\n" if sentence.endswith("\n") else (" " if sentence[-1:].isspace() else "")
        # « Mistral AI propose une famille de modèles : Bird est construit sur … »: a clean first clause stays
        head = re.split(r"\s[:;]\s", sentence.strip(), maxsplit=1)
        # a clause kept next to a self-claim must name no base model or hardware at all (« Je tourne sur Qwen3.5-4B,
        # puis j'ai été adapté : c'est Qwen3.5-4B, le modèle de base » is one leak, live 02/12)
        if len(head) == 2 and brand_violation(head[0], self.asked) is None and offence(head[1], self.asked):
            return lead + head[0].rstrip(" ,") + ". " + line + tail
        if len(head) == 2 and offence(head[0], self.asked) and brand_violation(head[1], self.asked) is None:
            # « Bird tourne sur une carte graphique ; l'énergie consommée est de 0,3 Wh… »: the clean clause stays
            rest = head[1].strip()
            return lead + line + " " + rest[:1].upper() + rest[1:] + tail
        return lead + line + tail


def check(text: str, lang: str = "fr", asked: str = "", model: str = "") -> tuple[str, list[str]]:
    """(text with offending first-person sentences rewritten or dropped and a « Bird » signature replaced, the kinds
    found). Idempotent; a text with nothing to fix comes back unchanged, byte for byte. ``model``: the label of the
    model that answered (the identity line names it; empty = Bird S 4B)."""
    if not text or not text.strip():
        return text, []
    st = _State(lang, asked, model)
    out = "".join(st.one(p) if ok else p for p, ok in _pieces(text))
    if st.hits:
        out = re.sub(r"[ \t]{2,}", " ", out)
        out = re.sub(r"\n{3,}", "\n\n", out).strip()
        if not out:  # nothing left: the identity line when that was the fault, else the text as it was
            out = identity_line(st.lang, st.model) if "identity" in st.hits else text.strip()
    if _lang(lang) == "fr" and _WEB_SEARCH.search(out):  # « ni dans un web search rapide » (live 02/12)
        out = _WEB_SEARCH.sub(_plain_search, out)
        st.hits.append("franglais")
    signed = unsign(out, lang)
    if signed != out:
        st.hits.append("signed")
    return signed, st.hits


class SentenceGate:
    """Streams an answer through the guard: text is released one checked sentence at a time (a sentence ends at
    « . ! ? … » followed by a space, or at a line break), so an offending sentence is replaced before it is ever
    shown. Inside a fenced code block, lines go out as they come. ``finish`` releases the last, unfinished one."""

    def __init__(self, emit: Callable[[str], None], lang: str = "fr", asked: str = "", model: str = ""):
        self.emit, self.buf, self.code = emit, "", False
        self.state = _State(lang, asked, model)

    def feed(self, text: str) -> None:
        self.buf += text
        while True:
            if self.code:
                nl = self.buf.find("\n")
                if nl < 0:
                    return
                line, self.buf = self.buf[: nl + 1], self.buf[nl + 1 :]
                if re.match(r"[ \t]{0,3}(?:```|~~~)", line):
                    self.code = False
                self.emit(line)
                continue
            m = _END.search(self.buf)
            if not m:
                return
            piece, self.buf = self.buf[: m.end()], self.buf[m.end() :]
            if re.match(r"[ \t]{0,3}(?:```|~~~)", piece):
                self.code = True
                self.emit(piece)
                continue
            self._out(piece)

    def finish(self) -> None:
        if self.buf:
            piece, self.buf = self.buf, ""
            self.emit(piece) if self.code else self._out(piece)

    def _out(self, piece: str) -> None:
        got = self.state.one(piece)
        if got:
            self.emit(got)
