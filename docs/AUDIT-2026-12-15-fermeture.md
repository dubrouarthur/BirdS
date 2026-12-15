# Reprise après fermeture du navigateur

Campagne du 15 décembre 2026 à partir de `6e7655b7`. Les données de ces essais sont fictives.
Les résultats ci-dessous ont été obtenus avant publication.

Le contrôle de publication a validé 1 635 tests JavaScript, 1 997 tests Python
et 409 scénarios de référence hors ligne. Les 32 tests ignorés sont exclus du total.
Au premier passage, la simulation ramenait le délai de déconnexion à 50 ms et pouvait
se terminer avant la première écriture. Elle fait désormais avancer l’horloge du tour
après confirmation de la sauvegarde, sans modifier la durée de grâce. Le contrôle
complet a été relancé après cet ajustement.

## Ce que les essais reproduisent

Pour le mini-site du Val de Loire, le navigateur envoie la question, attend la confirmation
de l’enregistrement de l’identifiant sur le compte puis se ferme complètement. Le modèle
de test met 55 secondes à produire un canevas et une réponse. Une seconde instance reçoit
la demande de reprise. Elle ne partage ni le registre des flux ni le navigateur de la première.
Seuls la session du compte, les clés de test et les deux magasins chiffrés permettent la reprise.

Le scénario est passé trois fois. Lors du dernier passage, la première instance a fini
54,23 secondes après la déconnexion. La seconde a relu le journal du compte. Le chat
affichait une réponse et un canevas, toujours présents à la troisième ouverture sur ordinateur.
Il y a eu un seul envoi de question, un appel du modèle, une lecture de reprise et aucune
erreur JavaScript. Le test utilise Chromium avec écran tactile simulé de 390 px, puis 1 340 px.
Il ne couvre pas une interruption du processus serveur pendant un appel fournisseur.

## Contrôles reproductibles

- `tests/test_history_replay.py` utilise deux applications et des magasins de test communs.
  Les cas incluent déconnexion signalée par le lecteur ou lors de l’écriture, arrêt explicite,
  réponse plus rapide que la sauvegarde, curseurs, expiration, compte différent, effacement
  et retrait du consentement. Un seul débit est attendu sur le compteur simulé.
- `account_history_tabs` ferme tous les contextes et repart avec le seul cookie de session en mémoire.
  Deux lectures répondent 404. La troisième retrouve la réponse. Après la sauvegarde, une autre
  réouverture ne doit relancer ni la génération ni la reprise.
- `chat_resume` rejoue aussi une minute en arrière-plan avec une horloge simulée. Au retour, le
  navigateur laisse arriver les données en attente avant de rétablir un flux silencieux.
  La relecture de ces deux parcours après le changement du message d’interruption passe également.
- Avant modification, la sonde en ligne de VM privée a repris sa session, exécuté la préparation
  une fois, testé la page à 360 et 1 280 px et détecté l’erreur JavaScript témoin. La suppression
  de la VM a été confirmée. Cette sonde teste l’environnement de calcul indépendamment du chat.

## Parcours Chromium locaux

Les quatre groupes de `scripts/check_chat_ux.py --shots … --only …` couvrent chacun 25 noms
distincts. Les 100 noms attendus ont été rapprochés des résultats. Les services externes de ces
parcours sont simulés. Le détail des limites de durée figure dans [Reprise](RESUME.md).

| Groupe | Parcours | Réussis |
|---|---|---|
| A | `home_stability`, `session_web`, `chat_resume`, `native_table`, `native_chart` | 5/5 |
| A | `workbook_single`, `workbook_resume`, `workbook_chart_move`, `native_guides`, `native_filmstrip` | 5/5 |
| A | `office_tabs`, `pagecheck_steps`, `studio_conflicts`, `chat_pptx_preview`, `native_covers` | 5/5 |
| A | `native_arrange`, `canvas_three_zip`, `chat_entity_cards`, `admin_access`, `sso` | 5/5 |
| A | `cloud_center`, `atelier_completion`, `factory_notice`, `admin_cloud_pricing`, `footprint` | 5/5 |
| B | `model_picker`, `studio_cloud`, `model_capabilities`, `native_office_review`, `native_size` | 5/5 |
| B | `native_image`, `workbook_delivered_edit`, `image_progress`, `native_reading`, `workbook_selection` | 5/5 |
| B | `native_alignment`, `native_mobile_text`, `admin_contacts`, `chat_file_batch`, `kpi` | 5/5 |
| B | `native_find`, `workbook_entry`, `chat_slice_resume`, `consumption`, `admin_model_controls` | 5/5 |
| B | `admin_subscriptions`, `account_history_tabs`, `repo_manager`, `admin_factory`, `admin_plan_models` | 5/5 |
| C | `model_oss`, `reflexion_slider`, `home_quick`, `native_coedit`, `office_keep` | 5/5 |
| C | `attachment_slides`, `workbook_retry`, `chat_image_edit`, `workbook_add_sheet`, `ms365_pair` | 5/5 |
| C | `composer_split`, `workbook_draft`, `project_recovery`, `chat_storage_failure`, `kpi_trend` | 5/5 |
| C | `native_layers`, `code_refresh`, `chat_plan`, `monthly_badge`, `cloud_pricing` | 5/5 |
| C | `admin_quality`, `chat_reload`, `chat_compaction`, `admin_model_profiles`, `personal_brief` | 5/5 |
| D | `cloud_arena`, `repo_picker`, `chat_recovery`, `native_upload`, `native_structure` | 5/5 |
| D | `native_recovery`, `workbook_address`, `office_install`, `native_target`, `ms365` | 5/5 |
| D | `github_connector`, `pagecheck`, `studio_draft_recovery`, `chat_quota`, `kpi_compare` | 5/5 |
| D | `native_themes`, `atelier_game_touch`, `chat_duplicate_files`, `upgrade`, `admin_accounts` | 5/5 |
| D | `admin_overview`, `atelier_resume`, `workspace_live`, `admin_image_name`, `workspace_studio` | 5/5 |
