# BirdCloud et BirdAgent

BirdAgent prépare des documents et développe des applications. BirdCloud héberge et gère ce même agent. Vous pouvez aussi l’installer sur vos serveurs, choisir le modèle et limiter ses accès.

## Architecture actuelle

| Composant | Rôle | Points d’entrée |
|---|---|---|
| BirdCloud | Le service hébergé vérifie les accès du compte et prépare les outils du chat. | `birds/web/backends.py`, `subscriptions.py` |
| BirdAgent installé | La commande prend les fichiers choisis, prépare un espace temporaire et s’adresse au seul serveur configuré. | `birds/agent_cli.py` et [guide d’installation](BIRD_AGENT.md) |
| Agent partagé | Le moteur traite les appels d’outils, leurs résultats et les corrections. Le profil compact réduit les outils auxiliaires. Le profil hébergé dépend du modèle et des droits. | `birds/harness/agent.py`, `agentfirst.py`, `chatroute.py`, `repair.py` |
| Modèles | Le client installé parle à une API de chat compatible OpenAI. Il liste et vérifie les modèles déjà servis par vLLM ou Ollama. L’exploitation des serveurs reste à la charge de l’administrateur local. | `birds/harness/llm.py`, `bird-agent models`, `bird-agent doctor --check-tools` |
| Documents | Lecture de la version courante, opérations ciblées et comparaison après réouverture. Word, Excel et PowerPoint ont chacun des contrôles spécifiques. | `birds/harness/officetools.py`, `office.py`, `workbook/` |
| Atelier | Environnement et navigateur lorsque le service et les permissions les autorisent. La commande compacte exclut le réseau des outils, les scripts et les connecteurs. | `birds/canvas/`, `birds/workshop/` |
| Administration | Les profils, quotas et affectations de comptes ont leur propre cycle de vie. Le catalogue commercial possède son historique de publication. | `birds/web/admin/subscriptions.js`, `birds/web/cloud_pricing.py`, PostgreSQL |

BirdModel est une option de modèle dédié adaptable sur devis. Le mode installé ne bascule pas automatiquement vers BirdCloud. Les extraits de documents envoyés au serveur de modèle restent soumis à sa politique de traitement.

### Contrat commun

Un changement de mode d’hébergement doit conserver les règles de révision, de correction et de validation des résultats. Les tests de parité appliquent deux corrections successives au même Word sur les profils hébergé et compact. Ils contrôlent le titre, le tableau et l’original, puis vérifient que le résumé exclut un graphique inventé par le modèle simulé. La commande compacte travaille sur les fichiers explicitement fournis. Le dépôt contient aussi le serveur web de Bird.

Pour le code, la vérification d’un rendu et la réussite d’un parcours sont deux observations distinctes. Les résultats d’un test de clic échoué restent visibles avec les captures. Un délai dépassé ne justifie pas à lui seul de modifier le code.

## Plan d’action

| Priorité | Chantier | État et critère de sortie |
|---|---|---|
| P0 | Une seule boucle de correction | Testé sur le moteur partagé avec des réponses simulées. Un lot d’outils tronqué ne doit déclencher aucune des écritures de ce lot. Une relance ciblée est possible si le temps le permet. Après un nouvel échec, indiquer ce qui manque. |
| P0 | Édition au fil de la conversation | Word, Excel et PowerPoint rouverts pendant les tests. Étendre à une demande mêlant fichiers et mail. Une correction doit viser la bonne révision et conserver les autres éléments. |
| P0 | Développement logiciel | Le banc de test du devis vérifie les calculs, la suppression et la persistance sur mobile et ordinateur. Évaluer les correctifs produits par les agents. Rendre l’Atelier installable sur des machines isolées avec des permissions explicites. |
| P0 | Tarifs, comptes et droits | Publication et retrait testés avec PostgreSQL local. L’admin compare les prix et prépare les offres manquantes. Contrôler chaque affectation avant déploiement. Aucun changement de contrat implicite. |
| P0 | Décompte des crédits | À construire avant la vente. Associer chaque opération à une version de prix, réserver le montant, dédupliquer les reprises, solder la consommation réelle et libérer les réservations abandonnées. Tester annulations et requêtes simultanées. |
| P1 | Fidélité des documents | Recalculer les classeurs dans une suite bureautique et examiner les pages rendues. Vérifier polices, débordements, notes, graphiques et éléments modifiables. Donner accès aux différences et à l’annulation. |
| P1 | Vérifications Playwright | La carte signale les parcours en échec ou interrompus. Généraliser la séquence action, contrôle de son effet, correction et nouvel essai à 360 et 1 280 px. Associer les captures à la révision livrée. Une capture seule ne valide aucune interaction. |
| P1 | Installation et petits modèles | La commande a été testée sur Linux avec un serveur simulé. Qualifier les clients Windows et macOS et les vrais serveurs vLLM et Ollama. Rejouer les mêmes demandes en français et en anglais, limiter les outils visibles et comparer le coût par dossier validé. |
| P1 | Comparaison avec Hermes Agent | Exécuter le dossier logistique avec le même modèle, le même temps maximal, les mêmes fichiers et des capacités équivalentes. Conserver les résultats bruts et faire juger les rendus à l’aveugle. |
| P2 | Travail en entreprise | Reprise après interruption, autorisations par organisation, historique des actions, connecteurs à droits limités et procédures réutilisables après validation humaine. Tester avec deux organisations isolées. |

## Tarification proposée

| Formule | Prix TTC par compte | Crédits par mois | Marge directe estimée |
|---|---|---|---|
| Découverte | 0 € | 20 | Coût estimé de 0,032 € |
| Essentiel | 1 € par mois, payé 12 € par an | 120 | 74,22 % |
| Plus | 5 € par mois | 600 | 70,72 % |
| Premium | 19,99 € par mois | 3 000 | 73,05 % |
| À la demande | 0,36 € par million de jetons en entrée et 2,16 € en sortie | Recharge minimale de 5 € | 61,36 % au minimum de recharge |

Un million de jetons en entrée et 250 000 en sortie représentent 0,90 € TTC. Pour les forfaits, un crédit représente dans la simulation 4 000 jetons en entrée et 1 000 en sortie, soit 0,0006 € de coût d’inférence. Le profil non connecté conserve ses propres limites. Une instance dédiée BirdModel proposée à partir de 8 € HT par heure doit coûter au plus 3,20 € par heure, tous coûts directs inclus, pour atteindre 60 %.

La marge est le revenu HT diminué des coûts directs, divisé par le revenu HT. Les calculs supposent une TVA de 20 %, un dollar pour un euro, des coûts de 0,06 $ et 0,36 $ par million de jetons en entrée et en sortie, aucun rabais de cache et des frais de 2,2 % du TTC plus 0,25 € par paiement. La réserve d’exploitation vaut 10 % du HT à la demande. Pour les forfaits, elle vaut respectivement 0,02 €, 0,10 €, 0,50 € et 2 € par compte et par mois. La répartition fictive de 900, 60, 30 et 10 comptes consommant tous leurs crédits donne 63,94 % de marge. Toute variation des coûts, de la répartition ou de l’usage des outils peut faire passer la marge réelle sous 60 %.

## Exploitation du catalogue

1. Tester la migration additive `deploy/supabase/migrations/20261214160000_birdcloud_pricing.sql` dans une base de préproduction avec les migrations de comptes et d’abonnements. La grille initiale est privée.
2. Dans **Admin → Abonnements**, régler forfaits, crédits, prix par million de jetons et minimum de recharge. Les montants des forfaits sont stockés en centimes et ceux des jetons en microeuros par million. Sauvegarder la grille masquée pour la garder privée. Masquer un catalogue déjà public le retire du site.
3. Vérifier séparément les droits et quotas par offre, notamment les niveaux de réflexion. Les limites actuelles portent entre autres sur les messages et missions. Elles ne débitent pas encore ces crédits. Toute attribution à un compte reste une action distincte.
4. Confirmer la publication pour afficher toute la grille sur À propos. Le serveur compare les seuils de marge sans arrondi et refuse une version périmée. L’API publique renvoie uniquement les prix et les crédits publiés. Le site affiche « Tarifs sur demande » si la grille est indisponible ou masquée.
5. Avant tout encaissement, qualifier avec les coûts réels le suivi par compte, la facturation, les renouvellements, les taxes et les remboursements. Aucune opération de paiement ne fait partie de cette version.

## Comment mesurer l’avance de Bird

Le premier cas demande de rectifier une dépense de transport à 102 k€ au deuxième échange. Les montants attendus après correction sont 225 k€ de budget, 241 k€ de dépenses et 16 k€ de dépassement. Le classeur doit conserver ses formules et sa feuille masquée. Les deux synthèses doivent reprendre ces chiffres sans divulgation de la feuille masquée.

```sh
python -I scripts/bench_office_delivery.py make /tmp/mission
# Fournir budget.xlsx et 01.txt, puis 02.txt dans la même conversation.
# Recueillir uniquement les livrables finaux dans un répertoire distinct.
python -I scripts/bench_office_delivery.py score /tmp/livraison
```

Le deuxième cas demande d’ajouter une remise à une application de devis. Le test Playwright ajoute deux articles, vérifie les calculs, recharge la page, supprime une ligne et vérifie à nouveau les montants à 360 et 1 280 px. Il pénalise une interface figée ou la perte de données. Le test d’exemple utilise une application synthétique. Il reste à faire produire les applications par les agents à comparer.

Exécuter le contrôle du code tiers uniquement dans une machine jetable hors ligne, sans secrets, avec livraison en lecture seule et limites de temps et de ressources. L’option `--isolated` confirme que cette isolation existe déjà. Elle ne la met pas en place.

```sh
node scripts/bench_code_delivery.cjs make /tmp/mission-code
# Envoyer les deux consignes successivement, puis récupérer les fichiers statiques finaux.
node scripts/bench_code_delivery.cjs score /tmp/livraison-code --isolated
```

Comparer le taux de dossiers intégralement corrects, le coût total divisé par le nombre de dossiers réussis, le délai médian et le taux de faux succès. Compter aussi les dossiers sans résultat. Un doublon, une fuite détectée ou un fichier illisible invalide la livraison Office. Compléter le contrôle automatique par une revue humaine de la conversation et des rendus. Les tests du correcteur utilisent des fichiers synthétiques. Aucun classement entre produits n’en découle.

## Références de conception

- [Hermes Agent](https://hermesagent.com/docs/user-guide/features/tool-search) permet de découvrir les outils selon le besoin. Son [guide Ollama](https://hermesagent.com/docs/guides/local-ollama-setup) et [OpenClaw](https://github.com/openclaw/openclaw/blob/main/docs/providers/ollama.md) motivent le contrôle des capacités réelles du serveur. [Qwen Code](https://github.com/QwenLM/qwen-code) sert de référence pour les extensions et la délégation.
- [ONLYOFFICE](https://github.com/ONLYOFFICE/DesktopEditors) pour le poste de travail, [Copilot dans PowerPoint](https://support.microsoft.com/en-us/powerpoint/copilot/create-a-new-presentation-with-copilot-in-powerpoint) pour les modèles graphiques, [ChatGPT dans Excel](https://chatgpt.com/apps/spreadsheets/) pour les cellules modifiées et [Claude dans Microsoft 365](https://claude.com/resources/articles/collaborate-with-claude-across-excel-powerpoint-word-and-outlook) pour les dossiers impliquant plusieurs applications.
- [SpreadsheetBench](https://github.com/RUCKBReasoning/SpreadsheetBench), [OfficeBench](https://github.com/zlwang-cs/OfficeBench) et [GDPval](https://huggingface.co/datasets/openai/gdpval) pour élargir le test à des tâches variées. Les comparaisons restent à exécuter.
