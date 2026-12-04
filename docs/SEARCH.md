# Recherche web et lecture de pages

Comment Bird cherche sur le web, lit les pages, tient quand un moteur tombe, et comment le diagnostiquer. Code :
`birds/harness/tools/search.py` (moteurs et chaîne), `search_budget.py` (budget, disjoncteurs, cache, compteurs),
`search_rank.py` (qualité, fusion, dates, passages), `web.py` (outils `web_search` et `read_page`). Mesures :
`docs/measures/search-2026-12-02.md`, puis la passe 2 (fraîcheur, classement, lecture, citations) :
`docs/measures/web-search-pass2-2026-12-02.md`, puis la chaîne « sous licence d'abord » (ordre, coût, plafond
mensuel) : `docs/measures/search-scalable-2026-12-02.md`.

## La chaîne

```
web_search(query, recency?, alt_query?)
  └─ un budget de 9 s pour toute la recherche (BIRD_SEARCH_BUDGET_S)
     1. Brave Search API (BIRD_BRAVE_API_KEY), l'index sous licence — pays, langue d'interface et fraîcheur
        transmis ; dans le plafond mensuel de l'exploitant (BIRD_BRAVE_MONTHLY_CAP, voir « Ordre de la chaîne et coût »)
     2. SearXNG, le secours gratuit : une instance ou un pool (BIRD_SEARXNG_URL, _2, _3)
          · l'instance de tête tourne à chaque recherche ;
          · si elle n'a pas répondu en 1,5 s (BIRD_SEARXNG_HEDGE_S), ou répond mal, la suivante est lancée
            (requête « hedged ») ;
          · la première bonne réponse gagne ; les réponses faibles arrivées dans le budget sont fusionnées (RRF) ;
          · avec une réponse faible en main, une instance qui tourne depuis 3 × le délai de hedge (4,5 s) est
            laissée pour ce tour : le niveau suivant passe ; elle apparaît « toujours en attente » dans la trace ;
          · le pool prend au plus 65 % du budget (5,85 s) quand des secours suivent.
     3. Tavily (BIRD_TAVILY_API_KEY), second index sous licence — pays et période transmis
        ou le relais de Bird (Bird local)       — le code d'erreur du serveur est gardé (quota ≠ panne)
     4. Wikipédia : copie Kiwix (BIRD_KIWIX_URL) → API Action → API REST → Wikimedia Enterprise
```

**Ordre par défaut (décision du propriétaire, 02/12/2026 : « Brave doit rester secondaire ») : SearXNG d'abord, Brave
seulement en secours payant** (réponse faible, vide ou panne de SearXNG), plafonné par `BIRD_BRAVE_MONTHLY_CAP`.
`BIRD_SEARCH_PRIMARY=licensed` met Brave devant (sans redéploiement de code). Les titres de l'actualité (`news`, brief du matin) gardent leur ordre : les sources gratuites d'abord
(SearXNG), Brave News seulement quand elles ne trouvent rien de frais.

On passe au niveau suivant sur une erreur, une liste vide **ou une réponse faible** : moins de 3 résultats, moins de
2 sites, moins de 40 % des **premiers résultats** (ceux que le modèle lit) **sur le sujet** de la requête, ou — quand
la requête nomme une année (« aides rénovation 2026 ») — moins de 40 % des résultats qui portent cette année dans
leur titre, extrait, URL ou date (`wrong_year` : les barèmes changent chaque janvier). « Sur le sujet » se lit sur les
**mots de contenu** de la requête : accents et mots vides retirés, et aussi les années, les nombres et les mots
génériques (« meilleurs », « gratuit », « en ligne », « site », « actualité », « pdf »…), sauf quand ils font partie
d'un nom (« Top 14 », « Fox News » : cherchés comme expression) ; un résultat en porte un (deux quand la requête a
cinq mots de contenu ou plus, ou un seul dans le titre : « Bundestagswahl Ergebnisse Wahlkreis München » garde
« Wahlergebnisse Bundestagswahl »). Une page qui ne partage que l'année est hors sujet
(`off_topic_year_only`) : le 04/12/2026, « Star Academy audiences 2026 » a reçu de SearXNG 2 « Généalogie gratuite
en ligne : les 4 meilleurs sites en 2026 », jugé bon par l'ancien test (un mot quelconque, l'année comprise) ; la
chaîne s'arrêtait là, sans demander Brave. Une réponse faible n'est pas jetée : elle est **fusionnée** avec la
suivante par Reciprocal Rank Fusion (Σ w/(60+rang), poids SearXNG 1,0, Brave 1,1, Wikipédia 0,7) ; dès qu'une
réponse est bonne, les réponses faibles ne gardent que leurs résultats sur le sujet (jamais de page hors sujet dans
le top 5 par la fusion).

**Fenêtre de fraîcheur.** Avec `time_range`, SearXNG écarte les moteurs qui ne savent pas filtrer par date (Mwmbl,
Wikipédia) : seuls Bing et Yahoo répondent, les deux dont l'index dépend de l'IP de sortie. Quand la réponse de
SearXNG pour une fenêtre d'un **mois ou d'un an** est faible ou vide, le niveau SearXNG est **redemandé une fois
sans `time_range`**, avant Brave, dans le même budget (s'il reste 1,5 s au-delà de la part de Brave ; jamais pour la
requête alternative). Ses résultats sont marqués : web_search dit au modèle que ce sont des résultats plus anciens
(vérifier chaque date) et la trace affiche « SearXNG, sans filtre de date ». Pour un **jour ou une semaine**, Brave
(qui filtre lui-même par date, `freshness=pd`/`pw`) passe avant : le prix du gazole d'aujourd'hui ne vient pas des
pages de l'an dernier ; SearXNG n'est redemandé sans filtre que s'il est le dernier niveau.

- **Dédoublonnage** par URL canonique : `www.`, `m.`, `mobile.`, `amp.` et un label mobile au milieu de l'hôte
  (`fr.m.wikipedia.org`), copie du cache AMP de Google (`*.cdn.ampproject.org/c/s/…`) déballée, `/amp/`, `.amp.html`,
  `?amp=1`, `outputType=amp`, paramètres de suivi (`utm_*`, `fbclid`, `gclid`, `srsltid`, `at_*` d'AT Internet,
  `xtor`, `ns_*`, `_ga`…), paramètres triés, fragment, slash final. Les copies d'une page se complètent : titre,
  date et image manquants repris, l'extrait le plus long, l'URL la plus propre (https, pas mobile, sans suivi).
- **Deux résultats par site au plus**, le site étant le domaine enregistrable (`immobilier.lefigaro.fr` et
  `www.lefigaro.fr` comptent pour un ; `impots.gouv.fr` et `service-public.fr` pour deux ; une édition de Wikipédia
  reste un site) — petite liste de suffixes intégrée (`gouv.fr`, `co.uk`, `github.io`…), aucun téléchargement.
- **Le cap passe avant la coupe** : chaque moteur rend jusqu'à 3 × n résultats (Brave `count` et Tavily
  `max_results` aussi : un crédit par appel quel que soit le nombre), le cap par site et le filtre adulte passent,
  puis la coupe à n.
- **Pages d'accueil** : l'ordre des moteurs est gardé ; une page d'accueil nue n'est reculée que si elle n'est ni la
  première réponse ni sur le sujet (ni son hôte ni son titre ne portent un mot de la requête) — « site officiel de la
  CAF » garde `caf.fr/` en tête.
- **A priori sur la source** (un indice, pas une règle) : une page officielle (`gouv.fr`, `service-public.fr`,
  `insee.fr`, `caf.fr`, `europa.eu`…) avance de 2,5 rangs, un forum, réseau social ou site de questions (Quora,
  Pinterest, Reddit, CommentÇaMarche…) recule d'autant ; jamais plus, la pertinence des moteurs reste maîtresse.
  Les mêmes listes servent l'ordre de lecture de la recherche approfondie.

Les liens propres aux moteurs (`bing.com/ck/…`) ne sont jamais des sources. Les seuils viennent du banc (voir les
mesures) ; le reclassement BM25 après fusion n'a rien apporté sur le banc, son poids est à 0.

### Ce que le modèle décide

Le schéma de `web_search` (`birds/tools.py`) a deux champs facultatifs, validés (`birds/harness/coerce.py`) :

- `recency` : `day`, `week`, `month` ou `year`. Transmis à SearXNG (`time_range`), Brave (`freshness` pd/pw/pm/py) et
  Tavily (`time_range`). Une valeur invalide est ignorée, jamais une erreur ; « aujourd'hui » est lu comme `day`.
- `alt_query` : une seconde formulation (120 caractères au plus), cherchée en parallèle dans le même budget et
  fusionnée par RRF. C'est un bonus : elle n'interroge que les niveaux gratuits (SearXNG, Kiwix, Wikipédia ; jamais
  Brave, Tavily ni le quota du relais), n'ouvre jamais un disjoncteur, et une fois la requête principale répondue
  elle n'a plus qu'1 s.

Les exemples d'entraînement sont dans `scripts/build_tools_mix.py` (`search_recency_records` : 150 avec `recency`,
48 avec `alt_query`, 90 sans, faits stables). Filet de secours seulement, compté `recency_hint` (combien de fois le
modèle l'oublie) : si `recency` manque, les mots du temps sont lus **dans la requête et dans la proposition du
message qui porte le sujet de la recherche** (celle qui partage un mot avec la requête), jamais dans tout le message
— « Aujourd'hui j'ai un exposé, cherche les causes de la Révolution » n'est pas une recherche du jour. « aujourd'hui,
hier, ce matin, today, yesterday » → `day` (comme `coerce.py`) ; « cette semaine, dernières nouvelles, dernier
match, en ce moment, latest… » → `week` ; l'apostrophe typographique (’) est lue ; « actuellement » dans une phrase
au passé (« qui était… ») et le temps de la personne elle-même (« Today I… », « Ce matin j'ai lu… ») ne comptent
pas. Jamais après une recherche vide : c'est le filtre qui l'a vidée. Banc : familles `search_recency` de
`scripts/trigger_bench.py` ; banc des arguments : `bench/search_args.py`, `scripts/search_args_eval.py`.

**Une fenêtre vide est élargie** avant de dire « rien trouvé » : `day` → `week` → sans filtre, `week` ou `month` →
sans filtre, dans le même budget ; l'étape porte `recency_relaxed` et le modèle lit « Nothing was found in the past
week; older results (check each date…) ». Cette première réponse vide ne compte pas dans la limite de deux
recherches vides.

**Langue de chaque requête** : la requête et `alt_query` sont cherchées dans leur propre langue quand elle est
claire (mots courants : « segmentation fault core dumped » est de l'anglais) — SearXNG `language=en`, Brave sans
`search_lang` (un filtre dur) mais avec le pays de la conversation, Wikipédia anglaise. L'étape note `query_lang` /
`alt_lang`. Sans indice clair, la langue de la conversation.

### Ce que le modèle reçoit

```
Today's date: 2026-12-02. Results:
1. Titre (2026-11-28)
   https://…
   extrait
```

La date de chaque résultat vient du moteur (`publishedDate` de SearXNG, `page_age` / `age` de Brave), normalisée en
AAAA-MM-JJ ; la date du jour permet au modèle de juger l'âge des sources. Un résultat daté d'avant l'année demandée
porte « (2024-03-01; older than 2026, the year asked) ». Une recherche `day` ou `week` à laquelle Wikipédia ou Kiwix
ont répondu (ils n'ont pas de filtre de fraîcheur : `honours_recency = False`) marque leurs résultats « (encyclopedia,
not current) » avec la consigne de n'en tirer aucun prix, taux ni chiffre actuel. Quand **tout** échoue, une seule consigne,
courte : « Search unavailable (all engines failed). Answer without searching from what you know, say clearly that you
could not check online, and give no precise figures. » Après deux recherches vides ou en échec dans un même tour,
la consigne « pas de chiffre sans source » s'y ajoute et Bird ne cherche plus.

### Ce que la personne voit

La puce de l'étape porte le moteur qui a répondu (« SearXNG », « SearXNG + Brave Search » après une fusion,
« Wikipédia (copie Kiwix) »…). Quand plusieurs moteurs ont été tentés, le détail de l'étape et le libellé lu par les
lecteurs d'écran donnent la trace : « Moteurs interrogés : SearXNG (blocage) → Brave Search (quota) → Wikipédia ».
Une recherche impossible s'affiche « Recherche web indisponible : je réponds sans source vérifiée », jamais le texte
d'une erreur ni la consigne en anglais destinée au modèle ; sous la réponse, une fiche calme « La recherche web est
momentanément indisponible : réessayez dans ~2 min » (le délai vient des disjoncteurs ouverts) avec « Réessayer ».
Une recherche qui ne trouve rien est marquée d'un tiret neutre et « Aucun résultat pour cette recherche », jamais
d'une coche ni de la consigne au modèle. Une recherche du jour servie par l'encyclopédie porte « · encyclopédie, non
actualisé ». La carte d'une source prend la date lue sur la page elle-même (ses métadonnées), sinon celle du moteur,
y compris après une redirection.

## Ordre de la chaîne et coût

**Pourquoi l'API sous licence passe devant.** Le 02/12/2026, depuis les IP de Railway, Bing et Yahoo répondent
HTTP 200 avec des pages hors sujet, wikidata expire (p90 3 s), et l'instance d'Amsterdam est pire (Bing : 0 résultat
en fr-FR). Sur 40 requêtes de l'instance US, SearXNG donne 12 réponses utiles, 4 hors sujet jugées bonnes, 16 faibles
et 8 vides (`docs/measures/searxng-quality-2026-12-02.md`) : Brave répondait déjà à 75 % des recherches réelles (18
sur 24 le 02/12, compteurs `search_daily`), après avoir attendu SearXNG. Le passer devant coûte donc ~1,3 × les
requêtes Brave d'avant, retire les 10 % de réponses hors sujet servies, enlève l'attente de SearXNG (p50 du banc
« poisoned » 2,1 → 0,8 s) et divise le scraping par ~2,5. Pas de Google (CSE ni scraping), aucun moteur de scraping
ajouté (décision du 02/12/2026 : « pense scalabilité »).

**SearXNG, premier niveau utile (02/12/2026, soir, `docs/measures/searxng-evolve-2026-12-02.md`).** La qualité de Bing et
Yahoo dépend de la réputation de l'IP de sortie : avec l'**IPv6 en sortie** (`ipv6EgressEnabled` sur les deux
services Railway ; Yahoo et Wikipédia sortent en IPv6), l'image `2026.12.1` et **Mwmbl** (index ouvert à but non
lucratif, API publique, poids 0,6) dans le défaut, le banc de 40 requêtes donne **40 réponses jugées bonnes et
pertinentes sur 40** (US : 11 avant, plus aucune hors sujet ; copie : 39 → 40), kw@5 40/40, p50 0,7 s, p90 1,0-1,2 s.
**Bing News** répond de nouveau (ok3 actualité 7 → 15 sur 15), mais sans date : Bird écarte les titres non datés ;
en français, aucun titre de moins de 36 h (Wikinews ancien, Yahoo News en anglais seulement) ; Brave News garde la
fraîcheur du brief. Mwmbl n'a pas de filtre adulte (`safesearch` ignoré) : le filtre de Bird (`safety.clean_results`)
vérifie chaque résultat. Conditions vérifiées
avant d'ajouter un moteur : Startpage (CGU interdisant tout accès automatisé), Qwant (idem), Mojeek (CAPTCHA à preuve
de travail, API payante) restent exclus ; Marginalia (API officielle) attend une clé dédiée, la clé `public` étant
saturée.

**Ce qui borne la dépense**

| Garde | Effet |
| --- | --- |
| Plafond mensuel `BIRD_BRAVE_MONTHLY_CAP` (`BIRD_TAVILY_MONTHLY_CAP`) | requêtes facturées par mois civil (UTC), comptées par toutes les instances dans le magasin partagé (Supabase de Bird ou Upstash : `spend:<fournisseur>:<AAAA-MM>`, `INCRBY` à **chaque** requête facturée, en tâche de fond pendant la rédaction de la réponse : une instance serverless peut être gelée ou supprimée après quelques recherches, un lot gardé pour plus tard serait perdu ; une instance froide lit le total avant sa première requête payante, une instance chaude le relit toutes les 60 s). Au-delà : code `search_budget` (« budget du mois atteint »), pas de disjoncteur, SearXNG puis Wikipédia répondent. Dépassement borné aux recherches en vol au moment où le plafond est franchi (~1 par instance vivante). Sans plafond : compté, jamais bloqué |
| Alerte | dès 80 % : encart dans `/admin` « Services appelés » (puis « plafond atteint » à 100 %), une ligne de log `search_spend` (niveau, compte, plafond ; jamais une requête), et `spend` dans `/api/health/full` |
| Quota du fournisseur | 429 « mensuel » (`X-RateLimit-Remaining` …, 0) et 402 → `search_quota`, disjoncteur ouvert tout de suite jusqu'au `X-RateLimit-Reset` (6 h au plus) ; 429 par seconde → une relance polie s'il reste du temps ; 401/403 → `search_unauthorized`, ouvert tout de suite |
| Seules les réponses 2xx sont comptées | une clé refusée, un quota ou une limite de débit ne sont pas facturés |
| Cache | une requête identique (normalisée) dans la fenêtre du cache n'est pas renvoyée ; une recherche **identique en cours** (autre tour, étape parallèle) est attendue et son issue partagée, réponse vide ou panne comprise, au lieu d'être relancée (`inflight_shared` dans les compteurs) ; un `alt_query` qui reprend les mêmes mots n'est pas cherché |
| `alt_query` | jamais envoyée à Brave ni à Tavily (niveaux gratuits seulement) |
| Brave News | après SearXNG (actualité), compté dans le même plafond |
| Magasin indisponible | pause de 30 s, la garde continue sur le compte de l'instance : jamais une recherche bloquée par le magasin |

**Modèle de coût** (prix publics au 02/12/2026, à revérifier sur le tableau de bord du fournisseur) : Brave Search
API, 5 $ les 1 000 requêtes, 5 $ de crédit offert par mois (~1 000 requêtes), 50 requêtes/s ; Tavily, 0,008 $ le
crédit à l'usage (1 crédit par recherche `basic`), 1 000 crédits offerts par mois. Requêtes Brave par mois ≈
recherches par jour × 30 × (1 − taux de cache) ; l'`alt_query` n'en ajoute aucune.

| Trafic | Requêtes Brave / mois | Coût Brave / mois | Plafond conseillé |
| --- | --- | --- | --- |
| aujourd'hui (~25 recherches réelles par jour) | ~750 | 0 $ (dans le crédit) | 2 000 |
| 1 000 personnes actives × 2 recherches / jour, 15 % de cache | ~51 000 | ~250 $ | selon le budget |
| 10 000 personnes actives × 2 recherches / jour, 15 % de cache | ~510 000 | ~2 550 $ | selon le budget |

Plafond = budget mensuel ÷ 0,005 $ (+ ~1 000 pour le crédit offert) : 50 $ → ~11 000 requêtes. Tavily, second
fournisseur sous licence (même interface, déjà intégré) : à ajouter avec sa clé quand le volume justifie un second
index (contrat, redondance) ; il passe après SearXNG (plus cher : 8 $ les 1 000) et a son propre plafond.

## Budgets et disjoncteurs

| Réglage | Valeur |
| --- | --- |
| Budget d'une recherche | 9 s (`BIRD_SEARCH_BUDGET_S`, 2 à 30 s) |
| Parts du budget | pool SearXNG : 65 % au plus quand des secours suivent ; tout autre niveau suivi d'un secours laisse 2 s aux suivants (s'il garde 2,5 s) ; le dernier niveau prend ce qui reste ; un niveau jamais interrogé faute de temps est noté `skipped_budget` (« non interrogé, temps écoulé »), jamais « trop lent » |
| Relais (Bird local) | le client envoie le temps qu'il attendra (`budget`, ~7 s : 2 s restent pour son Wikipédia local) ; le serveur répond dans min(6 s, `budget` − 0,5 s) |
| Délai par moteur | min(son délai, temps restant) ; connexion 2 s au plus ; SearXNG 6 s, Brave 6 s, Tavily 8 s, Wikipédia 5 s, Kiwix 4 s, Wikimedia Enterprise 10 s (non interrogé s'il reste moins de 1,5 s ; reconnexion après un 401 seulement s'il reste 2 s) |
| Relances et attentes polies | sautées s'il reste moins de 3 s (Brave 429 par seconde, `Retry-After` de Wikipédia) |
| Hedge entre instances SearXNG | 1,5 s (`BIRD_SEARXNG_HEDGE_S`, 0,3 à 5 s) : **valeur d'attente**, à régler au-dessus du p75 réel mesuré par `search_record.py` après le redéploiement ; suivre le taux de hedge dans les compteurs (`sx2` appelé ≈ hedge) |
| Disjoncteur | ouvert après 2 échecs durs de suite (délai, connexion, 5xx, 403/429) pendant 120 s, ou le `Retry-After` s'il est plus long ; quota et clé refusée l'ouvrent tout de suite. Un délai ne compte que si le moteur a eu min(son délai, 4 s) pour répondre : un moteur interrogé tard et coupé par le budget n'est pas en panne (`budget_cut`, neutre) |
| Cache des résultats | 256 entrées par processus, 20 min (3 min avec `recency=day`, **60 s** pour une réponse de secours ou une fusion de réponses faibles, sans ses marques de secours ; **pas
de cache** quand aucun niveau n'a donné de bonne réponse : la question suivante réessaie) ; clé = hachage (chaîne, requête normalisée, langue, fraîcheur, n) ; résultats seulement ; une même recherche déjà en cours est attendue, jamais envoyée deux fois |
| Un seul moteur configuré | toujours enveloppé dans la chaîne : disjoncteur, cache, compteurs et ligne `search_call` s'appliquent aussi |

Avant : les délais s'additionnaient (45 s si tout expirait, 59,8 s dans le pire cas mesuré). Après : 9,3 s au plus,
Wikimedia Enterprise compris (16,3 s avant la revue du 02/12 quand il pendait).

## Wikipédia

L'API Action, puis l'API REST, sur **toute** panne : 429/403/5xx, délai, connexion, page HTML, ou erreur JSON dans un
200 (`maxlag`, `ratelimited`). Bird n'envoie plus `maxlag` (fait pour les robots qui écrivent). Wikimedia Enterprise
ne cherche pas, il lit un titre : Bird prend le premier titre d'`opensearch`, sinon la requête si elle a 4 mots au
plus, sinon ne l'interroge pas. Des identifiants refusés laissent `wikipedia_enterprise_auth` dans la trace et un
avertissement unique dans les logs. Règles Wikimedia respectées : un seul User-Agent avec contact, 3 requêtes
simultanées au plus, jamais de répartition sur plusieurs User-Agent. Copie Kiwix : libellé « Wikipédia (copie
Kiwix) » ; avec `BIRD_KIWIX_BOOK`, les liens prennent la langue du livre.

## Lecture de pages (`read_page`)

1. **L'argument du modèle** est normalisé (`normalize_page_arg`) : lien markdown, « titre — URL », guillemets ou
   chevrons, ponctuation finale, « 2 » ou « [2] » pour le 2ᵉ résultat, URL coupée (« … ») qu'un seul résultat
   prolonge, même page écrite autrement (`www.`, `m.`, `http`, slash, `utm_*`, `ref`, `xtor`…) qu'un résultat de
   recherche, une page déjà lue ou une URL tapée par la personne : c'est alors **l'URL enregistrée, exactement**,
   qui est ouverte, jamais la variante du modèle (un paramètre de suivi est un canal de fuite :
   `?utm_source=<l'IBAN>` vers un hôte déjà dans la conversation). Après du contenu non fiable, la garde compare
   les URL exactement (au slash final près) ; une URL inventée par une page reste bloquée. Un refus est journalisé
   avec son type, le schéma et le site (les deux derniers labels de l'hôte : `<iban>.attacker.tld` → `attacker.tld`).
2. **Encodage** : charset de l'en-tête HTTP (latin-1 lu en windows-1252 ; un en-tête latin-1 sur un corps UTF-8
   valide est de l'UTF-8), BOM, `<meta charset>` dans les 8 premiers Ko, UTF-8 strict, `charset_normalizer`
   (dépendance de trafilatura), windows-1252.
3. **Extraction** : trafilatura en mode précision ; texte de moins de 300 caractères → mode rappel, puis l'analyseur
   minimal, puis la description de la page (« page lue partiellement »). Titre, date et site viennent des
   métadonnées de la page seulement (`article:published_time`, JSON-LD, `<time>` : `extensive=False`) — jamais une
   date devinée dans le texte (« décret du 12 mars 2019 », un ©) ; une page sans métadonnée n'a pas de ligne `Date:`.
   Une coquille JavaScript ou un mur de consentement est dit au modèle (« page illisible sans navigateur : choisis un
   autre résultat ») au lieu de lui donner du bruit. Le mur de consentement se reconnaît à son adresse
   (`consent.*`, `/collectConsent`, `/privacy-gate`) ou à la densité **et** la variété de ses mots (cookies,
   partenaires, accepter, refuser… en mots entiers : 4 sortes et 4 pour 1 000 caractères), quelle que soit sa
   longueur ; un article sur les cookies reste lu, et la règle de densité ne joue jamais quand la recherche porte
   elle-même sur le consentement (« que dit la loi sur les cookies ? » : la page de la CNIL est la réponse). Une page `<meta http-equiv=refresh>` (délai ≤ 5 s) est suivie une fois, par la garde.
   Les refus propres à la page ont un code (`needs_browser`, `no_text`, `scanned_pdf`, `pdf_slow`, `pdf_broken`,
   `adult`) et une phrase française dans l'étape (« PDF scanné, sans texte : Bird passe à une autre source ») ; le
   modèle garde « choisis un autre résultat ». Une page en échec pendant une recherche qui continue n'est pas une
   panne : pas de fiche « Réessayer », et le modèle est invité à ouvrir un autre résultat.
4. **PDF** : accepté pour `read_page` seulement (`application/pdf`, `application/x-pdf`, et `application/octet-stream`,
   `binary/octet-stream`, `application/force-download` seulement si le corps commence par `%PDF-`, vérifié par la
   garde sur les premiers octets), 8 Mo au plus (refusé au-delà, jamais coupé : un téléchargement
   coupé par le délai est refusé comme « trop long à télécharger », pas « endommagé »), 30 pages, couche texte par
   pypdf ≥ 6.1 (limites de décompression contre les bombes Flate), analyse dans un fil à part limitée à 15 s, sans
   OCR ; un PDF scanné renvoie une erreur explicite. Le contenu reste non fiable (taint).
5. **Passages** : une page plus longue que la limite d'un résultat d'outil (6 000 caractères) garde son introduction
   (titre et premier texte, 800 caractères au plus), les passages les plus proches de la requête (BM25), puis leurs
   voisins et la tête de la page jusqu'au budget, dans l'ordre, `[…]` aux coupures — au lieu des 6 000 premiers
   caractères ; sans correspondance, la tête de la page (jamais le titre seul). Un paragraphe de plus de 1 200
   caractères (un tableau, une page de PDF, une extraction sans ligne vide) est découpé en fenêtres de lignes ; une
   ligne de tableau garde son en-tête. La requête est **celle qui a trouvé cette page** (pas la dernière recherche
   du tour), sinon les mots de la personne (une URL collée) avec la dernière requête ; les passages sont toujours
   choisis quand la page dépasse la limite, pour que l'agent ne coupe jamais la réponse. La recherche approfondie lit déjà ses pages par lots de 3 (une analyse
   lxml à la fois, un plantage en parallèle est connu) : elle n'est pas modifiée.

Un lecteur auto-hébergé pour les pages JavaScript (crawl4ai sur Railway) n'est **pas** ajouté : sur le banc et dans
les journaux observés, les pages illisibles sans navigateur sont rares, et ce serait une surface de plus à
sécuriser. Critère pour le reconsidérer : plus de 15 % des pages utiles refusées pour JavaScript dans les compteurs.

## Citations de la réponse

`birds/web/citations.py` vérifie chaque `[n]` contre ce que les outils ont rendu (pages lues, extraits). Une phrase
à plusieurs marques est vérifiée **proposition par proposition** (« 1,4 % selon l'Insee [1], mais 1,7 % selon
Eurostat [2] » : deux sources qui divergent gardent leurs marques) ; des marques groupées « [1][2] » valent si le
groupe tient ensemble tous les chiffres. « [1, 2] », « [1-2] », « [^1] » sont séparées puis vérifiées. Une année de
la phrase absente de la page (texte, ligne `Date:`, date de l'extrait) fait tomber la marque. Les extraits de
**toutes** les recherches du tour et tous les résultats vus (pas seulement les 5 premiers) peuvent porter une
marque ; une position « [k] » désigne toujours la dernière recherche. Les listes de références écrites par le modèle
sont retirées en français et en anglais (« Sources used », « Bibliographie », « Further reading », une ligne
« (Source : [n]) »), y compris une liste **numérotée** sous un titre « Sources : » (« 1. [1] Puremédias… »,
« 2. Écran total [2] ») quand chaque entrée est un titre court, sans chiffre autre qu'une année, qui nomme une
source du tour (titre ou site) ; sans ce titre, ou sous « ## Sources » quand les entrées sont la réponse (« 1. Le
nucléaire a produit 65 % [1] », « 1. Les poissons gras [1] » : sources d'énergie, de vitamine D), la liste reste. Une phrase non marquée
qui porte des chiffres qu'aucune page lue ne contient est attribuée à l'extrait de recherche qui les porte tous ; sinon
elle reste sans marque (une marque se porterait garante) et « Zéro chiffre inventé » la montre non vérifiée
(compteur `unsourced_figures`). Le mémo du tour est construit **après** cette vérification : « la source 1 » au tour suivant est
la même page que le [1] de la réponse.

## Diagnostiquer

- **`/api/health/full`** (en-tête `X-Bird-Admin`) :
  - `search` : sonde de chaque instance SearXNG (`instances`, un identifiant haché, jamais l'URL) avec les mêmes
    paramètres qu'une vraie recherche, moteurs vivants et bloqués, erreurs par moteur lues sur `/stats/errors` ;
  - `search_chain.breakers` : disjoncteurs ouverts, pourquoi, pour combien de temps ;
  - `search_chain.stats` : codes par moteur, latences p50/p95, secours pris, cache, `recency_hint` ;
  - `search_daily` : les 7 derniers jours de compteurs (le plan Hobby de Vercel ne garde qu'une heure de logs).
- **Logs** : une ligne `search_call` par recherche (moteur gagnant, nombre de résultats, codes de la trace, durée),
  `read_page_refused` (type, schéma, hôte). Jamais la requête.
- **Banc hors ligne** : `.venv/bin/python scripts/search_eval.py` (80 requêtes, 13 scénarios de panne, disjoncteurs
  ouverts en fin de scénario) et
  `scripts/read_eval.py` (25 pages). Avec des cassettes enregistrées par `scripts/search_record.py` (depuis une
  machine qui joint les moteurs ; variables lues dans l'environnement, jamais affichées), le scénario `recorded`
  rejoue les vraies réponses et donne le taux de succès, les CAPTCHA et la latence de chaque moteur.

Codes de la trace : `ok`, `empty`, `low_quality`, `timeout`, `skipped_budget`, `pending`, `circuit_open`,
`search_quota`, `search_budget` (plafond mensuel de l'exploitant), `search_rate_limited`,
`search_unauthorized`, `search_unavailable` (moteurs bloqués), `search_failed` (panne), `wikipedia_*`,
`wikipedia_enterprise_auth`, `beta_closed`.

## Redéployer SearXNG (Railway) — étapes pour l'exploitant

Ordre à respecter : le code de Bird qui sait envoyer la clé de la porte est déployé **avant** que la porte refuse.

1. **Fusionner** la branche dans `main` et laisser Vercel déployer (ce code lit `BIRD_SEARXNG_URL_2` et envoie
   `X-Bird-Search-Key` si `BIRD_SEARXNG_KEY` existe ; SearXNG ignore l'en-tête tant qu'il n'y a pas de porte).
2. **Service `SearXNG`** (7b9a3163…) : source branche `main`, Root Directory `deploy/searxng`, **Railway Config File
   `/deploy/searxng/railway.json`** (chemin absolu depuis la racine du dépôt : Railway ne cherche pas ce fichier dans
   le Root Directory ; aujourd'hui il est ignoré, le service est en RAILPACK sans healthcheck), région inchangée.
   Vérifier ensuite avec `get-service-config` : builder `DOCKERFILE`, healthcheck `/healthz`, politique de
   redémarrage. Variables : garder `SEARXNG_SECRET` (obligatoire : `start.sh` refuse de démarrer sans) ; **supprimer**
   `SEARXNG_REDIS_URL`, `SEARXNG_VALKEY_URL` (l'authentification échoue et `settings.yml` n'utilise pas Valkey ;
   le 02/12 elles sont **vidées** sur les deux services, ce qui suffit : plus d'erreur Valkey au démarrage, vérifié sur
   un fork ; les supprimer dans le tableau de bord reste plus propre),
   `UWSGI_WORKERS`, `UWSGI_THREADS` et `INSTANCE_NAME` (restes de l'image uWSGI ; l'image Granian les ignore).
   `SEARXNG_BASE_URL` : la pointer vers l'URL de la **porte** de cette instance (étape 7), pas vers le domaine retiré à
   l'étape 9. `SEARXNG_CONTACT_URL` n'est plus nécessaire (`general.contact_url` est dans `settings.yml`).
3. **Redéployer**, puis lire les logs de démarrage : plus de « can't register engine », ni d'« AuthenticationError »,
   ni de « limiter.toml ». Vérifier `/healthz` et une recherche `…/search?q=test&format=json&language=fr-FR`.
4. **Mesurer** : `scripts/search_record.py` sur l'instance 1, noter les chiffres dans `docs/measures/` (succès et
   latence p50/p75/p95 par moteur). Régler `BIRD_SEARXNG_HEDGE_S` sur Vercel au-dessus du p75 réel de l'instance
   (1,5 s par défaut : sinon presque chaque recherche interroge les deux instances et double le scraping). Le 0,9 s
   du scénario « healthy » du banc reste une attente tant que cette mesure n'est pas faite.
5. **Service `SearXNG-copy`** (85d880d9…) : même chose (Config File `/deploy/searxng/railway.json`, mêmes variables
   supprimées), un `SEARXNG_SECRET` neuf. **Région : la ramener aux États-Unis** (`iad`, celle de `SearXNG`) :
   mesurée le 02/12, la copie d'Amsterdam (`europe-west4`) est moins bonne sur tout (ok3 16/40 contre 32/40, Bing
   0 résultat en fr-FR) et, SearXNG n'étant plus qu'un secours, une seconde IP européenne n'apporte rien de mesuré.
   **`ipv6EgressEnabled=true` sur les deux services** (mesuré le 02/12 : 11 → 40 réponses bonnes sur l'instance US,
   neutre à positif sur la copie ; appliqué en production le 02/12, effectif au déploiement suivant).
6. **Vercel** : vérifier que `BIRD_SEARXNG_URL_2` pointe vers l'instance 2 (Bird la lit désormais).
7. **Les portes** (`deploy/searxng-gate`, Caddy) : un service par instance, Root Directory `deploy/searxng-gate`,
   **Railway Config File `/deploy/searxng-gate/railway.json`** (builder Dockerfile, healthcheck `/healthz`,
   redémarrage, watch paths ; vérifier avec `get-service-config`), variables `BIRD_SEARCH_KEY` (`openssl rand -hex 24`,
   **une seule valeur, la même pour les deux portes** : Bird n'a qu'une `BIRD_SEARXNG_KEY`, envoyée à toutes les
   instances ; une clé différente ferait répondre 403 à la porte 2 et le pool perdrait une instance sans bruit) et
   `SEARXNG_UPSTREAM=http://<nom privé du service>.railway.internal:8080`. Générer leur domaine public. Vérifier :
   `/healthz` → 200 ; recherche JSON avec l'en-tête → 200 ; sans l'en-tête → 403 ; `/` → 403.
8. **Vercel** : ajouter `BIRD_SEARXNG_KEY` (la valeur de `BIRD_SEARCH_KEY`), puis remplacer `BIRD_SEARXNG_URL` et
   `BIRD_SEARXNG_URL_2` par les URL des portes, **pour les cibles Production et Preview** (et Development si elle
   est définie) ; redéployer. `/api/health/full` doit montrer les deux instances `ok`. Avant l'étape 9, relire les
   trois cibles : aucune ne doit encore pointer vers un domaine SearXNG brut.
9. **Fermer** : retirer le domaine public des deux services SearXNG (ils ne sont plus joignables que par les portes).
10. **Supprimer le service `Redis`** (34812d31…) après avoir vérifié qu'aucun autre service ne référence ses
    variables : il n'est pas joignable depuis Vercel (réseau privé) et plus rien ne l'utilise.
11. **Ne pas** activer `braveapi` dans SearXNG (`SEARXNG_BRAVEAPI=1`) : Bird interroge déjà Brave en premier ; ce
    serait facturer deux fois la même recherche. Pour mémoire : `SEARXNG_BRAVEAPI=1` et `BRAVE_API_KEY` sur un
    service SearXNG activent le moteur officiel `braveapi` dans SearXNG.

## Ce qu'on ne fait pas

- **02/12/2026** : l'API sous licence (Brave) a d'abord été mise devant, puis, sur décision du propriétaire le même
  soir (« Brave doit rester secondaire »), SearXNG est redevenu le premier niveau et Brave le secours payant
  (`BIRD_SEARCH_PRIMARY=licensed` pour l'inverse). Ce qui suit vaut donc pour la majorité des recherches.
- **Risque accepté, provisoire** : le jeu de moteurs de production de SearXNG (Bing, Yahoo, Bing News, Yahoo News,
  Bing Images) scrape des moteurs commerciaux, ce qui est contraire à leurs CGU. Bird lui-même n'appelle aucun de ces sites
  directement, mais c'est bien notre instance qui les scrape. C'est un intérim, avec un responsable (l'exploitant de
  la recherche) et une échéance : la feuille de route (`docs/ROADMAP.md`, « Recherche sous licence ») fait d'une API
  sous licence le niveau principal — API Brave (attribution exigée) ou Staan (index Qwant/Ecosia, API en
  libre-service, moteur français) — et SearXNG un complément, au plus tard fin T1 2027. Autres voies sous licence :
  API Mojeek, Marginalia, et pour les faits publics français data.gouv / recherche-entreprises (déjà dans les outils
  open data). Qwant est retiré de SearXNG parce que ses CGU l'interdisent explicitement et qu'il répondait 403.
- Pas de contournement de CAPTCHA : ni solveur, ni proxys résidentiels « gris », ni rotation de User-Agent.
- Pas de lecteur tiers (r.jina.ai, Firecrawl cloud…) : aucune page ni requête ne sort vers un tiers.
- Aucun appel depuis le navigateur (CSP) ; aucun stockage de requête ni de conversation dans les logs, le cache ou les
  compteurs.
- Pas de Google : ni Custom Search (CSE) ni scraping, même en secours (décision du 02/12/2026) ; pas de moteur qui
  bloque ou empoisonne les IP de centre de données ajouté au défaut (wikidata est retiré du défaut : délais).
- Brave et SearXNG ne sont pas interrogés en parallèle à chaque recherche : SearXNG d'abord, Brave seulement quand
  SearXNG est faible ou en panne (`BIRD_SEARCH_PRIMARY=licensed` inverse l'ordre).
  Le coût apparaît dans les compteurs et dans « Services appelés ».
- Pas d'embeddings ni de reranker neuronal dans la fonction Vercel (taille) ; BM25 pur Python, mesuré.
