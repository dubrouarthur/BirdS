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

## Corrections sur plusieurs tours

Le lot du 14 décembre contient **318 scénarios hors ligne**, dont 11 ajoutés sur ces parcours. Leurs **715 variantes** ont réussi. Les réponses des modèles sont simulées. Les contrôles ci-dessous distinguent la lecture des fichiers, le rendu et l’interaction. Les décomptes de ces essais complémentaires peuvent se recouper avec le lot.

| Parcours | Défaut reproduit et résultat | Limite |
|---|---|---|
| [Retouche PowerPoint](../../tests/test_office_turn_cli.py) | Après une première écriture, le fond était orange et le texte restait en Calibri. Qwen Code a reçu le signalement de la seule police manquante sur la diapositive 2. La seconde écriture reprend la copie, conserve le fond et applique Georgia. La carte téléchargée contient la v3 et les deux écritures restent dans l’historique. | CLI et fichiers réels, séquence de choix simulée. La réception du diagnostic est vérifiée. Le choix spontané de corriger reste à mesurer avec un modèle connecté. |
| [Photo et styles](../../tests/test_office_visual_revision.py) | Une image hors cadre, trop petite, masquée ou transparente ne suffit plus à confirmer l’ajout. Les contrôles de police globale évitent les demandes limitées au titre. | Le contrôle géométrique et les propriétés du fichier ne prouvent ni le sujet d’une photo ni son absence de recouvrement par un autre objet. |
| [Traduction de présentation](../../tests/test_translate_deck_review.py) | Le rendu LibreOffice de la première page à 1 440 × 1 080 px conserve les pixels de l’image, du corps du tableau et du graphique sous son titre. L’en-tête du tableau et le titre du graphique ont changé. Le fichier rouvert conserve ses notes traduites et ses valeurs. | Des libellés de graphique liés aux données peuvent rester dans la langue source. Le chat précise les pages concernées. SmartArt testé sur une référence XML. |
| [Classeur régional](../../tests/test_excel_scoped_names.py) | Le taux global donnait 150 au lieu de 70. Après correction, les montants Nord et Sud valent 30 et 40, puis 30 et 80. Les deux totaux et les séries du graphique concordent après réouverture et recalcul dans LibreOffice Calc, sans les résultats préenregistrés. | Formules et graphiques réels sur données fictives. Microsoft Excel reste à contrôler. |
| [Formulaire PDF](../../tests/test_pdf_form_read.py) | La lecture du libellé masquait la présence d’un champ. L’outil local signale désormais la page et prévient que les valeurs peuvent manquer. Le test vérifie les octets du PDF et l’absence de la valeur masquée dans le texte renvoyé. | Cette étape couvre la lecture. L’écriture de champs et leur relecture restent à tester. |
| [Formulaire web](../../tests/test_code_path.py) | Le bouton ajoutait une tâche et Entrée échouait. Le Runner local a obtenu 1 réussite sur 2, puis 2 sur 2 après correction. Chromium a testé au clavier et par clic, à 360 et 1 280 px. Le test de conversation simulé conserve le scénario échoué même après un changement de contrôle au message suivant. | Dans le chat classique, le projet conserve six parcours au maximum. La reprise dépend des métadonnées, de la branche, de la révision initiale et de la page d’entrée. L’Atelier Qwen contrôle séparément les parcours du tour. |

Le [banc de régression](../../scripts/bird_benchmark.py) se lance avec `.venv/bin/python -IB scripts/bird_benchmark.py --run all`. Les 20 essais du [parcours Office avec Qwen Code](../../tests/test_office_turn_cli.py) ont réussi après ajout du binaire LibreOffice au chemin du Runner de test local. Six essais de rendu avaient échoué sans cet accès. Le Runner déployé est inchangé.

Les parcours Chromium du chat ont contrôlé les détails d’une vérification partielle, l’aperçu PowerPoint, le plein écran, la déduplication et le téléchargement après rechargement, en français et anglais. Ces essais utilisent une démo locale. Aucune mesure comparative en conditions réelles avec Hermes Agent ne s’en déduit.
