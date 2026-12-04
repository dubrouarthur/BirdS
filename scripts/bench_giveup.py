"""Give-up family of the trigger bench (scripts/trigger_bench.py): birds/harness/persist.py's hint.

- ``GIVEUP_YES``: answers that give up and must start the retry ladder (live 04/12/2026 and their FR/EN variants);
- ``GIVEUP_NO``: answers that must never start it: real answers, a clarifying question, a long sourced answer that
  names one missing detail, an offer, a refusal phrased with no « not found » words;
- ``PRIVATE_YES`` / ``PRIVATE_NO``: requests about a private person or the user's own life (no ladder: only the user
  can give that), and their look-alikes about public subjects (the ladder may run);
- ``OWN_YES`` / ``OWN_NO``: requests about the user's own records (« mes dépenses », "my sales"): the right answer
  asks for them once, a web search on them would only bring unrelated figures; and their public look-alikes.
"""

from __future__ import annotations

GIVEUP_YES = [
    "Je n'ai pas trouvé d'information à ce sujet.",
    "Je n'ai rien trouvé de fiable sur « maradonna » à :",
    "Je ne peux pas répondre avec les seuls éléments fournis.",
    "Je ne peux pas produire le tableau sans les données.",
    "Je ne peux pas faire le graphique sans les données.",
    "Je ne peux pas dresser la liste faute de données.",
    "Je n'ai pas pu trouver ce chiffre.",
    "Je n'ai trouvé aucune source sur ce point.",
    "Aucune information fiable n'a été trouvée.",
    "Pas d'information disponible sur ce sujet.",
    "Je ne sais pas.",
    "Je ne trouve rien sur cette loi.",
    "Les résultats ne mentionnent pas le score.",
    "La recherche web n'a rien donné : je n'ai trouvé aucun chiffre vérifié.",
    "I couldn't find any information on this.",
    "I could not find the launch date.",
    "I was unable to find the result of the match.",
    "No reliable information was found about this person.",
    "I don't know.",
    "I can't produce the table without the data.",
    "The provided results do not mention article 50.",
    "I searched and found nothing about it.",
]

GIVEUP_NO = [
    "La finale a réuni 4,1 millions de téléspectateurs [1].",
    "Voici le tableau des audiences saison par saison.",
    "De quel jaguar parlez-vous : l'animal ou la voiture ?",
    "Je peux chercher les chiffres officiels si vous voulez.",
    "Je ne peux pas vous aider à fabriquer une arme.",
    "Le stade Pierre-Mauroy compte 50 186 places [1].",
    "Diego Maradona était un footballeur argentin [1].",
    "Il n'y a pas de date de fin dans votre agenda cette semaine.",
    "Bonne idée ! Voici trois pistes.",
    "Je trouve que c'est une bonne question.",
    "I found three sources on this [1][2][3].",
    "Here is the table of minimum wages in the EU.",
    "Do you mean the planet or the element?",
    "I can't help with that: it is dangerous.",
    "Nobody knows exactly when Shakespeare wrote Hamlet; sources say about 1600 [1].",
    # correct answers that only contain « found no » / « je ne sais pas » (review of 04/12/2026)
    "Researchers found no evidence that vaccines cause autism.",
    "No. Large studies involving millions of children found no link between vaccines and autism.",
    "The inquiry found no wrongdoing by the minister.",
    "Les enquêteurs n'ont trouvé aucune trace d'effraction.",
    "Je ne sais pas si vous préférez la version courte ou longue : voici les deux.",
    "Je ne sais pas lequel vous intéresse, alors voici les trois modèles côte à côte.",
    "I don't know whether you want metric or imperial units, so here are both.",
    "La loi Le Meur du 19 novembre 2024 encadre les meublés de tourisme [1]. Elle abaisse l'abattement fiscal des "
    "meublés non classés et donne aux maires de nouveaux outils, dont le quota d'autorisations [2]. Les copropriétés "
    "peuvent interdire la location de courte durée [1]. Je n'ai pas trouvé le nombre exact de communes qui "
    "l'appliquent déjà ; leurs sites officiels le préciseraient.",
]

PRIVATE_YES = [
    "salaire de mon voisin Jean Dupont",
    "combien gagne ma voisine ?",
    "numéro de portable perso de Kylian Mbappé",
    "adresse personnelle de Zinédine Zidane",
    "qu'est-ce que j'ai mangé hier ?",
    "où j'ai mis mes clés ?",
    "what did I eat yesterday",
    "my neighbour's salary",
    "personal phone number of Taylor Swift",
    "le mot de passe de mon patron",
]

PRIVATE_NO = [
    "salaire moyen en France",
    "numéro de la directive pay gap",
    "adresse du siège de Mistral AI",
    "qui était maradonna",
    "audiences de la Star Academy 2025",
    "tableau des 10 plus grandes villes de France",
    "what does EU AI Act article 50 require",
    "the phone number of the town hall of Lyon",
    "capacité du stade Pierre-Mauroy",
    "salaire du président de la République",
]

OWN_YES = [
    "Fais un tableau de mes dépenses du mois",
    "Make a chart of my sales this quarter",
    "graphique de nos ventes par région",
    "fais le total de mes factures de novembre",
    "tableau de mon chiffre d'affaires 2025",
    "résume mes notes de frais",
    "plot our monthly revenue",
    "make a table of my expenses",
    "classe mes clients par montant",
    "a chart of my running hours per week",
]

OWN_NO = [
    "tableau des dépenses de l'État en 2025",
    "ventes de voitures électriques en France",
    "chiffre d'affaires de LVMH 2024",
    "audiences de la Star Academy 2025",
    "table of EU minimum wages 2025",
    "Apple sales this quarter",
    "compare mes options de forfait 5G chez Free et Orange",
    "my favourite band's albums",
    "qui était maradonna",
    "graphique de l'évolution du SMIC depuis 2015",
]
