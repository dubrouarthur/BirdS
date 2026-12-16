# Agencement, vision et reprise des conversations

Campagne des 15 et 16 décembre 2026 à partir de `f40cd064`. Les contrôles utilisent
des données synthétiques. Les essais locaux et la sonde de VM ne prouvent pas le passage
d’un compte réel par toutes les étapes de la chaîne.

Le contrôle de publication a validé 1 636 tests JavaScript, 2 183 tests Python et
409 scénarios de référence hors ligne. Les 32 tests ignorés sont exclus. Les 49 tests
des pages juridiques ont aussi réussi. Un essai supplémentaire avec un projet et un
fournisseur simulé a donné une seule revue et un seul relevé de consommation.

## Point de comparaison public

Le [guide de présentation d’Anthropic](https://github.com/anthropics/skills/blob/main/skills/pptx/SKILL.md)
préconise d’examiner les pages rendues, de corriger les défauts et de vérifier à nouveau.
Le [guide de test web](https://github.com/anthropics/skills/blob/main/skills/webapp-testing/SKILL.md)
associe Playwright, l’inspection du DOM et les captures. Ces publications ne décrivent
pas les mécanismes privés de Claude. Les seuils de Bird sont propres à cette implémentation.

## Résultats reproduits

- **Présentation.** Sur trois pages rendues avec LibreOffice, le contrôle antérieur
  laissait passer un libellé entièrement masqué. Le nouveau contrôle signale uniquement
  la diapositive 2. Dans la même zone, la diapositive 2 a zéro pixel du libellé visible
  et la 3 en a 202 après inversion des calques. L’intégration utilise le vrai Runner en
  local et un auteur simulé. Elle retient le premier fichier puis livre un seul fichier
  corrigé. Les tableaux et graphiques sont aussi pris en compte. Le contrôle porte sur
  un rectangle RVB opaque, sans rotation, couvrant entièrement un contenu de premier niveau.
- **Page.** Chromium a repéré trois défauts à 360 px et zéro à 1 280 px sur la même page.
  La mesure utilise les fragments de texte visibles au chargement, en pixels CSS.
  Elle ignore notamment les parents et enfants entre eux, les ellipses volontaires et les
  zones défilantes. Elle se limite à 400 nœuds, 256 fragments, 96 rectangles et quatre
  diagnostics par écran. Elle ne certifie ni le hors-écran ni tous les états interactifs.
  Les observations contiennent la balise, le type, la largeur et la position, sans contenu textuel.
- **Contrôle incomplet.** Une seule largeur mesurée peut être complétée par un chargement
  ciblé, sans rejouer les interactions. Les erreurs déjà vues restent présentes. Le plan
  distingue la page écrite (1/2), le brouillon (0/2) et la vérification terminée.
  Une réparation tronquée ne remplace jamais une version complète. Une feuille de style
  manquante peut être conservée si elle seule a été ajoutée, qu’une largeur a été mesurée
  et qu’aucun défaut n’a été observé. La vérification reste alors incomplète.
- **Vision.** Le profil de production de Bird35B ne transmet pas les images aux outils
  généraux. La revue auxiliaire envoie les captures sur un message utilisateur du même
  modèle et limite le retour à des catégories connues. Une réponse tronquée, tardive ou
  invalide ne produit aucune preuve de lecture. Un reçu concerne la révision examinée.
  Le test du transport HTTP utilise un fournisseur simulé.
- **Fin de génération hors ligne.** Deux instances locales, modèle simulé, fermeture du
  navigateur puis purge du flux simulée à +25 h. Une demande, aucune relecture du flux,
  une réponse et un seul canevas retrouvés sur mobile puis ordinateur, zéro erreur JS.
  L’écriture unique exige le même tour en attente, une conversation déjà synchronisée
  et le respect de ses quotas. Voir [conditions de reprise](RESUME.md).
- **VM privée avant publication.** Sur le point de contrôle autorisé, une machine
  éphémère créée avec le code candidat a exécuté le démarrage une seule fois.
  Interaction validée en 5,73 s. Témoin défectueux en 3,63 s avec détection du défaut
  JavaScript et du chevauchement mobile uniquement. Les deux captures sont décodées.
  La machine a été supprimée. Version du site alors en ligne `8f27c12990d6`.
  La sonde ne met pas à jour les machines déjà actives ni le service partagé.

## Parcours Chromium locaux

Les 100 noms distincts de `scripts/check_chat_ux.py` ont réussi en quatre groupes.
Une première requête à la santé de la démo locale a échoué pour `chat_duplicate_files`.
Six parcours ont ensuite été rejoués avec le dernier affichage des mesures, en français et
en anglais, au clavier et au toucher selon le scénario. Les captures des contrôles et de
l’ouverture du code ont été relues aux formats mobile et ordinateur.

| Parcours | Passage réussi | Rejoué sur l’interface finale |
| --- | --- | --- |
| `account_history_tabs` | 1 | Oui |
| `admin_access` | 1 | — |
| `admin_accounts` | 1 | — |
| `admin_cloud_pricing` | 1 | — |
| `admin_contacts` | 1 | — |
| `admin_factory` | 1 | — |
| `admin_image_name` | 1 | — |
| `admin_model_controls` | 1 | — |
| `admin_model_profiles` | 1 | — |
| `admin_overview` | 1 | — |
| `admin_plan_models` | 1 | — |
| `admin_quality` | 1 | — |
| `admin_subscriptions` | 1 | — |
| `atelier_completion` | 1 | — |
| `atelier_game_touch` | 1 | — |
| `atelier_resume` | 1 | — |
| `attachment_slides` | 1 | — |
| `canvas_three_zip` | 1 | — |
| `chat_compaction` | 1 | — |
| `chat_duplicate_files` | 2 | Oui |
| `chat_entity_cards` | 1 | — |
| `chat_file_batch` | 1 | — |
| `chat_image_edit` | 1 | — |
| `chat_plan` | 1 | Oui |
| `chat_pptx_preview` | 1 | — |
| `chat_quota` | 1 | — |
| `chat_recovery` | 1 | — |
| `chat_reload` | 1 | Oui |
| `chat_resume` | 1 | — |
| `chat_slice_resume` | 1 | — |
| `chat_storage_failure` | 1 | — |
| `cloud_arena` | 1 | — |
| `cloud_center` | 1 | — |
| `cloud_pricing` | 1 | — |
| `code_refresh` | 1 | — |
| `composer_split` | 1 | — |
| `consumption` | 1 | — |
| `factory_notice` | 1 | — |
| `footprint` | 1 | — |
| `github_connector` | 1 | — |
| `home_quick` | 1 | — |
| `home_stability` | 1 | — |
| `image_progress` | 1 | — |
| `kpi` | 1 | — |
| `kpi_compare` | 1 | — |
| `kpi_trend` | 1 | — |
| `model_capabilities` | 1 | — |
| `model_oss` | 1 | — |
| `model_picker` | 1 | — |
| `monthly_badge` | 1 | — |
| `ms365` | 1 | — |
| `ms365_pair` | 1 | — |
| `native_alignment` | 1 | — |
| `native_arrange` | 1 | — |
| `native_chart` | 1 | — |
| `native_coedit` | 1 | — |
| `native_covers` | 1 | — |
| `native_filmstrip` | 1 | — |
| `native_find` | 1 | — |
| `native_guides` | 1 | — |
| `native_image` | 1 | — |
| `native_layers` | 1 | — |
| `native_mobile_text` | 1 | — |
| `native_office_review` | 1 | — |
| `native_reading` | 1 | — |
| `native_recovery` | 1 | — |
| `native_size` | 1 | — |
| `native_structure` | 1 | — |
| `native_table` | 1 | — |
| `native_target` | 1 | — |
| `native_themes` | 1 | — |
| `native_upload` | 1 | — |
| `office_install` | 1 | — |
| `office_keep` | 1 | — |
| `office_tabs` | 1 | — |
| `pagecheck` | 1 | Oui |
| `pagecheck_steps` | 1 | Oui |
| `personal_brief` | 1 | — |
| `project_recovery` | 1 | — |
| `reflexion_slider` | 1 | — |
| `repo_manager` | 1 | — |
| `repo_picker` | 1 | — |
| `session_web` | 1 | — |
| `sso` | 1 | — |
| `studio_cloud` | 1 | — |
| `studio_conflicts` | 1 | — |
| `studio_draft_recovery` | 1 | — |
| `upgrade` | 1 | — |
| `workbook_add_sheet` | 1 | — |
| `workbook_address` | 1 | — |
| `workbook_chart_move` | 1 | — |
| `workbook_delivered_edit` | 1 | — |
| `workbook_draft` | 1 | — |
| `workbook_entry` | 1 | — |
| `workbook_resume` | 1 | — |
| `workbook_retry` | 1 | — |
| `workbook_selection` | 1 | — |
| `workbook_single` | 1 | — |
| `workspace_live` | 1 | — |
| `workspace_studio` | 1 | — |
