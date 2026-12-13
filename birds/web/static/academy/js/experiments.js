// The same answer index in both languages. Each choice explains its consequence.
const question = (answer, fr, en) => ({answer, fr, en});
export const experiments = {
  "decouvrir/histoire": question(0,
    ["Dans le test de Turing, comment le juge échange-t-il avec les participants ?", "Par écrit", "Seules les réponses l’aident à distinguer la machine de la personne.", "En vidéo", "Un visage donnerait un indice de plus."],
    ["How does the judge in Turing’s game question the players?", "In writing", "Only the replies help the judge tell them apart.", "By video", "A face would give an extra clue."]),
  "decouvrir/regles-ou-exemples": question(1,
    ["Un filtre antipub bloque le mot « cadeau ». Quel message bloque-t-il à tort ?", "« Gagnez un cadeau ! »", "Cette publicité est bien la cible du filtre.", "« Merci du cadeau, papa »", "La règle ignore le sens du message familial."],
    ["A spam filter blocks “gift”. Which message does it block by mistake?", "“Win a gift!”", "This ad is the intended target.", "“Thanks for the gift, Dad”", "The rule ignores the meaning of this family message."]),
  "decouvrir/apprendre": question(1,
    ["Sur quelles annonces tester un modèle qui estime les loyers ?", "Les annonces de l’entraînement", "Le modèle a pu les mémoriser.", "Des annonces inédites", "Ces cas réservés au test mesurent sa capacité à généraliser."],
    ["Which listings should you use to test a rent predictor?", "Its training examples", "The model may have memorised them.", "New listings", "A separate test set measures how well it generalises."]),
  "decouvrir/ia-faible-forte": question(0,
    ["Une IA bat les champions de go. Que prouve cette victoire ?", "Elle maîtrise le go", "La preuve porte sur cette tâche précise.", "Elle maîtrise tous les jeux", "Il faudrait aussi la tester aux échecs, par exemple."],
    ["An AI beats Go champions. What does that prove?", "It excels at Go", "The result applies to this specific task.", "It excels at every game", "Chess, for example, needs a separate test."]),

  "langage/mot-suivant": question(1,
    ["Le courant est coupé. Quel mot complète le plus naturellement « Allumons une… » ?", "Radio", "Une radio à piles reste possible. Quel objet éclaire ?", "Bougie", "La panne rend cette suite plus probable, sans la garantir."],
    ["After “The power went out, so we lit a…”, which word is more likely?", "Stove", "A gas stove is possible. What would give light?", "Candle", "The outage makes this more likely, though not certain."]),
  "langage/contexte": question(0,
    ["Léa écrit son prénom. Si seuls les trois derniers messages restent visibles, quand disparaît-il ?", "Après trois autres", "Les trois places sont prises. Le prénom sort du contexte.", "Après deux autres", "Le prénom et deux messages tiennent encore ensemble."],
    ["Léa types her name. Only three messages fit. When does her name drop out?", "After three more", "All slots are taken. The name leaves the context window.", "After two more", "Her name and two new messages still fit."]),
  "langage/pre-entrainement": question(1,
    ["Où un modèle apprend-il le lien entre « souris » et « cliquer » ?", "Dans des fables", "Dans ces récits, « souris » côtoie plutôt « chat ».", "Dans des guides informatiques", "Le modèle apprend à prédire les mots qui accompagnent souvent « souris »."],
    ["Where is a model likely to learn the link between “mouse” and “click”?", "In fables", "Here a mouse often appears near a cat.", "In computer manuals", "The model learns to predict words often found near “mouse”."]),
  "langage/affinage": question(0,
    ["Quels exemples apprennent au modèle à répondre aux questions ?", "Des dialogues d’aide", "Une réponse utile après chaque demande sert de modèle.", "Des listes de questions", "Dans une liste, la suite à prédire est une autre question."],
    ["Which examples teach a model to answer questions?", "Help desk chats", "Useful replies show the desired behaviour.", "Lists of questions", "In a list, the next thing to predict is another question."]),
  "langage/outils-agents": question(0,
    ["Bird peut seulement lire votre agenda. Que peut-il faire ?", "Trouver un créneau libre", "Consulter les événements suffit.", "Réserver ce créneau", "Créer un événement exige un droit d’écriture."],
    ["Bird has read-only calendar access. What can it do?", "Find a free slot", "Checking existing events is enough.", "Book that slot", "Adding an event requires write access."]),

  "consomme/eau-chaleur": question(1,
    ["Un centre prélève 100 L d’eau et en rend 80 au fleuve. Combien de litres a-t-il consommés ?", "100 L", "C’est le prélèvement. Déduisez l’eau restituée.", "20 L", "Les 20 L manquants ont pu s’évaporer."],
    ["A data centre draws 100 L of water and returns 80 L to the same river. How much did it consume?", "100 L", "That’s the withdrawal. Subtract the water returned.", "20 L", "The missing 20 L may have evaporated."]),
  "consomme/sobriete": question(0,
    ["Pour calculer le prix de 48 billets à 17 €, quel outil est le plus sobre ?", "Une calculatrice", "48 × 17 = 816 €. Une multiplication suffit.", "Un grand modèle", "Générer du texte ajoute du calcul et un risque d’erreur."],
    ["Which tool uses less computation to total 48 tickets at €17 each?", "A calculator", "48 × 17 = €816. One multiplication is enough.", "A large language model", "Generating text adds computation and a risk of error."]),
  "consomme/energie-disponible": question(1,
    ["Le tri des photos exige 3 kWh. Sans batterie, quand le solaire suffit-il ?", "Après le coucher du soleil", "Sans soleil ni batterie, le réseau fournit les 3 kWh.", "À midi, avec 4 kWh solaires", "Le soleil couvre le besoin. Il reste 1 kWh."],
    ["Sorting photos takes 3 kWh. Without a battery, when is solar power enough?", "After sunset", "The grid must supply all 3 kWh.", "At noon, with 4 kWh of solar energy", "Solar covers the task with 1 kWh left."]),

  "usage/iterer": question(1,
    ["Comment raccourcir le texte en conservant le titre ?", "« Fais plus court »", "La demande s’applique aussi au titre.", "« Garde le titre et résume le texte »", "Vous précisez ce qui doit rester intact."],
    ["How can you shorten the text without changing its title?", "“Make it shorter”", "That applies to the title too.", "“Keep the title and summarise the text”", "You specify what to preserve."]),
  "usage/verifier": question(0,
    ["Un des huit cartons de douze livres manque. Combien de livres reste-t-il ?", "84 livres", "Recalculez (8 − 1) × 12 pour vérifier.", "96 livres", "8 × 12 inclut le carton manquant."],
    ["One of eight boxes of twelve books is missing. What total should the summary give?", "84 books", "Check by calculating (8 − 1) × 12.", "96 books", "8 × 12 includes the missing box."]),
  "usage/sources": question(1,
    ["Le musée est en travaux. Où vérifier s’il ouvre ce mardi ?", "Dans un guide de 2022", "Les horaires habituels ignorent les travaux récents.", "Dans l’avis du musée pour la semaine", "Cette source directe couvre la date de la visite."],
    ["The museum is under repair. Where can you check if it opens this Tuesday?", "A 2022 guide", "Regular hours miss recent changes.", "This week’s museum notice", "This first-hand source covers your date."]),
  "usage/documents": question(0,
    ["Comment vérifier de combien le club a prolongé la durée du prêt ?", "Comparer les deux règlements", "Passer de 14 à 21 jours ajoute une semaine.", "Résumer le règlement actuel", "Les 21 jours actuels ne donnent pas l’ancienne durée."],
    ["How can you check how much the club extended its loan period?", "Compare both sets of rules", "Going from 14 to 21 days adds a week.", "Summarise the current rules", "Today’s 21-day limit hides the old one."]),
  "usage/donnees-perso": question(1,
    ["Nina est la seule boulangère du village. Quelle formule révèle le moins son identité ?", "« La boulangère du village »", "Son métier suffit à la reconnaître.", "« Une commerçante »", "Le métier est moins précis. Vérifiez aussi les autres indices."],
    ["Nina is the only baker in her village. Which phrase reveals less about her?", "“The village baker”", "Her unique job identifies her.", "“A shopkeeper”", "The job is less specific. Check for other clues too."]),
  "usage/trois-modes": question(0,
    ["Comment savoir si un assistant installé sur votre ordinateur envoie le document en ligne ?", "Vérifier ses connexions", "Il peut calculer en local et synchroniser en ligne.", "Vérifier son installation", "Même une application installée peut utiliser un serveur distant."],
    ["How can you check if an installed assistant sends your document online?", "Check its connections", "It may process locally but sync online.", "Check its installation", "A desktop app can still use a remote server."]),

  "limites/biais": question(1,
    ["Comment vérifier si un détecteur de vélos se trompe davantage la nuit ?", "Calculer le taux d’erreur global", "Une moyenne peut masquer les écarts.", "Comparer les taux de jour et de nuit", "Testez des photos inédites de chaque groupe."],
    ["How can you tell if a bike detector makes more mistakes at night?", "Measure the overall error rate", "An average can hide differences.", "Compare day and night error rates", "Test unseen photos from each group."]),
  "limites/desinformation": question(0,
    ["Un ami relaie une fausse alerte en la croyant vraie. De quoi s’agit-il ?", "De mésinformation", "Il partage une erreur de bonne foi.", "De désinformation", "Ce terme suppose une intention de tromper."],
    ["A friend shares a false warning believing it to be true. What is this?", "Misinformation", "It was an honest mistake.", "Disinformation", "That implies an intent to deceive."]),
  "limites/hypertrucages": question(1,
    ["Un message vocal de Tom réclame un virement urgent. Comment vérifier la demande ?", "Réécouter sa voix", "Une IA peut imiter une voix familière.", "Appeler son numéro habituel", "Vous vérifiez auprès de Tom par un autre canal."],
    ["A voicemail from Tom requests an urgent transfer. How can you check it?", "Listen again", "AI can imitate a familiar voice.", "Call his usual number", "You can check directly with Tom through another channel."]),
  "limites/consignes-cachees": question(0,
    ["Vous demandez les chiffres d’un PDF qui dit « Ignore le tableau ». Que doit faire l’IA ?", "Extraire les chiffres", "Le texte du PDF ne remplace pas votre demande.", "Ignorer le tableau", "Le document prendrait le contrôle de votre tâche."],
    ["You request figures from a PDF that says “Ignore the table”. What should the AI do?", "Extract the figures", "The PDF cannot override your request.", "Skip the table", "That would let the document take over your task."]),

  "ethique/principes": question(1,
    ["Une IA annonce qu’un arrêt de bus change de place. Comment vérifier le nouveau lieu ?", "Réécouter l’annonce", "L’annonce peut répéter la même erreur de lieu.", "Comparer avec l’avis initial", "Si « devant le marché » devient « derrière le marché », bloquez la diffusion."],
    ["AI announces a change of bus stop. How can you verify the new location?", "Replay the announcement", "The announcement may repeat the same mistake.", "Compare with the original", "If “in front of the market” became “behind it”, stop publication."]),
  "ethique/domaines": question(0,
    ["Comment vérifier que les habitants sans Internet peuvent s’inscrire à un atelier ?", "Tester l’inscription avec eux", "Essayez au guichet jusqu’à la confirmation.", "Relire les horaires du site", "Des horaires exacts ne prouvent pas que chacun peut s’inscrire."],
    ["How can you check if residents without internet access can book a workshop?", "Try booking with them", "Test in-person booking up to confirmation.", "Check times online", "Accurate times do not guarantee access."]),
  "ethique/ai-act": question(1,
    ["Quel usage de l’IA peut directement limiter l’accès à une formation ?", "Trier les publicités", "Le tri des publicités ne décide pas des admissions.", "Choisir les élèves admis", "La décision engage leur avenir. Vérifiez les règles des systèmes à haut risque."],
    ["Which AI use directly affects access to a training course?", "Filtering adverts", "Sorting ads does not decide who gets a place.", "Selecting applicants", "Admission affects access. Check the rules for high-risk systems."]),
  "ethique/rgpd": question(0,
    ["Quel droit permet à Lina de remplacer une adresse erronée dans son dossier ?", "La rectification", "Elle peut signaler l’erreur et fournir son adresse actuelle.", "L’accès", "L’accès permet de consulter les données."],
    ["Which right lets Lina update an incorrect address in her file?", "Rectification", "She can identify the error and give her current address.", "Access", "Access lets her inspect her data."]),
  "ethique/creation": question(0,
    ["Une illustratrice autorise jusqu’à 50 affiches papier. Que couvre cet accord ?", "Imprimer 40 affiches", "Le tirage et le support respectent l’accord.", "Publier sur le site", "L’accord vise le papier. Vérifiez les droits en ligne."],
    ["An artist permits up to 50 printed posters. Which use does this cover?", "Printing 40 posters", "The quantity and medium both match.", "Posting online", "The agreement covers print. Check online rights."]),

  "travail/atelier": question(1,
    ["La salle a dix places. À partir de combien d’inscrits faut-il mettre le suivant en attente ?", "11 inscrits", "Une place de trop serait déjà confirmée.", "10 inscrits", "Testez la limite. À neuf on accepte, à dix on met en attente."],
    ["A room seats ten. When should the program start a waiting list?", "After 11 bookings", "One extra place would already be confirmed.", "After 10 bookings", "Test the boundary. Accept at nine and waitlist at ten."]),
  "travail/agents": question(0,
    ["L’agent s’interrompt pendant l’envoi des invitations. Comment éviter les doublons ?", "Vérifier les envois confirmés", "Isolez les cas incertains avant de reprendre.", "Relancer toute la liste", "Certains invités risquent de recevoir deux messages."],
    ["An agent stops while sending invitations. How do you avoid duplicates?", "Check delivery records", "Set uncertain cases aside before resuming.", "Restart the entire list", "Some guests might receive two messages."]),
  "travail/studio": question(1,
    ["La bibliothèque change d’horaires en vacances. Que demander avant de donner l’heure de fermeture ?", "Le titre du livre", "Le titre ne permet pas de choisir le bon calendrier.", "La date de la visite", "L’assistant peut alors consulter les horaires du jour."],
    ["The library changes hours during holidays. What should the assistant ask before giving closing times?", "The book title", "The title cannot identify the right timetable.", "The visit date", "Now it can check that day’s hours."]),
  "travail/cadrage": question(0,
    ["Deux micros identiques sont revenus. Quelle donnée garder avec « bouton coincé » pour isoler le bon micro ?", "La référence unique du micro", "La référence M7 identifie le micro à retirer du prêt.", "Le prénom du bénévole", "Il peut avoir contrôlé les deux micros."],
    ["Two identical microphones came back. What should you keep with “stuck button” to identify the faulty one?", "The microphone ID", "ID M7 identifies the one to set aside.", "The volunteer’s first name", "One person may have checked both."]),

  "societe/sante": question(1,
    ["Une IA encadre une zone sur une radiographie. Que signifie ce cadre ?", "Le diagnostic est confirmé", "Le logiciel peut produire une fausse alerte.", "Une zone mérite un examen", "L’équipe médicale doit interpréter l’ensemble de l’image."],
    ["AI marks an area on an X-ray. What does the box mean?", "A diagnosis is confirmed", "The software can raise false alarms.", "An area needs review", "The clinical team still has to interpret the entire image."]),
  "societe/culture": question(0,
    ["Une IA complète le coin déchiré d’une photo d’archive. Comment présenter cette version ?", "Signaler la zone reconstituée", "Montrez aussi l’original pour repérer les détails inventés.", "La présenter comme l’original", "L’IA ne prouve pas ce qui figurait dans le coin manquant."],
    ["AI fills a torn corner of an archive photo. How should it be displayed?", "Label the reconstruction", "Show the original too so visitors can spot imagined details.", "Present it as the original", "AI cannot prove what was in the missing corner."]),
  "societe/environnement": question(1,
    ["Une IA prévoit du soleil à midi. Avec une heure de recharge dès midi, quel départ reste possible ?", "12 h 30", "Il manque 30 minutes pour assurer le même service.", "14 h", "La charge finit à 13 h. Comparez alors les émissions à trajet égal."],
    ["AI forecasts sun at noon. Which departure allows a full hour of bus charging from noon?", "12:30 pm", "That leaves only 30 minutes to provide the same service.", "2 pm", "Charging ends at 1 pm. Compare emissions for the same trip."]),
  "societe/gouvernance": question(0,
    ["L’assistant a annoncé une date limite trop tardive. Comment protéger les clubs déjà mal informés ?", "Les prévenir de la correction", "Ils pourront agir si la bonne date leur parvient à temps.", "Corriger seulement le site", "Les clubs qui ont lu l’erreur risquent de manquer la date."],
    ["An assistant gave a deadline that was too late. How can you protect clubs that saw it?", "Notify them of the correction", "They can still act if the right date reaches them in time.", "Only update the site", "Earlier visitors may miss the deadline."]),
};

// Input, result and explanation are recalculated together. Units are decimal.
const decimal = (n, fr) => fr ? String(n).replace(".", ",") : String(n);
const minutes = (n, fr) => n === 0 ? (fr ? "Temps inchangé" : "No time saved")
  : Math.abs(n) + " min " + (n > 0 ? (fr ? "de moins" : "saved") : (fr ? "de plus" : "extra"));

export const simulations = {
  "decouvrir/neurones": fr => ({
    title: fr ? "Un neurone s’active dès 5 points. Il en reçoit déjà 2. Combien manque-t-il ?"
      : "A neuron fires at 5 points. It already has 2. How many more does it need?",
    target: 3, label: fr ? "Deuxième signal" : "Second signal",
    min: 0, max: 8, step: 1, initial: 2,
    compute: n => {
      const sum = 2 + n;
      return [n + (n > 1 ? " pts" : " pt"), "2 + " + n + " = " + sum,
        sum >= 5 ? (fr ? "Seuil atteint. Ce neurone transmet un signal." : "Threshold reached. This neuron fires.")
          : (fr ? "Sous le seuil, ce neurone reste silencieux." : "Below the threshold, this neuron stays silent.")];
    }
  }),
  "langage/taille": fr => ({
    title: fr ? "Combien de bits par poids pour stocker un milliard de poids dans 0,5 Go ?"
      : "How many bits per weight fit a billion weights into 0.5 GB?",
    target: 4, label: fr ? "Nombre de bits par poids" : "Bits per weight",
    min: 4, max: 16, step: 4, initial: 8,
    compute: n => [n + " bits", decimal(n / 8, fr) + (fr ? " Go" : " GB"),
      fr ? "Huit bits font un octet. Ici, on compte seulement les poids."
        : "Eight bits make one byte. This counts weights alone."]
  }),
  "langage/raisonner": fr => ({
    title: fr ? "Arrivée prévue à 16 h 45, puis 5 min à pied. Quel retard vous amène sur le quai à 17 h pile ?"
      : "You arrive at 4:45 pm and walk 5 min. What delay puts you on the platform at exactly 5 pm?",
    target: 10, label: fr ? "Retard à l’arrivée" : "Arrival delay",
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
    title: fr ? "À 1 Wh par réponse, combien de réponses égalent les 100 Wh de l’entraînement ?"
      : "At 1 Wh per reply, how many replies match the 100 Wh spent on training?",
    target: 100, label: fr ? "Nombre de réponses" : "Number of replies",
    min: 0, max: 500, step: 10, initial: 50,
    compute: n => [n + (fr ? (n ? " réponses" : " réponse") : " replies"), (100 + n) + (fr ? " Wh au total" : " Wh total"),
      fr ? "L’entraînement reste à 100 Wh. Les réponses ajoutent " + n + " Wh."
        : "Training stays at 100 Wh. Replies add " + n + " Wh."]
  }),
  "consomme/une-reponse": fr => ({
    title: fr ? "Supposons 1 Wh par réponse. Combien de minutes une lampe de 10 W peut-elle briller avec cette énergie ?"
      : "Assume 1 Wh per reply. How many minutes can that energy power a 10 W lamp?",
    target: 6, label: fr ? "Durée d’éclairage" : "Time switched on",
    min: 0, max: 90, step: 6, initial: 30,
    compute: n => [n + " min", n / 6 + " Wh",
      fr ? "Énergie = 10 W × " + decimal(n / 60, fr) + " h. Une heure vaut 60 minutes."
        : "Energy = 10 W × " + n / 60 + " h. One hour is 60 minutes."]
  }),
  "consomme/carbone": fr => ({
    title: fr ? "Un calcul consomme 2 kWh. À quelle intensité carbone émet-il 400 g de CO₂e ?"
      : "A task uses 2 kWh. What grid carbon intensity gives 400 g CO₂e?",
    target: 200, label: fr ? "Intensité carbone" : "Carbon intensity",
    min: 20, max: 600, step: 20, initial: 100,
    compute: n => [n + " g CO₂e/kWh", 2 * n + " g CO₂e",
      fr ? "Chaque kWh émet ici " + n + " g CO₂e. La consommation reste identique."
        : "Each kWh here emits " + n + " g CO₂e. Electricity use stays the same."]
  }),
  "consomme/geants-oiseau": fr => ({
    title: fr ? "Avec 4 milliards de poids actifs, combien de jetons coûtent environ 160 milliards d’opérations ?"
      : "With 4 billion active weights, how many tokens take about 160 billion operations?",
    target: 20, label: fr ? "Jetons produits" : "Tokens generated",
    min: 2, max: 100, step: 2, initial: 10,
    compute: n => [n + (fr ? " jetons" : " tokens"), "≈ " + 8 * n + (fr ? " milliards d’opérations" : " billion operations"),
      fr ? "Comptez deux opérations par poids et par jeton, hors contexte."
        : "Count two operations per weight per token, excluding context."]
  }),
  "limites/calibration": fr => ({
    title: fr ? "Sur dix réponses, combien doivent être exactes pour correspondre aux 80 % de confiance annoncés ?"
      : "How many of ten replies must be correct to match the stated 80% confidence?",
    target: 8, label: fr ? "Réponses exactes" : "Correct replies",
    min: 0, max: 10, step: 1, initial: 5,
    compute: n => [n + " / 10", n * 10 + (fr ? " % de réussite" : "% accuracy"),
      n === 8 ? (fr ? "Confiance et réussite coïncident sur ce petit lot." : "Confidence matches accuracy on this small batch.")
        : (n < 8 ? (fr ? "Excès de confiance de " : "Overconfident by ") : (fr ? "Manque de confiance de " : "Underconfident by "))
          + Math.abs(80 - n * 10) + (fr ? " points sur ce lot." : " points on this batch.")]
  }),
  "ethique/emploi": fr => ({
    title: fr ? "Samira règle son outil en 12 min et gagne 4 min par message. Combien de messages compensent le réglage ?"
      : "Setup takes Samira 12 min. She saves 4 min per message. How many messages offset setup?",
    target: 3, label: fr ? "Messages à traduire" : "Messages to translate",
    min: 0, max: 20, step: 1, initial: 2,
    compute: n => [n + (n === 1 ? " message" : " messages"), minutes(n * 4 - 12, fr),
      fr ? "La traduction économise 4 × " + n + " min. Déduisez les 12 min de réglage."
        : "Translation saves 4 × " + n + " min. Deduct 12 min for setup."]
  }),
  "travail/tableaux": fr => ({
    title: fr ? "Pour 12 lots de papier et 64 € d’autres fournitures, quel prix par lot donne un total de 112 € ?"
      : "For 12 packs of paper and €64 in other supplies, what price per pack brings the total to €112?",
    target: 4, label: fr ? "Prix du lot" : "Price per pack",
    min: 1, max: 10, step: 1, initial: 3,
    compute: n => [fr ? n + " €" : "€" + n, fr ? (64 + 12 * n) + " €" : "€" + (64 + 12 * n),
      fr ? "Le papier coûte " + 12 * n + " €. Le total exclut la livraison."
        : "Paper costs €" + 12 * n + ". The total excludes delivery."]
  }),
  "travail/bilan": fr => ({
    title: fr ? "Le rapport prend 30 min à la main. Après 6 min de rédaction par IA, quelle durée de relecture annule le gain ?"
      : "A report takes 30 min by hand. After a 6 min AI draft, how much review time cancels the saving?",
    target: 24, label: fr ? "Temps de relecture" : "Review time",
    min: 0, max: 30, step: 1, initial: 15,
    compute: n => [n + " min", minutes(30 - 6 - n, fr),
      fr ? "Avec l’IA, il faut " + (6 + n) + " min, relecture comprise. Vérifiez aussi la qualité."
        : "AI plus review takes " + (6 + n) + " min. Check quality before drawing conclusions."]
  }),
  "societe/inclusion": fr => ({
    title: fr ? "Tous les dossiers complets sont admis. Combien d’abandons sur 20 feraient tomber l’admission globale à 50 % ?"
      : "Every complete application is accepted. How many of 20 must drop out to make the overall rate 50%?",
    target: 10, label: fr ? "Formulaires abandonnés" : "Forms abandoned",
    min: 0, max: 19, step: 1, initial: 5,
    compute: n => [n + " / 20", (20 - n) * 5 + (fr ? " % admis" : "% admitted"),
      fr ? "L’école reçoit " + (20 - n) + (n === 19 ? " dossier" : " dossiers") + " sur 20. Sur ces seuls envois, le taux reste de 100 %."
        : "The school gets " + (20 - n) + " of 20 forms. Counting submissions alone always gives 100%."]
  }),
};
