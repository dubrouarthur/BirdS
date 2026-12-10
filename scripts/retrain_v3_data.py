"""Training records for the families of docs/TRAINING_V2.md § 9 (the live defects of 09/12/2026) that the other
generators leave thin: asks worded without the module's own word.

A plug-in of scripts/build_tools_mix.py, like scripts/file_job_data.py: ``records(mod, seed)`` gives
{"train", "eval", "held", "stats"}. Each record is the router's exact prompt (``router.messages``) and its JSON
decision, plus the native call where the tool is served to the model. Every label passes ``mod.check`` (arguments
valid, grounded in the user's words, not vetoed by the harness); a phrase of a bench never reaches train; whole
templates are held out for the eval split.

Families (the table of § 9):

- ``recipe``: a dish to cook, without the word « recette », dishes the parser's list does not hold;
- ``demarche``: a situation of everyday life, the need kept in the person's words;
- ``energy``: a heavy use to place in time, the grid never named;
- ``places``: a bare need (« il me faut un kebab »), no town;
- ``fuel``, ``school``: the two newest cards, asked sideways;
- ``team``: a deliverable with figures and sources is a team task (« on », where the crew's own rules say so);
- ``draw_edit``: a reply that changes the drawing just shown: the reply itself is the subject, never the example
  of the prompt;
- ``canvas_add``: « ajoute une courbe de … » with a document open: an edit of the document, no module beside it;
- ``doc_image``: a document asked with an image to insert: the subject is the topic, never the image.

Phrasings written by the teacher (scripts/teacher_phrasings.py, Apache-2.0 models only) are read from
``docs/data/retrain_v3/phrasings.jsonl`` and pass the same checks; they keep the template id of their family so a
held-out template stays held out.
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

from birds.harness import router as R

ROOT = Path(__file__).resolve().parents[1]
PHRASINGS = ROOT / "docs" / "data" / "retrain_v3" / "phrasings.jsonl"

# ------------------------------------------------------------------ recipes: no « recette », lesser-known dishes
RC_DISHES_FR = [  # (dish as the query, with its article, partitive « de … »)
    ("bœuf bourguignon", "un bœuf bourguignon"), ("pot-au-feu", "un pot-au-feu"), ("cassoulet", "un cassoulet"),
    ("garbure", "une garbure"), ("ficelle picarde", "une ficelle picarde"), ("pissaladière", "une pissaladière"),
    ("tian de légumes", "un tian de légumes"), ("gâteau basque", "un gâteau basque"), ("kouign-amann", "un kouign-amann"),
    ("flammekueche", "une flammekueche"), ("baeckeoffe", "un baeckeoffe"), ("poulet yassa", "un poulet yassa"),
    ("rougail saucisse", "un rougail saucisse"), ("carbonade flamande", "une carbonade flamande"),
    ("tourte lorraine", "une tourte lorraine"), ("pâté aux pommes de terre", "un pâté aux pommes de terre"),
    ("truffade", "une truffade"), ("brandade de morue", "une brandade de morue"), ("panisses", "des panisses"),
    ("mafé", "un mafé"), ("bo bun", "un bo bun"), ("dahl de lentilles", "un dahl de lentilles"),
    ("chakchouka", "une chakchouka"), ("tajine de poulet aux olives", "un tajine de poulet aux olives"),
    ("pastilla", "une pastilla"), ("okonomiyaki", "un okonomiyaki"), ("canelés", "des canelés"),
    ("tarte tatin", "une tarte tatin"), ("île flottante", "une île flottante"), ("pâte à choux", "une pâte à choux"),
]  # fmt: skip
RC_TPL_FR = [  # (template id, phrasing, servings)
    ("r3rc1", "comment faire {a} ?", 0), ("r3rc2", "tu sais faire {a} ?", 0),
    ("r3rc3", "{d} : il faut quoi comme ingrédients et ça cuit combien de temps ?", 0),
    ("r3rc4", "j'ai envie de faire {a} dimanche, tu me guides ?", 0),
    ("r3rc5", "je reçois huit personnes samedi, je voudrais leur faire {a}", 8),
    ("r3rc6", "{d}, ça se prépare comment ?", 0), ("r3rc7", "explique-moi comment réussir {a}", 0),
    ("r3rc8", "on est quatre ce soir, je tente {a} : je commence par quoi ?", 4),
    ("r3rc9", "jamais fait {a} de ma vie, tu m'aides ?", 0), ("r3rc10", "les étapes pour cuisiner {a}", 0),
]  # fmt: skip
RC_DISHES_EN = ["ratatouille", "beef bourguignon", "pad thai", "chicken tikka masala", "banana bread", "ramen",
                "lamb tagine", "eggs benedict", "clam chowder", "cornbread", "pavlova", "falafel", "paella",
                "sticky toffee pudding", "minestrone", "bibimbap"]  # fmt: skip
RC_TPL_EN = [("r3rce1", "how do I cook {d}?", 0), ("r3rce2", "what goes into {d}, and how long does it take?", 0),
             ("r3rce3", "never made {d} before, can you walk me through it?", 0),
             ("r3rce4", "six friends are coming over on Friday and I'd love to make {d}", 6),
             ("r3rce5", "walk me through making {d} from scratch", 0)]  # fmt: skip
RC_NEG = [  # (template id, lang, text): « comment faire » that is no dish, a restaurant, a chat about food
    ("r3rcn1", "fr", "comment faire un bon CV ?"), ("r3rcn1", "fr", "comment faire une capture d'écran sur Mac ?"),
    ("r3rcn1", "fr", "comment réussir un entretien d'embauche ?"),
    ("r3rcn2", "fr", "le cassoulet, ça vient de Toulouse ou de Castelnaudary ?"),
    ("r3rcn2", "fr", "c'est quoi la différence entre une tarte tatin et une tarte aux pommes ?"),
    ("r3rcn3", "fr", "j'ai raté mon bœuf bourguignon hier, tant pis"),
    ("r3rcn3", "fr", "on a mangé une super truffade en Auvergne cet été"),
    ("r3rcne1", "en", "how do I make a good first impression?"),
    ("r3rcne1", "en", "is ramen Japanese or Chinese originally?"),
]  # fmt: skip

# ------------------------------------------------------------------ demarches: life situations
DM_LIFE_FR = [  # (template id, text, query: words of the text, the need shortened)
    ("r3dm1", "ma compagne accouche en juin, j'ai droit à combien de jours de congé ?", "jours de congé accouche"),
    ("r3dm1", "on attend un bébé pour l'automne, je peux m'arrêter combien de jours en tant que père ?", "jours père bébé"),
    ("r3dm2", "j'ai perdu mon portefeuille avec ma carte d'identité et mon permis, je fais quoi ?", "perdu carte d'identité permis"),
    ("r3dm2", "on m'a volé mon passeport en vacances, je dois faire quoi en rentrant ?", "volé passeport"),
    ("r3dm3", "mon père vient de mourir, par quoi je commence pour les papiers ?", "père mourir papiers"),
    ("r3dm3", "ma mère est décédée hier à l'hôpital, il faut prévenir qui ?", "mère décédée prévenir"),
    ("r3dm4", "on déménage à Lyon le mois prochain, il faut prévenir qui ?", "déménage prévenir"),
    ("r3dm4", "je quitte mon appartement fin mars, combien de temps avant je dois prévenir mon propriétaire ?", "quitte appartement prévenir propriétaire"),
    ("r3dm5", "mon propriétaire ne me rend pas ma caution depuis trois mois, j'ai quel recours ?", "propriétaire caution recours"),
    ("r3dm5", "mon patron ne m'a pas payé mes heures supplémentaires, j'ai quel recours ?", "heures supplémentaires recours"),
    ("r3dm6", "je me marie en septembre, il faut quels papiers pour la mairie ?", "marie papiers mairie"),
    ("r3dm6", "on veut se pacser avant l'été, il faut quels papiers ?", "pacser papiers"),
    ("r3dm7", "mon fils a 16 ans, il doit se faire recenser où ?", "recenser 16 ans"),
    ("r3dm7", "ma fille aura 18 ans en mai, elle doit s'inscrire où pour voter ?", "inscrire voter"),
    ("r3dm8", "je viens d'être licencié, je dois m'inscrire où pour toucher quelque chose ?", "licencié inscrire"),
    ("r3dm8", "mon CDD se termine vendredi, je dois m'inscrire où pour le chômage ?", "CDD inscrire chômage"),
    ("r3dm9", "ma voisine fait des travaux sans autorisation, je peux faire quoi ?", "voisine travaux sans autorisation"),
    ("r3dm9", "mon voisin fait du bruit toutes les nuits, je peux faire quoi ?", "voisin bruit"),
    ("r3dm10", "j'ai acheté une voiture d'occasion hier, je dois faire quoi pour la carte grise ?", "voiture d'occasion carte grise"),
    ("r3dm10", "je vends ma voiture à un particulier, je dois faire quoi comme papiers ?", "vends voiture papiers"),
    ("r3dm11", "je garde mon père malade à la maison, est-ce que je peux m'arrêter de travailler quelques mois ?", "père malade arrêter de travailler"),
    ("r3dm11", "mon enfant est hospitalisé, est-ce que je peux m'absenter du travail ?", "enfant hospitalisé absenter du travail"),
    ("r3dm12", "je pars vivre en Espagne en janvier, qu'est-ce que je dois signaler aux impôts ?", "vivre en Espagne impôts"),
    ("r3dm12", "j'ai hérité d'une maison de ma tante, qu'est-ce que je dois déclarer ?", "hérité maison déclarer"),
]  # fmt: skip
DM_LIFE_EN = [
    ("r3dme1", "my wife is due in April, how many days off am I entitled to in France?", "days off wife due"),
    ("r3dme1", "I lost my wallet with my French ID card in it, what do I do?", "lost ID card"),
    ("r3dme2", "we're moving to Lyon next month, who do we have to notify?", "moving notify"),
    ("r3dme2", "my landlord in Paris won't give my deposit back, what are my options?", "landlord deposit"),
]  # fmt: skip
DM_NEG = [
    ("r3dmn1", "fr", "ma femme accouche en mars, des idées de prénoms bretons ?"),
    ("r3dmn1", "fr", "on déménage à Lyon le mois prochain, tu connais des quartiers sympas ?"),
    ("r3dmn2", "fr", "mon voisin fait du bruit, écris-lui un mot gentil à glisser sous sa porte"),
    ("r3dmn2", "fr", "je me marie en septembre, aide-moi à écrire mon discours"),
    ("r3dmne1", "en", "we're moving to Lyon next month, any tips for packing?"),
]  # fmt: skip

# ------------------------------------------------------------------ energy: a heavy use to place in time
EN_USES_FR = ["une grosse lessive", "le sèche-linge", "trois machines de linge", "un rendu 3D de plusieurs heures",
              "un gros calcul", "une sauvegarde complète du serveur", "le four à pyrolyse", "la recharge de la voiture",
              "un entraînement de réseau de neurones", "le chauffe-eau", "une compilation de deux heures"]  # fmt: skip
EN_TPL_FR = [  # (template id, phrasing, when)
    ("r3en1", "j'ai {u} à lancer, je le fais maintenant ou j'attends cette nuit ?", "tonight"),
    ("r3en2", "{u} : c'est le bon moment là, côté carbone ?", "next"),
    ("r3en3", "pour polluer le moins possible, je lance {u} à quelle heure demain ?", "tomorrow"),
    ("r3en4", "je voudrais caler {u} sur les heures les moins carbonées aujourd'hui", "today"),
    ("r3en5", "là tout de suite, le courant vient surtout du nucléaire ou du gaz ?", "next"),
    ("r3en6", "vaut mieux lancer {u} ce soir ou attendre demain pour le climat ?", "tonight"),
    ("r3en7", "c'est quand le moment le plus propre pour faire tourner {u} demain ?", "tomorrow"),
]  # fmt: skip
EN_USES_EN = ["a big laundry load", "the dryer", "a long 3D render", "a model training run", "the dishwasher",
              "a full server backup", "my EV charge"]  # fmt: skip
EN_TPL_EN = [("r3ene1", "I have {u} to run, should I start now or wait until tonight for cleaner power?", "tonight"),
             ("r3ene2", "what's the lowest-carbon hour to run {u} tomorrow?", "tomorrow"),
             ("r3ene3", "is right now a clean moment on the French grid to start {u}?", "next")]  # fmt: skip
EN_NEG = [("r3enn1", "fr", "j'ai une grosse lessive à lancer, quel programme pour des draps ?"),
          ("r3enn1", "fr", "j'ai un gros calcul à lancer, numpy ou pandas ?"),
          ("r3enn2", "fr", "mon sèche-linge consomme combien de kWh par cycle ?"),
          ("r3enne1", "en", "I have a model training run to launch, which learning rate should I pick?")]  # fmt: skip

# ------------------------------------------------------------------ places: a bare need, no town
PL_FOOD_FR = [("un kebab", "kebab"), ("des sushis", "sushi"), ("un burger", "burger"), ("une crêpe", "crêpe"),
              ("un couscous", "couscous"), ("des tacos", "tacos"), ("une glace", "glace"), ("un bo bun", "bo bun"),
              ("un café", "café"), ("un bon ramen", "ramen")]  # fmt: skip
PL_TPL_FOOD = [("r3pl1", "il me faut {a}"), ("r3pl2", "je mangerais bien {a} là"), ("r3pl3", "grosse envie de {w} ce midi"),
               ("r3pl4", "où est-ce que je peux manger {a} près d'ici ?"), ("r3pl5", "{a}, vite, j'ai faim")]  # fmt: skip
PL_NEED_FR = [("une pharmacie de garde", "pharmacie de garde"), ("un distributeur de billets", "distributeur de billets"),
              ("un serrurier", "serrurier"), ("un garage", "garage"), ("un vétérinaire", "vétérinaire"),
              ("une laverie", "laverie"), ("un dentiste", "dentiste"), ("un cordonnier", "cordonnier"),
              ("une boulangerie ouverte", "boulangerie"), ("un fleuriste", "fleuriste")]  # fmt: skip
PL_TPL_NEED = [("r3pl6", "il me faut {a}, là, maintenant"), ("r3pl7", "y a {a} dans le coin ?"),
               ("r3pl8", "je cherche {a} pas trop loin"), ("r3pl9", "urgent : {a}")]  # fmt: skip
PL_EN = [("r3ple1", "I need a pharmacy, now", "pharmacy"), ("r3ple1", "I need a locksmith, now", "locksmith"),
         ("r3ple2", "I could really go for a burger", "burger"), ("r3ple2", "I could really go for some sushi", "sushi"),
         ("r3ple3", "is there a laundromat around here?", "laundromat"), ("r3ple3", "is there a cash machine around here?", "cash machine")]  # fmt: skip
PL_NEG = [("r3pln1", "fr", "il me faut une idée de cadeau pour ma sœur"), ("r3pln1", "fr", "il me faut un titre pour mon mémoire"),
          ("r3pln2", "fr", "un kebab, c'est combien de calories ?"), ("r3pln2", "fr", "les sushis, c'est japonais depuis quand ?"),
          ("r3plne1", "en", "I need a name for my cat")]  # fmt: skip

# ------------------------------------------------------------------ fuel and schools, asked sideways
FU_TPL = [  # (template id, phrasing, fuel key or "")
    ("r3fu1", "je dois faire le plein à {t}, où c'est le moins cher ?", ""),
    ("r3fu2", "mon réservoir est presque vide, une station pas chère à {t} ?", ""),
    ("r3fu3", "je roule au gazole, où faire le plein sans me ruiner à {t} ?", "gazole"),
    ("r3fu4", "on passe par {t} demain, où mettre de l'essence pas trop cher ?", ""),
    ("r3fu5", "le litre de SP98 est à combien à {t} en ce moment ?", "sp98"),
    ("r3fu6", "ça coûte combien le E85 à {t} ces jours-ci ?", "e85"),
]  # fmt: skip
FU_EN = [("r3fue1", "I need to fill up in {t}, where's cheapest?", ""),
         ("r3fue2", "how much is a litre of diesel in {t} right now?", "gazole")]  # fmt: skip
SC_TPL = [  # (template id, phrasing, kind)
    ("r3sc1", "on emménage à {t} cet été, il y a quoi comme collèges ?", "college"),
    ("r3sc2", "ma fille entre au lycée en septembre, il y a lesquels à {t} ?", "lycee"),
    ("r3sc3", "je cherche une école maternelle pour mon fils à {t}", "maternelle"),
    ("r3sc4", "pour inscrire mon enfant en CP à {t}, il y a quelles écoles élémentaires ?", "elementaire"),
    ("r3sc5", "on hésite à s'installer à {t} : il y a des lycées sur place ?", "lycee"),
    ("r3sc6", "{t}, c'est bien pourvu en collèges ?", "college"),
]  # fmt: skip
SC_EN = [("r3sce1", "we're moving to {t} this summer, what middle schools are there?", "college"),
         ("r3sce2", "my daughter starts high school in September, which ones are there in {t}?", "lycee")]  # fmt: skip

# ------------------------------------------------------------------ team: figures and sources asked
TEAM_TOPICS = ["le marché du vélo électrique en France", "la consommation d'eau des data centers", "le télétravail en Europe",
               "l'emploi des seniors en France", "le marché de la seconde main", "les déserts médicaux",
               "la production de lithium en Europe", "le fret ferroviaire en France", "le coût du logement étudiant",
               "l'apprentissage en France depuis 2018", "la filière hydrogène en France", "le marché du bio"]  # fmt: skip
TEAM_TPL = [  # (template id, phrasing, office kind)
    ("r3tm1", "Prépare une présentation de {n} slides sur {s} avec des chiffres récents et leurs sources", "slides"),
    ("r3tm2", "fais un rapport sourcé sur {s}, avec les chiffres clés", "document"),
    ("r3tm3", "j'ai besoin d'une note de synthèse sur {s} : données chiffrées et sources citées", "document"),
    ("r3tm4", "monte un deck de {n} diapos sur {s}, chiffres à l'appui, sources en bas de chaque diapo", "slides"),
    ("r3tm5", "rédige une étude sur {s} avec des statistiques à jour et les références", "document"),
    ("r3tm6", "présentation de {n} slides sur {s}, avec des chiffres", "slides"),
]  # fmt: skip
TEAM_EN = [("r3tme1", "Prepare a {n}-slide deck on {s} with recent figures and their sources", "slides"),
           ("r3tme2", "write a sourced report on {s} with the key figures", "document")]  # fmt: skip
TEAM_TOPICS_EN = ["the e-bike market in Europe", "data centre water use", "remote work in Europe",
                  "lithium production in Europe", "the second-hand clothing market"]  # fmt: skip

# ------------------------------------------------------------------ a reply that changes the drawing just shown
DRAW_BEFORE = [("fr", "dessine-moi un chat"), ("fr", "dessine une maison au bord d'un lac"), ("fr", "dessine un renard dans la forêt"),
               ("fr", "fais un dessin de bateau"), ("fr", "dessine-moi un hibou la nuit"), ("fr", "dessine un vélo rouge"),
               ("en", "draw me a dog"), ("en", "draw a house by a lake"), ("en", "sketch a fox in the forest"),
               ("en", "draw a red bike")]  # fmt: skip
DRAW_REPLIES = {  # (template id, reply): never those of scripts/bench_draw.py DRAW_EDIT
    "fr": [("r3dr1", "ajoute une lune"), ("r3dr1", "ajoute des fleurs devant"), ("r3dr1", "ajoute un oiseau dans le ciel"),
           ("r3dr2", "plus petit"), ("r3dr2", "un peu plus gros"), ("r3dr3", "mets-le en vert"), ("r3dr3", "en jaune plutôt"),
           ("r3dr4", "enlève le soleil"), ("r3dr4", "retire l'arbre"), ("r3dr5", "mets de la neige"),
           ("r3dr5", "passe-le en automne"), ("r3dr6", "déplace le soleil à droite"), ("r3dr6", "mets l'arbre de l'autre côté"),
           ("r3dr7", "avec un arc-en-ciel en plus"), ("r3dr7", "rajoute deux nuages")],
    "en": [("r3dre1", "add a moon"), ("r3dre1", "add some flowers in front"), ("r3dre2", "a bit smaller"),
           ("r3dre3", "make it purple"), ("r3dre4", "remove the sun"), ("r3dre5", "make it snow"),
           ("r3dre6", "move the tree to the right"), ("r3dre7", "add two clouds")],
}  # fmt: skip
DRAW_UNRELATED = [("r3drn1", "fr", "merci, il est très beau !"), ("r3drn1", "fr", "super, mon fils adore"),
                  ("r3drn2", "fr", "tu sais faire des origamis aussi ?"), ("r3drne1", "en", "thanks, that's lovely")]  # fmt: skip

# ------------------------------------------------------------------ an addition to the open document
CV_DATA_FR = ["du cours de l'ether", "de l'évolution du CAC 40", "de l'inflation en France depuis 2020", "du prix du gazole",
              "de la population de Lyon", "du cours de l'or sur un an", "des températures à Paris cette semaine",
              "de l'action Airbus", "du taux de chômage en Espagne", "du prix de l'électricité"]  # fmt: skip
CV_ADD_FR = [  # (template id, phrasing): the kind is a document or a deck
    ("r3cv1", "insere une courbe {d} dans ce document"), ("r3cv2", "ajoute un graphique {d} à la fin"),
    ("r3cv3", "mets une courbe {d} dans la partie 2"), ("r3cv4", "rajoute un tableau {d} dans le document"),
    ("r3cv5", "il manque un graphique {d}, ajoute-le"), ("r3cv6", "intègre une courbe {d} à la présentation"),
    ("r3cv7", "tu peux glisser un graphique {d} après l'introduction ?"),
]  # fmt: skip
CV_DATA_EN = ["of the ether price", "of French inflation since 2020", "of Airbus shares", "of the gold price over a year",
              "of unemployment in Spain"]  # fmt: skip
CV_ADD_EN = [("r3cve1", "insert a chart {d} into this document"), ("r3cve2", "add a graph {d} at the end"),
             ("r3cve3", "there's no chart {d} yet, add one")]  # fmt: skip
CV_NONE_FR = [  # with the document open, a request a module answers in the chat: the document is not touched
    ("r3cvn1", "au fait, il vaut combien l'ether aujourd'hui ?"), ("r3cvn1", "au fait, il fait quel temps à Lyon demain ?"),
    ("r3cvn2", "et sinon, 250 dollars ça fait combien en euros ?"),
]  # fmt: skip

# ------------------------------------------------------------------ a document asked with an image to insert
IMG_TOPICS = [("la biodiversité en ville", "biodiversité en ville"), ("le recyclage du verre", "recyclage du verre"),
              ("l'histoire du vélo", "histoire du vélo"), ("les énergies marines", "énergies marines"),
              ("la permaculture", "permaculture"), ("le sommeil des adolescents", "sommeil des adolescents"),
              ("l'apiculture urbaine", "apiculture urbaine"), ("la sécurité routière à vélo", "sécurité routière à vélo")]  # fmt: skip
IMG_TPL = [  # (template id, phrasing, kind)
    ("r3im1", "fais un document sur {s} et insères-y l'image", "document"),
    ("r3im2", "rédige une note sur {s}, avec cette image en illustration", "document"),
    ("r3im3", "prépare une présentation sur {s} et mets la photo jointe sur la première diapo", "slides"),
    ("r3im4", "crée un document sur {s} en y mettant l'image que je t'envoie", "document"),
    ("r3im5", "un exposé sur {s}, et tu places mon image en couverture", "slides"),
]  # fmt: skip
IMG_EN = [("r3ime1", "write a document about {s} and insert the image in it", "document"),
          ("r3ime2", "make a deck about {s} with the attached photo on the first slide", "slides")]  # fmt: skip
IMG_TOPICS_EN = [("urban biodiversity", "urban biodiversity"), ("glass recycling", "glass recycling"),
                 ("the history of the bicycle", "history of the bicycle"), ("urban beekeeping", "urban beekeeping")]  # fmt: skip

FAMILIES = ("recipe", "demarche", "energy", "places", "fuel", "school", "team", "draw_edit", "canvas_add", "doc_image")


def _bench_folds() -> set[str]:
    """Every phrase of the evaluation sets, folded: none of them is taught."""
    import bench_canvas_followups as BC
    import bench_doc_followups as BD
    import bench_draw as DR
    import router_data as D

    out = {R.fold(it["text"]) for it in D.items()}
    out |= {R.fold(t[0]) for t in BC.FOLLOWUPS + BC.MODEL_ONLY} | {R.fold(t) for t, _ in BC.REPLAY}
    out |= {R.fold(c[0]) for c in BD.CASES}
    out |= {R.fold(q) for q, _, _ in DR.DRAW_EDIT}
    try:
        import trigger_bench as TB

        for name in dir(TB):  # every list of phrases of the trigger bench
            v = getattr(TB, name)
            if name.isupper() and isinstance(v, (list, tuple, set)):
                for x in v:
                    q = x if isinstance(x, str) else x[0] if isinstance(x, (list, tuple)) and x and isinstance(x[0], str) else None
                    if q:
                        out.add(R.fold(q))
    except Exception:  # pragma: no cover - the bench sits next to this script
        pass
    return out


def _items(mod, rng):
    """(family, template id, lang, text, history, label) for the router families (no open deliverable)."""
    L, M = mod._lab, mod._m
    for d, a in RC_DISHES_FR:
        for tid, tpl, n in rng.sample(RC_TPL_FR, 4):
            m = M("find_recipe", query=d, **({"servings": n} if n else {}))
            yield "recipe", tid, "fr", tpl.format(d=d, a=a), None, L([m], native=m)
    for d in RC_DISHES_EN:
        for tid, tpl, n in rng.sample(RC_TPL_EN, 2):
            m = M("find_recipe", query=d, **({"servings": n} if n else {}))
            yield "recipe", tid, "en", tpl.format(d=d), None, L([m], native=m)
    for tid, lang, text in RC_NEG:
        yield "recipe", tid, lang, text, None, L([])
    for tid, text, query in DM_LIFE_FR:
        m = M("find_demarche", query=query)
        yield "demarche", tid, "fr", text, None, L([m], native=m)
    for tid, text, query in DM_LIFE_EN:
        m = M("find_demarche", query=query)
        yield "demarche", tid, "en", text, None, L([m], native=m)
    for tid, lang, text in DM_NEG:
        yield "demarche", tid, lang, text, None, L([])
    for u in EN_USES_FR:
        for tid, tpl, when in rng.sample(EN_TPL_FR, 4):
            m = M("energy_now", when=when)
            yield "energy", tid, "fr", tpl.format(u=u), None, L([m], native=m)
    for u in EN_USES_EN:
        for tid, tpl, when in EN_TPL_EN:
            m = M("energy_now", when=when)
            yield "energy", tid, "en", tpl.format(u=u), None, L([m], native=m)
    for tid, lang, text in EN_NEG:
        yield "energy", tid, lang, text, None, L([])
    for a, key in PL_FOOD_FR:
        for tid, tpl in rng.sample(PL_TPL_FOOD, 3):
            w = a.split(" ", 1)[1]
            yield "places", tid, "fr", tpl.format(a=a, w=w), None, L([M("find_places", query=key)])
    for a, key in PL_NEED_FR:
        for tid, tpl in rng.sample(PL_TPL_NEED, 3):
            yield "places", tid, "fr", tpl.format(a=a), None, L([M("find_places", query=key)])
    for tid, text, key in PL_EN:
        yield "places", tid, "en", text, None, L([M("find_places", query=key)])
    for tid, lang, text in PL_NEG:
        yield "places", tid, lang, text, None, L([])
    towns = list(mod.TOWNS_FR)
    for t in towns:
        tid, tpl, fuel = rng.choice(FU_TPL)
        m = M("fuel_prices", place=t, **({"fuel": fuel} if fuel else {}))
        yield "fuel", tid, "fr", tpl.format(t=t), None, L([m], native=m)
        tid, tpl, kind = rng.choice(SC_TPL)
        m = M("find_school", place=t, kind=kind)
        yield "school", tid, "fr", tpl.format(t=t), None, L([m], native=m)
        if rng.random() < 0.3:
            tid, tpl, fuel = rng.choice(FU_EN)
            m = M("fuel_prices", place=t, **({"fuel": fuel} if fuel else {}))
            yield "fuel", tid, "en", tpl.format(t=t), None, L([m], native=m)
            tid, tpl, kind = rng.choice(SC_EN)
            m = M("find_school", place=t, kind=kind)
            yield "school", tid, "en", tpl.format(t=t), None, L([m], native=m)
    from birds.harness import crew

    for lang, topics, tpls in (("fr", TEAM_TOPICS, TEAM_TPL), ("en", TEAM_TOPICS_EN, TEAM_EN)):
        for s in topics:
            for tid, tpl, kind in tpls:
                text = tpl.format(s=s, n=rng.choice([5, 6, 8, 10]))
                # « on » only where the crew's own rules start the team on these words (the bench's oracle)
                if crew.decide(text, mode="auto", lang=lang).recipe:
                    yield "team", tid, lang, text, None, L([M("office", kind=kind)], agent="on", web=True)
    for lang, before in DRAW_BEFORE:
        from birds.harness.draw_intents import subject_of

        hist = [{"role": "user", "content": before},
                {"role": "assistant", "content": f"Voilà.\n\n[Mémo de ce tour — outils : draw_scene « {subject_of(before)} »]"}]  # fmt: skip
        for tid, reply in DRAW_REPLIES[lang]:
            yield "draw_edit", tid, lang, reply, hist, L([M("draw_scene", subject=reply, edit="change")])
        for tid, l2, reply in DRAW_UNRELATED:
            if l2 == lang:
                yield "draw_edit", tid, lang, reply, hist, L([])
    for lang, topics, tpls in (("fr", IMG_TOPICS, IMG_TPL), ("en", IMG_TOPICS_EN, IMG_EN)):
        for s, subject in topics:
            for tid, tpl, kind in tpls:
                yield ("doc_image", tid, lang, tpl.format(s=s), None,
                       L([M("office", kind=kind, subject=subject, research="topic")], web=True))  # fmt: skip


def _canvas(mod, rng, banned: set[str], held: set[str]) -> dict:
    """Router records with a document or a deck open: an addition of data is an edit of it, no module beside."""
    from birds.canvas import intents as CI

    out = {"train": [], "eval": []}
    seen: set[tuple] = set()

    def add(tid, lang, text, kind, canvas):
        for v in (text, mod._no_accents(text).lower()):
            k = (R.fold(v), kind)
            if k in seen or k[0] in banned:
                continue
            seen.add(k)
            hints = R.regex_decision(v, lang=lang, now=mod.NOW)
            hints.canvas = "edit" if CI.edit_ask(v, kind, shown=True) else "none"
            if canvas == "none" and not hints.modules:
                continue  # a « none » is taught only where a module answers in the chat
            if rng.random() < 0.3:
                hints = None
            msgs = R.messages(v, hints=hints, lang=lang, artifact=mod._cv_artifact(kind, lang, rng))
            if canvas == "edit":
                label = {"modules": [], "agent": "off", "needs_web": False, "canvas": "edit"}
            else:
                base = R.regex_decision(v, lang=lang, now=mod.NOW)
                label = {"modules": [{"tool": c.tool, "args": c.args} for c in base.modules], "agent": "off",
                         "needs_web": False, "canvas": "none"}  # fmt: skip
            msgs.append({"role": "assistant", "content": json.dumps(label, ensure_ascii=False, separators=(",", ":"))})
            split = "eval" if tid in held else "train"
            out[split].append({"id": f"{mod.SOURCE}-{split}-r3cv{len(out[split]):06d}", "source": mod.SOURCE,
                               "license": mod.LICENSE, "lang": lang, "task": "router", "thinking": False,
                               "messages": msgs, "template": tid, "family": "canvas_add"})  # fmt: skip

    for d in CV_DATA_FR:
        for tid, tpl in rng.sample(CV_ADD_FR, 4):
            kind = "deck" if "présentation" in tpl else rng.choice(["doc", "doc", "deck"])
            add(tid, "fr", tpl.format(d=d).replace("ce document", "ce document" if kind == "doc" else "cette présentation")
                .replace("le document", "le document" if kind == "doc" else "la présentation"), kind, "edit")  # fmt: skip
    for d in CV_DATA_EN:
        for tid, tpl in CV_ADD_EN:
            add(tid, "en", tpl.format(d=d), "doc", "edit")
    for tid, text in CV_NONE_FR:
        for kind in ("doc", "deck"):
            add(tid, "fr", text, kind, "none")
    return out


def _check_follow(mod, text, history, label, lang) -> bool:
    """``mod.check`` for a reply to the previous turn: the veto reads the turn's memo, as the router does live."""
    ctx = R.previous_summary(history)
    for m in label["modules"]:
        args, _why = mod.catalog.check_args(m["tool"], m["args"])
        if args is None:
            return False
        call = R.Call(m["tool"], args)
        if R.ground(call, text, ctx, lang) or R.veto_reason(call, text, lang=lang, context=ctx):
            return False
    return True


def phrasings() -> list[dict]:
    """The teacher's validated phrasings: {"family", "template", "lang", "text", "label"} per line."""
    if not PHRASINGS.is_file():
        return []
    return [json.loads(line) for line in PHRASINGS.read_text(encoding="utf-8").splitlines() if line.strip()]


def template_ids() -> list[str]:
    ids: set[str] = set()
    for group in (RC_TPL_FR, RC_TPL_EN, RC_NEG, DM_LIFE_FR, DM_LIFE_EN, DM_NEG, EN_TPL_FR, EN_TPL_EN, EN_NEG, PL_TPL_FOOD,
                  PL_TPL_NEED, PL_EN, PL_NEG, FU_TPL, FU_EN, SC_TPL, SC_EN, TEAM_TPL, TEAM_EN, DRAW_UNRELATED, CV_ADD_FR,
                  CV_ADD_EN, CV_NONE_FR, IMG_TPL, IMG_EN, *DRAW_REPLIES.values()):  # fmt: skip
        ids |= {t[0] for t in group}
    return sorted(ids)


def held_out(seed: int = 0, share: float = 0.15) -> set[str]:
    return {t for t in template_ids() if int(hashlib.sha1(f"{seed}{t}".encode()).hexdigest(), 16) % 1000 < share * 1000}


def records(mod, seed: int = 0, heldout_share: float = 0.15, with_teacher: bool = True, teacher_cap: int = 250) -> dict:
    """{"train": […], "eval": […], "held": [template ids], "stats": {family: {...}}}; ``mod`` is build_tools_mix."""
    rng = random.Random(f"{seed}-retrain-v3")
    banned = _bench_folds()
    teacher, per_family = [], {}
    for p in phrasings() if with_teacher else []:  # at most ``teacher_cap`` per family and language share kept as written
        per_family[p["family"]] = per_family.get(p["family"], 0) + 1
        if per_family[p["family"]] <= teacher_cap:
            teacher.append(p)
    held = held_out(seed, heldout_share) | {
        p["template"] for p in teacher
        if int(hashlib.sha1(f"{seed}{p['template']}".encode()).hexdigest(), 16) % 1000 < heldout_share * 1000}
    out: dict = {"train": [], "eval": [], "held": sorted(held), "stats": {}}
    stats = out["stats"]
    seen: set[str] = set()

    def count(fam, key):
        stats.setdefault(fam, {"train": 0, "eval": 0, "bench": 0, "rejected": 0, "duplicate": 0, "teacher": 0})[key] += 1

    def take(fam, tid, lang, text, history, label, teacher=False):
        # a teacher phrasing is taken as written (its own style is the variety), a template gets its variants
        for v in mod.variants(text, lang, label, rng) if not history and not teacher else [text]:
            k = mod._key(v, history)
            if k in seen:
                count(fam, "duplicate")
                continue
            seen.add(k)
            if R.fold(v) in banned:
                count(fam, "bench")
                continue
            if not (_check_follow(mod, v, history, label, lang) if history else mod.check(v, history, label)):
                count(fam, "rejected")
                continue
            split = "eval" if tid in held else "train"
            n = len(out[split])
            rec = mod.router_record(v, lang, history, label, rng, f"{mod.SOURCE}-{split}-r3{n:06d}")
            out[split].append({**rec, "template": tid, "family": fam})
            nat = mod.native_record(v, lang, history, label, f"{mod.SOURCE}-{split}-r3n{n:06d}")
            if nat and not (teacher and n % 3):  # the native call (every tool schema) for a third of the teacher's
                out[split].append({**nat, "template": tid, "family": fam})
            count(fam, split)
            if teacher:
                count(fam, "teacher")

    for fam, tid, lang, text, history, label in _items(mod, rng):
        take(fam, tid, lang, text, history, label)
    if teacher:
        for p in teacher:
            take(p["family"], p["template"], p["lang"], p["text"], None, p["label"], teacher=True)
    cv = _canvas(mod, rng, banned, held)
    for split in ("train", "eval"):
        out[split] += cv[split]
        for _ in cv[split]:
            count("canvas_add", split)
    return out
