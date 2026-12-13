# Agent, présentations et abonnements du 13 décembre 2026

## Pourquoi les présentations étaient trop légères

Trois choix se renforçaient. Le guide de présentation native recommandait de passer à la rédaction après une première fiche encyclopédique et de placer les explications dans les notes. Le contrôle de complétude pouvait accepter les chiffres dans les seules notes. Dans l’éditeur libre, une consigne de trois à cinq points de 25 mots maximum et une étape de raccourcissement pouvaient éliminer un argument ou une référence.

La rédaction privilégie maintenant le contenu demandé, les éléments qui étayent le message et leur interprétation. L’agent peut chercher les faits manquants si la recherche est autorisée. Un conseil facultatif repère les répétitions du titre et les chiffres cachés dans les notes. Les demandes de format court, de révision et de traduction gardent la priorité. Le parcours historique 4B reste inchangé.

| Essai sur données fictives | Observation |
| --- | --- |
| [Page pauvre](../screenshots/abonnements-agent-2026-12-13/thin-3.png) et [exemple enrichi](../screenshots/abonnements-agent-2026-12-13/dense-3.png) | Le contrôle distingue le titre répété d’une explication qui montre la proportion mesurée et sa limite. Les deux exemples ont été construits pour le test. |
| [Chat](../screenshots/abonnements-agent-2026-12-13/chat-2.png) | Les trois explications denses sont conservées dans le fichier natif. |
| [Complément 4:3](../screenshots/abonnements-agent-2026-12-13/office-720-1.png) et [16:9](../screenshots/abonnements-agent-2026-12-13/office-960-2.png) | Les diapositives de contenu acceptent jusqu’à 560 unités UTF-16 dans cette action Office. Les zones de texte peuvent être séparées et rééditées. Un avertissement signale un risque de débordement. |

Vrais fichiers PPTX ouverts localement et rendus avec LibreOffice. Le modèle de rédaction et l’hôte Microsoft 365 ont été simulés pour ces cas. Le gain moyen avec le modèle actif et le rendu dans PowerPoint restent à mesurer.

## Agent et chat

- La vérification finale porte sur la révision sauvegardée. L’agent dispose d’assertions pour la disparition d’un élément et pour une modification visible, y compris au clavier. Une animation autonome ne suffit pas à valider un déplacement.
- Sans scénario fourni, Bird cherche une action simple et réversible sur la page locale isolée. Les tests emploient des données fictives. Le cas du menu « Jouer » vérifie sa disparition. Il ne valide ni la géométrie du vélo ni le déroulement complet de la partie. Les captures du pilote actuel précèdent les actions, qui sont testées à 1 280 px.
- Un contrôle interrompu conserve les mesures obtenues. En présence d’une animation ou d’un parcours, il peut réessayer la largeur manquante si le délai restant le permet. Il évite de répéter une interaction déjà commencée.
- [Un seul fichier](../screenshots/abonnements-agent-2026-12-13/fr-mobile.png) après reprise, avec préservation des contenus distincts. Le test du flux simulé vérifie aussi le téléchargement après rechargement. Si le stockage local refuse également la sauvegarde de secours, le navigateur reste le seul endroit où le travail est présent.
- [Sources et document](../screenshots/abonnements-agent-2026-12-13/fr-reload.png) restent accessibles sans empiler les fiches intermédiaires. Une demande explicite permet de les afficher. Les cas d’homonymie testés ne garantissent pas la désambiguïsation de tous les noms propres.
- [Serveurs en pause](../screenshots/abonnements-agent-2026-12-13/sheet-fr.png) propose À propos et Visiter l’Académie.

## Offres et consommation

| Profil | Prix mensuel | Messages par jour | Dont missions Agent par jour |
| --- | ---: | ---: | ---: |
| Non connecté | 0 € | 10 | 2 |
| Free | 0 € | 100 | 10 |
| Premium | 19,99 € | 1 000 | 100 |

Valeurs initiales du déploiement standard, modifiables dans le [catalogue](../screenshots/abonnements-agent-2026-12-13/catalogue-fr-1366.png). Le prix sert à la gestion des offres. Aucun prélèvement, paiement ou renouvellement automatique. Les compteurs des visiteurs dépendent du navigateur et des contrôles d’adresse réseau. Les historiques nominatifs concernent les comptes connectés.

L’administration permet de créer et modifier les offres, d’affecter un compte et de régler les [accès](../screenshots/abonnements-agent-2026-12-13/access-en-360.png) au chat, à l’agent, aux fichiers, au Studio, à Office, aux connecteurs et aux images. [La réflexion](../screenshots/abonnements-agent-2026-12-13/levels-fr.png) et le mode Auto tiennent compte du plafond de l’offre. Les limites de sécurité globales restent prioritaires. [Suivi de consommation](../screenshots/abonnements-agent-2026-12-13/consumption-desk-fr-light-today.png).

Les tests de compteurs et de droits ont utilisé PostgreSQL local et des comptes fictifs. La migration additive Supabase a été appliquée et les droits des tables et fonctions contrôlés. Les parcours visuels de l’administration et du compte utilisent des réponses simulées.

## Inférence

Réglage observé sur le Full lors du test du 13 décembre, conservé sans modification.

```text
-tp 1 --trust-remote-code --served-model-name bird-35b --max-model-len 65536 --max-num-seqs 2 --max-num-batched-tokens 8192 --gpu-memory-utilization 0.94 --enable-auto-tool-choice --tool-call-parser qwen4 --reasoning-parser qwen4
```

Deux petites demandes simultanées en français et anglais ont obtenu leur premier jeton en 0,58 et 0,61 s. Cet essai réel valide l’accès au modèle. Il reste à comparer avec les réglages précédents sur des missions longues et à charge équivalente. Endpoint remis en pause à la fin de l’essai.

[Priorités et critères de validation](../ROADMAP.md) · [Contrôles de l’agent inspirés de Gemini CLI et de Qwen Code](agent-fiabilite-2026-12-13.md)
