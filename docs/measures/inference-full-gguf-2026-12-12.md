# Bird 35B sur une seule A100 · 12 décembre 2026

**Choix pour le chat et l’Atelier : Bird 35B Full.** La lecture d’un contexte nouveau est nettement plus rapide dans ces essais. Q8 conserve deux avantages mesurés, une fenêtre plus longue et une réponse plus rapide en répétition immédiate. Il reste en pause, sans réveil automatique. Le test fonctionnel porte sur quelques tâches et ne suffit pas à classer la qualité générale des modèles.

## Premier jeton reçu par le client de test

Les deux endpoints Hugging Face utilisent chacun une A100 de 80 Go. Les essais sont effectués sur des répliques déjà prêtes, avec 5 862 à 5 863 jetons d’entrée synthétiques et 64 jetons générés par requête. Chaque cellule donne la moyenne d’un lot, en millisecondes. Deux clients lancent leurs demandes ensemble. Le Full traite actuellement une séquence à la fois.

| Serveur | 1 client, nouveau texte | 1 client, rejeu | 2 clients, textes différents | 2 clients, rejeu |
|---|---:|---:|---:|---:|
| [Full BF16, vLLM](hf-bird-full-long-2026-12-12.json) | 537 | 226 | 893 | 514 |
| [Q8, llama.cpp](hf-bird-q8-long-2026-12-12.json) | 1 878 | 142 | 3 266 | 339 |
| [Q4, essai antérieur](hf-bird-fast-long-2026-12-12.json) | 1 978 | 190 | 3 334 | 375 |

Même graine 20261212, un passage par condition. L’ensemble des 64 jetons sur un texte nouveau arrive en 1,04 s pour le Full et 2,51 s pour Q8 avec un client. Sur un [second essai Full](hf-bird-full-repeat-2026-12-12.json), 36 générations avec la graine 20261213, la moyenne de trois passages sur texte long nouveau est de 478 ms jusqu’au premier jeton pour un client. Elle est de 889 ms pour deux clients. Pour les entrées de 191 jetons environ, elle est de 198 ms et 530 ms respectivement. [Autres longueurs Q8](hf-bird-q8-2026-12-12.json).

Ces temps incluent le transport jusqu’au client du banc. Le chat y ajoute notamment l’admission, le contexte de la conversation et les outils. Les séries courtes et l’ordre des essais ne permettent pas d’estimer un 95e centile. La répétition peut profiter d’un cache. Le premier appel après démarrage est un cas distinct. Pour Q8, il a duré 40,1 s après 206 s de démarrage.

## Essais fonctionnels

- **Full et Q8** ont répondu correctement à un calcul, lu le montant d’une facture synthétique, demandé la cellule D7 à un outil de test puis repris les 6 400 € fournis. Le Full renvoyait auparavant HTTP 400 à la sélection automatique d’outil. L’activation de cette sélection et du parseur Qwen 4 a résolu le rejet.
- **Full avec Qwen Code 0.29.9 et le flux réel du relais** a produit en 8,44 s quatre diapositives avec un graphique natif et une note Word avec un tableau. Les deux fichiers ont été rouverts. Les valeurs 250, 380 et 405 et les empreintes des fichiers correspondent. Trois générations, deux appels d’outil, aucun échec. La conclusion est venue du CLI. La présentation est encore sobre. La lisibilité et la pertinence visuelle restent à mesurer sur des briefs variés.
- **Full avec Qwen Code en deux tours** a écrit un fichier, l’a relu et a changé « Bleu » en « Vert ». Le contenu final a été comparé aux valeurs attendues après chaque tour. Les appels du modèle ont été contrôlés avant retransmission en flux au CLI.
- Ces essais Qwen utilisent un poste de test local, des données fictives et une liste restreinte d’outils et d’arguments. Ils ne mesurent ni un démarrage Railway ni une reprise Git après déconnexion. La simulation de contexte à 65 536 jetons a conservé la capacité de réponse de 8 192 jetons pour les 64 tours du profil Full.

## Configuration retenue

Full, révision `7afd703b980b44428595c05de4bc94b2b085f4ca`, image `vllm/vllm-openai:qwen4`. Une seule option de parallélisme tensoriel. vLLM a annoncé 66,27 Gio pour le chargement du modèle sur le GPU. La table de n-grammes est déportée en mémoire hôte.

```text
-tp 1 --trust-remote-code --served-model-name bird-35b --max-model-len 65536 --max-num-seqs 1 --max-num-batched-tokens 4096 --gpu-memory-utilization 0.94 --enable-auto-tool-choice --tool-call-parser qwen4 --reasoning-parser qwen4
```

Dans Vercel, en production uniquement, `BIRD_MODEL_35B_CONTEXT=65536` cale l’historique sur la fenêtre servie. `BIRD_ENGINE_PROFILE=bird-35b` fixe le relais de l’Atelier. `BIRD_MODELS_ENABLED=bird-35b` est le choix de repli au démarrage en l’absence de lecture du registre. Le réglage partagé dans Supabase reste prioritaire et doit contenir seulement `bird-35b`. Une instance peut conserver l’ancien choix pendant 30 secondes.

## GGUF de secours

La partie 2 de Q8 a été restaurée depuis le stockage OVH de Bird à Gravelines. Sa taille est de 21 760 487 616 octets. L’ETag multipart et le SHA-256 du fichier restauré sur le Hub ont été vérifiés. Pour les neuf autres parties, contrôle des tailles et de trois échantillons par fichier. Les dix en-têtes totalisent 912 tenseurs pour 59 993 232 512 octets de fichiers.

- [Révision Q8](https://huggingface.co/adubrou/bird-35b-v3-gguf/tree/91388da314dfda2081e862af5015e18bd6342b2a/Q8_0) et projection visuelle F16 existante.
- SHA-256 de la partie restaurée `373316d7dcf4f5c7acdad05d0f87e66ec89ef625c2ea50510881458fdbf0c2d2`.
- Entrée `Q8_0/bird-35b-v3-Q8_0-00001-of-00010.gguf`, filtre `Q8_0/*.gguf`, arguments `--parallel 2 -kvu --threads-http 8 -c 160000 -ngl 999 --jinja --alias bird-35b-fast`. Deux emplacements, cache partagé. Une fenêtre annoncée de 160 000 ne garantit pas deux requêtes simultanées de cette taille.

## Exploitation et prochaine mesure

1. Vérifier le modèle par défaut dans la santé du chat et lancer un échange temporaire avec outil. Surveiller les attentes, erreurs de contexte et HTTP 429 séparément.
2. Pour augmenter le débit, tester ensuite deux séquences sur le Full avec des images et un contexte long avant tout changement permanent. Garder la cadence du relais cohérente avec la capacité validée. Les 30 places d’Atelier ne représentent pas 30 générations simultanées.
3. En cas de retour autorisé vers Q8, redémarrer explicitement Fast et vérifier le modèle, la fenêtre et les outils. Changer les deux profils Vercel pour `bird-35b-fast`, vérifier `BIRD_MODEL_35B_FAST_CONTEXT=160000`, redéployer puis sélectionner Fast seul dans l’administration. Contrôler le chat et le relais. Ne pas laisser les deux modèles sélectionnés ensemble, Fast aurait la priorité.

Le [banc d’inférence](../../scripts/bench_inference.py) vérifie l’identité avant génération. Pour reproduire la série sur le serveur Full déjà actif avec ses variables d’accès dans l’environnement, utiliser les options suivantes depuis la racine du dépôt.

```sh
python -m scripts.bench_inference --live --profile bird-35b --require-model-id --expect-context 65536 --words 128 5800 --tokens 64 --rounds 3 --seed 20261213
```
