"""Hints for find_demarche (birds/harness/tools/opendata/demarches.py): an administrative need in France, answered by
the official Service-Public.gouv.fr fiche. The model decides (catalogue entry, family « demarches »); this parser
only prefills the clear asks (« congé paternité salarié », « comment refaire ma carte d'identité ? », « déclarer un
accident du travail », "how do I renew my French ID card?") and names the known look-alikes: writing about a
procedure (an article, a letter, a lesson), an opinion or a debate on a reform, figures (« taux de chômage » is the
statistics card), another country's rules, a web form or an RSA key in code, an « acte » or a « déclaration » that
is no procedure. Pure functions, no I/O.
"""

from __future__ import annotations

import re

from birds.harness.intents import Intent

# the procedures and rights people ask about: leaves, work, identity papers, civil status, benefits, housing, taxes,
# elections, a business of one's own; FR first, then the EN words of the same needs
TOPIC = re.compile(
    r"\bcong[ée]s?\s+(?:de\s+|d')?(?:paternit[ée]|maternit[ée]|parental|naissance|adoption|proche\s+aidant|"
    r"sabbatique|pay[ée]s|maladie)|\bcong[ée]\s+pat(?:ernit[ée])?\b|\bcong[ée]\s+mat(?:ernit[ée])?\b|"
    r"\barr[êe]ts?\s+(?:de\s+travail|maladie)|\bindemnit[ée]s\s+journali[èe]res|\baccidents?\s+(?:du\s+travail|de\s+trajet)|"
    r"\bmaladie\s+professionnelle|\bd[ée]missionn?\w*|\brupture\s+conventionnelle|\blicenci[ée]\w*|\bpr[ée]avis\b|"
    r"\b(?:allocations?|indemnisation|droits?|inscri\w+|inscription)\b[^.?!]{0,30}\bch[ôo]mage\b|"
    r"\bch[ôo]mage\b[^.?!]{0,20}\b(?:droits?|toucher|inscri\w*|allocation|indemni\w*|calcul)|\bfrance\s+travail\b|"
    r"\btoucher\s+(?:le\s+|les\s+)?(?:ch[ôo]mage|allocations?\s+ch[ôo]mage)|\bcarte\s+(?:du\s+combattant|de\s+famille\s+"
    r"nombreuse|(?:de\s+)?mobilit[ée]\s+inclusion|de\s+stationnement)\b|"
    r"\bcarte\s+(?:d'identit[ée]|nationale\s+d'identit[ée]|grise|vitale)\b|\bcni\b|\bpasseports?\b|"
    r"\bpermis\s+(?:de\s+conduire|de\s+construire)\b|\bcertificat\s+d'immatriculation|\btitres?\s+de\s+s[ée]jour|"
    r"\bnaturalisation|\bcasier\s+judiciaire|\bactes?\s+de\s+(?:naissance|mariage|d[ée]c[èe]s)\b|\blivret\s+de\s+famille|"
    r"\bd[ée]clar\w*\s+(?:de\s+|la\s+|une\s+|un\s+|mon\s+|ma\s+)?(?:naissance|revenus|imp[ôo]ts?|accident|d[ée]c[èe]s|"
    r"travaux)\b|\bimp[ôo]ts?\s+sur\s+le\s+revenu|\bpacs\b|\bpacs[ée]s?\b|\bse\s+pacser|\bse\s+marier|"
    r"\bmariage\s+(?:civil|en\s+france|[àa]\s+la\s+mairie)|\bdivorc\w+|\b(?:apl|aah|rsa|caf)\b|"
    r"\baides?\s+au\s+logement|\ballocations?\s+(?:familiales|logement)|\bprime\s+d'activit[ée]|"
    r"\bcompl[ée]mentaire\s+sant[ée]\s+solidaire|\blogement\s+social|\bhlm\b|\blistes?\s+[ée]lectorales?|"
    r"\bprocurations?\b|\bvote\s+par\s+procuration|\bmicro[- ]?entrepr\w*|\bauto[- ]?entrepreneur|"
    r"\bcr[ée]er\s+(?:une|son|mon|ma)\s+(?:entreprise|soci[ée]t[ée]|micro)|\bcerfa\b|\bservice[- ]public(?:\.fr)?\b|"
    r"\bd[ée]marches?\s+(?:administratives?|[àa]\s+(?:faire|suivre|effectuer))|\bdemande\s+de\s+retraite|"
    r"\bdroit\s+de\s+r[ée]tractation|\bimmatricul\w*\s+(?:une?|mon|ma)\s+(?:voiture|v[ée]hicule|moto|scooter)|\bchangement\s+d'adresse|\bd[ée]m[ée]nag\w*\b[^.?!]{0,30}\bd[ée]marches|"
    r"\bpaternity\s+leave|\bmaternity\s+leave|\bparental\s+leave|\bsick\s+leave|\bwork(?:place)?\s+accident|"
    r"\bfrench\s+(?:id\s+card|identity\s+card|passport|driving\s+licen[cs]e|residence\s+permit|nationality)|"
    r"\bcriminal\s+record|\bbirth\s+certificate|\bresidence\s+permit|\bregister\s+to\s+vote|\bproxy\s+vote|"
    r"\bunemployment\s+benefits?|\bhousing\s+benefit|\bsocial\s+housing|\btax\s+return\b|\bcar\s+registration",
    re.I,
)
# an ask about it: how, the rights, the forms, the delays, the conditions (« congé paternité salarié » is one too)
ASK = re.compile(
    r"\?|\bcomment\b|\bquel(?:le)?s?\b|\bcombien\b|\bai[- ]je\s+droit|\bj'ai\s+droit|\ba[- ]t[- ]on\s+droit|\bdroits?\b|"
    r"\bd[ée]marches?\b|\bformulaires?\b|\bcerfa\b|\bd[ée]lais?\b|\bconditions?\b|\bdemand\w+|\bobtenir\b|\brefaire\b|"
    r"\brenouvel\w+|\bd[ée]clar\w+|\bfaire\b|\bs'inscrire|\binscri\w+|\bperdu|\bvol[ée]?\b|\bpour\s+(?:un|une|les?)\b|"
    r"\bsalari[ée]|\bind[ée]pendant|\bfonctionnaire|\bproc[ée]dure|\b[àa]\s+qui\b|\bo[uù]\b|"
    r"\bhow\b|\bwhat\b|\bwhere\b|\bcan\s+i\b|\bdo\s+i\b|\bapply|\brenew|\bregister|\bform\b|\bentitled",
    re.I,
)
# the family's vocabulary, wider than TOPIC: the veto refuses a call whose words hold none of it
VOCAB = re.compile(
    r"d[ée]marche|cerfa|formulaire|droits?\b|cong[ée]|arr[êe]t|accident|d[ée]mission|rupture|licenci|ch[ôo]mage|"
    r"carte|passeport|permis|titre\s+de\s+s[ée]jour|naturalis|casier|acte|livret|d[ée]clar|imp[ôo]t|pacs|mari|divorc|"
    r"\bapl\b|\baah\b|\brsa\b|\bcaf\b|allocation|aide|prime|logement|hlm|[ée]lector|procuration|entrepr|retraite|"
    r"r[ée]tractation|adresse|service[- ]public|administrati|mairie|pr[ée]fecture|leave|benefit|permit|passport|"
    r"licen[cs]e|record|certificate|register|vote|tax|housing|unemploy|visa|immatricul|papiers|v[ée]hicule|naissance|"
    r"b[ée]b[ée]|reconna[iî]|accouch|employeur|patron|pr[ée]avis|d[ée]part|id\s+card|identity|driving|paternity|"
    r"maternity|employer",
    re.I,
)
# writing, code, a lesson, a translation: the procedure is a subject there, never a card
WRITING = re.compile(
    r"\b(?:r[ée]dig\w*|[ée]cri(?:s|re|vez|t)\b|article|expos[ée]|dissertation|po[èe]me|chanson|histoire\s+(?:dr[ôo]le|"
    r"pour)|tradui\w*|translat\w*|draft|write|essay|r[ée]sum\w*|summari[sz]\w*|pr[ée]sentation|diapo\w*|slides?|"
    r"quiz|cours\s+sur|le[çc]on|exercice|python|javascript|html|css|sql|react|regex|code|script|fonction\s+qui|"
    r"function|api\b|cl[ée]s?\s+rsa|rsa\s+(?:key|encryption|chiffrement|2048|4096)|chiffrement|encryption|"
    r"formulaire\s+(?:de\s+contact|html|web|google|en\s+ligne\s+pour\s+mon\s+site)|contact\s+form|"
    r"(?:mail|e-mail|courriel|lettre|message)\s+(?:[àa]|pour)\s+(?:mon|ma|mes|un|une|le|la)\b)",
    re.I,
)
# not a procedure to follow: an opinion, a debate, the news, figures, history, another country's rules
NOT = re.compile(
    r"\b(?:penses?[- ]tu|que\s+penses|ton\s+avis|votre\s+avis|opinion|d[ée]bat|pour\s+ou\s+contre|bonne\s+(?:id[ée]e|"
    r"chose)|r[ée]forme\s+des\s+retraites|gr[èe]ves?|manifs?\b|manifestations?|actualit[ée]|polémique|"
    r"taux\s+de\s+ch[ôo]mage|nombre\s+de\s+(?:ch[ôo]meurs|demandeurs|b[ée]n[ée]ficiaires|mariages|pacs|divorces)|"
    r"statistiques?|[ée]volution\s+du|graphique|courbe|histoire\s+du|historique\s+du|origine\s+du|"
    r"d[ée]claration\s+(?:d'amour|des\s+droits|universelle|d'ind[ée]pendance)|droits\s+de\s+l'homme|"
    r"droits?\s+d'auteur|copyright|carte\s+(?:(?:du|de\s+la|des)\s+(?!combattant|famille|stationnement|mobilit|invalidit|r[ée]sident|s[ée]jour)|routi[èe]re|bancaire|bleue|graphique|m[èe]re|son|"
    r"cadeau|postale|de\s+visite|de\s+v[œo]ux|de\s+fid[ée]lit[ée])|carte\s+(?:de\s+)?(?:france|europe|paris)|"
    r"acte\s+(?:i|ii|iii|1|2|3|de\s+bravoure|manqu[ée])|en\s+mode\s+avion|"
    # the person's own document: « le préavis du contrat.txt », « ce contrat », « le fichier joint »
    r"\w+\.(?:txt|pdf|docx?|odt|md|xlsx?|csv|pptx?)|(?:ce|cette|du|dans\s+(?:le|ce))\s+(?:document|fichier|pdf)\b"
    r"(?!\s+(?:[àa]\s+fournir|n[ée]cessaire|demand[ée]|officiel|d'identit))|\ble\s+(?:fichier|pdf)\b|"
    r"\b(?:document|fichier)\s+(?:joint|ci-joint|attach[ée])|\bce\s+contrat|\bcontrat\s+(?:joint|ci-joint|attach[ée])|"
    r"pi[èe]ce\s+jointe)\b",
    re.I,
)
# another country's rules: not a French fiche, unless the ask says France (« je suis frontalier suisse, comment toucher
# le chômage en France ? », « je rentre d'Espagne, comment refaire ma carte d'identité française ? »)
ABROAD = re.compile(
    r"\b(?:belgique|belge|suisse|qu[ée]bec|canada|luxembourg|maroc|tunisie|alg[ée]rie|allemagne|espagne|italie|"
    r"royaume[- ]uni|angleterre|[ée]tats[- ]unis|usa|uk|us|germany|spain|italy|belgium|switzerland|"
    r"in\s+the\s+(?:us|uk|usa)|american|british)\b",
    re.I,
)
IN_FRANCE = re.compile(
    r"\b(?:en|in)\s+france\b|\bfrontali[eè]re?s?\b|\bcross[- ]border\b|\bfrench\s+(?:id|identity|passport|driving|"
    r"residence|nationality|citizen)|\b(?:carte\s+d'identit[ée]|passeport|nationalit[ée]|permis\s+de\s+conduire)\s+fran[çc]ais",
    re.I,
)


def abroad(t: str) -> bool:
    """Another country's rules (« congé paternité en Belgique »), never an ask about France from abroad."""
    return bool(ABROAD.search(t)) and not IN_FRANCE.search(t)


_LEAD = re.compile(r"^(?:(?:bonjour|bonsoir|salut|hello|hi)\b[\s,!]*|(?:dis[- ]moi|explique[- ]moi|je\s+voudrais\s+"
                   r"savoir|est[- ]ce\s+que\s+tu\s+(?:peux|sais)\s+me\s+dire|tell\s+me|can\s+you\s+tell\s+me)\s*,?\s*)+",
                   re.I)  # fmt: skip


def query_of(text: str) -> str:
    """The need, in the user's words: the greeting and « dis-moi » off, at most 80 characters (a catalogue string,
    cut on a word)."""
    t = " ".join(str(text or "").replace("’", "'").split())
    t = _LEAD.sub("", t).strip(" ,")
    if len(t) > 80:
        t = t[:81].rsplit(" ", 1)[0].rstrip(" ,;:")
    return t[:80]


def demarche(text: str, lang: str = "fr") -> Intent | None:
    t = " ".join(str(text or "").replace("’", "'").split())
    if not t or len(t) > 240 or not TOPIC.search(t) or NOT.search(t) or abroad(t) or WRITING.search(t):
        return None
    if not ASK.search(t) and len(t.split()) > 6:
        return None  # a long statement with no ask (« mon congé paternité commence lundi, on fête ça ») is a chat
    q = query_of(t)
    if len(q) < 3:
        return None
    return Intent("find_demarche", {"query": q}, keep_web=False, mode="demarche")


def veto(text: str) -> str:
    """'' or the false-trigger family that blocks a find_demarche call the model proposed."""
    t = " ".join(str(text or "").replace("’", "'").split())
    if not (VOCAB.search(t) or TOPIC.search(t)):
        return "demarche: none of the family's words"
    if WRITING.search(t):
        return "demarche false trigger (writing, code or a lesson)"
    if NOT.search(t):
        return "demarche false trigger (an opinion, figures, news or the person's own document)"
    if abroad(t):
        return "demarche false trigger (another country's rules)"
    return ""


def grounded(query: str, src: str) -> bool:
    """The model's query shares a content word with the user's words (or their context): « congé pat salarié » →
    « congé de paternité salarié du privé ». A query the user did not say (« naturalisation » when they asked about
    their paternity leave) is refused, whatever the topic of their words; an empty query rests on the topic."""
    from birds.harness.demarches_index import tokens
    from birds.harness.tools.opendata.demarches import search_words  # an English ask, read with its French words

    q, s = set(tokens(query)), set(tokens(search_words(src or "")))
    return bool(q & s) if q else bool(TOPIC.search(src or ""))
