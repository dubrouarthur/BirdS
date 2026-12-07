"""Hints for find_recipe (birds/harness/tools/opendata/recipe.py): a recipe to cook, answered by the recipe a web page
publishes. The model decides (catalogue entry, family « recipes »); this parser only prefills the clear asks
(« recette de la blanquette de veau », « comment faire des crêpes ? », "a recipe for banana bread", "how to make
pancakes") and names the known look-alikes: the other senses of « recette » (takings and revenue: « recettes
fiscales », « les recettes de l'État », « taux de recette », « recettes et dépenses »; software acceptance: « cahier
de recette », « recette fonctionnelle »; figures of speech: « la recette du succès », "a recipe for disaster"),
writing about a recipe (an article, a mail, code), the story of a dish, and the person's own recipe pasted or
attached. Pure functions, no I/O.
"""

from __future__ import annotations

import re

from birds.harness.intents import Intent

# « recette » that is money or accounting: taxes, the State, a shop's takings, a film's box office, a budget line
MONEY = re.compile(
    r"\brecettes?\s+(?:fiscales?|publiques?|budg[ée]taires?|publicitaires?|commerciales?|nettes?|brutes?|totales?|"
    r"annuelles?|mensuelles?|journali[èe]res?|hebdomadaires?|exceptionnelles?|douani[èe]res?|p[ée]troli[èe]res?|"
    r"touristiques?|propres|pr[ée]visionnelles?|r[ée]elles|encaiss[ée]es?|d'exploitation|de\s+fonctionnement|"
    r"d'investissement|de\s+poche|de\s+tva|des\s+(?:imp[ôo]ts|finances|douanes|ventes|entr[ée]es|p[ée]ages|"
    r"privatisations|collectivit[ée]s|communes|m[ée]nages|entreprises|associations)|"
    r"de\s+(?:l'[ée]tat|l'entreprise|l'association|la\s+commune|la\s+ville|la\s+s[ée]curit[ée]\s+sociale|la\s+s[ée]cu|"
    r"billetterie|la\s+billetterie|la\s+soir[ée]e|la\s+journ[ée]e|la\s+semaine|l'ann[ée]e|la\s+vente|ventes?|"
    r"guichet|caisse|la\s+caisse|la\s+buvette|la\s+kermesse|la\s+tombola|la\s+brocante|ce\s+film|son\s+film)|"
    r"du\s+(?:budget|film|jour|mois|trimestre|concert|spectacle|match|tr[ée]sor|magasin|restaurant|bar|club|p[ée]age)|"
    r"d'un\s+(?:film|concert|spectacle|match)|au\s+box[- ]office|en\s+(?:hausse|baisse|euros|dollars|millions|"
    r"milliards)|et\s+(?:les\s+|des\s+)?d[ée]penses|ou\s+d[ée]penses?|par\s+(?:habitant|an|mois|jour))\b|"
    r"\b(?:d[ée]penses|charges)\s+et\s+(?:les\s+|des\s+)?recettes\b|"
    r"\b(?:taux|chiffres?|montants?|niveau|pr[ée]visions?|[ée]tat|total|hausse|baisse|manque|perte|titres?|ordres?|"
    r"livre|journal|compte|comptes|ligne|lignes|budget|tableau|suivi|r[ée]gie|r[ée]gisseur|garçon|gar[çc]on|"
    r"percepteur|receveur|bureau|caisse)\s+(?:de|des|en|du)\s+recettes?\b|"
    r"\b(?:faire|fait|font|fera|feront|a\s+fait|ont\s+fait|fais)\s+recette\b|\bla\s+recette\s+(?:des\s+imp[ôo]ts|"
    r"principale|municipale|locale|des\s+douanes)\b|\b(?:box[- ]office|chiffre\s+d'affaires|comptabilit[ée]|"
    r"tr[ée]sorerie|bilan\s+comptable|fiscalit[ée]|loi\s+de\s+finances|plf|pib)\b",
    re.I,
)
# software acceptance testing (« la recette » of a project) and other trades
ACCEPTANCE = re.compile(
    r"\b(?:cahiers?|phases?|plans?|pv|proc[èe]s[- ]verbal|proc[èe]s[- ]verbaux|tests?|environnements?|plateformes?|"
    r"serveurs?|campagnes?|strat[ée]gies?|[ée]quipes?|responsables?|fiches?\s+de\s+tests?|sc[ée]narios?)\s+de\s+recette\b|"
    r"\brecette\s+(?:fonctionnelle|technique|utilisateur|usine|m[ée]tier|applicative|informatique|logicielle|"
    r"provisoire|d[ée]finitive|du\s+(?:projet|logiciel|site|lot|sprint|livrable|d[ée]veloppement)|de\s+(?:l'application|"
    r"l'appli|la\s+release|la\s+version|la\s+livraison|la\s+mise\s+en\s+prod\w*))\b|\b(?:vabf|vsr|uat|"
    r"en\s+recette|mise\s+en\s+recette|passer\s+en\s+recette|livr\w+\s+en\s+recette)\b",
    re.I,
)
# figures of speech: no dish there
FIGURE = re.compile(
    r"\brecettes?\s+(?:miracles?|magiques?|secr[èe]tes?\s+(?:du|de\s+la|des)\s+(?:succ[èe]s|r[ée]ussite|bonheur)|"
    r"(?:du|de\s+la|de\s+l'|des|pour\s+(?:le|la|l'|un|une))\s*(?:succ[èe]s|bonheur|r[ée]ussite|[ée]chec|d[ée]sastre|"
    r"victoire|croissance|amour|couple|richesse|fortune|long[ée]vit[ée]|performance|productivit[ée]|innovation|"
    r"management|leadership|bien[- ]?[êe]tre|bonne\s+(?:pr[ée]sentation|r[ée]union|[ée]quipe)|champions?|gagnants?))\b|"
    r"\brecipes?\s+for\s+(?:a\s+)?(?:disaster|success|failure|happiness|trouble|chaos|growth|love|victory|greatness|"
    r"a\s+(?:good|great|happy|successful)\s+(?:life|marriage|team|meeting|career|startup|business))\b|"
    r"\b(?:tax|ad|advertising|box[- ]office)\s+(?:revenue|receipts?)\b|\bpoissons?\s+d'avril\b|\bapril\s+fool",
    re.I,
)
# writing, code, a lesson: the recipe is a subject there, never a card
WRITING = re.compile(
    r"\b(?:r[ée]dig\w*|article|expos[ée]|dissertation|po[èe]mes?|poems?|chansons?|songs?|histoire\s+(?:dr[ôo]le|pour|"
    r"courte)|blagues?|jokes?|tradui\w*|translat\w*|r[ée]sum\w*|summari[sz]\w*|pr[ée]sentation|diapo\w*|slides?|"
    r"pptx|powerpoint|docx|pdf|tableur|excel|xlsx|spreadsheet|quiz|python|javascript|html|css|sql|react|regex|"
    r"code|script|json|api|base\s+de\s+donn[ée]es|database|app(?:li(?:cation)?)?\s+(?:de|pour)|site\s+(?:de|web)|"
    r"(?:mail|e-mail|email|courriel|lettre|message|sms|post|tweet)\b|blog|newsletter|livre\s+de\s+recettes|"
    r"cookbook|menu\s+de\s+la\s+semaine|meal\s+plan|corrig\w*|reformul\w*|am[ée]lior\w*|improve|rewrite|proofread)\b",
    re.I,
)
# not a recipe to cook: the story of a dish, its nutrition, an opinion, where to eat it
NOT = re.compile(
    r"\b(?:histoire|history|origines?|origins?|d'o[uù]\s+vient|invent[ée]\w*|invented|[ée]tymologie|etymology|"
    r"calories?|kcal|nutrition\w*|glucides|prot[ée]ines|est[- ]ce\s+(?:sain|bon\s+pour)|healthy|bon\s+pour\s+la\s+sant[ée]|"
    r"meilleurs?\s+restaurants?|best\s+restaurants?|o[uù]\s+(?:manger|acheter|trouver)|where\s+(?:to\s+)?(?:eat|buy)|"
    r"prix\s+(?:du|de\s+la|des|d'une?)|price\s+of|que\s+penses|ton\s+avis|pourquoi|why)\b|"
    # the person's own recipe (pasted, attached, to adapt): never a web search for another one
    r"\b(?:ma|cette|notre|sa|leur)\s+recette\b|\bmy\s+recipe\b|\bthis\s+recipe\b|\brecette\s+(?:ci-dessous|suivante|"
    r"jointe|ci-jointe)\b|\w+\.(?:txt|pdf|docx?|odt|md|xlsx?|csv|pptx?|jpe?g|png)\b|"
    r"\b(?:ce|cette|du|dans\s+(?:le|ce))\s+(?:document|fichier|pdf|photo|image)\b",
    re.I,
)
# the asks: « recette de … », « … recipe », « comment faire / préparer / cuisiner … », « how to make / cook / bake … »
RECIPE_WORD = re.compile(r"\brecettes?\b|\brecipes?\b", re.I)
HOW = re.compile(
    r"\bcomment\s+(?:(?:bien\s+)?(?:faire|pr[ée]parer|cuisiner|r[ée]ussir|cuire|r[ée]aliser)|on\s+(?:fait|pr[ée]pare|"
    r"cuisine)|(?:est[- ]ce\s+qu'on\s+|je\s+)?(?:fait|fais|pr[ée]pare|cuisine)|se\s+(?:fait|pr[ée]pare|cuisine)|"
    r"tu\s+(?:fais|pr[ée]pares|cuisines))\b|"
    r"\bhow\s+(?:to|do\s+(?:i|you|we)|can\s+i|should\s+i)\s+(?:make|cook|bake|prepare)\b|"
    r"\b(?:je\s+(?:veux|voudrais|aimerais)|j'aimerais|j'ai\s+envie\s+de|aide[- ]moi\s+[àa])\s+(?:faire|pr[ée]parer|"
    r"cuisiner)\b|\bi\s+(?:want|would\s+like|'d\s+like)\s+to\s+(?:make|cook|bake)\b",
    re.I,
)
# a « how to make » needs a dish: everyday dishes, bakes and bases (a hint list, not a gate for the model: the
# catalogue entry lets the router decide on any dish; « comment faire un budget » has no word of it)
FOOD = re.compile(
    r"\b(?:cr[êe]pes?|galettes?|gaufres?|pancakes?|waffles?|g[âa]teaux?|cakes?|cookies?|brownies?|muffins?|"
    r"madeleines?|financiers?|macarons?|meringues?|tartes?|tartelettes?|tatin|quiches?|pizzas?|focaccia|pains?|"
    r"brioches?|baguettes?|croissants?|bread|banana\s+bread|p[âa]tes?\s+(?:[àa]|bris[ée]e|feuillet[ée]e|sabl[ée]e|"
    r"fra[iî]ches)|pasta|lasagnes?|lasagna|raviolis?|gnocchis?|carbonara|bolognaise|bolognese|pesto|risottos?|"
    r"paella|couscous|tajines?|tagines?|ratatouille|gratins?|dauphinois|blanquette|b[œo]uf\s+bourguignon|"
    r"bourguignon|pot[- ]au[- ]feu|cassoulet|choucroute|tartiflette|raclette|fondue|hachis|parmentier|"
    r"coq\s+au\s+vin|poulet|chicken|dinde|canard|magret|confit|veau|b[œo]uf|beef|porc|pork|agneau|lamb|"
    r"saumon|salmon|cabillaud|thon|tuna|moules|crevettes|shrimp|poisson|fish|soupes?|soups?|velout[ée]s?|"
    r"potages?|bouillons?|minestrone|gaspacho|salades?|salads?|vinaigrette|mayonnaise|b[ée]chamel|"
    r"sauces?|aïoli|a[iï]oli|houmous|hummus|guacamole|tzatziki|tapenade|omelettes?|omelets?|[œo]ufs?|eggs?|"
    r"frites|pur[ée]e|mashed\s+potatoes|riz|rice|curry|dahl|dal|chili|burgers?|tacos|burritos?|wraps?|sushis?|"
    r"makis?|ramen|pad\s+tha[iï]|nems?|samoussas?|falafels?|croque[- ]monsieur|sandwichs?|sandwich(?:es)?|"
    r"tiramisu|mousse|cr[èe]me\s+(?:br[ûu]l[ée]e|anglaise|p[âa]tissi[èe]re|caramel|chantilly)|flan|clafoutis|"
    r"far\s+breton|kouign|[îi]les?\s+flottantes?|profiteroles?|[ée]clairs?|choux|cr[êe]pes\s+suzette|crumbles?|"
    r"compotes?|confitures?|jam|caramel|ganache|fondant|moelleux|cheesecake|panna\s+cotta|riz\s+au\s+lait|"
    r"yaourts?|glaces?|sorbets?|ice\s+cream|smoothies?|granola|porridge|pain\s+perdu|french\s+toast|"
    r"l[ée]gumes|vegetables|lentilles|lentils|pois\s+chiches|chickpeas|haricots|beans|tofu|seitan|"
    r"cocktails?|mojito|spritz|sangria|vin\s+chaud|chocolat\s+chaud|hot\s+chocolate|limonade|lemonade|"
    r"vin\s+brul[ée])\b",
    re.I,
)
_LEAD = re.compile(
    r"^(?:(?:bonjour|bonsoir|salut|coucou|hello|hi|hey)\b[\s,!]*|(?:s'il\s+te\s+pla[iî]t|stp|svp|please)\b[\s,]*|"
    r"(?:est[- ]ce\s+que\s+)?(?:tu\s+(?:as|aurais|connais|peux\s+me\s+(?:donner|trouver))|as[- ]tu|aurais[- ]tu|"
    r"connais[- ]tu|peux[- ]tu\s+me\s+(?:donner|trouver)|pourrais[- ]tu\s+me\s+(?:donner|trouver)|"
    r"do\s+you\s+have|can\s+you\s+(?:give|find)\s+me|could\s+you\s+(?:give|find)\s+me)\b\s*|"
    r"(?:donne|trouve|cherche|propose|montre|file|envoie)[- ]moi\b\s*|(?:give|find|show|get)\s+me\b\s*|"
    r"(?:je\s+(?:cherche|veux|voudrais|aimerais)|j'aimerais|il\s+me\s+faut|i\s+(?:want|need)|i'd\s+like|"
    r"i\s+am\s+looking\s+for|i'm\s+looking\s+for)\b\s*)+",
    re.I,
)
# what follows the word « recette » before the dish: « (facile) (de la | du | d' | pour (faire) (un | des)) »
_AFTER = re.compile(
    r"^(?:(?:faciles?|rapides?|simples?|traditionnelles?|classiques?|authentiques?|maison|express|inratables?)\s+)*"
    r"(?:de\s+la\s+|de\s+l'|du\s+|des\s+|de\s+|d'|pour\s+(?:faire\s+)?(?:la\s+|le\s+|les\s+|l'|une?\s+|des\s+|du\s+)?|"
    r"for\s+(?:making\s+)?(?:an?\s+|the\s+|some\s+)?|of\s+(?:an?\s+|the\s+)?|to\s+make\s+(?:an?\s+|the\s+|some\s+)?)?",
    re.I,
)
# what stands before the dish when it comes first (« easy banana bread recipe », « une bonne … »)
_BEFORE = re.compile(
    r"^(?:(?:une?|la|le|les|des|an?|the|some|my|bonnes?|vraies?|meilleures?|petites?|simples?|faciles?|good|best|"
    r"great|simple|easy|quick|nice|id[ée]es?\s+de)\s+)+",
    re.I,
)
_ARTICLE = re.compile(
    r"^(?:bien\s+)?(?:la\s+|le\s+|les\s+|l'|une?\s+|des\s+|du\s+|de\s+la\s+|de\s+l'|an?\s+|the\s+|some\s+|"
    r"my\s+own\s+|mon\s+propre\s+|ma\s+propre\s+)",
    re.I,
)
_TAIL = re.compile(
    r"\s*(?:,?\s*(?:s'il\s+te\s+pla[iî]t|s'il\s+vous\s+pla[iî]t|stp|svp|please|merci|thanks|thank\s+you)\b.*|"
    r"\s+(?:recette|recipe)s?\s*$|[?!.…]+\s*$)",
    re.I,
)
_NUM_WORDS = {"deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10,
              "douze": 12, "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
              "twelve": 12}  # fmt: skip
_N = r"(\d{1,3}|" + "|".join(_NUM_WORDS) + r")"
SERVINGS = re.compile(
    r"\b(?:pour|for)\s+" + _N + r"(?:\s*(?:personnes?|pers\.?|convives?|parts?|portions?|people|persons?|servings?|"
    r"guests?|adultes?|adults?|enfants?|kids?)\b|\s*(?=$|[?.!,]))|\b(?:serves|serving|feeds)\s+" + _N + r"\b|"
    r"\b" + _N + r"\s+(?:personnes|convives|people|servings|guests)\b",
    re.I,
)


def _clean(text: str) -> str:
    return " ".join(str(text or "").replace("’", "'").split())


def servings_in(text: str) -> int | None:
    """« pour 6 personnes », « pour huit », "for 6 people", "serves 4": the number, 1 to 100."""
    m = SERVINGS.search(_clean(text))
    if not m:
        return None
    raw = next(g for g in m.groups() if g).lower()
    n = _NUM_WORDS.get(raw) or (int(raw) if raw.isdigit() else 0)
    return n if 1 <= n <= 100 else None


def query_of(text: str) -> str:
    """The dish, in the user's words: « donne-moi une recette facile de crêpes pour 6 personnes stp » → « crêpes »,
    « comment faire une pâte à pizza ? » → « pâte à pizza », "banana bread recipe" → "banana bread"."""
    t = _LEAD.sub("", _clean(text)).strip(" ,")
    t = " ".join(SERVINGS.sub(" ", t).split())
    t = _TAIL.sub("", t).strip(" ,")
    m = RECIPE_WORD.search(t)
    how = HOW.search(t)
    if m:
        after = _AFTER.sub("", t[m.end():].strip(" ,:")).strip(" ,:")
        t = after if len(after) >= 3 else _BEFORE.sub("", t[: m.start()].strip(" ,:"))
    elif how:
        t = _ARTICLE.sub("", t[how.end():].strip())
    else:  # « je veux faire des lasagnes », "I want to make lasagna": the lead is already off
        t = _ARTICLE.sub("", re.sub(r"^(?:to\s+)?(?:make|cook|bake|faire|pr[ée]parer|cuisiner)\s+", "", t, flags=re.I))
    t = _TAIL.sub("", t).strip(" ,:;")
    if len(t) > 80:
        t = t[:81].rsplit(" ", 1)[0].rstrip(" ,;:")
    return t


def look_alike(t: str) -> str:
    """'' or which known look-alike these words are."""
    if MONEY.search(t):
        return "recipe false trigger (takings or revenue, not a dish)"
    if ACCEPTANCE.search(t):
        return "recipe false trigger (acceptance testing)"
    if FIGURE.search(t):
        return "recipe false trigger (a figure of speech)"
    if WRITING.search(t):
        return "recipe false trigger (writing, code or a file)"
    if NOT.search(t):
        return "recipe false trigger (the story of a dish, its nutrition, or the person's own recipe)"
    return ""


def recipe(text: str, lang: str = "fr") -> Intent | None:
    t = _clean(text)
    if not t or len(t) > 200 or "\n" in str(text or "").strip():
        return None
    word = RECIPE_WORD.search(t)
    how = HOW.search(t)
    if not word and not (how and FOOD.search(t)):
        return None
    if look_alike(t):
        return None
    q = query_of(t)
    if len(q) < 3 or not re.search(r"[^\W\d_]{3}", q) or len(q.split()) > 9:
        return None
    if word and not how and not FOOD.search(t) and re.search(r"\b(?:quelle|quel|what|which)\b", q, re.I):
        return None
    args: dict = {"query": q}
    n = servings_in(t)
    if n:
        args["servings"] = n
    return Intent("find_recipe", args, keep_web=True, mode="recipe")


COOK = re.compile(r"\b(?:cuisin\w+|cook\w*|bak(?:e|ing)|mijot\w+|plat|dish|ingr[ée]dients?|ingredients?)\b", re.I)
# a « how to » that is known to be no dish: the model's call for it is refused (« comment faire un budget »)
HOWTO_NOT = re.compile(
    r"\b(?:budget|pr[ée]sentation|entretien|oral|expos[ée]|cv|lettre|site|website|web|app|argent|money|n[œo]eud|"
    r"tableau|graphique|bilan|business\s+plan|plan|mot\s+de\s+passe|password|capture|sauvegarde|backup|"
    r"d[ée]claration|virement|r[ée]clamation|demande|dossier|stage|examen|concours|permis|voyage|valise|"
    r"logo|affiche|vid[ée]o|podcast|montage|origami|bricolage|meuble|potager|compost|m[ée]nage|lessive|"
    r"sport|squat|pompes|yoga|sieste|carri[èe]re|vie|life|friends|amis)\b",
    re.I,
)


def veto(text: str) -> str:
    """'' or the false-trigger family that blocks a find_recipe call the model proposed."""
    t = _clean(text)
    how = HOW.search(t) and not HOWTO_NOT.search(t) and len(query_of(t)) >= 3  # « comment faire un kig ha farz ? »
    if not (RECIPE_WORD.search(t) or FOOD.search(t) or COOK.search(t) or how):
        return "recipe: none of the family's words"
    return look_alike(t)


def ground(args: dict, src: str) -> str:
    """'' when the dish (one content word of it at least) and the servings are in the user's words (or their
    context), else why not."""
    from birds.harness.recipes import words

    q = words(str(args.get("query") or ""))
    if not q or not q & words(src or ""):
        return "dish not in the user's words"
    n = args.get("servings")
    if n not in (None, ""):
        try:
            n = int(float(n))
        except (TypeError, ValueError):
            return "servings is not a number"
        said = {int(x) for x in re.findall(r"\b\d{1,3}\b", src or "")} | {
            v for k, v in _NUM_WORDS.items() if re.search(rf"\b{k}\b", src or "", re.I)}  # fmt: skip
        if n not in said:
            return "servings not in the user's words"
    return ""
