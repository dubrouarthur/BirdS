# Lectures répétées dans l’Atelier

Qwen Code décide de la prochaine opération et de la fin de son travail. Le relais lui
signale une séquence de lectures qui ramène à chaque tour les mêmes informations.
Les outils restent disponibles et les limites de temps et de ressources restent en vigueur.

Le principe vient du [détecteur de Gemini CLI](https://github.com/google-gemini/gemini-cli/blob/2ecf9dce45c43d3277b417a482ec70965cc66203/packages/core/src/services/loopDetectionService.ts#L313-L349).
La [récupération de Gemini CLI](https://github.com/google-gemini/gemini-cli/blob/2ecf9dce45c43d3277b417a482ec70965cc66203/packages/core/src/core/client.ts#L1423-L1454)
peut aboutir à un arrêt. Bird envoie uniquement un conseil au modèle à la première
détection d’une série. Le mécanisme historique de `harness/repeats.py` reste distinct
et concerne les appels consécutifs du moteur local.

## Quand le conseil apparaît

- Une lecture identique revient cinq fois, ou un groupe de deux à cinq lectures
  distinctes revient trois fois de suite. Par exemple, Bird relit les mêmes deux
  fichiers avec les mêmes arguments et les mêmes résultats à trois reprises.
- Une écriture, une commande, un appel parallèle, un outil inconnu, une réponse
  incomplète ou un nouveau message coupe la série. Un changement de résultat,
  d’état ou de paramètres invalide la comparaison avec le cycle précédent.
- Le relais examine au plus seize paires appel/résultat dans la requête courante.
  La comparaison utilise des empreintes SHA-256 en mémoire. Seule la longueur
  du cycle détecté figure dans le journal technique, sous `read_cycle`.
  Le rappel modifie uniquement le contexte système envoyé pour cette génération.
  Un historique tronqué peut empêcher une détection ou permettre un nouveau rappel.

## Vérification locale

`python -m pytest -q tests/test_engine_relay.py -k 'read_cycle or advisory or read_hint or text_parts'`
simule le modèle. Le test de vingt appels vérifie que le rappel apparaît une fois,
que les résultats originaux restent intacts et que la demande d’édition du modèle
revient à Qwen Code sans filtrage.

Pour tester le CLI réel, définir `BIRD_TEST_QWEN_CLI` sur le chemin absolu de
`cli-entry.js` du paquet `@qwen-code/qwen-code@0.29.9`, puis lancer
`python -m pytest -q tests/test_atelier_qwen_cli.py -k read_cycle`.
Le CLI écrit deux scripts et les relit quatre fois en alternance. Le premier passage
donne le contenu et les suivants signalent que les fichiers n’ont pas changé.
Le relais observe trois passages identiques et conseille le modèle une fois.
Le CLI exécute ensuite la modification demandée et Bird enregistre les deux fichiers
dans un seul commit. Le CLI, le relais et Git tournent en local. Les réponses du
modèle, le transport Railway et le stockage distant sont simulés.
