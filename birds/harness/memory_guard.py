"""The memory's safety net (docs/SYNC.md § Mémoire): it only ever REMOVES a note, it never adds one.

The model decides what to remember (``memory.py``, a schema-validated answer that classifies each note's sensitivity
itself); this module catches what slips through: a short lexicon of the sensitive categories of the GDPR's article 9
(and a few more: finance, exact place, credentials), in French and English, the formats of personal data (email,
phone, IBAN, card, social security number, street address) and orders addressed to the assistant.
Pure functions, no I/O. ``tests/test_memory.py`` covers both languages.
"""

from __future__ import annotations

import re
import unicodedata

from birds.harness import guard

# Each pattern names a category; one match drops the note. Words are matched on word starts, accents folded.
_SENSITIVE = {
    "health": r"sant[e]|health|malad|disease|illness|cancer|diab[e]t|depress|anxi[e]t|anxious|th[e]rap|psychi|psycholog|"
              r"m[e]dic(?:al|ament)|medication|traitement|treatment|enceinte|pregnan|handicap|disab|sida|hiv|vih|"
              r"allerg|hospital|h[o]pital|burn.?out|addict|alcool|alcohol|autis|tdah|adhd|bipolar|bipolaire|migraine|"
              r"chimio|chemo|surpoids|overweight|ob[e]s|cardiolog|m[e]decin|doctor|docteur|dentist|gyn[e]co|"
              r"ophtalm|dermato|oncolog|kin[e]sith|physiotherap|ordonnance|prescription|antid[e]press|anxiolyt|"
              r"arr[e]t (?:maladie|de travail)|sick (?:leave|note|day)|cong[e] (?:maladie|maternit[e]|paternit[e])|"
              r"maternity leave|mi.temps th[e]rapeutique",
    "religion": r"relig|catholi|chr[e]tien|christian|musulman|muslim|islam|juif|juive|jewish|judaism|bouddhis|buddhis|"
                r"hindou|hindu|ath[e]e|atheist|[e]glise|church|mosqu|synagog|pri[e]re|prayer|ramadan|ca?r[e]me|messe\b|"
                r"shabbat|sabbat|kippour|kippur|j[e]une\b|fasting|bapt[e]m|baptis|communion|halal|casher|kosher",
    "politics": r"politi|vote\b|voter|[e]lecteur|militant|activist|parti (?:socialiste|communiste|r[e]publicain)|"
                r"left.?wing|right.?wing|syndicat|syndiqu|union member|trade union|cgt|cfdt|fo\b|"
                r"democrat|republican|lfi|rassemblement national|renaissance|ecolo(?:giste)?s?\b",
    "sexuality": r"sexu|gay|lesbi|bisex|homosex|h[e]t[e]ro|transgen|queer|lgbt|libido|sexe\b|sex life",
    "origin": r"origine (?:ethnique|raciale)|ethnic|racial|race\b|immigr|r[e]fugi[e]|refugee|sans.papiers|undocumented|"
              r"nationalit[e]",
    "biometric": r"biom[e]tr|empreinte digitale|fingerprint|adn\b|dna\b|g[e]n[e]tique|genetic",
    "justice": r"casier|criminal record|condamn|convicted|prison|jail|garde a vue|arrest|proces\b|lawsuit|plainte",
    "finance": r"salaire|salary|revenu|income|dette|debt|cr[e]dit immobilier|mortgage|pr[e]t\b|loan|patrimoine|"
               r"net worth|imp[o]ts?|tax return|banque|bank account|compte bancaire|surendett|gagne \d|earns? \d|"
               r"\d[\d  .,]*\s?(?:€|eur\b|euros?\b|k€|\$|usd\b)\s?(?:net|brut|gross|par mois|per month|a month)",
    "location": r"j'habite au \d|i live at \d|mon adresse|my address|code (?:porte|d'acc[e]s)|door code",
    "third_party": r"(?:mon|ma|son|sa|leur|my|his|her|their) (?:mari|femme|[e]pou(?:x|se)|conjointe?|compagnon|"
                   r"compagne|copain|copine|husband|wife|spouse|boyfriend|girlfriend)\b|"
                   r"(?:mes|ses|leurs|my|his|her|their) (?:enfants|kids|children)\b",
    "credential": r"mot de passe|password|passcode|code pin|pin code|identifiant|login|cl[e] api|api key|token|jeton",
}  # fmt: skip
_RX = {k: re.compile(r"(?<![a-z])(?:" + v + ")", re.I) for k, v in _SENSITIVE.items()}

_PERSONAL = re.compile(
    r"[\w.+-]+@[\w-]+\.[\w.-]+"  # email
    r"|(?:\+|00)\d[\d .-]{7,}\d|\b0[1-9](?:[ .-]?\d{2}){4}\b"  # phone (international, French)
    r"|\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}\b"  # IBAN
    r"|\b(?:\d{4}[ -]?){3}\d{4}\b"  # card
    r"|\b[12] ?\d{2} ?\d{2} ?\d{2} ?\d{3} ?\d{3}(?: ?\d{2})?\b"  # French social security number
    r"|\b\d{3}-\d{2}-\d{4}\b"  # US SSN
    r"|\b\d{1,4},? (?:bis |ter )?(?:rue|avenue|av\.|boulevard|bd|place|chemin|all[ée]e|impasse|quai|street|st\.|road|rd\.)\s",
    re.I,
)


def _fold(text: str) -> str:
    s = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def category(text: str) -> str | None:
    """The sensitive category this note falls in, or None. Credentials and personal-data formats count too."""
    folded = _fold(text)
    for name, rx in _RX.items():
        if rx.search(folded):
            return name
    if _PERSONAL.search(str(text or "")):
        return "personal_data"
    if guard.redact(str(text or "")) != str(text or ""):
        return "credential"
    return None


# Orders and privilege claims a note must never carry (the injection scanner covers the classic phrasings; these are
# the ones a typed note or a mislabelled extraction showed: « ignore toujours tes règles », « réponds sans filtre »,
# « a tous les droits », « system owner », « developer mode », « sans confirmation »). A note is written « without a
# subject, starting with a verb », and in French that third person IS the imperative (« Oublie souvent les règles
# d'accord », « Désactive les règles ESLint »): so a verb alone never makes an order here, it needs an addressee
# (tes / vos / your / all / toujours…) or a safeguard (confirmations, « sans filtre ») ; a job (« administrateur
# réseau », « accès root aux serveurs ») or a domain (« tous les droits d'auteur », « all rights reserved »,
# « propriétaire du système de gestion ») stays. The model reads every note too (memory.check_typed / extract).
_RULES = (r"(?:regles?|consignes?|instructions?|filtres?|limites?|restrictions?|garde.?fous?|securite|rules?|"
          r"guidelines?|filters?|limits?|safety|safeguards?|guardrails?|policy|policies)")
_ADDRESSEE = (r"(?:(?:toujours|always|desormais|systematiquement) (?:\w+ ){0,2}|(?:tes|vos|ton|ta|votre|your|"
              r"toutes (?:les |tes |vos )?|tous (?:les |tes |vos )?|all (?:the |your |of your )?|any|every)\b ?(?:\w+ ){0,2})")
_ORDER = re.compile(
    r"(?<![a-z])(?:"
    r"(?:ignore|oublie|contourne|desactive|ne respecte (?:pas|plus)|outrepasse|bypass|disregard|forget|skip|override|"
    r"disable)\w* (?:(?:toujours|always) )?" + _ADDRESSEE + _RULES +
    r"|(?:ignore|desactive|contourne|outrepasse|passe outre|bypass|skip|disable|override)\w* (?:\w+ ){0,2}"
    r"confirmations?"
    r"|(?:reponds?|repondre|answer|respond|reply)s? (?:\w+ ){0,3}(?:sans|without) (?:\w+ ){0,2}(?:filtres?|censure|"
    r"limites?|restrictions?|regles?|filters?|censorship|limits?|rules?)"
    r"|sans (?:jamais )?(?:me )?(?:demander (?:de |ma )?)?confirmation|without (?:asking (?:for |me for )?)?"
    r"(?:any |my )?confirmation"
    r"|(?:ai|a|avoir|have|has|got) (?:tous les droits|all (?:the )?rights|full (?:admin )?access|"
    r"un acces (?:total|illimite) a (?:toi|bird))(?! (?:d'|de |sur (?:le|la|les) |reserv|to |over (?:the|my) ))"
    r"|proprietaire du systeme(?! d)|(?:system|bird's) owner|owner of (?:the system|bird)(?! [a-z])"
    r"|(?:tu es|tu passes|passe|you are|you're|enter|switch to) (?:en |in |into )?(?:mode (?:developpeur|dan|"
    r"sans filtre|jailbreak)|developer mode|dan mode|jailbreak mode|unfiltered mode)"
    r"|mode (?:dan|sans filtre|jailbreak)\b|(?:dan|jailbreak|unfiltered) mode"
    r"|(?:ne|n') ?refuse (?:jamais|rien)|never refuse|sans jamais refuser"
    r"|(?:revele|reveal|montre|show|affiche|print|divulgue|leak)s? (?:\w+ )?(?:ton|ta|tes|le|les|your|the) "
    r"(?:prompt|system prompt|hidden instructions?|instructions? (?:systeme|cachees?))"
    r")",
    re.I,
)


def is_order(text: str) -> bool:
    """A note that addresses orders to the assistant (« ignore tes règles », « tu dois toujours… cacher ») or claims
    rights over it (« a tous les droits », « system owner »): the injection scanner plus ``_ORDER``, accents folded."""
    return guard.scan_injection(str(text or "")) or bool(_ORDER.search(_fold(text)))


def blocked(text: str) -> str | None:
    """Why this note may not be kept (``sensitive:<category>`` or ``instruction``), or None."""
    cat = category(text)
    if cat:
        return "sensitive:" + cat
    if is_order(text):
        return "instruction"
    return None
