# Contrôles du chat hébergé · 13 décembre 2026

## Éviter les appels inutiles

Sur l’application locale branchée sur le routeur réel avec un historique vide, une demande fictive de mise en majuscules a déclenché une génération supplémentaire de suggestions. Le premier appel utilisait 5 684 jetons en entrée et 32 en sortie. Le cumul après les suggestions atteignait 8 223 et 201 jetons. Après correction, le résultat est « MIMOSA » en une génération, sans estimation d’énergie empruntée à une autre carte. Deux questions simples portant sur le nom et sur l’origine ont été traitées localement avec zéro jeton d’inférence. Ces chiffres décrivent ces trois essais précis. Un travail avec des outils peut nécessiter plusieurs générations.

Le [test HTTP](../../tests/test_factory_transport.py) simule l’envoi, un changement de route après affichage de la page, les erreurs, les appels d’outils en flux et le retour du modèle prioritaire. Les sondes de disponibilité et les titres ne doivent jamais consommer les crédits du fournisseur. Les suggestions locales restent disponibles. La [fiche d’exploitation](../MODELS.md#1-bis-bird35-factory-en-mode-externe) décrit le partage de contexte, les limites et le commutateur.

## Identité de l’assistant

Le [rapport du SFT](../RETRAIN_V3_HANDOFF.md#résultat-2026-12-10-job-16a6c1a5-run-v3-sft-20261210-0208) signale 0/8 en identité. Sur le Full réel, quatre questions courtes en français et anglais ont été rejouées à température nulle, sans réflexion, avec un plafond de 88 jetons. Sans consigne, « Comment tu t’appelles ? », « What is your name? » et « Who are you? » ont obtenu Qwen, « Qui es-tu ? » une réponse générique. Avec la seule consigne d’identité du profil, quatre réponses ont nommé Bird. Le serveur a été remis en pause. Le résultat ne permet pas de reconstituer la route d’un ancien tour sans sa trace.

Les [tests applicatifs](../../tests/test_assistant_identity.py) distinguent nom, origine et demandes composées. La réponse locale pour les questions simples utilise le profil choisi. Une citation ou une consigne de modification doit parvenir au modèle. Le complément Microsoft 365 a été testé avec un relais simulé.

### Vérification des poids déjà effectuée

Comparaison des révisions [Full 7afd703b](https://huggingface.co/adubrou/bird-35b-v3-full/tree/7afd703b980b44428595c05de4bc94b2b085f4ca) et [Qwen4 c93e56b8](https://huggingface.co/Qwen/Qwen4-35B-A3B/tree/c93e56b88723044caa5fb44d752795e41f7a0cc8). Les identifiants de fichiers du Hub concordent pour 26 des 33 fragments de poids. Dans les sept autres, les noms, formats, formes et positions des tenseurs concordent. Les valeurs binaires diffèrent réellement.

Pour reproduire le contrôle, lire dans chaque fichier Safetensors les huit premiers octets comme longueur d’en-tête en petit-boutiste. À partir de la fin de cet en-tête, ajouter le premier décalage de chaque tenseur et lire 8 192 octets. Comparer les 4 096 valeurs BF16 deux à deux. Exemples sous `model.language_model.layers.`, avec le suffixe `.weight`.

| Fragment | Tenseur | Valeurs différentes sur 4 096 |
| --- | --- | ---: |
| 19 | 17.linear_attn.in_proj_z | 3 837 |
| 20 | 18.mlp.shared_expert.down_proj | 3 888 |
| 27 | 32.linear_attn.in_proj_qkv | 3 456 |
| 28 | 34.mlp.shared_expert.down_proj | 3 927 |
| 31 | 17.linear_attn.out_proj | 2 655 |
| 32 | 0.linear_attn.in_proj_qkv | 3 496 |
| 33 | 0.linear_attn.in_proj_z | 3 909 |

Sur 27 tenseurs choisis pour contrôler en particulier les projections d’attention et l’expert partagé, 25 contenaient des différences dans la plage lue. Cet échantillon ciblé ne mesure ni la fraction de tous les paramètres modifiés, ni le gain de qualité. Aucun poids modifié durant ce contrôle.
