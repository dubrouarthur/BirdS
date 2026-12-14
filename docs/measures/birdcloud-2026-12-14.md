# BirdCloud et BirdAgent · Contrôles du 14 décembre 2026

Les exemples comportent des données fictives. Les captures viennent du chat local dans Chromium et des exports Office ouverts dans LibreOffice. Les services de compte, le modèle et les réponses des fournisseurs ont été simulés. Aucune dépense ni transmission de document client.

## Consommation dans le chat

La barre **Ce mois** suit la consommation estimée. Un clic ouvre le détail du compte. Au clavier, utiliser Tab puis Entrée. Le pourcentage précis est accessible au survol et aux lecteurs d’écran. Le chat ne montre ni les coûts d’achat ni les crédits internes.

![Compte de démonstration et consommation du mois en bas de la barre latérale](../screenshots/birdcloud-2026-12-14/chat-consommation.png)

Sur téléphone, la barre reste en haut du chat si le menu est fermé. Quand les actions Session et Livrables sont visibles à 320 pixels, elle se place sous le titre pour garder le bouton Nouvelle conversation accessible.

![Chat mobile avec Session, un fichier et la barre mensuelle](../screenshots/birdcloud-2026-12-14/chat-session.png)

[Parcours Chromium](../../tests/e2e/monthly_badge.spec.js) sur ordinateur à 1 280 px et sur mobile à 320 et 360 px. La consommation passe de zéro à 38 puis 100 %. Une réponse associée à un autre compte donne un trait discontinu, jamais la mesure d’un tiers. La déconnexion retire les deux boutons.

## PowerPoint

Les noms de ville et l’en-tête « Échéance » étaient coupés. La nouvelle répartition des colonnes et des hauteurs laisse les mots entiers, sans recouvrir le pied de page. Le tableau reste modifiable dans la présentation.

### Avant

![Ancienne diapositive avec des coupures dans les noms](../screenshots/birdcloud-2026-12-14/diapo-avant.png)

### Après

![Diapositive corrigée, avec villes et dates sur une ligne](../screenshots/birdcloud-2026-12-14/diapo-apres.png)

Le [test de mise en page](../../tests/test_office_deck_layout.py) couvre les thèmes clair et sombre et la répétition des en-têtes lorsque le tableau exige plusieurs diapositives.

## Word

La note tient sur une page, décision et budget compris. Un essai distinct sur une annexe de 500 lignes a retrouvé tous les identifiants dans l’ordre, contre 199 dans le premier export. Au-delà du plafond de cellules, l’outil demande de découper le tableau. [Tests des notes et annexes](../../tests/test_word_memo.py).

![Note avec budget et conditions de déploiement sur une page](../screenshots/birdcloud-2026-12-14/note-decision.png)

## Deux corrections dans trois documents

Le [scénario de révision](../../tests/test_office_bench_turns.py) fait passer la dépense de transport de 89 à 102 puis 96 k€. Les outils de l’agent écrivent puis rouvrent le classeur, la note et les diapositives. Le budget final de 225 k€ et les dépenses de 235 k€ donnent un dépassement de 10 k€ repris dans le brouillon de courriel. Aucun courriel n’est envoyé. Le test vérifie aussi que les six fichiers des deux premières versions restent intacts.

À vérifier ensuite dans les applications Microsoft 365 et avec un modèle connecté. Le [plan d’action](../BIRDCLOUD_AGENT.md#plan-daction) suit ces essais et la comparaison en aveugle avec d’autres agents.
