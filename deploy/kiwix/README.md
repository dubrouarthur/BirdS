# Wikipédia hébergée pour Bird (Kiwix, Railway)

Une copie complète de Wikipédia en français, servie par `kiwix-serve` (image officielle `ghcr.io/kiwix/kiwix-serve`).
Bird y cherche **avant** Wikipédia quand `BIRD_KIWIX_URL` est défini : aucune limite de débit, aucune requête vers
Wikimedia pour la recherche, des réponses en quelques dizaines de millisecondes. Si la copie ne trouve rien ou ne répond
pas, Bird interroge Wikipédia comme d'habitude.

Les résultats pointent toujours vers l'article sur `fr.wikipedia.org` : la source affichée reste **Wikipédia**, sous
licence **CC BY-SA 4.0**, exactement comme sans copie hébergée.

Le fichier servi est le ZIM « nopic » (texte seul, environ **12 Go**), téléchargé dans le volume au premier démarrage
depuis `download.kiwix.org`, puis gardé.

## Déployer sur Railway

1. **New Project** puis **Deploy from GitHub repo**, et choisissez ce dépôt.
2. Dans **Settings**, mettez **Root Directory** à `deploy/kiwix`. Railway lit `railway.json` et construit le
   `Dockerfile`.
3. **Volume** : ajoutez un volume monté sur `/data`, d'au moins **15 Go** (le ZIM fait environ 12 Go, plus la marge
   d'une mise à jour).
4. Variables (toutes facultatives) :

   | Variable         | Valeur par défaut                                           | Rôle                                         |
   | ---------------- | ----------------------------------------------------------- | -------------------------------------------- |
   | `KIWIX_ZIM_URL`  | `https://download.kiwix.org/zim/wikipedia_fr_all_nopic.zim` | le ZIM à télécharger (lien permanent, https) |
   | `KIWIX_ZIM_NAME` | `wikipedia_fr_all_nopic`                                    | nom du fichier dans `/data` = nom du livre   |

5. **Networking** : générez un domaine public (Bird tourne sur Vercel, hors du réseau privé de Railway). Le conteneur
   écoute sur `$PORT`, fourni par Railway.
6. Le premier démarrage télécharge le ZIM (de quelques minutes à une heure selon le débit) ; les journaux affichent
   `Serving /data/wikipedia_fr_all_nopic.zim` quand c'est prêt. Un redémarrage pendant le téléchargement le reprend
   là où il s'était arrêté (`wget -c`).
7. Vérifiez : `https://<domaine>/search?books.filter.lang=fra&pattern=Airbus&format=xml` doit renvoyer un flux XML avec
   des `<item>`.

## Côté Bird

Dans les variables d'environnement du serveur (Vercel) :

| Variable          | Valeur                                                               |
| ----------------- | -------------------------------------------------------------------- |
| `BIRD_KIWIX_URL`  | l'URL de l'instance, par exemple `https://bird-kiwix.up.railway.app` |
| `BIRD_KIWIX_BOOK` | facultatif : `wikipedia_fr_all_nopic` (sinon, le livre de la langue) |

Sans `BIRD_KIWIX_URL`, rien ne change : Bird interroge Wikipédia directement.

## Mettre à jour

Kiwix publie un nouveau ZIM tous les quelques mois. Pour le prendre : supprimez `/data/wikipedia_fr_all_nopic.zim`
(shell Railway) puis redémarrez le service, ou montez l'étiquette de l'image dans le `Dockerfile` après l'avoir testée.

## Ce qui a été vérifié

Le lien permanent du ZIM redirige vers la dernière édition (`wikipedia_fr_all_nopic_2026-05.zim`, 12 Go, vérifié le
29/11/2026) ; le script de démarrage passe `sh -n`. Le client de Bird (`KiwixBackend`, `birds/harness/tools/search.py`)
est testé sur des réponses XML de `kiwix-serve` simulées. Rien n'a été déployé.
