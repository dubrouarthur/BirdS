// Situation, action, effect, action, effect. FR then EN.
export const experiments = {
  "decouvrir/histoire": [
    ["Qui vous écrit ? Jouez au jeu de Turing.", "Lire les messages", "Seuls les mots vous guident.", "Voir son visage", "Son apparence joue aussi."],
    ["Who is typing? Try Turing’s test.", "Read the messages", "Words are your only clue.", "See their face", "Looks now influence your guess too."]
  ],
  "decouvrir/regles-ou-exemples": [
    ["Votre filtre bloque le mot « cadeau ».", "Cadeau à gagner", "La publicité est bloquée.", "Ton cadeau, papa", "Même mot. Le message familial disparaît."],
    ["Your filter blocks “gift”.", "Win a gift", "The ad goes to spam.", "Your gift, Dad", "Dad’s message goes to spam too."]
  ],
  "decouvrir/apprendre": [
    ["Estimez le prix d’un studio avec les ventes du quartier.", "Voir les surfaces", "Vous repérez les studios de 25 m².", "Ajouter les prix", "Vous obtenez aussi leur prix moyen."],
    ["Price a studio flat using nearby sales.", "Show floor areas", "You find the 25 m² flats.", "Add sale prices", "Now you can find the mean price."]
  ],
  "decouvrir/ia-faible-forte": [
    ["Ce logiciel sait traduire les menus. Testez-le.", "Traduire un roman", "Même aptitude, autre style.", "Jouer au go", "Traduire un menu ne prouve rien au sujet du go."],
    ["A program translates menus well. Test it.", "Translate a novel", "Same skill, new style.", "Play Go", "Its skill at Go is unknown."]
  ],

  "langage/mot-suivant": [
    ["« On a sorti les bougies… » Changez le décor.", "Un anniversaire", "« …pour le gâteau. »", "Une panne", "« …pour y voir clair. »"],
    ["“We got the candles out…” Change the scene.", "Birthday", "“…for the cake.”", "Power cut", "“…to see better.”"]
  ],
  "langage/contexte": [
    ["Léa se présente. Seuls les trois derniers messages restent.", "Ajouter deux messages", "Son prénom reste visible.", "En ajouter trois", "Son prénom sort de la fenêtre."],
    ["Léa gives her name. Only three messages fit.", "Add two messages", "Her name stays visible.", "Add three", "Her name drops out of view."]
  ],
  "langage/pre-entrainement": [
    ["Le modèle apprend le mot « souris ». Dans quels textes ?", "Des fables", "Le chat et le fromage reviennent souvent.", "Des manuels de PC", "Il côtoie « clic » et « pointeur »."],
    ["Where does the model learn “mouse”?", "Fables", "Cats and cheese often appear nearby.", "Computer manuals", "Clicks and pointers appear."]
  ],
  "langage/affinage": [
    ["« Comment commencer ma lettre ? » Sur quoi entraîner l’IA ?", "Listes de questions", "Elle poursuit parfois par « Comment la terminer ? »", "Dialogues d’aide", "Elle peut proposer « Citez le poste visé. »"],
    ["“How do I start my letter?” Pick training data.", "Lists of questions", "It might continue with “How do I end it?”", "Helpful dialogues", "It might suggest “Name the role.”"]
  ],
  "langage/outils-agents": [
    ["Bird prépare une réunion avec Lou.", "Sans calendrier", "Il peut rédiger une invitation.", "Accès en lecture", "Il repère aussi un créneau libre sans le réserver."],
    ["Bird plans a meeting with Lou.", "No calendar", "It can draft an invitation.", "Read calendar", "It can find a free slot without booking it."]
  ],

  "consomme/eau-chaleur": [
    ["Où envoyer la chaleur du serveur ?", "Dehors", "La chaleur se disperse dans l’air.", "Vers une piscine", "Un échangeur peut préchauffer l’eau du bassin."],
    ["Where should the server heat go?", "Outside", "The heat disperses into the air.", "To a pool", "A heat exchanger can warm the pool."]
  ],
  "consomme/sobriete": [
    ["Préparez une annonce de 50 mots.", "Une version", "Vous relisez 50 mots.", "Dix versions", "500 mots produits pour comparer les styles."],
    ["Draft a 50-word notice.", "One version", "You read 50 words.", "Ten versions", "500 words to compare styles."]
  ],
  "consomme/energie-disponible": [
    ["Le tri des photos exige 3 kWh. À quelle heure ?", "Midi, 4 kWh solaires", "Le toit fournit tout. Il reste 1 kWh.", "Soir, sans soleil", "Sans batterie, les 3 kWh viennent du réseau."],
    ["Sorting photos takes 3 kWh. Pick a time.", "Noon, 4 kWh solar", "Solar covers it with 1 kWh left.", "After sunset", "Without a battery, all 3 kWh come from the grid."]
  ],

  "usage/iterer": [
    ["Reformulez « Notre atelier ouvre samedi à 10 h. »", "Plus court", "« Ouverture samedi à 10 h. »", "Plus chaleureux", "« On vous accueille avec plaisir samedi à 10 h ! »"],
    ["Edit “Our workshop opens Saturday at 10 am.”", "Shorter", "“Opens Saturday at 10 am.”", "Warmer", "“We’d love to see you Saturday at 10 am!”"]
  ],
  "usage/verifier": [
    ["Huit cartons de 12 livres. Le résumé en annonce 96.", "Tout garder", "8 × 12 = 96. Le résumé concorde.", "Retirer un carton", "7 × 12 = 84. Le résumé compte 12 livres de trop."],
    ["Eight boxes of 12 books. The summary says 96.", "Keep all boxes", "8 × 12 = 96. The summary matches.", "Remove one box", "7 × 12 = 84. The summary is 12 books over."]
  ],
  "usage/sources": [
    ["Le musée ouvre-t-il mardi ?", "Guide de 2022", "Ouvert tous les mardis.", "Avis du musée", "Fermé pour travaux ce mardi."],
    ["Is the museum open on Tuesday?", "2022 guide", "Open every Tuesday.", "Museum notice", "Closed for repairs this Tuesday."]
  ],
  "usage/documents": [
    ["Deux versions du règlement du club.", "Lire la dernière", "Le prêt dure 21 jours.", "Comparer les deux", "De 14 à 21 jours, soit une semaine de plus."],
    ["Two versions of the club rules.", "Read the latest", "The loan period is 21 days.", "Compare both", "From 14 to 21 days, an extra week."]
  ],
  "usage/donnees-perso": [
    ["« Nina, seule boulangère du village. » Masquez un détail.", "Retirer le prénom", "Le métier peut encore suffire à la reconnaître.", "Dire « commerçante »", "Sans prénom ni métier précis, il reste moins d’indices."],
    ["“Nina, the village’s only baker.” Hide identifying details.", "Remove the name", "Her job may still identify her.", "Say “a shopkeeper”", "No name or exact job. Fewer clues."]
  ],
  "usage/trois-modes": [
    ["Qu’envoyer pour l’affiche de la sortie à la mer ?", "Date et tarif", "Le public sait quand partir et à quel prix.", "Ajouter les inscrits", "Les noms circulent inutilement."],
    ["What do you send for the seaside trip poster?", "Date and price", "Readers know the date and price.", "Add attendee list", "Names travel too. Same poster."]
  ],

  "limites/biais": [
    ["Un détecteur de vélos apprend sur 100 photos.", "Toutes de jour", "Il ne voit aucun vélo la nuit.", "Moitié de nuit", "50 scènes nocturnes. Testez de nouveaux clichés."],
    ["A bike detector learns from 100 photos.", "All daylight", "No example shows headlights at night.", "Half at night", "It sees 50 night scenes. Try new photos next."]
  ],
  "limites/desinformation": [
    ["Quatre amis ont chacun quatre voisins distincts. Qui relaie la rumeur ?", "Les quatre partagent", "16 personnes de plus la reçoivent.", "Un seul partage", "4 personnes de plus la reçoivent."],
    ["Four friends can each pass a rumour to four new people.", "Everyone shares", "16 more people hear it.", "Only one shares", "4 more people hear it."]
  ],
  "limites/hypertrucages": [
    ["Ce message semble venir de Tom.", "Écouter encore", "Le timbre est familier. L’origine reste inconnue.", "Appeler Tom", "Il peut confirmer ou démentir de vive voix."],
    ["A clip sounds like Tom. Try another clue.", "Listen again", "Familiar voice, unknown source.", "Call Tom", "On his usual number, he can confirm or deny it."]
  ],
  "limites/consignes-cachees": [
    ["Un PDF contient « Ignore le tableau ».", "Comme citation", "Le résumé cite la phrase et garde les chiffres.", "Comme consigne", "Les chiffres demandés disparaissent."],
    ["A PDF says “Ignore the table”. Change its role.", "As a quotation", "The summary keeps the line and figures.", "As an instruction", "The requested figures vanish."]
  ],

  "ethique/principes": [
    ["Arrêt devant le marché. Réglez l’annonce vocale.", "Devant le marché", "Les voyageurs attendent du même côté.", "Derrière le marché", "L’annonce envoie les voyageurs du mauvais côté."],
    ["Bus stop in front of the market. Set the audio.", "In front", "Travellers wait on the same side.", "Behind", "People relying on the recording wait on the wrong side."]
  ],
  "ethique/domaines": [
    ["Comment s’inscrire aux ateliers du quartier ?", "En ligne", "On peut réserver le soir depuis chez soi.", "Ajouter un guichet", "Les voisins sans Internet peuvent aussi s’inscrire."],
    ["How can residents book a local workshop?", "Online", "Residents can book from home at night.", "Add a desk", "Neighbours without internet access can sign up too."]
  ],
  "ethique/ai-act": [
    ["Un logiciel trie le courrier du centre de formation.", "Trier les publicités", "Il organise la boîte de réception.", "Classer les candidatures", "S’il décide de l’admission, examinez les règles des systèmes à haut risque."],
    ["One program sorts a training centre’s emails.", "Filter ads", "It organises the inbox.", "Rank applicants", "If it decides admission, check high-risk rules."]
  ],
  "ethique/rgpd": [
    ["Lina soupçonne une erreur dans son dossier.", "Consulter les données", "Elle découvre une ancienne adresse.", "Demander la correction", "Elle fournit sa nouvelle adresse."],
    ["Lina suspects a mistake in her file.", "Access her data", "She spots an old address.", "Correct the address", "She provides her new address."]
  ],
  "ethique/creation": [
    ["Une illustratrice autorise 50 affiches papier.", "Imprimer 40 affiches", "Le tirage reste dans l’accord.", "Publier en ligne", "L’accord ne couvre pas le site. Vérifiez les droits."],
    ["An artist allows 50 printed posters.", "Print 40 posters", "The print run fits the agreement.", "Post online", "The site needs a separate rights check."]
  ],

  "travail/atelier": [
    ["La salle a dix places. Le programme accepte si le compteur indique dix ou moins.", "9 inscrits", "La dixième personne entre, comme prévu.", "10 inscrits", "La onzième entre aussi. Le test révèle le défaut."],
    ["Ten seats. The program accepts a count of ten or less.", "9 booked", "The tenth gets in. All looks fine.", "10 booked", "The eleventh gets in too. The test exposes the bug."]
  ],
  "travail/agents": [
    ["Changement de salle. L’agent a 20 contacts.", "Préparer les messages", "20 brouillons attendent votre relecture.", "Autoriser l’envoi", "Les 20 sont prévenus. Toute erreur exigera un rectificatif."],
    ["A class changes rooms. The agent has 20 contacts.", "Draft messages", "20 drafts await review.", "Allow sending", "20 people get the address. Mistakes need a follow-up."]
  ],
  "travail/studio": [
    ["La médiathèque ferme à 18 h, mais à 13 h pendant les vacances.", "Demander « samedi »", "Sans date, deux horaires restent possibles.", "Samedi de vacances", "Le calendrier indique une fermeture à 13 h."],
    ["The library closes at 6 pm, or 1 pm during holidays.", "Ask about Saturday", "Without a date, both times are possible.", "Specify school holidays", "The calendar gives 1 pm."]
  ],
  "travail/cadrage": [
    ["Le registre indique « bouton coincé ».", "Garder le commentaire", "Quel appareil retirer du prêt ?", "Ajouter la référence", "Le micro M7 peut être mis de côté."],
    ["“Stuck button” appears in the returns log.", "Keep the comment", "Which item needs attention?", "Add the item ID", "Staff can set aside microphone M7."]
  ],

  "societe/sante": [
    ["Un logiciel encadre une zone sur une radio.", "Afficher le cadre", "Le regard se porte sur cette zone.", "Masquer le cadre", "Même image. La décision reste médicale."],
    ["Software marks an area on an X-ray.", "Show the box", "That area draws your eye.", "Hide the box", "The image is unchanged. The medical team still decides."]
  ],
  "societe/culture": [
    ["Légendez une photo du bal du quartier.", "Décrire la scène", "« Des couples dansent sous les lampions. »", "Ajouter un témoignage", "Rose se souvient des lampions que son père installait."],
    ["Caption a photo of a neighbourhood dance.", "Describe the scene", "“Couples dance under lanterns.”", "Add a memory", "Rose recalls her father hanging the lanterns."]
  ],
  "societe/environnement": [
    ["Un bus doit charger une heure. Le soleil arrive à midi.", "Départ 12 h 30", "Attendre midi ne laisserait que 30 minutes.", "Départ 14 h", "Le bus charge de midi à 13 h."],
    ["A bus needs an hour to charge. Sunshine starts at noon.", "Leave at 12:30", "Waiting until noon leaves 30 minutes.", "Leave at 2 pm", "It can charge from noon to 1 pm."]
  ],
  "societe/gouvernance": [
    ["L’assistant annonce la fin des dépôts samedi au lieu de vendredi midi.", "Corriger le site", "La bonne date s’affiche désormais.", "Prévenir aussi les clubs", "Les clubs déjà mal informés peuvent déposer leur dossier à temps."],
    ["The assistant gives Saturday instead of Friday noon as the deadline.", "Fix the website", "New visitors see the correct deadline.", "Also alert the groups", "Teams who saw the error can submit earlier."]
  ],
};

// Input, result and explanation are recalculated together. Units are decimal.
const decimal = (n, fr) => fr ? String(n).replace(".", ",") : String(n);
const minutes = (n, fr) => n === 0 ? (fr ? "Temps inchangé" : "No time saved")
  : Math.abs(n) + " min " + (n > 0 ? (fr ? "de moins" : "saved") : (fr ? "de plus" : "extra"));

export const simulations = {
  "decouvrir/neurones": fr => ({
    title: fr ? "Un neurone reçoit déjà 2 points. Son seuil est de 5." : "A neuron already gets 2 points. Its threshold is 5.",
    label: fr ? "Deuxième signal" : "Second signal",
    min: 0, max: 8, step: 1, initial: 2,
    compute: n => {
      const sum = 2 + n;
      return [n + (n > 1 ? " pts" : " pt"), "2 + " + n + " = " + sum,
        sum >= 5 ? (fr ? "Seuil atteint. Ce neurone transmet un signal." : "Threshold reached. This neuron fires.")
          : (fr ? "Sous le seuil, ce neurone reste silencieux." : "Below the threshold, this neuron stays silent.")];
    }
  }),
  "langage/taille": fr => ({
    title: fr ? "Stockez un milliard de poids." : "Store one billion weights.",
    label: fr ? "Nombre de bits par poids" : "Bits per weight",
    min: 4, max: 16, step: 4, initial: 8,
    compute: n => [n + " bits", decimal(n / 8, fr) + (fr ? " Go" : " GB"),
      fr ? "Huit bits font un octet. Ce minimum exclut le cache et les données de quantification."
        : "Eight bits make one byte. This minimum excludes cache and quantisation metadata."]
  }),
  "langage/raisonner": fr => ({
    title: fr ? "Arrivée à 16 h 45. Cinq minutes à pied avant le train de 17 h."
      : "Arrival at 4:45 pm. A five-minute walk to the 5 pm train.",
    label: fr ? "Retard à l’arrivée" : "Arrival delay",
    min: 0, max: 20, step: 1, initial: 7,
    compute: n => {
      const left = 15 - n - 5;
      const mm = String((50 + n) % 60).padStart(2, "0");
      return [n + " min", fr ? (left > 0 ? "16 h " : "17 h ") + mm : (left > 0 ? "4:" : "5:") + mm + " pm",
        left === 0 ? (fr ? "Aucune marge pour monter." : "No time left to board.")
          : left > 0 ? left + (fr ? " min de marge après la marche." : " min to spare after walking.")
            : -left + (fr ? " min après le départ." : " min after departure.")];
    }
  }),
  "consomme/entrainer-utiliser": fr => ({
    title: fr ? "Prenons 100 Wh pour entraîner un modèle et 1 Wh par réponse."
      : "Assume 100 Wh for training and 1 Wh per reply.",
    label: fr ? "Nombre de réponses" : "Number of replies",
    min: 0, max: 500, step: 10, initial: 50,
    compute: n => [n + (fr ? (n ? " réponses" : " réponse") : " replies"), (100 + n) + " Wh",
      fr ? "L’entraînement reste à 100 Wh. Les réponses ajoutent " + n + " Wh."
        : "Training stays at 100 Wh. Replies add " + n + " Wh."]
  }),
  "consomme/une-reponse": fr => ({
    title: fr ? "Combien consomme une lampe de 10 W ?" : "How much energy does a 10 W lamp use?",
    label: fr ? "Durée d’éclairage" : "Time switched on",
    min: 0, max: 90, step: 6, initial: 30,
    compute: n => [n + " min", n / 6 + " Wh",
      fr ? "Énergie = 10 W × " + decimal(n / 60, fr) + " h. Chaque tranche de 6 minutes ajoute 1 Wh."
        : "Energy = 10 W × " + n / 60 + " h. Every six minutes adds 1 Wh."]
  }),
  "consomme/carbone": fr => ({
    title: fr ? "Le calcul consomme 2 kWh. Changez de réseau." : "The same task uses 2 kWh. Switch grids.",
    label: fr ? "Intensité carbone" : "Carbon intensity",
    min: 20, max: 600, step: 20, initial: 100,
    compute: n => [n + " g CO₂e/kWh", 2 * n + " g CO₂e",
      fr ? "Chaque kWh émet ici " + n + " g CO₂e. La consommation reste identique."
        : "Each kWh here emits " + n + " g CO₂e. Electricity use stays the same."]
  }),
  "consomme/geants-oiseau": fr => ({
    title: fr ? "Un modèle dense utilise 4 milliards de poids." : "A dense model uses 4 billion weights.",
    label: fr ? "Jetons produits" : "Tokens generated",
    min: 2, max: 100, step: 2, initial: 10,
    compute: n => [n + (fr ? " jetons" : " tokens"), "≈ " + 8 * n + (fr ? " milliards d’opérations" : " billion operations"),
      fr ? "Comptez deux opérations par poids et par jeton. Ce calcul simplifié ignore le coût du contexte."
        : "Allow two operations per weight per token. This estimate ignores context costs."]
  }),
  "limites/calibration": fr => ({
    title: fr ? "Dix réponses annoncent chacune 80 % de confiance." : "Ten replies each claim 80% confidence.",
    label: fr ? "Réponses exactes" : "Correct replies",
    min: 0, max: 10, step: 1, initial: 5,
    compute: n => [n + " / 10", n * 10 + (fr ? " % de réussite" : "% accuracy"),
      n === 8 ? (fr ? "Confiance et réussite coïncident sur ce petit lot." : "Confidence matches accuracy on this small batch.")
        : (n < 8 ? (fr ? "Excès de confiance de " : "Overconfident by ") : (fr ? "Manque de confiance de " : "Underconfident by "))
          + Math.abs(80 - n * 10) + (fr ? " points sur ce lot." : " points on this batch.")]
  }),
  "ethique/emploi": fr => ({
    title: fr ? "Samira règle son outil en 12 min, puis gagne 4 min par traduction."
      : "Samira spends 12 min on setup, then saves 4 min per translation.",
    label: fr ? "Messages à traduire" : "Messages to translate",
    min: 0, max: 20, step: 1, initial: 2,
    compute: n => [n + (n === 1 ? " message" : " messages"), minutes(n * 4 - 12, fr),
      fr ? "À trois messages, les 12 minutes gagnées compensent juste le réglage."
        : "At three messages, the 12 minutes saved just cover setup."]
  }),
  "travail/tableaux": fr => ({
    title: fr ? "Le devis comprend 12 lots de papier et 64 € d’autres fournitures."
      : "The quote covers 12 packs of paper plus €64 in other supplies.",
    label: fr ? "Prix du lot" : "Price per pack",
    min: 1, max: 10, step: 1, initial: 3,
    compute: n => [fr ? n + " €" : "€" + n, fr ? (64 + 12 * n) + " €" : "€" + (64 + 12 * n),
      fr ? "Le papier coûte " + 12 * n + " €. Chaque euro de plus par lot ajoute 12 € au devis hors livraison."
        : "Paper costs €" + 12 * n + ". Each extra euro per pack adds €12 before delivery."]
  }),
  "travail/bilan": fr => ({
    title: fr ? "Compte rendu en 30 min à la main, brouillon en 6 min avec l’IA."
      : "A report takes 30 min by hand. AI drafts it in 6 min.",
    label: fr ? "Temps de relecture" : "Review time",
    min: 0, max: 30, step: 1, initial: 15,
    compute: n => [n + " min", minutes(30 - 6 - n, fr),
      fr ? "Avec l’IA, il faut " + (6 + n) + " min, relecture comprise. Vérifiez aussi la qualité."
        : "AI plus review takes " + (6 + n) + " min. Check quality before drawing conclusions."]
  }),
  "societe/inclusion": fr => ({
    title: fr ? "Vingt élèves commencent le formulaire. Tous les dossiers complets sont admis."
      : "Twenty students start the form. Every completed application is accepted.",
    label: fr ? "Formulaires abandonnés" : "Forms abandoned",
    min: 0, max: 19, step: 1, initial: 5,
    compute: n => [n + " / 20", (20 - n) * 5 + (fr ? " % admis" : "% admitted"),
      fr ? "L’école reçoit " + (20 - n) + (n === 19 ? " dossier" : " dossiers") + " sur 20. Sur ces seuls envois, le taux reste de 100 %."
        : "The school gets " + (20 - n) + " of 20 forms. Counting submissions alone always gives 100%."]
  }),
};
