# Quatre essais pour l’agent Bird

Les quatre pistes ci-dessous complètent la note du 12 décembre 2026. Elles s’appuient sur les mêmes révisions publiques de Gemini CLI et de Qwen Code 1.0.0-preview.2. Les critères proposés restent à mesurer. Aucun changement de modèle, d’exécutable ou de fenêtre de contexte n’est nécessaire pour commencer les essais.

## Gemini CLI

**Mise à jour du 13 décembre.** Le [premier essai de relecture](cycle-2026-12-13-0600.md)
retrouve la valeur et la révision sur 30 séquences locales avec un modèle simulé.
La relecture augmente le volume de texte envoyé. Le gain éventuel de temps et de jetons
reste à mesurer avec une lecture ciblée et un modèle réel.

### 1. Donner la priorité aux résultats utiles dans une tâche longue

Pendant une révision, Bird doit pouvoir retrouver un chiffre lu vingt étapes plus tôt. Dans `birds/harness/agent.py`, `_fit_window` réduit le raisonnement ancien. Les résultats d’outils peuvent ensuite être raccourcis par `shrink_messages` en cas de dépassement.

Gemini CLI [protège les résultats récents et certaines décisions](https://github.com/google-gemini/gemini-cli/blob/2ecf9dce45c43d3277b417a482ec70965cc66203/packages/core/src/context/toolOutputMaskingService.ts#L32-L65), puis [conserve les sorties volumineuses à part avec un extrait](https://github.com/google-gemini/gemini-cli/blob/2ecf9dce45c43d3277b417a482ec70965cc66203/packages/core/src/context/toolOutputMaskingService.ts#L160-L230).

**Essai Bird.** Commencer par les lectures de fichiers natifs du tour actif. Quand le budget devient serré, remplacer les lectures anciennes par un extrait, le nom du fichier, son empreinte et la plage relisible. Réutiliser la copie déjà autorisée dans la session. Conserver intégralement les consignes, les erreurs encore ouvertes, la dernière lecture et les décisions de l’utilisateur. Si la révision change, demander une nouvelle lecture.

**Validation.** Comparer 30 séquences identiques à fenêtre constante, dont une valeur au milieu d’un tableau et une correction manuelle entre deux lectures. Exiger les mêmes valeurs, cellules et versions dans les 30 cas. Mesurer les jetons d’entrée cumulés, les relectures et le délai total, cache compris. Garder le fonctionnement actuel si la réduction dégrade l’exactitude ou ralentit le tour. Étendre `tests/test_context_gap.py` et `tests/test_reasoning_trim.py`.

### 2. Éviter qu’un modèle saturé reçoive encore des tâches facultatives

Le relais Bird limite déjà la reprise d’une première requête après un HTTP 429 dans `birds/workshop/relay.py::_infer`. Le risque suivant est de multiplier les requêtes annexes, notamment les suggestions, pendant une saturation.

Gemini CLI [distingue quota, capacité et tentative déjà consommée](https://github.com/google-gemini/gemini-cli/blob/2ecf9dce45c43d3277b417a482ec70965cc66203/packages/core/src/availability/modelAvailabilityService.ts#L48-L132) et [réinitialise le droit à une tentative au tour suivant](https://github.com/google-gemini/gemini-cli/blob/2ecf9dce45c43d3277b417a482ec70965cc66203/packages/core/src/availability/modelAvailabilityService.ts#L154-L160).

**Essai Bird.** Avec un signal explicite de saturation fournisseur, suspendre temporairement les générations facultatives de la cible concernée. Respecter `Retry-After`. Distinguer les limites propres au compte, la capacité du service et les erreurs réseau. Préserver la priorité des demandes utilisateur, le modèle choisi et les plafonds de relance actuels. Aucune sonde d’inférence supplémentaire.

**Validation.** Simuler deux comptes et deux modèles avec une horloge contrôlée. Vérifier qu’un quota personnel n’affecte personne d’autre, qu’aucune suggestion ne part vers la cible saturée pendant le délai et que le service reprend à l’expiration. Aucun rejeu après un appel d’outil ou un flux commencé. Compter les appels par tour et les 429 dans `tests/test_engine_relay.py` et `tests/test_models.py`.

## Qwen Code 1

### 3. Poser une question sans modifier le travail en cours

« Pourquoi compares-tu ces deux années ? » peut appeler une explication pendant que Bird prépare un rapport. Aujourd’hui, `work_steer` permet d’envoyer une consigne à la tâche active.

Qwen Code [isole une question dans une seule génération, sans exécution d’outil](https://github.com/QwenLM/qwen-code/blob/2949d6b9fe1f3e122b16dcdc14639a7afe2cf4df/packages/core/src/core/side-question.ts#L157-L208). Son [instantané de requête](https://github.com/QwenLM/qwen-code/blob/2949d6b9fe1f3e122b16dcdc14639a7afe2cf4df/packages/core/src/core/cache-safe-query-snapshot.ts#L23-L64) associe modèle, identité et autorisations.

**Essai Bird.** Ajouter une action discrète « Poser une question » à côté du suivi de tâche. Répondre à partir de la dernière étape visible et confirmée. Bloquer les outils côté serveur, limiter à une génération comptabilisée et séparer l’annulation de celle de l’Atelier. Si le contexte manque, le dire. Seule une action explicite peut transmettre la question comme consigne.

**Validation.** Pendant la création d’un PPTX, poser une question contenant une demande de suppression, simuler un appel d’écriture interdit puis annuler la question. Exiger zéro outil exécuté, plan et historique principal inchangés, fichier final identique et aucune lecture entre comptes. Mesurer la latence ajoutée à la tâche principale. Compléter `tests/test_work_steer.py` et `tests/test_atelier_turn.py`.

### 4. Annuler les changements d’un tour sur les seuls fichiers choisis

Bird propose déjà la comparaison et la restauration complète d’un commit dans `birds/web/codegit_web.py`. Pour un mini-site, on peut vouloir retrouver le CSS précédent tout en gardant les nouveaux textes et images.

Qwen Code calcule [les différences par fichier depuis un message](https://github.com/QwenLM/qwen-code/blob/2949d6b9fe1f3e122b16dcdc14639a7afe2cf4df/packages/core/src/file-history/file-history.ts#L628-L684) et [signale séparément les restaurations réussies et impossibles](https://github.com/QwenLM/qwen-code/blob/2949d6b9fe1f3e122b16dcdc14639a7afe2cf4df/packages/core/src/file-history/file-history.ts#L523-L587). La sélection manuelle des fichiers serait une adaptation propre à Bird.

**Essai Bird.** Relier le tour aux commits avant et après intervention. Afficher les différences et laisser choisir les fichiers. Valider à nouveau propriétaire, branche et empreintes sous verrou. Refuser toute divergence sur la sélection. Après confirmation, créer un commit réversible qui laisse les autres fichiers intacts.

**Validation.** Sur cinq fichiers dont un binaire, modifier le CSS à la main après l’aperçu. Vérifier que le conflit annule toute écriture. Après actualisation, restaurer deux autres fichiers et comparer les cinq empreintes. Tester aussi un renommage, une suppression, un commit absent et un double clic. Exiger au plus un nouveau commit et un historique antérieur intact dans `tests/test_codegit_web.py` et `tests/test_codegit_store.py`.
