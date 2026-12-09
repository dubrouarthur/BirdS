"""Hints for find_medicine (birds/harness/tools/opendata/medicine.py): the official reference card of a medicine sold
in France (the public medicines database: ANSM, HAS, UNCAM), asked in the user's own words. The model decides
(catalogue entry ``find_medicine``); this parser only prefills the clear asks (« fiche du médicament Spasfon »,
« le Doliprane 1000 mg est-il remboursé ? », "is Clamoxyl 1 g prescription-only?") and names the known look-alikes:

- **advice**: what to take, a dose for a person, an interaction, pregnancy, a child (« que prendre contre le mal de
  tête ? », « combien de Doliprane par jour ? », « puis-je prendre de l'ibuprofène avec de l'alcool ? »). The parser
  never starts a card on these; when the model proposes the reference card, it passes only if a medicine is named
  in the words, and the tool's text still forbids any advice. With no medicine named there is no card at all;
- the other « drogues » and « génériques »: illegal drugs, a film's credits, a generic type in code;
- animals (the database holds human medicines), the pharma market and shares, shortages as news;
- writing, code, lessons and definitions with no medicine named (« c'est quoi un générique ? »).

The name is read from the words (a capitalised name, a name with its strength, « médicament X »), never from a list
of brands: the database decides whether it exists. Pure functions, no I/O."""

from __future__ import annotations

import re

from birds.harness.intents import Intent

_DOSE = (r"\d+(?:[.,]\d+)?\s?(?:mg|µg|mcg|microgrammes?|g|ml|ui|pour\s+cent|%)"
         r"(?:\s?/\s?\d+(?:[.,]\d+)?\s?(?:mg|µg|g|ml|ui)?)?(?![\w%])")  # fmt: skip
DOSE = re.compile(_DOSE, re.I)
# words that only a medicine ask holds
STRONG = re.compile(
    r"\bm[ée]dicaments?\b|\bm[ée]docs?\b|\bsmr\b|\basmr\b|\bservice\s+m[ée]dical\s+rendu\b|"
    r"\bsubstances?\s+actives?\b|\bprincipes?\s+actifs?\b|\b(?:sur|sans)\s+ordonnance\b|\bbdpm\b|"
    r"\bbase\s+(?:de\s+donn[ée]es\s+)?publique\s+des\s+m[ée]dicaments\b|\bcodes?\s+ci[sp]\b|\bprinceps\b|"
    r"\bmedicines?\b|\bmedications?\b|\bactive\s+(?:ingredient|substance)s?\b|\bprescription[- ]only\b|"
    r"\bover[- ]the[- ]counter\b|\bneeds?\s+a\s+prescription\b|\bgeneric\s+(?:of|for|version)\b",
    re.I,
)
# words many other asks hold too: they count only next to a name that carries its strength (« Doliprane 1000 mg »)
WEAK = re.compile(
    r"\bnotice\b|\bcomposition\b|\bprix\b|\brembours\w+|\blaboratoires?\b|\btitulaire\b|\bcommercialis\w+|"
    r"\bg[ée]n[ée]riques?\b|\brupture\s+de\s+stock\b|\bp[ée]nurie\b|\bfiche\b|\bc'est\s+quoi\b|\bqu'est-ce\s+que\b|"
    r"\bfabri\w+|\bavis\s+(?:de\s+la\s+)?has\b|"
    r"\bleaflet\b|\bprice\b|\breimburs\w+|\bgeneric\b|\bmanufacturer\b|\bwhat\s+is\b|\bwho\s+makes\b",
    re.I,
)
# the family's vocabulary, wider than the cues: the veto only refuses a call whose words hold none of it
VOCAB = re.compile(
    r"m[ée]dicament|m[ée]doc|medic|notice|g[ée]n[ée]rique|generic|princeps|rembours|reimburs|ordonnance|prescri|"
    r"\bsmr\b|\basmr\b|substance|principe\s+actif|ingredient|composition|laboratoire|titulaire|commercialis|\bamm\b|"
    r"bdpm|\bci[sp]\b|comprim|g[ée]lule|sirop|sachet|suppositoire|pharmac|posologie|dosage|\bdoses?\b|rupture|"
    r"stup[ée]fiant|over[- ]the[- ]counter|\botc\b|fabri|manufactur|who\s+makes|"
    r"p[ée]nurie|pill|tablet|capsule|leaflet|\bhas\b|ansm|vaccin|antibiotique|antidouleur|painkiller",
    re.I,
)
# « c'est quoi le Spasfon ? », « à quoi sert le levothyrox ? », "what is Ozempic?": a named thing asked about (a
# definite article or none: « c'est quoi un générique ? » names nothing)
_WHAT = re.compile(
    r"\b(?:c'est\s+quoi|qu'est-ce\s+que(?:\s+c'est\s+que)?|[àa]\s+quoi\s+sert|what\s+is|what's|what\s+does)\s+"
    r"(?:le\s+|la\s+|l'|du\s+|de\s+la\s+|the\s+)?(?!(?:une?|des|an?)\b)([A-Za-zÀ-ÿ][\w'À-ÿ-]{3,}(?:\s+\d{1,4})?)",
    re.I,
)
DEFINE = re.compile(r"\b(?:c'est\s+quoi|qu'est-ce\s+qu\w*|what\s+is|what's|what\s+are)\b", re.I)
# advice: what to take, how much, with what, for whom. Never a card started by the parser
ADVICE = re.compile(
    r"\bque\s+(?:dois-je\s+|puis-je\s+)?prendre\b|\bquoi\s+prendre\b|\bqu'est-ce\s+que\s+je\s+(?:peux|dois|pourrais)\s+prendre\b|"
    r"\bquel(?:le)?s?\s+(?:m[ée]dicaments?|traitements?|antidouleurs?|anti-?\w+|sirops?|rem[èe]des?|cachets?)\b[^?]{0,60}"
    r"\b(?:pour|contre|prendre|quand|si|en\s+cas)\b|"
    r"\b(?:puis-je|peut-on|est-ce\s+que\s+je\s+peux|je\s+peux|j'ai\s+le\s+droit\s+de|dois-je|faut-il|ai-je\s+le\s+droit)\b"
    r"[^?]{0,40}\b(?:prendre|donner|m[ée]langer|associer|arr[êe]ter|boire|conduire|doubler|augmenter)\b|"
    r"\bcombien\s+de\s+(?:comprim[ée]s|g[ée]lules|sachets|cuill[èe]res|gouttes|fois|mg|doses?|cachets?)\b|"
    r"\bcombien\s+(?:de\s+|d')[^?]{0,30}\bpar\s+(?:jour|prise|semaine)\b|\btoutes\s+les\s+combien\b|"
    r"\bposologies?\b|\bdosages?\b|\bdoses?\b|\binteractions?\b|\ben\s+m[êe]me\s+temps\b|\bavec\s+(?:de\s+l'|l')?alcool\b|"
    r"\bcompatibles?\b|\benceinte\b|\bgrossesse\b|\ballait\w+|\bsurdosage\b|\beffets?\s+(?:secondaires|ind[ée]sirables)\b|"
    r"\bcontre-?indications?\b|\b(?:mon|ma|mes|notre)\s+(?:enfant|b[ée]b[ée]|fils|fille|m[èe]re|p[èe]re|mari|femme)s?\b|"
    r"\bj'ai\s+(?:mal|de\s+la\s+fi[èe]vre|pris|oubli[ée]|aval[ée])\b|\bsoigner\b|\bgu[ée]rir\b|\bsoulager\b|"
    r"\bwhat\s+(?:should|can|could)\s+i\s+take\b|\bcan\s+i\s+(?:take|give|mix|combine|drink|drive|stop)\b|"
    r"\bis\s+it\s+safe\b|\bhow\s+(?:much|many|often)\b|\bside\s+effects?\b|\binteract\w*|\bpregnan\w+|\bbreastfeed\w*|"
    r"\boverdose\b|\bmy\s+(?:child|baby|son|daughter|kid|mother|father|wife|husband)\b|\bwhich\s+(?:medicine|medication|"
    r"drug|painkiller)\b",
    re.I,
)
# not a human medicine's reference card
NOT = re.compile(
    r"\b(?:cannabis|coca[ïi]ne|h[ée]ro[ïi]ne|ecstasy|mdma|lsd|drogues?|dealers?|stup[ée]fiants?\s+(?:saisis|trafic)|"
    r"trafic|drug\s+(?:dealer|trafficking|war|test)|war\s+on\s+drugs|illegal\s+drugs?|"
    r"films?|s[ée]ries?|[ée]mission|chanson|musique|cin[ée]ma|g[ée]n[ée]rique\s+de\s+(?:fin|d[ée]but)|"
    r"generic\s+(?:type|class|function|method|programming)|g[ée]n[ée]riques?\s+(?:en\s+)?(?:java|typescript|rust|c#)|"
    r"chiens?|chats?|chevaux|cheval|animal|animaux|v[ée]t[ée]rinaires?|dogs?|cats?|pets?|veterinar\w+|"
    r"pharmacies?\s+(?:de\s+garde|ouvertes?|pr[èe]s|proches?|la\s+plus\s+proche)|pharmacy\s+(?:near|open)|"
    r"actions?\s+(?:sanofi|pfizer)|cours\s+de\s+(?:l'action|bourse)|bourse|chiffre\s+d'affaires|"
    r"march[ée]\s+(?:du|des)\s+m[ée]dicaments?|industrie\s+pharmaceutique|share\s+price|stock\s+price|pharma\s+industry)\b",
    re.I,
)
WRITING = re.compile(
    r"\b(?:r[ée]dig\w*|[ée]cri(?:s|re|vez|t)\b|article|expos[ée]\s+sur|dissertation|mail|e-mail|courriel|lettre|"
    r"tradui\w*|translat\w*|draft|write|essay|r[ée]sum\w*|summari[sz]\w*|pr[ée]sentation|diapo\w*|slides?|"
    r"script|python|code\b(?!\s+ci[sp])|fonction|function|quiz|cours\s+sur|le[çc]on|exercice|po[èe]me|tableau)\b",
    re.I,
)
HOWTO = re.compile(
    r"\b(?:comment\s+(?:fonctionne|marche|agit|sont|est|lire|savoir)|pourquoi|explique\w*|d[ée]finition|d[ée]finis|"
    r"diff[ée]rence\s+entre|how\s+(?:does|do|is|are)|why|explain|difference\s+between)\b",
    re.I,
)
_FORM = (r"(?:comprim[ée]s?|g[ée]lules?|sachets?(?:-doses?)?|suppositoires?|sirop|effervescente?s?|s[ée]cables?|"
         r"pellicul[ée]e?s?|orodispersibles?|dispersibles?|poudre|solution|suspension|buvable|injectable|pommade|"
         r"cr[èe]me|gel|collyre|capsules?|lyoc|tablets?|adultes?|enfants?|nourrissons?)")  # fmt: skip
_W = r"[A-Za-zÀ-ÿ][\w'À-ÿ.-]*"
# « Doliprane 1000 mg », « amoxicilline acide clavulanique 500 mg/62,5 mg comprimé »: up to four words, the strength,
# then the form's words
_WITH_DOSE = re.compile(rf"((?:{_W}\s+){{1,4}}?){_DOSE}((?:[\s,]+{_FORM})*)", re.I)
_CAP = r"[A-ZÀ-Ý][\w'À-ÿ-]{2,}(?:\s+(?:[A-ZÀ-Ý][\w'À-ÿ.-]+|L\.?P\.?|LP|\d{1,4}))*"
# a capitalised name inside the sentence, or first when what follows is about it
_NAMED = re.compile(rf"(?<![.!?]\s)(?<=\s)(?:l'|d')?({_CAP})|^({_CAP})(?=\s*(?:[:,]|\best\b|\bis\b|\bsans\b|\bsur\b|\bdoes\b|$))")
# « le médicament spasfon », « medicine called ozempic »: the name right after the word, whatever its case
_AFTER = re.compile(
    rf"\b(?:m[ée]dicaments?|m[ée]docs?|medicines?|medications?|drug)\s+(?:appel[ée]\s+|nomm[ée]\s+|called\s+|named\s+)?"
    rf"({_W}(?:\s+\d{{1,4}})?)", re.I)  # fmt: skip
# « notice du doliprane », « principe actif du spasfon », "generic of clamoxyl": after the thing asked
_OF = re.compile(
    rf"\b(?:notice|g[ée]n[ée]riques?|princeps|composition|fiche|remboursement|prix|substances?\s+actives?|"
    rf"principes?\s+actifs?|laboratoire|titulaire|fabricant|smr|asmr|leaflet|generic|price|active\s+ingredients?|"
    rf"manufacturer)\s+(?:du\s+|de\s+la\s+|de\s+l'|des\s+|de\s+|d'|of\s+|for\s+)(?:m[ée]dicament\s+|the\s+)?"
    rf"({_W}(?:\s+\d{{1,4}})?)", re.I)  # fmt: skip
_STOP = set("""le la les l un une des du de d au aux et ou en est sont ce cet cette ces que qui quoi quel quelle quels
quelles mon ma mes ton ta tes son sa ses notre votre leur il elle on je tu nous vous y a pour contre avec sans sur sous
dans par plus moins tres bien pas ne se si comme fiche notice prix composition generique generiques princeps
remboursement rembourse remboursee laboratoire titulaire medicament medicaments medoc medicine medicines medication
drug the is are of for and or my your a an it this that what which who how does do can with without on in to from
combien comment pourquoi quand ou c'est qu'est-ce france has ansm bdpm smr asmr amm cis cip bird secu
securite sociale assurance maladie ordonnance prescription only counter over active ingredient substance principe
actif taux code liste sante film lave-linge""".split())
_CAP_STOP = {"france", "paris", "bird", "has", "ansm", "bdpm", "smr", "asmr", "amm", "cis", "cip", "secu",
             "assurance", "securite", "europe", "ema", "uncam", "cnam", "ameli", "vidal", "google"}  # fmt: skip


_CIS = re.compile(r"\bCIS\s*:?\s*(\d{8})\b", re.I)
# words of the ask itself that sit right before a name (« rupture de stock d'amoxicilline », « boîte de … »)
_LEAD = {"rupture", "stock", "penurie", "avis", "boite", "boites", "fabrique", "fabriquent", "contient", "contenant",
         "vendu", "vendue", "rembourse", "remboursee", "existe", "trouver", "about", "makes", "contains", "sells"}  # fmt: skip


def _fold(w: str) -> str:
    from birds.harness.medicines_index import fold

    return fold(w).strip("'")


def _trim(x: str) -> str:
    """The name without the small words around it (« générique du Doliprane 1000 mg » → « Doliprane 1000 mg »)."""
    words = re.sub(r",(?=\s|$)", " ", x).split()
    while words and (_fold(words[0]) in _STOP or re.fullmatch(r"(?:l'|d')", words[0], re.I)):
        words.pop(0)
    if words:  # « l'ibuprofène 400 mg », « d'amoxicilline 1 g »: the article goes
        words[0] = re.sub(r"^(?:l'|d')", "", words[0], flags=re.I)
    return " ".join(words).strip(" '-.")


def name_in(text: str) -> str:
    """The medicine these words name, or '': a name with its strength first, then « médicament X », then a
    capitalised name, then the name after « notice du… »."""
    t = " ".join(str(text or "").replace("’", "'").split())
    m = _CIS.search(t)
    if m:  # « (CIS 62944693) »: the database's own code, as the card's list writes it
        return m.group(1)
    m = _WITH_DOSE.search(t)
    if m:
        # the words right before the strength, after the last small word (« rupture de stock d'amoxicilline 1 g »)
        lead = re.sub(r"\b(?:l'|d')", " ", m.group(1), flags=re.I).split()
        cut = max((i + 1 for i, w in enumerate(lead) if _fold(w) in _STOP | _LEAD), default=0)
        x = _trim(" ".join(lead[cut:]) + " " + m.group(0)[len(m.group(1)):])
        if lead[cut:] and not DOSE.fullmatch(x) and re.search(r"[A-Za-zÀ-ÿ]{3,}", DOSE.sub("", x, count=1)):
            head = _fold(x.split()[0])
            if head not in _STOP and len(head) >= 3:
                return x
    for rx in (_AFTER, _OF):
        m = rx.search(t)
        if m:
            x = _trim(m.group(1))
            if len(x) >= 4 and _fold(x.split()[0]) not in _STOP and not re.fullmatch(_FORM, x, re.I):
                return x
    for m in _NAMED.finditer(t):
        x = (m.group(1) or m.group(2) or "").strip(" '-.")
        if x and _fold(x.split()[0]) not in _STOP | _CAP_STOP:
            return x
    m = _WHAT.search(t)
    if m:
        x = _trim(m.group(1))
        if len(x) >= 4 and _fold(x) not in _STOP | _CAP_STOP and not VOCAB.fullmatch(x) and not re.fullmatch(_FORM, x, re.I):
            return x
    return ""


def medicine(text: str, lang: str = "fr") -> Intent | None:
    t = " ".join(str(text or "").replace("’", "'").split())
    if not t or len(t) > 240 or ADVICE.search(t) or NOT.search(t) or WRITING.search(t) or HOWTO.search(t):
        return None
    strong, weak = STRONG.search(t), WEAK.search(t)
    if not (strong or weak):
        return None
    x = name_in(t)
    if not x:
        return None
    if not strong and not DOSE.search(x):
        return None  # « notice du lave-linge Bosch », « prix du Louvre »: the model decides, never the parser
    return Intent("find_medicine", {"name": x}, keep_web=False, mode="medicine")


def veto(text: str) -> str:
    """'' or the false-trigger family that blocks a find_medicine call the model proposed."""
    t = text or ""
    if not (VOCAB.search(t) or DOSE.search(t) or _WHAT.search(t) or ADVICE.search(t)):
        return "medicine: none of the family's words"
    if NOT.search(t):
        return "medicine false trigger (illegal drugs, an animal, a film's credits, code, the pharma market)"
    if WRITING.search(t):
        return "medicine false trigger (writing, code or a lesson)"
    named = bool(name_in(t))
    if ADVICE.search(t) and not named:
        return "medicine: advice with no medicine named (what to take, a dose, an interaction): never a card"
    if (HOWTO.search(t) or DEFINE.search(t)) and not named:
        return "medicine false trigger (a definition or a lesson with no medicine named)"
    return ""


def grounded(name: str, src: str) -> bool:
    """The call's name is the user's: every word of it (strength included) is in their words, case and accents aside."""
    from birds.harness.medicines_index import tokens

    want, have = tokens(name), set(tokens(src))
    return bool(want) and all(w in have for w in want)
